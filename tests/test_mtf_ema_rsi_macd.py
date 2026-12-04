"""Deterministic tests for the EMA50/RSI/MACD MTF signal builder."""
import numpy as np
import pandas as pd
import pytest

import mtf_ema_rsi_macd as mtf


def _bars(index, close, volume=True):
    close = np.asarray(close, dtype=float)
    frame = pd.DataFrame({
        "open": close - 0.1,
        "high": close + 0.5,
        "low": close - 0.5,
        "close": close,
    }, index=index)
    if volume:
        frame["vol_contracts"] = np.full(len(frame), 100.0)
    return frame


def _frames():
    hidx = pd.date_range("2026-01-01", periods=110, freq="1h", tz="UTC")
    lidx = pd.date_range("2026-01-01", periods=440, freq="15min", tz="UTC")
    hclose = 100 + np.arange(len(hidx)) * 0.2 + np.sin(np.arange(len(hidx)) / 4)
    lclose = 100 + np.arange(len(lidx)) * 0.05 + np.sin(np.arange(len(lidx)) / 3)
    return _bars(hidx, hclose), _bars(lidx, lclose)


def test_ema_rsi_macd_and_atr_have_expected_warmup_and_direction():
    idx = pd.date_range("2026-01-01", periods=80, freq="15min", tz="UTC")
    close = pd.Series(np.arange(1, 81, dtype=float), index=idx)
    frame = _bars(idx, close)
    assert mtf.ema(close, 50).iloc[:49].isna().all()
    assert np.isfinite(mtf.ema(close, 50).iloc[49])
    assert mtf.ema(close, 50).iloc[-1] > mtf.ema(close, 50).iloc[49]
    assert mtf.wilder_rsi(close).iloc[:14].isna().all()
    assert mtf.wilder_rsi(close).iloc[-1] == pytest.approx(100.0)
    line, signal, hist = mtf.macd(close)
    assert line.iloc[-1] > 0
    assert signal.iloc[-1] > 0
    assert hist.iloc[-1] > 0
    assert mtf.wilder_atr(frame).iloc[-1] > 0


def test_higher_timeframe_candle_is_invisible_until_its_close():
    higher, lower = _frames()
    result = mtf.build_signals(higher, lower, variant="MTF-D")
    # The first 1H candle starts at 00:00 and is not known at 00:15/00:30/00:45.
    assert result.higher_close.iloc[:3].isna().all()
    assert result.higher_close.iloc[3] == pytest.approx(higher.close.iloc[0])
    assert result.index[0] == lower.index[0] + pd.Timedelta(minutes=15)


@pytest.mark.parametrize("variant", mtf.VARIANTS)
def test_all_core_variants_build_both_sides_without_schema_drift(variant):
    higher, lower = _frames()
    result = mtf.build_signals(higher, lower, variant=variant)
    assert result.index.is_monotonic_increasing
    assert result.index.tz is not None
    assert {"long_entry", "short_entry", "entry_signal", "higher_bias", "ready"} <= set(result.columns)
    assert set(result.entry_signal.unique()) <= {-1, 0, 1}
    assert not (result.long_entry & result.short_entry).any()
    assert result.long_entry.dtype == bool
    assert result.short_entry.dtype == bool
    assert result.entry_signal.dtype == np.dtype("int8")
    assert (result.loc[~result.ready, "entry_signal"] == 0).all()


@pytest.mark.parametrize("overlay", mtf.OVERLAYS)
def test_each_optional_overlay_is_independently_selectable(overlay):
    higher, lower = _frames()
    result = mtf.build_signals(higher, lower, variant="MTF-A", overlay=overlay)
    assert len(result) == len(lower)
    assert set(result.entry_signal.unique()) <= {-1, 0, 1}


def test_volume_overlay_fails_closed_when_volume_is_missing_or_invalid():
    higher, lower = _frames()
    with pytest.raises(mtf.MTFStrategyError, match="vol_contracts"):
        mtf.build_signals(higher, lower.drop(columns="vol_contracts"), overlay="VOL")
    bad = lower.copy()
    bad.iloc[30, bad.columns.get_loc("vol_contracts")] = -1
    with pytest.raises(mtf.MTFStrategyError, match="finite non-negative"):
        mtf.build_signals(higher, bad, overlay="VOL")


def test_invalid_variant_overlay_and_timeframe_relationship_are_rejected():
    higher, lower = _frames()
    with pytest.raises(mtf.MTFStrategyError, match="unknown variant"):
        mtf.build_signals(higher, lower, variant="MTF-Z")
    with pytest.raises(mtf.MTFStrategyError, match="unknown overlay"):
        mtf.build_signals(higher, lower, overlay="ADX+CCI")
    with pytest.raises(mtf.MTFStrategyError, match="integer multiple"):
        mtf.build_signals(higher, lower, higher_minutes=50, entry_minutes=15)


def test_frame_validation_rejects_naive_time_and_gaps():
    higher, lower = _frames()
    naive = lower.copy()
    naive.index = naive.index.tz_localize(None)
    with pytest.raises(mtf.MTFStrategyError, match="timezone-aware"):
        mtf.build_signals(higher, naive)
    gap = lower.drop(lower.index[20])
    with pytest.raises(mtf.MTFStrategyError, match="missing or misaligned"):
        mtf.build_signals(higher, gap)
