#!/usr/bin/env python3
"""Run the frozen LSR-03 5m/15m/1H/4H baseline across all five perpetual swaps.

This is deliberately separate from fresh_baseline.py: LSR-03 has a custom four-timeframe
signal builder and intrabar portfolio simulator, not the shared close-only YAML path.
No strategy parameters are tuned here.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lsr03 as L  # noqa: E402
import strategy_engine as E  # noqa: E402

ASSETS = {
    "BTC-USDT-SWAP": "data",
    "ETH-USDT-SWAP": "data_eth",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}
TF = {"5m": 5, "15m": 15, "1H": 60, "4H": 240}


def _load_frames(data_dir: Path, instrument: str, start: pd.Timestamp,
                 end: pd.Timestamp, warmup_days: int) -> dict[str, pd.DataFrame]:
    frames = {}
    warmup_start = start - pd.Timedelta(days=warmup_days)
    for timeframe, minutes in TF.items():
        files = E._candle_files(data_dir, instrument, timeframe)
        frame = E._read_candles(files, minutes)
        expected_first = warmup_start
        expected_last = end - pd.Timedelta(minutes=minutes)
        if frame.empty or frame.index[0] > expected_first:
            raise E.DataError(
                f"{timeframe} insufficient warm-up: first={frame.index[0] if len(frame) else None}; "
                f"need candle at or before {expected_first}"
            )
        if expected_last not in frame.index:
            raise E.DataError(f"{timeframe} does not reach final expected candle {expected_last}")
        frame = frame.loc[:expected_last].copy()
        frames[timeframe] = frame
    return frames


def _funding(data_dir: Path, instrument: str) -> pd.Series:
    files = sorted(data_dir.glob(f"{instrument}_funding_*.csv.gz"))
    if not files:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    x = pd.concat([pd.read_csv(f, compression="gzip") for f in files], ignore_index=True)
    x["funding_time_utc"] = pd.to_datetime(x["funding_time_utc"], utc=True)
    column = "realized_rate" if "realized_rate" in x.columns else "funding_rate"
    if column == "funding_rate":
        # This is the repository's documented fallback field, not a realised-rate claim.
        pass
    series = x.set_index("funding_time_utc")[column].astype(float).sort_index()
    if series.index.has_duplicates:
        if series.groupby(level=0).nunique(dropna=False).gt(1).any():
            raise E.DataError("conflicting duplicate funding observations")
        series = series[~series.index.duplicated(keep="last")]
    values = series.to_numpy(float)
    if not np.isfinite(values).all():
        raise E.DataError("funding observations contain non-finite values")
    return series


def _run_one(instrument: str, data_dir: Path, start: pd.Timestamp, end: pd.Timestamp,
             warmup_days: int, fee: float, slip: float) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    frames = _load_frames(data_dir, instrument, start, end, warmup_days)
    all_signals = L.build_signals(frames)
    signals = all_signals.loc[(all_signals.index >= start) & (all_signals.index < end)].copy()
    expected = end - pd.Timedelta(minutes=5)
    if signals.empty or signals.index[0] != start or signals.index[-1] != expected:
        raise E.DataError("5m signal frame does not exactly cover the frozen evaluation window")
    if signals.index.to_series().diff().dropna().ne(pd.Timedelta(minutes=5)).any():
        raise E.DataError("evaluation 5m signal frame contains gaps")
    readiness = ["ema50_4h", "ema200_4h", "atr_1h", "atr_15m", "atr14"]
    first_values = signals.iloc[0][readiness].to_numpy(float)
    first_relvol = float(signals.iloc[0]["relative_volume"])
    if (not np.isfinite(first_values).all() or (first_values <= 0).any()
            or not np.isfinite(first_relvol) or first_relvol < 0):
        raise E.DataError(
            "indicator/volume warm-up is not ready at evaluation start: "
            + str({name: signals.iloc[0][name] for name in readiness + ["relative_volume"]})
        )

    fund = _funding(data_dir, instrument)
    boundary_index = pd.DatetimeIndex(list(signals.index) + [end])
    fund_cfg = {"costs": {"funding": {"mode": "cached_when_available",
                                      "fallback_rate_per_8h": 0.0}}}
    rates, coverage = E._funding_by_boundary(boundary_index, fund_cfg, fund)
    trades, equity, meta = L.simulate_portfolio(
        signals, funding_rates=rates, funding_coverage=coverage,
        initial_equity=10000.0, fee_per_side=fee, slippage_per_side=slip,
    )

    cfg = {
        "strategy_id": "lsr03_15m_choch_trend_continuation_v1",
        "data": {"timeframe": "5m"},
        "risk": {"initial_equity": 10000.0, "margin_model": "none",
                 "maintenance_margin_rate": 0.005},
        "costs": {"funding": {"mode": "cached_when_available"},
                  "liquidation_fee_rate": 0.005},
        "validation": {"out_of_sample_fraction": 0.0},
    }
    metrics = E.summarize(
        cfg, meta["boundary_index"], meta["boundary_prices"],
        equity.equity.to_numpy(float), meta["held"], trades, coverage,
    )
    metrics["funding_note"] = (
        "cached realised_rate when available, otherwise cached funding_rate; missing observations "
        "are not imputed; coverage is measured on the standard 00/08/16 UTC schedule"
    )
    metrics["signal_count"] = int((signals.entry_signal != 0).sum())
    metrics["data_sha256"] = {
        tf: {p.name: E.file_sha256(p) for p in E._candle_files(data_dir, instrument, tf)}
        for tf in TF
    }
    e = pd.Series(equity["equity"].to_numpy(float),
                  index=pd.to_datetime(equity["timestamp"], utc=True))
    month_end = e.resample("MS").last().dropna()
    prior = e.iloc[0]
    monthly = [value / prior - 1.0 for value in month_end]
    metrics["positive_months"] = int(sum(value > 0 for value in monthly))
    metrics["total_months"] = len(monthly)
    return metrics, trades, equity


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-03-02")
    parser.add_argument("--end", default="2026-11-27")
    parser.add_argument("--warmup-days", type=int, default=60)
    parser.add_argument("--assets", nargs="*", default=list(ASSETS))
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.warmup_days <= 0:
        parser.error("--warmup-days must be positive")
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end:
        parser.error("--start must be before --end")
    unknown = sorted(set(args.assets) - set(ASSETS))
    if unknown:
        parser.error(f"unknown assets: {unknown}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (ROOT / "results").mkdir(parents=True, exist_ok=True)
    rows, failures = [], []
    for instrument in args.assets:
        data_dir = ROOT / ASSETS[instrument]
        try:
            base, trades, equity = _run_one(instrument, data_dir, start, end,
                                            args.warmup_days, 0.0005, 0.0002)
            stress, _, _ = _run_one(instrument, data_dir, start, end,
                                    args.warmup_days, 0.0005, 0.0005)
            row = {
                "instrument": instrument, "strategy_id": "lsr03_15m_choch_trend_continuation_v1",
                "start_utc": start.isoformat(), "end_utc_exclusive": end.isoformat(),
                "warmup_days": args.warmup_days, "base_net_return": base["net_return"],
                "base_max_drawdown": base["max_drawdown"], "base_sharpe": base["sharpe"],
                "base_sortino": base["sortino"], "base_trades": base["trades"],
                "base_profit_factor": base["profit_factor"],
                "base_funding_coverage": base["funding_coverage"],
                "base_total_fees": base["total_fees"], "base_total_funding": base["total_funding"],
                "stress_5bp_fee_5bp_slip_net_return": stress["net_return"],
                "signal_count": base["signal_count"],
                "positive_months": base["positive_months"], "total_months": base["total_months"],
                "status": "ok", "error": "",
            }
            rows.append(row)
            (ROOT / "results" / f"lsr03_{instrument.split('-')[0]}_manifest_{stamp}.json").write_text(
                json.dumps({
                    "strategy_id": "lsr03_15m_choch_trend_continuation_v1",
                    "instrument": instrument,
                    "evaluation_start_utc": start.isoformat(),
                    "evaluation_end_utc_exclusive": end.isoformat(),
                    "warmup_days": args.warmup_days,
                    "base_fee_per_side": 0.0005,
                    "base_slippage_per_side": 0.0002,
                    "stress_fee_per_side": 0.0005,
                    "stress_slippage_per_side": 0.0005,
                    "initial_equity": 10000.0,
                    "equity_fraction": 1.0,
                    "leverage": 1.0,
                    "funding_note": base["funding_note"],
                    "data_sha256": base["data_sha256"],
                }, indent=2), encoding="utf-8"
            )
            trades.to_csv(ROOT / "results" / f"lsr03_{instrument.split('-')[0]}_trades_{stamp}.csv", index=False)
            equity.to_csv(ROOT / "results" / f"lsr03_{instrument.split('-')[0]}_equity_{stamp}.csv", index=False)
            print(f"{instrument:16s} net={base['net_return']!s:>9s} "
                  f"dd={base['max_drawdown']!s:>9s} stress={stress['net_return']!s:>9s} "
                  f"trades={base['trades']} signals={base['signal_count']} "
                  f"funding_coverage={base['funding_coverage']}")
        except Exception as exc:  # preserve each asset failure as a row
            error = f"{type(exc).__name__}: {exc}"
            failures.append((instrument, error))
            rows.append({
                "instrument": instrument, "strategy_id": "lsr03_15m_choch_trend_continuation_v1",
                "start_utc": start.isoformat(), "end_utc_exclusive": end.isoformat(),
                "warmup_days": args.warmup_days, "status": "failed", "error": error,
            })
            print(f"FAILED {instrument}: {error}", file=sys.stderr)

    out = Path(args.output) if args.output else ROOT / "results" / f"lsr03_baseline_{stamp}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "instrument", "strategy_id", "start_utc", "end_utc_exclusive", "warmup_days",
        "base_net_return", "base_max_drawdown", "base_sharpe", "base_sortino", "base_trades",
        "base_profit_factor", "base_funding_coverage", "base_total_fees", "base_total_funding",
        "stress_5bp_fee_5bp_slip_net_return", "signal_count", "positive_months",
        "total_months", "status", "error",
    ]
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nLSR-03 baseline: {len(rows) - len(failures)} successful / {len(rows)} attempted")
    print(f"CSV: {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
