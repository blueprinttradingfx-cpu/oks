import numpy as np
import pandas as pd
import pytest

import mtf_structure_break as M


def frame(index, close=None, high=None, low=None):
    n = len(index)
    close = np.asarray(close if close is not None else np.arange(n) + 100.0, float)
    high = np.asarray(high if high is not None else close + 1.0, float)
    low = np.asarray(low if low is not None else close - 1.0, float)
    return pd.DataFrame({"open": close, "high": high, "low": low, "close": close}, index=index)


def test_pivot_is_unavailable_until_two_right_bars_close():
    idx = pd.date_range("2026-01-01", periods=7, freq="5min", tz="UTC")
    lows = [9, 8, 5, 7, 8, 6, 7]
    highs = [11, 12, 13, 12, 11, 10, 11]
    bars = frame(idx, high=highs, low=lows)
    pivots = M.confirmed_pivots(bars)
    assert np.isnan(pivots.confirmed_swing_low.iloc[3])
    assert pivots.confirmed_swing_low.iloc[4] == 5
    assert pivots.latest_swing_low.iloc[3] != 5
    assert pivots.latest_swing_low.iloc[4] == 5


def test_equal_price_ties_do_not_confirm_a_pivot():
    idx = pd.date_range("2026-01-01", periods=5, freq="5min", tz="UTC")
    bars = frame(idx, low=[8, 6, 5, 5, 7], high=[10, 11, 12, 12, 10])
    pivots = M.confirmed_pivots(bars)
    assert pivots.confirmed_swing_low.isna().all()
    assert pivots.confirmed_swing_high.isna().all()


def test_structure_break_requires_a_confirmed_level_and_crossing_close():
    idx = pd.date_range("2026-01-01", periods=7, freq="5min", tz="UTC")
    lows = [9, 8, 5, 7, 8, 6, 4]
    closes = [10, 10, 10, 10, 10, 10, 4.5]
    bars = frame(idx, close=closes, high=np.array(closes) + 1, low=lows)
    breaks = M.structure_breaks(bars)
    assert not breaks.bearish_break.iloc[5]
    assert breaks.bearish_break.iloc[6]


def test_higher_timeframe_bar_is_visible_only_at_its_close():
    idx = pd.date_range("2026-01-01 00:00", periods=2, freq="1h", tz="UTC")
    h1 = frame(idx, close=[100, 200])
    decisions = pd.DatetimeIndex([
        pd.Timestamp("2026-01-01 00:59", tz="UTC"),
        pd.Timestamp("2026-01-01 01:00", tz="UTC"),
        pd.Timestamp("2026-01-01 01:01", tz="UTC"),
    ])
    aligned = M._closed_asof(h1, decisions, "1H")
    assert np.isnan(aligned.close.iloc[0])
    assert aligned.close.iloc[1] == 100
    assert aligned.close.iloc[2] == 100


def test_one_hour_regime_does_not_leak_into_early_fifteen_minute_closes():
    idx15 = pd.date_range("2026-01-01 00:00", periods=4, freq="15min", tz="UTC")
    idx1 = pd.date_range("2026-01-01 00:00", periods=2, freq="1h", tz="UTC")
    h1 = frame(idx1, close=[100, 200])
    # 1H bar at 00:00 is only completed at 01:00, not at 00:15/00:30/00:45.
    aligned = M._closed_asof(h1.assign(regime=[-1, 1]),
                             idx15 + pd.Timedelta(minutes=15), "1H")
    assert aligned.regime.iloc[:3].isna().all()
    assert aligned.regime.iloc[3] == -1


def test_timeframe_inputs_reject_naive_or_gapped_indexes():
    naive = pd.date_range("2026-01-01", periods=3, freq="5min")
    with pytest.raises(ValueError, match="UTC-aware"):
        M._validate_frame(frame(naive), "5m", "5m")
    gapped = pd.DatetimeIndex([pd.Timestamp("2026-01-01", tz="UTC"),
                               pd.Timestamp("2026-01-01 00:10", tz="UTC")])
    with pytest.raises(ValueError, match="missing/irregular"):
        M._validate_frame(frame(gapped), "5m", "5m")



def test_setup_persists_for_exactly_three_subsequent_five_minute_decisions():
    decisions = pd.date_range("2026-01-01 00:15", periods=5, freq="5min", tz="UTC")
    event_close = pd.Series(pd.Timestamp("2026-01-01 00:15", tz="UTC"), index=decisions)
    active, sources, events = M._carry_setup_events(
        decisions,
        np.array([-1, 0, 0, 0, 0]),
        event_close,
        np.array([-1, -1, -1, -1, -1]),
        np.array([-1.0] * 5),
        np.array([-0.5] * 5),
    )
    assert active.tolist() == [0, -1, -1, -1, 0]
    assert events.tolist() == [-1, 0, 0, 0, 0]
    assert sources[1] == pd.Timestamp("2026-01-01 00:15", tz="UTC")
    assert pd.isna(sources[0]) and pd.isna(sources[4])


def test_setup_is_cancelled_when_regime_or_momentum_stops_agreeing():
    decisions = pd.date_range("2026-01-01 00:15", periods=5, freq="5min", tz="UTC")
    event_close = pd.Series(pd.Timestamp("2026-01-01 00:15", tz="UTC"), index=decisions)
    active, _, _ = M._carry_setup_events(
        decisions,
        np.array([-1, 0, 0, 0, 0]),
        event_close,
        np.array([-1, -1, -1, -1, -1]),
        np.array([-1.0, -1.0, 1.0, -1.0, -1.0]),
        np.array([-0.5, -0.5, -0.5, -0.5, -0.5]),
    )
    assert active.tolist() == [0, -1, 0, 0, 0]

    active, _, _ = M._carry_setup_events(
        decisions,
        np.array([-1, 0, 0, 0, 0]),
        event_close,
        np.array([-1, -1, 1, -1, -1]),
        np.array([-1.0] * 5),
        np.array([-0.5] * 5),
    )
    assert active.tolist() == [0, -1, 0, 0, 0]
