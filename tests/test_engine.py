"""Engine tests. Expected values are hand-derived literals (see comments), never computed by the engine."""
import copy
import numpy as np
import json
import pandas as pd
import pytest
from helpers import cfg, frame, write_candles, BASE_CFG
import strategy_engine as eng
import signals as sg


def V(**sections):
    return eng.validate_config(cfg(**sections))


def plan(df, c):
    return eng.build_positions(df, c)


def run(df, c, funding=None):
    return eng.simulate(plan(df, c), c, funding)


# ---------------------------------------------------------------- positions
def test_exec_position_is_target_delayed_one_bar():
    """Break caught: filling on the same bar the signal was computed (lookahead)."""
    df = frame([100] * 6, target=[0, 1, 1, 0, -1, -1])
    p = plan(df, V())
    assert p["exec_pos"].tolist() == [0, 0, 1, 1, 0, -1]


@pytest.mark.parametrize("start,k,flat_idx", [
    ("2026-01-01 23:00", 1, {3}),      # bar 23:45 ends exactly at 00:00 funding
    ("2026-01-01 23:00", 2, {2, 3}),   # 23:30 and 23:45
    ("2026-01-02 07:00", 1, {3}),      # 07:45 ends at 08:00 funding (hour 8 is configured)
    ("2026-01-02 02:00", 1, set()),    # no funding boundary inside this window
])
def test_flat_before_funding_flattens_only_bars_ending_at_funding(start, k, flat_idx):
    """Break caught: flat window on the wrong bars (old code flattened AT 00:00 and ignored 08:00/16:00)."""
    c = V(execution={"flat_before_funding": {"enabled": True, "bars_before": k,
                                             "funding_hours_utc": [0, 8, 16]}})
    df = frame([100] * 8, target=[1] * 8, start=start)
    p = plan(df, c)
    want = [0 if (j == 0 or j in flat_idx) else 1 for j in range(8)]
    assert p["exec_pos"].tolist() == want
    assert set(p.index[p["flat_window"]]) == {df.index[j] for j in flat_idx}


def test_flat_before_funding_disabled_by_default_keeps_position():
    df = frame([100] * 8, target=[1] * 8, start="2026-01-01 23:00")
    assert plan(df, V())["exec_pos"].tolist() == [0, 1, 1, 1, 1, 1, 1, 1]


@pytest.mark.parametrize("mode,target,want", [
    ("long_only", [-1, -1, 1, 1], [0, 0, 0, 1]),
    ("short_only", [-1, -1, 1, 1], [0, -1, -1, 0]),
])
def test_position_mode_clips_disallowed_side(mode, target, want):
    """Break caught: position_mode ignored (old engine never read it)."""
    p = plan(frame([100] * 4, target=target), V(execution={"position_mode": mode}))
    assert p["exec_pos"].tolist() == want


# --------------------------------------------------------------- simulation
def test_long_round_trip_applies_slippage_and_fees_on_both_sides():
    """Break caught: wrong slippage direction, fee base, or missing exit fee.
    E=10000, fee=0.001, slip=0.002, flat price 100. entry 100.2, exit 99.8.
    pnl=10000*(99.8/100.2-1)=-39.92016; fees=10+9.96008 -> 9940.11976."""
    c = V(costs={"fee_per_side": 0.001, "slippage_per_side": 0.002})
    m, t, eq = run(frame([100] * 4, target=[1, 1, 0, 0]), c)
    assert m["final_equity"] == pytest.approx(9940.11976, abs=1e-4)
    assert len(t) == 1 and t.loc[0, "side"] == "long"
    assert t.loc[0, "entry_price"] == pytest.approx(100.2)
    assert t.loc[0, "exit_price"] == pytest.approx(99.8)
    assert t.loc[0, "fees"] == pytest.approx(19.96008, abs=1e-4)
    assert t.loc[0, "pnl"] == pytest.approx(-59.88024, abs=1e-4)   # net of fees: -39.92016-19.96008


def test_short_profits_when_price_falls_and_pays_costs():
    """Break caught: short sign errors. entry 99.8 (sell low), exit 90.18 (buy high).
    pnl=+963.92786; fees=10+9.03607 -> 10944.89178."""
    c = V(costs={"fee_per_side": 0.001, "slippage_per_side": 0.002})
    m, t, _ = run(frame([100, 100, 90, 90], target=[-1, -1, 0, 0]), c)
    assert m["final_equity"] == pytest.approx(10944.89178, abs=1e-4)
    assert t.loc[0, "side"] == "short"


@pytest.mark.parametrize("sizing,want", [
    ({"equity_fraction": 0.5}, 10500.0),      # notional 5000 * +10%
    ({"equity_fraction": 1.0}, 11000.0),
])
def test_equity_fraction_scales_notional(sizing, want):
    c = V(risk=dict(BASE_CFG["risk"], **sizing))
    m, _, _ = run(frame([100, 100, 110, 110], target=[1, 1, 0, 0]), c)
    assert m["final_equity"] == pytest.approx(want)


def test_leverage_scales_notional():
    """Break caught: leverage ignored. notional 2*10000 * +10% = +2000."""
    c = V(execution={"leverage": 2}, risk={"margin_model": "fixed_mmr_candle_proxy"})
    m, _, _ = run(frame([100, 100, 110, 110], target=[1, 1, 0, 0]), c)
    assert m["final_equity"] == pytest.approx(12000.0)


def test_equity_curve_is_marked_to_market_while_trade_is_open():
    """Break caught: realized-only equity (old engine hid open-trade drawdown).
    long from open 100; mark at 80 -> equity 8000 before any exit; max DD = -20%."""
    df = frame([100, 100, 80, 100, 100], target=[1, 1, 1, 0, 0])
    m, _, eq = run(df, V())
    assert eq["equity"].tolist() == pytest.approx([10000, 10000, 8000, 10000, 10000, 10000])
    assert m["max_drawdown"] == pytest.approx(-0.2)
    assert m["exposure"] == pytest.approx(0.6)    # 3 of 5 bars held


def test_open_position_is_closed_at_last_close():
    """Break caught: position left open / valued at a stale price at end of data."""
    df = frame([100, 100, 100], closes=[100, 100, 110], target=[1, 1, 1])
    m, t, eq = run(df, V())
    assert m["final_equity"] == pytest.approx(11000.0)
    assert t.loc[0, "exit_price"] == pytest.approx(110.0)
    assert t.loc[0, "exit_reason"] == "end_of_data"
    assert pd.Timestamp(t.loc[0, "exit_time"]) == df.index[-1] + pd.Timedelta(minutes=15)
    assert m["buy_and_hold_return"] == pytest.approx(0.10)   # first open 100 -> last close 110


FUND_START = "2026-01-01 23:00"     # 6 bars: boundary j=4 is 00:00 (funding), final boundary 00:30


def _fund(rate):
    return pd.Series([rate], index=pd.DatetimeIndex(["2026-01-02 00:00"], tz="UTC"))


@pytest.mark.parametrize("target,rate,want", [
    ([1] * 6, 0.001, 9990.0),        # long pays positive funding: 10000*0.001
    ([-1] * 6, 0.001, 10010.0),      # short receives
    ([1] * 6, -0.001, 10010.0),      # long receives negative funding
    ([1, 1, 1, 0, 0, 0], 0.001, 9990.0),   # exits AT 00:00 open: held over the bar ending at T, so it pays
    ([1, 1, 0, 0, 0, 0], 0.001, 10000.0),  # flat before the snapshot: pays nothing
    ([0, 0, 0, 1, 1, 1], 0.001, 10000.0),  # opened exactly at 00:00: pays nothing
])
def test_funding_settlement_convention_and_sign(target, rate, want):
    """Break caught: funding sign flipped, or charged to a position not held at the snapshot."""
    c = V(costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                 "funding": {"mode": "cached_when_available", "fallback_rate_per_8h": 0.0}})
    m, _, _ = run(frame([100] * 6, target=target, start=FUND_START), c, _fund(rate))
    assert m["final_equity"] == pytest.approx(want)


