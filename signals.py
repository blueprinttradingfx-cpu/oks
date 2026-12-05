"""Signal families, indicators and the shared exit layer. No dependency on strategy_engine.

A family turns bars into a RAW per-bar target (-1/0/+1) decided at each bar's close; the engine then applies the
optional exit layer (ATR stop, ATR trailing stop, time exit) and the execution plan fills at the next open.
Stops are evaluated on bar closes and fill at the next open (no intrabar stop fills), which keeps every engine
consistent with next-bar-open execution.
"""
from __future__ import annotations

from collections import namedtuple

import numpy as np
import pandas as pd

VOLUME_COL = "vol_contracts"


# -------------------------------------------------------------- indicators
def atr(high, low, close, period):
    """Wilder-smoothed true range (first bar's TR is high-low)."""
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def rsi(close, period):
    """Wilder RSI. No movement at all reads 50; no losses reads 100."""
    d = close.diff()
    ag = d.clip(lower=0).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    al = (-d).clip(lower=0).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        rs_part = 100.0 - 100.0 / (1.0 + ag / al.where(al != 0))
    out = np.where((ag == 0) & (al == 0), 50.0, np.where(al == 0, 100.0, rs_part))
    return pd.Series(np.where(ag.isna() | al.isna(), np.nan, out), index=close.index)


def macd(close, fast=12, slow=26, signal=9):
    """MACD line, signal line and histogram using standard close EMAs."""
    line = (close.ewm(span=fast, adjust=False, min_periods=fast).mean()
            - close.ewm(span=slow, adjust=False, min_periods=slow).mean())
    signal_line = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return line, signal_line, line - signal_line


def bollinger(close, window, k):
    mid = close.rolling(window).mean()
    sd = close.rolling(window).std(ddof=0)
    return mid, mid + k * sd, mid - k * sd


def donchian(high, low, n):
    """Highest high / lowest low of the PRIOR n bars (the current bar is excluded)."""
    return high.rolling(n).max().shift(1), low.rolling(n).min().shift(1)


def volume_ratio(volume, window):
    """Volume divided by the mean of the prior ``window`` bars."""
    return volume / volume.rolling(window).mean().shift(1)


# ----------------------------------------------------------- state machines
def apply_trend_state(gap, long_ok, short_ok, entry_band=0.0, min_hold=0):
    """Per-bar target (-1/0/+1) from the EMA gap (fast/slow - 1) with optional turnover controls.

    Enter long when gap > entry_band (short when gap < -entry_band) and the higher-timeframe gate allows it.
    An open trade stays until the gap crosses zero or the gate turns off (hysteresis: leaving needs no band),
    but cannot be left before it has been held ``min_hold`` bars. A bar with an undefined gap is flat.
    With entry_band=0 and min_hold=0 this is the plain "long while fast>slow, short while fast<slow" rule."""
    n = len(gap)
    out = np.zeros(n, dtype=int)
    cur, entry_i = 0, 0
    for i in range(n):
        g = gap[i]
        want = cur
        if cur != 0:
            keep = (g > 0 and long_ok[i]) if cur == 1 else (g < 0 and short_ok[i])
            if not keep and i - entry_i >= min_hold:
                want = 0
        if want == 0:
            if g > entry_band and long_ok[i]:
                want = 1
            elif g < -entry_band and short_ok[i]:
                want = -1
        if want != cur:
            if want != 0:
                entry_i = i
            cur = want
        out[i] = cur
    return out


def apply_state(long_entry, short_entry, long_exit, short_exit, long_ok, short_ok):
    """Generic entry/exit machine. A trade ends on its exit condition or when its gate turns off; a new trade
    (possibly the opposite side, on the same bar) starts only from flat on an entry condition that is gated on."""
    n = len(long_entry)
    out = np.zeros(n, dtype=int)
    cur = 0
    for i in range(n):
        if cur == 1 and (long_exit[i] or not long_ok[i]):
            cur = 0
        elif cur == -1 and (short_exit[i] or not short_ok[i]):
            cur = 0
        if cur == 0:
            if long_entry[i] and long_ok[i]:
                cur = 1
            elif short_entry[i] and short_ok[i]:
                cur = -1
        out[i] = cur
    return out


def apply_exits(raw, close, atr_values, stop_atr=None, trail_atr=None, max_hold=None,
                giveback_atr=None, giveback_frac=None):
    """Overlay stop / trailing stop / time / profit-lock exits on a raw target.

    Profit lock ("giveback"): once the best close so far is at least ``giveback_atr`` ATRs in favour of the entry
    close, the trade exits as soon as the open gain has fallen to ``(1 - giveback_frac)`` of that best gain. Unlike
    a trailing stop it is inactive until a real move exists and it gives back only a share of the gain, not a fixed
    distance. The exit is a bar-close decision (fills at the next open) and, like the others, blocks re-entry in the
    same raw direction until the raw signal changes.

    The reference for a trade is the close (and ATR) of the bar where it was decided. After an exit the same
    raw direction stays blocked until the raw signal changes, so a still-active signal cannot re-enter at once."""
    raw = np.asarray(raw, dtype=int)
    if stop_atr is None and trail_atr is None and max_hold is None and giveback_atr is None:
        return raw.copy()
    n = len(raw)
    out = np.zeros(n, dtype=int)
    cur, entry_i, ref, a0, extreme, blocked = 0, 0, 0.0, np.nan, 0.0, 0
    peak = 0.0
    for i in range(n):
        r = int(raw[i])
        if blocked and r != blocked:
            blocked = 0
        if cur != 0 and r != cur:
            cur = 0
        if cur == 0 and r != 0 and r != blocked:
            cur, entry_i, ref, a0, extreme, peak = r, i, close[i], atr_values[i], close[i], 0.0
        elif cur != 0:
            c = close[i]
            extreme = max(extreme, c) if cur == 1 else min(extreme, c)
            hit = False
            if not np.isnan(a0):
                if stop_atr is not None:
                    hit = hit or (c <= ref - stop_atr * a0 if cur == 1 else c >= ref + stop_atr * a0)
                if trail_atr is not None:
                    hit = hit or (c <= extreme - trail_atr * a0 if cur == 1 else c >= extreme + trail_atr * a0)
            if giveback_atr is not None and not np.isnan(a0) and a0 > 0:
                gain = cur * (c - ref) / a0                    # open gain in ATRs of the entry bar
                peak = max(peak, gain)
                if peak >= giveback_atr and gain <= peak * (1.0 - giveback_frac):
                    hit = True
            if max_hold is not None and i - entry_i >= max_hold:
                hit = True
            if hit:
                blocked, cur = cur, 0
        out[i] = cur
    return out


# ------------------------------------------------------------------- gates
def gates(out, hs):
    """(long_ok, short_ok) from the higher-timeframe columns.

    trend_follow: longs need a bullish 1h bias, shorts a bearish one. range_only: both sides trade only while
    the 1h trend gap is small (|gap| <= max_gap), i.e. the strategy is switched off in strong trends."""
    n = len(out)
    if not hs["require_alignment"]:
        return np.ones(n, dtype=bool), np.ones(n, dtype=bool)
    if hs["mode"] == "trend_follow":
        return out["long_bias"].to_numpy(bool), out["short_bias"].to_numpy(bool)
    ok = np.abs(out["htf_gap"].to_numpy(float)) <= hs["max_gap"]
    return ok, ok.copy()


# ---------------------------------------------------------------- families
Param = namedtuple("Param", "name kind lo hi required default")
Family = namedtuple("Family", "params check raw_target")


def _vol_ok(df, p):
    if not p["volume_mult"]:
        return np.ones(len(df), dtype=bool)
    if VOLUME_COL not in df.columns:
        from strategy_engine import DataError
        raise DataError(f"strategy needs volume but column '{VOLUME_COL}' is missing")
    return (volume_ratio(df[VOLUME_COL], p["volume_window"]) >= p["volume_mult"]).to_numpy(bool)


