"""Contract tests for the frozen MTF matrix runner (no market data required)."""
import pandas as pd

from tools.run_mtf_ema_rsi_macd_matrix import (
    DEFAULT_ASSETS,
    OVERLAYS,
    PAIRS,
    VARIANTS,
    candidates,
    make_config,
)


def test_frozen_matrix_contains_exactly_24_unique_candidates():
    rows = candidates()
    assert len(rows) == 24
    assert len({row[0] for row in rows}) == 24
    core = [row for row in rows if row[2] is None]
    overlays = [row for row in rows if row[2] is not None]
    assert len(core) == 16
    assert len(overlays) == 8
    assert {row[1] for row in core} == set(VARIANTS)
    assert {row[2] for row in overlays} == set(OVERLAYS)
    assert {row[3] for row in rows} == set(PAIRS)


def test_every_matrix_candidate_validates_with_identical_risk_and_cost_contract():
    start = pd.Timestamp("2026-03-02", tz="UTC")
    end = pd.Timestamp("2026-11-27", tz="UTC")
    for candidate_id, variant, overlay, pair_id in candidates():
        cfg = make_config(candidate_id, variant, overlay, pair_id,
                          "BTC-USDT-SWAP", start, end, 60)
        assert cfg["signals"]["variant"] == variant
        assert cfg["signals"]["overlay"] == overlay
        assert cfg["exits"]["atr_period"] == 14
        assert cfg["exits"]["stop_atr"] == 2.0
        assert cfg["risk"]["initial_equity"] == 10000.0
        assert cfg["risk"]["equity_fraction"] == 1.0
        assert cfg["execution"]["leverage"] == 1
        assert cfg["costs"]["fee_per_side"] == 0.0005
        assert cfg["costs"]["slippage_per_side"] == 0.0002
        assert cfg["costs"]["funding"]["mode"] == "cached_when_available"
        assert cfg["data"]["higher_timeframe"] == PAIRS[pair_id]["higher"]
        assert cfg["data"]["timeframe"] == PAIRS[pair_id]["entry"]


def test_default_universe_keeps_eth_pending_until_both_pairs_are_available():
    assert DEFAULT_ASSETS == (
        "BTC-USDT-SWAP", "SOL-USDT-SWAP", "BNB-USDT-SWAP", "XRP-USDT-SWAP"
    )
    assert "ETH-USDT-SWAP" not in DEFAULT_ASSETS
