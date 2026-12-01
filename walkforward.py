#!/usr/bin/env python3
"""Walk-forward evaluation of the turnover controls.

For each rolling fold the config is chosen on the TRAIN window only (best after-cost Sharpe, fewer trades on
ties) and then scored on the TEST window that follows it, starting flat with fresh equity. Signals are causal
(EMAs use only past bars), so computing them once on the full series does not leak. Fold scores are stitched
by compounding.
"""
import argparse
import copy
import itertools
import json
import math
import sys
from collections import Counter
from pathlib import Path

import strategy_engine as E

DEFAULT_GRID = {"min_hold_bars": [0, 4, 8, 16, 32], "entry_band": [0.0, 0.0005, 0.001, 0.002, 0.003]}


def make_folds(n, train, test, step):
    """(train_start, test_start, test_end) bar offsets; test starts exactly where train ends."""
    folds, a = [], 0
    while a + train + test <= n:
        folds.append((a, a + train, a + train + test))
        a += step
    return folds


def stitch(returns):
    total = 1.0
    for r in returns:
        total *= 1.0 + r
    return total - 1.0


def _plan(df, htf, cfg, funding=None, **signal_overrides):
    c = copy.deepcopy(cfg)
    c["signals"].update(signal_overrides)
    return c, E.build_positions(E.build_signals(df, htf, c), c, funding=funding)


def run_walk_forward(df, htf, cfg, grid, train, test, step, funding=None, mark=None, margin_spec=None):
    keys = sorted(grid)
    plans = {combo: _plan(df, htf, cfg, funding=funding, **dict(zip(keys, combo)))
             for combo in itertools.product(*(grid[k] for k in keys))}
    base_cfg, base_plan = _plan(df, htf, cfg, funding=funding, entry_band=0.0, min_hold_bars=0)
    out = []
    for a, b, c in make_folds(len(df), train, test, step):
        best, best_key = None, None
        for combo, (cc, plan) in plans.items():
            m, _, _ = E.simulate(plan.iloc[a:b], cc, funding, mark=mark.iloc[a:b] if mark is not None else None, margin_spec=margin_spec)
            sharpe = m["sharpe"] if m["sharpe"] is not None else -math.inf
            key = (sharpe, -m["trades"])
            if best_key is None or key > best_key:
                best, best_key = (combo, m), key
        combo, train_m = best
        cc, plan = plans[combo]
        tm, _, _ = E.simulate(plan.iloc[b:c], cc, funding, mark=mark.iloc[b:c] if mark is not None else None, margin_spec=margin_spec)
        bm, _, _ = E.simulate(base_plan.iloc[b:c], base_cfg, funding, mark=mark.iloc[b:c] if mark is not None else None, margin_spec=margin_spec)
        out.append({
            "train_start": a, "train_end": b, "test_start": b, "test_end": c,
            "test_start_time": df.index[b].isoformat(), "test_end_time": df.index[c - 1].isoformat(),
            "chosen": dict(zip(keys, combo)),
            "train_sharpe": train_m["sharpe"], "train_return": train_m["net_return"],
            "test_return": tm["net_return"], "test_trades": tm["trades"], "test_sharpe": tm["sharpe"],
            "test_max_drawdown": tm["max_drawdown"],
            "baseline_test_return": bm["net_return"], "baseline_test_trades": bm["trades"],
            "test_buy_and_hold": tm["buy_and_hold_return"],
        })
    return out


def summarize(folds):
    return {
        "folds": len(folds),
        "selected_stitched_return": stitch(f["test_return"] for f in folds),
        "baseline_stitched_return": stitch(f["baseline_test_return"] for f in folds),
        "buy_and_hold_stitched_return": stitch(f["test_buy_and_hold"] for f in folds),
        "folds_selected_beats_baseline": sum(f["test_return"] > f["baseline_test_return"] for f in folds),
        "folds_positive": sum(f["test_return"] > 0 for f in folds),
        "chosen_entry_band_counts": dict(Counter(f["chosen"]["entry_band"] for f in folds)),
        "chosen_min_hold_counts": dict(Counter(f["chosen"]["min_hold_bars"] for f in folds)),
    }


def main():
    p = argparse.ArgumentParser(description="Walk-forward selection of entry_band / min_hold_bars")
    p.add_argument("--strategy", default="strategies/ema_trend_15m_1h.yaml")
    p.add_argument("--train-days", type=int, default=120)
    p.add_argument("--test-days", type=int, default=30)
    p.add_argument("--step-days", type=int, default=30)
    p.add_argument("--output-root", default=None)
    a = p.parse_args()
    cfg = E.load_config(a.strategy)
    df, htf = E.load_data(cfg)
    mark = (E.load_mark_data(cfg, expected_index=df.index)
            if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
    per_day = 24 * 60 // E.TF_MINUTES[cfg["data"]["timeframe"]]
    margin_spec = (E.load_margin_spec(cfg) if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy"
                   else None)
    folds = run_walk_forward(df, htf, cfg, DEFAULT_GRID, a.train_days * per_day, a.test_days * per_day,
                             a.step_days * per_day, E.load_funding(cfg), mark=mark, margin_spec=margin_spec)
    print(f"{'test window':23s} {'chosen (hold, band)':>20s} {'trainSh':>8s} {'sel%':>7s} {'base%':>7s} {'B&H%':>7s} {'trades':>6s}")
    for f in folds:
        ch = f"{f['chosen']['min_hold_bars']:>3d}, {f['chosen']['entry_band']:.4f}"
        print(f"{f['test_start_time'][:10]} -> {f['test_end_time'][:10]} {ch:>20s} {f['train_sharpe']:8.2f} "
              f"{f['test_return'] * 100:7.1f} {f['baseline_test_return'] * 100:7.1f} "
              f"{f['test_buy_and_hold'] * 100:7.1f} {f['test_trades']:6d}")
    s = summarize(folds)
    print(f"\nstitched out-of-sample over {s['folds']} folds: selected {s['selected_stitched_return'] * 100:.1f}%  "
          f"baseline {s['baseline_stitched_return'] * 100:.1f}%  buy&hold {s['buy_and_hold_stitched_return'] * 100:.1f}%")
    print(f"selected beat baseline in {s['folds_selected_beats_baseline']}/{s['folds']} folds; "
          f"positive in {s['folds_positive']}/{s['folds']}")
    print(f"entry_band picks: {s['chosen_entry_band_counts']}   min_hold picks: {s['chosen_min_hold_counts']}")
    root = Path(a.output_root) if a.output_root else Path(__file__).resolve().parent / "results"
    out = root / cfg["strategy_id"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "walk_forward.json").write_text(json.dumps({"summary": s, "folds": folds}, indent=2, allow_nan=False))


if __name__ == "__main__":
    sys.exit(main())