def _ema_raw(df, p, long_ok, short_ok):
    c = df["close"]
    fast = c.ewm(span=p["fast_ema"], adjust=False, min_periods=p["fast_ema"]).mean()
    slow = c.ewm(span=p["slow_ema"], adjust=False, min_periods=p["slow_ema"]).mean()
    gap = (fast / slow - 1.0).to_numpy(float)
    return apply_trend_state(gap, long_ok, short_ok, p["entry_band"], p["min_hold_bars"])


def _breakout_raw(df, p, long_ok, short_ok):
    up, lo = donchian(df["high"], df["low"], p["lookback"])
    x_up, x_lo = donchian(df["high"], df["low"], p["exit_lookback"])
    vol = _vol_ok(df, p)
    c = df["close"]
    return apply_state(((c > up).to_numpy(bool) & vol), ((c < lo).to_numpy(bool) & vol),
                       (c < x_lo).to_numpy(bool), (c > x_up).to_numpy(bool), long_ok, short_ok)


def _meanrev_raw(df, p, long_ok, short_ok):
    c = df["close"]
    mid, up, lo = bollinger(c, p["bb_window"], p["bb_k"])
    r = rsi(c, p["rsi_period"])
    return apply_state(((c < lo) & (r < p["rsi_low"])).to_numpy(bool), ((c > up) & (r > p["rsi_high"])).to_numpy(bool),
                       (c >= mid).to_numpy(bool), (c <= mid).to_numpy(bool), long_ok, short_ok)


def _rsi_macd_impulse_raw(df, p, long_ok, short_ok):
    """RSI regime-break trigger confirmed by positive/negative and expanding MACD histogram.

    The RSI threshold cross is the entry event; MACD histogram direction/expansion is
    confirmation, not a second crossover trigger. Higher-timeframe trend gating is
    supplied by the shared engine. Exits occur when RSI loses its 50 regime or the
    histogram loses its directional sign. All decisions use completed entry bars.
    """
    close = df["close"]
    strength = rsi(close, 14)
    _, _, hist = macd(close, 12, 26, 9)
    rising = hist > hist.shift(1)
    falling = hist < hist.shift(1)
    long_entry = ((strength.shift(1) <= 55.0) & (strength > 55.0)
                  & (hist > 0.0) & rising).to_numpy(bool)
    short_entry = ((strength.shift(1) >= 45.0) & (strength < 45.0)
                   & (hist < 0.0) & falling).to_numpy(bool)
    long_exit = ((strength <= 50.0) | (hist <= 0.0)).to_numpy(bool)
    short_exit = ((strength >= 50.0) | (hist >= 0.0)).to_numpy(bool)
    ready = strength.notna() & hist.notna() & hist.shift(1).notna()
    return apply_state(long_entry & ready.to_numpy(bool), short_entry & ready.to_numpy(bool),
                       long_exit, short_exit, long_ok, short_ok)


def _momentum_raw(df, p, long_ok, short_ok):
    ret = df["close"] / df["close"].shift(p["lookback"]) - 1.0
    vol = _vol_ok(df, p)
    return apply_state(((ret > p["threshold"]).to_numpy(bool) & vol), ((ret < -p["threshold"]).to_numpy(bool) & vol),
                       (ret <= 0).to_numpy(bool), (ret >= 0).to_numpy(bool), long_ok, short_ok)



def _range_sweep_raw(df, p, long_ok, short_ok):
    """Fade a failed range extension: wick beyond the prior range, close back inside.

    The entry candle must close in the half of the range nearest the swept boundary.
    Stop and target levels are frozen from the signal candle: the sweep extreme and
    midpoint of the prior range. All decisions are close-based and fill next bar open.
    """
    prior_high, prior_low = donchian(df["high"], df["low"], p["lookback"])
    midpoint = (prior_high + prior_low) / 2.0
    high, low, close = df["high"], df["low"], df["close"]
    long_sweep = ((low < prior_low) & (close > prior_low) & (close < midpoint)).to_numpy(bool)
    short_sweep = ((high > prior_high) & (close < prior_high) & (close > midpoint)).to_numpy(bool)
    ambiguous_sweep = ((low < prior_low) & (high > prior_high)).to_numpy(bool)

    n = len(df)
    out = np.zeros(n, dtype=int)
    cur, stop, target = 0, np.nan, np.nan
    for i in range(n):
        if cur == 1 and (close.iloc[i] <= stop or close.iloc[i] >= target):
            cur, stop, target = 0, np.nan, np.nan
        elif cur == -1 and (close.iloc[i] >= stop or close.iloc[i] <= target):
            cur, stop, target = 0, np.nan, np.nan

        if cur == 0:
            if long_sweep[i] and long_ok[i] and not ambiguous_sweep[i]:
                cur, stop, target = 1, low.iloc[i], midpoint.iloc[i]
            elif short_sweep[i] and short_ok[i] and not ambiguous_sweep[i]:
                cur, stop, target = -1, high.iloc[i], midpoint.iloc[i]
        out[i] = cur
    return out


def _volume_climax_raw(df, p, long_ok, short_ok):
    """Trade a high-volume, wide-range climax only after a one-bar reversal confirmation.

    A bearish climax followed by a bullish close above its midpoint is a long setup;
    the bullish mirror is a short setup. Stop and 2R target are frozen at confirmation.
    """
    if VOLUME_COL not in df.columns:
        from strategy_engine import DataError
        raise DataError(f"volume-climax strategy needs volume column '{VOLUME_COL}'")
    high, low, close, op = df["high"], df["low"], df["close"], df["open"]
    tr = pd.concat([high - low, (high - close.shift(1)).abs(),
                    (low - close.shift(1)).abs()], axis=1).max(axis=1)
    av = atr(high, low, close, p["atr_period"])
    vr = volume_ratio(df[VOLUME_COL], p["volume_window"])
    span = (high - low).replace(0, np.nan)
    loc = (close - low) / span
    event = ((vr >= p["volume_mult"]) & (tr >= p["range_atr_mult"] * av)
             & span.notna()).to_numpy(bool)

    n = len(df)
    out = np.zeros(n, dtype=int)
    cur, stop, target = 0, np.nan, np.nan
    pending = None
    for i in range(n):
        c = float(close.iloc[i])
        if cur == 1 and (c <= stop or c >= target):
            cur, stop, target = 0, np.nan, np.nan
        elif cur == -1 and (c >= stop or c <= target):
            cur, stop, target = 0, np.nan, np.nan

        if pending is not None:
            side, event_mid, event_extreme = pending
            if side == 1:
                confirmed = (op.iloc[i] < c and c > event_mid and long_ok[i])
                risk = c - event_extreme
                if cur == 0 and confirmed and risk > 0:
                    cur, stop, target = 1, event_extreme, c + p["reward_r"] * risk
            else:
                confirmed = (op.iloc[i] > c and c < event_mid and short_ok[i])
                risk = event_extreme - c
                if cur == 0 and confirmed and risk > 0:
                    cur, stop, target = -1, event_extreme, c - p["reward_r"] * risk
            pending = None

        if cur == 0 and pending is None and event[i]:
            location = loc.iloc[i]
            midpoint = (float(high.iloc[i]) + float(low.iloc[i])) / 2.0
            if location <= p["close_extreme_fraction"]:
                pending = (1, midpoint, float(low.iloc[i]))
            elif location >= 1.0 - p["close_extreme_fraction"]:
                pending = (-1, midpoint, float(high.iloc[i]))
        out[i] = cur
    return out


