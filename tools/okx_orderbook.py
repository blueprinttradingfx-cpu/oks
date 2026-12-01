#!/usr/bin/env python3
"""Capture public OKX top-five order-book snapshots and replay market-order depth.

The collector uses the public books5 WebSocket channel. Captures are prospective
only; OKX does not expose historical order-book snapshots through this tool.
Snapshot levels are aggregated contract quantities, not individual queue orders.
"""
import argparse
import csv
import gzip
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import websocket

WS_URL = "wss://ws.okx.com/ws/v5/public"


class OrderBookDataError(ValueError):
    """Malformed or unusable order-book data."""


def _levels(raw, side):
    if not isinstance(raw, list):
        raise OrderBookDataError(f"{side} must be a list")
    parsed = []
    for level in raw:
        if not isinstance(level, (list, tuple)) or len(level) < 2:
            raise OrderBookDataError(f"malformed {side} level: {level!r}")
        try:
            price, size = float(level[0]), float(level[1])
        except (TypeError, ValueError) as exc:
            raise OrderBookDataError(f"non-numeric {side} level: {level!r}") from exc
        if price <= 0 or size < 0:
            raise OrderBookDataError(f"invalid {side} price/size: {level!r}")
        if not (price < float("inf") and size < float("inf")):
            raise OrderBookDataError(f"non-finite {side} price/size: {level!r}")
        if size > 0:
            parsed.append((price, size))
    expected = sorted(parsed, key=lambda x: x[0], reverse=(side == "bids"))
    if parsed != expected:
        raise OrderBookDataError(f"{side} levels are not price sorted")
    if len({price for price, _ in parsed}) != len(parsed):
        raise OrderBookDataError(f"duplicate price level in {side}")
    return parsed


def parse_books5_message(message, expected_inst=None):
    """Parse one OKX books5 push into a validated, normalized snapshot."""
    if isinstance(message, str):
        try:
            message = json.loads(message)
        except json.JSONDecodeError as exc:
            raise OrderBookDataError("invalid JSON WebSocket message") from exc
    if not isinstance(message, dict):
        raise OrderBookDataError("WebSocket message must be an object")
    if "event" in message:
        if message.get("event") == "error":
            raise OrderBookDataError(f"OKX subscription error: {message}")
        return None
    arg = message.get("arg") or {}
    if not isinstance(arg, dict) or arg.get("channel") != "books5":
        return None
    inst = arg.get("instId")
    if not isinstance(inst, str) or not inst.strip() or inst != inst.strip():
        raise OrderBookDataError("books5 instrument id must be a non-empty, trimmed string")
    if expected_inst and inst not in (expected_inst if isinstance(expected_inst, (set, list, tuple)) else {expected_inst}):
        raise OrderBookDataError(f"unexpected instrument: {inst!r}")
    data = message.get("data")
    if not isinstance(data, list) or len(data) != 1:
        raise OrderBookDataError("books5 push must contain exactly one snapshot")
    snap = data[0]
    try:
        ts_ms = int(snap["ts"])
    except (KeyError, TypeError, ValueError) as exc:
        raise OrderBookDataError("missing or invalid exchange timestamp") from exc
    if ts_ms <= 0:
        raise OrderBookDataError("exchange timestamp must be positive")
    bids = _levels(snap.get("bids"), "bids")
    asks = _levels(snap.get("asks"), "asks")
    if not bids or not asks:
        raise OrderBookDataError("both sides of the order book must be non-empty")
    if bids[0][0] >= asks[0][0]:
        raise OrderBookDataError("crossed or locked top of book")
    return {
        "instrument": inst,
        "exchange_ts_ms": ts_ms,
        "received_at_utc": datetime.now(timezone.utc).isoformat(),
        "bids": [[p, q] for p, q in bids],
        "asks": [[p, q] for p, q in asks],
        "best_bid": bids[0][0],
        "best_ask": asks[0][0],
        "mid": (bids[0][0] + asks[0][0]) / 2.0,
        "spread_bps": (asks[0][0] - bids[0][0]) / ((asks[0][0] + bids[0][0]) / 2.0) * 10000.0,
    }


