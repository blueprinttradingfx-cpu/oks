#!/usr/bin/env python3
"""Walk-forward check of the profit-lock settings: on each rolling window pick (giveback_atr, giveback_frac) from the 28-cell grid
using ONLY the train window (best return / max drawdown), then score the next unseen test window with that pick. Compared with the
fixed shipped cell (4 / 0.35) and with no lock, over the same concatenated test windows. 120d train / 30d test / 30d step.
Each cell's equity curve comes from one full-period run (a trade's lock logic depends only on its own price path), and windows are
sliced from it. Untested script; writes results/giveback_walkforward.csv."""
import copy
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

BASES = {"ema_conservative": "strategies/starters_noflat/ema_trend_15m_1h_conservative.yaml",
         "breakout_slow": "strategies/families/breakout_slow.yaml",
         "breakout_conservative": "strategies/families/breakout_conservative.yaml"}
GRID = [(a, g) for a in (1, 2, 3, 4, 5, 6, 8) for g in (0.25, 0.35, 0.5, 0.65)]
TRAIN, TEST, STEP = 120, 30, 30


def curve(base, df, htf, fund, cell):
    c = copy.deepcopy(base)
    if cell:
        c["exits"].update(atr_period=96, giveback_atr=float(cell[0]), giveback_frac=cell[1])
    plan = E.build_positions(E.build_signals(df, htf, c), c)
    _, _, eq = E.simulate(plan, c, fund)
    return pd.Series(eq["equity"].to_numpy(), index=pd.to_datetime(eq["timestamp"], utc=True))


def window(eq, a, b):
    w = eq[(eq.index >= a) & (eq.index < b)]
    return float(w.iloc[-1] / w.iloc[0] - 1), float((w / w.cummax() - 1).min())


def main():
    out = []
    for name, path in BASES.items():
        base = E.load_config(ROOT / path)
        df, htf = E.load_data(base)
        fund = E.load_funding(base)
        eqs = {cell: curve(base, df, htf, fund, cell) for cell in [None] + GRID}
        t0, t1 = eqs[None].index[0], eqs[None].index[-1]
        picks, rets = [], {"walk-forward pick": [], "fixed 4/0.35": [], "no lock": []}
        start = t0
        while start + pd.Timedelta(days=TRAIN + TEST) <= t1:
            tr_a, tr_b = start, start + pd.Timedelta(days=TRAIN)
            te_b = tr_b + pd.Timedelta(days=TEST)
            score = {}
            for cell in GRID:
                r, dd = window(eqs[cell], tr_a, tr_b)
                score[cell] = r / max(abs(dd), 0.01)
            best = max(score, key=score.get)
            picks.append(best)
            rets["walk-forward pick"].append(window(eqs[best], tr_b, te_b))
            rets["fixed 4/0.35"].append(window(eqs[(4, 0.35)], tr_b, te_b))
            rets["no lock"].append(window(eqs[None], tr_b, te_b))
            start += pd.Timedelta(days=STEP)
        print(f"\n{name}: {len(picks)} test windows; picks (trigger/give%): " + ", ".join(f"{a}/{int(g*100)}" for a, g in picks))
        for lab, rs in rets.items():
            comp = np.prod([1 + r for r, _ in rs]) - 1
            worst = min(d for _, d in rs)
            print(f"  {lab:18s} compounded test return {comp*100:6.1f}%   worst in-window drawdown {worst*100:6.1f}%   windows+ {sum(r > 0 for r, _ in rs)}/{len(rs)}")
            out.append([name, lab, round(comp, 4), round(worst, 4), sum(r > 0 for r, _ in rs), len(rs)])
    with open(ROOT / "results" / "giveback_walkforward.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["strategy", "variant", "compounded_test_return", "worst_window_drawdown", "windows_positive", "windows"])
        w.writerows(out)


if __name__ == "__main__":
    main()
