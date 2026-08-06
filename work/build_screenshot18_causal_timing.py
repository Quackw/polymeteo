#!/usr/bin/env python3
"""Build strict causal timing rows for source-aligned screenshot replay.

Only the station peak profile and weather fields frozen in an exported atomic
snapshot are used.  Official outcomes and observations published after the
decision are deliberately unavailable to this tool.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.peak_timing_advisory import build_peak_timing_advisory  # noqa: E402
from work.build_airport_degree_transition_shadow_v1 import atomic_json  # noqa: E402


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


def _profile(profiles: Mapping[str, Any], station: str) -> dict[str, Any]:
    stations = profiles.get("stations")
    raw = stations.get(station) if isinstance(stations, Mapping) else None
    if not isinstance(raw, Mapping):
        return {}
    source_window = profiles.get("source_window")
    source_end = (
        source_window.get("end_local_date")
        if isinstance(source_window, Mapping) else None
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
        provenance.get("replay_source_mode") != "strict_settlement_aligned"
        or provenance.get("strict_settlement_source_aligned") is not True
        or provenance.get("diagnostic_only") is not False
    ):
        return None, "not_strict_source_aligned_input"
    events = [row for row in atomic.get("events") or [] if isinstance(row, Mapping)]
    if len(events) != 1:
        return None, "single_event_contract_missing"
    event = events[0]
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    capture = _time(atomic.get("captured_at_utc") or atomic.get("generated_at_utc"))
    cutoff = _time(
        provenance.get("causal_weather_captured_at_utc")
        or provenance.get("causal_weather_observed_at_utc")
    )
    if not station or not local_date or capture is None or cutoff is None:
        return None, "station_date_or_cutoff_missing"
    if cutoff > capture:
        return None, "weather_future_leakage"
    profile = _profile(profiles, station)
    if not profile:
        return None, "causal_station_peak_profile_missing"
    generated = _time(profile.get("profile_generated_at_utc"))
    source_end = str(profile.get("source_end_local_date") or "")
    if generated is None or generated > cutoff:
        return None, "peak_profile_future_leakage"
    if source_end and source_end >= local_date:
        return None, "peak_profile_source_window_not_causal"
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    running_max = weather.get("running_daily_max_c")
    current_temp = weather.get("current_temp_c")
    if running_max is None:
        return None, "running_daily_max_missing"
    physical_context = {
        "current_temp_c": current_temp,
        "observed_max_c": running_max,
        "fifth_layer_verdict": "INSUFFICIENT_VARIABLES",
        "strict_source_aligned": True,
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
        "strict_settlement_source_aligned": True,
        "diagnostic_only": False,
        "reconstructed_from_frozen_source_aligned_weather": True,
        "weather_variable_scope": "current_and_running_max_only",
        "official_result_used": False,
        "decision_influence": False,
        "orders_allowed": False,
        "telegram_allowed": False,
    })
    return timing, None


def build(atomic_dir: Path, profiles_path: Path) -> dict[str, Any]:
    profiles = _read_json(profiles_path)
    rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    for path in sorted(atomic_dir.rglob("*.json")):
        atomic = _read_json(path)
        if not isinstance(atomic.get("events"), list):
            continue
        row, reason = reconstruct_row(atomic, profiles)
        if row is not None:
            row["causal_atomic_path"] = str(path)
            rows.append(row)
        elif reason != "not_strict_source_aligned_input":
            rejected[reason or "unknown"] = rejected.get(reason or "unknown", 0) + 1
    rows.sort(key=lambda row: (str(row.get("as_of_utc") or ""), str(row.get("station") or "")))
    return {
        "schema_version": "screenshot18_strict_causal_timing_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": rows,
        "row_count": len(rows),
        "case_count": len({
            (str(row.get("station") or ""), str(row.get("local_date") or ""))
            for row in rows
        }),
        "rejected_reason_counts": dict(sorted(rejected.items())),
        "safety": {
            "paper_only": True, "shadow_only": True, "decision_influence": False,
            "official_result_used": False, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic-dir", type=Path, required=True)
    parser.add_argument("--profiles", type=Path, default=ROOT / "config/peak_timing_profiles.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.atomic_dir, args.profiles)
    atomic_json(args.output, report)
    print(json.dumps({
        "rows": report["row_count"], "cases": report["case_count"],
        "rejected": report["rejected_reason_counts"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