def sweep_book(levels, side, size_contracts):
    """Walk visible aggregated levels; side is buy (asks) or sell (bids)."""
    if side not in {"buy", "sell"}:
        raise ValueError("side must be 'buy' or 'sell'")
    try:
        requested = float(size_contracts)
    except (TypeError, ValueError) as exc:
        raise ValueError("size_contracts must be numeric") from exc
    if requested <= 0 or not (requested < float("inf")):
        raise ValueError("size_contracts must be finite and positive")
    remaining, filled, notional = requested, 0.0, 0.0
    for price, available in levels:
        take = min(remaining, float(available))
        if take > 0:
            filled += take
            notional += take * float(price)
            remaining -= take
        if remaining <= 1e-12:
            break
    return {
        "requested_contracts": requested,
        "filled_contracts": filled,
        "unfilled_contracts": max(0.0, remaining),
        "fill_fraction": filled / requested,
        "vwap": notional / filled if filled else None,
    }


def _validate_snapshot(snapshot):
    """Validate the normalized JSONL snapshot before replaying it."""
    if not isinstance(snapshot, dict):
        raise OrderBookDataError("snapshot must be an object")
    instrument = snapshot.get("instrument")
    if not isinstance(instrument, str) or not instrument.strip():
        raise OrderBookDataError("snapshot instrument must be a non-empty string")
    ts_ms = snapshot.get("exchange_ts_ms")
    if isinstance(ts_ms, bool) or not isinstance(ts_ms, int) or ts_ms <= 0:
        raise OrderBookDataError("snapshot exchange_ts_ms must be a positive integer")
    received = snapshot.get("received_at_utc")
    if not isinstance(received, str) or not received.strip():
        raise OrderBookDataError("snapshot received_at_utc must be a non-empty string")
    bids = _levels(snapshot.get("bids"), "bids")
    asks = _levels(snapshot.get("asks"), "asks")
    if not bids or not asks or bids[0][0] >= asks[0][0]:
        raise OrderBookDataError("snapshot has an empty, crossed or locked book")
    mid = (bids[0][0] + asks[0][0]) / 2.0
    spread_bps = (asks[0][0] - bids[0][0]) / mid * 10000.0
    try:
        stored_mid = float(snapshot["mid"])
        stored_spread = float(snapshot["spread_bps"])
    except (KeyError, TypeError, ValueError) as exc:
        raise OrderBookDataError("snapshot mid/spread is missing or invalid") from exc
    if not math.isfinite(stored_mid) or not math.isclose(stored_mid, mid, rel_tol=1e-9, abs_tol=1e-9):
        raise OrderBookDataError("snapshot mid does not match its best bid/ask")
    if not math.isfinite(stored_spread) or not math.isclose(stored_spread, spread_bps, rel_tol=1e-7, abs_tol=1e-7):
        raise OrderBookDataError("snapshot spread does not match its best bid/ask")
    return {
        "instrument": instrument,
        "exchange_ts_ms": ts_ms,
        "received_at_utc": received,
        "bids": bids,
        "asks": asks,
        "mid": mid,
        "spread_bps": spread_bps,
    }


def replay_snapshot(snapshot, size_contracts):
    """Estimate immediate taker execution against one captured top-five snapshot."""
    snapshot = _validate_snapshot(snapshot)
    mid = snapshot["mid"]
    buy = sweep_book(snapshot["asks"], "buy", size_contracts)
    sell = sweep_book(snapshot["bids"], "sell", size_contracts)
    buy["slippage_bps_vs_mid"] = ((buy["vwap"] / mid - 1.0) * 10000.0
                                  if buy["vwap"] is not None else None)
    sell["slippage_bps_vs_mid"] = ((1.0 - sell["vwap"] / mid) * 10000.0
                                   if sell["vwap"] is not None else None)
    return {
        "instrument": snapshot["instrument"],
        "exchange_ts_ms": snapshot["exchange_ts_ms"],
        "received_at_utc": snapshot["received_at_utc"],
        "spread_bps": snapshot["spread_bps"],
        "mid": mid,
        "buy": buy,
        "sell": sell,
    }


