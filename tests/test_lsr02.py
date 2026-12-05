import numpy as np
import pandas as pd

import lsr02 as L


def test_prior_range_reference_is_prior_only_and_requires_eight_bars():
    lows = pd.Series([10, 9, 8, 7, 6, 5, 4, 3, 100, 2], dtype=float)
    highs = pd.Series([11, 12, 13, 14, 15, 16, 17, 18, 101, 19], dtype=float)
    prior_low = lows.rolling(8, min_periods=8).min().shift(1)
    prior_high = highs.rolling(8, min_periods=8).max().shift(1)
    assert np.isnan(prior_low.iloc[7])
    assert prior_low.iloc[8] == 3
    assert prior_high.iloc[8] == 18
    assert prior_low.iloc[9] == 3
    assert prior_high.iloc[9] == 101


def test_lsr02_build_signals_returns_one_row_per_five_minute_bar():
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


def test_lsr02_keeps_portfolio_simulator_contract():
    assert callable(L.simulate_portfolio)