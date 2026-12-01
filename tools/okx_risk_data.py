#!/usr/bin/env python3
"""Fetch OKX mark-price candles or settled funding history into immutable local CSV caches.

Examples:
  python tools/okx_risk_data.py --kind mark --inst BTC-USDT-SWAP --bar 15m --start 2026-01-01 --end 2026-12-01 --out data
  python tools/okx_risk_data.py --kind funding --inst BTC-USDT-SWAP --start 2026-09-01 --end 2026-12-01 --out data

OKX documents historical mark-price candles as available from recent years. Its funding-rate-history
REST endpoint is limited to the latest three months. A funding request whose start is outside available
history fails explicitly; this tool never fills missing funding settlements with zero.
"""
import argparse
import gzip
import json
import math
import time
import http.client
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

BAR_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
          "1H": 3_600_000, "2H": 7_200_000, "4H": 14_400_000}
MARK_COLUMNS = ["ts_ms", "timestamp_utc", "open", "high", "low", "close", "confirm"]
FUNDING_COLUMNS = ["funding_time_utc", "funding_rate", "realized_rate", "formula_type", "method"]
MAX_FUNDING_INTERVAL_MS = 8 * 60 * 60 * 1000


class DataGapError(ValueError):
    """Requested mark-price candle history is incomplete."""


