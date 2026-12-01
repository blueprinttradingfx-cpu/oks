"""Tests for the isolated linear-USDT tiered mark-price liquidation proxy."""
from decimal import Decimal
import json

import pandas as pd
import pytest

import strategy_engine as E
from helpers import cfg, frame
from tools.okx_margin_spec import parse_margin_spec, write_margin_spec


INSTRUMENT = {
    "instId": "BTC-USDT-SWAP", "instType": "SWAP", "state": "live",
    "instFamily": "BTC-USDT", "ctType": "linear", "settleCcy": "USDT",
    "ctVal": "0.01", "ctMult": "1", "ctValCcy": "BTC",
    "lotSz": "10", "minSz": "10", "tickSz": "0.1", "lever": "100",
}
TIERS = [
    {"instId": "BTC-USDT", "tier": "1", "minSz": "0", "maxSz": "60000",
     "mmr": "0.01", "imr": "0.02", "maxLever": "50"},
    {"instId": "BTC-USDT", "tier": "2", "minSz": "60000", "maxSz": "200000",
     "mmr": "0.02", "imr": "0.04", "maxLever": "25"},
]


def tiered_config(**sections):
    raw = cfg(
        execution={"leverage": 10},
        risk={"margin_model": "okx_isolated_tiered_mark_proxy", "equity_fraction": 0.5},
        costs={"fee_per_side": 0.0005, "liquidation_fee_rate": 0.005},
    )
    for section, values in sections.items():
        raw[section].update(values)
    return E.validate_config(raw)


def write_spec(tmp_path, config, tiers=TIERS, instrument=INSTRUMENT):
    spec = parse_margin_spec(
        config["data"]["instrument"], "isolated", [instrument], tiers,
        retrieved_at_utc="2026-12-01T00:00:00+00:00",
    )
    write_margin_spec(spec, tmp_path / config["risk"]["margin_spec_dir"])
    return E.load_margin_spec(config, tmp_path)


def mark_frame(index, *, open_values=None, low_values=None, high_values=None, close_values=None):
    n = len(index)
    opens = [100.0] * n if open_values is None else list(open_values)
    lows = [99.0] * n if low_values is None else list(low_values)
    highs = [101.0] * n if high_values is None else list(high_values)
    closes = [100.0] * n if close_values is None else list(close_values)
    return pd.DataFrame({"open": opens, "high": highs, "low": lows, "close": closes}, index=index)


def test_tiered_model_requires_mark_data_and_current_isolated_spec(tmp_path):
    c = tiered_config()
    df = frame([100] * 4, target=[0, 1, 1, 1])
    with pytest.raises(E.DataError, match="requires a matching historical mark-price cache"):
        E.simulate(E.build_positions(df, c), c)
    mark = mark_frame(df.index)
    with pytest.raises(E.DataError, match="requires an OKX risk-spec snapshot"):
        E.simulate(E.build_positions(df, c), c, mark=mark)


def test_load_margin_spec_rejects_wrong_instrument_margin_mode_and_historical_snapshot(tmp_path):
    c = tiered_config()
    spec = write_spec(tmp_path, c)
    assert spec["instId"] == "BTC-USDT-SWAP"
    assert spec["tdMode"] == "isolated"

    path = tmp_path / "risk_specs" / "BTC-USDT-SWAP_isolated_risk_spec.json"
    raw = json.loads(path.read_text())
    raw["tdMode"] = "cross"
    path.write_text(json.dumps(raw))
    with pytest.raises(E.DataError, match="requires an isolated"):
        E.load_margin_spec(c, tmp_path)

    raw["tdMode"] = "isolated"
    raw["source"]["tier_schedule_is_historical"] = True
    path.write_text(__import__("json").dumps(raw))
    with pytest.raises(E.DataError, match="current, non-historical"):
        E.load_margin_spec(c, tmp_path)


def test_shared_tier_boundary_selects_higher_mmr_tier():
    assert E._tier_for_contracts(Decimal("60000"), TIERS)["tier"] == "2"


def test_tiered_model_rounds_contracts_down_and_records_selected_tier(tmp_path):
    c = tiered_config(risk={"equity_fraction": 0.99995})
    spec = write_spec(tmp_path, c)
    df = frame([100] * 4, target=[0, 1, 1, 0])
    mark = mark_frame(df.index)
    metrics, trades, _ = E.simulate(E.build_positions(df, c), c, mark=mark, margin_spec=spec)

    assert len(trades) == 1
    assert Decimal(trades.loc[0, "contracts"]) == Decimal("99990")
    assert trades.loc[0, "tier"] == 2
    assert trades.loc[0, "maintenance_margin_rate"] == pytest.approx(0.02)
    assert trades.loc[0, "notional"] == pytest.approx(99990.0)
    assert metrics["margin_spec_retrieved_at_utc"] == "2026-12-01T00:00:00+00:00"
    assert metrics["margin_spec_historical"] is False
    assert metrics["maintenance_margin_rate"] is None