@pytest.mark.parametrize("mode,series,want", [
    ("none", _fund(0.001), 10000.0),                                   # cached data ignored
    ("cached_when_available", pd.Series(dtype=float), 10000.0),        # no data -> no charge
    ("cached_with_fallback", pd.Series(dtype=float), 9999.0),          # fallback 0.0001*10000
    ("cached_with_fallback", _fund(0.001), 9990.0),                    # cached beats fallback
])
def test_funding_modes(mode, series, want):
    c = V(costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                 "funding": {"mode": mode, "fallback_rate_per_8h": 0.0001}})
    m, _, _ = run(frame([100] * 6, target=[1] * 6, start=FUND_START), c, series)
    assert m["final_equity"] == pytest.approx(want)


@pytest.mark.parametrize("series,want", [(_fund(0.001), 1.0), (pd.Series(dtype=float), 0.0)])
def test_funding_coverage_reports_share_of_settlements_with_data(series, want):
    c = V(costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                 "funding": {"mode": "cached_when_available", "fallback_rate_per_8h": 0.0}})
    m, _, _ = run(frame([100] * 6, target=[1] * 6, start=FUND_START), c, series)
    assert m["funding_coverage"] == want


def test_cached_funding_charges_nonstandard_four_hour_settlements():
    """Actual cached settlement timestamps, not just 00/08/16, determine funding charges."""
    c = V(costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                 "funding": {"mode": "cached_when_available", "fallback_rate_per_8h": 0.0}})
    df = frame([100] * 23, target=[1] * 23, start="2026-01-02 03:00")
    series = pd.Series([0.001, 0.001], index=pd.DatetimeIndex(
        ["2026-01-02 04:00", "2026-01-02 08:00"], tz="UTC"))
    m, _, _ = run(df, c, series)
    assert m["total_funding"] == pytest.approx(-20.0)
    assert m["final_equity"] == pytest.approx(9980.0)


def test_flat_before_funding_uses_actual_cached_settlement_times():
    c = V(execution={"flat_before_funding": {"enabled": True, "bars_before": 1,
                                             "funding_hours_utc": [0, 8, 16]}})
    df = frame([100] * 8, target=[1] * 8, start="2026-01-02 03:00")
    series = pd.Series([0.001], index=pd.DatetimeIndex(["2026-01-02 04:00"], tz="UTC"))
    p = eng.build_positions(df, c, funding=series)
    boundary_bar = pd.Timestamp("2026-01-02 03:45", tz="UTC")
    assert p.loc[boundary_bar, "flat_window"]
    assert p.loc[boundary_bar, "exec_pos"] == 0


def test_cached_required_rejects_missing_funding_cache(tmp_path):
    c = V(costs={"funding": {"mode": "cached_required"}})
    with pytest.raises(eng.DataError, match="needs a funding cache"):
        eng.load_funding(c, tmp_path)


def test_cached_required_loads_realized_funding_cache(tmp_path):
    c = V(costs={"funding": {"mode": "cached_required"}})
    path = tmp_path / "BTC-USDT-SWAP_funding_2026.csv.gz"
    pd.DataFrame({
        "funding_time_utc": ["2026-01-02T04:00:00Z", "2026-01-02T08:00:00Z"],
        "funding_rate": [0.0011, 0.0012],
        "realized_rate": [0.001, 0.001],
    }).to_csv(path, index=False, compression="gzip")
    series = eng.load_funding(c, tmp_path)
    assert series.index.tolist() == list(pd.to_datetime(
        ["2026-01-02T04:00:00Z", "2026-01-02T08:00:00Z"], utc=True))
    assert series.tolist() == pytest.approx([0.001, 0.001])


def test_cached_required_rejects_estimated_only_funding_cache(tmp_path):
    c = V(costs={"funding": {"mode": "cached_required"}})
    path = tmp_path / "BTC-USDT-SWAP_funding_2026.csv.gz"
    pd.DataFrame({
        "funding_time_utc": ["2026-01-02T04:00:00Z"],
        "funding_rate": [0.001],
    }).to_csv(path, index=False, compression="gzip")
    with pytest.raises(eng.DataError, match="requires realised settlement rates"):
        eng.load_funding(c, tmp_path)


def test_load_funding_deduplicates_identical_rows_from_overlapping_chunks(tmp_path):
    c = V(costs={"funding": {"mode": "cached_when_available"}})
    row = {"funding_time_utc": ["2026-01-02T04:00:00Z"], "realized_rate": [0.001]}
    for tag in ("part_a", "part_b"):
        pd.DataFrame(row).to_csv(
            tmp_path / f"BTC-USDT-SWAP_funding_{tag}.csv.gz",
            index=False, compression="gzip")
    series = eng.load_funding(c, tmp_path)
    assert len(series) == 1
    assert series.iloc[0] == pytest.approx(0.001)


def test_load_funding_rejects_conflicting_overlapping_chunk_rates(tmp_path):
    c = V(costs={"funding": {"mode": "cached_when_available"}})
    for tag, rate in (("part_a", 0.001), ("part_b", 0.002)):
        pd.DataFrame({
            "funding_time_utc": ["2026-01-02T04:00:00Z"],
            "realized_rate": [rate],
        }).to_csv(tmp_path / f"BTC-USDT-SWAP_funding_{tag}.csv.gz",
                  index=False, compression="gzip")
    with pytest.raises(eng.DataError, match="conflicting duplicate realised funding rates"):
        eng.load_funding(c, tmp_path)


def test_cached_required_validates_actual_variable_interval_series():
    c = V(costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                 "funding": {"mode": "cached_required", "fallback_rate_per_8h": 0.0}})
    df = frame([100] * 23, target=[1] * 23, start="2026-01-02 03:00")
    series = pd.Series([0.001, 0.001, 0.001], index=pd.DatetimeIndex(
        ["2026-01-02 04:00", "2026-01-02 08:00", "2026-01-02 12:00"], tz="UTC"),
        name="realized_rate")
    m, _, _ = run(df, c, series)
    assert m["total_funding"] == pytest.approx(-20.0)
    assert m["funding_coverage"] == 1.0


def test_cached_required_rejects_funding_gaps_over_eight_hours():
    c = V(costs={"funding": {"mode": "cached_required"}})
    df = frame([100] * 70, target=[1] * 70, start="2026-01-02 03:00")
    series = pd.Series([0.001, 0.001, 0.001], index=pd.DatetimeIndex(
        ["2026-01-02 04:00", "2026-01-02 20:00", "2026-01-03 00:00"], tz="UTC"),
        name="realized_rate")
    with pytest.raises(eng.DataError, match="gap longer than eight hours"):
        run(df, c, series)


def test_funding_events_must_align_with_execution_bar_boundaries():
    c = V(costs={"funding": {"mode": "cached_when_available"}})
    df = frame([100] * 23, target=[1] * 23, start="2026-01-02 03:00")
    series = pd.Series([0.001], index=pd.DatetimeIndex(["2026-01-02 04:05"], tz="UTC"))
    with pytest.raises(eng.DataError, match="align exactly"):
        run(df, c, series)


def test_leverage_wipeout_floors_equity_at_zero_and_stops_trading():
    """Break caught: negative equity. 20x long, -10% move: 10000 + 200000*(-0.1) < 0 -> liquidated at the mark."""
    c = V(execution={"leverage": 20}, risk={"margin_model": "fixed_mmr_candle_proxy"})
    m, t, eq = run(frame([100, 100, 90, 90], target=[1, 1, 1, 1]), c)
    assert m["final_equity"] == 0.0 and m["max_drawdown"] == pytest.approx(-1.0)
    assert t.loc[0, "exit_reason"] == "liquidated"
    assert (eq["equity"] >= 0).all()