def _utc_ms(value):
    t = pd.Timestamp(value)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return int(t.value // 1_000_000)


def parse_mark_candles(rows):
    """Parse OKX mark candle rows [ts, open, high, low, close, confirm]."""
    if not rows:
        raise ValueError("empty mark-price candle page")
    parsed = []
    for row in rows:
        if len(row) < 6:
            raise ValueError(f"malformed mark-price candle row: {row!r}")
        ts = int(row[0])
        prices = [float(v) for v in row[1:5]]
        confirm = int(row[5])
        if ts < 0 or any(not math.isfinite(v) or v <= 0 for v in prices):
            raise ValueError(f"invalid mark-price candle values: {row!r}")
        if prices[1] < max(prices[0], prices[2], prices[3]) or prices[2] > min(prices[0], prices[1], prices[3]):
            raise ValueError(f"inconsistent OHLC mark-price candle: {row!r}")
        if confirm not in (0, 1):
            raise ValueError(f"invalid candle confirmation flag: {confirm}")
        parsed.append([ts, *prices, confirm])
    df = pd.DataFrame(parsed, columns=["ts_ms", "open", "high", "low", "close", "confirm"])
    if df.duplicated("ts_ms", keep=False).any():
        for ts, group in df.groupby("ts_ms"):
            if len(group.drop(columns="ts_ms").drop_duplicates()) > 1:
                raise ValueError(f"conflicting duplicate mark candle at {ts}")
    df = df.sort_values("ts_ms").drop_duplicates("ts_ms", keep="last").reset_index(drop=True)
    df.insert(1, "timestamp_utc", pd.to_datetime(df["ts_ms"], unit="ms", utc=True)
              .dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return df[MARK_COLUMNS]


def fetch_mark_range(pager, start_ms, end_ms, bar_ms):
    """Fetch exact [start_ms, end_ms) mark-candle coverage; discard unconfirmed candles."""
    if start_ms >= end_ms or (end_ms - start_ms) % bar_ms:
        raise ValueError("mark-price range must be positive and aligned to whole bars")
    got, after = {}, end_ms
    while True:
        rows = pager(after)
        if not rows:
            break
        for row in rows:
            ts = int(row[0])
            if ts in got and got[ts] != row:
                raise ValueError(f"conflicting duplicate mark candle at {ts}")
            got[ts] = row
        oldest = min(int(row[0]) for row in rows)
        if oldest <= start_ms:
            break
        if oldest >= after:
            raise ValueError("mark-price pager did not move backwards")
        after = oldest
    df = parse_mark_candles(list(got.values())) if got else pd.DataFrame(columns=MARK_COLUMNS)
    df = df[(df["ts_ms"] >= start_ms) & (df["ts_ms"] < end_ms) & (df["confirm"] == 1)].reset_index(drop=True)
    expected = (end_ms - start_ms) // bar_ms
    if df.empty or int(df["ts_ms"].iloc[0]) != start_ms:
        raise DataGapError("mark-price history does not cover the requested start")
    steps = df["ts_ms"].diff().dropna()
    if len(df) != expected or (steps != bar_ms).any() or int(df["ts_ms"].iloc[-1]) != end_ms - bar_ms:
        raise DataGapError(f"incomplete mark-price candles: got {len(df)}, expected {expected}")
    return df


def parse_funding(rows):
    """Parse settled OKX funding records; retain both estimated and realised rates."""
    if not rows:
        raise ValueError("empty funding page")
    parsed = []
    for row in rows:
        if "fundingTime" not in row or "fundingRate" not in row or "realizedRate" not in row:
            raise ValueError(f"funding record must include fundingTime, fundingRate and realizedRate: {row!r}")
        rate = float(row["fundingRate"])
        realised = float(row["realizedRate"])
        ts = int(row["fundingTime"])
        if ts < 0 or not math.isfinite(rate) or not math.isfinite(realised):
            raise ValueError(f"invalid funding record: {row!r}")
        parsed.append([ts, rate, realised, row.get("formulaType", ""), row.get("method", "")])
    df = pd.DataFrame(parsed, columns=["ts_ms", "funding_rate", "realized_rate", "formula_type", "method"])
    if df.duplicated("ts_ms", keep=False).any():
        for ts, group in df.groupby("ts_ms"):
            if len(group.drop(columns="ts_ms").drop_duplicates()) > 1:
                raise ValueError(f"conflicting duplicate funding record at {ts}")
    df = df.sort_values("ts_ms").drop_duplicates("ts_ms", keep="last").reset_index(drop=True)
    df.insert(0, "funding_time_utc", pd.to_datetime(df.pop("ts_ms"), unit="ms", utc=True)
              .dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return df[FUNDING_COLUMNS]


def fetch_funding_range(pager, start_ms, end_ms):
    """Fetch settled funding records from start through the end boundary; never synthesize missing rows."""
    if start_ms >= end_ms:
        raise ValueError("funding start must be before end")
    got, after = {}, end_ms + 1
    while True:
        rows = pager(after)
        if not rows:
            break
        for row in rows:
            ts = int(row["fundingTime"])
            if start_ms <= ts <= end_ms:
                if ts in got and got[ts] != row:
                    raise ValueError(f"conflicting duplicate funding record at {ts}")
                got[ts] = row
        oldest = min(int(row["fundingTime"]) for row in rows)
        if oldest <= start_ms:
            break
        if oldest >= after:
            raise ValueError("funding pager did not move backwards")
        after = oldest
    if not got:
        raise DataGapError("no funding history returned; OKX public funding history is limited to about three months")
    df = parse_funding(list(got.values()))
    first = _utc_ms(df["funding_time_utc"].iloc[0])
    last = _utc_ms(df["funding_time_utc"].iloc[-1])
    funding_ms = [_utc_ms(value) for value in df["funding_time_utc"]]
    if len(funding_ms) > 1 and any(b - a > MAX_FUNDING_INTERVAL_MS for a, b in zip(funding_ms, funding_ms[1:])):
        raise DataGapError("funding history contains a gap longer than OKX's maximum eight-hour settlement interval")
    if first > start_ms + MAX_FUNDING_INTERVAL_MS:
        raise DataGapError(
            f"funding history starts at {df['funding_time_utc'].iloc[0]}, more than one maximum settlement "
            "interval after requested start; OKX public funding history is limited to about three months"
        )
    if last < end_ms - MAX_FUNDING_INTERVAL_MS:
        raise DataGapError(
            f"funding history ends at {df['funding_time_utc'].iloc[-1]}, more than one maximum settlement "
            "interval before requested end"
        )
    return df


def mark_pager(inst, bar, base="https://www.okx.com", pause=0.25, retries=8):
    def page(after):
        query = urllib.parse.urlencode({"instId": inst, "bar": bar, "after": after, "limit": 100})
        return _get_json(f"{base}/api/v5/market/history-mark-price-candles?{query}", pause, retries)["data"]
    return page


def funding_pager(inst, base="https://www.okx.com", pause=0.25, retries=8):
    def page(after):
        query = urllib.parse.urlencode({"instId": inst, "after": after, "limit": 400})
        return _get_json(f"{base}/api/v5/public/funding-rate-history?{query}", pause, retries)["data"]
    return page


def _get_json(url, pause, retries):
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "OKX-Strategy-Lab/3.0",
                                                            "Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read())
            if payload.get("code") != "0":
                raise RuntimeError(f"OKX error {payload.get('code')}: {payload.get('msg')}")
            time.sleep(pause)
            return payload
        except (urllib.error.URLError, TimeoutError, http.client.RemoteDisconnected, ConnectionResetError) as exc:
            if attempt == retries - 1:
                raise RuntimeError(f"OKX public data request failed: {exc}") from exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("unreachable retry state")


def write_cache(df, out_dir, inst, kind, tag, bar=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    suffix = f"_{bar}" if kind == "mark" else ""
    path = out / f"{inst}_{kind}{suffix}_{tag}.csv.gz"
    df.to_csv(path, index=False, compression="gzip", lineterminator="\n")
    return path


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kind", choices=["mark", "funding"], required=True)
    p.add_argument("--inst", default="BTC-USDT-SWAP")
    p.add_argument("--bar", choices=sorted(BAR_MS), default="15m")
    p.add_argument("--start", required=True, help="UTC inclusive date/time")
    p.add_argument("--end", required=True, help="UTC end boundary; mark candles are exclusive, funding at this exact boundary is included")
    p.add_argument("--out", default="data")
    p.add_argument("--tag", default=None)
    p.add_argument("--base-url", default="https://www.okx.com")
    a = p.parse_args(argv)
    a.start_ms, a.end_ms = _utc_ms(a.start), _utc_ms(a.end)
    a.tag = a.tag or pd.Timestamp(a.start).year.__str__()
    if a.start_ms >= a.end_ms:
        p.error("--start must be before --end")
    if a.kind == "mark" and (a.end_ms - a.start_ms) % BAR_MS[a.bar]:
        p.error("mark-price range must align to whole bars")
    return a


def main(argv=None):
    a = parse_args(argv)
    if a.kind == "mark":
        df = fetch_mark_range(mark_pager(a.inst, a.bar, a.base_url), a.start_ms, a.end_ms, BAR_MS[a.bar])
    else:
        df = fetch_funding_range(funding_pager(a.inst, a.base_url), a.start_ms, a.end_ms)
    path = write_cache(df, a.out, a.inst, a.kind, a.tag, a.bar)
    print(f"{a.kind}: {len(df)} rows -> {path}")
    print(f"coverage: {df.iloc[0, 1] if a.kind == 'mark' else df.iloc[0, 0]} -> "
          f"{df.iloc[-1, 1] if a.kind == 'mark' else df.iloc[-1, 0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
