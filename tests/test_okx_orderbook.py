import csv
import gzip
import json

import pytest

from tools.okx_orderbook import (
    OrderBookDataError, contracts_for_usdt_notional, parse_books5_message,
    replay_file, replay_snapshot, sweep_book,
)


def book_message(bids=None, asks=None):
    return {
        "arg": {"channel": "books5", "instId": "BTC-USDT-SWAP"},
        "data": [{
            "ts": "1796169600000",
            "bids": bids if bids is not None else [["100", "4", "0", "1"], ["99", "6", "0", "1"]],
            "asks": asks if asks is not None else [["101", "3", "0", "1"], ["102", "8", "0", "1"]],
        }],
    }


def test_parse_books5_snapshot_and_spread():
    snapshot = parse_books5_message(book_message(), "BTC-USDT-SWAP")
    assert snapshot["best_bid"] == 100
    assert snapshot["best_ask"] == 101
    assert snapshot["spread_bps"] == pytest.approx(10000 / 100.5)
    assert snapshot["bids"] == [[100.0, 4.0], [99.0, 6.0]]


def test_parser_ignores_subscription_ack():
    assert parse_books5_message({"event": "subscribe"}) is None


def test_parser_accepts_members_of_multi_instrument_subscription():
    snapshot = parse_books5_message(book_message(), ["BTC-USDT-SWAP", "ETH-USDT-SWAP"])
    assert snapshot["instrument"] == "BTC-USDT-SWAP"
    with pytest.raises(OrderBookDataError, match="unexpected instrument"):
        parse_books5_message(book_message(), ["ETH-USDT-SWAP"])


def test_parser_rejects_wrong_instrument_and_crossed_book():
    with pytest.raises(OrderBookDataError, match="unexpected instrument"):
        parse_books5_message(book_message(), "ETH-USDT-SWAP")
    with pytest.raises(OrderBookDataError, match="crossed"):
        parse_books5_message(book_message(
            bids=[["101", "1"]], asks=[["101", "1"]]
        ))


def test_parser_rejects_unsorted_or_negative_levels():
    with pytest.raises(OrderBookDataError, match="not price sorted"):
        parse_books5_message(book_message(
            bids=[["99", "1"], ["100", "1"]]
        ))
    with pytest.raises(OrderBookDataError, match="invalid"):
        parse_books5_message(book_message(
            asks=[["101", "-1"]]
        ))


def test_sweep_book_calculates_vwap_and_partial_fill():
    result = sweep_book([(101, 2), (102, 3)], "buy", 4)
    assert result["filled_contracts"] == 4
    assert result["unfilled_contracts"] == 0
    assert result["vwap"] == pytest.approx((2 * 101 + 2 * 102) / 4)
    partial = sweep_book([(101, 2)], "buy", 5)
    assert partial["fill_fraction"] == pytest.approx(0.4)
    assert partial["unfilled_contracts"] == 3


def test_sweep_book_validates_side_and_size():
    with pytest.raises(ValueError, match="side"):
        sweep_book([], "hold", 1)
    with pytest.raises(ValueError, match="positive"):
        sweep_book([], "buy", 0)


def test_replay_estimates_buy_sell_slippage_from_mid():
    snapshot = parse_books5_message(book_message())
    result = replay_snapshot(snapshot, 5)
    assert result["buy"]["slippage_bps_vs_mid"] > 0
    assert result["sell"]["slippage_bps_vs_mid"] > 0
    assert result["buy"]["fill_fraction"] == 1



def test_replay_rejects_corrupt_snapshot_mid_and_crossed_levels():
    snapshot = parse_books5_message(book_message())
    bad_mid = dict(snapshot, mid=999.0)
    with pytest.raises(OrderBookDataError, match="mid does not match"):
        replay_snapshot(bad_mid, 1)

    crossed = dict(snapshot, bids=[[102.0, 1.0]])
    with pytest.raises(OrderBookDataError, match="crossed or locked"):
        replay_snapshot(crossed, 1)


def test_replay_rejects_missing_instrument_and_non_integer_timestamp():
    snapshot = parse_books5_message(book_message())
    with pytest.raises(OrderBookDataError, match="instrument"):
        replay_snapshot(dict(snapshot, instrument=""), 1)
    with pytest.raises(OrderBookDataError, match="positive integer"):
        replay_snapshot(dict(snapshot, exchange_ts_ms="1796169600000"), 1)



def linear_risk_spec(inst_id="BTC-USDT-SWAP"):
    return {
        "instId": inst_id,
        "tdMode": "isolated",
        "retrieved_at_utc": "2026-12-02T00:00:00+00:00",
        "instrument": {
            "instFamily": "BTC-USDT",
            "ctType": "linear",
            "settleCcy": "USDT",
            "ctVal": "0.01",
            "ctMult": "1",
            "ctValCcy": "BTC",
            "lotSz": "0.01",
            "minSz": "0.01",
        },
    }


