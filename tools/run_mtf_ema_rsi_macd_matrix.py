#!/usr/bin/env python3
"""Run the frozen 24-candidate EMA50/RSI/MACD MTF matrix through the shared engine.

Default universe deliberately excludes ETH until its missing 5m cache is restored.
No parameter search or candidate selection is performed. Every result and failure is
written to a new CSV; existing artifacts are never overwritten.
"""
from __future__ import annotations

import argparse
import copy
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import strategy_engine as E  # noqa: E402
from out_of_time import _test_plan  # noqa: E402

ASSET_DIRS = {
    "BTC-USDT-SWAP": "data",
    "ETH-USDT-SWAP": "data_eth",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}
DEFAULT_ASSETS = ("BTC-USDT-SWAP", "SOL-USDT-SWAP", "BNB-USDT-SWAP", "XRP-USDT-SWAP")
PAIRS = {
    "1h_15m": {"higher": "1H", "entry": "15m"},
    "15m_5m": {"higher": "15m", "entry": "5m"},
}
VARIANTS = ("MTF-A", "MTF-B", "MTF-C", "MTF-D", "MTF-E", "MTF-F", "MTF-G", "MTF-H")
OVERLAYS = ("ADX", "ATR", "VOL", "CCI")


def candidates():
    rows = []
    for pair_id in PAIRS:
        for variant in VARIANTS:
            rows.append((f"{variant.lower().replace('-', '')}_{pair_id}", variant, None, pair_id))
        for overlay in OVERLAYS:
            rows.append((f"mtf_a_{overlay.lower()}_{pair_id}", "MTF-A", overlay, pair_id))
    return rows


def make_config(candidate_id, variant, overlay, pair_id, instrument, start, end, warmup_days):
    pair = PAIRS[pair_id]
    raw = {
        "strategy_id": candidate_id,
        "name": f"EMA50 RSI MACD MTF {candidate_id}",
        "data": {
            "instrument": instrument,
            "timeframe": pair["entry"],
            "higher_timeframe": pair["higher"],
            "start": (start - pd.Timedelta(days=warmup_days)).isoformat(),
            "end": end.isoformat(),
        },
        "signals": {"type": "mtf_ema_rsi_macd", "variant": variant, "overlay": overlay},
        "exits": {"atr_period": 14, "stop_atr": 2.0},
        "execution": {
            "signal_execution": "next_bar_open", "position_mode": "long_short",
            "leverage": 1, "pyramiding": False,
            "flat_before_funding": {"enabled": False, "bars_before": 1,
                                    "funding_hours_utc": [0, 8, 16]},
        },
        "risk": {"position_sizing": "equity_fraction", "equity_fraction": 1.0,
                 "initial_equity": 10000.0, "margin_model": "none"},
        "costs": {"fee_per_side": 0.0005, "slippage_per_side": 0.0002,
                  "funding": {"mode": "cached_when_available", "fallback_rate_per_8h": 0.0}},
        "validation": {"data_source": "local_okx_cache", "out_of_sample_fraction": 0.30},
    }
    cfg = E.validate_config(raw)
    cfg["_warmup_days"] = warmup_days
    return cfg


