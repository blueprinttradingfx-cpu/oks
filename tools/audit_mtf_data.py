#!/usr/bin/env python3
"""Audit 5m/15m/1H OHLC caches for the frozen MTF structure-break candidate.

This is a read-only data-integrity gate. It does not calculate signals or backtest.
It audits the complete confirmed cache in each requested asset directory; it does not
claim that funding coverage is complete.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from strategy_engine import DataError, TF_MINUTES, _candle_files, _read_candles  # noqa: E402

ASSETS = {
    "BTC-USDT-SWAP": "data",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}
TIMEFRAMES = ("5m", "15m", "1H")
OHLC = ("open", "high", "low", "close")


def audit_series(instrument: str, folder: str, timeframe: str, data_dir: Path) -> tuple[list[str], pd.DatetimeIndex | None]:
    errors: list[str] = []
    minutes = TF_MINUTES[timeframe]
    try:
        files = _candle_files(data_dir / folder, instrument, timeframe)
        frame = _read_candles(files, minutes)
    except (DataError, OSError, ValueError) as exc:
        return [f"{instrument} {timeframe}: load failed: {exc}"], None

    missing = sorted(set(OHLC) - set(frame.columns))
    if missing:
        return [f"{instrument} {timeframe}: missing OHLC columns {missing}"], None
    values = frame[list(OHLC)].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    finite = np.isfinite(values).all(axis=1)
    positive = (values > 0).all(axis=1)
    bad_high = values[:, 1] < np.max(values[:, [0, 2, 3]], axis=1)
    bad_low = values[:, 2] > np.min(values[:, [0, 1, 3]], axis=1)
    bad = ~(finite & positive) | bad_high | bad_low
    if bad.any():
        errors.append(f"{instrument} {timeframe}: {int(bad.sum())} invalid/non-positive/inconsistent OHLC rows")

    idx = pd.DatetimeIndex(frame.index)
    boundary_ms = minutes * 60_000
    misaligned = int((idx.asi8 // 1_000_000 % boundary_ms != 0).sum())
    if misaligned:
        errors.append(f"{instrument} {timeframe}: {misaligned} timestamps off UTC epoch boundaries")
    gaps = idx.to_series().diff().dropna()
    gap_count = int((gaps != pd.Timedelta(minutes=minutes)).sum())
    if gap_count:
        errors.append(f"{instrument} {timeframe}: {gap_count} missing/irregular interval(s)")
    if "confirm" in frame.columns and not (frame["confirm"] == 1).all():
        errors.append(f"{instrument} {timeframe}: unconfirmed candles remain after loader filtering")

    print(
        f"{instrument} {timeframe}: rows={len(frame)} "
        f"first={idx.min().isoformat()} last={idx.max().isoformat()} "
        f"gaps={gap_count} misaligned={misaligned} bad_ohlc={int(bad.sum())}"
    )
    return errors, idx


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT)
    parser.add_argument("--assets", nargs="+", choices=sorted(ASSETS), default=list(ASSETS))
    args = parser.parse_args()

    errors: list[str] = []
    for instrument in args.assets:
        folder = ASSETS[instrument]
        indices: dict[str, pd.DatetimeIndex] = {}
        for timeframe in TIMEFRAMES:
            found, idx = audit_series(instrument, folder, timeframe, args.data_root)
            errors.extend(found)
            if idx is not None:
                indices[timeframe] = idx

        if len(indices) == len(TIMEFRAMES):
            # Every lower-timeframe candle must have exactly one corresponding
            # higher-timeframe interval; the HTF bar itself is only usable after close.
            for lower, higher in (("5m", "15m"), ("15m", "1H")):
                lo, hi = indices[lower], indices[higher]
                lo_end = lo + pd.Timedelta(minutes=TF_MINUTES[lower])
                hi_end = hi + pd.Timedelta(minutes=TF_MINUTES[higher])
                if lo_end.min() < hi_end.min() or lo_end.max() > hi_end.max():
                    errors.append(
                        f"{instrument}: {lower}/{higher} coverage does not fully nest; "
                        "check the shared scored interval and warm-up"
                    )

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"MTF data audit FAILED: {len(errors)} issue(s)", file=sys.stderr)
        return 1
    print("MTF data audit PASSED for the selected four-asset cache set.")
    print("This confirms cache integrity only; causal alignment, funding completeness and strategy validity remain separate gates.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
