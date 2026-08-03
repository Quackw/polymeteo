"""Truthful, non-blocking health assessment for airport weather day state.

Health is deliberately separate from signal eligibility: incomplete rows are
preserved and reported, but a large stale snapshot can never be labelled OK.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

from core.peak_timing_advisory import ICAO_TIMEZONES, ZoneInfo


SCHEMA_VERSION = "weather_pipeline_health_v1"


def _time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _station_local_date(station: str, as_of: datetime) -> str:
    name = ICAO_TIMEZONES.get(station.upper())
    if not name or ZoneInfo is None:
        return as_of.date().isoformat()
    try:
        return as_of.astimezone(ZoneInfo(name)).date().isoformat()
    except Exception:
        return as_of.date().isoformat()


def _observation_time(row: Mapping[str, Any], metar: Mapping[str, Any]) -> datetime | None:
    for value in (
        metar.get("obs_dt"),
        metar.get("observation_utc"),
        metar.get("reportTime"),
        metar.get("report_time"),
        row.get("last_good_metar_at"),
        row.get("observation_utc"),
    ):
        parsed = _time(value)
        if parsed is not None:
            return parsed
    return None


def assess_day_state(
    rows: Mapping[str, Any],
    *,
    as_of_utc: Any = None,
    minimum_stations: int = 40,
    maximum_observation_age_minutes: float = 90.0,
) -> dict[str, Any]:
    """Measure whether weather facts are usable without discarding any row."""

    as_of = _time(as_of_utc) or datetime.now(timezone.utc)
    normalized = {
        str(station).strip().upper(): row
        for station, row in rows.items()
        if str(station).strip() and isinstance(row, Mapping)
    }
    counters = {
        "station_count": len(normalized),
        "date_aligned_count": 0,
        "observation_present_count": 0,
        "fresh_observation_count": 0,
        "current_temperature_count": 0,
        "running_max_count": 0,
        "temperature_phase_count": 0,
        "remaining_gain_count": 0,
    }
    missing: dict[str, list[str]] = {
        "date_alignment": [],
        "observation": [],
        "fresh_observation": [],
        "current_temperature": [],
        "running_max": [],
        "temperature_phase": [],
        "remaining_gain": [],
    }
    ages: dict[str, float] = {}

    for station, row in sorted(normalized.items()):
        metar = row.get("last_good_metar") if isinstance(row.get("last_good_metar"), Mapping) else {}
        phase = row.get("last_day_state_info") if isinstance(row.get("last_day_state_info"), Mapping) else {}
        expected_date = _station_local_date(station, as_of)
        row_date = str(row.get("date") or row.get("day_state_date") or "")
        aligned = row_date == expected_date
        if aligned:
            counters["date_aligned_count"] += 1
        else:
            missing["date_alignment"].append(station)

        observed = _observation_time(row, metar)
        if observed is not None:
            counters["observation_present_count"] += 1
            age = (as_of - observed).total_seconds() / 60.0
            ages[station] = round(age, 3)
            if aligned and -5.0 <= age <= maximum_observation_age_minutes:
                counters["fresh_observation_count"] += 1
            else:
                missing["fresh_observation"].append(station)
        else:
            missing["observation"].append(station)
            missing["fresh_observation"].append(station)

        current = next(
            (
                value
                for value in (
                    _number(metar.get("temp_c")),
                    _number(metar.get("temperature_c")),
                    _number(row.get("current_temp_c")),
                )
                if value is not None
            ),
            None,
        )
        if aligned and current is not None:
            counters["current_temperature_count"] += 1
        else:
            missing["current_temperature"].append(station)

        running_max = _number(row.get("day_max"))
        if aligned and running_max is not None:
            counters["running_max_count"] += 1
        else:
            missing["running_max"].append(station)

        if aligned and phase.get("temperature_phase") not in (None, ""):
            counters["temperature_phase_count"] += 1
        else:
            missing["temperature_phase"].append(station)
        if aligned and _number(phase.get("remaining_gain")) is not None:
            counters["remaining_gain_count"] += 1
        else:
            missing["remaining_gain"].append(station)

    required = max(1, min(int(minimum_stations), len(normalized))) if normalized else int(minimum_stations)
    truth_dimensions = (
        "date_aligned_count",
        "fresh_observation_count",
        "current_temperature_count",
        "running_max_count",
        "temperature_phase_count",
    )
    failed = [name for name in truth_dimensions if counters[name] < required]
    status = "ok" if counters["station_count"] >= minimum_stations and not failed else "degraded"
    return {
        "schema_version": SCHEMA_VERSION,
        "assessed_at_utc": as_of.isoformat(),
        "status": status,
        "minimum_stations": int(minimum_stations),
        "maximum_observation_age_minutes": float(maximum_observation_age_minutes),
        "counts": counters,
        "failed_dimensions": failed,
        "missing_stations": missing,
        "observation_age_minutes": ages,
        "all_observations_retained": True,
        "blocking_signal_filter_added": False,
    }
