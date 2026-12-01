#!/usr/bin/env python3
"""Build one immutable read-only Transition V2 frozen evidence checkpoint."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis.transition_calibration_frozen_report_v1 import build_frozen_checkpoint


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probability-receipts", type=Path, required=True)
    parser.add_argument("--outcomes", type=Path, required=True)
    parser.add_argument("--edge-records", type=Path, required=True)
    parser.add_argument("--eligibility-records", type=Path, required=True)
    parser.add_argument("--latency-records", type=Path, required=True)
    parser.add_argument("--runtime-report", type=Path, required=True)
    parser.add_argument("--calibration-manifest", type=Path, default=ROOT / "config/transition_calibration_manifest_v1.json")
    parser.add_argument("--fee-contract", type=Path, default=ROOT / "config/transition_v2_execution_observation_v1.json")
    parser.add_argument("--dataset-cutoff-utc", required=True)
    parser.add_argument("--runtime-identity", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inputs = {
        "probability_receipts": args.probability_receipts,
        "outcomes": args.outcomes,
        "edge_records": args.edge_records,
        "eligibility_records": args.eligibility_records,
        "latency_records": args.latency_records,
        "runtime_report": args.runtime_report,
        "calibration_manifest": args.calibration_manifest,
        "fee_contract": args.fee_contract,
    }
    runtime = read_json(args.runtime_report)
    canary = runtime.get("canary") if isinstance(runtime.get("canary"), dict) else {}
    canary_counters = []
    for name in ("canary_1", "canary_2"):
        row = canary.get(name) if isinstance(canary.get(name), dict) else {}
        counters = row.get("mutation_counters")
        if isinstance(counters, dict):
            canary_counters.append(counters)
    merged_counters = {}
    for counters in canary_counters:
        for name, value in counters.items():
            merged_counters[name] = max(int(value), int(merged_counters.get(name, 0)))
    report = build_frozen_checkpoint(
        read_jsonl(args.probability_receipts),
        read_jsonl(args.outcomes),
        read_jsonl(args.edge_records),
        read_jsonl(args.eligibility_records),
        read_jsonl(args.latency_records),
        read_json(args.calibration_manifest),
        read_json(args.fee_contract),
        dataset_cutoff_utc=args.dataset_cutoff_utc,
        source_manifest={
            "runtime_identity": args.runtime_identity,
            "input_sha256": {name: sha256(path) for name, path in inputs.items()},
        },
        runtime_safety={
            "economic_action": runtime.get("economic_action") or canary.get("economic_action"),
            "mutation_counters": runtime.get("mutation_counters") or merged_counters,
            "canary_status": canary.get("status"),
            "failed_natural_events": canary.get("failed_natural_events"),
        },
    )
    atomic_write(args.output, report)
    print(json.dumps({
        "checkpoint_id": report["checkpoint_id"],
        "checkpoint_status": report["checkpoint_status"],
        "coverage": report["coverage"],
        "mutation_counters_all_zero": report["runtime_safety"]["mutation_counters_all_zero"],
        "economic_authority": False,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