def test_tiered_model_uses_isolated_margin_not_free_account_cash_and_separate_fill_price(tmp_path):
    c = tiered_config()
    spec = write_spec(tmp_path, c)
    df = frame([100] * 4, target=[0, 1, 1, 1])
    df.loc[df.index[2], "low"] = 95.0
    mark = mark_frame(df.index, low_values=[99.0, 99.0, 91.45, 99.0])
    metrics, trades, _ = E.simulate(E.build_positions(df, c), c, mark=mark, margin_spec=spec)

    assert trades.loc[0, "exit_reason"] == "liquidated"
    assert trades.loc[0, "exit_price"] == pytest.approx(95.0)  # traded low, not mark low
    assert trades.loc[0, "tier"] == 1
    assert trades.loc[0, "maintenance_margin_rate"] == pytest.approx(0.01)
    # The isolated margin is only half the account equity; unused account cash does not prevent liquidation.
    assert metrics["final_equity"] == pytest.approx(7213.75)


def test_tiered_model_uses_mark_price_for_unrealized_pnl_and_funding(tmp_path):
    c = tiered_config(costs={"funding": {"mode": "cached_when_available", "fallback_rate_per_8h": 0.0}})
    spec = write_spec(tmp_path, c)
    df = frame([100] * 4, target=[0, 1, 1, 1])
    mark = mark_frame(
        df.index,
        open_values=[100, 100, 100, 105],
        high_values=[101, 101, 101, 106],
        low_values=[99, 99, 99, 104],
        close_values=[100, 100, 100, 105],
    )
    funding = pd.Series([0.001], index=pd.DatetimeIndex([df.index[3]]))
    metrics, trades, equity = E.simulate(
        E.build_positions(df, c), c, funding=funding, mark=mark, margin_spec=spec
    )

    assert metrics["total_funding"] == pytest.approx(-52.5)
    assert equity.loc[3, "equity"] == pytest.approx(12422.5)
    assert trades.loc[0, "funding"] == pytest.approx(-52.5)
    assert metrics["final_equity"] == pytest.approx(9897.5)


def test_tiered_model_rejects_leverage_above_selected_tier_and_below_minimum_size(tmp_path):
    low_leverage_tiers = [TIERS[0], {**TIERS[1], "maxLever": "5"}]
    c = tiered_config(risk={"equity_fraction": 0.99995})
    spec = write_spec(tmp_path, c, tiers=low_leverage_tiers)
    df = frame([100] * 4, target=[0, 1, 1, 0])
    with pytest.raises(E.DataError, match="exceeds OKX tier"):
        E.simulate(E.build_positions(df, c), c, mark=mark_frame(df.index), margin_spec=spec)

    tiny = tiered_config(risk={"equity_fraction": 0.00001})
    tiny_spec = write_spec(tmp_path, tiny)
    with pytest.raises(E.DataError, match="below OKX minSz"):
        E.simulate(E.build_positions(df, tiny), tiny, mark=mark_frame(df.index), margin_spec=tiny_spec)


def test_data_fingerprint_includes_tier_snapshot(tmp_path):
    c = tiered_config()
    write_spec(tmp_path, c)
    path = tmp_path / "BTC-USDT-SWAP_15m_2026.csv.gz"
    htf = tmp_path / "BTC-USDT-SWAP_1H_2026.csv.gz"
    from helpers import write_candles
    ts = "2026-01-01T00:00:00Z"
    write_candles(path, [(ts, 100, 101, 99, 100, 1)])
    write_candles(htf, [(ts, 100, 101, 99, 100, 1)])
    from tools.okx_risk_data import write_cache
    ms = int(pd.Timestamp(ts).value // 1_000_000)
    mark_cache = pd.DataFrame(
        [[str(ms), ts, "100", "101", "99", "100", "1"]],
        columns=["ts_ms", "timestamp_utc", "open", "high", "low", "close", "confirm"],
    )
    write_cache(mark_cache, tmp_path, "BTC-USDT-SWAP", "mark", "2026", "15m")
    hashes = E.data_fingerprint(c, tmp_path)
    assert "BTC-USDT-SWAP_isolated_risk_spec.json" in hashes



def test_quant_lab_runner_loads_and_fingerprints_tier_snapshot(tmp_path):
    import quant_lab_runner
    from helpers import write_candles
    from tools.okx_risk_data import write_cache

    c = tiered_config()
    df = frame([100] * 4, target=[0, 0, 0, 0])
    write_spec(tmp_path, c)
    rows = [
        (ts.strftime("%Y-%m-%dT%H:%M:%SZ"), 100, 101, 99, 100, 1)
        for ts in df.index
    ]
    write_candles(tmp_path / "BTC-USDT-SWAP_15m_2026.csv.gz", rows)
    htf_rows = [
        ((df.index[0] + pd.Timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
         100, 101, 99, 100, 1)
        for i in range(4)
    ]
    write_candles(tmp_path / "BTC-USDT-SWAP_1H_2026.csv.gz", htf_rows)
    mark_cache = pd.DataFrame(
        [[str(int(ts.value // 1_000_000)), ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
          "100", "101", "99", "100", "1"] for ts in df.index],
        columns=["ts_ms", "timestamp_utc", "open", "high", "low", "close", "confirm"],
    )
    write_cache(mark_cache, tmp_path, "BTC-USDT-SWAP", "mark", "2026", "15m")

    metrics, _, _ = quant_lab_runner.run(c, data_dir=tmp_path, write=False)
    assert metrics["margin_spec_retrieved_at_utc"] == "2026-12-01T00:00:00+00:00"
    assert "BTC-USDT-SWAP_isolated_risk_spec.json" in metrics["run_info"]["data_sha256"]
