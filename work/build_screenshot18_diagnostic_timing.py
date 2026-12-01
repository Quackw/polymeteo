#!/usr/bin/env python3
"""Reconstruct diagnostic-only causal timing from frozen legacy weather.

This tool is deliberately outside the strict settlement-aligned v12 lane.  It
uses only the operational station observation stored beside each historical
book, evaluates it with the existing aviation-weather core, and combines it
with the peak profile that was already published before the decision.  No
official result or later observation is read.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis.aviation_weather_decision import (  # noqa: E402
    AviationWeatherSnapshot,
    evaluate_aviation_weather,
)
from core.peak_timing_advisory import build_peak_timing_advisory  # noqa: E402
from work.build_airport_degree_transition_shadow_v1 import atomic_json  # noqa: E402


SCHEMA_VERSION = "screenshot18_operational_diagnostic_timing_v1"


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _profile(
    profiles: Mapping[str, Any], station: str,
) -> dict[str, Any]:
    stations = profiles.get("stations")
    raw = stations.get(station) if isinstance(stations, Mapping) else None
    if not isinstance(raw, Mapping):
        return {}
    source_window = profiles.get("source_window")
    source_end = (
        source_window.get("end_local_date")
        if isinstance(source_window, Mapping)
        else None
    )
    return {
        **dict(raw),
        "profile_basis": "city_history",
        "source_end_local_date": raw.get("source_end_local_date") or source_end,
        "profile_generated_at_utc": (
            raw.get("profile_generated_at_utc")
            or profiles.get("generated_at_utc")
        ),
        "official_clean": bool(
            profiles.get("profiles_are_official_clean") is True
            and raw.get("official_clean", True) is True
        ),
    }


def reconstruct_row(
    atomic: Mapping[str, Any], profiles: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    provenance = atomic.get("historical_replay_provenance")
    if not isinstance(provenance, Mapping):
        return None, "historical_replay_provenance_missing"
    if (
        provenance.get("replay_source_mode")
        != "legacy_operational_diagnostic"
        or provenance.get("diagnostic_only") is not True
        or provenance.get("strict_settlement_source_aligned") is not False
    ):
        return None, "not_operational_diagnostic_input"
    context = provenance.get("diagnostic_operational_weather_context")
    if not isinstance(context, Mapping):
        return None, "diagnostic_operational_weather_context_missing"
    events = [row for row in atomic.get("events") or [] if isinstance(row, Mapping)]
    if len(events) != 1:
        return None, "single_event_contract_missing"
    event = events[0]
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    if (
        not station
        or not local_date
        or str(context.get("icao") or "").upper() != station
        or str(context.get("local_date") or "") != local_date
    ):
        return None, "station_date_mismatch"
    capture = _time(atomic.get("captured_at_utc") or atomic.get("generated_at_utc"))
    cutoff = _time(
        provenance.get("causal_weather_captured_at_utc")
        or context.get("source_snapshot_utc")
    )
    if capture is None or cutoff is None:
        return None, "decision_or_source_cutoff_missing"
    if cutoff > capture:
        return None, "weather_future_leakage"
    profile = _profile(profiles, station)
    if not profile:
        return None, "causal_station_peak_profile_missing"
    generated = _time(profile.get("profile_generated_at_utc"))
    if generated is None or generated > cutoff:
        return None, "peak_profile_future_leakage"

    source_row = {
        "icao": station,
        "city": event.get("city") or station,
        "local_date": local_date,
        "captured_at_utc": capture.isoformat(),
        "weather_facts": dict(context),
    }
    snapshot = AviationWeatherSnapshot.from_mapping(source_row)
    decision = evaluate_aviation_weather(snapshot).to_dict()
    physical_context = {
        **dict(context),
        "fifth_layer_verdict": decision.get("verdict"),
        "current_temp_c": snapshot.current_temp_c,
        "observed_max_c": snapshot.observed_max_c,
    }
    try:
        timing = build_peak_timing_advisory(
            icao=station,
            settlement_station=station,
            city=str(event.get("city") or station),
            local_date=local_date,
            as_of_utc=capture,
            source_cutoff_utc=cutoff,
            historical_profile=profile,
            physical_context=physical_context,
        )
    except ValueError:
        return None, "peak_timing_build_failed"
    if timing.get("profile_basis") != "city_history":
        return None, "causal_station_peak_profile_rejected"
    timing.update({
        "fifth_layer_verdict": decision.get("verdict"),
        "fifth_layer_confidence": decision.get("confidence"),
        "fifth_layer_available_variable_groups": decision.get(
            "available_variable_groups"
        ),
        "fifth_layer_missing_variables": decision.get("missing_variables"),
        "diagnostic_only": True,
        "strict_settlement_source_aligned": False,
        "reconstructed_from_frozen_operational_weather": True,
        "official_result_used": False,
        "decision_influence": False,
        "orders_allowed": False,
        "telegram_allowed": False,
    })
    return timing, None


def build(
    atomic_dir: Path, profiles_path: Path,
) -> dict[str, Any]:
    profiles = _read_json(profiles_path)
    rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    for path in sorted(atomic_dir.rglob("*.json")):
        atomic = _read_json(path)
        if not isinstance(atomic.get("events"), list):
            continue
        row, reason = reconstruct_row(atomic, profiles)
        if row is not None:
            row["diagnostic_atomic_path"] = str(path)
            rows.append(row)
        elif reason != "not_operational_diagnostic_input":
            rejected[reason or "unknown"] = rejected.get(reason or "unknown", 0) + 1
    rows.sort(key=lambda row: (str(row.get("as_of_utc") or ""), str(row.get("station") or "")))
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": rows,
        "row_count": len(rows),
        "case_count": len({
            (str(row.get("station") or ""), str(row.get("local_date") or ""))
            for row in rows
        }),
        "rejected_reason_counts": dict(sorted(rejected.items())),
        "interpretation": (
            "Diagnostic recovery only; not strict v12 evidence and not forward proof."
        ),
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "official_result_used": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic-dir", type=Path, required=True)
    parser.add_argument(
        "--profiles", type=Path, default=ROOT / "config/peak_timing_profiles.json"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.atomic_dir, args.profiles)
    atomic_json(args.output, report)
    print(json.dumps({
        "rows": report["row_count"],
        "cases": report["case_count"],
        "rejected": report["rejected_reason_counts"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
