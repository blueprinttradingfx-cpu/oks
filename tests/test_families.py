"""Signal families, indicators and exit layer. Expected values are hand-traced (see docstrings)."""
import copy

import numpy as np
import pandas as pd
import pytest
from helpers import BASE_CFG
import signals as sg
import strategy_engine as eng

NAN = float("nan")
S = lambda x: pd.Series(x, dtype=float)  # noqa: E731


def close_to(got, want):
    got = np.asarray(got, float)
    want = np.asarray(want, float)
    assert got.shape == want.shape
    assert np.array_equal(np.isnan(got), np.isnan(want)), (got, want)
    m = ~np.isnan(want)
    assert got[m] == pytest.approx(want[m], abs=1e-4)


# ------------------------------------------------------------- indicators
def test_atr_is_wilder_smoothed_true_range():
    """TR = [1, max(2,|12-9.5|,|10-9.5|)=2.5, max(2,|11-11|,|9-11|)=2]. period 1 -> TR; period 2 (alpha .5):
    [nan, .5*2.5+.5*1=1.75, .5*2+.5*1.75=1.875]."""
    h, l, c = S([10, 12, 11]), S([9, 10, 9]), S([9.5, 11, 10])
    close_to(sg.atr(h, l, c, 1), [1, 2.5, 2])
    close_to(sg.atr(h, l, c, 2), [NAN, 1.75, 1.875])


def test_rsi_extremes_flat_market_and_wilder_smoothing():
    close_to(sg.rsi(S([10, 11, 10.5]), 1), [NAN, 100, 0])           # last move up -> 100, down -> 0
    close_to(sg.rsi(S([10, 10, 10]), 1), [NAN, 50, 50])             # no movement -> neutral 50, not NaN/inf
    # period 2, closes 10,11,10.5,10.5: gains 1,0,0 losses 0,.5,0 -> avg gain .5,.25 avg loss .25,.125 -> RS 2
    close_to(sg.rsi(S([10, 11, 10.5, 10.5]), 2), [NAN, NAN, 100 - 100 / 3, 100 - 100 / 3])


def test_bollinger_uses_population_std():
    """window 3 on 1,2,3,4: mids 2,3; population std sqrt(2/3)=0.816497; k=2."""
    mid, up, lo = sg.bollinger(S([1, 2, 3, 4]), 3, 2.0)
    close_to(mid, [NAN, NAN, 2, 3])
    close_to(up, [NAN, NAN, 3.632993, 4.632993])
    close_to(lo, [NAN, NAN, 0.367007, 1.367007])


def test_donchian_excludes_the_current_bar():
    """Break caught: channel including the bar being tested (a close can never exceed its own high)."""
    up, lo = sg.donchian(S([1, 3, 2, 5, 4]), S([0, 1, 1, 2, 3]), 2)
    close_to(up, [NAN, NAN, 3, 3, 5])
    close_to(lo, [NAN, NAN, 0, 1, 1])


def test_volume_ratio_compares_to_the_prior_window_only():
    close_to(sg.volume_ratio(S([10, 10, 20, 5]), 2), [NAN, NAN, 2, 5 / 15])


# ------------------------------------------------------- entry/exit machine
def B(x):
    return np.array(x, dtype=bool)


@pytest.mark.parametrize("name,le,se,lx,sx,lok,sok,want", [
    ("enter_and_exit", [0, 1, 0, 0, 0, 1], [0] * 6, [0, 0, 0, 1, 0, 0], [0] * 6, [1] * 6, [1] * 6, [0, 1, 1, 0, 0, 1]),
    ("gate_off_forces_exit", [1, 0, 0], [0] * 3, [0] * 3, [0] * 3, [1, 1, 0], [1] * 3, [1, 1, 0]),
    ("flip_when_exit_and_opposite_entry", [1, 0, 0], [0, 0, 1], [0, 0, 1], [0] * 3, [1] * 3, [1] * 3, [1, 1, -1]),
    ("gated_entry_ignored", [0, 0], [1, 1], [0, 0], [0, 0], [1, 1], [0, 0], [0, 0]),
    ("gated_long_entry_ignored", [1, 1], [0, 0], [0, 0], [0, 0], [0, 0], [1, 1], [0, 0]),
    ("gated_long_entry_falls_through_to_allowed_short", [1, 1], [1, 1], [0, 0], [0, 0], [0, 0], [1, 1], [-1, -1]),
    ("opposite_entry_ignored_without_exit", [1, 0, 0], [0, 1, 0], [0] * 3, [0] * 3, [1] * 3, [1] * 3, [1, 1, 1]),
])
def test_apply_state(name, le, se, lx, sx, lok, sok, want):
    """Break caught: entering/exiting on the wrong condition, ignoring the gate, or reversing without an exit."""
    got = sg.apply_state(B(le), B(se), B(lx), B(sx), B(lok), B(sok))
    assert got.tolist() == want


