"""Causal signal construction for LSR-03 Liquidity Sweep Reclaim Trend Continuation v1.

All input indexes are UTC candle-open timestamps. A candle becomes observable only at
its close. The returned 5m signal is a close decision and is intended for next-open
execution by the dedicated LSR-03 portfolio simulator.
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
    out = np.zeros(len(target_decisions), dtype=source_values.dtype)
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


def build_signals(frames: dict[str, pd.DataFrame], *, audit_start=None, audit_end=None,
                  return_diagnostics: bool = False):

    """Build frozen LSR-03 close decisions from confirmed 4H/1H/15m/5m OHLCV.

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

    audit_start = pd.Timestamp(audit_start) if audit_start is not None else None
    audit_end = pd.Timestamp(audit_end) if audit_end is not None else None
    if audit_start is not None and audit_start.tz is None:
        audit_start = audit_start.tz_localize("UTC")
    if audit_end is not None and audit_end.tz is None:
        audit_end = audit_end.tz_localize("UTC")
    if audit_start is not None and audit_end is not None and audit_start >= audit_end:
        raise ValueError("audit_start must precede audit_end")

    def in_audit_window(timestamp):
        ts = pd.Timestamp(timestamp)
        return ((audit_start is None or ts >= audit_start)
                and (audit_end is None or ts < audit_end))

    diagnostics = {
        "4h_bull_regime_bars": 0, "4h_bear_regime_bars": 0,
        "1h_bull_regime_bars": 0, "1h_bear_regime_bars": 0,
        "1h_pivot_available_bars": 0, "1h_retest_events": 0,
        "15m_retest_window_bars": 0, "15m_regime_match_bars": 0,
        "15m_pivot_available_bars": 0, "15m_sweep_reclaim_events": 0,
        "5m_reclaim_event_checks": 0, "5m_relative_volume_pass_checks": 0,
        "5m_atr_ready_checks": 0, "5m_price_break_pass_checks": 0,
        "5m_entry_signals": 0,
    }

    # 4H regime is available only at the 4H close.
    ema50_4h = f4.close.ewm(span=50, adjust=False, min_periods=50).mean()
    ema200_4h = f4.close.ewm(span=200, adjust=False, min_periods=200).mean()
    reg4 = _regime(f4)
    for i, decision in enumerate(f4["_decision"]):
        if in_audit_window(decision):
            diagnostics["4h_bull_regime_bars"] += int(reg4.iloc[i] == 1)
            diagnostics["4h_bear_regime_bars"] += int(reg4.iloc[i] == -1)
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
        if in_audit_window(f1["_decision"].iloc[i]):
            diagnostics["1h_bull_regime_bars"] += int(reg1h[i] == 1)
            diagnostics["1h_bear_regime_bars"] += int(reg1h[i] == -1)
            diagnostics["1h_pivot_available_bars"] += int(
                (reg1h[i] == 1 and np.isfinite(h1[i]))
                or (reg1h[i] == -1 and np.isfinite(l1[i]))
            )
        if reg1h[i] == 1 and np.isfinite(h1[i]):
            if f1.low.iloc[i] <= h1[i] and f1.close.iloc[i] > h1[i] and f1.close.iloc[i] > f1.open.iloc[i]:
                retest_side[i] = 1
        elif reg1h[i] == -1 and np.isfinite(l1[i]):
            if f1.high.iloc[i] >= l1[i] and f1.close.iloc[i] < l1[i] and f1.close.iloc[i] < f1.open.iloc[i]:
                retest_side[i] = -1

    retest_events = [(pd.Timestamp(f1["_decision"].iloc[i]), int(retest_side[i]))
                     for i in range(len(f1)) if retest_side[i] != 0]
    diagnostics["1h_retest_events"] = sum(
        in_audit_window(event_time) for event_time, _ in retest_events
    )
    # LSR-03 uses the prior 8 completed 15m bars, excluding the current candle.
    prior_range_low = f15.low.rolling(8, min_periods=8).min().shift(1).to_numpy(float)
    prior_range_high = f15.high.rolling(8, min_periods=8).max().shift(1).to_numpy(float)
    sweep_side = np.zeros(len(f15), dtype=int)
    sweep_level = np.full(len(f15), np.nan)
    sweep_extreme = np.full(len(f15), np.nan)
    sweep_retest_source = np.full(len(f15), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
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
        if in_audit_window(decision):
            diagnostics["15m_retest_window_bars"] += 1
        if reg15[i] != side:
            active_retest = None
            continue
        if in_audit_window(decision):
            diagnostics["15m_regime_match_bars"] += 1
        candle_range = float(f15.high.iloc[i] - f15.low.iloc[i])
        if candle_range <= 0:
            continue
        if side == 1 and np.isfinite(prior_range_low[i]):
            level = prior_range_low[i]
            if in_audit_window(decision):
                diagnostics["15m_pivot_available_bars"] += 1
            close_location = (float(f15.close.iloc[i]) - float(f15.low.iloc[i])) / candle_range
            if f15.low.iloc[i] < level and f15.close.iloc[i] > level and close_location >= 0.60:
                sweep_side[i], sweep_level[i], sweep_extreme[i] = 1, level, f15.low.iloc[i]
                sweep_retest_source[i] = event_time.tz_localize(None).to_datetime64()
                if in_audit_window(decision):
                    diagnostics["15m_sweep_reclaim_events"] += 1
                active_retest = None
        elif side == -1 and np.isfinite(prior_range_high[i]):
            level = prior_range_high[i]
            if in_audit_window(decision):
                diagnostics["15m_pivot_available_bars"] += 1
            close_location = (float(f15.high.iloc[i]) - float(f15.close.iloc[i])) / candle_range
            if f15.high.iloc[i] > level and f15.close.iloc[i] < level and close_location >= 0.60:
                sweep_side[i], sweep_level[i], sweep_extreme[i] = -1, level, f15.high.iloc[i]
                sweep_retest_source[i] = event_time.tz_localize(None).to_datetime64()
                if in_audit_window(decision):
                    diagnostics["15m_sweep_reclaim_events"] += 1
                active_retest = None

    # 5m trigger uses only the three completed decisions after each 15m reclaim.
    atr1h = _atr(f1, 14)
    atr15 = _atr(f15, 14)
    atr5 = _atr(f5, 14)
    relvol = f5.vol_contracts / f5.vol_contracts.rolling(20).mean().shift(1)
    events = [(pd.Timestamp(f15["_decision"].iloc[i]), int(sweep_side[i]),
               float(f15.high.iloc[i]), float(f15.low.iloc[i]), float(sweep_extreme[i]),
               pd.Timestamp(sweep_retest_source[i]).tz_localize("UTC"))
              for i in range(len(f15)) if sweep_side[i] != 0]
    signals = np.zeros(len(f5), dtype=int)
    stops = np.full(len(f5), np.nan)
    sources = np.full(len(f5), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    retest_sources = np.full(len(f5), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    reclaim_high = np.full(len(f5), np.nan)
    reclaim_low = np.full(len(f5), np.nan)
    event_cursor = 0
    active_events = []
    for i, decision in enumerate(f5["_decision"]):
        while event_cursor < len(events) and events[event_cursor][0] < decision:
            active_events.append(events[event_cursor])
            event_cursor += 1
        # Multiple fresh reclaim events may have overlapping three-decision windows.
        active_events = [event for event in active_events
                         if decision <= event[0] + pd.Timedelta(minutes=15)
                         and reg5[i] == event[1]]
        if not active_events:
            continue
        if in_audit_window(decision):
            diagnostics["5m_reclaim_event_checks"] += len(active_events)
        if not np.isfinite(relvol.iloc[i]) or relvol.iloc[i] < 1.20:
            continue
        if in_audit_window(decision):
            diagnostics["5m_relative_volume_pass_checks"] += len(active_events)
        a5 = atr5.iloc[i]
        if not np.isfinite(a5) or a5 <= 0:
            continue
        if in_audit_window(decision):
            diagnostics["5m_atr_ready_checks"] += len(active_events)
        for event_index, event in enumerate(active_events):
            event_time, side, rhigh, rlow, extreme, retest_time = event
            trigger = (f5.close.iloc[i] > rhigh) if side == 1 else (f5.close.iloc[i] < rlow)
            if trigger:
                if in_audit_window(decision):
                    diagnostics["5m_price_break_pass_checks"] += 1
                signals[i] = side
                stops[i] = extreme - side * 0.25 * a5
                sources[i] = event_time.tz_localize(None).to_datetime64()
                retest_sources[i] = retest_time.tz_localize(None).to_datetime64()
                reclaim_high[i], reclaim_low[i] = rhigh, rlow
                active_events.pop(event_index)  # one trigger per reclaim
                break

    diagnostics["5m_entry_signals"] = int(sum(
        signals[i] != 0 and in_audit_window(f5["_decision"].iloc[i])
        for i in range(len(f5))
    ))

    out = f5[["open", "high", "low", "close", "vol_contracts"]].copy()
    out["entry_signal"] = signals
    out["stop_price"] = stops
    out["setup_source_close"] = pd.to_datetime(sources, utc=True)
    out["retest_source_close"] = pd.to_datetime(retest_sources, utc=True)
    out["relative_volume"] = relvol
    out["atr14"] = atr5
    out["ema50_4h"] = _map_asof(pd.DatetimeIndex(f4["_decision"]),
                                 np.nan_to_num(ema50_4h.to_numpy(float), nan=0.0),
                                 pd.DatetimeIndex(f5["_decision"]))
    out["ema200_4h"] = _map_asof(pd.DatetimeIndex(f4["_decision"]),
                                  np.nan_to_num(ema200_4h.to_numpy(float), nan=0.0),
                                  pd.DatetimeIndex(f5["_decision"]))
    out["regime_4h"] = reg5
    out["atr_1h"] = _map_asof(pd.DatetimeIndex(f1["_decision"]),
                              np.nan_to_num(atr1h.to_numpy(float), nan=0.0),
                              pd.DatetimeIndex(f5["_decision"]))
    out["atr_15m"] = _map_asof(pd.DatetimeIndex(f15["_decision"]),
                               np.nan_to_num(atr15.to_numpy(float), nan=0.0),
                               pd.DatetimeIndex(f5["_decision"]))
    out["reclaim_high"] = reclaim_high
    out["reclaim_low"] = reclaim_low
    out["decision_time"] = f5["_decision"]
    if return_diagnostics:
        return out, diagnostics
    return out


def simulate_portfolio(signals: pd.DataFrame, *, funding_rates: np.ndarray | None = None,
                       funding_coverage: float | None = None, initial_equity: float = 10000.0,
                       fee_per_side: float = 0.0005, slippage_per_side: float = 0.0002,
                       reward_r: float = 3.0) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Portfolio-aware 1x simulation with next-open entries and intrabar stop/target fills.

    The signal index is candle-open time; a signal on row i is filled at row i+1 open.
    Funding rates are per-boundary cashflows aligned to [first open, ..., final close].
    The function returns (trades, equity_curve, summary_inputs). It never invents funding.
    """
    required = {"open", "high", "low", "close", "entry_signal", "stop_price",
                "setup_source_close", "retest_source_close"}
    if required - set(signals.columns):
        raise ValueError(f"portfolio signals missing columns: {sorted(required - set(signals.columns))}")
    idx = signals.index
    _validate_frame(signals, "5m")
    n = len(signals)
    if n == 0:
        raise ValueError("cannot simulate an empty signal frame")
    if initial_equity <= 0 or fee_per_side < 0 or not 0 <= slippage_per_side < 1 or reward_r <= 0:
        raise ValueError("invalid portfolio or execution parameters")
    values = pd.to_numeric(signals.entry_signal, errors="coerce").to_numpy(float)
    if not np.isfinite(values).all() or not np.isin(values, (-1, 0, 1)).all():
        raise ValueError("entry_signal values must be exactly -1, 0, or 1")
    if funding_rates is None:
        rates = np.zeros(n + 1, dtype=float)
    else:
        rates = np.asarray(funding_rates, dtype=float)
        if len(rates) != n + 1 or not np.isfinite(rates).all():
            raise ValueError("funding_rates must be finite and align to all n+1 boundaries")
    op = signals.open.to_numpy(float)
    hi = signals.high.to_numpy(float)
    lo = signals.low.to_numpy(float)
    cl = signals.close.to_numpy(float)
    cash = float(initial_equity)
    position = None
    pending = None
    last_exit_time = None
    consumed = set()
    trades = []
    equity = np.empty(n + 1, dtype=float)
    held = np.zeros(n + 1, dtype=int)
    total_funding = 0.0

    def close_position(exit_px, exit_time, reason, bars_held):
        nonlocal cash, position, last_exit_time
        p = position
        qty = p["qty"]
        gross = qty * (exit_px - p["entry_price"])
        exit_notional = abs(qty * exit_px)
        exit_fee = fee_per_side * exit_notional
        cash += gross - exit_fee
        fees = p["entry_fee"] + exit_fee
        pnl = gross - fees + p["funding"]
        if cash <= 0:
            cash = 0.0
            pnl = -p["equity_at_entry"]  # shared engine's unlevered zero-equity floor
        trades.append({
            "entry_time": p["entry_time"].isoformat(), "exit_time": exit_time.isoformat(),
            "side": "long" if p["side"] > 0 else "short",
            "entry_price": p["entry_price"], "exit_price": exit_px,
            "notional": p["notional"], "contracts": abs(qty), "tier": None,
            "maintenance_margin_rate": None, "fees": fees, "funding": p["funding"],
            "pnl": pnl, "return": pnl / p["equity_at_entry"],
            "bars_held": bars_held, "exit_reason": reason,
        })
        last_exit_time = exit_time
        position = None

    for i in range(n):
        boundary = idx[i]
        # Settlement at this candle open is applied to any position carried into it.
        if position is not None and rates[i] != 0:
            payment = position["qty"] * op[i] * rates[i]
            cash -= payment
            position["funding"] -= payment
            total_funding += payment
        # Fill a signal from the prior candle at this candle's open.
        if position is None and pending is not None:
            side = pending["side"]
            entry = op[i] * (1 + slippage_per_side * side)
            stop = pending["stop"]
            valid = entry > stop if side > 0 else entry < stop
            if valid and cash > 0:
                equity_at_entry = cash
                notional = equity_at_entry
                qty = side * notional / entry
                entry_fee = fee_per_side * notional
                cash -= entry_fee
                risk = abs(entry - stop)
                position = {
                    "side": side, "qty": qty, "entry_price": entry, "stop": stop,
                    "target": entry + side * reward_r * risk,
                    "entry_time": boundary, "notional": notional,
                    "entry_fee": entry_fee, "equity_at_entry": equity_at_entry,
                    "funding": 0.0, "signal_time": pending["signal_time"],
                }
            pending = None

        equity[i] = cash + (position["qty"] * (op[i] - position["entry_price"]) if position else 0.0)
        held[i] = position["side"] if position else 0

        was_in_position_this_bar = position is not None
        if position is not None:
            side = position["side"]
            stop, target = position["stop"], position["target"]
            stop_hit = (op[i] <= stop or lo[i] <= stop) if side > 0 else (op[i] >= stop or hi[i] >= stop)
            target_hit = (op[i] >= target or hi[i] >= target) if side > 0 else (op[i] <= target or lo[i] <= target)
            if stop_hit or target_hit:
                if stop_hit:
                    gap = op[i] <= stop if side > 0 else op[i] >= stop
                    raw = op[i] if gap else stop
                    fill = raw * (1 - slippage_per_side * side)
                    reason = "stop_gap" if gap else "stop"
                else:
                    fill = target
                    reason = "target_gap" if (op[i] >= target if side > 0 else op[i] <= target) else "target"
                close_position(fill, boundary + pd.Timedelta(minutes=5), reason, i - idx.get_loc(position["entry_time"]) + 1)

        # Only a flat-at-start candle may queue a new setup. A signal is filled next row.
        if not was_in_position_this_bar and position is None and pending is None and i < n - 1:
            side = int(values[i])
            source = signals.setup_source_close.iloc[i]
            stop = signals.stop_price.iloc[i]
            if side and pd.notna(source) and np.isfinite(stop):
                source = pd.Timestamp(source)
                if source.tz is None or str(source.tz) != "UTC":
                    raise ValueError("setup_source_close must be timezone-aware UTC")
                retest_source = signals.retest_source_close.iloc[i]
                if pd.notna(retest_source):
                    retest_source = pd.Timestamp(retest_source)
                    if retest_source.tz is None or str(retest_source.tz) != "UTC":
                        raise ValueError("retest_source_close must be timezone-aware UTC")
                    if retest_source >= source:
                        raise ValueError("retest_source_close must precede setup_source_close")
                if source >= boundary + pd.Timedelta(minutes=5):
                    raise ValueError("setup_source_close must precede the 5m signal decision")
                if (pd.notna(retest_source)
                        and (last_exit_time is None or
                             (retest_source > last_exit_time and source > last_exit_time))
                        and source not in consumed):
                    pending = {"side": side, "stop": float(stop),
                               "signal_time": boundary + pd.Timedelta(minutes=5)}
                    consumed.add(source)

    # Final boundary: mark to the last close, apply a settlement there, then close at market.
    final_time = idx[-1] + pd.Timedelta(minutes=5)
    if position is not None and rates[n] != 0:
        payment = position["qty"] * cl[-1] * rates[n]
        cash -= payment
        position["funding"] -= payment
        total_funding += payment
    if position is not None:
        side = position["side"]
        fill = cl[-1] * (1 - slippage_per_side * side)
        close_position(fill, final_time, "end_of_data", n - idx.get_loc(position["entry_time"]))
    equity[n] = cash
    held[n] = 0

    trade_columns = ["entry_time", "exit_time", "side", "entry_price", "exit_price", "notional",
                     "contracts", "tier", "maintenance_margin_rate", "fees", "funding", "pnl",
                     "return", "bars_held", "exit_reason"]
    trade_frame = pd.DataFrame(trades, columns=trade_columns)
    equity_frame = pd.DataFrame({
        "timestamp": [x.isoformat() for x in list(idx) + [final_time]],
        "equity": equity, "position": held,
    })
    boundary_prices = np.append(op, cl[-1])
    return trade_frame, equity_frame, {
        "funding_coverage": funding_coverage,
        "total_funding": float(sum(t["funding"] for t in trades)) if trades else 0.0,
        "final_equity": float(equity[-1]),
        "boundary_prices": boundary_prices,
        "boundary_index": pd.DatetimeIndex(list(idx) + [final_time]),
        "held": held,
    }
