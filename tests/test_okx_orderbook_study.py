import pytest

from tools.okx_orderbook_study import _percentile, run_study, summarize_replay_rows


def replay_row(instrument, target, buy_fill, sell_fill, buy_slippage, sell_slippage):
    return {
        "instrument": instrument,
        "target_notional_usdt": str(target),
        "spread_bps": "2.0",
        "modeled_order_notional_usdt": str(target * 0.99),
        "buy_fill_fraction": str(buy_fill),
        "sell_fill_fraction": str(sell_fill),
        "buy_slippage_bps": str(buy_slippage),
        "sell_slippage_bps": str(sell_slippage),
    }


def test_percentile_uses_nearest_rank_and_handles_empty_values():
    assert _percentile([1, 2, 3, 4], 50) == 2
    assert _percentile([1, 2, 3, 4], 95) == 4
    assert _percentile([], 95) is None\n\n\ndef test_percentile_ignores_non_finite_observations():\n    assert _percentile([1, float("nan"), float("inf"), 3], 50) == 1\n    assert _percentile([float("nan"), float("-inf")], 95) is None


def test_summary_groups_by_instrument_and_target_notional():
    rows = [
        replay_row("BTC-USDT-SWAP", 100, 1.0, 0.5, 1.0, 2.0),
        replay_row("BTC-USDT-SWAP", 100, 1.0, 1.0, 3.0, 4.0),
        replay_row("ETH-USDT-SWAP", 500, 0.0, 1.0, 5.0, 6.0),
    ]

    summaries = summarize_replay_rows(rows)

    assert len(summaries) == 2
    btc = summaries[0]
    assert btc["instrument"] == "BTC-USDT-SWAP"
    assert btc["target_notional_usdt"] == pytest.approx(100)
    assert btc["snapshots"] == 2
    assert btc["mean_spread_bps"] == pytest.approx(2)
    assert btc["buy_mean_fill_fraction"] == pytest.approx(1)
    assert btc["sell_mean_fill_fraction"] == pytest.approx(0.75)
    assert btc["buy_full_fill_rate"] == pytest.approx(1)
    assert btc["sell_full_fill_rate"] == pytest.approx(0.5)
    assert btc["buy_median_slippage_bps"] == pytest.approx(1)
    assert btc["buy_p95_slippage_bps"] == pytest.approx(3)
    assert btc["sell_p95_slippage_bps"] == pytest.approx(4)


def test_summary_preserves_groups_with_no_slippage_observations():
    row = replay_row("BTC-USDT-SWAP", 100, 0.0, 0.0, 0.0, 0.0)
    row["buy_slippage_bps"] = ""
    row["sell_slippage_bps"] = ""

    summary = summarize_replay_rows([row])[0]

    assert summary["buy_median_slippage_bps"] is None
    assert summary["sell_p95_slippage_bps"] is None
\n\n@pytest.mark.parametrize("notional", [float("nan"), float("inf"), float("-inf"), 0, -1])\ndef test_run_study_rejects_non_finite_or_non_positive_notionals(notional, tmp_path):\n    with pytest.raises(ValueError, match="finite positive"):\n        run_study(output_root=tmp_path, seconds=1, instruments=("BTC-USDT-SWAP",), notionals=(notional,))\n