# ---------------------------------------------------------------- exit layer
@pytest.mark.parametrize("name,raw,close,kw,want", [
    ("stop", [1, 1, 1, 1, 1], [100, 100, 97, 100, 100], dict(stop_atr=1.0), [1, 1, 0, 0, 0]),       # 100-1*2=98
    ("rearm_after_signal_resets", [1, 1, 1, 0, 1], [100, 100, 97, 100, 100], dict(stop_atr=1.0), [1, 1, 0, 0, 1]),
    ("trailing", [1] * 5, [100, 104, 106, 103, 101], dict(trail_atr=2.0), [1, 1, 1, 1, 0]),         # 106-4=102
    ("time_exit", [1] * 5, [100] * 5, dict(max_hold=3), [1, 1, 1, 0, 0]),
    ("short_stop", [-1] * 4, [100, 100, 103, 100], dict(stop_atr=1.0), [-1, -1, 0, 0]),             # 100+2=102
    ("no_exits_configured_is_identity", [1, 1, 0, -1], [100, 99, 98, 97], {}, [1, 1, 0, -1]),
    # profit lock: ATR 2, trigger 1 ATR (gain 2), give back 50% of peak
    ("giveback_exit", [1] * 6, [100, 102, 106, 105, 103, 102], dict(giveback_atr=1.0, giveback_frac=0.5), [1, 1, 1, 1, 0, 0]),   # peak 3 ATR, gain<=1.5 ATR at 103
    ("giveback_inactive_below_trigger", [1] * 4, [100, 101, 100, 99], dict(giveback_atr=2.0, giveback_frac=0.3), [1, 1, 1, 1]),
    ("giveback_short", [-1] * 5, [100, 98, 94, 95, 97], dict(giveback_atr=1.0, giveback_frac=0.5), [-1, -1, -1, -1, 0]),
    ("giveback_blocks_reentry_until_signal_resets", [1, 1, 1, 1, 0, 1], [100, 106, 103, 110, 100, 100],
     dict(giveback_atr=1.0, giveback_frac=0.5), [1, 1, 0, 0, 0, 1]),
    ("flip_resets_reference", [1, 1, -1, -1], [100, 100, 100, 100], dict(stop_atr=1.0), [1, 1, -1, -1]),
])
def test_apply_exits(name, raw, close, kw, want):
    """Break caught: stop/trail/time exits at the wrong level, immediate re-entry on a still-active signal,
    or a stop applied on the entry bar. ATR is 2 throughout; the reference is the close of the entry bar."""
    got = sg.apply_exits(np.array(raw), np.array(close, float), np.full(len(raw), 2.0), **kw)
    assert got.tolist() == want


def test_exits_do_nothing_while_atr_is_undefined():
    got = sg.apply_exits(np.array([1, 1, 1]), np.array([100.0, 50.0, 10.0]), np.full(3, NAN), stop_atr=1.0, trail_atr=1.0)
    assert got.tolist() == [1, 1, 1]


