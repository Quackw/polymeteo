#!/usr/bin/env python3
"""Rebuild frozen Transition Calibration/Edge V1 reports from JSONL evidence."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis.transition_calibration_observation_manifest_v1 import build_manifest
from core.transition_calibration_walk_forward_v1 import walk_forward


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open() if line.strip()]


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probability-receipts", type=Path, required=True)
    parser.add_argument("--edge-records", type=Path, required=True)
    parser.add_argument("--evaluation-rows", type=Path, required=True)
    parser.add_argument("--calibration-config", type=Path, default=ROOT / "config/transition_calibration_manifest_v1.json")
    parser.add_argument("--dataset-cutoff-utc", required=True)
    parser.add_argument("--runtime-identity", default="LOCAL_REBUILD")
    parser.add_argument("--manifest-output", type=Path, required=True)
    parser.add_argument("--calibration-output", type=Path, required=True)
    args = parser.parse_args()

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    calibration_config = json.loads(args.calibration_config.read_text())
    manifest = build_manifest(
        read_jsonl(args.probability_receipts), read_jsonl(args.edge_records),
        dataset_cutoff_utc=args.dataset_cutoff_utc,
        schema_versions={
            "probability": "transition_shadow_observation_v1",
            "edge": "transition_calibration_edge_observation_v1",
            "calibration": calibration_config["manifest_version"],
        },
        runtime_identity={
            "repository_head": head,
            "runtime": args.runtime_identity,
            "rebuild_at_utc": datetime.now(timezone.utc).isoformat(),
        },
    )
    calibration = walk_forward(read_jsonl(args.evaluation_rows), calibration_config)
    write_json(args.manifest_output, manifest)
    write_json(args.calibration_output, calibration)
    print(json.dumps({
        "manifest_id": manifest["manifest_id"],
        "observation_count": manifest["observation_count"],
        "status_counts": manifest["status_counts"],
        "calibration_observation_count": calibration["observation_count"],
        "independent_station_day_count": calibration["independent_station_day_count"],
        "economic_authority": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