def _auction_volume_effort_raw(df, p, long_ok, short_ok):
    """Approximate auction/value-area execution using OHLCV effort and result.

    Public candle data cannot observe aggressive/passive order flow directly. This
    family therefore freezes a reproducible proxy: relative volume is effort,
    candle range relative to ATR is result, and rolling volume-weighted typical
    price plus rolling quantiles approximate POC/VAH/VAL. Entries require either
    absorption/exhaustion confirmation or an accepted Value Area boundary break.
    """
    from strategy_engine import DataError
    if VOLUME_COL not in df.columns:
        raise DataError(f"auction-volume strategy needs volume column '{VOLUME_COL}'")
    high, low, close, op, volume = (df[x] for x in ("high", "low", "close", "open", VOLUME_COL))
    if (volume < 0).any() or not np.isfinite(volume.to_numpy(float)).all():
        raise DataError("auction-volume strategy requires finite, non-negative volume")

    av = atr(high, low, close, p["atr_period"])
    span = (high - low).replace(0, np.nan)
    spread = span / av.replace(0, np.nan)
    effort = volume / volume.rolling(p["volume_window"], min_periods=p["volume_window"]).mean().shift(1)
    typical = (high + low + close) / 3.0
    vol_sum = volume.rolling(p["profile_window"], min_periods=p["profile_window"]).sum()
    poc = (typical * volume).rolling(p["profile_window"], min_periods=p["profile_window"]).sum() / vol_sum
    vah = typical.rolling(p["profile_window"], min_periods=p["profile_window"]).quantile(p["value_area_high"])
    val = typical.rolling(p["profile_window"], min_periods=p["profile_window"]).quantile(p["value_area_low"])

    down = close < op
    up = close > op
    bullish_result = up & (close > close.shift(1)) & (spread >= p["confirmation_spread_atr"])
    bearish_result = down & (close < close.shift(1)) & (spread >= p["confirmation_spread_atr"])
    bullish_absorption = down.shift(1) & (effort.shift(1) >= p["effort_mult"]) \
        & (spread.shift(1) <= p["absorption_spread_atr"]) & bullish_result \
        & (effort >= p["confirmation_effort_mult"])
    bearish_absorption = up.shift(1) & (effort.shift(1) >= p["effort_mult"]) \
        & (spread.shift(1) <= p["absorption_spread_atr"]) & bearish_result \
        & (effort >= p["confirmation_effort_mult"])
    bullish_exhaustion = down.shift(1) & (effort.shift(1) <= p["exhaustion_effort_max"]) \
        & (spread.shift(1) <= p["exhaustion_spread_atr"]) & bullish_result \
        & (effort >= p["confirmation_effort_mult"])
    bearish_exhaustion = up.shift(1) & (effort.shift(1) <= p["exhaustion_effort_max"]) \
        & (spread.shift(1) <= p["exhaustion_spread_atr"]) & bearish_result \
        & (effort >= p["confirmation_effort_mult"])

    accepted_above = (close > vah) & (close.shift(1) > vah.shift(1)) & (effort >= p["acceptance_effort_mult"])
    accepted_below = (close < val) & (close.shift(1) < val.shift(1)) & (effort >= p["acceptance_effort_mult"])
    reclaimed_val = (close.shift(1) < val.shift(1)) & (close >= val) & (effort >= p["acceptance_effort_mult"])
    reclaimed_vah = (close.shift(1) > vah.shift(1)) & (close <= vah) & (effort >= p["acceptance_effort_mult"])
    long_entry = bullish_absorption | bullish_exhaustion | accepted_above | reclaimed_val
    short_entry = bearish_absorption | bearish_exhaustion | accepted_below | reclaimed_vah
    long_exit = (close < poc) | short_entry
    short_exit = (close > poc) | long_entry
    ready = av.notna() & effort.notna() & poc.notna() & vah.notna() & val.notna()
    return apply_state((long_entry & ready).to_numpy(bool), (short_entry & ready).to_numpy(bool),
                       (long_exit | ~ready).to_numpy(bool), (short_exit | ~ready).to_numpy(bool),
                       long_ok, short_ok)


def _auction_v2_state(long_entry, short_entry, long_exit, short_exit, long_ok, short_ok,
                      poc, close, atr_values, cooldown_bars=0, poc_exit_bars=1,
                      poc_exit_buffer_atr=0.0):
    """Auction-v2 state machine with POC hysteresis and post-exit cooldown."""
    n = len(close)
    out = np.zeros(n, dtype=int)
    cur, cooldown, long_poc_count, short_poc_count = 0, 0, 0, 0
    for i in range(n):
        if cooldown:
            cooldown -= 1
        c, level, a = float(close.iloc[i]), poc.iloc[i], atr_values.iloc[i]
        below = bool(np.isfinite(level) and c < level)
        above = bool(np.isfinite(level) and c > level)
        if cur == 1:
            long_poc_count = long_poc_count + 1 if below else 0
            buffered = bool(np.isfinite(a) and np.isfinite(level) and c < level - poc_exit_buffer_atr * a)
            hit = long_exit[i] or long_poc_count >= poc_exit_bars or buffered or not long_ok[i]
            if hit:
                cur = 0
                cooldown = cooldown_bars
                long_poc_count = 0
        elif cur == -1:
            short_poc_count = short_poc_count + 1 if above else 0
            buffered = bool(np.isfinite(a) and np.isfinite(level) and c > level + poc_exit_buffer_atr * a)
            hit = short_exit[i] or short_poc_count >= poc_exit_bars or buffered or not short_ok[i]
            if hit:
                cur = 0
                cooldown = cooldown_bars
                short_poc_count = 0
        if cur == 0 and cooldown == 0:
            if long_entry[i] and long_ok[i]:
                cur = 1
                long_poc_count = 0
            elif short_entry[i] and short_ok[i]:
                cur = -1
                short_poc_count = 0
        out[i] = cur
    return out


def _auction_volume_effort_v2_raw(df, p, long_ok, short_ok, variant):
    """Auction v2 ablations: throttle, multi-bar acceptance, anti-churn, and combined."""
    from strategy_engine import DataError
    if VOLUME_COL not in df.columns:
        raise DataError(f"auction-volume strategy needs volume column '{VOLUME_COL}'")
    high, low, close, op, volume = (df[x] for x in ("high", "low", "close", "open", VOLUME_COL))
    if (volume < 0).any() or not np.isfinite(volume.to_numpy(float)).all():
        raise DataError("auction-volume strategy requires finite, non-negative volume")

    av = atr(high, low, close, p["atr_period"])
    span = (high - low).replace(0, np.nan)
    spread = span / av.replace(0, np.nan)
    effort = volume / volume.rolling(p["volume_window"], min_periods=p["volume_window"]).mean().shift(1)
    typical = (high + low + close) / 3.0
    vol_sum = volume.rolling(p["profile_window"], min_periods=p["profile_window"]).sum()
    poc = (typical * volume).rolling(p["profile_window"], min_periods=p["profile_window"]).sum() / vol_sum
    vah = typical.rolling(p["profile_window"], min_periods=p["profile_window"]).quantile(p["value_area_high"])
    val = typical.rolling(p["profile_window"], min_periods=p["profile_window"]).quantile(p["value_area_low"])

    down, up = close < op, close > op
    bullish_result = up & (close > close.shift(1)) & (spread >= p["confirmation_spread_atr"])
    bearish_result = down & (close < close.shift(1)) & (spread >= p["confirmation_spread_atr"])
    bullish_absorption = down.shift(1) & (effort.shift(1) >= p["effort_mult"]) \
        & (spread.shift(1) <= p["absorption_spread_atr"]) & bullish_result \
        & (effort >= p["confirmation_effort_mult"])
    bearish_absorption = up.shift(1) & (effort.shift(1) >= p["effort_mult"]) \
        & (spread.shift(1) <= p["absorption_spread_atr"]) & bearish_result \
        & (effort >= p["confirmation_effort_mult"])
    bullish_exhaustion = down.shift(1) & (effort.shift(1) <= p["exhaustion_effort_max"]) \
        & (spread.shift(1) <= p["exhaustion_spread_atr"]) & bullish_result \
        & (effort >= p["confirmation_effort_mult"])
    bearish_exhaustion = up.shift(1) & (effort.shift(1) <= p["exhaustion_effort_max"]) \
        & (spread.shift(1) <= p["exhaustion_spread_atr"]) & bearish_result \
        & (effort >= p["confirmation_effort_mult"])

    n_accept = p["acceptance_bars"] if variant in {"acceptance", "combined"} else 2
    above, below = close > vah, close < val
    accepted_above = (above.rolling(n_accept, min_periods=n_accept).sum() == n_accept) \
        & (effort >= p["acceptance_effort_mult"])
    accepted_below = (below.rolling(n_accept, min_periods=n_accept).sum() == n_accept) \
        & (effort >= p["acceptance_effort_mult"])
    if n_accept > 2:
        reclaimed_val = (close >= val).rolling(n_accept, min_periods=n_accept).sum().eq(n_accept) \
            & close.shift(n_accept).lt(val.shift(n_accept)) & (effort >= p["acceptance_effort_mult"])
        reclaimed_vah = (close <= vah).rolling(n_accept, min_periods=n_accept).sum().eq(n_accept) \
            & close.shift(n_accept).gt(vah.shift(n_accept)) & (effort >= p["acceptance_effort_mult"])
    else:
        reclaimed_val = (close.shift(1) < val.shift(1)) & (close >= val) \
            & (effort >= p["acceptance_effort_mult"])
        reclaimed_vah = (close.shift(1) > vah.shift(1)) & (close <= vah) \
            & (effort >= p["acceptance_effort_mult"])
    long_entry = bullish_absorption | bullish_exhaustion | accepted_above | reclaimed_val
    short_entry = bearish_absorption | bearish_exhaustion | accepted_below | reclaimed_vah

    if variant in {"throttle", "combined"}:
        logret = np.log(close / close.shift(1))
        rv = logret.rolling(p["volatility_window"], min_periods=p["volatility_window"]).std()
        ref = rv.rolling(p["volatility_reference_window"], min_periods=p["volatility_window"]).quantile(
            p["caution_percentile"]).shift(1)
        shock_ref = rv.rolling(p["volatility_reference_window"], min_periods=p["volatility_window"]).quantile(
            p["shock_percentile"]).shift(1)
        shock = (rv >= shock_ref) | (spread >= p["shock_range_atr"])
        normal = rv.notna() & ref.notna() & (rv < ref) & ~shock
        long_entry &= normal
        short_entry &= normal

    ready = av.notna() & effort.notna() & poc.notna() & vah.notna() & val.notna()
    long_entry &= ready
    short_entry &= ready
    anti_churn = variant in {"anti_churn", "combined"}
    exit_bars = p["poc_exit_bars"] if anti_churn else 1
    exit_buffer = p["poc_exit_buffer_atr"] if anti_churn else 0.0
    cooldown = p["post_exit_cooldown_bars"] if anti_churn else 0
    long_exit = (short_entry | ~ready).to_numpy(bool)
    short_exit = (long_entry | ~ready).to_numpy(bool)
    return _auction_v2_state(long_entry.to_numpy(bool), short_entry.to_numpy(bool), long_exit, short_exit,
                             long_ok, short_ok, poc, close, av, cooldown, exit_bars, exit_buffer)




