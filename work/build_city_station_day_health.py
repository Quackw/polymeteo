#!/usr/bin/env python3
"""Build a paper-only station/day contract health board.

The board turns the city repair checklist into executable evidence.  It does
not decide trades: it verifies that source identity, local date, peak profile,
market bucket semantics and the four ladder roles agree for every retained
event.  Expected future-day/source-pending states remain observations instead
of being silently reported as healthy.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Mapping
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
WORK = ROOT / "work"
if str(WORK) not in sys.path:
    sys.path.insert(0, str(WORK))

from core.atomic_probability_passport import PROBABILITY_MASS_TOLERANCE  # noqa: E402
from core.market_source_passports import market_source_passport  # noqa: E402
from settlement_guard import station_timezone  # noqa: E402


ROLE_ORDER = ("current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes")
EXPLICIT_MARKET_ABSENCE = {"market_bucket_not_listed"}
SOURCE_DAY_ROLLOVER_GRACE_MINUTES = 30
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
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


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _parse_time(value: Any) -> datetime | None:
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


def peak_for_station(
    profiles: Mapping[str, Any],
    station: str,
    *,
    local_date: str,
    captured_at_utc: Any,
) -> dict[str, Any]:
    row = (profiles.get("stations") or {}).get(station)
    if not isinstance(row, dict):
        return {
            "status": "NO_EVIDENCE",
            "reason": "station_peak_profile_missing",
            "sample_count": 0,
        }
    count = int(row.get("sample_count") or 0)
    source_window = profiles.get("source_window") if isinstance(profiles.get("source_window"), dict) else {}
    source_end_text = str(row.get("source_end_local_date") or source_window.get("end_local_date") or "")
    generated_text = str(row.get("profile_generated_at_utc") or profiles.get("generated_at_utc") or "")
    target = _parse_date(local_date)
    source_end = _parse_date(source_end_text)
    generated = _parse_time(generated_text)
    captured = _parse_time(captured_at_utc)
    declared_clean = (
        profiles.get("profiles_are_official_clean") is True
        and row.get("official_clean", True) is True
    )
    complete_window = all(
        str(row.get(key) or "").strip()
        for key in ("p10_local", "median_peak_local", "p90_local")
    )
    cutoff_safe = bool(
        target is not None
        and source_end is not None
        and source_end < target
        and generated is not None
        and captured is not None
        and generated <= captured
    )
    proven = bool(count >= 3 and declared_clean and complete_window and cutoff_safe)
    if count < 3:
        reason = "station_peak_history_insufficient"
    elif not declared_clean:
        reason = "station_peak_profile_not_declared_clean"
    elif not complete_window:
        reason = "station_peak_window_incomplete"
    elif not cutoff_safe:
        reason = "station_peak_profile_not_cutoff_safe"
    else:
        reason = "station_peak_profile_available_and_cutoff_safe"
    return {
        "status": "PROVEN" if proven else "NO_EVIDENCE",
        "reason": reason,
        "sample_count": count,
        "p10_local": row.get("p10_local"),
        "median_peak_local": row.get("median_peak_local"),
        "p90_local": row.get("p90_local"),
        "timing_variability": row.get("timing_variability"),
        "official_clean": declared_clean,
        "source_end_local_date": source_end_text or None,
        "profile_generated_at_utc": generated_text or None,
        "cutoff_safe": cutoff_safe,
    }


def _clock_minutes(value: Any) -> int | None:
    text = str(value or "").strip()
    try:
        hour_text, minute_text = text.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except (TypeError, ValueError):
        return None
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    return hour * 60 + minute


def _clock_text(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _percentile(values: list[int], quantile: float) -> int:
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return int(round(
        ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
    ))


def _closeout_peak_time(detail: Mapping[str, Any]) -> tuple[int | None, str | None]:
    web = (
        detail.get("wu_web_history_observation")
        if isinstance(detail.get("wu_web_history_observation"), Mapping)
        else {}
    )
    if web.get("status") == "PROVEN":
        peak = _clock_minutes(web.get("first_daily_max_local_time"))
        if peak is not None:
            return peak, "wu_web_history_station_observations"
    if detail.get("peak_timing_status") == "PROVEN":
        peak = _clock_minutes(detail.get("first_daily_max_local_time"))
        if peak is not None:
            return peak, str(detail.get("peak_timing_source") or "station_specific")
    return None, None


def _peak_source_identity_proven(
    raw: Mapping[str, Any],
    detail: Mapping[str, Any],
    peak_source: str | None,
) -> bool:
    station = str(raw.get("station") or "").upper()
    source_kind = str(raw.get("source_kind") or "")
    if peak_source == "wu_web_history_station_observations":
        return raw.get("settlement_source_identity_status") == "PROVEN"
    if source_kind == "noaa_wrh_timeseries":
        return bool(
            peak_source == "noaa_wrh_station_timeseries"
            and str(detail.get("peak_timing_station") or "").upper() == station
        )
    if source_kind == "hko_daily_extract":
        return bool(
            station == "HKO"
            and peak_source
            == "hko_regional_weather_aligned_to_daily_extract_final"
            and detail.get("peak_timing_station") == "HKO"
            and detail.get("nearby_aviation_reference_excluded") == "VHHH"
        )
    return False


def forward_peak_for_station(
    closeouts: Mapping[str, Any],
    station: str,
    *,
    local_date: str,
    captured_at_utc: Any,
) -> dict[str, Any]:
    """Build causal forward-only timing evidence from official closeouts."""

    target = _parse_date(local_date)
    captured = _parse_time(captured_at_utc)
    samples: list[tuple[str, int, str, str]] = []
    for key, raw in (closeouts.get("passports") or {}).items():
        if not isinstance(raw, Mapping):
            continue
        raw_station, separator, raw_date = str(key).partition("|")
        sample_date = _parse_date(raw.get("market_date") or raw_date)
        collected = _parse_time(
            raw.get("market_contract_frozen_at_utc")
            or raw.get("collected_at_utc")
        )
        detail = raw.get("source_detail") if isinstance(raw.get("source_detail"), Mapping) else {}
        peak_minutes, peak_source = _closeout_peak_time(detail)
        causal = bool(
            raw_station.upper() == station
            and target is not None
            and sample_date is not None
            and sample_date < target
            and captured is not None
            and collected is not None
            and collected <= captured
            and raw.get("status") == "PROVEN"
            and raw.get("source_finalized") is True
            and raw.get("date_aligned") is True
            and raw.get("station_aligned") is True
            and _peak_source_identity_proven(raw, detail, peak_source)
            and peak_minutes is not None
            and peak_source is not None
        )
        if causal:
            samples.append((
                sample_date.isoformat(), peak_minutes, collected.isoformat(), peak_source,
            ))

    unique_by_date = {item[0]: item for item in samples}
    ordered = [unique_by_date[key] for key in sorted(unique_by_date)]
    minutes = [item[1] for item in ordered]
    profile_sources = sorted({item[3] for item in ordered})
    if len(minutes) < 3:
        return {
            "status": "NO_EVIDENCE",
            "reason": "official_forward_peak_history_insufficient",
            "sample_count": len(minutes),
            "source_dates": [item[0] for item in ordered],
            "decision_influence": False,
        }
    return {
        "status": "PROVEN",
        "reason": "official_forward_peak_history_available_and_cutoff_safe",
        "sample_count": len(minutes),
        "p10_local": _clock_text(_percentile(minutes, 0.1)),
        "median_peak_local": _clock_text(_percentile(minutes, 0.5)),
        "p90_local": _clock_text(_percentile(minutes, 0.9)),
        "observed_min_peak_local": _clock_text(min(minutes)),
        "observed_max_peak_local": _clock_text(max(minutes)),
        "source_dates": [item[0] for item in ordered],
        "source_end_local_date": ordered[-1][0],
        "profile_generated_at_utc": ordered[-1][2],
        "official_clean": True,
        "cutoff_safe": True,
        "profile_source": "official_weather_closeouts_station_specific",
        "profile_source_families": profile_sources,
        "decision_influence": False,
    }


def operational_peak_advisory(
    timing_state: Mapping[str, Any],
    station: str,
    local_date: str,
) -> dict[str, Any]:
    """Expose the live timing hint without promoting it to proof.

    The runtime timing board may deliberately fall back to a regional prior or
    a one/two-day city history.  That is useful monitoring context, but it must
    not turn the strict, cutoff-safe city peak contract green.  Keeping the two
    concepts side by side makes ``NO_EVIDENCE`` explainable without weakening
    the monetary/change gate.
    """

    match: Mapping[str, Any] | None = None
    for raw in timing_state.get("rows") or []:
        if not isinstance(raw, Mapping):
            continue
        raw_station = str(raw.get("station") or raw.get("icao") or "").upper()
        if raw_station == station and str(raw.get("local_date") or "") == local_date:
            match = raw
            break
    if match is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": "operational_peak_advisory_missing",
            "decision_influence": False,
        }

    basis = str(match.get("profile_basis") or "unknown")
    confidence = str(match.get("confidence") or "unknown")
    try:
        sample_count = int(match.get("sample_count") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    exact_city_history = basis == "city_history" and sample_count >= 3
    if basis == "regional_prior":
        reason = "regional_prior_monitoring_only"
    elif sample_count < 3:
        reason = "insufficient_city_history_monitoring_only"
    elif confidence == "low":
        reason = "low_confidence_city_advisory_monitoring_only"
    else:
        reason = "city_advisory_available_monitoring_only"

    return {
        "status": "OBSERVED",
        "reason": reason,
        "profile_basis": basis,
        "sample_count": sample_count,
        "confidence": confidence,
        "exact_city_history": exact_city_history,
        "expected_peak_local": match.get("expected_peak_local"),
        "minutes_to_peak": match.get("minutes_to_peak"),
        "phase": match.get("phase"),
        "watch_status": match.get("watch_status"),
        "as_of_utc": match.get("as_of_utc"),
        "source_cutoff_utc": match.get("source_cutoff_utc"),
        "decision_influence": False,
    }


def probability_health(event: Mapping[str, Any]) -> dict[str, Any]:
    """Prove that the displayed probability surface has causal calibration.

    A normalized surface with a fallback error distribution is useful as an
    observation, but it is not evidence for a monetary degree choice.  The
    transition layer already refuses such selections; this health board must
    expose the same distinction instead of rendering the event green.
    """

    surface = (
        event.get("probability_surface")
        if isinstance(event.get("probability_surface"), dict)
        else {}
    )
    model = event.get("model") if isinstance(event.get("model"), dict) else {}
    status = str(surface.get("status") or "source_missing")
    try:
        total_mass = float(surface.get("total_probability_mass"))
    except (TypeError, ValueError):
        total_mass = math.nan
    try:
        sample_count = int(model.get("calibration_sample_size") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    method = str(model.get("calibration_method") or "")
    rows = surface.get("rows") if isinstance(surface.get("rows"), list) else []

    if status == "partial_market_topology":
        health_status = "NO_EVIDENCE"
        reason = "probability_surface_partial_elapsed_or_future_market"
    elif status != "available":
        health_status = "NO_EVIDENCE"
        reason = "probability_surface_not_available"
    elif (
        not rows
        or not math.isfinite(total_mass)
        or abs(total_mass - 1.0) > PROBABILITY_MASS_TOLERANCE
    ):
        health_status = "BROKEN"
        reason = "probability_surface_not_normalized"
    elif sample_count <= 0 or method in {"", "fallback"}:
        health_status = "NO_EVIDENCE"
        reason = "probability_surface_not_causally_calibrated"
    else:
        health_status = "PROVEN"
        reason = "normalized_probability_surface_with_causal_calibration"
    return {
        "status": health_status,
        "reason": reason,
        "surface_status": status,
        "total_probability_mass": total_mass if math.isfinite(total_mass) else None,
        "surface_rows": len(rows),
        "calibration_method": method or None,
        "calibration_sample_size": sample_count,
    }


def ladder_health(event: Mapping[str, Any], board_generation: str) -> dict[str, Any]:
    roles = event.get("ladder_roles") if isinstance(event.get("ladder_roles"), dict) else {}
    missing: list[str] = []
    explicit_absence: list[str] = []
    generation_ids: set[str] = set()
    role_status: dict[str, str] = {}
    for role in ROLE_ORDER:
        row = roles.get(role) if isinstance(roles.get(role), dict) else {}
        if row.get("present") is True:
            role_status[role] = "present"
            generation = str(row.get("capture_generation_id") or "")
            if generation:
                generation_ids.add(generation)
            else:
                missing.append(f"{role}:capture_generation_id")
            continue
        status = str(row.get("status") or "source_missing")
        role_status[role] = status
        if role.startswith("higher_step") and status in EXPLICIT_MARKET_ABSENCE:
            explicit_absence.append(role)
        else:
            missing.append(role)
    wrong_generation = bool(
        len(generation_ids) > 1
        or (generation_ids and board_generation and generation_ids != {board_generation})
    )
    if wrong_generation:
        status = "BROKEN"
        reason = "ladder_capture_generation_mismatch"
    elif missing:
        status = "NO_EVIDENCE"
        reason = "required_ladder_role_missing"
    else:
        status = "PROVEN"
        reason = "four_roles_captured_or_market_boundary_explicit"
    return {
        "status": status,
        "reason": reason,
        "roles": role_status,
        "missing_roles": missing,
        "explicit_market_boundary_roles": explicit_absence,
        "capture_generation_ids": sorted(generation_ids),
        "same_capture_generation": not wrong_generation,
    }


def official_health(closeouts: Mapping[str, Any], station: str, local_date: str) -> dict[str, Any]:
    row = (closeouts.get("passports") or {}).get(f"{station}|{local_date}")
    if not isinstance(row, dict):
        return {"status": "NO_EVIDENCE", "reason": "official_closeout_not_requested_or_not_joined"}
    return {
        "status": row.get("status") or "NO_EVIDENCE",
        "reason": row.get("reason"),
        "official_daily_max_c": row.get("official_daily_max_c"),
        "source_finalized": row.get("source_finalized"),
        "passport_sha256": row.get("passport_sha256"),
        "latest_refresh_observation": row.get("latest_refresh_observation"),
    }


def source_health(
    event: Mapping[str, Any], *, captured_at_utc: Any = None
) -> dict[str, Any]:
    station = str(event.get("icao") or "").upper()
    city = str(event.get("city") or "")
    passport = market_source_passport(station, city=city, event_url=event.get("event_slug"))
    weather = event.get("weather") if isinstance(event.get("weather"), dict) else {}
    actual_market = str(weather.get("market_station") or "").upper()
    actual_settlement = str(weather.get("settlement_station") or "").upper()
    actual_bucket = str(event.get("bucket_rule") or "")
    timezone_name = station_timezone(passport.settlement_station)
    contradictions: list[str] = []
    missing: list[str] = []
    if actual_market and actual_market != passport.market_station:
        contradictions.append(f"market_station:{actual_market}!={passport.market_station}")
    if actual_settlement and actual_settlement != passport.settlement_station:
        contradictions.append(f"settlement_station:{actual_settlement}!={passport.settlement_station}")
    if actual_bucket and actual_bucket != passport.market_bucket_rule:
        contradictions.append(f"market_bucket_rule:{actual_bucket}!={passport.market_bucket_rule}")
    if not actual_market:
        missing.append("market_station")
    if not actual_settlement:
        missing.append("settlement_station")
    if not actual_bucket:
        missing.append("market_bucket_rule")
    if not timezone_name:
        missing.append("station_timezone")

    capture_date = str(event.get("capture_local_date") or "")
    local_date = str(event.get("local_date") or "")
    phase = "current_day" if capture_date == local_date else "future_day" if local_date > capture_date else "past_day"
    weather_status = str(weather.get("source_status") or event.get("source_status") or "source_missing")
    captured = _parse_time(captured_at_utc)
    local_minutes_after_midnight: int | None = None
    if captured is not None and timezone_name:
        try:
            local_capture = captured.astimezone(ZoneInfo(timezone_name))
        except (KeyError, ValueError):
            local_capture = None
        if local_capture is not None:
            local_minutes_after_midnight = local_capture.hour * 60 + local_capture.minute
    rollover_pending = bool(
        phase == "current_day"
        and weather_status in {"date_mismatch", "source_missing"}
        and weather.get("observation_age_minutes") is None
        and local_minutes_after_midnight is not None
        and local_minutes_after_midnight <= SOURCE_DAY_ROLLOVER_GRACE_MINUTES
    )
    if phase == "current_day":
        if rollover_pending:
            missing.append("source_day_rollover_pending")
        if weather.get("date_aligned") is not True:
            if not rollover_pending and weather_status == "date_mismatch":
                contradictions.append("current_day_weather_date_mismatch")
            elif not rollover_pending:
                missing.append("current_day_weather_date_alignment")
        if weather.get("observation_age_minutes") is None:
            missing.append("observation_age_minutes")
        if weather.get("fetch_age_minutes") is None:
            missing.append("fetch_age_minutes")

    if contradictions:
        status = "BROKEN"
        reason = "station_day_contract_contradiction"
    elif missing:
        status = "NO_EVIDENCE"
        reason = "station_day_contract_incomplete"
    elif phase == "future_day":
        status = "NO_EVIDENCE"
        reason = "future_event_weather_pending"
    else:
        status = "PROVEN"
        reason = "station_day_contract_aligned"
    return {
        "status": status,
        "reason": reason,
        "event_phase": phase,
        "timezone": timezone_name,
        "expected": passport.to_dict(),
        "actual": {
            "market_station": actual_market or None,
            "settlement_station": actual_settlement or None,
            "market_bucket_rule": actual_bucket or None,
            "source_status": weather_status,
            "date_aligned": weather.get("date_aligned"),
            "observation_age_minutes": weather.get("observation_age_minutes"),
            "fetch_age_minutes": weather.get("fetch_age_minutes"),
            "local_minutes_after_midnight": local_minutes_after_midnight,
            "source_day_rollover_pending": rollover_pending,
        },
        "contradictions": contradictions,
        "missing_evidence": missing,
    }


def event_health(
    event: Mapping[str, Any],
    *,
    board_generation: str,
    profiles: Mapping[str, Any],
    closeouts: Mapping[str, Any],
    timing_state: Mapping[str, Any] | None = None,
    captured_at_utc: Any = None,
) -> dict[str, Any]:
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    source = source_health(event, captured_at_utc=captured_at_utc)
    ladder = ladder_health(event, board_generation)
    static_peak = peak_for_station(
        profiles,
        station,
        local_date=local_date,
        captured_at_utc=captured_at_utc,
    )
    forward_peak = forward_peak_for_station(
        closeouts,
        station,
        local_date=local_date,
        captured_at_utc=captured_at_utc,
    )
    peak = (
        static_peak
        if static_peak["status"] == "PROVEN"
        else forward_peak
        if forward_peak["status"] == "PROVEN"
        else static_peak
    )
    operational_peak = operational_peak_advisory(
        timing_state or {}, station, local_date
    )
    probability = probability_health(event)
    official = official_health(closeouts, station, local_date)
    statuses = (
        source["status"], ladder["status"], peak["status"], probability["status"]
    )
    status = "BROKEN" if "BROKEN" in statuses else "NO_EVIDENCE" if "NO_EVIDENCE" in statuses else "PROVEN"
    return {
        "event_key": f"{station}|{local_date}|{event.get('event_slug') or ''}",
        "station": station,
        "city": event.get("city"),
        "local_date": local_date,
        "event_slug": event.get("event_slug"),
        "status": status,
        "source_contract": source,
        "peak_timing": peak,
        "static_peak_profile": static_peak,
        "official_forward_peak_profile": forward_peak,
        "operational_peak_advisory": operational_peak,
        "probability_surface": probability,
        "ladder": ladder,
        "official_closeout": official,
        "all_observations_retained": event.get("all_observations_retained") is True,
        "decision_influence": False,
    }


def build(
    atomic: Mapping[str, Any],
    profiles: Mapping[str, Any],
    closeouts: Mapping[str, Any],
    timing_state: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    generation = str(atomic.get("capture_generation_id") or "")
    captured_at_utc = atomic.get("captured_at_utc") or atomic.get("generated_at_utc")
    rows = [
        event_health(
            event,
            board_generation=generation,
            profiles=profiles,
            closeouts=closeouts,
            timing_state=timing_state,
            captured_at_utc=captured_at_utc,
        )
        for event in atomic.get("events") or []
        if isinstance(event, dict)
    ]
    counts = Counter(row["status"] for row in rows)
    current = [row for row in rows if row["source_contract"]["event_phase"] == "current_day"]
    current_counts = Counter(row["status"] for row in current)
    operational_counts = Counter(
        row["operational_peak_advisory"]["status"] for row in current
    )
    return {
        "schema_version": "city_station_day_health_v2",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "capture_generation_id": generation,
        "source_snapshot_status": atomic.get("snapshot_status"),
        "summary": {
            "events": len(rows),
            "current_day_events": len(current),
            "proven": counts["PROVEN"],
            "no_evidence": counts["NO_EVIDENCE"],
            "broken": counts["BROKEN"],
            "current_day_proven": current_counts["PROVEN"],
            "current_day_no_evidence": current_counts["NO_EVIDENCE"],
            "current_day_broken": current_counts["BROKEN"],
            "current_day_operational_peak_observed": operational_counts["OBSERVED"],
            "current_day_operational_peak_missing": operational_counts["NO_EVIDENCE"],
        },
        "events": rows,
        "safety": SAFETY,
    }


def markdown(report: Mapping[str, Any]) -> str:
    lines = [
        "# City station-day health",
        "",
        "Paper/shadow only. NO_EVIDENCE means that proof is absent; it is not a silent success.",
        "",
        "| Station/date | Status | Source | Proven peak | Operational peak hint | Probability | Four roles | Official final |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in report.get("events") or []:
        lines.append(
            f"| {row['station']} / {row['local_date']} | {row['status']} | "
            f"{row['source_contract']['status']} ({row['source_contract']['reason']}) | "
            f"{row['peak_timing']['status']} ({row['peak_timing']['sample_count']}) | "
            f"{row['operational_peak_advisory']['status']} "
            f"({row['operational_peak_advisory']['reason']}) | "
            f"{row['probability_surface']['status']} "
            f"({row['probability_surface']['calibration_sample_size']}) | "
            f"{row['ladder']['status']} | {row['official_closeout']['status']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic", type=Path, required=True)
    parser.add_argument("--peak-profiles", type=Path, default=ROOT / "config/peak_timing_profiles.json")
    parser.add_argument(
        "--peak-timing-state",
        type=Path,
        default=ROOT / "outputs/peak_timing_shadow_v2/state.json",
    )
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    report = build(
        read_json(args.atomic),
        read_json(args.peak_profiles),
        read_json(args.official_closeouts),
        read_json(args.peak_timing_state),
    )
    atomic_json(args.output, report)
    if args.markdown:
        atomic_text(args.markdown, markdown(report))
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
