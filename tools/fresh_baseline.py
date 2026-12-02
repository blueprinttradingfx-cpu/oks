#!/usr/bin/env python3
"""Run a clean, fixed cross-asset baseline for every shipped strategy.

No parameters are selected or changed. Every strategy is evaluated on the same UTC
interval and asset universe. Historical result files are not deleted; this writes a
new, timestamped baseline artifact.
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

DEFAULT_ASSETS = {
    "BTC-USDT-SWAP": "data",
    "ETH-USDT-SWAP": "data_eth",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}


def _monthly_positive(eq: pd.DataFrame) -> tuple[int, int]:
    e = pd.Series(eq["equity"].to_numpy(), index=pd.to_datetime(eq["timestamp"], utc=True))
    month_end = e.resample("MS").last().dropna()
    if month_end.empty:
        return 0, 0
    prior = e.iloc[0]
    returns = []
    for value in month_end:
        returns.append(value / prior - 1.0)
        prior = value
    return sum(x > 0 for x in returns), len(returns)


def _metric(row: dict, key: str) -> str | float | int | None:
    value = row.get(key)
    if isinstance(value, (float, int)) and pd.isna(value):
        return None
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-03-02", help="UTC test start inclusive")
    parser.add_argument("--end", default="2026-11-27", help="UTC test end exclusive")
    parser.add_argument("--warmup-days", type=int, default=60)
    parser.add_argument("--assets", nargs="*", default=list(DEFAULT_ASSETS),
                        help="subset of exact instrument IDs from the built-in data map")
    parser.add_argument("--output", default=None, help="optional CSV output path")
    args = parser.parse_args()

    if args.warmup_days <= 0:
        parser.error("--warmup-days must be positive")
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end:
        parser.error("--start must be before --end")
    unknown = sorted(set(args.assets) - set(DEFAULT_ASSETS))
    if unknown:
        parser.error(f"unknown assets: {unknown}; available: {sorted(DEFAULT_ASSETS)}")

    strategy_paths = sorted((ROOT / "strategies").rglob("*.yaml"))
    if not strategy_paths:
        print("No strategy YAML files found in the registered strategy directories.", file=sys.stderr)
        return 2

    rows: list[dict] = []
    failures: list[dict] = []
    for instrument in args.assets:
        data_dir = ROOT / DEFAULT_ASSETS[instrument]
        for path in strategy_paths:
            try:
                cfg = E.load_config(path)
                # Normalize transaction costs so every strategy receives the same baseline assumptions.
                cfg["costs"]["fee_per_side"] = 0.0005
                cfg["costs"]["slippage_per_side"] = 0.0002
                cfg["costs"]["funding"]["mode"] = "cached_when_available"
                cfg["costs"]["funding"]["fallback_rate_per_8h"] = 0.0
                cfg["execution"]["flat_before_funding"]["enabled"] = False
                cfg["execution"]["leverage"] = 1
                cfg["risk"]["equity_fraction"] = 1.0
                cfg["risk"]["initial_equity"] = 10000.0
                cfg["risk"]["margin_model"] = "none"
                cfg["data"]["instrument"] = instrument
                cfg["_warmup_days"] = args.warmup_days
                cfg["data"].update(
                    start=(start - pd.Timedelta(days=args.warmup_days)).isoformat(),
                    end=end.isoformat(),
                )
                df, htf = E.load_data(cfg, data_dir)
                funding = E.load_funding(cfg, data_dir)
                plan = _test_plan(cfg, df, htf, start, end, funding=funding)
                mark = (E.load_mark_data(cfg, data_dir, expected_index=plan.index)
                        if cfg["risk"]["margin_model"] in {
                            "fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"
                        } else None)
                margin_spec = (E.load_margin_spec(cfg, data_dir)
                               if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)

                base, _, equity = E.simulate(plan, cfg, funding, mark=mark, margin_spec=margin_spec)
                stress_cfg = copy.deepcopy(cfg)
                stress_cfg["costs"]["fee_per_side"] = 0.0005
                stress_cfg["costs"]["slippage_per_side"] = 0.0005
                stress, _, _ = E.simulate(plan, stress_cfg, funding, mark=mark, margin_spec=margin_spec)
                positive_months, total_months = _monthly_positive(equity)
                rows.append({
                    "instrument": instrument,
                    "strategy_id": cfg["strategy_id"],
                    "strategy_file": str(path.relative_to(ROOT)),
                    "start_utc": start.isoformat(),
                    "end_utc_exclusive": end.isoformat(),
                    "warmup_days": args.warmup_days,
                    "base_net_return": _metric(base, "net_return"),
                    "base_max_drawdown": _metric(base, "max_drawdown"),
                    "base_sharpe": _metric(base, "sharpe"),
                    "base_sortino": _metric(base, "sortino"),
                    "base_trades": _metric(base, "trades"),
                    "base_profit_factor": _metric(base, "profit_factor"),
                    "base_funding_coverage": _metric(base, "funding_coverage"),
                    "base_total_fees": _metric(base, "total_fees"),
                    "stress_5bp_fee_5bp_slip_net_return": _metric(stress, "net_return"),
                    "positive_months": positive_months,
                    "total_months": total_months,
                    "data_dir": str(data_dir.relative_to(ROOT)),
                    "status": "ok",
                    "error": "",
                })
                print(f"{instrument:16s} {cfg['strategy_id']:42s} "
                      f"net={base['net_return']!s:>9s} dd={base['max_drawdown']!s:>9s} "
                      f"stress={stress['net_return']!s:>9s} trades={base['trades']}")
            except Exception as exc:  # isolate one strategy/asset failure; never hide it
                failures.append({"instrument": instrument, "strategy_file": str(path.relative_to(ROOT)),
                                 "error": f"{type(exc).__name__}: {exc}"})
                rows.append({
                    "instrument": instrument, "strategy_id": path.stem,
                    "strategy_file": str(path.relative_to(ROOT)),
                    "start_utc": start.isoformat(), "end_utc_exclusive": end.isoformat(),
                    "warmup_days": args.warmup_days, "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                })
                print(f"FAILED {instrument} {path.name}: {type(exc).__name__}: {exc}", file=sys.stderr)

    out = Path(args.output) if args.output else (
        ROOT / "results" / f"fresh_baseline_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.csv"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "instrument", "strategy_id", "strategy_file", "start_utc", "end_utc_exclusive",
        "warmup_days", "base_net_return", "base_max_drawdown", "base_sharpe", "base_sortino",
        "base_trades", "base_profit_factor", "base_funding_coverage", "base_total_fees",
        "stress_5bp_fee_5bp_slip_net_return", "positive_months", "total_months",
        "data_dir", "status", "error",
    ]
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    ok = sum(row.get("status") == "ok" for row in rows)
    print(f"\nBaseline rows: {ok} successful / {len(rows)} attempted; failures: {len(failures)}")
    print(f"CSV: {out}")
    if failures:
        print("Failures are retained in the CSV; do not interpret missing rows as strategy failures.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
