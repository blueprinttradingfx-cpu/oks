#!/usr/bin/env python3
"""Independently validate a completed OKX order-book study directory."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path


class StudyValidationError(ValueError):
    """Raised when a study artifact fails integrity or consistency checks."""


def _resolve_file(root, relative):
    path = Path(relative)
    if path.is_absolute():
        raise StudyValidationError(f"absolute artifact path is not allowed: {relative}")
    resolved = (root / path).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise StudyValidationError(f"artifact path escapes study directory: {relative}") from exc
    if not resolved.is_file():
        raise StudyValidationError(f"missing study artifact: {relative}")
    return resolved


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_hash(root, relative, expected, label):
    path = _resolve_file(root, relative)
    actual = _sha256(path)
    if actual != expected:
        raise StudyValidationError(f"{label} SHA-256 mismatch: expected {expected}, got {actual}")
    return path


def validate_study(study_dir):
    """Validate manifest hashes, capture coverage, replay row counts and summary groups."""
    root = Path(study_dir).resolve()
    manifest_path = _resolve_file(root, "study_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "complete":
        raise StudyValidationError(f"study status is not complete: {manifest.get('status')!r}")

    instruments = set(manifest.get("instruments", []))
    if not instruments:
        raise StudyValidationError("manifest contains no instruments")
    snapshot_count = manifest.get("snapshot_count")
    if isinstance(snapshot_count, bool) or not isinstance(snapshot_count, int) or snapshot_count <= 0:
        raise StudyValidationError("manifest snapshot_count must be a positive integer")

    risk_spec_instruments = set()
    for spec in manifest.get("risk_specs", []):
        instrument = spec.get("instrument")
        if instrument not in instruments or instrument in risk_spec_instruments:
            raise StudyValidationError(f"unexpected or duplicate risk spec instrument: {instrument!r}")
        _check_hash(root, spec["path"], spec["sha256"], f"risk spec {instrument}")
        risk_spec_instruments.add(instrument)
    if risk_spec_instruments != instruments:
        raise StudyValidationError("risk specs do not cover every selected instrument")

    capture = _check_hash(
        root, manifest["capture_path"], manifest["capture_sha256"], "raw capture"
    )
    capture_counts = {}
    actual_snapshots = 0
    with gzip.open(capture, "rt", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise StudyValidationError(f"invalid capture JSON at line {line_no}: {exc}") from exc
            if not isinstance(item, dict):
                raise StudyValidationError(f"capture line {line_no} is not a JSON object")
            instrument = item.get("instrument")
            if instrument not in instruments:
                raise StudyValidationError(
                    f"unexpected or missing instrument at capture line {line_no}: {instrument!r}"
                )
            capture_counts[instrument] = capture_counts.get(instrument, 0) + 1
            actual_snapshots += 1

    if actual_snapshots != snapshot_count:
        raise StudyValidationError(
            f"capture has {actual_snapshots} snapshots; manifest records {snapshot_count}"
        )
    if set(capture_counts) != instruments:
        missing = sorted(instruments - set(capture_counts))
        raise StudyValidationError(f"capture is missing instruments: {', '.join(missing)}")
    if sorted(manifest.get("captured_instruments", [])) != sorted(instruments):
        raise StudyValidationError("manifest captured_instruments does not match requested instruments")
    recorded_counts = manifest.get("snapshot_counts_by_instrument")
    if recorded_counts is not None and recorded_counts != capture_counts:
        raise StudyValidationError("manifest per-instrument snapshot counts do not match raw capture")

    notionals = [float(value) for value in manifest.get("notionals_usdt", [])]
    if not notionals or any(not math.isfinite(value) or value <= 0 for value in notionals):
        raise StudyValidationError("manifest notionals must be finite positive numbers")
    if len(set(notionals)) != len(notionals):
        raise StudyValidationError("manifest contains duplicate target notionals")
    replay_groups = set()
    replay_checks = []
    for replay in manifest.get("replay_files", []):
        target = float(replay["target_notional_usdt"])
        if target not in notionals or target in replay_groups:
            raise StudyValidationError(f"unexpected or duplicate replay notional: {target}")
        path = _check_hash(root, replay["path"], replay["sha256"], f"{target:g} USDT replay")
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        if len(rows) != snapshot_count or len(rows) != replay.get("rows"):
            raise StudyValidationError(
                f"{target:g} USDT replay has {len(rows)} rows; expected {snapshot_count}"
            )
        row_counts = {}
        for row in rows:
            instrument = row.get("instrument")
            if instrument not in instruments:
                raise StudyValidationError(f"unexpected instrument in {target:g} USDT replay: {instrument!r}")
            if float(row["target_notional_usdt"]) != target:
                raise StudyValidationError(f"target notional mismatch in {target:g} USDT replay")
            row_counts[instrument] = row_counts.get(instrument, 0) + 1
        if row_counts != capture_counts:
            raise StudyValidationError(f"per-instrument replay counts do not match capture for {target:g} USDT")
        replay_groups.add(target)
        replay_checks.append({"target_notional_usdt": target, "rows": len(rows)})

    if replay_groups != set(notionals):
        raise StudyValidationError("replay files do not cover every manifest target notional")

    summary_path = _check_hash(
        root, manifest["summary_path"], manifest["summary_sha256"], "summary CSV"
    )
    with summary_path.open(newline="", encoding="utf-8") as handle:
        summary_rows = list(csv.DictReader(handle))
    summary_groups = set()
    for row in summary_rows:
        key = (row["instrument"], float(row["target_notional_usdt"]))
        if key[0] not in instruments or key[1] not in notionals or key in summary_groups:
            raise StudyValidationError(f"unexpected or duplicate summary group: {key}")
        if int(row["snapshots"]) != capture_counts[key[0]]:
            raise StudyValidationError(f"summary snapshot count mismatch for {key}")
        summary_groups.add(key)
    expected_groups = {(instrument, target) for instrument in instruments for target in notionals}
    if summary_groups != expected_groups:
        raise StudyValidationError("summary CSV does not contain every instrument/notional group")

    report_path = root / "REPORT.md"
    if not report_path.is_file():
        raise StudyValidationError("missing study report: REPORT.md")

    return {
        "status": "valid",
        "study_id": manifest.get("study_id"),
        "snapshots": actual_snapshots,
        "snapshot_counts_by_instrument": capture_counts,
        "replays": replay_checks,
        "summary_groups": len(summary_groups),
        "hashes_verified": len(manifest.get("risk_specs", [])) + len(replay_checks) + 2,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study_dir", help="path to one completed study directory")
    args = parser.parse_args(argv)
    try:
        result = validate_study(args.study_dir)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Study validation failed: {exc}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
