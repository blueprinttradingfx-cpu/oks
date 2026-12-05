#!/usr/bin/env python3
"""Audit the frozen LSR-01 signal funnel without changing strategy rules."""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lsr01 as L  # noqa: E402
import strategy_engine as E  # noqa: E402
from tools.run_lsr01_baseline import ASSETS, _funding, _load_frames  # noqa: E402

COUNTERS = [
    "4h_bull_regime_bars", "4h_bear_regime_bars",
    "1h_bull_regime_bars", "1h_bear_regime_bars",
    "1h_pivot_available_bars", "1h_retest_events",
    "15m_retest_window_bars", "15m_regime_match_bars",
    "15m_pivot_available_bars", "15m_sweep_reclaim_events",
    "5m_reclaim_event_checks", "5m_relative_volume_pass_checks",
    "5m_atr_ready_checks", "5m_price_break_pass_checks",
    "5m_entry_signals",
]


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
    unknown = sorted(set(args.assets) - set(ASSETS))
    if unknown:
        parser.error(f"unknown assets: {unknown}")

    start = pd.Timestamp(args.start)
    end = pd.Timestamp(args.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end:
        parser.error("--start must be before --end")

    rows = []
    for instrument in args.assets:
        data_dir = ROOT / ASSETS[instrument]
        frames = _load_frames(data_dir, instrument, start, end, args.warmup_days)
        signals, counts = L.build_signals(
            frames, audit_start=start, audit_end=end, return_diagnostics=True
        )
        evaluation = signals.loc[(signals.index >= start) & (signals.index < end)].copy()
        funding = _funding(data_dir, instrument)
        boundaries = pd.DatetimeIndex(list(evaluation.index) + [end])
        cfg = {"costs": {"funding": {"mode": "cached_when_available",
                                      "fallback_rate_per_8h": 0.0}}}
        rates, coverage = E._funding_by_boundary(boundaries, cfg, funding)
        trades, _, _ = L.simulate_portfolio(
            evaluation, funding_rates=rates, funding_coverage=coverage,
            initial_equity=10000.0, fee_per_side=0.0005, slippage_per_side=0.0002,
        )
        row = {
            "instrument": instrument,
            "evaluation_start_utc": start.isoformat(),
            "evaluation_end_utc_exclusive": end.isoformat(),
            "funding_coverage": coverage,
            **{key: int(counts[key]) for key in COUNTERS},
            "portfolio_trades": int(len(trades)),
            "signals_not_executed": int(counts["5m_entry_signals"] - len(trades)),
        }
        rows.append(row)
        print(
            f"{instrument:16s} 4H regimes L/S={counts['4h_bull_regime_bars']}/"
            f"{counts['4h_bear_regime_bars']} | 1H retests={counts['1h_retest_events']} "
            f"(pivot-ready bars={counts['1h_pivot_available_bars']}) | "
            f"15m sweeps={counts['15m_sweep_reclaim_events']} "
            f"(window bars={counts['15m_retest_window_bars']}, "
            f"pivot-ready={counts['15m_pivot_available_bars']}) | "
            f"5m checks={counts['5m_reclaim_event_checks']} "
            f"RVOL-pass={counts['5m_relative_volume_pass_checks']} "
            f"ATR-pass={counts['5m_atr_ready_checks']} "
            f"price-breaks={counts['5m_price_break_pass_checks']} "
            f"signals={counts['5m_entry_signals']} trades={len(trades)}"
        )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = Path(args.output) if args.output else ROOT / "results" / f"lsr01_signal_attrition_{stamp}.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = ["instrument", "evaluation_start_utc", "evaluation_end_utc_exclusive",
              "funding_coverage", *COUNTERS, "portfolio_trades", "signals_not_executed"]
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nLSR-01 signal attrition audit: {len(rows)} assets")
    print(f"CSV: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
