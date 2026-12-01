"""Regression tests for the mark-price liquidation trigger and separate traded-price fill proxy."""
import pandas as pd
import pytest

import strategy_engine as E
from helpers import cfg, frame, write_candles
import quant_lab_runner
from tools.okx_risk_data import write_cache


def _mark_frame(index, low=99.0, high=101.0):
    return pd.DataFrame({
        "open": [100.0] * len(index),
        "high": [high] * len(index),
        "low": [low] * len(index),
        "close": [100.0] * len(index),
    }, index=index)


def _mark_config(**sections):
    raw = cfg(
        execution={"leverage": 10},
        risk={"margin_model": "fixed_mmr_mark_candle_proxy", "maintenance_margin_rate": 0.005},
    )
    for section, values in sections.items():
        raw[section].update(values)
    return E.validate_config(raw)


def test_mark_price_proxy_requires_matching_mark_data():
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    c = _mark_config()
    with pytest.raises(E.DataError, match="requires a matching historical mark-price cache"):
        E.simulate(E.build_positions(df, c), c)


def test_mark_price_proxy_rejects_misaligned_mark_timestamps():
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    c = _mark_config()
    with pytest.raises(E.DataError, match="timestamps must exactly match"):
        E.simulate(E.build_positions(df, c), c, mark=_mark_frame(df.index[:-1]))


def test_mark_price_proxy_rejects_invalid_mark_ohlc():
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    mark = _mark_frame(df.index)
    mark.loc[df.index[2], "high"] = 98.0
    c = _mark_config()
    with pytest.raises(E.DataError, match="inconsistent high"):
        E.simulate(E.build_positions(df, c), c, mark=mark)


def test_mark_price_proxy_uses_mark_low_for_long_trigger_and_traded_low_for_fill():
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    df.loc[df.index[2], "low"] = 95.0
    mark = _mark_frame(df.index)
    mark.loc[df.index[2], "low"] = 90.4
    c = _mark_config()
    metrics, trades, _ = E.simulate(E.build_positions(df, c), c, mark=mark)
    assert trades.loc[0, "exit_reason"] == "liquidated"
    assert trades.loc[0, "exit_price"] == pytest.approx(95.0)
    assert metrics["final_equity"] == pytest.approx(4525.0)
    assert metrics["margin_model"] == "fixed_mmr_mark_candle_proxy"


def test_mark_price_proxy_does_not_trigger_from_traded_low_alone():
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    df.loc[df.index[2], "low"] = 90.4
    mark = _mark_frame(df.index, low=95.0)
    c = _mark_config()
    _, trades, _ = E.simulate(E.build_positions(df, c), c, mark=mark)
    assert trades.loc[0, "exit_reason"] == "end_of_data"


def test_mark_price_proxy_uses_mark_high_for_short_trigger():
    df = frame([100, 100, 100, 100], target=[-1, -1, -1, -1])
    df.loc[df.index[2], "high"] = 105.0
    mark = _mark_frame(df.index)
    mark.loc[df.index[2], "high"] = 109.6
    c = _mark_config()
    metrics, trades, _ = E.simulate(E.build_positions(df, c), c, mark=mark)
    assert trades.loc[0, "exit_reason"] == "liquidated"
    assert trades.loc[0, "exit_price"] == pytest.approx(105.0)
    assert metrics["final_equity"] == pytest.approx(4475.0)


def test_mark_price_loader_requires_exact_confirmed_coverage(tmp_path):
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    c = _mark_config(execution={"leverage": 1})
    rows = []
    for ts in df.index[:3]:
        ms = int(ts.value // 1_000_000)
        iso = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append([str(ms), iso, "100", "101", "99", "100", "1"])
    cached = pd.DataFrame(rows, columns=["ts_ms", "timestamp_utc", "open", "high", "low", "close", "confirm"])
    write_cache(cached, tmp_path, "BTC-USDT-SWAP", "mark", "2026", "15m")
    with pytest.raises(E.DataError, match="does not exactly cover"):
        E.load_mark_data(c, tmp_path, expected_index=df.index)


def test_mark_price_loader_and_data_fingerprint_use_exact_mark_cache(tmp_path):
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    c = _mark_config(execution={"leverage": 1})
    rows = []
    for ts in df.index:
        ms = int(ts.value // 1_000_000)
        iso = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append([str(ms), iso, "100", "101", "99", "100", "1"])
    cached = pd.DataFrame(rows, columns=["ts_ms", "timestamp_utc", "open", "high", "low", "close", "confirm"])
    write_cache(cached, tmp_path, "BTC-USDT-SWAP", "mark", "2026", "15m")
    ts = df.index[0].strftime("%Y-%m-%dT%H:%M:%SZ")
    row = [(ts, 100, 101, 99, 100, 1)]
    write_candles(tmp_path / "BTC-USDT-SWAP_15m_2026.csv.gz", row)
    write_candles(tmp_path / "BTC-USDT-SWAP_1H_2026.csv.gz", row)
    mark = E.load_mark_data(c, tmp_path, expected_index=df.index)
    assert mark.index.equals(df.index)
    assert "BTC-USDT-SWAP_mark_15m_2026.csv.gz" in E.data_fingerprint(c, tmp_path)



def test_quant_lab_runner_loads_and_fingerprints_mark_cache(tmp_path):
    df = frame([100, 100, 101, 102], target=[0, 0, 0, 0])
    c = _mark_config(execution={"leverage": 1})
    rows = []
    for ts in df.index:
        iso = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append((iso, 100, 102, 99, 101, 1))
    write_candles(tmp_path / "BTC-USDT-SWAP_15m_2026.csv.gz", rows)
    htf_rows = []
    for i in range(4):
        ts = (df.index[0] + pd.Timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        htf_rows.append((ts, 100, 102, 99, 101, 1))
    write_candles(tmp_path / "BTC-USDT-SWAP_1H_2026.csv.gz", htf_rows)
    mark_rows = []
    for ts in df.index:
        ms = int(ts.value // 1_000_000)
        iso = ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        mark_rows.append([str(ms), iso, "100", "102", "99", "101", "1"])
    mark_cache = pd.DataFrame(mark_rows, columns=["ts_ms", "timestamp_utc", "open", "high", "low", "close", "confirm"])
    write_cache(mark_cache, tmp_path, "BTC-USDT-SWAP", "mark", "2026", "15m")

    metrics, _, _ = quant_lab_runner.run(c, data_dir=tmp_path, write=False)
    assert "BTC-USDT-SWAP_mark_15m_2026.csv.gz" in metrics["run_info"]["data_sha256"]
