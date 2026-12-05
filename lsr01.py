"""Causal signal construction for LSR-01 Liquidity Sweep Reclaim Trend Continuation v1.

All input indexes are UTC candle-open timestamps. A candle becomes observable only at
its close. The returned 5m signal is a close decision and is intended for next-open
execution by the dedicated LSR-01 portfolio simulator.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TIMEFRAMES = {"5m": 5, "15m": 15, "1H": 60, "4H": 240}


def _validate_frame(frame: pd.DataFrame, timeframe: str, *, volume: bool = False) -> None:
    if timeframe not in TIMEFRAMES:
        raise ValueError(f"unsupported timeframe: {timeframe}")
    required = {"open", "high", "low", "close"} | ({"vol_contracts"} if volume else set())
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{timeframe} frame missing columns: {sorted(missing)}")
    idx = frame.index
    if not isinstance(idx, pd.DatetimeIndex) or idx.tz is None or str(idx.tz) != "UTC":
        raise ValueError(f"{timeframe} index must be timezone-aware UTC candle-open timestamps")
    if idx.has_duplicates or not idx.is_monotonic_increasing:
        raise ValueError(f"{timeframe} index must be unique and increasing")
    step = pd.Timedelta(minutes=TIMEFRAMES[timeframe])
    if len(idx) > 1 and not idx.to_series().diff().dropna().eq(step).all():
        raise ValueError(f"{timeframe} data must be continuous")
    vals = frame[["open", "high", "low", "close"]].to_numpy(float)
    if not np.isfinite(vals).all() or (vals <= 0).any():
        raise ValueError(f"{timeframe} OHLC must be finite and positive")
    if (frame.high < frame[["open", "low", "close"]].max(axis=1)).any():
        raise ValueError(f"{timeframe} contains invalid high values")
    if (frame.low > frame[["open", "high", "close"]].min(axis=1)).any():
        raise ValueError(f"{timeframe} contains invalid low values")
    if volume:
        v = frame["vol_contracts"].to_numpy(float)
        if not np.isfinite(v).all() or (v < 0).any():
            raise ValueError("5m contract volume must be finite and non-negative")


def _atr(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    prev = frame.close.shift(1)
    tr = pd.concat([frame.high - frame.low, (frame.high - prev).abs(),
                    (frame.low - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def _regime(frame: pd.DataFrame) -> pd.Series:
    close = frame.close
    ema50 = close.ewm(span=50, adjust=False, min_periods=50).mean()
    ema200 = close.ewm(span=200, adjust=False, min_periods=200).mean()
    long_ok = (close > ema50) & (ema50 > ema200) & (ema50 > ema50.shift(4))
    short_ok = (close < ema50) & (ema50 < ema200) & (ema50 < ema50.shift(4))
    return pd.Series(np.select([long_ok, short_ok], [1, -1], default=0),
                     index=frame.index, dtype=int)


def _map_asof(source_decisions: pd.DatetimeIndex, source_values: np.ndarray,
              target_decisions: pd.DatetimeIndex) -> np.ndarray:
    """Map only completed source candles; exact close-time matches are observable."""
    loc = source_decisions.searchsorted(target_decisions, side="right") - 1
    out = np.zeros(len(target_decisions), dtype=int)
    valid = loc >= 0
    out[valid] = source_values[loc[valid]]
    return out


def _confirmed_pivots(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Return latest strict 2L/2R pivot high/low known before each candle opens.

    A pivot at k is confirmed only at the close of k+2. It can therefore first
    be used by the candle opening at k+3, never by the confirmation candle.
    """
    n = len(frame)
    highs = frame.high.to_numpy(float)
    lows = frame.low.to_numpy(float)
    known_high = np.full(n, np.nan)
    known_low = np.full(n, np.nan)
    for k in range(2, n - 2):
        if highs[k] > max(highs[k - 2:k]) and highs[k] > max(highs[k + 1:k + 3]):
            known_high[k + 3:] = highs[k]
        if lows[k] < min(lows[k - 2:k]) and lows[k] < min(lows[k + 1:k + 3]):
            known_low[k + 3:] = lows[k]
    # Carry the most recently confirmed level forward; NaN means no confirmed pivot.
    for i in range(1, n):
        if np.isnan(known_high[i]):
            known_high[i] = known_high[i - 1]
        if np.isnan(known_low[i]):
            known_low[i] = known_low[i - 1]
    return known_high, known_low


