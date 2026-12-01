"""OKX candle fetcher: parsing, pagination, gap detection, file layout. The HTTP call itself is not tested
(no network in CI); pagination is exercised against an in-memory pager that follows OKX's `after` semantics
(returns the newest rows strictly older than `after`)."""
import gzip
import pandas as pd
import pytest
from helpers import cfg as mkcfg
import okx_fetch as okx
import strategy_engine as eng

T0 = 1767225600000          # 2026-01-01T00:00:00Z
BAR = 900_000               # 15m


def row(ts, o="1", c="1.5", conf="1"):
    return [str(ts), o, "2", "0.5", c, "10", "0.1", "15", conf]


def make_pager(timestamps, page=3, calls=None, dup_boundary=False):
    series = sorted(timestamps)

    def pager(after):
        if calls is not None:
            calls.append(after)
        older = [t for t in series if t < after][-page:]
        rows = [row(t) for t in reversed(older)]
        if dup_boundary and rows:
            rows.append(rows[-1])                   # a repeated row at the page edge
        return rows
    return pager


def test_parse_candles_orders_ascending_and_maps_okx_fields():
    """OKX returns [ts,o,h,l,c,vol,volCcy,volCcyQuote,confirm] newest first."""
    df = okx.parse_candles([row(T0 + BAR, "2", "2.5"), row(T0)])
    assert list(df.columns) == ["ts_ms", "timestamp_utc", "open", "high", "low", "close", "vol_contracts",
                                "vol_base", "vol_quote", "confirm"]
    assert df["ts_ms"].tolist() == [T0, T0 + BAR]
    assert df["timestamp_utc"].tolist() == ["2026-01-01T00:00:00Z", "2026-01-01T00:15:00Z"]
    assert df.loc[1, "open"] == 2 and df.loc[1, "close"] == 2.5
    assert (df.loc[0, "vol_contracts"], df.loc[0, "vol_base"], df.loc[0, "vol_quote"]) == (10, 0.1, 15)
    assert df["confirm"].tolist() == [1, 1]


def test_fetch_range_pages_backwards_and_returns_exactly_the_window():
    calls = []
    ts = [T0 + i * BAR for i in range(20)]
    df = okx.fetch_range(make_pager(ts, page=3, calls=calls), T0, T0 + 12 * BAR, BAR)
    assert df["ts_ms"].tolist() == ts[:12]
    assert calls[0] == T0 + 12 * BAR and len(calls) <= 5


def test_fetch_range_tolerates_repeated_rows_between_pages():
    ts = [T0 + i * BAR for i in range(12)]
    df = okx.fetch_range(make_pager(ts, page=4, dup_boundary=True), T0, T0 + 12 * BAR, BAR)
    assert df["ts_ms"].tolist() == ts and not df["ts_ms"].duplicated().any()


def test_fetch_range_raises_on_a_missing_candle():
    ts = [T0 + i * BAR for i in range(12) if i != 5]
    with pytest.raises(okx.DataGapError, match="gap"):
        okx.fetch_range(make_pager(ts), T0, T0 + 12 * BAR, BAR)


def test_fetch_range_raises_when_the_tail_is_missing():
    ts = [T0 + i * BAR for i in range(10)]            # window wants 12
    with pytest.raises(okx.DataGapError, match="gap"):
        okx.fetch_range(make_pager(ts), T0, T0 + 12 * BAR, BAR)


def test_fetch_range_raises_when_history_starts_after_the_requested_start():
    ts = [T0 + i * BAR for i in range(2, 12)]
    with pytest.raises(ValueError, match="starts after"):
        okx.fetch_range(make_pager(ts), T0, T0 + 12 * BAR, BAR)


def test_written_files_load_with_the_engine(tmp_path):
    """Files must be named and shaped so strategy_engine.load_data finds and reads them."""
    h = 3_600_000
    l = okx.fetch_range(make_pager([T0 + i * BAR for i in range(8)]), T0, T0 + 8 * BAR, BAR)
    hr = okx.fetch_range(make_pager([T0 + i * h for i in range(2)], page=5), T0, T0 + 2 * h, h)
    p1 = okx.write_candles(l, tmp_path, "BTC-USDT-SWAP", "15m", "2026")
    okx.write_candles(hr, tmp_path, "BTC-USDT-SWAP", "1H", "2026")
    assert p1.name == "BTC-USDT-SWAP_15m_2026.csv.gz"
    with gzip.open(p1, "rt") as f:
        assert f.readline().strip() == "ts_ms,timestamp_utc,open,high,low,close,vol_contracts,vol_base,vol_quote,confirm"
    c = eng.validate_config(mkcfg(data={"start": "2026-01-01T00:00:00Z", "end": "2026-01-02T00:00:00Z"}))
    df, htf = eng.load_data(c, data_dir=tmp_path)
    assert len(df) == 8 and len(htf) == 2


def test_cli_defaults_and_utc_day_boundaries():
    a = okx.parse_args(["--start", "2025-01-01", "--end", "2026-01-01"])
    assert (a.start_ms, a.end_ms) == (1735689600000, 1767225600000)
    assert a.bars == ["5m", "15m", "1H"] and a.inst == "BTC-USDT-SWAP" and a.out == "data_oot"
    assert pd.Timestamp(a.end_ms, unit="ms", tz="UTC") == pd.Timestamp("2026-01-01", tz="UTC")


def test_fetch_range_drops_a_candle_at_the_exclusive_end_even_if_the_pager_returns_it():
    """Break caught: an off-by-one pager (inclusive `after`) leaking the candle at `end` into the file."""
    ts = [T0 + i * BAR for i in range(13)]            # includes the candle at the end bound

    def inclusive_pager(after):
        return [row(t) for t in reversed([t for t in ts if t <= after][-3:])]
    df = okx.fetch_range(inclusive_pager, T0, T0 + 12 * BAR, BAR)
    assert df["ts_ms"].tolist() == ts[:12]


def test_fetch_range_fails_instead_of_looping_when_the_pager_never_moves_back():
    """Break caught: an API that keeps returning the same page would hang the download forever."""
    stuck = [row(T0 + 10 * BAR), row(T0 + 9 * BAR)]
    with pytest.raises(ValueError, match="move backwards"):
        okx.fetch_range(lambda after: stuck, T0, T0 + 12 * BAR, BAR)
