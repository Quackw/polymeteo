#!/usr/bin/env python3
"""Join paired Transition V2 shadows to strict official outcomes."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from core.transition_shadow_observer_v1 import canonical
from analysis.transition_shadow_outcome_evaluation_v1 import evaluate_shadow_outcome


def rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    result = []
    for line in path.open(encoding="utf-8"):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            result.append(value)
    return result


def append(path: Path, values: list[dict]) -> int:
    if not values:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    with os.fdopen(fd, "ab") as stream:
        for value in values:
            stream.write((canonical(value) + "\n").encode())
        stream.flush(); os.fsync(stream.fileno())
    return len(values)


def atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(value, indent=2, sort_keys=True) + "\n")
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)


def build(*, observations: Path, captures: Path, closeouts: Path,
          journal: Path, report: Path) -> dict:
    receipts = [row for row in rows(observations) if row.get("status") == "SCORED"]
    previous = rows(journal)
    completed = {row.get("shadow_observation_id") for row in previous}
    passports = (json.loads(closeouts.read_text()).get("passports") or {})
    pending, new, rejected = [], [], []
    for receipt in receipts:
        if receipt.get("shadow_observation_id") in completed:
            continue
        request_id = str(receipt.get("source_request_id") or "")
        bundle_path = captures / request_id / "evidence_bundle.json.gz"
        if not bundle_path.exists():
            rejected.append({"receipt": receipt, "reason_code": "SOURCE_BUNDLE_NOT_FOUND"})
            continue
        with gzip.open(bundle_path, "rt", encoding="utf-8") as source:
            bundle = json.load(source)
        adapted = adapt_station_max_jump_bundle(bundle)
        if adapted.row is None:
            rejected.append({"receipt": receipt, "reason_code": adapted.reason_code})
            continue
        key = f"{adapted.row['station']}|{adapted.row['market_date']}"
        evaluation = evaluate_shadow_outcome(receipt, adapted.row, passports.get(key))
        if evaluation["status"] == "WAITING":
            pending.append(evaluation)
        elif evaluation["status"] == "LABELLED":
            new.append(evaluation)
        else:
            rejected.append(evaluation)
    append(journal, new)
    all_evaluations = previous + new
    model = defaultdict(lambda: {"brier": [], "log_loss": [], "correct": 0})
    for evaluation in all_evaluations:
        for score in evaluation.get("model_scores") or []:
            bucket = model[score["model_role"]]
            bucket["brier"].append(float(score["brier"]))
            bucket["log_loss"].append(float(score["log_loss"]))
            bucket["correct"] += bool(score["classification_correct_at_0_5_diagnostic_only"])
    metrics = {}
    for role, values in sorted(model.items()):
        count = len(values["brier"])
        metrics[role] = {
            "transition_count": count,
            "mean_brier": sum(values["brier"]) / count,
            "mean_log_loss": sum(values["log_loss"]) / count,
            "diagnostic_accuracy_at_0_5": values["correct"] / count,
        }
    independent = len({
        (row.get("station"), row.get("market_date")) for row in all_evaluations
    })
    result = {
        "schema_version": "transition_shadow_outcome_report_v1",
        "scored_receipt_count": len(receipts),
        "labelled_transition_count": len(all_evaluations),
        "independent_station_day_count": independent,
        "waiting_official_outcome_count": len(pending),
        "rejected_count": len(rejected),
        "new_labelled_count": len(new),
        "model_metrics": metrics,
        "comparison_verdict": "PARTIAL" if independent >= 20 else "NO_EVIDENCE_LT_20_INDEPENDENT_CLOSES",
        "promotion_allowed": False,
        "waiting": pending,
        "rejections": rejected,
        "safety": {"paper_only": True, "shadow_only": True, "decision_influence": False, "economic_eligible": False},
    }
    atomic(report, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--captures", type=Path, required=True)
    parser.add_argument("--closeouts", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = build(**vars(args))
    print(json.dumps({k: result[k] for k in ("scored_receipt_count", "labelled_transition_count", "independent_station_day_count", "waiting_official_outcome_count", "new_labelled_count", "comparison_verdict")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