# ----------------------------------------------------------------- gates
def test_gates_trend_follow_range_only_and_off():
    out = pd.DataFrame({"long_bias": [True, False, False, False], "short_bias": [False, True, False, False],
                        "htf_gap": [0.02, -0.02, NAN, 0.005]})
    hs = {"require_alignment": True, "mode": "trend_follow", "max_gap": 0.01}
    lo, so = sg.gates(out, hs)
    assert lo.tolist() == [True, False, False, False] and so.tolist() == [False, True, False, False]
    lo, so = sg.gates(out, dict(hs, mode="range_only"))         # only a quiet higher timeframe allows trading
    assert lo.tolist() == so.tolist() == [False, False, False, True]
    lo, so = sg.gates(out, dict(hs, require_alignment=False))
    assert lo.all() and so.all()


# ------------------------------------------------------ families end to end
def mkdf(high, low, close, vol=None, start="2026-01-01"):
    n = len(close)
    idx = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    df = pd.DataFrame({"open": close, "high": high, "low": low, "close": close}, index=idx, dtype=float)
    if vol is not None:
        df["vol_contracts"] = np.asarray(vol, float)
    return df


def htf_for(n_ltf):
    idx = pd.date_range("2026-01-01", periods=max(2, n_ltf // 4 + 2), freq="1h", tz="UTC")
    return pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0}, index=idx)


def make_cfg(signals, exits=None):
    c = copy.deepcopy(BASE_CFG)
    c["signals"] = signals
    if exits:
        c["exits"] = exits
    return eng.validate_config(c)


NOGATE = {"fast_ema": 2, "slow_ema": 3, "require_alignment": False}
BRK_H = [10, 11, 12, 13, 12, 11, 10, 9]
BRK_L = [9, 10, 11, 12, 11, 10, 9, 8]
BRK_C = [9.5, 10.5, 11.5, 12.5, 11.5, 10.5, 9.5, 8.5]


def test_breakout_enters_on_prior_channel_exits_on_short_channel():
    """lookback 2, exit_lookback 1. Long entries when close > prior-2 high (bars 2,3); long exit at bar 4
    (11.5 < prior low 12); short entry at bar 5 (10.5 < prior-2 low 11) held to the end.
    -> [0,0,1,1,0,-1,-1,-1]"""
    c = make_cfg({"type": "donchian_breakout", "lookback": 2, "exit_lookback": 1, "higher_timeframe": NOGATE})
    out = eng.build_signals(mkdf(BRK_H, BRK_L, BRK_C), htf_for(8), c)
    assert out["target"].tolist() == [0, 0, 1, 1, 0, -1, -1, -1]


def test_breakout_volume_confirmation_delays_entry_until_volume_expands():
    """volume_window 2, mult 2: bar 2 ratio 10/10=1 fails; bar 3 ratio 30/10=3 passes -> enters one bar later.
    Short entries at 5-7 fail (ratios .5, 1, 1). -> [0,0,0,1,0,0,0,0]"""
    c = make_cfg({"type": "donchian_breakout", "lookback": 2, "exit_lookback": 1, "volume_window": 2,
                  "volume_mult": 2.0, "higher_timeframe": NOGATE})
    vol = [10, 10, 10, 30, 10, 10, 10, 10]
    out = eng.build_signals(mkdf(BRK_H, BRK_L, BRK_C, vol), htf_for(8), c)
    assert out["target"].tolist() == [0, 0, 0, 1, 0, 0, 0, 0]


def test_mean_reversion_fades_band_extremes_and_exits_at_the_mean():
    """bb 3, k 1, rsi period 1 (30/70) on closes 10,10,10,9,10,11,10,10.
    Bar 3: 9 < lower 9.195 and RSI 0 -> long; bar 4: 10 >= mid 9.667 -> exit.
    Bar 5: 11 > upper 10.8165 and RSI 100 -> short; bar 6: 10 <= mid 10.333 -> exit. -> [0,0,0,1,0,-1,0,0]"""
    close = [10, 10, 10, 9, 10, 11, 10, 10]
    c = make_cfg({"type": "mean_reversion", "bb_window": 3, "bb_k": 1.0, "rsi_period": 1, "rsi_low": 30.0,
                  "rsi_high": 70.0, "higher_timeframe": NOGATE})
    out = eng.build_signals(mkdf(close, close, close), htf_for(8), c)
    assert out["target"].tolist() == [0, 0, 0, 1, 0, -1, 0, 0]