def monthly_positive(equity):
    series = pd.Series(equity["equity"].to_numpy(),
                       index=pd.to_datetime(equity["timestamp"], utc=True))
    month_ends = series.resample("MS").last().dropna()
    if month_ends.empty:
        return 0, 0
    prior = series.iloc[0]
    returns = []
    for value in month_ends:
        returns.append(value / prior - 1.0)
        prior = value
    return int(sum(value > 0 for value in returns)), len(returns)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-03-02", help="UTC evaluation start inclusive")
    parser.add_argument("--end", default="2026-11-27", help="UTC evaluation end exclusive")
    parser.add_argument("--warmup-days", type=int, default=60)
    parser.add_argument("--assets", nargs="+", choices=sorted(ASSET_DIRS),
                        default=list(DEFAULT_ASSETS))
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end or args.warmup_days <= 0:
        parser.error("require start < end and --warmup-days > 0")

    rows = []
    candidate_list = candidates()
    print(f"Frozen candidates: {len(candidate_list)}; assets: {len(args.assets)}; "
          f"attempted runs: {len(candidate_list) * len(args.assets)}")
    print(f"Window: {start.isoformat()} -> {end.isoformat()} (exclusive); "
          f"warm-up: {args.warmup_days} days")
    print("Base: 5bp fee + 2bp slippage per side; stress: 5bp fee + 5bp slippage per side.")
    print("Funding: cached_when_available; absent funding is not fabricated or treated as covered.")

    for instrument in args.assets:
        data_dir = ROOT / ASSET_DIRS[instrument]
        funding_cache = None
        data_cache = {}
        for candidate_id, variant, overlay, pair_id in candidate_list:
            cfg = make_config(candidate_id, variant, overlay, pair_id,
                              instrument, start, end, args.warmup_days)
            try:
                if pair_id not in data_cache:
                    data_cache[pair_id] = E.load_data(cfg, data_dir)
                df, htf = data_cache[pair_id]
                if funding_cache is None:
                    funding_cache = E.load_funding(cfg, data_dir)
                plan = _test_plan(cfg, df, htf, start, end, funding=funding_cache)
                base, _, equity = E.simulate(plan, cfg, funding_cache)
                stress_cfg = copy.deepcopy(cfg)
                stress_cfg["costs"]["fee_per_side"] = 0.0005
                stress_cfg["costs"]["slippage_per_side"] = 0.0005
                stress, _, _ = E.simulate(plan, stress_cfg, funding_cache)
                positive, months = monthly_positive(equity)
                row = {
                    "instrument": instrument, "candidate_id": candidate_id,
                    "variant": variant, "overlay": overlay or "none", "timeframe_pair": pair_id,
                    "entry_timeframe": cfg["data"]["timeframe"],
                    "higher_timeframe": cfg["data"]["higher_timeframe"],
                    "start_utc": start.isoformat(), "end_utc_exclusive": end.isoformat(),
                    "warmup_days": args.warmup_days, "status": "ok", "error": "",
                    "base_net_return": base["net_return"], "base_max_drawdown": base["max_drawdown"],
                    "base_sharpe": base["sharpe"], "base_sortino": base["sortino"],
                    "base_trades": base["trades"], "base_win_rate": base["win_rate"],
                    "base_profit_factor": base["profit_factor"],
                    "base_avg_trade_return": base["avg_trade_return"],
                    "base_avg_bars_held": base["avg_bars_held"], "base_exposure": base["exposure"],
                    "base_total_fees": base["total_fees"], "base_total_funding": base["total_funding"],
                    "base_funding_coverage": base["funding_coverage"],
                    "stress_net_return": stress["net_return"],
                    "stress_max_drawdown": stress["max_drawdown"],
                    "stress_trades": stress["trades"], "stress_profit_factor": stress["profit_factor"],
                    "positive_months": positive, "total_months": months,
                    "data_dir": str(data_dir.relative_to(ROOT)),
                }
                print(f"OK {instrument:15s} {candidate_id:28s} "
                      f"base={base['net_return']!s:>10s} stress={stress['net_return']!s:>10s} "
                      f"dd={base['max_drawdown']!s:>9s} trades={base['trades']}")
            except Exception as exc:  # retain every failure, never silently omit it
                row = {
                    "instrument": instrument, "candidate_id": candidate_id,
                    "variant": variant, "overlay": overlay or "none", "timeframe_pair": pair_id,
                    "entry_timeframe": PAIRS[pair_id]["entry"],
                    "higher_timeframe": PAIRS[pair_id]["higher"],
                    "start_utc": start.isoformat(), "end_utc_exclusive": end.isoformat(),
                    "warmup_days": args.warmup_days, "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}", "data_dir": str(data_dir.relative_to(ROOT)),
                }
                print(f"FAILED {instrument} {candidate_id}: {row['error']}", file=sys.stderr)
            rows.append(row)

    out = Path(args.output) if args.output else (
        ROOT / "results" / f"mtf_ema_rsi_macd_matrix_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.csv"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    successful = sum(row["status"] == "ok" for row in rows)
    failed = len(rows) - successful
    print(f"\nCompleted: {successful}/{len(rows)} successful; failures: {failed}")
    print(f"CSV: {out}")
    if failed:
        print("Failures are retained in the CSV and must be investigated before interpreting the matrix.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
