#!/usr/bin/env python3
"""Sensitivity grid for the profit-lock exit (exits.giveback_atr x exits.giveback_frac) on the three passers.

ATR(96) is the average 15m bar range (about 0.28% of price), so a 4 ATR trigger is roughly a +1.1% move.
28 cells x 3 strategies = 84 trials on one instrument and one year, and the idea was chosen after looking at
earlier results: read the SHAPE of the grid (is there a plateau?), not the best cell. The shipped setting (4 / 0.35)
is a central cell, not the best. Untested script; writes results/giveback_grid.csv."""
import copy
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

BASES = {"ema_conservative": "strategies/starters_noflat/ema_trend_15m_1h_conservative.yaml",
         "breakout_slow": "strategies/families/breakout_slow.yaml",
         "breakout_conservative": "strategies/families/breakout_conservative.yaml"}
TRIGGERS = [1, 2, 3, 4, 5, 6, 8]
FRACS = [0.25, 0.35, 0.50, 0.65]


def main():
    rows = []
    for name, path in BASES.items():
        base = E.load_config(ROOT / path)
        df, htf = E.load_data(base)
        fund = E.load_funding(base)
        mark = (E.load_mark_data(base, expected_index=df.index)
                if base["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
        margin_spec = (E.load_margin_spec(base)
                       if base["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)
        cells = [("baseline", None, None)] + [("lock", a, g) for a in TRIGGERS for g in FRACS]
        print(f"\n{name}\n  {'trigger':>7s} {'give%':>6s} {'net%':>7s} {'MDD%':>7s} {'IS%':>7s} {'OOS%':>7s} {'stress%':>8s}")
        for kind, a, g in cells:
            c = copy.deepcopy(base)
            if kind == "lock":
                c["exits"].update(atr_period=96, giveback_atr=float(a), giveback_frac=g)
            plan = E.build_positions(E.build_signals(df, htf, c), c, funding=fund)
            m = E.simulate(plan, c, fund, mark=mark, margin_spec=margin_spec)[0]
            s = copy.deepcopy(c)
            s["costs"]["fee_per_side"] = s["costs"]["slippage_per_side"] = 0.0005
            st = E.simulate(plan, s, fund, mark=mark, margin_spec=margin_spec)[0]
            rows.append([name, a if a else "", g if g else "", round(m["net_return"], 4), round(m["max_drawdown"], 4),
                         round(m["in_sample"]["net_return"], 4), round(m["out_of_sample"]["net_return"], 4),
                         round(st["net_return"], 4), m["trades"]])
            print(f"  {a if a else 'base':>7} {g*100 if g else 0:6.0f} {m['net_return']*100:7.1f} {m['max_drawdown']*100:7.1f} "
                  f"{m['in_sample']['net_return']*100:7.1f} {m['out_of_sample']['net_return']*100:7.1f} {st['net_return']*100:8.1f}")
    with open(ROOT / "results" / "giveback_grid.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["strategy", "trigger_atr", "giveback_frac", "net", "maxdd", "in_sample", "out_of_sample", "stress", "trades"])
        w.writerows(rows)


if __name__ == "__main__":
    main()
