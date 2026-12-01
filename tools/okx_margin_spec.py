#!/usr/bin/env python3
"""Fetch and validate current OKX linear-USDT swap contract and isolated/cross position-tier rules.

This stores a point-in-time public risk-spec snapshot. OKX does not provide historical effective
dates for these tier tables through this endpoint, so snapshots must not be represented as
historically accurate tier schedules.
"""
import argparse
from datetime import datetime, timezone
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.okx_risk_data import _get_json


INSTRUMENT_FIELDS = (
    "instId", "instType", "instFamily", "ctType", "settleCcy", "ctVal",
    "ctMult", "ctValCcy", "lotSz", "minSz", "tickSz", "lever", "state",
)


def _positive(row, field, *, allow_zero=False):
    try:
        value = Decimal(str(row[field]))
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError(f"instrument/tier field {field} is missing or not numeric") from exc
    if not value.is_finite() or (value < 0 if allow_zero else value <= 0):
        raise ValueError(f"instrument/tier field {field} must be finite and positive")
    return value


def parse_margin_spec(inst_id, td_mode, instrument_rows, tier_rows, retrieved_at_utc=None):
    """Validate a public SWAP instrument row and its current position-tier schedule."""
    if td_mode not in {"isolated", "cross"}:
        raise ValueError("td_mode must be isolated or cross")
    matches = [row for row in instrument_rows if row.get("instId") == inst_id]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one public instrument row for {inst_id}, got {len(matches)}")
    raw = matches[0]
    instrument = {key: raw.get(key, "") for key in INSTRUMENT_FIELDS}
    if instrument["instType"] != "SWAP" or instrument["state"] != "live":
        raise ValueError(f"{inst_id} is not a live SWAP instrument")
    if instrument["ctType"] != "linear" or instrument["settleCcy"] != "USDT":
        raise ValueError("only linear USDT-settled swaps are supported by this margin-spec snapshot")
    family = instrument["instFamily"] or raw.get("uly") or inst_id.removesuffix("-SWAP")
    if not family:
        raise ValueError(f"could not resolve OKX instrument family for {inst_id}")
    instrument["instFamily"] = family
    for field in ("ctVal", "ctMult", "lotSz", "minSz", "tickSz"):
        instrument[field] = str(_positive(raw, field, allow_zero=False))
    if not instrument["ctValCcy"]:
        raise ValueError("linear swap instrument is missing ctValCcy")
    base_currency = family.split("-")[0]
    if instrument["ctValCcy"] != base_currency:
        raise ValueError(f"linear contract value currency {instrument['ctValCcy']} does not match base currency {base_currency}")

    if not tier_rows:
        raise ValueError(f"OKX returned no {td_mode} position tiers for {family}")
    tiers = []
    for row in tier_rows:
        row_family = row.get("instFamily") or row.get("uly") or row.get("instId")
        if row_family and row_family not in {family, inst_id}:
            raise ValueError(f"position tier family {row_family} does not match {family}")
        try:
            tier_no = int(row["tier"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid position tier number: {row!r}") from exc
        min_sz = _positive(row, "minSz", allow_zero=True)
        max_sz = _positive(row, "maxSz")
        mmr = _positive(row, "mmr")
        imr = _positive(row, "imr")
        max_lever = _positive(row, "maxLever")
        if min_sz >= max_sz:
            raise ValueError(f"position tier {tier_no} has minSz >= maxSz")
        if mmr >= Decimal("1") or imr >= Decimal("1") or imr < mmr or max_lever < Decimal("1"):
            raise ValueError(f"position tier {tier_no} has an invalid margin rate or maximum leverage")
        tiers.append({
            "tier": tier_no,
            "minSz": str(min_sz),
            "maxSz": str(max_sz),
            "mmr": str(mmr),
            "imr": str(imr),
            "maxLever": str(max_lever),
        })
    tiers.sort(key=lambda item: item["tier"])
    tier_numbers = [item["tier"] for item in tiers]
    if len(set(tier_numbers)) != len(tier_numbers):
        raise ValueError("duplicate position tier numbers")
    for previous, current in zip(tiers, tiers[1:]):
        if Decimal(current["minSz"]) < Decimal(previous["minSz"]) or Decimal(current["maxSz"]) <= Decimal(previous["maxSz"]):
            raise ValueError("position tiers are not monotonically ordered by contract size")
        if Decimal(current["mmr"]) < Decimal(previous["mmr"]) or Decimal(current["imr"]) < Decimal(previous["imr"]):
            raise ValueError("position tier margin rates must not decrease at higher tiers")
        if Decimal(current["maxLever"]) > Decimal(previous["maxLever"]):
            raise ValueError("position tier maximum leverage must not increase at higher tiers")

    return {
        "schema_version": 1,
        "snapshot_type": "current_public_risk_spec",
        "retrieved_at_utc": retrieved_at_utc or datetime.now(timezone.utc).isoformat(),
        "instId": inst_id,
        "tdMode": td_mode,
        "instrument": instrument,
        "tiers": tiers,
        "source": {
            "instrument_endpoint": "/api/v5/public/instruments",
            "position_tiers_endpoint": "/api/v5/public/position-tiers",
            "tier_schedule_is_historical": False,
        },
        "limitations": [
            "The tier table is a current snapshot; OKX does not expose historical effective dates here.",
            "Only live linear USDT-settled SWAP instruments are accepted.",
            "This file is data input for a research proxy, not an exchange liquidation engine.",
        ],
    }


def fetch_margin_spec(inst_id, td_mode="isolated", base_url="https://www.okx.com", pause=0.25, retries=8):
    """Fetch instrument metadata, then the tier schedule for its instrument family."""
    if td_mode not in {"isolated", "cross"}:
        raise ValueError("td_mode must be isolated or cross")
    base_url = base_url.rstrip("/")
    params = urllib.parse.urlencode({"instType": "SWAP", "instId": inst_id})
    instrument_payload = _get_json(
        f"{base_url}/api/v5/public/instruments?{params}", pause, retries
    )
    matches = [row for row in instrument_payload["data"] if row.get("instId") == inst_id]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one public instrument row for {inst_id}")
    raw = matches[0]
    family = raw.get("instFamily") or raw.get("uly") or inst_id.removesuffix("-SWAP")
    tier_params = urllib.parse.urlencode({
        "tdMode": td_mode, "instType": "SWAP", "instFamily": family,
    })
    tier_payload = _get_json(
        f"{base_url}/api/v5/public/position-tiers?{tier_params}", pause, retries
    )
    return parse_margin_spec(inst_id, td_mode, instrument_payload["data"], tier_payload["data"])


def write_margin_spec(spec, out_dir="data/risk_specs"):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{spec['instId']}_{spec['tdMode']}_risk_spec.json"
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)
    return path


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inst", default="BTC-USDT-SWAP")
    parser.add_argument("--td-mode", choices=["isolated", "cross"], default="isolated")
    parser.add_argument("--out", default="data/risk_specs")
    parser.add_argument("--base-url", default="https://www.okx.com")
    args = parser.parse_args(argv)
    return args


def main(argv=None):
    args = parse_args(argv)
    spec = fetch_margin_spec(args.inst, args.td_mode, args.base_url)
    path = write_margin_spec(spec, args.out)
    print(f"{args.inst} {args.td_mode}: {len(spec['tiers'])} tiers -> {path}")
    print(f"snapshot: {spec['retrieved_at_utc']} (current public schedule; not historical)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