def daily_quote_base_vwap(index, vol_base, vol_quote):
    """UTC-calendar-day VWAP from OKX base quantity and quote turnover candle aggregates."""
    from strategy_engine import DataError
    if not isinstance(index, pd.DatetimeIndex) or index.tz is None:
        raise DataError("VWAP strategy requires a timezone-aware UTC candle index")
    utc_index = index.tz_convert("UTC")
    base = pd.Series(pd.to_numeric(vol_base, errors="coerce").to_numpy(float), index=index)
    quote = pd.Series(pd.to_numeric(vol_quote, errors="coerce").to_numpy(float), index=index)
    base_values, quote_values = base.to_numpy(float), quote.to_numpy(float)
    if (not np.isfinite(base_values).all() or not np.isfinite(quote_values).all()
            or (base_values < 0).any() or (quote_values < 0).any()):
        raise DataError("VWAP volume fields vol_base and vol_quote must be finite and non-negative")
    if ((base_values == 0) != (quote_values == 0)).any():
        raise DataError("VWAP volume fields vol_base and vol_quote must both be zero or both be positive")
    days = utc_index.normalize()
    base_cum = base.groupby(days, sort=False).cumsum()
    quote_cum = quote.groupby(days, sort=False).cumsum()
    return quote_cum / base_cum.where(base_cum > 0)



def normalized_ease_of_movement(high, low, close, vol_quote, window=96):
    """Dimensionless midpoint displacement × candle range / relative quote turnover.

    The turnover reference and trigger magnitude are both based only on prior bars.
    Returns (EOM, prior rolling median absolute EOM).
    """
    from strategy_engine import DataError
    h = pd.to_numeric(high, errors="coerce").astype(float)
    l = pd.to_numeric(low, errors="coerce").astype(float)
    c = pd.to_numeric(close, errors="coerce").astype(float)
    q = pd.to_numeric(vol_quote, errors="coerce").astype(float)
    values = (h.to_numpy(), l.to_numpy(), c.to_numpy(), q.to_numpy())
    if any(not np.isfinite(v).all() for v in values):
        raise DataError("EOM requires finite high, low, close and vol_quote values")
    if (c <= 0).any() or (h < l).any() or (q <= 0).any():
        raise DataError("EOM requires positive close/quote turnover and high >= low")
    midpoint = (h + l) / 2.0
    prior_close = c.shift(1)
    prior_quote_median = q.rolling(window, min_periods=window).median().shift(1)
    relative_turnover = q / prior_quote_median.where(prior_quote_median > 0)
    displacement = (midpoint - midpoint.shift(1)) / prior_close
    normalized_range = (h - l) / prior_close
    eom = (displacement * normalized_range) / relative_turnover
    trigger = eom.abs().rolling(window, min_periods=window).median().shift(1)
    return eom, trigger


def _normalized_eom_continuation_raw(df, p, long_ok, short_ok):
    """Continue a directional EOM impulse while its sign remains intact."""
    from strategy_engine import DataError
    if "vol_quote" not in df.columns:
        raise DataError("EOM strategy requires 'vol_quote' quote-turnover column")
    eom, trigger = normalized_ease_of_movement(
        df["high"], df["low"], df["close"], df["vol_quote"], window=96)
    av = atr(df["high"], df["low"], df["close"], 14)
    ready = eom.notna() & trigger.notna() & (trigger > 0) & av.notna()
    prior_ready = ready.shift(1, fill_value=False)
    long_entry = ready & prior_ready & (eom > trigger) & (eom.shift(1) <= trigger.shift(1))
    short_entry = ready & prior_ready & (eom < -trigger) & (eom.shift(1) >= -trigger.shift(1))
    long_exit = (eom <= 0) | eom.isna()
    short_exit = (eom >= 0) | eom.isna()
    return apply_state(long_entry.to_numpy(bool), short_entry.to_numpy(bool),
                       long_exit.to_numpy(bool), short_exit.to_numpy(bool), long_ok, short_ok)



def _vwap_daily_acceptance_raw(df, p, long_ok, short_ok):
    """Trade a same-UTC-day VWAP cross only after a second completed close holds beyond it."""
    from strategy_engine import DataError
    if "vol_base" not in df.columns or "vol_quote" not in df.columns:
        raise DataError("VWAP strategy requires both 'vol_base' and 'vol_quote' columns")
    if not isinstance(df.index, pd.DatetimeIndex) or df.index.tz is None:
        raise DataError("VWAP strategy requires a timezone-aware UTC candle index")
    utc_index = df.index.tz_convert("UTC")
    vwap = daily_quote_base_vwap(df.index, df["vol_base"], df["vol_quote"])
    close = df["close"]
    days = utc_index.normalize()
    day_series = pd.Series(days, index=df.index)
    same_day = day_series.eq(day_series.shift(1)) & day_series.eq(day_series.shift(2))
    crossed_up_and_held = ((close.shift(2) <= vwap.shift(2)) & (close.shift(1) > vwap.shift(1))
                           & (close > vwap) & same_day)
    crossed_down_and_held = ((close.shift(2) >= vwap.shift(2)) & (close.shift(1) < vwap.shift(1))
                             & (close < vwap) & same_day)
    day_end = (utc_index + pd.Timedelta(minutes=15)).normalize() != days
    can_enter = ~day_end
    atr_ready = atr(df["high"], df["low"], close, 14).notna()
    long_entry = (crossed_up_and_held & can_enter & atr_ready).to_numpy(bool)
    short_entry = (crossed_down_and_held & can_enter & atr_ready).to_numpy(bool)
    long_exit = ((close <= vwap) | day_end).to_numpy(bool)
    short_exit = ((close >= vwap) | day_end).to_numpy(bool)
    return apply_state(long_entry, short_entry, long_exit, short_exit, long_ok, short_ok)



