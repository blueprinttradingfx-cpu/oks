import gzip

import pandas as pd
import pytest

import tools.okx_risk_data as risk


T0 = 1767225600000  # 2026-01-01T00:00:00Z
BAR = 900_000


def mark_row(ts, o="100", h="102", l="99", c="101", confirm="1"):
    return [str(ts), o, h, l, c, confirm]


def mark_pager(timestamps, page_size=3, calls=None, unconfirmed=()):
    def page(after):
        if calls is not None:
            calls.append(after)
        older = [ts for ts in timestamps if ts < after][-page_size:]
        return [mark_row(ts, confirm="0" if ts in unconfirmed else "1") for ts in reversed(older)]
    return page


def funding_row(ts, rate="0.0001", realised="0.00009"):
    return {"fundingTime": str(ts), "fundingRate": rate, "realizedRate": realised,
            "formulaType": "noRate", "method": "current_period"}


def funding_pager(timestamps, page_size=3, calls=None):
    def page(after):
        if calls is not None:
            calls.append(after)
        older = [ts for ts in timestamps if ts < after][-page_size:]
        return [funding_row(ts) for ts in reversed(older)]
    return page


def test_parse_mark_candles_sorts_and_preserves_mark_ohlc():
    df = risk.parse_mark_candles([mark_row(T0 + BAR), mark_row(T0)])
    assert df["ts_ms"].tolist() == [T0, T0 + BAR]
    assert df.loc[0, "timestamp_utc"] == "2026-01-01T00:00:00Z"
    assert df.loc[0, ["open", "high", "low", "close"]].tolist() == [100, 102, 99, 101]
    assert df["confirm"].tolist() == [1, 1]


def test_parse_mark_candles_rejects_invalid_ohlc_and_confirmation():
    with pytest.raises(ValueError, match="inconsistent OHLC"):
        risk.parse_mark_candles([mark_row(T0, h="98")])
    with pytest.raises(ValueError, match="confirmation"):
        risk.parse_mark_candles([mark_row(T0, confirm="2")])
    with pytest.raises(ValueError, match="conflicting duplicate mark candle"):
        risk.parse_mark_candles([mark_row(T0), mark_row(T0, c="100.5")])


def test_fetch_mark_range_pages_backwards_and_requires_full_confirmed_coverage():
    calls = []
    ts = [T0 + i * BAR for i in range(12)]
    df = risk.fetch_mark_range(mark_pager(ts, calls=calls), T0, T0 + 12 * BAR, BAR)
    assert df["ts_ms"].tolist() == ts
    assert calls[0] == T0 + 12 * BAR
    with pytest.raises(risk.DataGapError, match="incomplete"):
        risk.fetch_mark_range(mark_pager(ts, unconfirmed={ts[5]}), T0, T0 + 12 * BAR, BAR)


def test_fetch_mark_range_rejects_gaps_and_missing_start():
    ts = [T0 + i * BAR for i in range(12) if i != 4]
    with pytest.raises(risk.DataGapError, match="incomplete"):
        risk.fetch_mark_range(mark_pager(ts), T0, T0 + 12 * BAR, BAR)
    with pytest.raises(risk.DataGapError, match="requested start"):
        risk.fetch_mark_range(mark_pager(ts[2:]), T0, T0 + 12 * BAR, BAR)


def test_parse_funding_preserves_realized_rate_and_sorts():
    df = risk.parse_funding([funding_row(T0 + 8 * 3_600_000), funding_row(T0)])
    with pytest.raises(ValueError, match="must include fundingTime, fundingRate and realizedRate"):
        risk.parse_funding([{"fundingTime": str(T0), "fundingRate": "0.0001"}])
    assert df["funding_time_utc"].tolist() == ["2026-01-01T00:00:00Z", "2026-01-01T08:00:00Z"]
    assert df.loc[0, "funding_rate"] == pytest.approx(0.0001)
    assert df.loc[0, "realized_rate"] == pytest.approx(0.00009)
    assert df.loc[0, "method"] == "current_period"
    with pytest.raises(ValueError, match="conflicting duplicate funding record"):
        risk.parse_funding([funding_row(T0), funding_row(T0, rate="0.0002")])


def test_fetch_funding_range_pages_backwards_and_deduplicates():
    ts = [T0 + i * 8 * 3_600_000 for i in range(10)]
    calls = []
    df = risk.fetch_funding_range(funding_pager(ts, calls=calls), ts[0], ts[-1] + 1)
    assert len(df) == len(ts)
    assert calls[0] == ts[-1] + 1


def test_fetch_funding_range_includes_settlement_at_end_boundary():
    end = T0 + 8 * 3_600_000
    df = risk.fetch_funding_range(funding_pager([T0, end]), T0, end)
    assert df["funding_time_utc"].tolist() == [
        "2026-01-01T00:00:00Z", "2026-01-01T08:00:00Z"
    ]


def test_fetch_funding_range_fails_if_requested_start_is_older_than_available_history():
    ts = [T0 + i * 8 * 3_600_000 for i in range(5)]
    with pytest.raises(risk.DataGapError, match="limited to about three months"):
        risk.fetch_funding_range(funding_pager(ts), T0 - 200 * 86_400_000, ts[-1] + 1)


def test_fetch_funding_range_rejects_missing_settlement_inside_requested_window():
    ts = [T0, T0 + 8 * 3_600_000, T0 + 24 * 3_600_000, T0 + 32 * 3_600_000]
    with pytest.raises(risk.DataGapError, match="gap longer than"):
        risk.fetch_funding_range(funding_pager(ts), T0, ts[-1] + 1)


def test_funding_fetcher_rejects_empty_history_and_conflicting_duplicates():
    with pytest.raises(risk.DataGapError, match="no funding history"):
        risk.fetch_funding_range(lambda after: [], T0, T0 + 1)
    conflicting = [funding_row(T0, rate="0.0001"), funding_row(T0, rate="0.0002")]
    with pytest.raises(ValueError, match="conflicting duplicate"):
        risk.fetch_funding_range(lambda after: conflicting, T0, T0 + 1)


def test_write_cache_has_engine_compatible_funding_columns(tmp_path):
    df = risk.parse_funding([funding_row(T0)])
    path = risk.write_cache(df, tmp_path, "BTC-USDT-SWAP", "funding", "2026")
    assert path.name == "BTC-USDT-SWAP_funding_2026.csv.gz"
    with gzip.open(path, "rt") as f:
        assert f.readline().strip() == "funding_time_utc,funding_rate,realized_rate,formula_type,method"


def test_cli_uses_utc_boundaries_and_requires_mark_bar_alignment():
    args = risk.parse_args(["--kind", "mark", "--start", "2026-01-01",
                            "--end", "2026-01-02", "--bar", "15m"])
    assert args.start_ms == T0
    assert args.end_ms == T0 + 86_400_000
    with pytest.raises(SystemExit):
        risk.parse_args(["--kind", "mark", "--start", "2026-01-01T00:00:00Z",
                         "--end", "2026-01-01T00:10:00Z", "--bar", "15m"])
