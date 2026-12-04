import pandas as pd

import mtf_structure_execution as E


def bars(rows):
    idx = pd.date_range("2026-01-01", periods=len(rows), freq="5min", tz="UTC")
    frame = pd.DataFrame(rows, index=idx)
    if "entry_signal" not in frame:
        frame["entry_signal"] = 0
    else:
        # Rows without an explicit signal are neutral bars, not NaN signals.
        frame["entry_signal"] = frame["entry_signal"].fillna(0)
    frame["atr14"] = frame.get("atr14", 1.0)
    frame["setup_source_close"] = frame.get(
        "setup_source_close", pd.Timestamp("2025-12-31 23:45", tz="UTC")
    )
    return frame


def base_rows():
    return [
        {"open": 100, "high": 101, "low": 99, "close": 100, "entry_signal": 1},
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 100, "high": 101, "low": 99, "close": 100},
    ]


def test_signal_enters_next_open_and_uses_two_atr_stop_and_three_r_target():
    result = E.simulate_execution(bars(base_rows()))
    assert len(result) == 0  # no stop/target reached
    assert result.attrs["open_position"] is not None
    # Force target on the second candle after the next-open entry.
    rows = base_rows()
    rows[2]["high"] = 107
    result = E.simulate_execution(bars(rows))
    assert len(result) == 1
    trade = result.iloc[0]
    assert trade.entry_time == pd.Timestamp("2026-01-01 00:00", tz="UTC")
    assert trade.entry_time == trade.signal_time
    assert trade.stop_price == 98
    assert trade.target_price > trade.entry_price
    assert trade.exit_reason == "target"


def test_same_candle_stop_and_target_resolves_to_stop_first():
    rows = base_rows()
    rows[1].update(high=108, low=97)
    result = E.simulate_execution(bars(rows))
    assert len(result) == 1
    assert result.iloc[0].exit_reason == "stop"


def test_gap_through_stop_fills_at_open_with_adverse_slippage():
    rows = base_rows()
    # Enter normally on row 1; gap through the stop on the following bar.
    rows[2].update(open=97, high=99, low=96, close=98)
    result = E.simulate_execution(bars(rows), slippage_per_side=0.001)
    assert len(result) == 1
    assert result.iloc[0].exit_reason == "stop_gap"
    assert result.iloc[0].exit_price == 97 * (1 - 0.001)


def test_gap_through_target_fills_at_target_limit_price():
    rows = base_rows()
    # Enter normally on row 1; gap beyond the resting target on the next bar.
    rows[2].update(open=107, high=108, low=106, close=107)
    result = E.simulate_execution(bars(rows))
    assert len(result) == 1
    trade = result.iloc[0]
    assert trade.exit_reason == "target_gap"
    assert trade.exit_price == trade.target_price


def test_invalid_entry_consumes_setup_and_prevents_reuse():
    rows = base_rows()
    rows[1].update(open=97, high=99, low=96, close=98)
    rows[2]["entry_signal"] = 1
    result = E.simulate_execution(bars(rows))
    assert result.empty


def test_short_side_stop_and_target_are_symmetric():
    rows = [
        {"open": 100, "high": 101, "low": 99, "close": 100, "entry_signal": -1},
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 93, "high": 94, "low": 92, "close": 93},
    ]
    result = E.simulate_execution(bars(rows))
    assert len(result) == 1
    assert result.iloc[0].side == "short"
    assert result.iloc[0].exit_reason == "target_gap"



def test_setup_formed_while_position_open_cannot_trigger_after_exit():
    rows = base_rows() + [
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 100, "high": 107, "low": 99, "close": 106, "entry_signal": 1},
    ]
    frame = bars(rows)
    frame.loc[frame.index[3], "setup_source_close"] = pd.Timestamp(
        "2026-01-01 00:15", tz="UTC"
    )
    frame.loc[frame.index[4], "setup_source_close"] = pd.Timestamp(
        "2026-01-01 00:15", tz="UTC"
    )
    result = E.simulate_execution(frame)
    assert len(result) == 1
    assert result.attrs["open_position"] is None


def test_new_setup_after_exit_can_trigger_a_later_entry():
    rows = base_rows() + [
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 100, "high": 101, "low": 99, "close": 100, "entry_signal": 1},
        {"open": 100, "high": 107, "low": 99, "close": 106},
    ]
    frame = bars(rows)
    frame.loc[frame.index[2], "high"] = 107  # first trade exits at 00:10
    # A fresh 15m setup closes at 00:15; the first eligible 5m signal is 00:20.
    frame.loc[frame.index[3], "setup_source_close"] = pd.Timestamp(
        "2026-01-01 00:15", tz="UTC"
    )
    frame.loc[frame.index[4], "setup_source_close"] = pd.Timestamp(
        "2026-01-01 00:15", tz="UTC"
    )
    result = E.simulate_execution(frame)
    assert len(result) == 2


def test_execution_rejects_missing_five_minute_bar():
    frame = bars(base_rows()).drop(index=pd.Timestamp("2026-01-01 00:05", tz="UTC"))
    try:
        E.simulate_execution(frame)
    except ValueError as exc:
        assert "continuous 5-minute" in str(exc)
    else:
        raise AssertionError("expected missing 5m bar to be rejected")


def test_execution_rejects_non_directional_signal_values():
    frame = bars(base_rows())
    frame.iloc[0, frame.columns.get_loc("entry_signal")] = 0.5
    try:
        E.simulate_execution(frame)
    except ValueError as exc:
        assert "exactly -1, 0, or 1" in str(exc)
    else:
        raise AssertionError("expected malformed signal to be rejected")


def test_execution_rejects_naive_setup_timestamp():
    frame = bars(base_rows())
    frame["setup_source_close"] = frame["setup_source_close"].astype(object)
    frame.iloc[0, frame.columns.get_loc("setup_source_close")] = pd.Timestamp(
        "2026-01-01 00:00"
    )
    try:
        E.simulate_execution(frame)
    except ValueError as exc:
        assert "timezone-aware UTC" in str(exc)
    else:
        raise AssertionError("expected naive setup timestamp to be rejected")



def test_execution_rejects_signal_from_unclosed_setup():
    frame = bars(base_rows())
    frame.loc[frame.index[0], "setup_source_close"] = frame.index[0]
    try:
        E.simulate_execution(frame)
    except ValueError as exc:
        assert "must precede" in str(exc)
    else:
        raise AssertionError("expected same-close setup signal to be rejected")