def aroon_oscillator(high, low, period=96):
    """Aroon Up/Down oscillator from the most recent extrema in each rolling window.

    Ties use the most recent occurrence. The current bar is included; the oldest
    observation in a full window has age period-1 and the current bar has age 0.
    """
    from strategy_engine import DataError
    h = pd.to_numeric(high, errors="coerce").astype(float)
    l = pd.to_numeric(low, errors="coerce").astype(float)
    if not np.isfinite(h.to_numpy()).all() or not np.isfinite(l.to_numpy()).all():
        raise DataError("Aroon requires finite high and low values")
    if (h < l).any():
        raise DataError("Aroon requires high >= low")
    denominator = float(period - 1)
    def bars_since_latest_extreme(values, find_max):
        reversed_values = values[::-1]
        offset = int(np.argmax(reversed_values) if find_max else np.argmin(reversed_values))
        return float(offset)
    high_age = h.rolling(period, min_periods=period).apply(
        lambda values: bars_since_latest_extreme(values, True), raw=True)
    low_age = l.rolling(period, min_periods=period).apply(
        lambda values: bars_since_latest_extreme(values, False), raw=True)
    aroon_up = 100.0 * (denominator - high_age) / denominator
    aroon_down = 100.0 * (denominator - low_age) / denominator
    return aroon_up, aroon_down, aroon_up - aroon_down


def _aroon_directional_persistence_raw(df, p, long_ok, short_ok):
    """Trade directional imbalance in the recency of rolling highs and lows."""
    from strategy_engine import DataError
    if not {"high", "low", "close"}.issubset(df.columns):
        raise DataError("Aroon strategy requires high, low and close columns")
    _, _, oscillator = aroon_oscillator(df["high"], df["low"], period=96)
    atr_ready = atr(df["high"], df["low"], df["close"], 14).notna()
    ready = oscillator.notna() & atr_ready
    prior_ready = ready.shift(1, fill_value=False)
    long_entry = (ready & prior_ready & (oscillator.shift(1) <= 50.0) & (oscillator > 50.0))
    short_entry = (ready & prior_ready & (oscillator.shift(1) >= -50.0) & (oscillator < -50.0))
    long_exit = (oscillator <= 0.0) | oscillator.isna()
    short_exit = (oscillator >= 0.0) | oscillator.isna()
    return apply_state(long_entry.to_numpy(bool), short_entry.to_numpy(bool),
                       long_exit.to_numpy(bool), short_exit.to_numpy(bool), long_ok, short_ok)


def _bb_compression_breakout_raw(df, p, long_ok, short_ok):
    """Trade a Bollinger-band escape after a recent prior-only volatility squeeze."""
    close = df["close"]
    mid, upper, lower = bollinger(close, window=20, k=2.0)
    width = (upper - lower) / mid.where(mid > 0)
    prior_width_q10 = width.rolling(96, min_periods=96).quantile(0.10).shift(1)
    compression = width.notna() & prior_width_q10.notna() & (width <= prior_width_q10)
    recent_compression = (compression.astype(int).rolling(12, min_periods=1).max()
                          .shift(1).fillna(0).astype(bool))
    ready = mid.notna() & upper.notna() & lower.notna() & recent_compression
    long_entry = (ready & (close.shift(1) <= upper.shift(1)) & (close > upper))
    short_entry = (ready & (close.shift(1) >= lower.shift(1)) & (close < lower))
    # Exit only when price re-enters the band after the breakout.
    long_exit = close <= upper
    short_exit = close >= lower
    return apply_state(long_entry.to_numpy(bool), short_entry.to_numpy(bool),
                       long_exit.to_numpy(bool), short_exit.to_numpy(bool), long_ok, short_ok)


def rolling_volume_profile(high, low, close, volume, window, bins=24, value_area=0.70):
    """Return prior-window POC, VAH and VAL from a deterministic binned profile.

    Each profile uses the typical price of each completed prior candle and its
    aggregate volume. The current candle is excluded from its own profile. The
    value area is the smallest contiguous set grown from the POC by repeatedly
    adding the higher-volume adjacent bin until the requested share of volume is
    covered. This is an OHLCV proxy, not true footprint/order-book data.
    """
    from strategy_engine import DataError
    h = pd.to_numeric(high, errors="coerce").astype(float)
    l = pd.to_numeric(low, errors="coerce").astype(float)
    c = pd.to_numeric(close, errors="coerce").astype(float)
    v = pd.to_numeric(volume, errors="coerce").astype(float)
    arrays = (h.to_numpy(), l.to_numpy(), c.to_numpy(), v.to_numpy())
    if any(not np.isfinite(x).all() for x in arrays):
        raise DataError("volume profile requires finite high, low, close and volume values")
    if (h < l).any() or (l <= 0).any() or (c <= 0).any() or (v < 0).any():
        raise DataError("volume profile requires positive prices, high >= low and non-negative volume")
    if window < 2 or bins < 2 or not 0 < value_area <= 1:
        raise DataError("volume profile window/bins/value_area parameters are invalid")

    typical = (h + l + c) / 3.0
    poc = pd.Series(np.nan, index=c.index, dtype=float)
    vah = poc.copy()
    val = poc.copy()
    for i in range(window, len(c)):
        prices = typical.iloc[i - window:i].to_numpy()
        vols = v.iloc[i - window:i].to_numpy()
        lo, hi = float(prices.min()), float(prices.max())
        if hi <= lo:
            poc.iloc[i] = vah.iloc[i] = val.iloc[i] = lo
            continue
        edges = np.linspace(lo, hi, bins + 1)
        weights, _ = np.histogram(prices, bins=edges, weights=vols)
        total = float(weights.sum())
        if total <= 0:
            continue
        p = int(np.argmax(weights))
        left = right = p
        covered = float(weights[p])
        target = total * value_area
        while covered < target and (left > 0 or right < bins - 1):
            left_weight = weights[left - 1] if left > 0 else -1.0
            right_weight = weights[right + 1] if right < bins - 1 else -1.0
            if right_weight >= left_weight:
                right += 1
                covered += float(weights[right])
            else:
                left -= 1
                covered += float(weights[left])
        step = (hi - lo) / bins
        poc.iloc[i] = lo + (p + 0.5) * step
        val.iloc[i] = lo + left * step
        vah.iloc[i] = lo + (right + 1) * step
    return poc, vah, val


def _auction_effort_result_raw(df, p, long_ok, short_ok):
    """Trade accepted value-area breaks only when volume effort has price result."""
    if VOLUME_COL not in df.columns:
        from strategy_engine import DataError
        raise DataError(f"auction strategy needs volume column '{VOLUME_COL}'")
    high, low, close, op = df["high"], df["low"], df["close"], df["open"]
    volume = pd.to_numeric(df[VOLUME_COL], errors="coerce")
    if not np.isfinite(volume.to_numpy(float)).all() or (volume < 0).any():
        from strategy_engine import DataError
        raise DataError(f"auction strategy volume column '{VOLUME_COL}' must be finite and non-negative")
    _, vah, val = rolling_volume_profile(
        high, low, close, volume, p["profile_window"], p["profile_bins"], p["value_area"])
    atr_values = atr(high, low, close, p["atr_period"])
    volume_reference = volume.rolling(p["volume_window"], min_periods=p["volume_window"]).mean().shift(1)
    effort = volume / volume_reference.where(volume_reference > 0)
    body = (close - op).abs() / atr_values.where(atr_values > 0)
    above = close > vah
    below = close < val
    accepted_long = above.rolling(p["acceptance_bars"], min_periods=p["acceptance_bars"]).sum() == p["acceptance_bars"]
    accepted_short = below.rolling(p["acceptance_bars"], min_periods=p["acceptance_bars"]).sum() == p["acceptance_bars"]
    fresh_long = accepted_long & ~accepted_long.shift(1, fill_value=False)
    fresh_short = accepted_short & ~accepted_short.shift(1, fill_value=False)
    long_entry = fresh_long & (effort >= p["effort_mult"]) & (close > op) & (body >= p["result_atr_mult"])
    short_entry = fresh_short & (effort >= p["effort_mult"]) & (close < op) & (body >= p["result_atr_mult"])
    long_exit = (close <= vah) | vah.isna()
    short_exit = (close >= val) | val.isna()
    return apply_state(long_entry.to_numpy(bool), short_entry.to_numpy(bool),
                       long_exit.to_numpy(bool), short_exit.to_numpy(bool), long_ok, short_ok)


