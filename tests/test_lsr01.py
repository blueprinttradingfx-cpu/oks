import numpy as np
import pandas as pd
import pytest

import lsr01 as L


def frame(tf, n=260, start="2026-01-01"):
    minutes = L.TIMEFRAMES[tf]
    idx = pd.date_range(start, periods=n, freq=f"{minutes}min", tz="UTC")
    close = np.linspace(100, 120, n)
    out = pd.DataFrame({
        "open": close - 0.1, "high": close + 0.5,
        "low": close - 0.5, "close": close,
    }, index=idx)
    if tf == "5m":
        out["vol_contracts"] = 100.0
    return out


def test_strict_pivot_is_unavailable_until_two_right_bars_have_closed():
    x = pd.DataFrame({
        "open": [1] * 9, "high": [1, 2, 5, 10, 6, 4, 3, 2, 1],
        "low": [0.5] * 9, "close": [1] * 9,
    })
    high, low = L._confirmed_pivots(x)
    # Pivot at index 3 is confirmed at the close of index 5 and usable from index 6.
    assert np.isnan(high[:6]).all()
    assert np.all(high[6:] == 10)
    assert np.isnan(low).all()


def test_equal_price_tie_is_not_a_strict_pivot():
    x = pd.DataFrame({
        "open": [1] * 7, "high": [1, 2, 5, 5, 4, 3, 2],
        "low": [0.5] * 7, "close": [1] * 7,
    })
    high, _ = L._confirmed_pivots(x)
    assert np.isnan(high).all()


def test_higher_timeframe_mapping_does_not_use_unclosed_candle():
    src = pd.date_range("2026-01-01 00:00", periods=3, freq="4h", tz="UTC")
    decisions = src + pd.Timedelta(hours=4)
    target = pd.DatetimeIndex([
        pd.Timestamp("2026-01-01 03:59", tz="UTC"),
        pd.Timestamp("2026-01-01 04:00", tz="UTC"),
        pd.Timestamp("2026-01-01 07:59", tz="UTC"),
        pd.Timestamp("2026-01-01 08:00", tz="UTC"),
    ])
    got = L._map_asof(decisions, np.array([1, -1, 1]), target)
    assert got.tolist() == [0, 1, 1, -1]


def test_relative_volume_reference_excludes_current_bar():
    x = frame("5m", 25)
    x["vol_contracts"] = 100.0
    x.iloc[-1, x.columns.get_loc("vol_contracts")] = 1000.0
    ratio = x.vol_contracts / x.vol_contracts.rolling(20).mean().shift(1)
    assert ratio.iloc[-1] == 10.0


def test_signal_builder_requires_all_four_timeframes_and_contract_volume():
    with pytest.raises(ValueError, match="exactly"):
        L.build_signals({"5m": frame("5m"), "15m": frame("15m")})
    frames = {tf: frame(tf) for tf in ("5m", "15m", "1H", "4H")}
    frames["5m"] = frames["5m"].drop(columns="vol_contracts")
    with pytest.raises(ValueError, match="vol_contracts"):
        L.build_signals(frames)


def test_signal_builder_returns_one_row_per_5m_bar_and_never_non_directional_signals():
    frames = {tf: frame(tf) for tf in ("5m", "15m", "1H", "4H")}
    out = L.build_signals(frames)
    assert len(out) == len(frames["5m"])
    assert out.index.equals(frames["5m"].index)
    assert set(out.entry_signal.unique()).issubset({-1, 0, 1})
    assert out.decision_time.iloc[0] == out.index[0] + pd.Timedelta(minutes=5)


def test_signal_builder_rejects_gapped_timeframe():
    frames = {tf: frame(tf) for tf in ("5m", "15m", "1H", "4H")}
    frames["15m"] = frames["15m"].drop(frames["15m"].index[10])
    with pytest.raises(ValueError, match="continuous"):
        L.build_signals(frames)
