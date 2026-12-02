import csv
import gzip
import hashlib
import json

import pytest

from tools.validate_orderbook_study import StudyValidationError, validate_study


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def make_study(root):
    (root / "risk_specs").mkdir()
    (root / "results").mkdir()
    spec_paths = {}
    for instrument in ("BTC-USDT-SWAP", "ETH-USDT-SWAP"):
        spec = root / "risk_specs" / f"{instrument}_isolated_risk_spec.json"
        spec.write_text(json.dumps({"instrument": instrument}) + "\n", encoding="utf-8")
        spec_paths[instrument] = spec

    capture = root / "capture.jsonl.gz"
    snapshots = [
        {"instrument": "BTC-USDT-SWAP", "exchange_ts_ms": 1},
        {"instrument": "ETH-USDT-SWAP", "exchange_ts_ms": 2},
    ]
    with gzip.open(capture, "wt", encoding="utf-8") as handle:
        for item in snapshots:
            handle.write(json.dumps(item) + "\n")

    replay_files = []
    summary_rows = []
    for target in (100.0, 500.0):
        replay = root / "results" / f"replay_{target:g}_usdt.csv"
        replay_rows = [
            {"instrument": instrument, "target_notional_usdt": target}
            for instrument in ("BTC-USDT-SWAP", "ETH-USDT-SWAP")
        ]
        write_csv(replay, replay_rows)
        replay_files.append({
            "target_notional_usdt": target,
            "path": str(replay.relative_to(root)),
            "rows": 2,
            "sha256": sha256(replay),
        })
        for instrument in ("BTC-USDT-SWAP", "ETH-USDT-SWAP"):
            summary_rows.append({
                "instrument": instrument,
                "target_notional_usdt": target,
                "snapshots": 1,
            })

    summary = root / "results" / "summary.csv"
    write_csv(summary, summary_rows)
    (root / "REPORT.md").write_text("# Study report\n", encoding="utf-8")
    manifest = {
        "study_id": "test-study",
        "status": "complete",
        "instruments": ["BTC-USDT-SWAP", "ETH-USDT-SWAP"],
        "captured_instruments": ["BTC-USDT-SWAP", "ETH-USDT-SWAP"],
        "snapshot_count": 2,
        "snapshot_counts_by_instrument": {"BTC-USDT-SWAP": 1, "ETH-USDT-SWAP": 1},
        "notionals_usdt": [100.0, 500.0],
        "risk_specs": [
            {
                "instrument": instrument,
                "path": str(path.relative_to(root)),
                "sha256": sha256(path),
            }
            for instrument, path in spec_paths.items()
        ],
        "capture_path": "capture.jsonl.gz",
        "capture_sha256": sha256(capture),
        "replay_files": replay_files,
        "summary_path": "results/summary.csv",
        "summary_sha256": sha256(summary),
    }
    (root / "study_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def test_validate_study_accepts_consistent_artifacts(tmp_path):
    make_study(tmp_path)

    result = validate_study(tmp_path)

    assert result["status"] == "valid"
    assert result["snapshots"] == 2
    assert result["snapshot_counts_by_instrument"] == {
        "BTC-USDT-SWAP": 1,
        "ETH-USDT-SWAP": 1,
    }
    assert result["summary_groups"] == 4
    assert result["hashes_verified"] == 6


def test_validate_study_rejects_capture_hash_mismatch(tmp_path):
    manifest = make_study(tmp_path)
    manifest["capture_sha256"] = "0" * 64
    (tmp_path / "study_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(StudyValidationError, match="raw capture SHA-256 mismatch"):
        validate_study(tmp_path)


def test_validate_study_rejects_replay_row_count_mismatch(tmp_path):
    manifest = make_study(tmp_path)
    replay = tmp_path / manifest["replay_files"][0]["path"]
    write_csv(replay, [{"instrument": "BTC-USDT-SWAP", "target_notional_usdt": 100.0}])
    manifest["replay_files"][0]["sha256"] = sha256(replay)
    manifest["replay_files"][0]["rows"] = 1
    (tmp_path / "study_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(StudyValidationError, match="has 1 rows; expected 2"):
        validate_study(tmp_path)


def test_validate_study_rejects_artifact_path_traversal(tmp_path):
    manifest = make_study(tmp_path)
    manifest["capture_path"] = "../outside.gz"
    (tmp_path / "study_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(StudyValidationError, match="escapes study directory"):
        validate_study(tmp_path)
