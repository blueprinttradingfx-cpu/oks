import json
import pytest

import tools.okx_margin_spec as spec


INSTRUMENT = {
    "instId": "BTC-USDT-SWAP",
    "instType": "SWAP",
    "state": "live",
    "instFamily": "BTC-USDT",
    "ctType": "linear",
    "settleCcy": "USDT",
    "ctVal": "0.01",
    "ctMult": "1",
    "ctValCcy": "BTC",
    "lotSz": "0.01",
    "minSz": "0.01",
    "tickSz": "0.1",
    "lever": "100",
}
TIERS = [
    {"instId": "BTC-USDT", "tier": "1", "minSz": "0", "maxSz": "100",
     "mmr": "0.005", "imr": "0.01", "maxLever": "100"},
    {"instId": "BTC-USDT", "tier": "2", "minSz": "100", "maxSz": "200",
     "mmr": "0.01", "imr": "0.02", "maxLever": "50"},
]


def test_parse_margin_spec_normalizes_contract_metadata_and_tiers():
    result = spec.parse_margin_spec(
        "BTC-USDT-SWAP", "isolated", [INSTRUMENT], TIERS,
        retrieved_at_utc="2026-12-01T00:00:00+00:00",
    )
    assert float(result["instrument"]["ctVal"]) == pytest.approx(0.01)
    assert float(result["instrument"]["ctMult"]) == pytest.approx(1.0)
    assert float(result["instrument"]["lotSz"]) == pytest.approx(0.01)
    assert result["instrument"]["instFamily"] == "BTC-USDT"
    assert [row["tier"] for row in result["tiers"]] == [1, 2]
    assert float(result["tiers"][1]["mmr"]) == pytest.approx(0.01)
    assert result["tdMode"] == "isolated"
    assert result["source"]["tier_schedule_is_historical"] is False


def test_parse_margin_spec_rejects_inverse_or_non_usdt_contracts():
    inverse = {**INSTRUMENT, "ctType": "inverse", "settleCcy": "BTC"}
    with pytest.raises(ValueError, match="only linear USDT-settled"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [inverse], TIERS)
    wrong_value_currency = {**INSTRUMENT, "ctValCcy": "USDT"}
    with pytest.raises(ValueError, match="does not match base currency"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [wrong_value_currency], TIERS)


def test_parse_margin_spec_rejects_missing_instrument_or_tiers():
    with pytest.raises(ValueError, match="exactly one public instrument"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [], TIERS)
    with pytest.raises(ValueError, match="no isolated position tiers"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], [])


def test_parse_margin_spec_rejects_invalid_tier_values_and_family():
    bad_rate = [{**TIERS[0], "mmr": "1.2"}]
    with pytest.raises(ValueError, match="invalid margin rate"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], bad_rate)
    wrong_family = [{**TIERS[0], "instId": "ETH-USDT"}]
    with pytest.raises(ValueError, match="does not match"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], wrong_family)


def test_parse_margin_spec_rejects_duplicate_or_non_monotonic_tiers():
    duplicate = [TIERS[0], {**TIERS[1], "tier": "1"}]
    with pytest.raises(ValueError, match="duplicate position tier"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], duplicate)
    # The parser sorts by tier number, so an invalid size progression must still be rejected.
    non_monotonic = [TIERS[0], {**TIERS[1], "minSz": "80", "maxSz": "90"}]
    with pytest.raises(ValueError, match="not monotonically ordered"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], non_monotonic)


def test_parse_margin_spec_rejects_non_monotonic_margin_rules():
    lower_mmr = [TIERS[0], {**TIERS[1], "mmr": "0.004"}]
    with pytest.raises(ValueError, match="margin rates must not decrease"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], lower_mmr)
    higher_leverage = [TIERS[0], {**TIERS[1], "maxLever": "125"}]
    with pytest.raises(ValueError, match="maximum leverage must not increase"):
        spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], higher_leverage)


def test_fetch_margin_spec_uses_public_instrument_and_position_tier_endpoints(monkeypatch):
    calls = []
    payloads = [
        {"data": [INSTRUMENT]},
        {"data": TIERS},
    ]

    def fake_get_json(url, pause, retries):
        calls.append(url)
        return payloads.pop(0)

    monkeypatch.setattr(spec, "_get_json", fake_get_json)
    result = spec.fetch_margin_spec("BTC-USDT-SWAP", "isolated", base_url="https://example.test")
    assert result["instrument"]["instFamily"] == "BTC-USDT"
    assert "/api/v5/public/instruments?" in calls[0]
    assert "instId=BTC-USDT-SWAP" in calls[0]
    assert "/api/v5/public/position-tiers?" in calls[1]
    assert "tdMode=isolated" in calls[1]
    assert "instFamily=BTC-USDT" in calls[1]


def test_write_margin_spec_creates_json_snapshot(tmp_path):
    result = spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [INSTRUMENT], TIERS,
                                    retrieved_at_utc="2026-12-01T00:00:00+00:00")
    path = spec.write_margin_spec(result, tmp_path)
    loaded = json.loads(path.read_text())
    assert path.name == "BTC-USDT-SWAP_isolated_risk_spec.json"
    assert loaded["instId"] == "BTC-USDT-SWAP"
    assert float(loaded["tiers"][0]["maxSz"]) == pytest.approx(100.0)



def test_margin_spec_preserves_decimal_precision():
    instrument = {**INSTRUMENT, "ctVal": "0.00000100", "lotSz": "0.000100", "ctMult": "1.000"}
    tiers = [{**TIERS[0], "mmr": "0.005000", "imr": "0.010000"}]
    result = spec.parse_margin_spec("BTC-USDT-SWAP", "isolated", [instrument], tiers)
    assert result["instrument"]["ctVal"] == "0.00000100"
    assert result["instrument"]["lotSz"] == "0.000100"
    assert result["tiers"][0]["mmr"] == "0.005000"
