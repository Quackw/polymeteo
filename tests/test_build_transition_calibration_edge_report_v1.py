from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def test_rebuild_command_writes_reconciled_non_economic_reports(tmp_path):
    receipts = tmp_path / "receipts.jsonl"
    edges = tmp_path / "edges.jsonl"
    evaluation = tmp_path / "evaluation.jsonl"
    manifest = tmp_path / "manifest.json"
    calibration = tmp_path / "calibration.json"
    write_jsonl(receipts, [{
        "shadow_observation_id": "shadow-1", "status": "SCORED",
        "reason_code": "TWO_COMPARABLE_SHADOW_OUTPUTS", "dataset_row_id": "row-1",
        "station": "RKPK", "market_date": "2026-08-01", "probability_output_count": 2,
    }])
    write_jsonl(edges, [{
        "observation_id": "edge-1", "probability_observation_id": "shadow-1",
        "status": "WAITING", "reason_code": "FEE_UNKNOWN", "economic_action": "NONE",
    }])
    rows = []
    for day in range(1, 22):
        rows.append({
            "observation_id": f"obs-{day}", "station": f"S{day % 2}",
            "station_local_date": f"2026-07-{day:02d}",
            "decision_at_utc": f"2026-07-{day:02d}T10:00:00Z",
            "label_known_at_utc": f"2026-07-{day:02d}T23:00:00Z",
            "label": day % 2 == 0, "full_raw": 0.7, "simplified_raw": 0.6,
            "market_midpoint": 0.5,
        })
    write_jsonl(evaluation, rows)
    result = subprocess.run([
        sys.executable, str(ROOT / "work/build_transition_calibration_edge_report_v1.py"),
        "--probability-receipts", str(receipts), "--edge-records", str(edges),
        "--evaluation-rows", str(evaluation),
        "--dataset-cutoff-utc", "2026-08-22T12:00:00Z",
        "--manifest-output", str(manifest), "--calibration-output", str(calibration),
    ], cwd=ROOT, check=True, capture_output=True, text=True)
    summary = json.loads(result.stdout)
    assert summary["status_counts"]["WAITING"] == 1
    assert summary["economic_authority"] is False
    assert json.loads(manifest.read_text())["reconciliation"]["silent_drop_count"] == 0
    assert json.loads(calibration.read_text())["independent_station_day_count"] == 21

