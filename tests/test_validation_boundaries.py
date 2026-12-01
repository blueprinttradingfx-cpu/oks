"""Regression tests for fold-isolated profit-lock and out-of-time validation."""
import numpy as np
import pandas as pd
import pytest

import strategy_engine as E
from helpers import cfg
from tools import giveback_walkforward as gw
from tools import out_of_time as oot


def _market(days=75):
    n = days * 96
    idx = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
    close = 100.0 + np.arange(n) * 0.002
    open_ = np.r_[close[0], close[:-1]]
    df = pd.DataFrame({"open": open_, "high": np.maximum(open_, close) + 0.1,
                       "low": np.minimum(open_, close) - 0.1, "close": close}, index=idx)
    htf = df.resample("1h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    return df, htf


def _base():
    c = cfg(signals={"fast_ema": 4, "slow_ema": 12,
                     "higher_timeframe": {"fast_ema": 3, "slow_ema": 8, "require_alignment": False}},
            costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                   "funding": {"mode": "none", "fallback_rate_per_8h": 0.0}})
    return E.validate_config(c)


def test_giveback_window_starts_flat_and_does_not_inherit_prior_exit_state():
    df, htf = _market()
    base = _base()
    raw, atr = gw._features(base, df, htf)
    a, b = 96 * 60, 96 * 61
    _, _, eq = gw._run_window(base, df, raw, atr, a, b, None, (4, 0.35))
    assert eq["position"].iloc[0] == 0
    assert eq["equity"].iloc[0] == pytest.approx(base["risk"]["initial_equity"])


def test_giveback_future_prices_do_not_change_prior_raw_signals():
    df, htf = _market()
    base = _base()
    raw, _ = gw._features(base, df, htf)
    cut = 96 * 60
    changed = df.copy()
    changed.iloc[cut:, changed.columns.get_loc("close")] *= 1.2
    changed.iloc[cut:, changed.columns.get_loc("open")] *= 1.2
    changed.iloc[cut:, changed.columns.get_loc("high")] *= 1.2
    changed.iloc[cut:, changed.columns.get_loc("low")] *= 1.2
    htf2 = changed.resample("1h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    raw2, _ = gw._features(base, changed, htf2)
    assert np.array_equal(raw[:cut], raw2[:cut])


def test_make_folds_uses_exact_non_overlapping_train_test_boundaries():
    idx = pd.date_range("2026-01-01", periods=180 * 96, freq="15min", tz="UTC")
    folds = gw.make_folds(idx, train_days=60, test_days=30, step_days=30)
    assert folds
    for a, b, c in folds:
        assert b - a == 60 * 96
        assert c - b == 30 * 96


def test_out_of_time_portfolio_starts_flat_after_indicator_warmup():
    df, htf = _market()
    base = _base()
    start = df.index[60 * 96]
    end = df.index[-1] + pd.Timedelta(minutes=15)
    base["_warmup_days"] = 60
    plan = oot._test_plan(base, df, htf, start, end)
    assert plan.index[0] == start
    assert plan["exec_pos"].iloc[0] == 0


def test_out_of_time_refuses_insufficient_warmup():
    df, htf = _market()
    base = _base()
    start = df.index[10 * 96]
    end = df.index[20 * 96]
    base["_warmup_days"] = 60
    with pytest.raises(E.DataError, match="insufficient warm-up"):
        oot._test_plan(base, df, htf, start, end)


def test_profit_lock_grid_uses_the_documented_atr_96():
    df, htf = _market()
    base = _base()
    _, atr = gw._features(base, df, htf)
    expected = E.sg.atr(df["high"], df["low"], df["close"], 96).to_numpy(float)
    assert np.allclose(atr, expected, equal_nan=True)


def test_out_of_time_rejects_candle_gaps_in_warmup_or_test():
    df, htf = _market()
    base = _base()
    start = df.index[60 * 96]
    end = df.index[-1] + pd.Timedelta(minutes=15)
    base["_warmup_days"] = 60
    broken = df.drop(df.index[100])
    htf_broken = broken.resample("1h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    with pytest.raises(E.DataError, match="contain gaps"):
        oot._test_plan(base, broken, htf_broken, start, end)


def test_out_of_time_rejects_a_truncated_test_end():
    df, htf = _market()
    base = _base()
    start = df.index[60 * 96]
    end = df.index[-1] + pd.Timedelta(minutes=30)
    base["_warmup_days"] = 60
    with pytest.raises(E.DataError, match="does not reach the requested end"):
        oot._test_plan(base, df, htf, start, end)


def test_stitched_walkforward_drawdown_includes_intrafold_peak_to_trough():
    ret, dd = gw._compound_path([[100.0, 120.0, 90.0], [100.0, 110.0]])
    assert ret == pytest.approx(-0.01)
    assert dd == pytest.approx(-0.25)


def test_out_of_time_refuses_insufficient_higher_timeframe_warmup():
    df, htf = _market()
    base = _base()
    start = df.index[60 * 96]
    end = df.index[-1] + pd.Timedelta(minutes=15)
    base["_warmup_days"] = 60
    htf_short = htf.loc[htf.index >= start - pd.Timedelta(days=30)]
    with pytest.raises(E.DataError, match="insufficient higher-timeframe warm-up"):
        oot._test_plan(base, df, htf_short, start, end)
