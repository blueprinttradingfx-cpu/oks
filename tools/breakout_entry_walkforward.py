#!/usr/bin/env python3
"""Walk-forward entry-parameter study for the frozen BTC breakout-slow profit-lock benchmark.

The benchmark YAML is never modified. Entry lookback, exit lookback, higher-timeframe EMA
pair and volume confirmation are selected on each training fold only. The profit lock stays
fixed at the already-studied 4 ATR / 35% giveback setting; it is deliberately not retuned.
All selected and fixed-benchmark test folds are reported at base and 5bp fee + 5bp slippage assumptions.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402
from tools.giveback_walkforward import make_folds, _compound_path  # noqa: E402

BENCHMARK = "strategies/giveback/breakout_slow.yaml"
ASSETS = {
    "BTC-USDT-SWAP": "data",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}
ENTRY_LOOKBACKS = (72, 96, 120)
EXIT_LOOKBACKS = (24, 48, 72)
HTF_PAIRS = ((40, 160), (50, 200), (60, 240))
VOLUME_MULTS = (0.0, 1.2)
LOCK_ATR = 4.0
LOCK_FRAC = 0.35
LOCK_PERIOD = 96
TRAIN_DAYS, TEST_DAYS, STEP_DAYS = 120, 30, 30


def candidate_grid():
    """Small, predeclared grid; invalid exit > entry combinations are excluded."""
    return [
        {"lookback": entry, "exit_lookback": exit_, "htf_fast": fast,
         "htf_slow": slow, "volume_mult": volume}
        for entry in ENTRY_LOOKBACKS
        for exit_ in EXIT_LOOKBACKS if exit_ <= entry
        for fast, slow in HTF_PAIRS
        for volume in VOLUME_MULTS
    ]


def apply_candidate(base, candidate):
    cfg = copy.deepcopy(base)
    cfg["signals"]["lookback"] = int(candidate["lookback"])
    cfg["signals"]["exit_lookback"] = int(candidate["exit_lookback"])
    cfg["signals"]["volume_window"] = 20
    cfg["signals"]["volume_mult"] = float(candidate["volume_mult"])
    cfg["signals"]["higher_timeframe"]["fast_ema"] = int(candidate["htf_fast"])
    cfg["signals"]["higher_timeframe"]["slow_ema"] = int(candidate["htf_slow"])
    return cfg


def training_score(metrics, min_trades=3, max_drawdown=0.30):
    """Reject non-positive/undertraded/high-DD candidates; otherwise reward return per DD."""
    net = float(metrics["net_return"] or 0.0)
    dd = abs(float(metrics["max_drawdown"] or 0.0))
    trades = int(metrics["trades"])
    if net <= 0 or trades < min_trades or dd > max_drawdown:
        return -1.0e9
    return net / max(dd, 0.01)


def select_candidate(scored, fallback_spec):
    """Choose the best eligible training candidate, or retain the fixed benchmark if none qualify."""
    eligible = [item for item in scored if item[0] > -1.0e8]
    if not eligible:
        fallback = next(item for item in scored if item[1] == fallback_spec)
        return (fallback[1], fallback[2], fallback[3], fallback[4], fallback[0], "benchmark_fallback_no_valid_training_candidate")
    eligible.sort(key=lambda x: (x[0], -abs(float(x[4]["max_drawdown"] or 0.0)),
                                 int(x[4]["trades"])), reverse=True)
    score, spec, cfg, raw, metrics = eligible[0]
    return spec, cfg, raw, metrics, score, "optimized_training_pick"


def run_window(cfg, df, raw, atr, start, end, funding, stress=False, use_profit_lock=True):
    """Run one flat-reset [start,end) slice with causal precomputed signals."""
    if end <= start:
        raise ValueError("empty evaluation window")
    c = copy.deepcopy(cfg)
    c["exits"]["giveback_atr"] = LOCK_ATR if use_profit_lock else None
    c["exits"]["giveback_frac"] = LOCK_FRAC if use_profit_lock else None
    c["exits"]["atr_period"] = LOCK_PERIOD
    target = E.sg.apply_exits(
        raw[start:end], df["close"].to_numpy(float)[start:end], atr[start:end],
        c["exits"]["stop_atr"], c["exits"]["trail_atr"], c["exits"]["max_hold_bars"],
        c["exits"]["giveback_atr"], c["exits"]["giveback_frac"],
    )
    segment = df.iloc[start:end].copy()
    segment["target"] = target
    plan = E.build_positions(segment, c, funding=funding)
    if stress:
        c["costs"]["fee_per_side"] = 0.0005
        c["costs"]["slippage_per_side"] = 0.0005
    return E.simulate(plan, c, funding)


def prepare_asset(instrument, data_dir, train_days, test_days, step_days):
    base = E.load_config(ROOT / BENCHMARK)
    base["data"]["instrument"] = instrument
    df, htf = E.load_data(base, ROOT / data_dir)
    funding = E.load_funding(base, ROOT / data_dir)
    bar = pd.Timedelta(minutes=E.TF_MINUTES[base["data"]["timeframe"]])
    if len(df.index) < 2 or df.index.has_duplicates or not df.index.is_monotonic_increasing:
        raise E.DataError("input index must be unique, ordered and contain at least two bars")
    if df.index.to_series().diff().dropna().ne(bar).any():
        raise E.DataError("input candles contain gaps; repair the data before optimization")
    folds = make_folds(df.index, train_days, test_days, step_days)
    if not folds:
        raise ValueError(f"{instrument}: insufficient data for a complete train/test fold")
    atr = E.sg.atr(df["high"], df["low"], df["close"], LOCK_PERIOD).to_numpy(float)
    candidates = []
    for spec in candidate_grid():
        cfg = apply_candidate(base, spec)
        raw_cfg = copy.deepcopy(cfg)
        raw_cfg["exits"].update(stop_atr=None, trail_atr=None, max_hold_bars=None,
                                giveback_atr=None, giveback_frac=None)
        raw = E.build_signals(df, htf, raw_cfg)["raw_target"].to_numpy(int)
        candidates.append((spec, cfg, raw))
    return base, df, htf, funding, atr, folds, candidates


def evaluate_asset(instrument, data_dir, train_days=TRAIN_DAYS, test_days=TEST_DAYS,
                   step_days=STEP_DAYS):
    base, df, htf, funding, atr, folds, candidates = prepare_asset(
        instrument, data_dir, train_days, test_days, step_days
    )
    picked_rows, test_rows = [], []
    picked_equity, fixed_equity, base_equity, stress_equity, fixed_stress_equity = [], [], [], [], []
    fixed_spec = {"lookback": 96, "exit_lookback": 48, "htf_fast": 50,
                  "htf_slow": 200, "volume_mult": 0.0}
    fixed = next(item for item in candidates if item[0] == fixed_spec)

    for fold_no, (a, b, c) in enumerate(folds, 1):
        scored = []
        for spec, cfg, raw in candidates:
            metrics = run_window(cfg, df, raw, atr, a, b, funding)[0]
            scored.append((training_score(metrics), spec, cfg, raw, metrics))
        spec, cfg, raw, train_metrics, score, selection_status = select_candidate(scored, fixed_spec)
        picked_rows.append({
            "instrument": instrument, "fold": fold_no,
            "train_start": df.index[a].isoformat(), "train_end": df.index[b - 1].isoformat(),
            "test_start": df.index[b].isoformat(), "test_end": df.index[c - 1].isoformat(),
            "selection_status": selection_status,
            "train_score": score, "train_return": train_metrics["net_return"],
            "train_drawdown": train_metrics["max_drawdown"], "train_trades": train_metrics["trades"],
            **spec,
        })
        chosen = run_window(cfg, df, raw, atr, b, c, funding)
        chosen_stress = run_window(cfg, df, raw, atr, b, c, funding, stress=True)
        fixed_result = run_window(fixed[1], df, fixed[2], atr, b, c, funding)
        fixed_stress_result = run_window(fixed[1], df, fixed[2], atr, b, c, funding, stress=True)
        no_lock_cfg = copy.deepcopy(base)
        no_lock_cfg["signals"] = copy.deepcopy(fixed[1]["signals"])
        no_lock_cfg["exits"]["giveback_atr"] = None
        no_lock_cfg["exits"]["giveback_frac"] = None
        no_lock_raw_cfg = copy.deepcopy(no_lock_cfg)
        no_lock_raw_cfg["exits"].update(stop_atr=None, trail_atr=None, max_hold_bars=None)
        no_lock_raw = E.build_signals(df, htf, no_lock_raw_cfg)["raw_target"].to_numpy(int)
        no_lock_result = run_window(no_lock_cfg, df, no_lock_raw, atr, b, c, funding, use_profit_lock=False)
        for label, result, paths in (
            ("walk_forward_selected", chosen, picked_equity),
            ("fixed_benchmark_entry", fixed_result, fixed_equity),
            ("benchmark_no_lock", no_lock_result, base_equity),
            ("selected_stress_5bp_5bp", chosen_stress, stress_equity),
            ("fixed_benchmark_stress_5bp_5bp", fixed_stress_result, fixed_stress_equity),
        ):
            m, _, eq = result
            paths.append(eq["equity"].to_numpy(float))
            test_rows.append({
                "instrument": instrument, "fold": fold_no, "variant": label,
                "net_return": m["net_return"], "max_drawdown": m["max_drawdown"],
                "sharpe": m["sharpe"], "trades": m["trades"],
            })

    summary = {}
    for label, paths in (
        ("walk_forward_selected", picked_equity),
        ("fixed_benchmark_entry", fixed_equity),
        ("benchmark_no_lock", base_equity),
        ("selected_stress_5bp_5bp", stress_equity),
        ("fixed_benchmark_stress_5bp_5bp", fixed_stress_equity),
    ):
        ret, dd = _compound_path(paths)
        rows = [r for r in test_rows if r["variant"] == label]
        summary[label] = {
            "compounded_oos_return": ret, "stitched_oos_drawdown": dd,
            "positive_folds": sum(float(r["net_return"] or 0.0) > 0 for r in rows),
            "folds": len(rows), "trades": sum(int(r["trades"]) for r in rows),
        }
    return {
        "instrument": instrument, "data_fingerprint": E.data_fingerprint(base, ROOT / data_dir),
        "folds": picked_rows, "test_results": test_rows, "summary": summary,
        "funding_mode": base["costs"]["funding"]["mode"],
        "funding_note": "cached_when_available: missing settlements are not charged; coverage is incomplete",
        "candidate_count": len(candidates),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instrument", action="append", choices=tuple(ASSETS),
                        help="repeat to select assets; default runs BTC, SOL, BNB and XRP")
    parser.add_argument("--train-days", type=int, default=TRAIN_DAYS)
    parser.add_argument("--test-days", type=int, default=TEST_DAYS)
    parser.add_argument("--step-days", type=int, default=STEP_DAYS)
    parser.add_argument("--output-dir", default="results/breakout_entry_optimization")
    args = parser.parse_args()
    if min(args.train_days, args.test_days, args.step_days) <= 0:
        parser.error("train/test/step days must be positive")
    selected = args.instrument or list(ASSETS)
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    all_results = []
    for instrument in selected:
        result = evaluate_asset(instrument, ASSETS[instrument], args.train_days,
                                args.test_days, args.step_days)
        all_results.append(result)
        print(f"\n{instrument}: {result['candidate_count']} candidates, {len(result['folds'])} folds")
        for variant, metrics in result["summary"].items():
            print(f"  {variant:27s} OOS={metrics['compounded_oos_return']*100:7.2f}% "
                  f"DD={metrics['stitched_oos_drawdown']*100:7.2f}% "
                  f"positive={metrics['positive_folds']}/{metrics['folds']}")
    (output_dir / "summary.json").write_text(json.dumps(all_results, indent=2, default=str) + "\n")
    with (output_dir / "fold_picks.csv").open("w", newline="") as fh:
        fields = list(all_results[0]["folds"][0])
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for result in all_results:
            writer.writerows(result["folds"])
    with (output_dir / "test_results.csv").open("w", newline="") as fh:
        fields = list(all_results[0]["test_results"][0])
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for result in all_results:
            writer.writerows(result["test_results"])


if __name__ == "__main__":
    main()