def _check_auction_effort_result(p, err):
    if p.get("profile_bins", 0) < 2:
        err.append("'signals.profile_bins' must be >= 2")
    if p.get("acceptance_bars", 0) < 2:
        err.append("'signals.acceptance_bars' must be >= 2")
    if not 0 < p.get("value_area", 0) <= 1:
        err.append("'signals.value_area' must be > 0 and <= 1")
    for key in ("effort_mult", "result_atr_mult"):
        if p.get(key, 0) <= 0:
            err.append(f"'signals.{key}' must be > 0")




def chaikin_money_flow(high, low, close, volume, period):
    """Rolling Chaikin Money Flow; zero-range bars contribute zero money-flow volume."""
    span = (high - low).replace(0, np.nan)
    multiplier = (((close - low) - (high - close)) / span).fillna(0.0)
    money_flow_volume = multiplier * volume
    volume_sum = volume.rolling(period, min_periods=period).sum()
    flow_sum = money_flow_volume.rolling(period, min_periods=period).sum()
    return flow_sum / volume_sum.where(volume_sum > 0)


def _cmf_pressure_raw(df, p, long_ok, short_ok):
    """Enter after three consecutive CMF pressure bars; exit through a smaller hysteresis band."""
    if VOLUME_COL not in df.columns:
        from strategy_engine import DataError
        raise DataError(f"CMF strategy needs volume column '{VOLUME_COL}'")
    volume = pd.to_numeric(df[VOLUME_COL], errors="coerce")
    if not np.isfinite(volume.to_numpy(float)).all() or (volume < 0).any():
        from strategy_engine import DataError
        raise DataError(f"CMF strategy volume column '{VOLUME_COL}' must be finite and non-negative")
    cmf = chaikin_money_flow(df["high"], df["low"], df["close"], volume, p["cmf_period"])
    above = cmf >= p["pressure_threshold"]
    below = cmf <= -p["pressure_threshold"]
    long_entry = (above.rolling(p["persistence_bars"], min_periods=p["persistence_bars"]).sum()
                  == p["persistence_bars"]).to_numpy(bool)
    short_entry = (below.rolling(p["persistence_bars"], min_periods=p["persistence_bars"]).sum()
                   == p["persistence_bars"]).to_numpy(bool)
    long_exit = (cmf <= p["release_threshold"]).to_numpy(bool)
    short_exit = (cmf >= -p["release_threshold"]).to_numpy(bool)
    return apply_state(long_entry, short_entry, long_exit, short_exit, long_ok, short_ok)


def _check_cmf_pressure(p, err):
    pressure, release = p.get("pressure_threshold"), p.get("release_threshold")
    if isinstance(pressure, (int, float)) and not isinstance(pressure, bool) and not 0 < pressure <= 1:
        err.append("'signals.pressure_threshold' must be > 0 and <= 1")
    if isinstance(release, (int, float)) and not isinstance(release, bool) and not 0 <= release < 1:
        err.append("'signals.release_threshold' must be >= 0 and < 1")
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (pressure, release)) and release >= pressure:
        err.append("'signals.release_threshold' must be below pressure_threshold")

def choppiness_index(high, low, close, period):
    """Choppiness Index: log-scaled sum of true range relative to the rolling high-low span."""
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    tr_sum = tr.rolling(period, min_periods=period).sum()
    span = high.rolling(period, min_periods=period).max() - low.rolling(period, min_periods=period).min()
    ratio = (tr_sum / span.where(span > 0)).clip(lower=1.0)
    return 100.0 * np.log10(ratio) / np.log10(period)



def directional_movement(high, low, close, period):
    """Wilder +DI, -DI and ADX. Undefined zero-denominator values remain NaN."""
    up = high.diff()
    down = -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    alpha = 1.0 / period
    smooth_tr = tr.ewm(alpha=alpha, adjust=False, min_periods=period).mean()
    smooth_plus = plus_dm.ewm(alpha=alpha, adjust=False, min_periods=period).mean()
    smooth_minus = minus_dm.ewm(alpha=alpha, adjust=False, min_periods=period).mean()
    plus_di = 100.0 * smooth_plus / smooth_tr.where(smooth_tr > 0)
    minus_di = 100.0 * smooth_minus / smooth_tr.where(smooth_tr > 0)
    di_sum = plus_di + minus_di
    dx = 100.0 * (plus_di - minus_di).abs() / di_sum.where(di_sum > 0)
    adx = dx.ewm(alpha=alpha, adjust=False, min_periods=period).mean()
    return plus_di, minus_di, adx


def _adx_dmi_transition_raw(df, p, long_ok, short_ok):
    """Enter on ADX crossing into a strengthening regime; DI leadership sets direction."""
    high, low, close = df["high"], df["low"], df["close"]
    plus_di, minus_di, adx_values = directional_movement(high, low, close, p["period"])
    threshold = p["adx_threshold"]
    regime_entry = (adx_values.shift(1) < threshold) & (adx_values >= threshold) & (adx_values > adx_values.shift(1))
    long_entry = (regime_entry & (plus_di > minus_di)).to_numpy(bool)
    short_entry = (regime_entry & (minus_di > plus_di)).to_numpy(bool)
    long_exit = ((adx_values < threshold) | (plus_di <= minus_di)).to_numpy(bool)
    short_exit = ((adx_values < threshold) | (minus_di <= plus_di)).to_numpy(bool)
    return apply_state(long_entry, short_entry, long_exit, short_exit, long_ok, short_ok)


def _check_adx_dmi(p, err):
    threshold = p.get("adx_threshold")
    if isinstance(threshold, (int, float)) and not isinstance(threshold, bool) and threshold <= 0:
        err.append("'signals.adx_threshold' must be > 0 and <= 100")



def _choppiness_expansion_raw(df, p, long_ok, short_ok):
    """Enter on a CHOP down-cross from the choppy regime when ATR expands above its prior baseline."""
    high, low, close, op = df["high"], df["low"], df["close"], df["open"]
    chop = choppiness_index(high, low, close, p["chop_period"])
    atr_values = atr(high, low, close, p["atr_period"])
    atr_reference = atr_values.rolling(p["atr_baseline_period"], min_periods=p["atr_baseline_period"]).mean().shift(1)
    expansion = atr_values > atr_reference
    crossed_out = (chop.shift(1) >= p["chop_threshold"]) & (chop < p["chop_threshold"])
    long_entry = (crossed_out & expansion & (close > op)).to_numpy(bool)
    short_entry = (crossed_out & expansion & (close < op)).to_numpy(bool)

    n = len(df)
    out = np.zeros(n, dtype=int)
    cur = 0
    for i in range(n):
        if cur != 0 and (not np.isfinite(chop.iloc[i]) or chop.iloc[i] >= p["chop_threshold"]):
            cur = 0
        if cur == 0:
            if long_entry[i] and long_ok[i]:
                cur = 1
            elif short_entry[i] and short_ok[i]:
                cur = -1
        out[i] = cur
    return out


def _check_choppiness_expansion(p, err):
    threshold = p.get("chop_threshold")
    if isinstance(threshold, (int, float)) and not isinstance(threshold, bool) and not 0 < threshold < 100:
        err.append("'signals.chop_threshold' must be > 0 and < 100")