# ------------------------------------------------------------------ metrics
def test_profit_factor_is_null_not_zero_when_there_are_no_losses():
    """Break caught: old engine reported 0.0 for a perfect record."""
    m, _, _ = run(frame([100, 100, 110, 110], target=[1, 1, 0, 0]), V())
    assert m["win_rate"] == 1.0 and m["profit_factor"] is None


def test_metrics_are_strict_json_when_there_are_no_trades():
    """Break caught: NaN sharpe/ratios leaking into metrics.json."""
    m, t, eq = run(frame([100] * 5, target=[0] * 5), V())
    json.dumps(m, allow_nan=False)
    assert m["trades"] == 0 and len(t) == 0


def test_in_and_out_of_sample_blocks_split_equity_at_configured_fraction():
    """10 bars, oos 0.3 -> split at boundary 7. eq[0]=10000, eq[7]=11000 (price 110), eq[10]=13200 (close 132).
    IS=+10%, OOS=13200/11000-1=+20%."""
    opens = [100, 100, 110, 110, 110, 110, 110, 110, 120, 120]
    closes = opens[:-1] + [132]
    m, _, _ = run(frame(opens, closes, target=[1] * 10), V())
    assert m["in_sample"]["net_return"] == pytest.approx(0.10)
    assert m["out_of_sample"]["net_return"] == pytest.approx(0.20)


# ------------------------------------------------------------ config schema
def _mut(path, value):
    c = copy.deepcopy(BASE_CFG)
    node = c
    for k in path[:-1]:
        node = node[k]
    if value is eng_DELETE:
        node.pop(path[-1], None)
    else:
        node[path[-1]] = value
    return c


eng_DELETE = object()


@pytest.mark.parametrize("path,value,needle", [
    (("execution", "force_flat_at_utc"), "23:45", "force_flat_at_utc"),
    (("execution", "force_flat_before_funding"), True, "force_flat_before_funding"),
    (("costs", "mystery"), 1, "mystery"),
    (("execution", "pyramiding"), True, "pyramiding"),
    (("costs", "funding"), "cached_when_available", "funding"),
    (("costs", "funding", "mode"), "magic", "mode"),
    (("execution", "position_mode"), "sideways", "position_mode"),
    (("costs", "fee_per_side"), -0.1, "fee_per_side"),
    (("signals", "fast_ema"), 50, "fast_ema"),          # fast >= slow(3)
])
def test_config_rejects_bad_or_unsupported_keys_loudly(path, value, needle):
    """Break caught: keys silently ignored (old engine never read 4 of them)."""
    with pytest.raises(eng.ConfigError, match=needle):
        eng.validate_config(_mut(path, value))


# --------------------------------------------------------------- data layer
def _data_cfg():
    return V(data={"start": "2027-01-01T00:00:00Z", "end": "2027-01-02T00:00:00Z"})


def _write_pair(d, ltf_rows, htf_rows):
    write_candles(d / "BTC-USDT-SWAP_15m_2027.csv.gz", ltf_rows)
    write_candles(d / "BTC-USDT-SWAP_1H_2027.csv.gz", htf_rows)


def test_load_data_finds_files_for_any_year_and_drops_unconfirmed_last_candle(tmp_path):
    """Break caught: hardcoded _2026 path; forming candle leaking into backtest."""
    l = [("2027-01-01T00:00:00Z", 1, 2, 1, 2, 1), ("2027-01-01T00:15:00Z", 2, 3, 2, 3, 1),
         ("2027-01-01T00:30:00Z", 3, 4, 3, 4, 0)]
    h = [("2027-01-01T00:00:00Z", 1, 4, 1, 3, 1)]
    _write_pair(tmp_path, l, h)
    df, htf = eng.load_data(_data_cfg(), data_dir=tmp_path)
    assert len(df) == 2 and df.index[-1] == pd.Timestamp("2027-01-01T00:15:00Z")
    assert len(htf) == 1


def test_load_data_rejects_duplicate_timestamps(tmp_path):
    l = [("2027-01-01T00:00:00Z", 1, 2, 1, 2, 1), ("2027-01-01T00:00:00Z", 2, 3, 2, 3, 1)]
    _write_pair(tmp_path, l, [("2027-01-01T00:00:00Z", 1, 4, 1, 3, 1)])
    with pytest.raises(eng.DataError, match="duplicate"):
        eng.load_data(_data_cfg(), data_dir=tmp_path)


# ------------------------------------------------------------------ signals
def _ltf_htf(ltf_closes, htf_closes):
    li = pd.date_range("2026-01-01", periods=len(ltf_closes), freq="15min", tz="UTC")
    hi = pd.date_range("2026-01-01", periods=len(htf_closes), freq="1h", tz="UTC")
    mk = lambda i, c: pd.DataFrame({"open": c, "high": c, "low": c, "close": c}, index=i, dtype=float)
    return mk(li, ltf_closes), mk(hi, htf_closes)


def test_higher_timeframe_bias_ignores_the_candle_still_forming():
    """Break caught: lookahead. Hour-5 candle closes at 06:00, so bars 05:00-05:30 (decided at 05:15-05:45)
    must not change when that candle's close changes."""
    base = [100.0] * 5
    ltf = [100.0] * 24
    out = []
    for last in (200.0, 50.0):
        df, htf = _ltf_htf(ltf, base + [last])
        s = eng.build_signals(df, htf, V())
        out.append(s[["long_bias", "short_bias"]].iloc[20:23].astype(bool).values.tolist())
    assert out[0] == out[1]


