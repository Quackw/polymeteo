#!/usr/bin/env python3
"""Build an all-station causal readiness matrix for Transition Trading V2."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from analysis.transition_feature_coverage_v2 import audit_dataset_row


GROUPS = {
    "forecast": {"forecast_tmax", "forecast_range", "forecast_age", "forecast_minus_observed", "model_disagreement"},
    "weather": {"cloud", "precipitation", "wind"},
    "heating": {"local_time", "recent_temperature_sequence", "heating_velocity", "heating_acceleration", "time_since_last_high", "number_of_recent_highs"},
    "timing": {"time_to_peak", "position_in_peak_window"},
    "city_passport": {"city_passport_features"},
    "history": {"historical_plateau_context", "historical_reheat_context", "historical_reversal_context"},
}


def build(capture_dir: Path) -> dict[str, Any]:
    stations: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "bundles": 0, "causal_rows": 0, "labels": 0,
        "rejections": Counter(), "groups": {name: Counter() for name in GROUPS},
    })
    for path in sorted(capture_dir.glob("*/evidence_bundle.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            bundle = json.load(stream)
        station = str((bundle.get("request") or {}).get("station") or "UNKNOWN").upper()
        item = stations[station]
        item["bundles"] += 1
        result = adapt_station_max_jump_bundle(bundle)
        if result.row is None:
            item["rejections"][result.reason_code] += 1
            continue
        item["causal_rows"] += 1
        if result.row.get("status") == "LABELLED":
            item["labels"] += 1
        coverage = audit_dataset_row(result.row)["feature_status"]
        for group, names in GROUPS.items():
            complete = all(coverage[name]["status"] == "PROVEN" for name in names)
            item["groups"][group]["complete" if complete else "incomplete"] += 1
    rows = []
    for station, item in sorted(stations.items()):
        causal = item["causal_rows"]
        group_rows = {}
        for group, counts in item["groups"].items():
            complete = counts["complete"]
            group_rows[group] = {
                "complete_rows": complete,
                "coverage_pct": round(100 * complete / causal, 1) if causal else 0.0,
            }
        if causal == 0:
            status = "SOURCE_CHAIN_BLOCKED"
        elif item["labels"] == 0:
            status = "CAUSAL_ROWS_PENDING_LABELS"
        elif not all(value["complete_rows"] == causal for value in group_rows.values()):
            status = "FEATURES_INCOMPLETE"
        else:
            status = "READY_FOR_P_NEXT_BASELINE"
        rows.append({
            "station": station,
            "bundle_count": item["bundles"],
            "causal_row_count": causal,
            "labelled_row_count": item["labels"],
            "status": status,
            "groups": group_rows,
            "rejections": dict(item["rejections"].most_common()),
        })
    return {
        "schema_version": "transition_city_readiness_v2_v1",
        "station_count": len(rows),
        "ready_station_count": sum(row["status"] == "READY_FOR_P_NEXT_BASELINE" for row in rows),
        "status_counts": dict(Counter(row["status"] for row in rows)),
        "stations": rows,
        "safety": {"paper_only": True, "shadow_only": True, "decision_influence": False},
    }


def markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Transition Trading V2 — city readiness", "",
        f"Stations: **{report['station_count']}**; ready: **{report['ready_station_count']}**.", "",
        "| Station | Bundles | Causal | Labels | Forecast | Weather | Heating | Timing | Passport | History | Status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in report["stations"]:
        groups = row["groups"]
        lines.append(
            f"| {row['station']} | {row['bundle_count']} | {row['causal_row_count']} | {row['labelled_row_count']} | "
            f"{groups['forecast']['coverage_pct']}% | {groups['weather']['coverage_pct']}% | "
            f"{groups['heating']['coverage_pct']}% | {groups['timing']['coverage_pct']}% | "
            f"{groups['city_passport']['coverage_pct']}% | {groups['history']['coverage_pct']}% | {row['status']} |"
        )
    lines += ["", "Read-only diagnostic. No trading authority or decision influence.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("capture_dir", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.capture_dir)
    args.json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    args.markdown.write_text(markdown(report))
    print(json.dumps({key: report[key] for key in ("station_count", "ready_station_count", "status_counts")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
