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
    mark = (E.load_mark_data(c, expected_index=plan.index)
            if c["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
    margin_spec = E.load_margin_spec(c) if c["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None
    m, _, eq = E.simulate(plan, c, fund, mark=mark, margin_spec=margin_spec)
    e = pd.Series(eq["equity"].to_numpy(), index=pd.to_datetime(eq["timestamp"], utc=True))
    month_end = e.resample("MS").last()
    start = pd.concat([pd.Series([e.iloc[0]], index=[month_end.index[0] - pd.offsets.MonthBegin(1)]), month_end.iloc[:-1]])
    r = pd.Series(month_end.to_numpy() / start.to_numpy() - 1, index=month_end.index)
    return c["strategy_id"], r


def main(dirs, out_name="monthly_stability.csv"):
    rows = []
    for d in dirs:
        for p in sorted((ROOT / d).glob("*.yaml")):
            sid, r = monthly(p)
            rows.append((sid, r))
    out = ROOT / "results" / out_name
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["strategy"] + [t.strftime("%Y-%m") for t in rows[0][1].index])
        for sid, r in rows:
            w.writerow([sid] + [round(float(x), 4) for x in r])
    print(f"{'strategy':40s} {'+mo':>4s} {'worst%':>7s} {'best%':>7s}   monthly % (Jan..Nov)")
    for sid, r in rows:
        print(f"{sid:40s} {int((r > 0).sum()):2d}/{len(r)} {r.min()*100:7.1f} {r.max()*100:7.1f}   " + " ".join(f"{x*100:5.0f}" for x in r))


if __name__ == "__main__":
    args = sys.argv[1:]
    out_name = "monthly_stability.csv"
    if "--out" in args:                      # e.g. --out monthly_stability_giveback.csv strategies/giveback
        k = args.index("--out")
        out_name = args[k + 1]
        args = args[:k] + args[k + 2:]
    main(args or ["strategies/starters_noflat", "strategies/families"], out_name)