def _check_volume_climax(p, err):
    for key in ("volume_mult", "range_atr_mult", "reward_r"):
        value = p.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value <= 0:
            err.append(f"'signals.{key}' must be > 0")
    fraction = p.get("close_extreme_fraction")
    if isinstance(fraction, (int, float)) and not isinstance(fraction, bool) and not 0 < fraction <= 0.5:
        err.append("'signals.close_extreme_fraction' must be > 0 and <= 0.5")


def _check_auction_volume(p, err):
    for key in ("effort_mult", "confirmation_effort_mult", "acceptance_effort_mult",
                "confirmation_spread_atr"):
        value = p.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value <= 0:
            err.append(f"'signals.{key}' must be > 0")
    for key in ("absorption_spread_atr", "exhaustion_spread_atr", "exhaustion_effort_max"):
        value = p.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value < 0:
            err.append(f"'signals.{key}' must be >= 0")
    lo, hi = p.get("value_area_low"), p.get("value_area_high")
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lo, hi)) \
            and not 0 < lo < hi < 1:
        err.append("'signals.value_area_low' and 'value_area_high' must satisfy 0 < low < high < 1")


def _check_auction_volume_v2(p, err):
    _check_auction_volume(p, err)
    for key in ("acceptance_bars", "volatility_window", "volatility_reference_window", "poc_exit_bars"):
        value = p.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value < 1:
            err.append(f"'signals.{key}' must be >= 1")
    value = p.get("post_exit_cooldown_bars")
    if isinstance(value, int) and not isinstance(value, bool) and value < 0:
        err.append("'signals.post_exit_cooldown_bars' must be >= 0")
    for key in ("caution_percentile", "shock_percentile"):
        value = p.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and not 0 < value < 1:
            err.append(f"'signals.{key}' must be > 0 and < 1")
    caution, shock = p.get("caution_percentile"), p.get("shock_percentile")
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (caution, shock)) and caution >= shock:
        err.append("'signals.caution_percentile' must be below shock_percentile")


def _check_range_sweep(p, err):
    lookback = p.get("lookback")
    if isinstance(lookback, int) and not isinstance(lookback, bool) and lookback < 2:
        err.append("'signals.lookback' must be >= 2")


def _trend_pullback_raw(df, p, long_ok, short_ok):
    """Enter on a close reclaim of the fast EMA in the direction of the local trend.

    The prior close must be on/through the pullback side of the fast EMA; the current
    close must reclaim it. The local fast/slow EMA ordering confirms direction. Exits
    occur when close crosses the slow EMA. Higher-timeframe gating is supplied by
    the shared engine and apply_state also exits when that gate turns off.
    """
    close = df["close"]
    fast = close.ewm(span=p["fast_ema"], adjust=False, min_periods=p["fast_ema"]).mean()
    slow = close.ewm(span=p["slow_ema"], adjust=False, min_periods=p["slow_ema"]).mean()
    long_entry = ((close.shift(1) <= fast.shift(1)) & (close > fast) & (fast > slow)).to_numpy(bool)
    short_entry = ((close.shift(1) >= fast.shift(1)) & (close < fast) & (fast < slow)).to_numpy(bool)
    long_exit = (close < slow).to_numpy(bool)
    short_exit = (close > slow).to_numpy(bool)
    return apply_state(long_entry, short_entry, long_exit, short_exit, long_ok, short_ok)


def _check_ema(p, err):
    if isinstance(p.get("fast_ema"), int) and isinstance(p.get("slow_ema"), int) and p["fast_ema"] >= p["slow_ema"]:
        err.append(f"'signals.fast_ema' ({p['fast_ema']}) must be smaller than slow_ema ({p['slow_ema']})")


def _check_breakout(p, err):
    if isinstance(p.get("lookback"), int) and isinstance(p.get("exit_lookback"), int) \
            and p["exit_lookback"] > p["lookback"]:
        err.append(f"'signals.exit_lookback' ({p['exit_lookback']}) must not exceed lookback ({p['lookback']})")


def _check_meanrev(p, err):
    if isinstance(p.get("bb_k"), (int, float)) and not isinstance(p["bb_k"], bool) and p["bb_k"] <= 0:
        err.append("'signals.bb_k' must be > 0")
    lo, hi = p.get("rsi_low"), p.get("rsi_high")
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lo, hi)) and lo >= hi:
        err.append(f"'signals.rsi_low' ({lo}) must be below rsi_high ({hi})")


def _check_momentum(p, err):
    t = p.get("threshold")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and t <= 0:
        err.append("'signals.threshold' must be > 0")


VOL_PARAMS = [Param("volume_window", "int", 1, None, False, 20), Param("volume_mult", "float", 0, None, False, 0.0)]

