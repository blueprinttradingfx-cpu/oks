#!/usr/bin/env python3
"""Month-by-month net return (marked to market, compounding restarted each month) for strategy folders.
Shows whether a year-end total came from one regime. Untested script; writes results/monthly_stability.csv."""
import csv
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402


def monthly(path):
    c = E.load_config(path)
    plan, fund = E.prepare(c)
    m, _, eq = E.simulate(plan, c, fund)
    e = pd.Series(eq["equity"].to_numpy(), index=pd.to_datetime(eq["timestamp"], utc=True))
    month_end = e.resample("MS").last()
    start = pd.concat([pd.Series([e.iloc[0]], index=[month_end.index[0] - pd.offsets.MonthBegin(1)]), month_end.iloc[:-1]])
    r = pd.Series(month_end.to_numpy() / start.to_numpy() - 1, index=month_end.index)
    return c["strategy_id"], r


def main(dirs):
    rows = []
    for d in dirs:
        for p in sorted((ROOT / d).glob("*.yaml")):
            sid, r = monthly(p)
            rows.append((sid, r))
    out = ROOT / "results" / "monthly_stability.csv"
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["strategy"] + [t.strftime("%Y-%m") for t in rows[0][1].index])
        for sid, r in rows:
            w.writerow([sid] + [round(float(x), 4) for x in r])
    print(f"{'strategy':40s} {'+mo':>4s} {'worst%':>7s} {'best%':>7s}   monthly % (Jan..Nov)")
    for sid, r in rows:
        print(f"{sid:40s} {int((r > 0).sum()):2d}/{len(r)} {r.min()*100:7.1f} {r.max()*100:7.1f}   " + " ".join(f"{x*100:5.0f}" for x in r))


if __name__ == "__main__":
    main(sys.argv[1:] or ["strategies/starters_noflat", "strategies/families"])
