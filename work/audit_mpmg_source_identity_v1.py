#!/usr/bin/env python3
"""Reproduce the MPMG Transition V2 source-identity failure read-only."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def audit(paths: Iterable[Path], station: str = "MPMG") -> dict[str, Any]:
    target = station.upper()
    cases: list[dict[str, Any]] = []
    archive_signature: dict[str, Counter[str]] = defaultdict(Counter)
    for path in paths:
        bundle = _load(path)
        request = bundle.get("request") or {}
        request_station = str(request.get("station") or "").upper()
        validation = bundle.get("validation") or {}
        reasons = [str(value) for value in validation.get("reasons") or []]
        for reason in reasons:
            archive_signature[reason][request_station] += 1
        if request_station != target:
            continue
        atomic = bundle.get("atomic_probability_passport") or {}
        matching = [
            event for event in atomic.get("events") or []
            if str(event.get("icao") or "").upper() == target
            and str(event.get("local_date") or "") == str(request.get("local_date") or "")
        ]
        event = matching[0] if len(matching) == 1 else {}
        weather = event.get("weather") or {}
        roles = event.get("ladder_roles") or {}
        exact_next = roles.get("higher_step_1_yes") or {}
        source_missing = [str(value) for value in event.get("source_missing") or []]
        if len(matching) == 0:
            reason_code = "ZERO_STATION_DATE_EVENTS"
        elif len(matching) > 1:
            reason_code = "AMBIGUOUS_STATION_DATE_EVENTS"
        elif "model_values" in source_missing:
            reason_code = "MODEL_VALUES_NEVER_CAPTURED"
        elif event.get("source_status") != "complete":
            reason_code = "OTHER_INCOMPLETE_SOURCE_EVENT"
        else:
            reason_code = "CAUSAL_EVENT_COMPLETE"
        cases.append({
            "request_id": request.get("request_id"),
            "local_date": request.get("local_date"),
            "observed_at_utc": request.get("observed_at_utc"),
            "captured_at_utc": request.get("captured_at_utc"),
            "station": request_station,
            "timezone": weather.get("station_timezone") or "America/Panama",
            "market_unit": request.get("market_unit"),
            "native_unit": request.get("native_unit"),
            "previous_max": request.get("previous_max_native"),
            "new_max": request.get("new_max_native"),
            "matching_event_count": len(matching),
            "capture_generation_id": atomic.get("capture_generation_id"),
            "event_generation_id": event.get("capture_generation_id"),
            "event_source_missing": source_missing or list(atomic.get("source_missing") or []),
            "exact_next_token_id": exact_next.get("token_id"),
            "ladder_target_count": (bundle.get("ladder_summary") or {}).get("targets"),
            "capture_attempt_count": len(bundle.get("capture_attempts") or []),
            "reason_code": reason_code,
            "causal_usable": validation.get("status") == "PROVEN",
        })
    reasons = Counter(case["reason_code"] for case in cases)
    return {
        "schema_version": "mpmg_source_identity_audit_v1",
        "station": target,
        "bundle_count": len(cases),
        "usable_count": sum(bool(case["causal_usable"]) for case in cases),
        "reason_codes": dict(sorted(reasons.items())),
        "zero_event_count": reasons["ZERO_STATION_DATE_EVENTS"],
        "ambiguous_event_count": reasons["AMBIGUOUS_STATION_DATE_EVENTS"],
        "cases": cases,
        "archive_wide_signature": {
            reason: dict(sorted(counts.items()))
            for reason, counts in sorted(archive_signature.items())
            if reason in {
                "atomic_event_source_incomplete",
                "exact_station_date_event_missing_or_duplicate",
            }
        },
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "validator_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("capture_dir", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--station", default="MPMG")
    args = parser.parse_args()
    report = audit(
        sorted(args.capture_dir.glob("*/evidence_bundle.json.gz")),
        station=args.station,
    )
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: report[key] for key in (
        "bundle_count", "usable_count", "reason_codes",
        "zero_event_count", "ambiguous_event_count",
    )}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
