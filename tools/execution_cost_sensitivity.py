#!/usr/bin/env python3
"""Run frozen strategies under progressively harsher taker execution-cost assumptions.

Slippage is an all-in adverse price-movement proxy per side, not a measured bid/ask spread.
This OHLC backtest cannot estimate maker non-fills, queue position, partial fills or market impact.
"""
import argparse
import copy
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

STRATEGIES = {
    "ema_conservative_giveback": "strategies/giveback/ema_trend_15m_1h_conservative_noflat.yaml",
    "breakout_slow_giveback": "strategies/giveback/breakout_slow.yaml",
    "breakout_conservative_giveback": "strategies/giveback/breakout_conservative.yaml",
    "ema_conservative_baseline": "strategies/starters_noflat/ema_trend_15m_1h_conservative.yaml",
    "breakout_slow_baseline": "strategies/families/breakout_slow.yaml",
    "breakout_conservative_baseline": "strategies/families/breakout_conservative.yaml",
}
SCENARIOS = [
    ("base_5bp_fee_2bp_slip", 0.0005, 0.0002),
    ("moderate_5bp_fee_5bp_slip", 0.0005, 0.0005),
    ("high_5bp_fee_10bp_slip", 0.0005, 0.0010),
    ("severe_10bp_fee_20bp_slip", 0.0010, 0.0020),
    ("extreme_10bp_fee_30bp_slip", 0.0010, 0.0030),
]


def run_scenario(plan, cfg, funding, fee, slippage, mark=None, margin_spec=None):
    c = copy.deepcopy(cfg)
    c["costs"]["fee_per_side"] = float(fee)
    c["costs"]["slippage_per_side"] = float(slippage)
    return E.simulate(plan, c, funding, mark=mark, margin_spec=margin_spec)[0]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", default=str(E.DATA_DIR))
    p.add_argument("--output", default="results/execution_cost_sensitivity.csv")
    a = p.parse_args()
    rows = []
    for name, relative_path in STRATEGIES.items():
        cfg = E.load_config(ROOT / relative_path)
        plan, funding = E.prepare(cfg, a.data_dir)
        mark = (E.load_mark_data(cfg, a.data_dir, expected_index=plan.index)
                if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
        margin_spec = (E.load_margin_spec(cfg, a.data_dir)
                       if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)
        for scenario, fee, slippage in SCENARIOS:
            m = run_scenario(plan, cfg, funding, fee, slippage, mark=mark, margin_spec=margin_spec)
            row = {
                "strategy": name, "scenario": scenario,
                "fee_per_side": fee, "slippage_per_side": slippage,
                "net_return": m["net_return"], "max_drawdown": m["max_drawdown"],
                "trades": m["trades"], "total_fees": m["total_fees"],
                "total_funding": m["total_funding"], "funding_coverage": m["funding_coverage"],
            }
            rows.append(row)
            print(f"{name:34s} {scenario:30s} return={m['net_return']!s:>9s} "
                  f"maxDD={m['max_drawdown']!s:>9s} trades={m['trades']:4d}")
    output = Path(a.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
