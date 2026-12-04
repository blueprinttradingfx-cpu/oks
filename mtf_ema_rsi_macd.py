"""Causal EMA50/RSI14/MACD MTF strategy-family signal builder.

Input frames use UTC candle-open timestamps. Decisions are indexed by lower-timeframe
candle close. Higher-timeframe values are visible only after their candle has closed.
This module emits entry events; portfolio execution and stateful exits remain in the
shared engine layer.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


VARIANTS = (
    "MTF-A", "MTF-B", "MTF-C", "MTF-D",
    "MTF-E", "MTF-F", "MTF-G", "MTF-H",
)
OVERLAYS = ("ADX", "ATR", "VOL", "CCI")
TIMEFRAME_PAIRS = {
    "1h_15m": ("1h", "15min"),
    "15m_5m": ("15min", "5min"),
}


class MTFStrategyError(ValueError):
    """Invalid input data or strategy selection."""


def _validate_frame(frame: pd.DataFrame, name: str, minutes: int) -> pd.DataFrame:
    required = {"open", "high", "low", "close"}
    missing = required - set(frame.columns)
    if missing:
        raise MTFStrategyError(f"{name} missing columns: {sorted(missing)}")
    if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
        raise MTFStrategyError(f"{name} index must be timezone-aware")
    if str(frame.index.tz) != "UTC":
        raise MTFStrategyError(f"{name} index must be UTC")
    if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise MTFStrategyError(f"{name} timestamps must be unique and increasing")
    if len(frame) > 1 and not (frame.index.to_series().diff().dropna() == pd.Timedelta(minutes=minutes)).all():
        raise MTFStrategyError(f"{name} has missing or misaligned {minutes}-minute candles")
    out = frame.copy()
    values = out[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values <= 0).any():
        raise MTFStrategyError(f"{name} OHLC values must be finite and positive")
    if (out.high < out[["open", "close", "low"]].max(axis=1)).any():
        raise MTFStrategyError(f"{name} has invalid highs")
    if (out.low > out[["open", "close", "high"]].min(axis=1)).any():
        raise MTFStrategyError(f"{name} has invalid lows")
    return out


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False, min_periods=period).mean()


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta).clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = gain / loss.where(loss != 0)
    value = 100 - 100 / (1 + rs)
    value = value.where(loss != 0, 100.0)
    value = value.where(~((gain == 0) & (loss == 0)), 50.0)
    return value.where(gain.notna() & loss.notna())


def true_range(frame: pd.DataFrame) -> pd.Series:
    prev = frame.close.shift(1)
    return pd.concat([
        frame.high - frame.low,
        (frame.high - prev).abs(),
        (frame.low - prev).abs(),
    ], axis=1).max(axis=1)


def wilder_atr(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    return true_range(frame).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()


def macd(close: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    line = ema(close, 12) - ema(close, 26)
    signal = line.ewm(span=9, adjust=False, min_periods=9).mean()
    return line, signal, line - signal


def cci(frame: pd.DataFrame, period: int = 20) -> pd.Series:
    typical = (frame.high + frame.low + frame.close) / 3.0
    mean = typical.rolling(period, min_periods=period).mean()
    deviation = typical.rolling(period, min_periods=period).apply(
        lambda x: float(np.mean(np.abs(x - np.mean(x)))), raw=True
    )
    return (typical - mean) / (0.015 * deviation.replace(0, np.nan))


def adx_dmi(frame: pd.DataFrame, period: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    up = frame.high.diff()
    down = -frame.low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=frame.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=frame.index)
    atr_value = wilder_atr(frame, period)
    plus_di = 100 * plus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean() / atr_value
    minus_di = 100 * minus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean() / atr_value
    denom = (plus_di + minus_di).replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / denom
    adx_value = dx.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    return adx_value, plus_di, minus_di


def _indicators(frame: pd.DataFrame) -> pd.DataFrame:
    line, signal, hist = macd(frame.close)
    out = pd.DataFrame(index=frame.index)
    out["ema50"] = ema(frame.close, 50)
    out["rsi14"] = wilder_rsi(frame.close)
    out["macd_line"] = line
    out["macd_signal"] = signal
    out["macd_hist"] = hist
    out["atr14"] = wilder_atr(frame)
    out["cci20"] = cci(frame)
    out["adx14"], out["plus_di"], out["minus_di"] = adx_dmi(frame)
    return out


def _asof_completed(source: pd.DataFrame, decision_times: pd.DatetimeIndex,
                    duration: pd.Timedelta) -> pd.DataFrame:
    """Expose a source candle only at its close; no start-label forward-fill."""
    available = source.copy()
    available.index = available.index + duration
    left = pd.DataFrame({"decision_time": decision_times})
    right = available.reset_index(names="available_at").sort_values("available_at")
    merged = pd.merge_asof(
        left.sort_values("decision_time"), right,
        left_on="decision_time", right_on="available_at", direction="backward",
        allow_exact_matches=True,
    )
    merged.index = pd.DatetimeIndex(merged.decision_time)
    return merged.drop(columns=["decision_time", "available_at"])


def _cross_up(a: pd.Series, b: pd.Series | float) -> pd.Series:
    if np.isscalar(b):
        return (a > b) & (a.shift(1) <= b)
    return (a > b) & (a.shift(1) <= b.shift(1))


def _cross_down(a: pd.Series, b: pd.Series | float) -> pd.Series:
    if np.isscalar(b):
        return (a < b) & (a.shift(1) >= b)
    return (a < b) & (a.shift(1) >= b.shift(1))


def build_signals(higher_bars: pd.DataFrame, entry_bars: pd.DataFrame,
                  variant: str = "MTF-A", overlay: str | None = None,
                  higher_minutes: int = 60, entry_minutes: int = 15) -> pd.DataFrame:
    """Return one row per completed entry candle with long/short entry events.

    variant is MTF-A..H. overlay is None, ADX, ATR, VOL or CCI. The caller
    supplies already-resampled, gap-free UTC OHLCV frames with open-time labels.
    """
    if variant not in VARIANTS:
        raise MTFStrategyError(f"unknown variant: {variant}")
    if overlay not in (None, *OVERLAYS):
        raise MTFStrategyError(f"unknown overlay: {overlay}")
    if higher_minutes <= entry_minutes or higher_minutes % entry_minutes:
        raise MTFStrategyError("higher timeframe must be an integer multiple of entry timeframe")
    higher = _validate_frame(higher_bars, "higher timeframe", higher_minutes)
    lower = _validate_frame(entry_bars, "entry timeframe", entry_minutes)
    if overlay == "VOL":
        if "vol_contracts" not in lower:
            raise MTFStrategyError("VOL overlay requires vol_contracts")
        vol = lower.vol_contracts.to_numpy(dtype=float)
        if not np.isfinite(vol).all() or (vol < 0).any():
            raise MTFStrategyError("VOL overlay requires finite non-negative contract volume")

    hi = _indicators(higher)
    lo = _indicators(lower)
    duration_hi = pd.Timedelta(minutes=higher_minutes)
    duration_lo = pd.Timedelta(minutes=entry_minutes)
    decision_times = lower.index + duration_lo
    hv = _asof_completed(hi, decision_times, duration_hi)
    lv = lo.copy()
    lv.index = decision_times

    hclose = _asof_completed(higher[["close"]], decision_times, duration_hi)["close"]
    h_bull = hclose > hv.ema50
    h_bear = hclose < hv.ema50
    h_rsi_bull, h_rsi_bear = hv.rsi14 > 50, hv.rsi14 < 50
    h_macd_bull = (hv.macd_line > 0) & (hv.macd_hist > 0)
    h_macd_bear = (hv.macd_line < 0) & (hv.macd_hist < 0)

    full_long = h_bull & h_rsi_bull & h_macd_bull
    full_short = h_bear & h_rsi_bear & h_macd_bear
    if variant in ("MTF-A", "MTF-E", "MTF-F", "MTF-G", "MTF-H"):
        bias_long, bias_short = full_long, full_short
    elif variant == "MTF-B":
        bias_long, bias_short = h_bull & h_macd_bull, h_bear & h_macd_bear
    elif variant == "MTF-C":
        bias_long, bias_short = h_bull & h_rsi_bull, h_bear & h_rsi_bear
    else:
        bias_long, bias_short = h_bull, h_bear

    l_rsi_bull, l_rsi_bear = lv.rsi14 > 50, lv.rsi14 < 50
    l_macd_bull = (lv.macd_line > 0) & (lv.macd_hist > 0)
    l_macd_bear = (lv.macd_line < 0) & (lv.macd_hist < 0)
    aligned_long = l_rsi_bull & l_macd_bull
    aligned_short = l_rsi_bear & l_macd_bear

    if variant in ("MTF-A", "MTF-B", "MTF-C", "MTF-D"):
        long_state, short_state = bias_long & aligned_long, bias_short & aligned_short
        long_entry = long_state & ~long_state.shift(1, fill_value=False)
        short_entry = short_state & ~short_state.shift(1, fill_value=False)
    elif variant == "MTF-E":
        long_entry = bias_long & l_rsi_bull & _cross_up(lv.macd_line, 0.0)
        short_entry = bias_short & l_rsi_bear & _cross_down(lv.macd_line, 0.0)
    elif variant == "MTF-F":
        long_entry = bias_long & l_rsi_bull & (lv.macd_line > 0) & _cross_up(lv.macd_line, lv.macd_signal)
        short_entry = bias_short & l_rsi_bear & (lv.macd_line < 0) & _cross_down(lv.macd_line, lv.macd_signal)
    elif variant == "MTF-G":
        prev_close = pd.Series(lower.close.shift(1).to_numpy(), index=decision_times)
        prev_ema = pd.Series(lo.ema50.shift(1).to_numpy(), index=decision_times)
        current_close = pd.Series(lower.close.to_numpy(), index=decision_times)
        current_ema = pd.Series(lo.ema50.to_numpy(), index=decision_times)
        long_entry = bias_long & (prev_close <= prev_ema) & (current_close > current_ema) & aligned_long
        short_entry = bias_short & (prev_close >= prev_ema) & (current_close < current_ema) & aligned_short
    else:  # MTF-H pullback/rejection
        near_long = (lower.low <= lo.ema50) & ((lo.ema50 - lower.low) <= 0.25 * lo.atr14)
        near_short = (lower.high >= lo.ema50) & ((lower.high - lo.ema50) <= 0.25 * lo.atr14)
        near_long = pd.Series(near_long.to_numpy(), index=decision_times)
        near_short = pd.Series(near_short.to_numpy(), index=decision_times)
        current_close = pd.Series(lower.close.to_numpy(), index=decision_times)
        current_ema = pd.Series(lo.ema50.to_numpy(), index=decision_times)
        long_entry = bias_long & near_long & (current_close > current_ema) & aligned_long
        short_entry = bias_short & near_short & (current_close < current_ema) & aligned_short
        # One event per continuous EMA touch/rejection sequence.
        touch_long = near_long
        touch_short = near_short
        long_entry &= ~touch_long.shift(1, fill_value=False)
        short_entry &= ~touch_short.shift(1, fill_value=False)

    if overlay == "ADX":
        adx_long = (hv.adx14 >= 20) & (hv.plus_di > hv.minus_di)
        adx_short = (hv.adx14 >= 20) & (hv.minus_di > hv.plus_di)
        long_entry &= adx_long
        short_entry &= adx_short
    elif overlay == "ATR":
        ratio = lo.atr14 / lower.close
        # Empirical rank of the current value against exactly the prior 96 bars.
        vals = ratio.to_numpy(dtype=float)
        ranks = np.full(len(vals), np.nan)
        for i in range(96, len(vals)):
            window = vals[i - 96:i]
            if np.isfinite(window).all() and np.isfinite(vals[i]):
                ranks[i] = np.mean(window <= vals[i])
        percentile = pd.Series(ranks, index=decision_times)
        long_entry &= percentile.between(0.20, 0.80, inclusive="both")
        short_entry &= percentile.between(0.20, 0.80, inclusive="both")
    elif overlay == "VOL":
        prior_mean = lower.vol_contracts.rolling(20, min_periods=20).mean().shift(1)
        vol_ok = pd.Series(lower.vol_contracts.to_numpy() >= (1.20 * prior_mean.to_numpy()), index=decision_times)
        long_entry &= vol_ok
        short_entry &= vol_ok
    elif overlay == "CCI":
        hc = _asof_completed(hi[["cci20"]], decision_times, duration_hi).cci20
        long_entry &= (hc > 0) & (lv.cci20 > 0)
        short_entry &= (hc < 0) & (lv.cci20 < 0)

    out = pd.DataFrame(index=decision_times)
    out["higher_bias"] = np.select([bias_long, bias_short], [1, -1], default=0)
    out["higher_ema_bull"] = h_bull.fillna(False).to_numpy(dtype=bool)
    out["higher_ema_bear"] = h_bear.fillna(False).to_numpy(dtype=bool)
    out["higher_close"] = hclose.to_numpy()
    out["higher_ema50"] = hv.ema50.to_numpy()
    out["higher_rsi14"] = hv.rsi14.to_numpy()
    out["higher_macd_line"] = hv.macd_line.to_numpy()
    out["higher_macd_hist"] = hv.macd_hist.to_numpy()
    out["entry_ema50"] = lv.ema50.to_numpy()
    out["entry_rsi14"] = lv.rsi14.to_numpy()
    out["entry_macd_line"] = lv.macd_line.to_numpy()
    out["entry_macd_hist"] = lv.macd_hist.to_numpy()
    out["entry_atr14"] = lv.atr14.to_numpy()
    out["ready"] = out[["higher_ema50", "higher_rsi14", "higher_macd_line",
                        "entry_ema50", "entry_rsi14", "entry_macd_line",
                        "entry_atr14"]].notna().all(axis=1)
    # Stateful exits are deliberately independent of the selected entry-bias variant:
    # only the specified entry-timeframe momentum reversals or HTF EMA50 invalidation exit.
    out["long_exit"] = (
        _cross_down(lv.rsi14, 50.0)
        | _cross_down(lv.macd_hist, 0.0)
        | (hclose <= hv.ema50)
    ).fillna(False).astype(bool)
    out["short_exit"] = (
        _cross_up(lv.rsi14, 50.0)
        | _cross_up(lv.macd_hist, 0.0)
        | (hclose >= hv.ema50)
    ).fillna(False).astype(bool)
    # Apply readiness before constructing the integer direction column. This
    # avoids assigning boolean False into an int64 column under strict pandas.
    out["long_entry"] = long_entry.fillna(False).astype(bool) & out["ready"]
    out["short_entry"] = short_entry.fillna(False).astype(bool) & out["ready"]
    out["entry_signal"] = np.select([out.long_entry, out.short_entry], [1, -1], default=0).astype("int8")
    return out


def build_position_targets(events: pd.DataFrame) -> np.ndarray:
    """Build one-position targets using the frozen MTF exit and re-entry contract.

    A position exits on its explicit directional exit event. A fresh opposite-side
    entry cannot occur on the same decision candle as an exit.
    """
    required = {"long_entry", "short_entry", "long_exit", "short_exit",
                "higher_ema_bull", "higher_ema_bear"}
    missing = required - set(events.columns)
    if missing:
        raise MTFStrategyError(f"position events missing columns: {sorted(missing)}")
    long_entry = events.long_entry.to_numpy(dtype=bool)
    short_entry = events.short_entry.to_numpy(dtype=bool)
    long_exit = events.long_exit.to_numpy(dtype=bool)
    short_exit = events.short_exit.to_numpy(dtype=bool)
    long_ok = events.higher_ema_bull.to_numpy(dtype=bool)
    short_ok = events.higher_ema_bear.to_numpy(dtype=bool)
    targets = np.zeros(len(events), dtype="int8")
    position = 0
    for i in range(len(events)):
        exited = False
        if position == 1 and (long_exit[i] or not long_ok[i]):
            position, exited = 0, True
        elif position == -1 and (short_exit[i] or not short_ok[i]):
            position, exited = 0, True
        if position == 0 and not exited:
            if long_entry[i] and long_ok[i]:
                position = 1
            elif short_entry[i] and short_ok[i]:
                position = -1
        targets[i] = position
    return targets