def test_notional_sizing_rounds_down_to_contract_lot():
    snapshot = parse_books5_message(book_message())
    sizing = contracts_for_usdt_notional(snapshot, linear_risk_spec(), 10)
    assert sizing["size_contracts"] == pytest.approx(9.95)
    assert sizing["target_notional_usdt"] == pytest.approx(10)
    assert sizing["modeled_order_notional_usdt"] <= 10
    assert sizing["modeled_order_notional_usdt"] == pytest.approx(9.99975)
    assert sizing["lot_size_contracts"] == pytest.approx(0.01)
    assert sizing["risk_spec_retrieved_at_utc"] == "2026-12-02T00:00:00+00:00"
    assert sizing["risk_spec_td_mode"] == "isolated"


def test_notional_sizing_rejects_mismatched_or_unsupported_metadata():
    snapshot = parse_books5_message(book_message())
    with pytest.raises(OrderBookDataError, match="does not match snapshot"):
        contracts_for_usdt_notional(snapshot, linear_risk_spec("ETH-USDT-SWAP"), 10)
    inverse = linear_risk_spec()
    inverse["instrument"]["ctType"] = "inverse"
    with pytest.raises(OrderBookDataError, match="linear USDT-settled"):
        contracts_for_usdt_notional(snapshot, inverse, 10)
    wrong_quote = linear_risk_spec()
    wrong_quote["instrument"]["instFamily"] = "BTC-USDC"
    with pytest.raises(OrderBookDataError, match="base-USDT pair"):
        contracts_for_usdt_notional(snapshot, wrong_quote, 10)


def test_notional_sizing_rejects_target_below_minimum_contract():
    snapshot = parse_books5_message(book_message())
    spec = linear_risk_spec()
    spec["instrument"]["minSz"] = "10"
    with pytest.raises(OrderBookDataError, match="below minimum tradable notional"):
        contracts_for_usdt_notional(snapshot, spec, 1)


def test_notional_sizing_rejects_invalid_lot_metadata_and_target():
    snapshot = parse_books5_message(book_message())
    spec = linear_risk_spec()
    spec["instrument"]["lotSz"] = "0"
    with pytest.raises(OrderBookDataError, match="finite and positive"):
        contracts_for_usdt_notional(snapshot, spec, 10)
    with pytest.raises(OrderBookDataError, match="finite and positive"):
        contracts_for_usdt_notional(snapshot, linear_risk_spec(), float("inf"))



def write_capture(path, snapshots):
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for snapshot in snapshots:
            handle.write(json.dumps(snapshot) + "\\n")


def test_replay_file_writes_fixed_size_csv_for_each_snapshot(tmp_path):
    snapshot = parse_books5_message(book_message())
    source = tmp_path / "capture.jsonl.gz"
    output = tmp_path / "replay.csv"
    write_capture(source, [snapshot, snapshot])

    assert replay_file(source, output, size_contracts=5) == 2
    with output.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 2
    assert rows[0]["instrument"] == "BTC-USDT-SWAP"
    assert float(rows[0]["requested_contracts"]) == pytest.approx(5)
    assert float(rows[0]["buy_fill_fraction"]) == pytest.approx(1)
    assert float(rows[0]["sell_fill_fraction"]) == pytest.approx(1)
    assert rows[0]["target_notional_usdt"] == ""
    assert rows[0]["risk_spec_retrieved_at_utc"] == ""


def test_replay_file_uses_matching_spec_and_records_sizing_provenance(tmp_path):
    snapshot = parse_books5_message(book_message())
    source = tmp_path / "capture.jsonl.gz"
    output = tmp_path / "replay.csv"
    spec_dir = tmp_path / "risk_specs"
    spec_dir.mkdir()
    (spec_dir / "BTC-USDT-SWAP_isolated_risk_spec.json").write_text(
        json.dumps(linear_risk_spec()), encoding="utf-8"
    )
    write_capture(source, [snapshot])

    assert replay_file(source, output, target_notional_usdt=10,
                       risk_spec_dir=spec_dir) == 1
    with output.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))

    assert float(row["target_notional_usdt"]) == pytest.approx(10)
    assert float(row["requested_contracts"]) == pytest.approx(9.95)
    assert float(row["modeled_order_notional_usdt"]) == pytest.approx(9.99975)
    assert row["risk_spec_retrieved_at_utc"] == "2026-12-02T00:00:00+00:00"
    assert row["risk_spec_td_mode"] == "isolated"


def test_replay_file_rejects_missing_spec_and_identifies_capture_row(tmp_path):
    snapshot = parse_books5_message(book_message())
    source = tmp_path / "capture.jsonl.gz"
    output = tmp_path / "replay.csv"
    write_capture(source, [snapshot])

    with pytest.raises(OrderBookDataError, match=r"invalid capture row 1: missing current risk spec"):
        replay_file(source, output, target_notional_usdt=10,
                    risk_spec_dir=tmp_path / "no_specs")


def test_replay_file_rejects_malformed_and_empty_capture_files(tmp_path):
    malformed = tmp_path / "malformed.jsonl.gz"
    output = tmp_path / "replay.csv"
    with gzip.open(malformed, "wt", encoding="utf-8") as handle:
        handle.write("{not-json}\\n")
    with pytest.raises(OrderBookDataError, match="invalid capture row 1"):
        replay_file(malformed, output, size_contracts=1)

    empty = tmp_path / "empty.jsonl.gz"
    write_capture(empty, [])
    with pytest.raises(OrderBookDataError, match="contains no snapshots"):
        replay_file(empty, output, size_contracts=1)
