#!/usr/bin/env python3
"""Fold-reset walk-forward validation for profit-lock exit parameters.

Each train and test window is simulated independently from flat with fresh equity.
Signals and ATR are calculated causally using historical candles; the stateful exit
overlay is restarted at each window boundary. This is deliberately a fold-reset
experiment, not a continuous live portfolio simulation across parameter switches.
"""
import copy
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

BASES = {
    "ema_conservative": "strategies/starters_noflat/ema_trend_15m_1h_conservative.yaml",
    "breakout_slow": "strategies/families/breakout_slow.yaml",
    "breakout_conservative": "strategies/families/breakout_conservative.yaml",
}
GRID = [(a, g) for a in (1, 2, 3, 4, 5, 6, 8) for g in (0.25, 0.35, 0.5, 0.65)]
TRAIN, TEST, STEP = 120, 30, 30
LOCK_ATR_PERIOD = 96


def _features(base, df, htf):
    """Calculate causal raw signals and ATR once; no stateful exit is applied here."""
    c = copy.deepcopy(base)
    c["exits"].update(stop_atr=None, trail_atr=None, max_hold_bars=None,
                      giveback_atr=None, giveback_frac=None)
    sig = E.build_signals(df, htf, c)
    period = LOCK_ATR_PERIOD
    atr = E.sg.atr(df["high"], df["low"], df["close"], period).to_numpy(float)
    return sig["raw_target"].to_numpy(int), atr


def _run_window(base, df, raw, atr, a, b, funding, cell, mark=None, margin_spec=None):
    """Run [a,b) from flat. Indicators retain prior history; trade/exit state does not."""
    if b <= a:
        raise ValueError("walk-forward window must contain at least one bar")
    c = copy.deepcopy(base)
    c["exits"]["giveback_atr"] = None if cell is None else float(cell[0])
    if cell is not None:
        c["exits"]["atr_period"] = LOCK_ATR_PERIOD
    c["exits"]["giveback_frac"] = None if cell is None else float(cell[1])
    target = E.sg.apply_exits(
        raw[a:b],
        df["close"].to_numpy(float)[a:b],
        atr[a:b],
        c["exits"]["stop_atr"],
        c["exits"]["trail_atr"],
        c["exits"]["max_hold_bars"],
        c["exits"]["giveback_atr"],
        c["exits"]["giveback_frac"],
    )
    segment = df.iloc[a:b].copy()
    segment["target"] = target
    plan = E.build_positions(segment, c, funding=funding)
    # build_positions shifts within this segment, so its first execution bar is flat.
    return E.simulate(plan, c, funding, mark=mark.loc[segment.index] if mark is not None else None,
                      margin_spec=margin_spec)


def _window_score(metrics):
    dd = abs(float(metrics["max_drawdown"] or 0.0))
    return float(metrics["net_return"] or 0.0) / max(dd, 0.01)


def make_folds(index, train_days=TRAIN, test_days=TEST, step_days=STEP):
    """Return complete (train_start, train_end, test_end) positional folds."""
    if min(train_days, test_days, step_days) <= 0:
        raise ValueError("train_days, test_days and step_days must be positive")
    start, end = index[0], index[-1] + (index[-1] - index[-2] if len(index) > 1 else pd.Timedelta(minutes=15))
    folds = []
    cursor = start
    while cursor + pd.Timedelta(days=train_days + test_days) <= end:
        train_end = cursor + pd.Timedelta(days=train_days)
        test_end = train_end + pd.Timedelta(days=test_days)
        a = int(index.searchsorted(cursor, side="left"))
        b = int(index.searchsorted(train_end, side="left"))
        c = int(index.searchsorted(test_end, side="left"))
        if b > a and c > b:
            folds.append((a, b, c))
        cursor += pd.Timedelta(days=step_days)
    return folds


def _compound_path(fold_curves):
    """Stitch normalized fold equity paths, preserving intra-fold drawdowns."""
    values = [1.0]
    capital = 1.0
    for segment in fold_curves:
        segment = np.asarray(segment, dtype=float)
        if len(segment) < 2 or not np.isfinite(segment).all() or segment[0] <= 0:
            raise ValueError("each fold equity path must have at least two finite points and positive start equity")
        normalized = segment / segment[0]
        values.extend((capital * normalized[1:]).tolist())
        capital = values[-1]
    curve = np.asarray(values, dtype=float)
    dd = curve / np.maximum.accumulate(curve) - 1.0
    return float(curve[-1] - 1.0), float(dd.min())


