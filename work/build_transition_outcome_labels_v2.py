#!/usr/bin/env python3
"""Attach strict official NEXT_REACHED labels to frozen Transition V2 rows."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from core.transition_outcome_labels_v2 import label_from_official_closeout


def build(capture_dir: Path, closeout_path: Path, output_jsonl: Path) -> dict:
    closeouts = json.loads(closeout_path.read_text())["passports"]
    counts = Counter()
    reasons = Counter()
    stations = defaultdict(Counter)
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("w", encoding="utf-8") as output:
        for path in sorted(capture_dir.glob("*/evidence_bundle.json.gz")):
            counts["bundles"] += 1
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                bundle = json.load(stream)
            request = bundle.get("request") or {}
            station = str(request.get("station") or "UNKNOWN").upper()
            frozen = adapt_station_max_jump_bundle(bundle)
            if frozen.row is None:
                counts["adapter_rejected"] += 1
                reasons[frozen.reason_code] += 1
                stations[station]["adapter_rejected"] += 1
                continue
            counts["frozen"] += 1
            passport = closeouts.get(f"{station}|{frozen.row['market_date']}")
            if not isinstance(passport, dict):
                counts["label_rejected"] += 1
                reasons["LABEL_CLOSEOUT_MISSING"] += 1
                stations[station]["label_rejected"] += 1
                continue
            labelled = label_from_official_closeout(frozen.row, passport)
            if labelled.row is None:
                counts["label_rejected"] += 1
                reasons[labelled.reason_code] += 1
                stations[station]["label_rejected"] += 1
                continue
            counts["labelled"] += 1
            outcome = "next_reached_yes" if labelled.row["target_next_reached"] else "next_reached_no"
            counts[outcome] += 1
            stations[station]["labelled"] += 1
            stations[station][outcome] += 1
            output.write(json.dumps(labelled.row, sort_keys=True) + "\n")
    return {
        "schema_version": "transition_outcome_label_report_v2_v1",
        **counts,
        "reasons": dict(reasons.most_common()),
        "stations": {station: dict(values) for station, values in sorted(stations.items())},
        "output_jsonl": str(output_jsonl),
        "safety": {"paper_only": True, "shadow_only": True, "decision_influence": False},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("capture_dir", type=Path)
    parser.add_argument("--closeouts", type=Path, required=True)
    parser.add_argument("--output-jsonl", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.capture_dir, args.closeouts, args.output_jsonl)
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: report.get(key, 0) for key in (
        "bundles", "frozen", "labelled", "next_reached_yes", "next_reached_no",
        "adapter_rejected", "label_rejected",
    )}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