def collect(inst, output, seconds, ws_url=WS_URL):
    """Capture one or more public books5 instruments to gzip JSONL."""
    instruments = [inst] if isinstance(inst, str) else list(dict.fromkeys(inst))
    if not instruments or any(not isinstance(item, str) or not item.strip() for item in instruments):
        raise ValueError("at least one non-empty instrument is required")
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + seconds
    count = 0
    with gzip.open(output, "wt", encoding="utf-8") as handle:
        while time.monotonic() < deadline:
            ws = None
            try:
                ws = websocket.create_connection(ws_url, timeout=15, enable_multithread=True)
                ws.send(json.dumps({
                    "op": "subscribe",
                    "args": [{"channel": "books5", "instId": item} for item in instruments],
                }))
                while time.monotonic() < deadline:
                    try:
                        raw = ws.recv()
                    except websocket.WebSocketTimeoutException:
                        continue
                    if raw == "ping":
                        ws.send("pong")
                        continue
                    if not raw:
                        raise ConnectionError("empty WebSocket frame")
                    snapshot = parse_books5_message(raw, expected_inst=instruments)
                    if snapshot is not None:
                        handle.write(json.dumps(snapshot, separators=(",", ":")) + "\n")
                        handle.flush()
                        count += 1
            except (websocket.WebSocketException, OSError, ConnectionError) as exc:
                print(f"WebSocket reconnect after {type(exc).__name__}: {exc}")
                time.sleep(min(2.0, max(0.0, deadline - time.monotonic())))
            finally:
                if ws is not None:
                    ws.close()
    return count


def replay_file(source, output, size_contracts):
    rows = []
    with gzip.open(source, "rt", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            try:
                snapshot = json.loads(line)
                result = replay_snapshot(snapshot, size_contracts)
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise OrderBookDataError(f"invalid capture row {line_no}: {exc}") from exc
            row = {
                "instrument": result["instrument"],
                "exchange_ts_ms": result["exchange_ts_ms"],
                "received_at_utc": result["received_at_utc"],
                "spread_bps": result["spread_bps"],
                "mid": result["mid"],
                "requested_contracts": size_contracts,
                "buy_filled_contracts": result["buy"]["filled_contracts"],
                "buy_unfilled_contracts": result["buy"]["unfilled_contracts"],
                "buy_fill_fraction": result["buy"]["fill_fraction"],
                "buy_vwap": result["buy"]["vwap"],
                "buy_slippage_bps": result["buy"]["slippage_bps_vs_mid"],
                "sell_filled_contracts": result["sell"]["filled_contracts"],
                "sell_unfilled_contracts": result["sell"]["unfilled_contracts"],
                "sell_fill_fraction": result["sell"]["fill_fraction"],
                "sell_vwap": result["sell"]["vwap"],
                "sell_slippage_bps": result["sell"]["slippage_bps_vs_mid"],
            }
            rows.append(row)
    if not rows:
        raise OrderBookDataError("capture file contains no snapshots")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    capture = sub.add_parser("capture", help="capture public top-five order-book snapshots")
    capture.add_argument("--inst", action="append", default=None,
                         help="instrument to capture; repeat for multiple instruments")
    capture.add_argument("--seconds", type=int, default=3600)
    capture.add_argument("--output", default="data/orderbook/BTC-USDT-SWAP_books5.jsonl.gz")
    capture.add_argument("--ws-url", default=WS_URL)
    replay = sub.add_parser("replay", help="sweep a fixed contract size through captured snapshots")
    replay.add_argument("--input", required=True)
    replay.add_argument("--output", default="results/orderbook_depth_replay.csv")
    replay.add_argument("--size-contracts", type=float, required=True)
    args = parser.parse_args(argv)
    if args.command == "capture":
        instruments = args.inst or ["BTC-USDT-SWAP"]
        count = collect(instruments, args.output, args.seconds, args.ws_url)
        print(f"captured {count} snapshots -> {args.output}")
    else:
        count = replay_file(args.input, args.output, args.size_contracts)
        print(f"replayed {count} snapshots -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