def test_require_alignment_false_lets_ltf_trend_trade_against_htf_bias():
    """Break caught: require_alignment ignored (old engine never read it)."""
    ltf = [100.0 + i for i in range(24)]            # LTF uptrend
    htf = [200.0 - 10 * i for i in range(6)]        # HTF downtrend
    df, h = _ltf_htf(ltf, htf)
    gated = eng.build_signals(df, h, V())["target"]
    c = V(signals={"higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False}})
    free = eng.build_signals(df, h, c)["target"]
    assert (gated == 1).sum() == 0
    assert (free.iloc[3:] == 1).all()


# ------------------------------------------------ range-sweep reversal family

def test_range_sweep_reversal_enters_on_rejection_and_exits_at_range_midpoint():
    df = pd.DataFrame({
        "high":  [10, 11, 12, 11, 11],
        "low":   [8, 9, 10, 7, 9],
        "close": [9, 10, 11, 9.5, 10.2],
    }, dtype=float)
    ok = np.ones(len(df), dtype=bool)
    got = eng.sg._range_sweep_raw(df, {"lookback": 3}, ok, ok)
    assert got.tolist() == [0, 0, 0, 1, 0]


def test_range_sweep_reversal_short_and_sweep_extreme_stop():
    short_df = pd.DataFrame({
        "high":  [10, 11, 12, 13, 11],
        "low":   [8, 9, 10, 9, 9],
        "close": [9, 10, 11, 10.5, 9.8],
    }, dtype=float)
    ok = np.ones(len(short_df), dtype=bool)
    short = eng.sg._range_sweep_raw(short_df, {"lookback": 3}, ok, ok)
    assert short.tolist() == [0, 0, 0, -1, 0]

    stop_df = pd.DataFrame({
        "high":  [10, 11, 12, 11, 8],
        "low":   [8, 9, 10, 7, 6.5],
        "close": [9, 10, 11, 9.5, 6.9],
    }, dtype=float)
    stopped = eng.sg._range_sweep_raw(stop_df, {"lookback": 3}, ok, ok)
    assert stopped.tolist() == [0, 0, 0, 1, 0]


def test_range_sweep_reversal_ignores_ambiguous_two_sided_sweep():
    df = pd.DataFrame({
        "high":  [10, 11, 12, 13],
        "low":   [8, 9, 10, 7],
        "close": [9, 10, 11, 9.5],
    }, dtype=float)
    ok = np.ones(len(df), dtype=bool)
    got = eng.sg._range_sweep_raw(df, {"lookback": 3}, ok, ok)
    assert got.tolist() == [0, 0, 0, 0]


def test_range_sweep_reversal_config_validation():
    # cfg() starts from the EMA BASE_CFG; remove its family-specific keys when
    # validating a different signal family so the raw config matches a real YAML.
    raw = cfg(signals={"type": "range_sweep_reversal", "lookback": 96})
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    good = eng.validate_config(raw)
    assert good["signals"]["type"] == "range_sweep_reversal"
    assert good["signals"]["lookback"] == 96

    invalid = cfg(signals={"type": "range_sweep_reversal", "lookback": 1})
    invalid["signals"].pop("fast_ema", None)
    invalid["signals"].pop("slow_ema", None)
    with pytest.raises(eng.ConfigError, match="lookback"):
        eng.validate_config(invalid)


# ------------------------------------------------------ trend pullback family

def test_trend_pullback_family_uses_reclaim_entries_and_slow_ema_exits():
    """Hand-traced 2/3 EMA example: pullback reclaim enters; slow-EMA cross exits."""
    closes = [10.0, 10.0, 10.0, 11.0, 12.0, 12.0, 10.0, 11.0, 10.0, 12.0, 13.0, 12.0, 11.0, 12.0, 13.0]
    df = pd.DataFrame({"close": closes})
    p = {"fast_ema": 2, "slow_ema": 3}
    ok = np.ones(len(df), dtype=bool)
    got = eng.sg._trend_pullback_raw(df, p, ok, ok)
    assert got.tolist() == [0, 0, 0, 1, 1, 1, -1, 0, -1, 1, 1, 0, 0, 1, 1]


def test_trend_pullback_higher_timeframe_gate_blocks_and_closes_positions():
    closes = [10.0, 10.0, 10.0, 11.0, 12.0, 12.0, 10.0, 11.0, 10.0, 12.0, 13.0, 12.0, 11.0, 12.0, 13.0]
    df = pd.DataFrame({"close": closes})
    p = {"fast_ema": 2, "slow_ema": 3}
    long_ok = np.ones(len(df), dtype=bool)
    short_ok = np.ones(len(df), dtype=bool)
    long_ok[4] = False  # turns the bullish regime gate off while long
    got = eng.sg._trend_pullback_raw(df, p, long_ok, short_ok)
    assert got[3:6].tolist() == [1, 0, 0]


def test_trend_pullback_family_config_validation():
    good = eng.validate_config(cfg(signals={"type": "trend_pullback", "fast_ema": 20, "slow_ema": 50}))
    assert good["signals"]["type"] == "trend_pullback"
    with pytest.raises(eng.ConfigError, match="fast_ema"):
        eng.validate_config(cfg(signals={"type": "trend_pullback", "fast_ema": 50, "slow_ema": 20}))


# ------------------------------------------------- turnover controls (state machine)
NAN = float("nan")


@pytest.mark.parametrize("name,gap,long_ok,short_ok,band,hold,want", [
    # defaults reproduce the plain rule: long while gap>0, short while gap<0, flat at exactly 0
    ("plain", [0.01, 0.02, -0.01, 0.0, 0.01], [1] * 5, [1] * 5, 0.0, 0, [1, 1, -1, 0, 1]),
    # entry needs |gap| > band, but an open trade is only exited when the gap crosses zero (hysteresis)
    ("band", [0.01, 0.02, 0.01, -0.01, -0.02, -0.01], [1] * 6, [1] * 6, 0.015, 0, [0, 1, 1, 0, -1, -1]),
    # cannot leave a trade until it has been held min_hold bars; entry from flat is never delayed
    ("hold", [0.01, -0.01, -0.01, -0.01, -0.01, -0.01], [1] * 6, [1] * 6, 0.0, 3, [1, 1, 1, -1, -1, -1]),
    # higher-timeframe gate blocks entries...
    ("gate_blocks_entry", [0.01, 0.01], [0, 1], [1, 1], 0.0, 0, [0, 1]),
    # ...and ends an open trade when it turns off
    ("gate_ends_trade", [0.01, 0.01, 0.01], [1, 1, 0], [1, 1, 1], 0.0, 0, [1, 1, 0]),
    # undefined gap (EMA warm-up) means flat
    ("nan_is_flat", [0.01, NAN, 0.01], [1] * 3, [1] * 3, 0.0, 0, [1, 0, 1]),
])
def test_trend_state_machine(name, gap, long_ok, short_ok, band, hold, want):
    """Break caught: wrong entry/exit/hold rule. Expected arrays are hand-traced (see case names)."""
    got = eng.apply_trend_state(np.array(gap, float), np.array(long_ok, bool), np.array(short_ok, bool), band, hold)
    assert got.tolist() == want


@pytest.mark.parametrize("key,value", [("entry_band", -0.001), ("min_hold_bars", -1), ("min_hold_bars", 1.5)])
def test_turnover_options_are_validated(key, value):
    with pytest.raises(eng.ConfigError, match=key):
        eng.validate_config(_mut(("signals", key), value))


def test_build_signals_applies_min_hold_end_to_end():
    """Break caught: turnover options accepted but not wired into the signal. Down-up-down closes make the
    EMA gap flip sign; with a long hold the number of position changes must fall."""
    closes = ([100.0 + 3 * (i % 4) for i in range(60)])
    df, h = _ltf_htf(closes, [100.0] * 15)
    free = V(signals={"higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False}})
    held = V(signals={"min_hold_bars": 8,
                      "higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False}})
    n_free = int((eng.build_signals(df, h, free)["target"].diff().fillna(0) != 0).sum())
    n_held = int((eng.build_signals(df, h, held)["target"].diff().fillna(0) != 0).sum())
    assert n_held < n_free


# ------------------------------------------- settlement hours vs flat-window hours
def test_funding_settles_at_every_exchange_settlement_even_if_flat_window_covers_only_one():
    """Break caught: funding_hours_utc (which settlements to avoid) also decided which settlements are charged,
    so flat_before_funding with hours [0] silently stopped charging 08:00 and 16:00 funding.
    Long held across 08:00 (bar 07:45 ends at 08:00), rate 0.001 on 10000 -> -10."""
    c = V(execution={"flat_before_funding": {"enabled": False, "bars_before": 1, "funding_hours_utc": [0]}},
          costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                 "funding": {"mode": "cached_when_available", "fallback_rate_per_8h": 0.0}})
    fund = pd.Series([0.001], index=pd.DatetimeIndex(["2026-01-02 08:00"], tz="UTC"))
    m, _, _ = run(frame([100] * 6, target=[1] * 6, start="2026-01-02 07:00"), c, fund)
    assert m["final_equity"] == pytest.approx(9990.0)
    assert m["funding_coverage"] == 1.0


# ------------------------------------------------------ sortino and turnover
def test_sortino_uses_downside_deviation_over_all_bars():
    """Equity 10000,10000,11000,10450,10450,10450 -> bar returns [0,+10%,-5%,0,0]; mean 0.01;
    downside deviation sqrt(0.05^2/5)=sqrt(0.0005); 15m bars -> sqrt(525600/15) annualisation."""
    df = frame([100, 100, 110, 104.5, 104.5], closes=[100, 100, 110, 104.5, 104.5], target=[1, 1, 1, 0, 0])
    m, _, _ = run(df, V())
    want = 0.01 / (0.0005 ** 0.5) * (35040 ** 0.5)
    assert m["sortino"] == pytest.approx(want, rel=1e-6)


def test_sortino_is_null_when_there_is_no_downside():
    m, _, _ = run(frame([100, 100, 110, 110], target=[1, 1, 0, 0]), V())
    assert m["sortino"] is None


def test_turnover_counts_entry_and_exit_notional_in_multiples_of_initial_equity():
    """Long 10000 notional entered at 100 and exited at 110: entry 10000 + exit 11000 = 21000 -> 2.1x."""
    m, _, _ = run(frame([100, 100, 110, 110], target=[1, 1, 0, 0]), V())
    assert m["turnover_x"] == pytest.approx(2.1)


# ----------------------------------------- volume-climax exhaustion family

def _climax_cfg():
    raw = cfg(signals={
        "type": "volume_climax_exhaustion",
        "volume_window": 3, "volume_mult": 3.0,
        "atr_period": 3, "range_atr_mult": 2.0,
        "close_extreme_fraction": 0.20, "reward_r": 2.0,
        "higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False},
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    return eng.validate_config(raw)


def test_volume_climax_long_requires_next_bar_confirmation_and_uses_frozen_2r_target():
    idx = pd.date_range("2026-01-01", periods=8, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [100, 100, 100, 100, 100, 92, 98, 98],
        "high": [100, 100, 100, 100, 101, 98, 112, 100],
        "low":  [100, 100, 100, 100, 90, 91, 97, 98],
        "close":[100, 100, 100, 100, 91, 97, 112, 99],
        "vol_contracts": [10, 10, 10, 10, 100, 10, 10, 10],
    }, index=idx, dtype=float)
    c = _climax_cfg()
    got = eng.build_signals(df, pd.DataFrame({
        "open": [100] * 3, "high": [100] * 3, "low": [100] * 3, "close": [100] * 3,
    }, index=pd.date_range("2026-01-01", periods=3, freq="1h", tz="UTC")), c)["target"]
    assert got.tolist() == [0, 0, 0, 0, 0, 1, 0, 0]


def test_volume_climax_short_is_the_exact_mirror():
    idx = pd.date_range("2026-01-01", periods=8, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [100, 100, 100, 100, 100, 108, 102, 102],
        "high": [100, 100, 100, 100, 110, 109, 103, 102],
        "low":  [100, 100, 100, 100, 99, 101, 88, 101],
        "close":[100, 100, 100, 100, 109, 103, 88, 101],
        "vol_contracts": [10, 10, 10, 10, 100, 10, 10, 10],
    }, index=idx, dtype=float)
    htf = pd.DataFrame({
        "open": [100] * 3, "high": [100] * 3, "low": [100] * 3, "close": [100] * 3,
    }, index=pd.date_range("2026-01-01", periods=3, freq="1h", tz="UTC"))
    got = eng.build_signals(df, htf, _climax_cfg())["target"]
    assert got.tolist() == [0, 0, 0, 0, 0, -1, 0, 0]


def test_volume_climax_requires_volume_and_validates_frozen_parameters():
    c = _climax_cfg()
    df = pd.DataFrame({
        "open": [100] * 5, "high": [100] * 5, "low": [100] * 5, "close": [100] * 5,
    }, index=pd.date_range("2026-01-01", periods=5, freq="15min", tz="UTC"))
    htf = pd.DataFrame({
        "open": [100], "high": [100], "low": [100], "close": [100],
    }, index=pd.date_range("2026-01-01", periods=1, freq="1h", tz="UTC"))
    with pytest.raises(eng.DataError, match="volume column"):
        eng.build_signals(df, htf, c)

    bad = cfg(signals={
        "type": "volume_climax_exhaustion", "volume_window": 96, "volume_mult": 3.0,
        "atr_period": 96, "range_atr_mult": 2.0,
        "close_extreme_fraction": 0.75, "reward_r": 2.0,
    })
    bad["signals"].pop("fast_ema", None)
    bad["signals"].pop("slow_ema", None)
    with pytest.raises(eng.ConfigError, match="close_extreme_fraction"):
        eng.validate_config(bad)


# -------------------------------- choppiness-to-expansion family

def _choppiness_cfg():
    raw = cfg(signals={
        "type": "choppiness_volatility_expansion",
        "chop_period": 2, "chop_threshold": 61.8,
        "atr_period": 2, "atr_baseline_period": 2,
        "higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False},
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    # BASE_CFG intentionally omits optional engine sections; add exits explicitly.
    raw["exits"] = {"atr_period": 2, "stop_atr": 2.0}
    return eng.validate_config(raw)


def test_choppiness_index_matches_log_scaled_true_range_ratio():
    high = pd.Series([11.0, 12.0, 13.0])
    low = pd.Series([9.0, 10.0, 11.0])
    close = pd.Series([10.0, 11.0, 12.0])
    got = sg.choppiness_index(high, low, close, 2)
    expected = 100.0 * np.log10(4.0 / 3.0) / np.log10(2.0)
    assert np.isnan(got.iloc[0])
    assert got.iloc[1] == pytest.approx(expected)


@pytest.mark.parametrize("closes,want", [
    ([10, 10, 11, 12, 11], [0, 0, 1, 1, 0]),
    ([10, 10, 9, 8, 9], [0, 0, -1, -1, 0]),
])
def test_choppiness_expansion_enters_on_regime_cross_and_exits_when_chop_returns(
        monkeypatch, closes, want):
    idx = pd.date_range("2026-01-01", periods=5, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [10, 10, 10, 10, 10],
        "high": [11, 11, 11, 12, 11],
        "low": [9, 9, 9, 8, 9],
        "close": closes,
    }, index=idx, dtype=float)
    monkeypatch.setattr(sg, "choppiness_index", lambda *args: pd.Series(
        [70.0, 65.0, 60.0, 55.0, 65.0], index=idx))
    monkeypatch.setattr(sg, "atr", lambda *args: pd.Series(
        [1.0, 1.0, 2.0, 2.0, 2.0], index=idx))
    cfg_ok = _choppiness_cfg()
    got = sg.FAMILIES["choppiness_volatility_expansion"].raw_target(
        df, cfg_ok["signals"], np.ones(len(df), dtype=bool), np.ones(len(df), dtype=bool))
    assert got.tolist() == want


@pytest.mark.parametrize("closes,atr_values", [
    ([10, 10, 11, 12, 12], [1.0, 1.0, 1.0, 1.0, 1.0]),  # directional candle, no expansion
    ([10, 10, 10, 10, 10], [1.0, 1.0, 2.0, 2.0, 2.0]),  # expansion, but no candle direction
])
def test_choppiness_expansion_requires_both_direction_and_atr_expansion(monkeypatch, closes, atr_values):
    idx = pd.date_range("2026-01-01", periods=5, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [10, 10, 10, 10, 10],
        "high": [11, 11, 11, 11, 11],
        "low": [9, 9, 9, 9, 9],
        "close": closes,
    }, index=idx, dtype=float)
    monkeypatch.setattr(sg, "choppiness_index", lambda *args: pd.Series(
        [70.0, 65.0, 60.0, 55.0, 55.0], index=idx))
    monkeypatch.setattr(sg, "atr", lambda *args: pd.Series(atr_values, index=idx))
    cfg_ok = _choppiness_cfg()
    got = sg.FAMILIES["choppiness_volatility_expansion"].raw_target(
        df, cfg_ok["signals"], np.ones(len(df), dtype=bool), np.ones(len(df), dtype=bool))
    assert got.tolist() == [0, 0, 0, 0, 0]


def test_choppiness_expansion_config_rejects_boundary_threshold():
    raw = cfg(signals={
        "type": "choppiness_volatility_expansion",
        "chop_period": 96, "chop_threshold": 100.0,
        "atr_period": 14, "atr_baseline_period": 96,
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    with pytest.raises(eng.ConfigError, match="chop_threshold"):
        eng.validate_config(raw)


# -------------------------------- ADX/DMI directional-strength transition

def _adx_dmi_cfg():
    raw = cfg(signals={
        "type": "adx_dmi_transition",
        "period": 2, "adx_threshold": 20.0,
        "higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False},
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    raw["exits"] = {"atr_period": 2, "stop_atr": 2.0}
    return eng.validate_config(raw)


def test_directional_movement_returns_ordered_dmi_and_defined_adx():
    idx = pd.RangeIndex(8)
    high = pd.Series([10, 11, 12, 13, 14, 15, 16, 17], index=idx, dtype=float)
    low = pd.Series([9, 10, 11, 12, 13, 14, 15, 16], index=idx, dtype=float)
    close = pd.Series([9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5], index=idx, dtype=float)
    plus_di, minus_di, adx_values = sg.directional_movement(high, low, close, 2)
    assert plus_di.iloc[-1] > minus_di.iloc[-1]
    assert np.isnan(adx_values.iloc[1])
    assert np.isfinite(adx_values.iloc[-1])
    assert adx_values.iloc[-1] == pytest.approx(100.0)


@pytest.mark.parametrize("plus,minus,want", [
    ([10, 12, 18, 18, 12], [20, 18, 12, 10, 18], [0, 0, 1, 1, 0]),
    ([20, 18, 12, 10, 18], [10, 12, 18, 18, 12], [0, 0, -1, -1, 0]),
])
def test_adx_dmi_enters_on_strength_transition_and_exits_when_leadership_fails(
        monkeypatch, plus, minus, want):
    idx = pd.date_range("2026-01-01", periods=5, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [10, 10, 10, 10, 10],
        "high": [11, 11, 12, 13, 12],
        "low": [9, 9, 8, 7, 8],
        "close": [10, 10, 11, 12, 10],
    }, index=idx, dtype=float)
    monkeypatch.setattr(sg, "directional_movement", lambda *args: (
        pd.Series(plus, index=idx, dtype=float),
        pd.Series(minus, index=idx, dtype=float),
        pd.Series([10.0, 19.0, 21.0, 25.0, 24.0], index=idx),
    ))
    c = _adx_dmi_cfg()
    got = sg.FAMILIES["adx_dmi_transition"].raw_target(
        df, c["signals"], np.ones(len(df), dtype=bool), np.ones(len(df), dtype=bool))
    assert got.tolist() == want


def test_adx_dmi_requires_threshold_cross_and_validates_parameters(monkeypatch):
    idx = pd.date_range("2026-01-01", periods=4, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [10] * 4, "high": [11] * 4, "low": [9] * 4, "close": [10] * 4,
    }, index=idx, dtype=float)
    monkeypatch.setattr(sg, "directional_movement", lambda *args: (
        pd.Series([30.0] * 4, index=idx), pd.Series([10.0] * 4, index=idx),
        pd.Series([22.0, 23.0, 24.0, 25.0], index=idx),
    ))
    c = _adx_dmi_cfg()
    got = sg.FAMILIES["adx_dmi_transition"].raw_target(
        df, c["signals"], np.ones(4, dtype=bool), np.ones(4, dtype=bool))
    assert got.tolist() == [0, 0, 0, 0]

    bad = cfg(signals={"type": "adx_dmi_transition", "period": 14, "adx_threshold": 0.0})
    bad["signals"].pop("fast_ema", None)
    bad["signals"].pop("slow_ema", None)
    with pytest.raises(eng.ConfigError, match="adx_threshold"):
        eng.validate_config(bad)


# -------------------------------- CMF pressure-persistence family

def _cmf_cfg():
    raw = cfg(signals={
        "type": "cmf_pressure_persistence",
        "cmf_period": 2, "pressure_threshold": 0.10,
        "release_threshold": 0.05, "persistence_bars": 2,
        "higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False},
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    raw["exits"] = {"atr_period": 2, "stop_atr": 2.0}
    return eng.validate_config(raw)


def test_chaikin_money_flow_matches_close_location_weighted_volume():
    high = pd.Series([12.0, 12.0, 12.0])
    low = pd.Series([8.0, 8.0, 8.0])
    close = pd.Series([11.0, 9.0, 10.0])
    volume = pd.Series([10.0, 30.0, 20.0])
    got = sg.chaikin_money_flow(high, low, close, volume, 2)
    # Multipliers are +0.5, -0.5, 0; rolling CMF at bar 1 is (-10)/(40)=-0.25.
    assert np.isnan(got.iloc[0])
    assert got.iloc[1] == pytest.approx(-0.25)
    # The last two bars contribute -15 + 0 money-flow volume over 50 volume.
    assert got.iloc[2] == pytest.approx(-15.0 / 50.0)


@pytest.mark.parametrize("values,want", [
    ([0.0, 0.12, 0.11, 0.14, 0.08, 0.04], [0, 0, 1, 1, 1, 0]),
    ([0.0, -0.12, -0.11, -0.14, -0.08, -0.04], [0, 0, -1, -1, -1, 0]),
])
def test_cmf_pressure_requires_persistence_and_exits_at_release_band(monkeypatch, values, want):
    idx = pd.date_range("2026-01-01", periods=len(values), freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [10.0] * len(values), "high": [11.0] * len(values),
        "low": [9.0] * len(values), "close": [10.5] * len(values),
        "vol_contracts": [100.0] * len(values),
    }, index=idx)
    monkeypatch.setattr(sg, "chaikin_money_flow", lambda *args: pd.Series(values, index=idx))
    c = _cmf_cfg()
    got = sg.FAMILIES["cmf_pressure_persistence"].raw_target(
        df, c["signals"], np.ones(len(df), dtype=bool), np.ones(len(df), dtype=bool))
    assert got.tolist() == want


def test_cmf_pressure_requires_volume_and_rejects_invalid_volume():
    c = _cmf_cfg()
    idx = pd.date_range("2026-01-01", periods=4, freq="15min", tz="UTC")
    base = pd.DataFrame({
        "open": [10.0] * 4, "high": [11.0] * 4,
        "low": [9.0] * 4, "close": [10.0] * 4,
    }, index=idx)
    with pytest.raises(eng.DataError, match="volume column"):
        sg.FAMILIES["cmf_pressure_persistence"].raw_target(
            base, c["signals"], np.ones(4, dtype=bool), np.ones(4, dtype=bool))
    for invalid in ([1.0, 1.0, -1.0, 1.0], [1.0, 1.0, np.nan, 1.0]):
        bad = base.assign(vol_contracts=invalid)
        with pytest.raises(eng.DataError, match="finite and non-negative"):
            sg.FAMILIES["cmf_pressure_persistence"].raw_target(
                bad, c["signals"], np.ones(4, dtype=bool), np.ones(4, dtype=bool))


def test_cmf_pressure_config_rejects_release_not_below_pressure():
    raw = cfg(signals={
        "type": "cmf_pressure_persistence", "cmf_period": 96,
        "pressure_threshold": 0.10, "release_threshold": 0.10,
        "persistence_bars": 3,
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    with pytest.raises(eng.ConfigError, match="release_threshold"):
        eng.validate_config(raw)


# --------------------------------------------------------------- UTC-day VWAP acceptance family

def _vwap_acceptance_cfg():
    raw = cfg(signals={
        "type": "vwap_daily_acceptance",
        "higher_timeframe": {"fast_ema": 2, "slow_ema": 3, "require_alignment": False},
    })
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    raw["exits"] = {"atr_period": 14, "stop_atr": 2.0}
    return eng.validate_config(raw)


def test_daily_quote_base_vwap_uses_exchange_volumes_and_resets_at_utc_midnight():
    idx = pd.date_range("2026-01-01 23:30", periods=4, freq="15min", tz="UTC")
    base = pd.Series([2.0, 3.0, 4.0, 2.0], index=idx)
    quote = pd.Series([20.0, 36.0, 52.0, 30.0], index=idx)
    got = sg.daily_quote_base_vwap(idx, base, quote)
    assert got.tolist() == pytest.approx([10.0, 56.0 / 5.0, 13.0, 82.0 / 6.0])


@pytest.mark.parametrize("base,quote", [
    ([1.0, 0.0], [10.0, 1.0]),
    ([1.0, 1.0], [10.0, 0.0]),
    ([1.0, -1.0], [10.0, 10.0]),
    ([1.0, np.nan], [10.0, 10.0]),
])
def test_daily_quote_base_vwap_rejects_invalid_volume_pairs(base, quote):
    idx = pd.date_range("2026-01-01", periods=2, freq="15min", tz="UTC")
    with pytest.raises(eng.DataError, match="VWAP"):
        sg.daily_quote_base_vwap(idx, pd.Series(base, index=idx), pd.Series(quote, index=idx))


def test_vwap_acceptance_requires_cross_plus_second_close_and_exits_on_reclaim(monkeypatch):
    idx = pd.date_range("2026-01-01 10:00", periods=6, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [9.0, 10.0, 11.0, 12.0, 10.0, 9.0],
        "high": [10.0, 12.0, 13.0, 13.0, 11.0, 10.0],
        "low": [8.0, 9.0, 10.0, 10.0, 7.0, 7.0],
        "close": [9.0, 11.0, 12.0, 11.0, 8.0, 8.0],
        "vol_base": [1.0] * 6, "vol_quote": [10.0] * 6,
    }, index=idx)
    monkeypatch.setattr(sg, "daily_quote_base_vwap", lambda *args: pd.Series([10.0] * 6, index=idx))
    monkeypatch.setattr(sg, "atr", lambda *args: pd.Series([1.0] * 6, index=idx))
    c = _vwap_acceptance_cfg()
    got = sg.FAMILIES["vwap_daily_acceptance"].raw_target(
        df, c["signals"], np.ones(6, dtype=bool), np.ones(6, dtype=bool))
    assert got.tolist() == [0, 0, 1, 1, 0, -1]


def test_vwap_acceptance_does_not_carry_cross_or_position_over_utc_reset(monkeypatch):
    idx = pd.date_range("2026-01-01 23:30", periods=4, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [9.0, 10.0, 11.0, 12.0], "high": [10.0, 12.0, 13.0, 13.0],
        "low": [8.0, 9.0, 10.0, 10.0], "close": [9.0, 11.0, 12.0, 12.0],
        "vol_base": [1.0] * 4, "vol_quote": [10.0] * 4,
    }, index=idx)
    monkeypatch.setattr(sg, "daily_quote_base_vwap", lambda *args: pd.Series([10.0] * 4, index=idx))
    monkeypatch.setattr(sg, "atr", lambda *args: pd.Series([1.0] * 4, index=idx))
    c = _vwap_acceptance_cfg()
    got = sg.FAMILIES["vwap_daily_acceptance"].raw_target(
        df, c["signals"], np.ones(4, dtype=bool), np.ones(4, dtype=bool))
    assert got.tolist() == [0, 0, 0, 0]


def test_vwap_acceptance_flattens_at_utc_day_boundary(monkeypatch):
    idx = pd.date_range("2026-01-01 23:00", periods=5, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [9.0, 10.0, 11.0, 12.0, 12.0], "high": [10.0, 12.0, 13.0, 13.0, 13.0],
        "low": [8.0, 9.0, 10.0, 10.0, 10.0], "close": [9.0, 11.0, 12.0, 12.0, 12.0],
        "vol_base": [1.0] * 5, "vol_quote": [10.0] * 5,
    }, index=idx)
    monkeypatch.setattr(sg, "daily_quote_base_vwap", lambda *args: pd.Series([10.0] * 5, index=idx))
    monkeypatch.setattr(sg, "atr", lambda *args: pd.Series([1.0] * 5, index=idx))
    c = _vwap_acceptance_cfg()
    got = sg.FAMILIES["vwap_daily_acceptance"].raw_target(
        df, c["signals"], np.ones(5, dtype=bool), np.ones(5, dtype=bool))
    assert got.tolist() == [0, 0, 1, 0, 0]
    plan_df = pd.DataFrame({"target": got}, index=idx)
    positions = eng.build_positions(plan_df, c)
    assert positions["exec_pos"].tolist() == [0, 0, 0, 1, 0]


def test_vwap_acceptance_requires_both_volume_columns():
    idx = pd.date_range("2026-01-01", periods=4, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [10.0] * 4, "high": [11.0] * 4, "low": [9.0] * 4, "close": [10.0] * 4,
        "vol_base": [1.0] * 4,
    }, index=idx)
    c = _vwap_acceptance_cfg()
    with pytest.raises(eng.DataError, match="vol_base.*vol_quote"):
        sg.FAMILIES["vwap_daily_acceptance"].raw_target(
            df, c["signals"], np.ones(4, dtype=bool), np.ones(4, dtype=bool))


def test_vwap_acceptance_waits_for_valid_atr_warmup(monkeypatch):
    idx = pd.date_range("2026-01-01 10:00", periods=4, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open": [9.0, 10.0, 11.0, 12.0], "high": [10.0, 12.0, 13.0, 13.0],
        "low": [8.0, 9.0, 10.0, 10.0], "close": [9.0, 11.0, 12.0, 12.0],
        "vol_base": [1.0] * 4, "vol_quote": [10.0] * 4,
    }, index=idx)
    monkeypatch.setattr(sg, "daily_quote_base_vwap", lambda *args: pd.Series([10.0] * 4, index=idx))
    monkeypatch.setattr(sg, "atr", lambda *args: pd.Series([np.nan] * 4, index=idx))
    c = _vwap_acceptance_cfg()
    got = sg.FAMILIES["vwap_daily_acceptance"].raw_target(
        df, c["signals"], np.ones(4, dtype=bool), np.ones(4, dtype=bool))
    assert got.tolist() == [0, 0, 0, 0]

# ------------------------------------------------ normalized Ease of Movement
def test_normalized_eom_formula_and_prior_only_warmup():
    close = pd.Series(100.0 + 0.1 * np.arange(210))
    high, low = close + 1.0, close - 1.0
    quote = pd.Series(np.full(len(close), 100.0))
    eom, trigger = sg.normalized_ease_of_movement(high, low, close, quote, window=96)
    prior_close = close.iloc[95]
    expected = (0.1 / prior_close) * (2.0 / prior_close)
    assert eom.iloc[96] == pytest.approx(expected)
    assert pd.isna(eom.iloc[95])
    assert pd.isna(trigger.iloc[191])
    assert np.isfinite(trigger.iloc[192])


@pytest.mark.parametrize("field,values", [
    ("vol_quote", [100.0, 0.0, 100.0]),
    ("vol_quote", [100.0, -1.0, 100.0]),
    ("vol_quote", [100.0, np.nan, 100.0]),
    ("close", [100.0, 0.0, 100.0]),
    ("high", [100.0, 98.0, 100.0]),
])
def test_normalized_eom_rejects_invalid_market_data(field, values):
    high = pd.Series([101.0, 101.0, 101.0])
    low = pd.Series([99.0, 99.0, 99.0])
    close = pd.Series([100.0, 100.0, 100.0])
    quote = pd.Series([100.0, 100.0, 100.0])
    {"high": high, "close": close, "vol_quote": quote}[field].iloc[1] = values[1]
    if field == "high":
        high.iloc[1] = values[1]
    with pytest.raises(eng.DataError):
        sg.normalized_ease_of_movement(high, low, close, quote, window=2)


def test_normalized_eom_entry_and_zero_cross_exit(monkeypatch):
    eom = pd.Series([0.1, 0.1, 0.1, 0.5, 0.2, 0.0])
    trigger = pd.Series([0.2, 0.2, 0.2, 0.3, 0.3, 0.3])
    monkeypatch.setattr(sg, "normalized_ease_of_movement", lambda *args, **kwargs: (eom, trigger))
    monkeypatch.setattr(sg, "atr", lambda *args, **kwargs: pd.Series(np.ones(6)))
    df = pd.DataFrame({"open": [100.0] * 6, "high": [101.0] * 6,
                       "low": [99.0] * 6, "close": [100.0] * 6,
                       "vol_quote": [100.0] * 6})
    got = sg._normalized_eom_continuation_raw(
        df, {}, np.ones(6, dtype=bool), np.ones(6, dtype=bool))
    assert got.tolist() == [0, 0, 0, 1, 1, 0]

def test_normalized_eom_short_entry_and_zero_cross_exit(monkeypatch):
    eom = pd.Series([-0.1, -0.1, -0.1, -0.5, -0.2, 0.0])
    trigger = pd.Series([0.2, 0.2, 0.2, 0.3, 0.3, 0.3])
    monkeypatch.setattr(sg, "normalized_ease_of_movement", lambda *args, **kwargs: (eom, trigger))
    monkeypatch.setattr(sg, "atr", lambda *args, **kwargs: pd.Series(np.ones(6)))
    df = pd.DataFrame({"open": [100.0] * 6, "high": [101.0] * 6,
                       "low": [99.0] * 6, "close": [100.0] * 6,
                       "vol_quote": [100.0] * 6})
    got = sg._normalized_eom_continuation_raw(
        df, {}, np.ones(6, dtype=bool), np.ones(6, dtype=bool))
    assert got.tolist() == [0, 0, 0, -1, -1, 0]


def test_normalized_eom_requires_quote_turnover_column():
    df = pd.DataFrame({"open": [100.0] * 3, "high": [101.0] * 3,
                       "low": [99.0] * 3, "close": [100.0] * 3})
    with pytest.raises(eng.DataError, match="vol_quote"):
        sg._normalized_eom_continuation_raw(
            df, {}, np.ones(3, dtype=bool), np.ones(3, dtype=bool))


# ----------------------------------------------------- Aroon directional persistence v1


def test_aroon_oscillator_uses_recent_extreme_age_and_latest_tie():
    high = pd.Series([5.0, 2.0, 5.0, 4.0, 3.0])
    low = pd.Series([4.0, 1.0, 3.0, 0.0, 2.0])
    up, down, osc = sg.aroon_oscillator(high, low, period=3)
    assert np.isnan(osc.iloc[0]) and np.isnan(osc.iloc[1])
    # At index 2, tied high 5.0 is most recent (age 0); low 1.0 is age 1.
    assert up.iloc[2] == pytest.approx(100.0)
    assert down.iloc[2] == pytest.approx(50.0)
    assert osc.iloc[2] == pytest.approx(50.0)
    # At index 3, high 5.0 is age 1 and low 0.0 is current.
    assert up.iloc[3] == pytest.approx(50.0)
    assert down.iloc[3] == pytest.approx(100.0)
    assert osc.iloc[3] == pytest.approx(-50.0)


@pytest.mark.parametrize("high,low", [
    ([1.0, np.nan, 2.0], [0.0, 0.0, 1.0]),
    ([1.0, 2.0, 2.0], [0.0, 3.0, 1.0]),
])
def test_aroon_rejects_nonfinite_or_inconsistent_ohlc(high, low):
    with pytest.raises(eng.DataError):
        sg.aroon_oscillator(pd.Series(high), pd.Series(low), period=3)


def test_aroon_directional_persistence_enters_at_threshold_and_exits_at_zero(monkeypatch):
    oscillator = pd.Series([-100.0, 0.0, 50.0, 60.0, 20.0, 0.0,
                            -60.0, -20.0, 0.0])
    monkeypatch.setattr(sg, "aroon_oscillator",
                        lambda *args, **kwargs: (oscillator, oscillator, oscillator))
    monkeypatch.setattr(sg, "atr", lambda *args, **kwargs: pd.Series(np.ones(len(oscillator))))
    df = pd.DataFrame({"open": [100.0] * len(oscillator), "high": [101.0] * len(oscillator),
                       "low": [99.0] * len(oscillator), "close": [100.0] * len(oscillator)})
    got = sg._aroon_directional_persistence_raw(
        df, {}, np.ones(len(oscillator), dtype=bool), np.ones(len(oscillator), dtype=bool))
    assert got.tolist() == [0, 0, 0, 1, 1, 0, -1, -1, 0]


def test_aroon_directional_persistence_waits_for_indicator_and_atr_warmup(monkeypatch):
    oscillator = pd.Series([np.nan, np.nan, 60.0, 70.0])
    atr_values = pd.Series([np.nan, np.nan, np.nan, 1.0])
    monkeypatch.setattr(sg, "aroon_oscillator",
                        lambda *args, **kwargs: (oscillator, oscillator, oscillator))
    monkeypatch.setattr(sg, "atr", lambda *args, **kwargs: atr_values)
    df = pd.DataFrame({"open": [100.0] * 4, "high": [101.0] * 4,
                       "low": [99.0] * 4, "close": [100.0] * 4})
    got = sg._aroon_directional_persistence_raw(
        df, {}, np.ones(4, dtype=bool), np.ones(4, dtype=bool))
    assert got.tolist() == [0, 0, 0, 0]


def test_aroon_config_accepts_frozen_family_and_has_no_tunable_signal_params():
    raw = cfg(signals={"type": "aroon_directional_persistence"})
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    normalized = eng.validate_config(raw)
    assert normalized["signals"]["type"] == "aroon_directional_persistence"



def test_bb_compression_breakout_requires_prior_compression_and_exits_on_band_reentry(monkeypatch):
    n = 100
    idx = pd.RangeIndex(n)
    half_width = np.array([10.0] * 96 + [1.0, 10.0, 10.0, 10.0])
    mid = pd.Series(np.full(n, 100.0), index=idx)
    upper = mid + pd.Series(half_width, index=idx)
    lower = mid - pd.Series(half_width, index=idx)
    close = pd.Series(np.full(n, 100.0), index=idx)
    close.iloc[97] = 111.0  # Cross above the upper band after the compression bar.
    close.iloc[98] = 109.0  # Re-enter the upper band and exit.
    monkeypatch.setattr(sg, "bollinger", lambda *args, **kwargs: (mid, upper, lower))
    df = pd.DataFrame({"open": close, "high": close + 1.0, "low": close - 1.0, "close": close})
    got = sg._bb_compression_breakout_raw(
        df, {}, np.ones(n, dtype=bool), np.ones(n, dtype=bool))
    assert got[96] == 0
    assert got[97] == 1
    assert got[98] == 0


def test_bb_compression_breakout_does_not_enter_without_recent_compression(monkeypatch):
    n = 110
    idx = pd.RangeIndex(n)
    mid = pd.Series(np.full(n, 100.0), index=idx)
    half_width = pd.Series(np.arange(1.0, n + 1.0), index=idx)
    upper, lower = mid + half_width, mid - half_width
    close = pd.Series(np.full(n, 100.0), index=idx)
    close.iloc[108] = upper.iloc[108] + 1.0
    monkeypatch.setattr(sg, "bollinger", lambda *args, **kwargs: (mid, upper, lower))
    df = pd.DataFrame({"open": close, "high": close + 1.0, "low": close - 1.0, "close": close})
    got = sg._bb_compression_breakout_raw(
        df, {}, np.ones(n, dtype=bool), np.ones(n, dtype=bool))
    assert got[108] == 0


def test_bb_compression_breakout_config_accepts_frozen_family_without_signal_parameters():
    raw = cfg(signals={"type": "bb_compression_breakout"})
    raw["signals"].pop("fast_ema", None)
    raw["signals"].pop("slow_ema", None)
    normalized = eng.validate_config(raw)
    assert normalized["signals"]["type"] == "bb_compression_breakout"



def test_bb_compression_breakout_short_entry_and_band_reentry_exit(monkeypatch):
    n = 100
    idx = pd.RangeIndex(n)
    half_width = np.array([10.0] * 96 + [1.0, 10.0, 10.0, 10.0])
    mid = pd.Series(np.full(n, 100.0), index=idx)
    upper = mid + pd.Series(half_width, index=idx)
    lower = mid - pd.Series(half_width, index=idx)
    close = pd.Series(np.full(n, 100.0), index=idx)
    close.iloc[97] = 89.0  # Cross below the lower band after compression.
    close.iloc[98] = 91.0  # Re-enter the lower band and exit.
    monkeypatch.setattr(sg, "bollinger", lambda *args, **kwargs: (mid, upper, lower))
    df = pd.DataFrame({"open": close, "high": close + 1.0, "low": close - 1.0, "close": close})
    got = sg._bb_compression_breakout_raw(
        df, {}, np.ones(n, dtype=bool), np.ones(n, dtype=bool))
    assert got[96] == 0
    assert got[97] == -1
    assert got[98] == 0
