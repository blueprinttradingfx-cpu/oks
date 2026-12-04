#!/usr/bin/env python3
"""Download OKX perpetual-swap candles into the package's CSV layout (gzip, same columns as data/).

    python okx_fetch.py --start 2025-01-01 --end 2026-01-01 --out data_oot

Writes <out>/<inst>_<bar>_<tag>.csv.gz for each bar (default 5m, 15m, 1H). Native 4H candles
are also supported when requested explicitly. Uses OKX's public
/api/v5/market/history-candles endpoint (no key needed). Every file is checked for gaps before it is written.
Funding history is NOT fetched: OKX only serves roughly the last three months of it.

The HTTP layer (``okx_pager``) needs network access to www.okx.com and is not covered by the tests; parsing,
pagination, gap detection and file layout are.
"""
import argparse
import json
import http.client
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

BAR_MS = {"5m": 300_000, "15m": 900_000, "1H": 3_600_000, "4H": 14_400_000}
COLUMNS = ["ts_ms", "timestamp_utc", "open", "high", "low", "close", "vol_contracts", "vol_base", "vol_quote",
           "confirm"]


class DataGapError(ValueError):
    """The downloaded series has missing candles."""


def parse_candles(rows):
    """OKX rows [ts,o,h,l,c,vol,volCcy,volCcyQuote,confirm] (newest first) -> DataFrame, oldest first."""
    df = pd.DataFrame([[int(r[0])] + [float(x) for x in r[1:8]] + [int(r[8])] for r in rows],
                      columns=["ts_ms", "open", "high", "low", "close", "vol_contracts", "vol_base", "vol_quote",
                               "confirm"])
    df = df.sort_values("ts_ms").reset_index(drop=True)
    df.insert(1, "timestamp_utc", pd.to_datetime(df["ts_ms"], unit="ms", utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return df[COLUMNS]


def fetch_range(pager, start_ms, end_ms, bar_ms):
    """Candles with start_ms <= ts < end_ms. ``pager(after)`` returns raw rows strictly older than ``after``."""
    got, after = {}, end_ms
    while True:
        rows = pager(after)
        if not rows:
            break
        for r in rows:
            got[int(r[0])] = r
        oldest = min(int(r[0]) for r in rows)
        if oldest <= start_ms:
            break
        if oldest >= after:
            raise ValueError("pager did not move backwards (would loop forever)")
        after = oldest
    if not got:
        raise ValueError("no candles returned")
    df = parse_candles(list(got.values()))
    df = df[(df["ts_ms"] >= start_ms) & (df["ts_ms"] < end_ms)].reset_index(drop=True)
    if df.empty or df["ts_ms"].iloc[0] > start_ms:
        first = pd.Timestamp(int(df["ts_ms"].iloc[0]), unit="ms", tz="UTC") if len(df) else "n/a"
        raise ValueError(f"history starts after the requested start (first candle {first})")
    expected = (end_ms - start_ms) // bar_ms
    steps = df["ts_ms"].diff().dropna()
    if (steps != bar_ms).any() or len(df) != expected:
        missing = expected - len(df)
        raise DataGapError(f"gap in downloaded candles: {len(df)} rows, expected {expected} ({missing} missing)")
    return df


def write_candles(df, out_dir, inst, bar, tag):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{inst}_{bar}_{tag}.csv.gz"
    df.to_csv(path, index=False, compression="gzip", lineterminator="\r\n")
    return path


def okx_pager(inst, bar, base="https://www.okx.com", pause=0.25, retries=8):
    """Real network pager (untested offline). Rate limit is 20 requests / 2 s for this endpoint."""
    def page(after):
        url = f"{base}/api/v5/market/history-candles?instId={inst}&bar={bar}&after={after}&limit=100"
        for attempt in range(retries):
            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (compatible; BTC-USDT-Strategy-Lab/2.12)",
                        "Accept": "application/json",
                    },
                )
                with urllib.request.urlopen(request, timeout=20) as resp:
                    payload = json.loads(resp.read())
                if payload.get("code") != "0":
                    raise RuntimeError(f"OKX error {payload.get('code')}: {payload.get('msg')}")
                time.sleep(pause)
                return payload["data"]
            except (urllib.error.URLError, TimeoutError, http.client.RemoteDisconnected, ConnectionResetError) as e:
                if attempt == retries - 1:
                    raise RuntimeError(f"cannot reach {base}: {e}") from e
                time.sleep(1.5 * (attempt + 1))
    return page


def _day_ms(text):
    return int(pd.Timestamp(text, tz="UTC").timestamp() * 1000)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Download OKX swap candles in the package CSV layout")
    p.add_argument("--inst", default="BTC-USDT-SWAP")
    p.add_argument("--bars", nargs="+", default=["5m", "15m", "1H"], choices=sorted(BAR_MS))
    p.add_argument("--start", required=True, help="UTC date, inclusive (e.g. 2025-01-01)")
    p.add_argument("--end", required=True, help="UTC date, exclusive (e.g. 2026-01-01)")
    p.add_argument("--out", default="data_oot")
    p.add_argument("--tag", default=None, help="file tag (default: year of --start)")
    p.add_argument("--base-url", default="https://www.okx.com")
    a = p.parse_args(argv)
    a.start_ms, a.end_ms = _day_ms(a.start), _day_ms(a.end)
    a.tag = a.tag or str(pd.Timestamp(a.start).year)
    if a.start_ms >= a.end_ms:
        p.error("--start must be before --end")
    return a


def main(argv=None):
    a = parse_args(argv)
    for bar in a.bars:
        df = fetch_range(okx_pager(a.inst, bar, a.base_url), a.start_ms, a.end_ms, BAR_MS[bar])
        path = write_candles(df, a.out, a.inst, bar, a.tag)
        print(f"{bar:>3s}: {len(df):6d} candles  {df['timestamp_utc'].iloc[0]} -> {df['timestamp_utc'].iloc[-1]}  {path}")


if __name__ == "__main__":
    sys.exit(main())
