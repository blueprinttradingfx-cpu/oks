import numpy as np
import pandas as pd

import lsr03 as L


def test_confirmed_pivot_is_not_available_until_after_two_right_bars():
    idx = pd.date_range("2026-01-01", periods=9, freq="15min", tz="UTC")
    frame = pd.DataFrame({"open": [10]*9, "high": [11,12,13,12,11,10,11,12,11],
                          "low": [9,8,7,8,9,10,9,8,9], "close": [10]*9}, index=idx)
    highs, lows = L._confirmed_pivots(frame)
    # The high at index 2 is confirmed at close of index 4 and available from index 5.
    assert np.isnan(highs[4])
    assert highs[5] == 13
    assert np.isnan(lows[4])
    assert lows[5] == 7


def test_lsr03_build_signals_returns_one_row_per_five_minute_bar():
    frames = {}
    for tf, n in (("5m", 260), ("15m", 260), ("1H", 260), ("4H", 260)):
        mins = L.TIMEFRAMES[tf]
        idx = pd.date_range("2026-01-01", periods=n, freq=f"{mins}min", tz="UTC")
        close = np.linspace(100, 120, n)
        frame = pd.DataFrame({"open": close - .1, "high": close + .5,
                              "low": close - .5, "close": close}, index=idx)
        if tf == "5m":
            frame["vol_contracts"] = 100.0
        frames[tf] = frame
    out = L.build_signals(frames)
    assert len(out) == len(frames["5m"])
    assert out.index.equals(frames["5m"].index)
    assert set(out.entry_signal.unique()).issubset({-1, 0, 1})


def test_lsr03_portfolio_simulator_is_available():
    assert callable(L.simulate_portfolio)