MOM_C = [100, 100, 106, 112, 112, 100, 95]


def test_momentum_follows_the_move_and_leaves_when_it_reverses():
    """lookback 2, threshold 5%: returns nan,nan,+6%,+12%,+5.66%,-10.7%,-15.2%.
    Long at bar 2, still long at 4 (return > 0), reverses to short at bar 5. -> [0,0,1,1,1,-1,-1]"""
    c = make_cfg({"type": "momentum", "lookback": 2, "threshold": 0.05, "higher_timeframe": NOGATE})
    out = eng.build_signals(mkdf(MOM_C, MOM_C, MOM_C), htf_for(7), c)
    assert out["target"].tolist() == [0, 0, 1, 1, 1, -1, -1]


@pytest.mark.parametrize("closes", [[100, 100.5, 101, 101.5, 102, 102.5], [100, 99.5, 99, 98.5, 98, 97.5]])
def test_momentum_ignores_moves_smaller_than_the_threshold(closes):
    """Break caught: threshold not applied (any positive/negative return would trade). 2-bar returns are ~1%
    against a 5% threshold, in both directions."""
    c = make_cfg({"type": "momentum", "lookback": 2, "threshold": 0.05, "higher_timeframe": NOGATE})
    out = eng.build_signals(mkdf(closes, closes, closes), htf_for(6), c)
    assert out["target"].tolist() == [0] * 6


def test_exit_layer_is_wired_into_build_signals_and_keeps_the_raw_signal():
    """max_hold_bars 2: the long entered at bar 2 is forced out at bar 4 (4-2 >= 2); it may not re-enter while
    the raw signal stays long, and the fresh short at bar 5 is allowed. -> [0,0,1,1,0,-1,-1]"""
    c = make_cfg({"type": "momentum", "lookback": 2, "threshold": 0.05, "higher_timeframe": NOGATE},
                 exits={"max_hold_bars": 2})
    out = eng.build_signals(mkdf(MOM_C, MOM_C, MOM_C), htf_for(7), c)
    assert out["target"].tolist() == [0, 0, 1, 1, 0, -1, -1]
    assert out["raw_target"].tolist() == [0, 0, 1, 1, 1, -1, -1]


# ---------------------------------------------------------------- schema
def _sig(**kw):
    base = {"type": "donchian_breakout", "lookback": 20, "exit_lookback": 10, "higher_timeframe": NOGATE}
    base.update(kw)
    return base


@pytest.mark.parametrize("signals,needle", [
    ({"type": "nonsense"}, "type"),
    (_sig(fast_ema=5), "fast_ema"),                                  # EMA key on a breakout strategy
    (_sig(lookback=1), "lookback"),
    (_sig(exit_lookback=30), "exit_lookback"),                       # exit channel longer than entry channel
    (_sig(volume_mult=-1.0), "volume_mult"),
    ({"type": "donchian_breakout", "lookback": 20, "higher_timeframe": NOGATE}, "exit_lookback"),   # missing
    ({"type": "mean_reversion", "bb_window": 20, "bb_k": 2.0, "rsi_period": 14, "rsi_low": 70.0,
      "rsi_high": 30.0, "higher_timeframe": NOGATE}, "rsi_low"),
    ({"type": "mean_reversion", "bb_window": 20, "bb_k": 0.0, "rsi_period": 14, "rsi_low": 30.0,
      "rsi_high": 70.0, "higher_timeframe": NOGATE}, "bb_k"),
    ({"type": "momentum", "lookback": 4, "threshold": 0.0, "higher_timeframe": NOGATE}, "threshold"),
    (_sig(higher_timeframe=dict(NOGATE, mode="sideways")), "mode"),
    (_sig(higher_timeframe=dict(NOGATE, max_gap=0.0)), "max_gap"),
])
def test_family_config_is_validated(signals, needle):
    c = copy.deepcopy(BASE_CFG)
    c["signals"] = signals
    with pytest.raises(eng.ConfigError, match=needle):
        eng.validate_config(c)


