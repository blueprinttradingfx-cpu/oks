"""Walk-forward harness tests. Expected values are hand-derived literals."""
import numpy as np
import pandas as pd
import pytest
from helpers import cfg
import strategy_engine as eng
import walkforward as wf


def test_make_folds_rolls_by_step_and_drops_incomplete_tail():
    """Break caught: off-by-one fold boundaries or a short final test window.
    n=10, train 4, test 2, step 2 -> starts 0,2,4; start 6 would need bars up to 12 > 10."""
    assert wf.make_folds(10, train=4, test=2, step=2) == [(0, 4, 6), (2, 6, 8), (4, 8, 10)]


def test_make_folds_test_window_starts_exactly_where_train_ends():
    """Break caught: train/test overlap (leakage) or an unused gap between them."""
    for a, b, c in wf.make_folds(1000, train=300, test=90, step=45):
        assert b - a == 300 and c - b == 90


def test_make_folds_returns_nothing_when_data_too_short():
    assert wf.make_folds(5, train=4, test=2, step=1) == []


def test_stitch_compounds_fold_returns():
    """+10% then -10% compounds to 1.1*0.9-1 = -1%, not 0%."""
    assert wf.stitch([0.10, -0.10]) == pytest.approx(-0.01)


def _synthetic(n=2400, seed=7):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
    open_ = np.r_[close[0], close[:-1]]
    idx = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
    df = pd.DataFrame({"open": open_, "high": np.maximum(open_, close), "low": np.minimum(open_, close),
                       "close": close}, index=idx)
    htf = df.resample("1h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    return df, htf


def _cfg():
    c = cfg(signals={"fast_ema": 4, "slow_ema": 12,
                     "higher_timeframe": {"fast_ema": 3, "slow_ema": 8, "require_alignment": False}},
            costs={"fee_per_side": 0.0005, "slippage_per_side": 0.0002,
                   "funding": {"mode": "none", "fallback_rate_per_8h": 0.0}})
    return eng.validate_config(c)


GRID = {"min_hold_bars": [0, 8], "entry_band": [0.0, 0.001, 0.003]}


def test_selection_for_a_fold_uses_only_data_before_its_test_window():
    """Break caught: lookahead in parameter selection. Rewriting every price from the first test bar onward
    must not change the config chosen for fold 0."""
    df, htf = _synthetic()
    c = _cfg()
    base = wf.run_walk_forward(df, htf, c, GRID, train=800, test=200, step=200)
    cut = base[0]["test_start"]
    df2, htf2 = df.copy(), htf.copy()
    rng = np.random.default_rng(99)
    junk = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(df2) - cut)))
    for col in ("open", "high", "low", "close"):
        df2.iloc[cut:, df2.columns.get_loc(col)] = junk
    htf2 = df2.resample("1h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    changed = wf.run_walk_forward(df2, htf2, c, GRID, train=800, test=200, step=200)
    assert changed[0]["chosen"] == base[0]["chosen"]
    assert changed[0]["train_sharpe"] == base[0]["train_sharpe"]


def test_fold_reports_baseline_and_buy_and_hold_for_the_same_window():
    """Break caught: comparing the selected config against a different window than the baseline."""
    df, htf = _synthetic()
    folds = wf.run_walk_forward(df, htf, _cfg(), GRID, train=800, test=200, step=200)
    f = folds[0]
    assert f["test_end"] - f["test_start"] == 200
    expected_bh = df["close"].iloc[f["test_end"] - 1] / df["open"].iloc[f["test_start"]] - 1
    assert f["test_buy_and_hold"] == pytest.approx(expected_bh, abs=1e-6)
    assert set(f) >= {"chosen", "train_sharpe", "test_return", "baseline_test_return", "test_trades"}


def _train_sharpe(df, htf, c, a, b, **sig):
    import copy
    cc = copy.deepcopy(c)
    cc["signals"].update(sig)
    plan = eng.build_positions(eng.build_signals(df, htf, cc), cc)
    return eng.simulate(plan.iloc[a:b], cc)[0]["sharpe"]


def test_chosen_config_is_the_one_with_the_best_training_sharpe():
    """Break caught: selecting the worst (or an arbitrary) config. Re-scores every combo on fold 0's train
    window independently and requires the chosen one to be the argmax."""
    df, htf = _synthetic()
    c = _cfg()
    f = wf.run_walk_forward(df, htf, c, GRID, train=800, test=200, step=200)[0]
    scores = {(h, b): _train_sharpe(df, htf, c, 0, 800, min_hold_bars=h, entry_band=b)
              for h in GRID["min_hold_bars"] for b in GRID["entry_band"]}
    assert len(set(scores.values())) > 1
    best = max(scores, key=scores.get)
    assert (f["chosen"]["min_hold_bars"], f["chosen"]["entry_band"]) == best
    assert f["train_sharpe"] == pytest.approx(scores[best], abs=1e-6)


def test_baseline_is_the_plain_crossover_on_the_test_window_not_the_selected_config():
    """Break caught: baseline accidentally scored with the selected parameters. The grid holds only a
    non-baseline combo, so selected != baseline and the two returns must differ."""
    import copy
    df, htf = _synthetic()
    c = _cfg()
    only = {"min_hold_bars": [8], "entry_band": [0.003]}
    f = wf.run_walk_forward(df, htf, c, only, train=800, test=200, step=200)[0]
    base_cfg = copy.deepcopy(c)
    base_cfg["signals"].update(entry_band=0.0, min_hold_bars=0)
    plan = eng.build_positions(eng.build_signals(df, htf, base_cfg), base_cfg)
    want = eng.simulate(plan.iloc[f["test_start"]:f["test_end"]], base_cfg)[0]["net_return"]
    assert f["baseline_test_return"] == pytest.approx(want, abs=1e-8)
    assert f["baseline_test_return"] != f["test_return"]
