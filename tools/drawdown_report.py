#!/usr/bin/env python3
"""Drawdown profile per strategy: depth, dates, recovery, time underwater, intrabar-adjusted worst case.

The engine marks equity at bar opens, so adverse moves inside a bar are invisible. The intrabar column re-marks each
held bar at its low (longs) or high (shorts) using the trade's fixed unit size. Untested script."""
import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

DEFAULT = {"ema_conservative": "strategies/starters_noflat/ema_trend_15m_1h_conservative.yaml",
           "breakout_slow": "strategies/families/breakout_slow.yaml",
           "breakout_conservative": "strategies/families/breakout_conservative.yaml"}
GIVEBACK = {"ema_conservative+lock": "strategies/giveback/ema_trend_15m_1h_conservative_noflat.yaml",
            "breakout_slow+lock": "strategies/giveback/breakout_slow.yaml",
            "breakout_conservative+lock": "strategies/giveback/breakout_conservative.yaml"}


def episode(eq):
    """Deepest drawdown: (depth, peak_ts, trough_ts, recovery_ts or None)."""
    peak = eq.cummax()
    dd = eq / peak - 1
    trough = dd.idxmin()
    peak_ts = eq.loc[:trough].idxmax()
    after = eq.loc[trough:]
    rec = after[after >= eq.loc[peak_ts]]
    return float(dd.min()), peak_ts, trough, (rec.index[0] if len(rec) else None)


def underwater_runs(eq):
    under = eq < eq.cummax()
    runs, start = [], None
    for ts, u in under.items():
        if u and start is None:
            start = ts
        if not u and start is not None:
            runs.append((start, ts))
            start = None
    if start is not None:
        runs.append((start, eq.index[-1]))
    return runs


def intrabar_mdd(plan, trades, eq_open):
    """Worst drawdown when each held bar is marked at its adverse extreme."""
    idx = plan.index
    adverse = eq_open.iloc[:-1].copy()
    pos_idx = {t: i for i, t in enumerate(idx)}
    for _, t in trades.iterrows():
        a, b = pos_idx[pd.Timestamp(t["entry_time"])], pos_idx.get(pd.Timestamp(t["exit_time"]), len(idx))
        units = t["notional"] / t["entry_price"]
        for j in range(a, min(b, len(idx))):
            px = plan["low"].iat[j] if t["side"] == "long" else plan["high"].iat[j]
            sgn = 1 if t["side"] == "long" else -1
            adverse.iat[j] = eq_open.iat[j] + sgn * units * (px - plan["open"].iat[j])
    peak = eq_open.cummax().iloc[:-1]
    return float(min((adverse / peak - 1).min(), 0.0))


def report(name, path):
    cfg = E.load_config(ROOT / path)
    plan, fund = E.prepare(cfg)
    mark = (E.load_mark_data(cfg, expected_index=plan.index)
            if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
    margin_spec = E.load_margin_spec(cfg) if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None
    m, trades, eqdf = E.simulate(plan, cfg, fund, mark=mark, margin_spec=margin_spec)
    eq = pd.Series(eqdf["equity"].to_numpy(), index=pd.to_datetime(eqdf["timestamp"], utc=True))
    depth, pk, tr, rec = episode(eq)
    runs = underwater_runs(eq)
    longest = max(runs, key=lambda r: r[1] - r[0])
    dd = eq / eq.cummax() - 1
    stress = copy.deepcopy(cfg)
    stress["costs"]["fee_per_side"] = stress["costs"]["slippage_per_side"] = 0.0005
    ms = E.simulate(plan, stress, fund, mark=mark, margin_spec=margin_spec)[0]
    daily = eq.resample("1D").last()
    ulcer = float(np.sqrt(((daily / daily.cummax() - 1) * 100).pow(2).mean()))
    print(f"\n{name}  (net {m['net_return']*100:+.1f}%)")
    print(f"  max drawdown (open-marked)   {depth*100:6.1f}%   peak {pk:%b %d} -> trough {tr:%b %d} "
          f"({(tr-pk).days} d)  recovered: {('%s (%d d after trough)' % (f'{rec:%b %d}', (rec-tr).days)) if rec is not None else 'NOT by end of data'}")
    print(f"  intrabar-adjusted max DD     {intrabar_mdd(plan, trades, eq)*100:6.1f}%")
    print(f"  max DD at 5+5 bp stress      {ms['max_drawdown']*100:6.1f}%")
    print(f"  longest time under a prior peak  {(longest[1]-longest[0]).days} d  ({longest[0]:%b %d} -> {longest[1]:%b %d})")
    print(f"  time >=10% below peak  {(dd <= -0.10).mean()*100:4.0f}%   >=20%: {(dd <= -0.20).mean()*100:4.0f}%   "
          f"ulcer index {ulcer:.1f}   drawdown at end of data {dd.iloc[-1]*100:.1f}%")
    return depth


def buy_and_hold():
    cfg = E.load_config(ROOT / DEFAULT["ema_conservative"])
    df, _ = E.load_data(cfg)
    p = df["open"]
    depth, pk, tr, rec = episode(p)
    print(f"\nbuy & hold BTC (same period): max drawdown {depth*100:.1f}%  peak {pk:%b %d} -> trough {tr:%b %d}  "
          f"recovered: {'yes' if rec is not None else 'NOT by end of data'}; end-of-data drawdown {(p.iloc[-1]/p.cummax().iloc[-1]-1)*100:.1f}%")


if __name__ == "__main__":
    for n, p in (GIVEBACK if "--giveback" in sys.argv[1:] else DEFAULT).items():     # --giveback: v3 profit-lock configs
        report(n, p)
    buy_and_hold()
