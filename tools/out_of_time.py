#!/usr/bin/env python3
"""Run frozen strategies on an unseen period with indicator warm-up kept out of scoring.

Example:
  python tools/out_of_time.py --data-dir data_oot --start 2026-03-01 --end 2026-11-27

The data directory must include at least --warmup-days before --start. Signals/indicators
are calculated on warm-up plus test candles; the test portfolio starts flat at --start,
and only test-period bars contribute to reported performance. Funding is charged only
when cached data is present; missing historical funding is disclosed by the engine.
"""
import argparse
import copy
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

DIRS = ["strategies/starters_noflat", "strategies/families", "strategies/giveback"]
WINNERS = {
    "ema_trend_15m_1h_conservative_noflat_v2", "breakout_slow_v1", "breakout_conservative_v1",
    "ema_trend_15m_1h_conservative_noflat_giveback_v3", "breakout_slow_giveback_v3",
    "breakout_conservative_giveback_v3",
}


def monthly_positive(eq):
    e = pd.Series(eq["equity"].to_numpy(), index=pd.to_datetime(eq["timestamp"], utc=True))
    me = e.resample("MS").last().dropna()
    if me.empty:
        return 0, 0
    prior = e.iloc[0]
    returns = []
    for value in me:
        returns.append(value / prior - 1.0)
        prior = value
    return int(sum(r > 0 for r in returns)), len(returns)


def _test_plan(cfg, df, htf, start, end, funding=None):
    """Warm indicators on pre-test history, but reset stateful exits and execution at test start."""
    raw_cfg = copy.deepcopy(cfg)
    raw_cfg["exits"].update(stop_atr=None, trail_atr=None, max_hold_bars=None,
                            giveback_atr=None, giveback_frac=None)
    signals = E.build_signals(df, htf, raw_cfg)
    mask = (df.index >= start) & (df.index < end)
    positions = [i for i, keep in enumerate(mask) if keep]
    if not positions:
        raise E.DataError(f"no candles in requested test period {start} to {end}")
    a, b = positions[0], positions[-1] + 1
    bar = pd.Timedelta(minutes=E.TF_MINUTES[cfg["data"]["timeframe"]])
    required_start = start - pd.Timedelta(days=cfg["_warmup_days"])
    if df.index[0] > required_start:
        raise E.DataError(
            f"insufficient warm-up: first candle {df.index[0]}; need data at or before "
            f"{required_start + bar}. Fetch more pre-test history or increase --warmup-days."
        )
    if start not in df.index:
        raise E.DataError(f"test start {start} is not an exact candle boundary in the supplied data")
    expected_last = end - bar
    if expected_last not in df.index:
        raise E.DataError(f"test data does not reach the requested end; expected final candle {expected_last}")
    if df.index.to_series().diff().dropna().ne(bar).any():
        raise E.DataError("warm-up/test candles contain gaps; repair the data before out-of-time evaluation")
    htf_bar = pd.Timedelta(minutes=E.TF_MINUTES[cfg["data"]["higher_timeframe"]])
    expected_htf_last = end.floor(f"{int(htf_bar.total_seconds() // 60)}min") - htf_bar
    if htf.empty or htf.index[0] > required_start:
        raise E.DataError(f"insufficient higher-timeframe warm-up: need candles at or before {required_start}")
    if htf.index.to_series().diff().dropna().ne(htf_bar).any():
        raise E.DataError("higher-timeframe warm-up/test candles contain gaps")
    if expected_htf_last not in htf.index:
        raise E.DataError(f"higher-timeframe data does not reach the last completed candle {expected_htf_last}")
    period = int(cfg["exits"]["atr_period"])
    atr = E.sg.atr(df["high"], df["low"], df["close"], period).to_numpy(float)
    c = copy.deepcopy(cfg)
    target = E.sg.apply_exits(
        signals["raw_target"].to_numpy(int)[a:b],
        df["close"].to_numpy(float)[a:b],
        atr[a:b],
        c["exits"]["stop_atr"], c["exits"]["trail_atr"], c["exits"]["max_hold_bars"],
        c["exits"]["giveback_atr"], c["exits"]["giveback_frac"],
    )
    segment = df.iloc[a:b].copy()
    segment["target"] = target
    return E.build_positions(segment, c, funding=funding)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", required=True)
    p.add_argument("--start", required=True, help="test start (UTC, inclusive)")
    p.add_argument("--end", required=True, help="test end (UTC, exclusive)")
    p.add_argument("--inst", default=None, help="override instrument in every config")
    p.add_argument("--warmup-days", type=int, default=60,
                   help="pre-test indicator warm-up required in data-dir (default: 60)")
    a = p.parse_args()
    if a.warmup_days <= 0:
        p.error("--warmup-days must be positive")
    start, end = pd.Timestamp(a.start), pd.Timestamp(a.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end:
        p.error("--start must be before --end")
    rows = []
    for d in DIRS:
        for path in sorted((ROOT / d).glob("*.yaml")):
            cfg = E.load_config(path)
            if a.inst:
                cfg["data"]["instrument"] = a.inst
            cfg["_warmup_days"] = a.warmup_days
            cfg["data"].update(start=(start - pd.Timedelta(days=a.warmup_days)).isoformat(),
                               end=end.isoformat())
            df, htf = E.load_data(cfg, a.data_dir)
            fund = E.load_funding(cfg, a.data_dir)
            plan = _test_plan(cfg, df, htf, start, end, funding=fund)
            mark = (E.load_mark_data(cfg, a.data_dir, expected_index=plan.index)
                    if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
            margin_spec = (E.load_margin_spec(cfg, a.data_dir)
                           if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)
            metrics, _, eq = E.simulate(plan, cfg, fund, mark=mark, margin_spec=margin_spec)
            stress_cfg = copy.deepcopy(cfg)
            stress_cfg["costs"]["fee_per_side"] = 0.0005
            stress_cfg["costs"]["slippage_per_side"] = 0.0005
            stress = E.simulate(plan, stress_cfg, fund, mark=mark, margin_spec=margin_spec)[0]["net_return"]
            positive, months = monthly_positive(eq)
            rows.append((cfg["strategy_id"], metrics, stress, positive, months))
    rows.sort(key=lambda r: -(r[1]["net_return"] if r[1]["net_return"] is not None else -float("inf")))
    print(f"Test period: {start.isoformat()} -> {end.isoformat()} (exclusive end); warm-up: {a.warmup_days} days")
    print(f"{'strategy':40s} {'net%':>7s} {'MDD%':>7s} {'Shrp':>6s} {'trd':>5s} {'stress%':>8s} {'months+':>8s}  winner?")
    for sid, m, stress, pos, n in rows:
        net = m["net_return"] * 100 if m["net_return"] is not None else float("nan")
        dd = m["max_drawdown"] * 100 if m["max_drawdown"] is not None else float("nan")
        stress_pct = stress * 100 if stress is not None else float("nan")
        print(f"{sid:40s} {net:7.1f} {dd:7.1f} "
              f"{(m['sharpe'] if m['sharpe'] is not None else float('nan')):6.2f} {m['trades']:5d} {stress_pct:8.1f} "
              f"{pos:5d}/{n:<2d}  {'<- frozen' if sid in WINNERS else ''}")
    if rows:
        print(f"\nbuy & hold over the same test period: {rows[0][1]['buy_and_hold_return'] * 100:.1f}%")


if __name__ == "__main__":
    sys.exit(main())