def evaluate(base, df, htf, funding, grid=GRID, train_days=TRAIN, test_days=TEST, step_days=STEP,
             mark=None, margin_spec=None):
    raw, atr = _features(base, df, htf)
    bar = pd.Timedelta(minutes=E.TF_MINUTES[base["data"]["timeframe"]])
    if len(df.index) < 2 or df.index.has_duplicates or not df.index.is_monotonic_increasing:
        raise E.DataError("walk-forward input index must be unique, ordered and contain at least two bars")
    if df.index.to_series().diff().dropna().ne(bar).any():
        raise E.DataError("walk-forward input contains candle gaps; repair the data before evaluation")
    folds = make_folds(df.index, train_days, test_days, step_days)
    if not folds:
        raise ValueError("not enough data for one complete train/test fold")
    variants = {"walk-forward pick": [], "fixed 4/0.35": [], "no lock": []}
    equity_paths = {"walk-forward pick": [], "fixed 4/0.35": [], "no lock": []}
    details = []
    for fold_no, (a, b, c) in enumerate(folds, 1):
        scores = {}
        for cell in grid:
            m = _run_window(base, df, raw, atr, a, b, funding, cell, mark=mark, margin_spec=margin_spec)[0]
            scores[cell] = _window_score(m)
        best = max(scores, key=scores.get)
        fold = {"fold": fold_no, "train_start": df.index[a].isoformat(),
                "train_end": df.index[b - 1].isoformat(), "test_start": df.index[b].isoformat(),
                "test_end": df.index[c - 1].isoformat(), "chosen_atr": best[0],
                "chosen_giveback_frac": best[1], "train_score": scores[best]}
        for label, cell in (("walk-forward pick", best), ("fixed 4/0.35", (4, 0.35)), ("no lock", None)):
            m, _, eq = _run_window(base, df, raw, atr, b, c, funding, cell, mark=mark, margin_spec=margin_spec)
            variants[label].append(float(m["net_return"] or 0.0))
            equity_paths[label].append(eq["equity"].to_numpy(float))
            fold[label] = {"return": m["net_return"], "max_drawdown": m["max_drawdown"],
                           "trades": m["trades"], "start_equity": float(eq["equity"].iloc[0]),
                           "end_equity": float(eq["equity"].iloc[-1])}
        details.append(fold)
    summary = {}
    for label, returns in variants.items():
        compounded, stitched_dd = _compound_path(equity_paths[label])
        summary[label] = {"folds": len(returns), "compounded_test_return": compounded,
                          "stitched_fold_equity_max_drawdown": stitched_dd,
                          "positive_folds": sum(r > 0 for r in returns)}
    return {"summary": summary, "folds": details}


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--train-days", type=int, default=TRAIN)
    p.add_argument("--test-days", type=int, default=TEST)
    p.add_argument("--step-days", type=int, default=STEP)
    p.add_argument("--output", default="results/giveback_walkforward.csv")
    a = p.parse_args()
    rows = []
    for name, path in BASES.items():
        base = E.load_config(ROOT / path)
        df, htf = E.load_data(base)
        mark = (E.load_mark_data(base, expected_index=df.index)
                if base["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
        margin_spec = (E.load_margin_spec(base) if base["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy"
                       else None)
        result = evaluate(base, df, htf, E.load_funding(base), train_days=a.train_days,
                          test_days=a.test_days, step_days=a.step_days, mark=mark, margin_spec=margin_spec)
        print(f"\n{name}: {len(result['folds'])} fold-reset test windows")
        for label, m in result["summary"].items():
            print(f"  {label:18s} return {m['compounded_test_return'] * 100:7.2f}%  "
                  f"stitched DD {m['stitched_fold_equity_max_drawdown'] * 100:7.2f}%  "
                  f"positive {m['positive_folds']}/{m['folds']}")
            rows.append([name, label, m["compounded_test_return"],
                         m["stitched_fold_equity_max_drawdown"], m["positive_folds"], m["folds"]])
        for f in result["folds"]:
            print(f"  fold {f['fold']}: {f['test_start'][:10]} -> {f['test_end'][:10]} "
                  f"selected {f['chosen_atr']}/{f['chosen_giveback_frac']:.2f}")
    output = ROOT / a.output
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["strategy", "variant", "compounded_test_return",
                    "stitched_fold_equity_max_drawdown", "positive_folds", "folds"])
        w.writerows(rows)


if __name__ == "__main__":
    main()
