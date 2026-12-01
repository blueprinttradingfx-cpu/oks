#!/usr/bin/env python3
"""Run the FROZEN strategies on a period they have never seen. No parameters are changed.

    python tools/out_of_time.py --data-dir data_oot --start 2025-01-01 --end 2026-01-01
    python tools/out_of_time.py --data-dir data_eth --start 2026-01-01 --end 2026-11-27 --inst ETH-USDT-SWAP   # 2nd instrument

``--inst`` swaps the instrument in every config (data files must exist for it; ``okx_fetch.py --inst``). The v3
profit-lock strategies (strategies/giveback) run alongside their v2 baselines so the two can be compared directly.

Funding is not available for old periods, so none is charged (a small optimistic bias for net-long exposure in
positive-funding regimes; the 2026 results showed funding worth about +0.2 point). Untested script; smoke-tested by
re-running the 2026 data, where it must reproduce the known numbers."""
import argparse
import copy
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

DIRS = ["strategies/starters_noflat", "strategies/families", "strategies/giveback"]
WINNERS = {"ema_trend_15m_1h_conservative_noflat_v2", "breakout_slow_v1", "breakout_conservative_v1",
           "ema_trend_15m_1h_conservative_noflat_giveback_v3", "breakout_slow_giveback_v3", "breakout_conservative_giveback_v3"}


def monthly_positive(eq):
    e = pd.Series(eq["equity"].to_numpy(), index=pd.to_datetime(eq["timestamp"], utc=True))
    me = e.resample("MS").last()
    start = pd.concat([pd.Series([e.iloc[0]], index=[me.index[0] - pd.offsets.MonthBegin(1)]), me.iloc[:-1]])
    r = me.to_numpy() / start.to_numpy() - 1
    return int((r > 0).sum()), len(r)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--inst", default=None, help="override data.instrument in every config (e.g. ETH-USDT-SWAP)")
    a = p.parse_args()
    rows = []
    for d in DIRS:
        for path in sorted((ROOT / d).glob("*.yaml")):
            cfg = E.load_config(path)
            if a.inst:
                cfg["data"]["instrument"] = a.inst
            cfg["data"].update(start=pd.Timestamp(a.start, tz="UTC").isoformat(), end=pd.Timestamp(a.end, tz="UTC").isoformat())
            plan, fund = E.prepare(cfg, a.data_dir)
            m, _, eq = E.simulate(plan, cfg, fund)
            st = copy.deepcopy(cfg)
            st["costs"]["fee_per_side"] = st["costs"]["slippage_per_side"] = 0.0005
            ms = E.simulate(plan, st, fund)[0]
            pos, n = monthly_positive(eq)
            rows.append((cfg["strategy_id"], m, ms["net_return"], pos, n))
    rows.sort(key=lambda r: -r[1]["net_return"])
    print(f"{'strategy':40s} {'net%':>7s} {'MDD%':>7s} {'Shrp':>6s} {'trd':>5s} {'stress%':>8s} {'months+':>8s}  winner?")
    for sid, m, stress, pos, n in rows:
        print(f"{sid:40s} {m['net_return']*100:7.1f} {m['max_drawdown']*100:7.1f} "
              f"{(m['sharpe'] if m['sharpe'] is not None else float('nan')):6.2f} {m['trades']:5d} {stress*100:8.1f} "
              f"{pos:5d}/{n:<2d}  {'<- frozen' + (' + lock' if 'giveback' in sid else '') if sid in WINNERS else ''}")
    print(f"\nbuy & hold over the same period: {rows[0][1]['buy_and_hold_return']*100:.1f}%")


if __name__ == "__main__":
    main()
