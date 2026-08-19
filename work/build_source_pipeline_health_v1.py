#!/usr/bin/env python3
"""Build an honest, read-only health view of the Polymeteo source pipeline."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


SCHEMA_VERSION = "source_pipeline_health_report_v1"
CORE_SOURCE_NAMES = {"metar_pipeline", "metar_noaa"}
FALLBACK_SOURCE_NAMES = {"metar_avwx", "metar_checkwx"}
SAFETY = {
    "paper_only": True,
    "read_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _source_state(source: Mapping[str, Any]) -> str:
    status = str(source.get("status") or "missing").lower()
    mode = str(source.get("current_mode") or "").lower()
    failures = int(source.get("consecutive_failures") or 0)
    if status == "standby" or mode.startswith("inactive"):
        return "STANDBY"
    if status in {"failed", "down"} or failures > 0:
        return "DEGRADED"
    if status in {"stale", "partial", "missing"}:
        return "DEGRADED"
    return "HEALTHY"


def build_report(
    minute: Mapping[str, Any], authority: Mapping[str, Any], *, generated_at: str,
) -> dict[str, Any]:
    sources = minute.get("sources") if isinstance(minute.get("sources"), dict) else {}
    cities = minute.get("cities") if isinstance(minute.get("cities"), dict) else {}
    source_rows = {
        name: {
            "pipeline_status": _source_state(row),
            "runtime_status": row.get("status"),
            "mode": row.get("current_mode"),
            "age_seconds": row.get("age_seconds"),
            "consecutive_failures": int(row.get("consecutive_failures") or 0),
            "last_error": row.get("last_error"),
            "source_role": (
                "CORE" if name in CORE_SOURCE_NAMES else
                "FALLBACK" if name in FALLBACK_SOURCE_NAMES else
                "SUPPORTING"
            ),
            "critical_for_current_path": name in CORE_SOURCE_NAMES,
        }
        for name, row in sources.items() if isinstance(row, dict)
    }
    city_rows: dict[str, dict[str, Any]] = {}
    for station, row in cities.items():
        if not isinstance(row, dict):
            continue
        metar_age = row.get("metar_age_min")
        observation = (
            "MISSING" if metar_age is None else
            "STALE" if float(metar_age) >= 35 else "FRESH"
        )
        reliability = row.get("source_reliability_score")
        city_rows[str(station)] = {
            "runtime_poll_status": str(row.get("status") or "missing").upper(),
            "weather_observation_status": observation,
            "observation_alert_class": (
                "OBSERVATION_MISSING" if observation == "MISSING" else
                "OBSERVATION_AGED" if observation == "STALE" else "CURRENT"
            ),
            "metar_age_min": metar_age,
            "source_quality_grade": row.get("source_quality_grade"),
            "source_reliability_status": (
                "UNKNOWN" if reliability is None else
                "WEAK" if float(reliability) <= 0 else "MEASURED"
            ),
            "source_reliability_score": reliability,
            "source_verification_ready": row.get("source_verification_ready") is True,
        }

    authority_rows = authority.get("rows") if isinstance(authority.get("rows"), list) else []
    authority_counts: dict[str, int] = {}
    unauthorized_surface = []
    for row in authority_rows:
        if not isinstance(row, dict):
            continue
        verdict = str(row.get("verdict") or "NO_EVIDENCE")
        authority_counts[verdict] = authority_counts.get(verdict, 0) + 1
        receipt = row.get("source_authority") if isinstance(row.get("source_authority"), dict) else {}
        if receipt.get("operational_only_source_controls_probability_surface") is True:
            unauthorized_surface.append({
                "station": receipt.get("market_station") or receipt.get("settlement_station"),
                "city": row.get("city"),
                "authorized_max_c": receipt.get("authorized_max_c"),
                "operational_max_c": receipt.get("operational_max_c"),
            })

    degraded_core = [
        name for name, row in source_rows.items()
        if row["source_role"] == "CORE" and row["pipeline_status"] != "HEALTHY"
    ]
    degraded_fallback = [
        name for name, row in source_rows.items()
        if row["source_role"] == "FALLBACK" and row["pipeline_status"] != "HEALTHY"
    ]
    stale_cities = [station for station, row in city_rows.items() if row["weather_observation_status"] != "FRESH"]
    weak_cities = [station for station, row in city_rows.items() if row["source_reliability_status"] == "WEAK"]
    core_path_status = "CORE_UNHEALTHY" if degraded_core else "CORE_HEALTHY"
    redundancy_status = "REDUNDANCY_DEGRADED" if degraded_fallback else "REDUNDANCY_HEALTHY"
    if degraded_core:
        decision_status = "DECISION_BLOCKED_CORE_SOURCE"
        status = "CORE_UNHEALTHY"
    elif unauthorized_surface:
        decision_status = "AUTHORITY_QUARANTINES_PRESENT"
        status = "CORE_HEALTHY_WITH_WARNINGS"
    else:
        decision_status = "READY_NO_SOURCE_BLOCK"
        status = (
            "CORE_HEALTHY_WITH_WARNINGS"
            if degraded_fallback or stale_cities else "CORE_HEALTHY"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at,
        "status": status,
        "core_path_status": core_path_status,
        "redundancy_status": redundancy_status,
        "decision_status": decision_status,
        "runtime_poll_status": str(minute.get("overall_status") or "missing").upper(),
        "sources": source_rows,
        "cities": city_rows,
        "settlement_authority": {
            "verdict_counts": authority_counts,
            "operational_surface_conflicts": unauthorized_surface,
        },
        "summary": {
            "cities_total": len(city_rows),
            "degraded_core_sources": degraded_core,
            "degraded_fallback_sources": degraded_fallback,
            "stale_or_missing_observation_cities": stale_cities,
            "weak_reliability_cities": weak_cities,
            "operational_surface_conflict_count": len(unauthorized_surface),
            "authority_quarantined_stations": [
                row["station"] for row in unauthorized_surface if row.get("station")
            ],
        },
        "semantics": {
            "runtime_fresh_does_not_imply_observation_fresh": True,
            "observation_fresh_does_not_imply_settlement_authorized": True,
            "fallback_degradation_is_visible_even_when_primary_works": True,
            "observation_aged_is_not_an_api_failure": True,
            "authority_quarantine_is_not_a_global_runtime_failure": True,
            "decision_blocked_requires_core_failure_or_candidate_specific_quarantine": True,
            "report_grants_money_authority": False,
        },
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minute", type=Path, required=True)
    parser.add_argument("--authority", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    now = datetime.now(timezone.utc).isoformat()
    report = build_report(read_json(args.minute), read_json(args.authority), generated_at=now)
    atomic_json(args.output, report)
    print(json.dumps({"status": report["status"], **report["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