FAMILIES = {
    "ema_trend": Family(
        [Param("fast_ema", "int", 1, None, True, None), Param("slow_ema", "int", 1, None, True, None),
         Param("entry_band", "float", 0, None, False, 0.0), Param("min_hold_bars", "int", 0, None, False, 0)],
        _check_ema, _ema_raw),
    "donchian_breakout": Family(
        [Param("lookback", "int", 2, None, True, None), Param("exit_lookback", "int", 1, None, True, None)] + VOL_PARAMS,
        _check_breakout, _breakout_raw),
    "aroon_directional_persistence": Family([], lambda p, err: None, _aroon_directional_persistence_raw),
    "bb_compression_breakout": Family([], lambda p, err: None, _bb_compression_breakout_raw),
    "normalized_eom_continuation": Family([], lambda p, err: None, _normalized_eom_continuation_raw),
    "vwap_daily_acceptance": Family([], lambda p, err: None, _vwap_daily_acceptance_raw),
    "auction_effort_result_acceptance": Family(
        [Param("profile_window", "int", 2, None, True, None),
         Param("profile_bins", "int", 2, None, True, None),
         Param("value_area", "float", 0, 1, True, None),
         Param("acceptance_bars", "int", 2, None, True, None),
         Param("volume_window", "int", 2, None, True, None),
         Param("effort_mult", "float", 0, None, True, None),
         Param("atr_period", "int", 2, None, True, None),
         Param("result_atr_mult", "float", 0, None, True, None)],
        _check_auction_effort_result, _auction_effort_result_raw),
    "cmf_pressure_persistence": Family(
        [Param("cmf_period", "int", 2, None, True, None),
         Param("pressure_threshold", "float", 0, 1, True, None),
         Param("release_threshold", "float", 0, 1, True, None),
         Param("persistence_bars", "int", 1, None, True, None)],
        _check_cmf_pressure, _cmf_pressure_raw),
    "adx_dmi_transition": Family(
        [Param("period", "int", 2, None, True, None),
         Param("adx_threshold", "float", 0, 100, True, None)],
        _check_adx_dmi, _adx_dmi_transition_raw),
    "choppiness_volatility_expansion": Family(
        [Param("chop_period", "int", 2, None, True, None),
         Param("chop_threshold", "float", 0, 100, True, None),
         Param("atr_period", "int", 2, None, True, None),
         Param("atr_baseline_period", "int", 2, None, True, None)],
        _check_choppiness_expansion, _choppiness_expansion_raw),
    "volume_climax_exhaustion": Family(
        [Param("volume_window", "int", 1, None, True, None),
         Param("volume_mult", "float", 0, None, True, None),
         Param("atr_period", "int", 1, None, True, None),
         Param("range_atr_mult", "float", 0, None, True, None),
         Param("close_extreme_fraction", "float", 0, 0.5, True, None),
         Param("reward_r", "float", 0, None, True, None)],
        _check_volume_climax, _volume_climax_raw),
    "auction_volume_effort": Family(
        [Param("volume_window", "int", 2, None, True, None),
         Param("profile_window", "int", 2, None, True, None),
         Param("atr_period", "int", 2, None, True, None),
         Param("effort_mult", "float", 0, None, True, None),
         Param("confirmation_effort_mult", "float", 0, None, True, None),
         Param("acceptance_effort_mult", "float", 0, None, True, None),
         Param("absorption_spread_atr", "float", 0, None, True, None),
         Param("exhaustion_spread_atr", "float", 0, None, True, None),
         Param("exhaustion_effort_max", "float", 0, None, True, None),
         Param("confirmation_spread_atr", "float", 0, None, True, None),
         Param("value_area_low", "float", 0, 1, True, None),
         Param("value_area_high", "float", 0, 1, True, None)],
        _check_auction_volume, _auction_volume_effort_raw),
    "auction_volume_effort_v2_throttle": Family(
        [Param("volume_window", "int", 2, None, True, None), Param("profile_window", "int", 2, None, True, None),
         Param("atr_period", "int", 2, None, True, None), Param("effort_mult", "float", 0, None, True, None),
         Param("confirmation_effort_mult", "float", 0, None, True, None), Param("acceptance_effort_mult", "float", 0, None, True, None),
         Param("absorption_spread_atr", "float", 0, None, True, None), Param("exhaustion_spread_atr", "float", 0, None, True, None),
         Param("exhaustion_effort_max", "float", 0, None, True, None), Param("confirmation_spread_atr", "float", 0, None, True, None),
         Param("value_area_low", "float", 0, 1, True, None), Param("value_area_high", "float", 0, 1, True, None),
         Param("acceptance_bars", "int", 2, None, False, 3), Param("volatility_window", "int", 2, None, False, 96),
         Param("volatility_reference_window", "int", 2, None, False, 2688), Param("caution_percentile", "float", 0, 1, False, 0.80),
         Param("shock_percentile", "float", 0, 1, False, 0.95), Param("shock_range_atr", "float", 0, None, False, 2.5),
         Param("poc_exit_bars", "int", 1, None, False, 2), Param("poc_exit_buffer_atr", "float", 0, None, False, 0.25),
         Param("post_exit_cooldown_bars", "int", 0, None, False, 4)],
        _check_auction_volume_v2, lambda df, p, lo, so: _auction_volume_effort_v2_raw(df, p, lo, so, "throttle")),
    "auction_volume_effort_v2_acceptance": Family(
        [Param("volume_window", "int", 2, None, True, None), Param("profile_window", "int", 2, None, True, None),
         Param("atr_period", "int", 2, None, True, None), Param("effort_mult", "float", 0, None, True, None),
         Param("confirmation_effort_mult", "float", 0, None, True, None), Param("acceptance_effort_mult", "float", 0, None, True, None),
         Param("absorption_spread_atr", "float", 0, None, True, None), Param("exhaustion_spread_atr", "float", 0, None, True, None),
         Param("exhaustion_effort_max", "float", 0, None, True, None), Param("confirmation_spread_atr", "float", 0, None, True, None),
         Param("value_area_low", "float", 0, 1, True, None), Param("value_area_high", "float", 0, 1, True, None),
         Param("acceptance_bars", "int", 2, None, True, None), Param("volatility_window", "int", 2, None, False, 96),
         Param("volatility_reference_window", "int", 2, None, False, 2688), Param("caution_percentile", "float", 0, 1, False, 0.80),
         Param("shock_percentile", "float", 0, 1, False, 0.95), Param("shock_range_atr", "float", 0, None, False, 2.5),
         Param("poc_exit_bars", "int", 1, None, False, 2), Param("poc_exit_buffer_atr", "float", 0, None, False, 0.25),
         Param("post_exit_cooldown_bars", "int", 0, None, False, 4)],
        _check_auction_volume_v2, lambda df, p, lo, so: _auction_volume_effort_v2_raw(df, p, lo, so, "acceptance")),
    "auction_volume_effort_v2_anti_churn": Family(
        [Param("volume_window", "int", 2, None, True, None), Param("profile_window", "int", 2, None, True, None),
         Param("atr_period", "int", 2, None, True, None), Param("effort_mult", "float", 0, None, True, None),
         Param("confirmation_effort_mult", "float", 0, None, True, None), Param("acceptance_effort_mult", "float", 0, None, True, None),
         Param("absorption_spread_atr", "float", 0, None, True, None), Param("exhaustion_spread_atr", "float", 0, None, True, None),
         Param("exhaustion_effort_max", "float", 0, None, True, None), Param("confirmation_spread_atr", "float", 0, None, True, None),
         Param("value_area_low", "float", 0, 1, True, None), Param("value_area_high", "float", 0, 1, True, None),
         Param("acceptance_bars", "int", 2, None, False, 3), Param("volatility_window", "int", 2, None, False, 96),
         Param("volatility_reference_window", "int", 2, None, False, 2688), Param("caution_percentile", "float", 0, 1, False, 0.80),
         Param("shock_percentile", "float", 0, 1, False, 0.95), Param("shock_range_atr", "float", 0, None, False, 2.5),
         Param("poc_exit_bars", "int", 1, None, False, 2), Param("poc_exit_buffer_atr", "float", 0, None, False, 0.25),
         Param("post_exit_cooldown_bars", "int", 0, None, False, 4)],
        _check_auction_volume_v2, lambda df, p, lo, so: _auction_volume_effort_v2_raw(df, p, lo, so, "anti_churn")),
    "auction_volume_effort_v2_combined": Family(
        [Param("volume_window", "int", 2, None, True, None), Param("profile_window", "int", 2, None, True, None),
         Param("atr_period", "int", 2, None, True, None), Param("effort_mult", "float", 0, None, True, None),
         Param("confirmation_effort_mult", "float", 0, None, True, None), Param("acceptance_effort_mult", "float", 0, None, True, None),
         Param("absorption_spread_atr", "float", 0, None, True, None), Param("exhaustion_spread_atr", "float", 0, None, True, None),
         Param("exhaustion_effort_max", "float", 0, None, True, None), Param("confirmation_spread_atr", "float", 0, None, True, None),
         Param("value_area_low", "float", 0, 1, True, None), Param("value_area_high", "float", 0, 1, True, None),
         Param("acceptance_bars", "int", 2, None, True, None), Param("volatility_window", "int", 2, None, True, None),
         Param("volatility_reference_window", "int", 2, None, True, None), Param("caution_percentile", "float", 0, 1, True, None),
         Param("shock_percentile", "float", 0, 1, True, None), Param("shock_range_atr", "float", 0, None, True, None),
         Param("poc_exit_bars", "int", 1, None, True, None), Param("poc_exit_buffer_atr", "float", 0, None, True, None),
         Param("post_exit_cooldown_bars", "int", 0, None, True, None)],
        _check_auction_volume_v2, lambda df, p, lo, so: _auction_volume_effort_v2_raw(df, p, lo, so, "combined")),
    "range_sweep_reversal": Family(
        [Param("lookback", "int", 2, None, True, None)],
        _check_range_sweep, _range_sweep_raw),
    "trend_pullback": Family(
        [Param("fast_ema", "int", 1, None, True, None), Param("slow_ema", "int", 2, None, True, None)],
        _check_ema, _trend_pullback_raw),
    "mean_reversion": Family(
        [Param("bb_window", "int", 2, None, True, None), Param("bb_k", "float", 0, None, True, None),
         Param("rsi_period", "int", 1, None, True, None), Param("rsi_low", "float", 0, 100, True, None),
         Param("rsi_high", "float", 0, 100, True, None)],
        _check_meanrev, _meanrev_raw),
    "rsi_macd_impulse": Family([], lambda p, err: None, _rsi_macd_impulse_raw),
    "momentum": Family(
        [Param("lookback", "int", 1, None, True, None), Param("threshold", "float", 0, None, True, None)] + VOL_PARAMS,
        _check_momentum, _momentum_raw),
}


def validate_params(sig, family, errors):
    """Type/range-check one family's parameters in ``sig`` (already default-filled); append problems to errors."""
    for p in FAMILIES[family].params:
        v = sig.get(p.name)
        label = f"signals.{p.name}"
        if p.kind == "int":
            ok = isinstance(v, int) and not isinstance(v, bool)
        else:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool)
        if not ok:
            errors.append(f"'{label}' must be {'an integer' if p.kind == 'int' else 'a number'}, got {v!r}")
            continue
        if p.lo is not None and v < p.lo:
            errors.append(f"'{label}' must be >= {p.lo}, got {v}")
        if p.hi is not None and v > p.hi:
            errors.append(f"'{label}' must be <= {p.hi}, got {v}")
    FAMILIES[family].check(sig, errors)
