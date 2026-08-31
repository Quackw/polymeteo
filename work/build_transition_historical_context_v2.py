#!/usr/bin/env python3
"""Build historical context sidecars and a date-only split manifest."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_historical_context_v2 import build_daily_profiles, context_for_row
from core.transition_dataset_v2 import parse_time


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labelled", type=Path, required=True)
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--split", type=Path, required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.labelled.open() if line.strip()]
    profiles = build_daily_profiles(rows)
    contexts = [context_for_row(row, profiles) for row in rows]
    context_by_id = {context["dataset_row_id"]: context for context in contexts}
    with args.contexts.open("w", encoding="utf-8") as output:
        for context in contexts:
            output.write(json.dumps(context, sort_keys=True) + "\n")
    dates = sorted({str(row["market_date"]) for row in rows})
    validation_dates = dates[-3:] if len(dates) >= 4 else []
    train_dates = [value for value in dates if value not in validation_dates]
    validation_candidates = [row for row in rows if row["market_date"] in validation_dates]
    validation_start = min(
        (parse_time(row["decision_at_utc"]) for row in validation_candidates),
        default=None,
    )
    train_candidates = [row for row in rows if row["market_date"] in train_dates]
    train_clock_eligible = [
        row for row in train_candidates
        if validation_start is not None
        and parse_time(row.get("label_known_at_utc")) is not None
        and parse_time(row["label_known_at_utc"]) < validation_start
    ]
    train_rows = [
        row for row in train_clock_eligible
        if context_by_id[row["dataset_row_id"]]["status"] == "PROVEN"
    ]
    validation_rows = [
        row for row in validation_candidates
        if context_by_id[row["dataset_row_id"]]["status"] == "PROVEN"
    ]
    split = {
        "schema_version": "transition_temporal_split_v2_v1",
        "validation_start_utc": validation_start.isoformat() if validation_start else None,
        "train_dataset_row_ids": [row["dataset_row_id"] for row in train_rows],
        "validation_dataset_row_ids": [row["dataset_row_id"] for row in validation_rows],
        "train_candidate_count": len(train_candidates),
        "train_eligible_count": len(train_rows),
        "train_late_label_excluded_count": len(train_candidates) - len(train_clock_eligible),
        "train_no_history_excluded_count": len(train_clock_eligible) - len(train_rows),
        "validation_count": len(validation_rows),
        "validation_candidate_count": len(validation_candidates),
        "validation_no_history_excluded_count": len(validation_candidates) - len(validation_rows),
        "rule": "market_date_split_and_train_label_known_before_first_validation_decision",
    }
    args.split.write_text(json.dumps(split, indent=2, sort_keys=True) + "\n")
    by_station = defaultdict(Counter)
    for context in contexts:
        by_station[context["station"]][context["status"]] += 1
    report = {
        "schema_version": "transition_historical_context_report_v2_v1",
        "labelled_rows": len(rows),
        "daily_profiles": len(profiles),
        "context_proven_rows": sum(c["status"] == "PROVEN" for c in contexts),
        "no_prior_history_rows": sum(c["status"] != "PROVEN" for c in contexts),
        "train_dates": train_dates,
        "validation_dates": validation_dates,
        "split_rule": "global_market_date_last_3_dates_validation",
        "validation_start_utc": split["validation_start_utc"],
        "train_candidate_count": split["train_candidate_count"],
        "train_eligible_count": split["train_eligible_count"],
        "train_late_label_excluded_count": split["train_late_label_excluded_count"],
        "train_no_history_excluded_count": split["train_no_history_excluded_count"],
        "validation_count": split["validation_count"],
        "validation_candidate_count": split["validation_candidate_count"],
        "validation_no_history_excluded_count": split["validation_no_history_excluded_count"],
        "station_status": {station: dict(counts) for station, counts in sorted(by_station.items())},
        "safety": {"paper_only": True, "shadow_only": True, "decision_influence": False},
    }
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: report[key] for key in (
        "labelled_rows", "daily_profiles", "context_proven_rows",
        "no_prior_history_rows", "train_dates", "validation_dates",
        "train_eligible_count", "train_late_label_excluded_count", "validation_count",
    )}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
