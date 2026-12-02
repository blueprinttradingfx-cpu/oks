#!/usr/bin/env python3
"""Audit cached OKX 15m base/quote volume fields before VWAP research.

Reads the same per-instrument data directories as tools/fresh_baseline.py.
This is a data-integrity audit only; it does not calculate or backtest a strategy.
"""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "BTC-USDT-SWAP": "data",
    "ETH-USDT-SWAP": "data_eth",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}
REQUIRED = {"open", "high", "low", "close", "vol_base", "vol_quote"}


def audit(instrument: str, folder: str) -> list[str]:
    errors: list[str] = []
    files = sorted((ROOT / folder).glob(f"{instrument}_15m_*.csv.gz"))
    if not files:
        return [f"{instrument}: no 15m cache files found in {folder}"]

    frames = []
    missing_by_file = []
    for path in files:
        try:
            frame = pd.read_csv(path, compression="gzip")
        except Exception as exc:
            errors.append(f"{path.name}: read failed: {type(exc).__name__}: {exc}")
            continue
        missing = sorted(REQUIRED - set(frame.columns))
        if missing:
            missing_by_file.append(f"{path.name}: missing {', '.join(missing)}")
            continue
        time_col = "timestamp_utc" if "timestamp_utc" in frame.columns else "timestamp"
        if time_col not in frame.columns:
            errors.append(f"{path.name}: missing timestamp_utc/timestamp")
            continue
        try:
            frame["_ts"] = pd.to_datetime(frame[time_col], utc=True, errors="raise")
        except Exception as exc:
            errors.append(f"{path.name}: timestamp parse failed: {exc}")
            continue
        if "confirm" in frame.columns:
            frame = frame.loc[frame["confirm"] == 1].copy()
        frame["_file"] = path.name
        frames.append(frame)

    errors.extend(missing_by_file)
    if not frames:
        return errors or [f"{instrument}: no readable cache rows"]

    data = pd.concat(frames, ignore_index=True).sort_values("_ts")
    duplicate_count = int(data["_ts"].duplicated().sum())
    if duplicate_count:
        errors.append(f"{instrument}: {duplicate_count} duplicate confirmed timestamps across files")

    ts = pd.DatetimeIndex(data["_ts"])
    misaligned = int(((ts.minute % 15 != 0) | (ts.second != 0) | (ts.microsecond != 0)).sum())
    if misaligned:
        errors.append(f"{instrument}: {misaligned} timestamps are not 15-minute UTC boundaries")

    base = pd.to_numeric(data["vol_base"], errors="coerce").to_numpy(dtype=float)
    quote = pd.to_numeric(data["vol_quote"], errors="coerce").to_numpy(dtype=float)
    invalid = (~np.isfinite(base)) | (~np.isfinite(quote)) | (base < 0) | (quote < 0)
    if invalid.any():
        errors.append(f"{instrument}: {int(invalid.sum())} rows have non-finite or negative base/quote volume")

    pair_mismatch = ((base == 0) != (quote == 0)) & ~invalid
    if pair_mismatch.any():
        errors.append(f"{instrument}: {int(pair_mismatch.sum())} rows have zero base volume paired with non-zero quote turnover (or vice versa)")

    valid = (~invalid) & (base > 0) & (quote > 0)
    if valid.any():
        low = pd.to_numeric(data["low"], errors="coerce").to_numpy(dtype=float)
        high = pd.to_numeric(data["high"], errors="coerce").to_numpy(dtype=float)
        implied = np.zeros(len(data), dtype=float)
        implied[valid] = quote[valid] / base[valid]
        tolerance = np.maximum(np.maximum(np.abs(low), np.abs(high)) * 1e-8, 1e-12)
        outside = valid & ((implied < low - tolerance) | (implied > high + tolerance))
        if outside.any():
            errors.append(f"{instrument}: {int(outside.sum())} candle quote/base ratios fall outside candle low/high")

    gaps = int((ts.to_series().diff().dropna() != pd.Timedelta(minutes=15)).sum())
    print(
        f"{instrument}: files={len(files)} rows={len(data)} "
        f"from={ts.min().isoformat()} to={ts.max().isoformat()} "
        f"duplicates={duplicate_count} misaligned={misaligned} gaps={gaps} "
        f"zero_volume_bars={int(((base == 0) & (quote == 0)).sum())}"
    )
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
    return errors


def main() -> int:
    errors = []
    for instrument, folder in ASSETS.items():
        errors.extend(audit(instrument, folder))
    if errors:
        print(f"VWAP cache audit FAILED: {len(errors)} issue(s)", file=sys.stderr)
        return 1
    print("VWAP cache audit PASSED: all five 15m caches have valid UTC and base/quote volume fields.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