@pytest.mark.parametrize("exits,needle", [
    ({"stop_atr": -1.0}, "stop_atr"), ({"trail_atr": 0.0}, "trail_atr"), ({"max_hold_bars": 2.5}, "max_hold_bars"),
    ({"atr_period": 0}, "atr_period"), ({"bogus": 1}, "bogus"),
    ({"giveback_atr": 3.0}, "set together"), ({"giveback_frac": 0.5}, "set together"),
    ({"giveback_atr": 3.0, "giveback_frac": 1.0}, "giveback_frac"), ({"giveback_atr": 3.0, "giveback_frac": 0.0}, "giveback_frac"),
    ({"giveback_atr": -1.0, "giveback_frac": 0.5}, "giveback_atr"),
])
def test_exit_config_is_validated(exits, needle):
    c = copy.deepcopy(BASE_CFG)
    c["exits"] = exits
    with pytest.raises(eng.ConfigError, match=needle):
        eng.validate_config(c)


def test_exits_default_to_off_and_existing_configs_are_unchanged():
    c = eng.validate_config(copy.deepcopy(BASE_CFG))
    assert c["exits"] == {"atr_period": 14, "stop_atr": None, "trail_atr": None, "max_hold_bars": None,
                          "giveback_atr": None, "giveback_frac": None}
    assert c["signals"]["higher_timeframe"]["mode"] == "trend_follow"


def test_required_volume_column_missing_is_a_clear_error():
    c = make_cfg({"type": "momentum", "lookback": 2, "threshold": 0.05, "volume_mult": 1.5,
                  "higher_timeframe": NOGATE})
    with pytest.raises(eng.DataError, match="vol_contracts"):
        eng.build_signals(mkdf(MOM_C, MOM_C, MOM_C), htf_for(7), c)


@pytest.mark.parametrize("family", [
    "auction_volume_effort_v2_throttle", "auction_volume_effort_v2_acceptance",
    "auction_volume_effort_v2_anti_churn", "auction_volume_effort_v2_combined",
])
def test_auction_v2_families_validate_with_declared_controls(family):
    base = {
        "type": family, "volume_window": 4, "profile_window": 4, "atr_period": 3,
        "effort_mult": 1.5, "confirmation_effort_mult": 1.25, "acceptance_effort_mult": 1.25,
        "absorption_spread_atr": 0.75, "exhaustion_spread_atr": 0.75,
        "exhaustion_effort_max": 0.75, "confirmation_spread_atr": 0.5,
        "value_area_low": 0.3, "value_area_high": 0.7,
        "acceptance_bars": 3, "volatility_window": 4, "volatility_reference_window": 8,
        "caution_percentile": 0.8, "shock_percentile": 0.95, "shock_range_atr": 2.5,
        "poc_exit_bars": 2, "poc_exit_buffer_atr": 0.25, "post_exit_cooldown_bars": 2,
        "higher_timeframe": NOGATE,
    }
    cfg = make_cfg(base)
    assert cfg["signals"]["type"] == family


def test_auction_v2_anti_churn_blocks_reentry_during_cooldown():
    close = S([100, 99, 101, 100, 101, 101])
    poc = S([100, 100, 100, 100, 100, 100])
    atr_values = S([1, 1, 1, 1, 1, 1])
    got = sg._auction_v2_state(
        np.array([True, False, True, False, False, False]),
        np.array([False] * 6), np.array([False] * 6), np.array([False] * 6),
        np.array([True] * 6), np.array([True] * 6),
        poc, close, atr_values, cooldown_bars=2, poc_exit_bars=2, poc_exit_buffer_atr=0.25,
    )
    assert got.tolist() == [1, 0, 0, 0, 0, 0]