def build_signals(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Build frozen LSR-01 close decisions from confirmed 4H/1H/15m/5m OHLCV.

    Returns one row per 5m candle-open timestamp, with entry_signal (-1/0/+1),
    stop_price (derived at trigger close), setup_source_close (15m reclaim close),
    relative_volume, and diagnostic event timestamps/levels.
    """
    if set(frames) != set(TIMEFRAMES):
        raise ValueError("frames must contain exactly 5m, 15m, 1H, and 4H")
    for tf, frame in frames.items():
        _validate_frame(frame, tf, volume=(tf == "5m"))

    f5, f15, f1, f4 = (frames[x].copy() for x in ("5m", "15m", "1H", "4H"))
    for tf, frame in (("5m", f5), ("15m", f15), ("1H", f1), ("4H", f4)):
        frame["_decision"] = frame.index + pd.Timedelta(minutes=TIMEFRAMES[tf])

    # 4H regime is available only at the 4H close.
    reg4 = _regime(f4)
    reg1h = _map_asof(pd.DatetimeIndex(f4["_decision"]), reg4.to_numpy(),
                      pd.DatetimeIndex(f1["_decision"]))
    reg15 = _map_asof(pd.DatetimeIndex(f4["_decision"]), reg4.to_numpy(),
                      pd.DatetimeIndex(f15["_decision"]))
    reg5 = _map_asof(pd.DatetimeIndex(f4["_decision"]), reg4.to_numpy(),
                     pd.DatetimeIndex(f5["_decision"]))

    # 1H retest events require a pivot known before the retest candle opens.
    h1, l1 = _confirmed_pivots(f1)
    retest_side = np.zeros(len(f1), dtype=int)
    for i in range(len(f1)):
        if reg1h[i] == 1 and np.isfinite(h1[i]):
            if f1.low.iloc[i] <= h1[i] and f1.close.iloc[i] > h1[i] and f1.close.iloc[i] > f1.open.iloc[i]:
                retest_side[i] = 1
        elif reg1h[i] == -1 and np.isfinite(l1[i]):
            if f1.high.iloc[i] >= l1[i] and f1.close.iloc[i] < l1[i] and f1.close.iloc[i] < f1.open.iloc[i]:
                retest_side[i] = -1

    retest_events = [(pd.Timestamp(f1["_decision"].iloc[i]), int(retest_side[i]))
                     for i in range(len(f1)) if retest_side[i] != 0]
    # 15m sweep events only during the four completed 15m decisions after a retest.
    h15, l15 = _confirmed_pivots(f15)
    sweep_side = np.zeros(len(f15), dtype=int)
    sweep_level = np.full(len(f15), np.nan)
    sweep_extreme = np.full(len(f15), np.nan)
    active_retest = None
    event_cursor = 0
    for i, decision in enumerate(f15["_decision"]):
        while event_cursor < len(retest_events) and retest_events[event_cursor][0] < decision:
            active_retest = retest_events[event_cursor]
            event_cursor += 1
        if active_retest is None:
            continue
        event_time, side = active_retest
        if decision > event_time + pd.Timedelta(hours=1):
            active_retest = None
            continue
        if reg15[i] != side:
            active_retest = None  # the qualifying 4H regime ended; the event cannot revive
            continue
        if side == 1 and np.isfinite(l15[i]):
            level = l15[i]
            if f15.low.iloc[i] < level and f15.close.iloc[i] > level and f15.close.iloc[i] > f15.open.iloc[i]:
                sweep_side[i], sweep_level[i], sweep_extreme[i] = 1, level, f15.low.iloc[i]
                active_retest = None
        elif side == -1 and np.isfinite(h15[i]):
            level = h15[i]
            if f15.high.iloc[i] > level and f15.close.iloc[i] < level and f15.close.iloc[i] < f15.open.iloc[i]:
                sweep_side[i], sweep_level[i], sweep_extreme[i] = -1, level, f15.high.iloc[i]
                active_retest = None

    # 5m trigger uses only the three completed decisions after each 15m reclaim.
    atr5 = _atr(f5, 14)
    relvol = f5.vol_contracts / f5.vol_contracts.rolling(20).mean().shift(1)
    atr15 = _atr(f15, 14)
    del atr15  # calculated as a frozen diagnostic/readiness series; not used in v1 risk sizing.
    events = [(pd.Timestamp(f15["_decision"].iloc[i]), int(sweep_side[i]),
               float(f15.high.iloc[i]), float(f15.low.iloc[i]), float(sweep_extreme[i]))
              for i in range(len(f15)) if sweep_side[i] != 0]
    signals = np.zeros(len(f5), dtype=int)
    stops = np.full(len(f5), np.nan)
    sources = np.full(len(f5), np.datetime64("NaT"), dtype="datetime64[ns]")
    reclaim_high = np.full(len(f5), np.nan)
    reclaim_low = np.full(len(f5), np.nan)
    event_cursor = 0
    active = None
    for i, decision in enumerate(f5["_decision"]):
        while event_cursor < len(events) and events[event_cursor][0] < decision:
            active = events[event_cursor]
            event_cursor += 1
        if active is None:
            continue
        event_time, side, rhigh, rlow, extreme = active
        if decision > event_time + pd.Timedelta(minutes=15):
            active = None
            continue
        if reg5[i] != side or not np.isfinite(relvol.iloc[i]) or relvol.iloc[i] < 1.20:
            continue
        trigger = (f5.close.iloc[i] > rhigh) if side == 1 else (f5.close.iloc[i] < rlow)
        a5 = atr5.iloc[i]
        if trigger and np.isfinite(a5) and a5 > 0:
            signals[i] = side
            stops[i] = extreme - side * 0.25 * a5
            sources[i] = event_time.tz_localize(None).to_datetime64()
            reclaim_high[i], reclaim_low[i] = rhigh, rlow
            active = None  # one trigger per reclaim; consumed even if next open is invalid

    out = f5[["open", "high", "low", "close", "vol_contracts"]].copy()
    out["entry_signal"] = signals
    out["stop_price"] = stops
    out["setup_source_close"] = pd.to_datetime(sources, utc=True)
    out["relative_volume"] = relvol
    out["atr14"] = atr5
    out["reclaim_high"] = reclaim_high
    out["reclaim_low"] = reclaim_low
    out["decision_time"] = f5["_decision"]
    return out
