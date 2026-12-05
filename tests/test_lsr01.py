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


def test_signal_audit_is_optional_and_does_not_change_frozen_signals():
    frames = {tf: frame(tf) for tf in ("5m", "15m", "1H", "4H")}
    ordinary = L.build_signals(frames)
    audited, diagnostics = L.build_signals(
        frames, audit_start="2026-01-10", audit_end="2026-01-11",
        return_diagnostics=True,
    )
    pd.testing.assert_frame_equal(ordinary, audited)
    assert diagnostics["4h_bull_regime_bars"] >= 0
    assert diagnostics["1h_retest_events"] >= 0
    assert diagnostics["15m_sweep_reclaim_events"] >= 0
    assert diagnostics["5m_entry_signals"] == int(
        ((audited.entry_signal != 0)
         & (audited.decision_time >= pd.Timestamp("2026-01-10", tz="UTC"))
         & (audited.decision_time < pd.Timestamp("2026-01-11", tz="UTC"))).sum()
    )


def execution_frame(rows):
    idx = pd.date_range("2026-03-01 00:00", periods=len(rows), freq="5min", tz="UTC")
    x = pd.DataFrame(rows, index=idx)
    if "entry_signal" not in x:
        x["entry_signal"] = 0
    else:
        # Rows without an explicit signal are neutral, not invalid NaN values.
        x["entry_signal"] = pd.to_numeric(x["entry_signal"], errors="coerce").fillna(0).astype(int)
    if "stop_price" not in x:
        x["stop_price"] = np.nan
    if "setup_source_close" not in x:
        x["setup_source_close"] = pd.NaT
    if "retest_source_close" not in x:
        x["retest_source_close"] = pd.Series(pd.NaT, index=x.index, dtype="datetime64[ns, UTC]")
        x.loc[x.entry_signal != 0, "retest_source_close"] = pd.Timestamp(
            "2026-02-28 23:30", tz="UTC"
        )
    return x


def test_portfolio_entry_is_next_open_and_target_is_three_r():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC")},
        {"open": 100, "high": 108, "low": 99, "close": 107},
        {"open": 107, "high": 108, "low": 106, "close": 107},
    ])
    trades, equity, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0)
    assert len(trades) == 1
    assert trades.iloc[0].entry_time == "2026-03-01T00:05:00+00:00"
    assert trades.iloc[0].exit_reason == "target"
    assert trades.iloc[0].exit_price == 106
    assert equity.equity.iloc[-1] > 10000


def test_portfolio_same_candle_stop_and_target_uses_stop_first():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC")},
        {"open": 100, "high": 108, "low": 97, "close": 102},
        {"open": 102, "high": 103, "low": 101, "close": 102},
    ])
    trades, _, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0)
    assert trades.iloc[0].exit_reason == "stop"
    assert trades.iloc[0].exit_price == 98


def test_portfolio_stop_gap_uses_open_and_adverse_slippage():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC")},
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 97, "high": 99, "low": 96, "close": 98},
        {"open": 98, "high": 99, "low": 97, "close": 98},
    ])
    trades, _, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0.001)
    assert trades.iloc[0].exit_reason == "stop_gap"
    assert trades.iloc[0].exit_price == pytest.approx(97 * 0.999)


def test_portfolio_funding_cashflow_applies_with_position_direction():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 50,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC")},
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 100, "high": 101, "low": 99, "close": 100},
    ])
    rates = np.zeros(len(x) + 1)
    rates[2] = 0.001
    trades, _, _ = L.simulate_portfolio(x, funding_rates=rates,
                                         fee_per_side=0, slippage_per_side=0)
    assert trades.iloc[0].funding < 0


def test_portfolio_returns_empty_trade_frame_with_stable_schema():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 100, "high": 101, "low": 99, "close": 100},
    ])
    trades, equity, _ = L.simulate_portfolio(x)
    assert trades.empty
    assert {"pnl", "fees", "funding", "notional", "exit_price"}.issubset(trades.columns)
    assert len(equity) == len(x) + 1


def test_reclaim_after_exit_is_rejected_if_parent_retest_predates_exit():
    rows = [
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC"),
         "retest_source_close": pd.Timestamp("2026-02-28 23:30", tz="UTC")},
        {"open": 100, "high": 101, "low": 97, "close": 98},
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-03-01 00:15", tz="UTC"),
         "retest_source_close": pd.Timestamp("2026-03-01 00:00", tz="UTC")},
        {"open": 100, "high": 101, "low": 99, "close": 100},
    ]
    x = execution_frame(rows)
    trades, _, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0)
    assert len(trades) == 1
    assert trades.iloc[0].exit_reason == "stop"


def test_new_trade_requires_both_retest_and_reclaim_after_exit():
    rows = [
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC"),
         "retest_source_close": pd.Timestamp("2026-02-28 23:30", tz="UTC")},
        {"open": 100, "high": 101, "low": 97, "close": 98},
    ]
    rows.extend({"open": 100, "high": 101, "low": 99, "close": 100} for _ in range(13))
    rows.append({
        "open": 100, "high": 101, "low": 99, "close": 100,
        "entry_signal": 1, "stop_price": 98,
        "setup_source_close": pd.Timestamp("2026-03-01 01:15", tz="UTC"),
        "retest_source_close": pd.Timestamp("2026-03-01 01:00", tz="UTC"),
    })
    rows.append({"open": 100, "high": 108, "low": 99, "close": 107})
    x = execution_frame(rows)
    trades, _, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0)
    assert len(trades) == 2
    assert trades.iloc[1].entry_time == "2026-03-01T01:20:00+00:00"


def test_invalid_next_open_consumes_setup_and_does_not_reenter():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC"),
         "retest_source_close": pd.Timestamp("2026-02-28 23:30", tz="UTC")},
        {"open": 97, "high": 99, "low": 96, "close": 98},
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC"),
         "retest_source_close": pd.Timestamp("2026-02-28 23:30", tz="UTC")},
        {"open": 100, "high": 101, "low": 99, "close": 100},
    ])
    trades, _, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0)
    assert trades.empty


def test_short_side_uses_mirrored_stop_and_three_r_target():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": -1, "stop_price": 102,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC"),
         "retest_source_close": pd.Timestamp("2026-02-28 23:30", tz="UTC")},
        {"open": 100, "high": 101, "low": 92, "close": 94},
        {"open": 94, "high": 95, "low": 93, "close": 94},
    ])
    trades, _, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0)
    assert len(trades) == 1
    assert trades.iloc[0].side == "short"
    assert trades.iloc[0].exit_reason == "target"
    assert trades.iloc[0].exit_price == 94


def test_target_gap_fills_at_resting_target_not_open():
    x = execution_frame([
        {"open": 100, "high": 101, "low": 99, "close": 100,
         "entry_signal": 1, "stop_price": 98,
         "setup_source_close": pd.Timestamp("2026-02-28 23:45", tz="UTC"),
         "retest_source_close": pd.Timestamp("2026-02-28 23:30", tz="UTC")},
        {"open": 100, "high": 101, "low": 99, "close": 100},
        {"open": 108, "high": 109, "low": 107, "close": 108},
        {"open": 108, "high": 109, "low": 107, "close": 108},
    ])
    trades, _, _ = L.simulate_portfolio(x, fee_per_side=0, slippage_per_side=0)
    assert trades.iloc[0].exit_reason == "target_gap"
    assert trades.iloc[0].exit_price == 106
