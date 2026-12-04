import numpy as np
import pandas as pd
import pytest

import signals as sg
import strategy_engine as eng
from helpers import cfg


def _config():
    raw = cfg(signals={
        "type": "auction_effort_result_acceptance",
        "profile_window": 3, "profile_bins": 4, "value_area": 0.70,
        "acceptance_bars": 2, "volume_window": 2, "effort_mult": 1.5,
        "atr_period": 2, "result_atr_mult": 0.5,
        "higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False},
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    return eng.validate_config(raw)


def test_profile_excludes_current_bar_and_returns_ordered_value_area():
    idx = pd.RangeIndex(5)
    high = pd.Series([11, 12, 11, 12, 30], index=idx, dtype=float)
    low = pd.Series([9, 10, 9, 10, 29], index=idx, dtype=float)
    close = pd.Series([10, 11, 10, 11, 29.5], index=idx, dtype=float)
    volume = pd.Series([10, 20, 10, 20, 1000], index=idx, dtype=float)
    poc, vah, val = sg.rolling_volume_profile(high, low, close, volume, 3, 4, 0.70)
    assert np.isnan(poc.iloc[2])
    assert np.isfinite(poc.iloc[3])
    assert not np.isnan(poc.iloc[4])
    assert (val.dropna() <= poc.dropna()).all()
    assert (poc.dropna() <= vah.dropna()).all()
    # The current extreme/volume does not move the prior profile at bar 4.
    assert vah.iloc[4] < 20.0


def test_auction_entry_requires_two_bar_acceptance_and_effort_result(monkeypatch):
    idx = pd.date_range("2026-01-01", periods=6, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [10, 10, 10, 10, 10, 10],
        "high": [11, 11, 11, 11, 13, 13],
        "low": [9, 9, 9, 9, 9, 9],
        "close": [10, 10, 10, 10, 12, 12],
        "vol_contracts": [10, 10, 10, 10, 30, 30],
    }, index=idx, dtype=float)
    profile = pd.Series([np.nan, np.nan, 10, 10, 10, 10], index=idx), pd.Series(
        [np.nan, np.nan, 11, 11, 11, 11], index=idx), pd.Series(
        [np.nan, np.nan, 9, 9, 9, 9], index=idx)
    monkeypatch.setattr(sg, "rolling_volume_profile", lambda *args: profile)
    monkeypatch.setattr(sg, "atr", lambda *args: pd.Series([1, 1, 1, 1, 1, 1], index=idx, dtype=float))
    p = _config()["signals"]
    ok = np.ones(len(df), dtype=bool)
    got = sg._auction_effort_result_raw(df, p, ok, ok)
    assert got.tolist() == [0, 0, 0, 0, 0, 1]


def test_auction_requires_volume_and_rejects_invalid_config():
    df = pd.DataFrame({"open": [1, 1], "high": [2, 2], "low": [1, 1], "close": [1.5, 1.5]})
    p = _config()["signals"]
    with pytest.raises(eng.DataError, match="volume column"):
        sg._auction_effort_result_raw(df, p, np.ones(2, bool), np.ones(2, bool))
    bad = cfg(signals={
        "type": "auction_effort_result_acceptance", "profile_window": 96,
        "profile_bins": 1, "value_area": 0.70, "acceptance_bars": 2,
        "volume_window": 96, "effort_mult": 1.5, "atr_period": 14,
        "result_atr_mult": 0.5,
    })
    bad["signals"].pop("fast_ema", None)
    bad["signals"].pop("slow_ema", None)
    with pytest.raises(eng.ConfigError, match="profile_bins"):
        eng.validate_config(bad)
