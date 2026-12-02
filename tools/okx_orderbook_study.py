#!/usr/bin/env python3
"""Run a prospective, reproducible OKX top-five depth study.

Fetches current isolated risk specs, captures books5 snapshots, replays equal
USDT notionals, and writes per-instrument summary metrics. This is research
data collection, not an exchange execution simulator.
"""
import argparse
import csv
import gzip
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from tools.okx_margin_spec import fetch_margin_spec, write_margin_spec
from tools.okx_orderbook import collect, replay_file


DEFAULT_INSTRUMENTS = (
    "BTC-USDT-SWAP",
    "ETH-USDT-SWAP",
    "SOL-USDT-SWAP",
    "BNB-USDT-SWAP",
)
DEFAULT_NOTIONALS = (100.0, 500.0, 1000.0)


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _percentile(values, percentile):
    """Nearest-rank percentile; returns None when no finite observations exist."""
    ordered = sorted(float(value) for value in values
                     if value is not None and math.isfinite(float(value)))
    if not ordered:
        return None
    index = max(0, min(len(ordered) - 1, int((percentile / 100.0) * len(ordered) + 0.999999) - 1))
    return ordered[index]


def summarize_replay_rows(rows):
    """Aggregate replay CSV rows into per-instrument, per-target-notional metrics."""
    groups = {}
    for row in rows:
        key = (row["instrument"], float(row["target_notional_usdt"]))
        groups.setdefault(key, []).append(row)

    summaries = []
    for (instrument, target), group in sorted(groups.items()):
        item = {
            "instrument": instrument,
            "target_notional_usdt": target,
            "snapshots": len(group),
            "mean_spread_bps": None,
        }
        spread = [float(row["spread_bps"]) for row in group if row.get("spread_bps") not in (None, "")]
        item["mean_spread_bps"] = sum(spread) / len(spread) if spread else None
        modeled = [float(row["modeled_order_notional_usdt"]) for row in group
                   if row.get("modeled_order_notional_usdt") not in (None, "")]
        item["mean_modeled_notional_usdt"] = sum(modeled) / len(modeled) if modeled else None

        for side in ("buy", "sell"):
            fills = [float(row[f"{side}_fill_fraction"]) for row in group]
            slippage = [float(row[f"{side}_slippage_bps"]) for row in group
                        if row.get(f"{side}_slippage_bps") not in (None, "")]
            item[f"{side}_mean_fill_fraction"] = sum(fills) / len(fills)
            item[f"{side}_full_fill_rate"] = sum(value >= 1.0 - 1e-12 for value in fills) / len(fills)
            item[f"{side}_median_slippage_bps"] = _percentile(slippage, 50)
            item[f"{side}_p95_slippage_bps"] = _percentile(slippage, 95)
        summaries.append(item)
    return summaries


