"""Causal three-timeframe structure-break strategy primitives.

All candle indexes denote UTC candle *start* times. Decisions are made at candle
close; higher-timeframe values become visible only at their end timestamp.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TF = {"5m": 5, "15m": 15, "1H": 60}


def _validate_frame(frame: pd.DataFrame, timeframe: str, name: str) -> pd.DataFrame:
    if timeframe not in TF:
        raise ValueError(f"unsupported timeframe: {timeframe}")
    required = {"open", "high", "low", "close"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{name} missing columns: {sorted(missing)}")
    out = frame.copy().sort_index()
    idx = pd.DatetimeIndex(out.index)
    if idx.tz is None or str(idx.tz) != "UTC":
        raise ValueError(f"{name} index must be UTC-aware")
    if idx.has_duplicates or not idx.is_monotonic_increasing:
        raise ValueError(f"{name} index must be unique and increasing")
    step = pd.Timedelta(minutes=TF[timeframe])
    if len(idx) > 1 and not (idx.to_series().diff().dropna() == step).all():
        raise ValueError(f"{name} contains missing/irregular {timeframe} intervals")
    vals = out[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if not np.isfinite(vals).all() or (vals <= 0).any():
        raise ValueError(f"{name} contains non-finite or non-positive OHLC")
    if (out.high < out[["open", "low", "close"]].max(axis=1)).any():
        raise ValueError(f"{name} contains invalid highs")
    if (out.low > out[["open", "high", "close"]].min(axis=1)).any():
        raise ValueError(f"{name} contains invalid lows")
    return out


def wilder_atr(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    prev = frame.close.shift(1)
    tr = pd.concat([frame.high - frame.low,
                    (frame.high - prev).abs(), (frame.low - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta).clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = 100 - 100 / (1 + gain / loss.where(loss != 0))
    values = np.where((gain == 0) & (loss == 0), 50,
                      np.where(loss == 0, 100, rs))
    return pd.Series(np.where(gain.isna() | loss.isna(), np.nan, values), index=close.index)


def macd(close: pd.Series) -> tuple[pd.Series, pd.Series]:
    fast = close.ewm(span=12, adjust=False, min_periods=12).mean()
    slow = close.ewm(span=26, adjust=False, min_periods=26).mean()
    line = fast - slow
    signal = line.ewm(span=9, adjust=False, min_periods=9).mean()
    return line, line - signal


def confirmed_pivots(frame: pd.DataFrame) -> pd.DataFrame:
    """Pivot levels indexed at their confirmation candle, never at the pivot candle."""
    n = len(frame)
    low_confirm = np.full(n, np.nan)
    high_confirm = np.full(n, np.nan)
    lows = frame.low.to_numpy(float)
    highs = frame.high.to_numpy(float)
    for confirm_at in range(4, n):
        pivot_at = confirm_at - 2
        if (lows[pivot_at] < lows[pivot_at - 2:pivot_at]).all() and (lows[pivot_at] < lows[pivot_at + 1:pivot_at + 3]).all():
            low_confirm[confirm_at] = lows[pivot_at]
        if (highs[pivot_at] > highs[pivot_at - 2:pivot_at]).all() and (highs[pivot_at] > highs[pivot_at + 1:pivot_at + 3]).all():
            high_confirm[confirm_at] = highs[pivot_at]
    result = pd.DataFrame(index=frame.index)
    result["confirmed_swing_low"] = low_confirm
    result["confirmed_swing_high"] = high_confirm
    result["latest_swing_low"] = result.confirmed_swing_low.ffill()
    result["latest_swing_high"] = result.confirmed_swing_high.ffill()
    return result


def structure_breaks(frame: pd.DataFrame) -> pd.DataFrame:
    pivots = confirmed_pivots(frame)
    prior_close = frame.close.shift(1)
    result = pd.DataFrame(index=frame.index)
    result["bearish_break"] = ((pivots.latest_swing_low.notna())
                               & (prior_close >= pivots.latest_swing_low)
                               & (frame.close < pivots.latest_swing_low))
    result["bullish_break"] = ((pivots.latest_swing_high.notna())
                               & (prior_close <= pivots.latest_swing_high)
                               & (frame.close > pivots.latest_swing_high))
    result["swing_low"] = pivots.latest_swing_low
    result["swing_high"] = pivots.latest_swing_high
    return result


def _closed_asof(source: pd.DataFrame, decision_times: pd.DatetimeIndex,
                 timeframe: str) -> pd.DataFrame:
    """Forward-align source bars by end time; equal end times are already completed."""
    right = source.copy()
    right["_available_at"] = right.index + pd.Timedelta(minutes=TF[timeframe])
    left = pd.DataFrame({"_decision_at": decision_times}, index=decision_times)
    merged = pd.merge_asof(left.sort_values("_decision_at"),
                           right.reset_index(drop=True).sort_values("_available_at"),
                           left_on="_decision_at", right_on="_available_at",
                           direction="backward", allow_exact_matches=True)
    return merged.drop(columns=["_decision_at", "_available_at"]).set_axis(decision_times)


def _carry_setup_events(
    decision_times: pd.DatetimeIndex,
    event_dir: np.ndarray,
    event_close: pd.Series,
    regime: np.ndarray,
    macd_line: np.ndarray,
    macd_hist: np.ndarray,
) -> tuple[np.ndarray, list[pd.Timestamp | pd.NaT], np.ndarray]:
    """Expose a setup only on the next three 5m decisions, with live cancellation."""
    active_dir = 0
    active_source_close = pd.NaT
    active_dirs = np.zeros(len(decision_times), dtype=int)
    active_sources: list[pd.Timestamp | pd.NaT] = [pd.NaT] * len(decision_times)
    setup_events = np.zeros(len(decision_times), dtype=int)

    for i, decision_time in enumerate(decision_times):
        if active_dir != 0:
            momentum_agrees = (
                (macd_line[i] < 0 and macd_hist[i] < 0)
                if active_dir < 0 else
                (macd_line[i] > 0 and macd_hist[i] > 0)
            )
            still_aligned = regime[i] == active_dir and momentum_agrees
            in_window = (
                decision_time > active_source_close
                and decision_time <= active_source_close + pd.Timedelta(minutes=15)
            )
            if not (still_aligned and in_window):
                active_dir = 0
                active_source_close = pd.NaT

        # The current decision can use only a setup created earlier.
        active_dirs[i] = active_dir
        active_sources[i] = active_source_close

        is_new_event = (
            event_dir[i] != 0
            and pd.notna(event_close.iloc[i])
            and event_close.iloc[i] == decision_time
        )
        if is_new_event:
            setup_events[i] = event_dir[i]
            active_dir = int(event_dir[i])
            active_source_close = event_close.iloc[i]

    return active_dirs, active_sources, setup_events


def build_setup_table(bars_5m: pd.DataFrame, bars_15m: pd.DataFrame,
                      bars_1h: pd.DataFrame) -> pd.DataFrame:
    """Return completed 5m decisions and eligible setup/entry signals.

    The 15m setup candle itself cannot also be the 5m trigger candle: setup close
    must be strictly earlier than the 5m decision close.
    """
    m5 = _validate_frame(bars_5m, "5m", "5m")
    m15 = _validate_frame(bars_15m, "15m", "15m")
    h1 = _validate_frame(bars_1h, "1H", "1H")

    ema50 = h1.close.ewm(span=50, adjust=False, min_periods=50).mean()
    regime = pd.Series(np.where(h1.close < ema50, -1,
                        np.where(h1.close > ema50, 1, 0)), index=h1.index)
    m15_line, m15_hist = macd(m15.close)
    m15_break = structure_breaks(m15)
    # The 1H regime is sampled at each 15m candle's close. A 1H bar
    # beginning at 14:00 is not visible to the 15m close at 14:15.
    m15_close_times = m15.index + pd.Timedelta(minutes=15)
    regime_at_m15_close = _closed_asof(
        h1.assign(regime=regime), m15_close_times, "1H"
    ).regime
    setup_dir = pd.Series(0, index=m15.index, dtype=int)
    setup_dir[(regime_at_m15_close.to_numpy() == -1)
              & (m15_line < 0) & (m15_hist < 0) & m15_break.bearish_break] = -1
    setup_dir[(regime_at_m15_close.to_numpy() == 1)
              & (m15_line > 0) & (m15_hist > 0) & m15_break.bullish_break] = 1

    m5_line, m5_hist = macd(m5.close)
    m5_break = structure_breaks(m5)
    rsi = wilder_rsi(m5.close)
    atr = wilder_atr(m5)

    # Decision timestamps are the 5m candle closes, not their start labels.
    decision = m5.index + pd.Timedelta(minutes=5)
    m15_view = _closed_asof(m15.assign(macd_line=m15_line, macd_hist=m15_hist,
                                        setup_dir=setup_dir), decision, "15m")
    h1_view = _closed_asof(h1.assign(ema50=ema50, regime=regime), decision, "1H")

    out = m5.copy()
    out.index = decision
    out["decision_time"] = decision
    # Map the latest completed 15m candle back to its UTC start label.
    m15_end = m15.index + pd.Timedelta(minutes=15)
    m15_lookup = pd.Series(m15.index, index=m15_end)
    latest_m15_start = pd.Series(
        m15_lookup.reindex(m15_view.index, method="ffill").to_numpy(),
        index=decision,
    )
    event_dir = m15_view.setup_dir.fillna(0).astype(int).to_numpy()
    event_close = latest_m15_start + pd.Timedelta(minutes=15)

    out["m15_macd_line"] = m15_view.macd_line.to_numpy()
    out["m15_macd_hist"] = m15_view.macd_hist.to_numpy()
    out["h1_regime"] = h1_view.regime.fillna(0).astype(int).to_numpy()
    out["m5_macd_line"] = m5_line.to_numpy()
    out["m5_macd_hist"] = m5_hist.to_numpy()
    out["rsi14"] = rsi.to_numpy()
    out["atr14"] = atr.to_numpy()
    out["bearish_break"] = m5_break.bearish_break.to_numpy()
    out["bullish_break"] = m5_break.bullish_break.to_numpy()

    # Persist each 15m setup event for its next three completed 5m candles.
    active_dirs, active_sources, setup_events = _carry_setup_events(
        decision,
        event_dir,
        event_close,
        out["h1_regime"].to_numpy(),
        out["m15_macd_line"].to_numpy(),
        out["m15_macd_hist"].to_numpy(),
    )
    out["setup_dir"] = active_dirs
    out["setup_source_close"] = pd.to_datetime(active_sources, utc=True)
    out["setup_source_start"] = out["setup_source_close"] - pd.Timedelta(minutes=15)
    out["entry_signal"] = np.where(
        (out["setup_dir"].to_numpy() == -1)
        & out["bearish_break"].to_numpy()
        & (out["m5_macd_hist"].to_numpy() < 0)
        & (out["rsi14"].to_numpy() < 50),
        -1,
        np.where(
            (out["setup_dir"].to_numpy() == 1)
            & out["bullish_break"].to_numpy()
            & (out["m5_macd_hist"].to_numpy() > 0)
            & (out["rsi14"].to_numpy() > 50),
            1,
            0,
        ),
    )
    out["setup_event"] = setup_events
    return out
