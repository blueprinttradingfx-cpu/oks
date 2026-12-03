import pandas as pd

import mtf_structure_execution as E


def bars(rows):
    idx = pd.date_range("2026-01-01", periods=len(rows), freq="5min", tz="UTC")
    frame = pd.DataFrame(rows, index=idx)
    frame["entry_signal"] = frame.get("entry_signal", 0)
    frame["atr14"] = frame.get("atr14", 1.0)
    frame["setup_source_close"] = frame.get(
        "setup_source_close", pd.Timestamp("2026-01-01 00:00", tz="UTC")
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
    # Force target on the second candle after the next-open entry.
    rows = base_rows()
    rows[2]["high"] = 107
    result = E.simulate_execution(bars(rows))
    assert len(result) == 1
    trade = result.iloc[0]
    assert trade.entry_time == pd.Timestamp("2026-01-01 00:05", tz="UTC")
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
    rows[1].update(open=97, high=99, low=96, close=98)
    result = E.simulate_execution(bars(rows), slippage_per_side=0.001)
    assert len(result) == 1
    assert result.iloc[0].exit_reason == "stop_gap"
    assert result.iloc[0].exit_price == 97 * (1 - 0.001)


def test_gap_through_target_fills_at_target_limit_price():
    rows = base_rows()
    rows[1].update(open=107, high=108, low=106, close=107)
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