def _read_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"refusing to write empty result: {path}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_report(path, manifest, summaries):
    target_text = ", ".join("{:g} USDT".format(value) for value in manifest["notionals_usdt"])
    lines = [
        "# OKX prospective order-book depth study",
        "",
        f"- Started: {manifest['started_at_utc']}",
        f"- Finished: {manifest['finished_at_utc']}",
        f"- Capture duration requested: {manifest['capture_seconds']} seconds",
        f"- Instruments: {', '.join(manifest['instruments'])}",
        f"- Target notionals: {target_text}",
        f"- Captured snapshots: {manifest['snapshot_count']}",
        "",
        "## Summary",
        "",
        "| Instrument | Target USDT | Snapshots | Mean spread (bps) | Buy median / p95 (bps) | Sell median / p95 (bps) | Buy full fills | Sell full fills |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summaries:
        def fmt(value):
            return "n/a" if value is None else f"{float(value):.4f}"
        lines.append(
            f"| {row['instrument']} | {row['target_notional_usdt']:g} | {row['snapshots']} "
            f"| {fmt(row['mean_spread_bps'])} "
            f"| {fmt(row['buy_median_slippage_bps'])} / {fmt(row['buy_p95_slippage_bps'])} "
            f"| {fmt(row['sell_median_slippage_bps'])} / {fmt(row['sell_p95_slippage_bps'])} "
            f"| {row['buy_full_fill_rate']:.1%} | {row['sell_full_fill_rate']:.1%} |"
        )
    lines.extend([
        "",
        "## Method and limitations",
        "",
        "- Uses OKX public books5 top-five aggregated levels; this is not full-depth L2 or trade data.",
        "- Each target is converted to contracts using the matching current linear USDT-settled swap metadata and rounded down to lot size.",
        "- Slippage is the visible-book VWAP versus midpoint for an immediate marketable sweep; it excludes fees, funding, latency and market impact.",
        "- Full-fill rate means the requested quantity fit entirely within the five visible levels in that snapshot.",
        "- The current risk-spec snapshots are point-in-time metadata, not historical contract or tier rules.",
        "- This prospective capture cannot reconstruct missing 2025 order books and is not evidence of historical execution quality.",
        "- Results are descriptive; do not use them as a live execution guarantee or paper-trading readiness claim.",
        "",
        "See study_manifest.json for file hashes and provenance.",
        "",
    ])
    Path(path).write_text("\n".join(lines), encoding="utf-8")



def _inspect_capture(capture_path, instruments, reported_count):
    """Verify capture records and reconcile per-instrument counts with the collector."""
    expected = set(instruments)
    counts = {}
    actual_count = 0
    with gzip.open(capture_path, "rt", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"collector wrote invalid JSONL at line {line_no}: {exc}") from exc
            if not isinstance(item, dict):
                raise ValueError(f"collector wrote a non-object record at line {line_no}")
            instrument = item.get("instrument")
            if instrument not in expected:
                raise ValueError(f"capture contains unexpected instrument at line {line_no}: {instrument!r}")
            counts[instrument] = counts.get(instrument, 0) + 1
            actual_count += 1

    if actual_count != reported_count:
        raise RuntimeError(
            f"collector reported {reported_count} snapshots but capture contains {actual_count}"
        )
    missing = sorted(expected - set(counts))
    if missing:
        raise RuntimeError(f"capture produced no snapshots for: {', '.join(missing)}")
    return counts

def run_study(output_root="data/orderbook/studies", seconds=3600,
              instruments=DEFAULT_INSTRUMENTS, notionals=DEFAULT_NOTIONALS,
              base_url="https://www.okx.com"):
    if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds <= 0:
        raise ValueError("seconds must be a positive integer")
    instruments = tuple(dict.fromkeys(instruments))
    notionals = tuple(float(value) for value in notionals)
    if not instruments or any(not isinstance(item, str) or not item.strip() for item in instruments):
        raise ValueError("at least one valid instrument is required")
    if not notionals or any(not math.isfinite(value) or value <= 0 for value in notionals):
        raise ValueError("notionals must be finite positive numbers")

    started = datetime.now(timezone.utc)
    study_id = started.strftime("%Y%m%dT%H%M%SZ")
    study_dir = Path(output_root) / study_id
    spec_dir = study_dir / "risk_specs"
    result_dir = study_dir / "results"
    study_dir.mkdir(parents=True, exist_ok=False)
    manifest = {
        "study_id": study_id,
        "status": "running",
        "started_at_utc": started.isoformat(),
        "capture_seconds": seconds,
        "instruments": list(instruments),
        "notionals_usdt": list(notionals),
        "risk_specs": [],
    }
    manifest_path = study_dir / "study_manifest.json"

    # Fetch all metadata before capture; abort rather than produce a partial
    # cross-asset comparison with missing or mismatched contract specifications.
    for inst in instruments:
        spec = fetch_margin_spec(inst, "isolated", base_url=base_url)
        spec_path = write_margin_spec(spec, spec_dir)
        manifest["risk_specs"].append({
            "instrument": inst,
            "path": str(spec_path.relative_to(study_dir)),
            "retrieved_at_utc": spec["retrieved_at_utc"],
            "sha256": _sha256(spec_path),
        })
    manifest["status"] = "capturing"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    capture_path = study_dir / "major_swaps_books5.jsonl.gz"
    snapshot_count = collect(instruments, capture_path, seconds)
    snapshot_counts = _inspect_capture(capture_path, instruments, snapshot_count)
    manifest.update({
        "status": "replaying",
        "snapshot_count": snapshot_count,
        "captured_instruments": sorted(snapshot_counts),
        "snapshot_counts_by_instrument": snapshot_counts,
        "capture_path": capture_path.name,
        "capture_sha256": _sha256(capture_path),
    })
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    replay_files = []
    all_rows = []
    for notional in notionals:
        replay_path = result_dir / f"replay_{notional:g}_usdt.csv"
        count = replay_file(
            capture_path, replay_path,
            target_notional_usdt=notional,
            risk_spec_dir=spec_dir,
        )
        if count != snapshot_count:
            raise RuntimeError(
                f"replay for {notional:g} USDT produced {count} rows; expected {snapshot_count}"
            )
        replay_files.append({
            "target_notional_usdt": notional,
            "path": str(replay_path.relative_to(study_dir)),
            "rows": count,
            "sha256": _sha256(replay_path),
        })
        all_rows.extend(_read_csv(replay_path))

    summaries = summarize_replay_rows(all_rows)
    summary_path = result_dir / "summary_by_instrument_notional.csv"
    _write_csv(summary_path, summaries)
    manifest.update({
        "status": "complete",
        "finished_at_utc": _utc_now(),
        "replay_files": replay_files,
        "summary_path": str(summary_path.relative_to(study_dir)),
        "summary_sha256": _sha256(summary_path),
    })
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    _write_report(study_dir / "REPORT.md", manifest, summaries)
    print(f"Study complete: {study_dir}")
    print(f"Report: {study_dir / 'REPORT.md'}")
    print(f"Manifest: {manifest_path}")
    return study_dir


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=3600,
                        help="capture duration (default: 3600 seconds)")
    parser.add_argument("--output-root", default="data/orderbook/studies")
    parser.add_argument("--inst", action="append", default=None,
                        help="instrument to include; repeat to add instruments")
    parser.add_argument("--notionals", type=float, nargs="+", default=list(DEFAULT_NOTIONALS),
                        help="USDT notionals to replay (default: 100 500 1000)")
    parser.add_argument("--base-url", default="https://www.okx.com")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    instruments = args.inst or DEFAULT_INSTRUMENTS
    run_study(args.output_root, args.seconds, instruments, args.notionals, args.base_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