# ------------------------------------------------ EMA50 bounce trend-follow v1
def test_ema50_bounce_trend_long_requires_completed_htf_rising_regime_and_rejection():
    n = 240
    idx = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
    close = np.linspace(100.0, 130.0, n)
    df = pd.DataFrame({"open": close - 0.2, "high": close + 0.4,
                       "low": close - 0.1, "close": close}, index=idx)
    ema = df["close"].ewm(span=50, adjust=False, min_periods=50).mean()
    i = n - 1
    df.iloc[i, df.columns.get_loc("low")] = ema.iloc[i] - 0.2
    df.iloc[i, df.columns.get_loc("close")] = ema.iloc[i] + 0.1
    df.iloc[i, df.columns.get_loc("open")] = ema.iloc[i] - 0.1
    df.iloc[i, df.columns.get_loc("high")] = ema.iloc[i] + 0.3
    hidx = pd.date_range("2025-12-28", periods=200, freq="1h", tz="UTC")
    hclose = np.linspace(90.0, 120.0, len(hidx))
    htf = pd.DataFrame({"open": hclose - 0.1, "high": hclose + 0.2,
                        "low": hclose - 0.2, "close": hclose}, index=hidx)
    cfg = make_cfg({"type": "ema50_bounce_trend"}, exits={"atr_period": 14, "stop_atr": 2.0})
    out = eng.build_signals(df, htf, cfg)
    assert out["raw_target"].iloc[-1] == 1
    assert out["target"].iloc[-1] == 1


def test_ema50_bounce_trend_short_requires_completed_htf_falling_regime_and_rejection():
    n = 240
    idx = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
    close = np.linspace(130.0, 100.0, n)
    df = pd.DataFrame({"open": close + 0.2, "high": close + 0.1,
                       "low": close - 0.4, "close": close}, index=idx)
    ema = df["close"].ewm(span=50, adjust=False, min_periods=50).mean()
    i = n - 1
    df.iloc[i, df.columns.get_loc("high")] = ema.iloc[i] + 0.2
    df.iloc[i, df.columns.get_loc("close")] = ema.iloc[i] - 0.1
    df.iloc[i, df.columns.get_loc("open")] = ema.iloc[i] + 0.1
    df.iloc[i, df.columns.get_loc("low")] = ema.iloc[i] - 0.3
    hidx = pd.date_range("2025-12-28", periods=200, freq="1h", tz="UTC")
    hclose = np.linspace(130.0, 100.0, len(hidx))
    htf = pd.DataFrame({"open": hclose + 0.1, "high": hclose + 0.2,
                        "low": hclose - 0.2, "close": hclose}, index=hidx)
    cfg = make_cfg({"type": "ema50_bounce_trend"}, exits={"atr_period": 14, "stop_atr": 2.0})
    out = eng.build_signals(df, htf, cfg)
    assert out["raw_target"].iloc[-1] == -1
    assert out["target"].iloc[-1] == -1


@pytest.mark.parametrize("exits,needle", [
    ({"atr_period": 10, "stop_atr": 2.0}, "atr_period"),
    ({"atr_period": 14, "stop_atr": 1.5}, "stop_atr"),
    ({"atr_period": 14, "stop_atr": 2.0, "trail_atr": 1.0}, "does not allow"),
])
def test_ema50_bounce_trend_requires_frozen_exit_contract(exits, needle):
    c = copy.deepcopy(BASE_CFG)
    c["signals"] = {"type": "ema50_bounce_trend"}
    c["exits"] = exits
    with pytest.raises(eng.ConfigError, match=needle):
        eng.validate_config(c)



def test_donchian_atr_breakout_v1_config_freezes_unfiltered_96_48_contract():
    cfg = eng.load_config(eng.ROOT / "strategies/donchian_atr_breakout_v1.yaml")
    assert cfg["signals"]["type"] == "donchian_breakout"
    assert cfg["signals"]["lookback"] == 96
    assert cfg["signals"]["exit_lookback"] == 48
    assert cfg["signals"]["volume_mult"] == 0.0
    assert cfg["signals"]["higher_timeframe"]["require_alignment"] is False
    assert cfg["data"]["timeframe"] == "15m"
    assert cfg["data"]["higher_timeframe"] == "1H"
    assert cfg["exits"]["atr_period"] == 14
    assert cfg["exits"]["stop_atr"] == 2.0
    assert cfg["exits"]["trail_atr"] is None
    assert cfg["exits"]["max_hold_bars"] is None
