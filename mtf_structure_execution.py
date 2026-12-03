"""Conservative OHLC execution simulator for the frozen MTF structure-break strategy.

Signals are generated at completed 5m closes and filled at the following 5m open.
Stops/targets are then evaluated against that entry candle's OHLC. If both are
reachable in one candle, stop wins. No position overlap or setup reuse is allowed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


TRADE_COLUMNS = [
    "signal_time", "entry_time", "exit_time", "side", "signal_close",
    "entry_price", "stop_price", "target_price", "exit_price", "initial_risk",
    "gross_pnl_per_unit", "fees_per_unit", "net_pnl_per_unit",
    "bars_held", "exit_reason", "setup_source_close",
]


def simulate_execution(signals: pd.DataFrame, *, stop_atr: float = 2.0,
                       reward_r: float = 3.0, fee_per_side: float = 0.0005,
                       slippage_per_side: float = 0.0002) -> pd.DataFrame:
    """Simulate one-unit trades; returns a deterministic trade ledger.

    Fees are charged on entry and exit notional. Market entry/stop fills incur
    adverse slippage. A target is a resting limit and fills at its target price,
    including when the bar opens beyond it. Gaps through stops fill at the open.

    The input index is each 5m candle's decision/close time. Therefore the next
    candle's open (entry_time) is the prior signal_time; exit_time records the
    decision time of the 5m bar whose OHLC triggered the exit, not an inferred
    intrabar timestamp.
    """
    required = {"open", "high", "low", "close", "entry_signal", "atr14",
                "setup_source_close"}
    missing = required - set(signals.columns)
    if missing:
        raise ValueError(f"signals missing columns: {sorted(missing)}")
    if not isinstance(signals.index, pd.DatetimeIndex) or signals.index.tz is None:
        raise ValueError("signals index must be timezone-aware decision timestamps")
    if str(signals.index.tz) != "UTC" or signals.index.has_duplicates or not signals.index.is_monotonic_increasing:
        raise ValueError("signals index must be unique, increasing UTC timestamps")
    if len(signals.index) > 1 and not (
        signals.index.to_series().diff().dropna() == pd.Timedelta(minutes=5)
    ).all():
        raise ValueError("signals must contain continuous 5-minute bars")
    # Validate setup timestamps first so callers receive the most specific
    # causal-data error before any independent signal-value error.
    for source in signals["setup_source_close"].dropna():
        stamp = pd.Timestamp(source)
        if stamp.tz is None or str(stamp.tz) != "UTC":
            raise ValueError("setup_source_close values must be timezone-aware UTC timestamps")
    signal_values = pd.to_numeric(signals["entry_signal"], errors="coerce").to_numpy(float)
    if not np.isfinite(signal_values).all() or not np.isin(signal_values, (-1, 0, 1)).all():
        raise ValueError("entry_signal values must be exactly -1, 0, or 1")
    for ts, side, source in zip(signals.index, signal_values, signals["setup_source_close"]):
        if side != 0:
            if pd.isna(source):
                raise ValueError("non-zero entry signals require setup_source_close")
            if pd.Timestamp(source) >= ts:
                raise ValueError("setup_source_close must precede the 5m signal decision")
    if stop_atr <= 0 or reward_r <= 0 or fee_per_side < 0 or not 0 <= slippage_per_side < 1:
        raise ValueError("invalid execution cost or risk parameters")
    vals = signals[["open", "high", "low", "close"]].to_numpy(float)
    if not np.isfinite(vals).all() or (vals <= 0).any():
        raise ValueError("OHLC values must be finite and positive")
    if (signals.high < signals[["open", "low", "close"]].max(axis=1)).any():
        raise ValueError("invalid high prices")
    if (signals.low > signals[["open", "high", "close"]].min(axis=1)).any():
        raise ValueError("invalid low prices")

    trades = []
    position = None
    pending = None
    consumed_setups = set()
    last_exit_time = None

    for i, (ts, bar) in enumerate(signals.iterrows()):
        op, hi, lo, cl = (float(bar[k]) for k in ("open", "high", "low", "close"))

        # A prior completed signal is executed at this bar's open.
        if position is None and pending is not None:
            side = pending["side"]
            slip = slippage_per_side
            entry = op * (1 + slip * side)
            stop = pending["stop"]
            # Do not enter if the actual fill is already at/beyond the stop.
            valid = entry > stop if side > 0 else entry < stop
            if valid:
                risk = abs(entry - stop)
                target = entry + side * reward_r * risk
                position = {
                    **pending, "entry_time": ts - pd.Timedelta(minutes=5), "entry_price": entry,
                    "stop_price": stop, "target_price": target,
                    "initial_risk": risk, "bars_held": 0,
                }
            pending = None

        # Evaluate the full OHLC of this candle, including the entry candle.
        if position is not None:
            side = position["side"]
            stop = position["stop_price"]
            target = position["target_price"]
            stop_hit = (op <= stop or lo <= stop) if side > 0 else (op >= stop or hi >= stop)
            target_hit = (op >= target or hi >= target) if side > 0 else (op <= target or lo <= target)
            if stop_hit or target_hit:
                # Ambiguous same-candle touches resolve conservatively to stop.
                if stop_hit:
                    gap = op <= stop if side > 0 else op >= stop
                    raw_exit = op if gap else stop
                    exit_price = raw_exit * (1 - slippage_per_side * side)
                    reason = "stop_gap" if gap else "stop"
                else:
                    exit_price = target
                    reason = "target_gap" if (op >= target if side > 0 else op <= target) else "target"
                entry_price = position["entry_price"]
                gross = side * (exit_price - entry_price)
                fees = fee_per_side * (entry_price + exit_price)
                trades.append({
                    "signal_time": position["signal_time"],
                    "entry_time": position["entry_time"], "exit_time": ts,
                    "side": "long" if side > 0 else "short",
                    "signal_close": position["signal_close"],
                    "entry_price": entry_price, "stop_price": stop,
                    "target_price": target, "exit_price": exit_price,
                    "initial_risk": position["initial_risk"],
                    "gross_pnl_per_unit": gross, "fees_per_unit": fees,
                    "net_pnl_per_unit": gross - fees,
                    "bars_held": position["bars_held"] + 1,
                    "exit_reason": reason,
                    "setup_source_close": position["setup_source_close"],
                })
                position = None
                last_exit_time = ts
            else:
                position["bars_held"] += 1

        # Signals are close decisions; they cannot be entered until next row.
        # A setup is consumed as soon as it generates a trigger, even if the
        # following open makes the entry invalid.
        if position is None and pending is None and i < len(signals) - 1:
            side = int(bar["entry_signal"])
            source = bar["setup_source_close"]
            if side in (-1, 1) and pd.notna(source):
                key = pd.Timestamp(source)
                # After an exit, only a setup whose 15m close is strictly later
                # than the exit may trigger another trade. This prevents signals
                # from setups formed while the prior position was open (or on
                # the same ambiguous exit candle) from being queued.
                is_new_after_exit = last_exit_time is None or key > last_exit_time
                atr_value = float(bar["atr14"])
                if (is_new_after_exit and key not in consumed_setups
                        and np.isfinite(atr_value) and atr_value > 0):
                    stop = cl - side * stop_atr * atr_value
                    pending = {
                        "side": side, "signal_time": ts, "signal_close": cl,
                        "stop": stop, "setup_source_close": key,
                    }
                    consumed_setups.add(key)

    # No forced end-of-data liquidation: expose the remaining state separately
    # so it cannot be mistaken for a closed trade or silently disappear.
    result = pd.DataFrame(trades, columns=TRADE_COLUMNS)
    result.attrs["open_position"] = dict(position) if position is not None else None
    result.attrs["pending_entry"] = dict(pending) if pending is not None else None
    return result
