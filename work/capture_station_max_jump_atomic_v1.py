#!/usr/bin/env python3
"""Capture one-city atomic books immediately after a station-day max jump.

This is an evidence-only paper/shadow contour.  A request from the fast WU
observer is merely a trigger: this worker independently rebuilds the exact
station/date weather passport and market ladder, then verifies a same-
generation four-role atomic snapshot.  It never selects a strategy, opens a
position, sends Telegram, changes risk, or places an order.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.atomic_probability_passport import build_atomic_probability_passport
try:
    from core.city_passport_v2 import causal_context as city_passport_causal_context
except ImportError:  # fail open for evidence capture on older research checkouts
    def city_passport_causal_context(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "status": "NO_EVIDENCE",
            "reason": "city_passport_module_unavailable",
            "decision_influence": False,
        }
from core.market_source_passports import (
    NOAA_WRH_SETTLEMENT_STATIONS,
    market_source_passport,
)
from core.peak_timing_advisory import ICAO_TIMEZONES
from core.transition_reached_advance_v1 import build_reached_advance
from core.transition_market_interval_v1 import (
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
    bucket_identity_matches,
    transition_event_identity as market_interval_event_identity,
    value_in_bucket_interval,
)
from forecast.normal_bucket_probabilities import (
    load_normal_error_calibration,
    load_run_matched_normal_error_calibration,
)
from work.capture_temperature_ladder_books import capture as capture_ladder
from work.wu_registry import WU_META


SCHEMA_VERSION = "station_max_jump_atomic_v1"
REQUEST_SCHEMA_VERSION = "station_max_jump_atomic_request_v1"
MAX_REQUESTS_PER_RUN = 4
MAX_REQUESTS_INGEST_PER_RUN = 2048
MAX_PENDING_RETRIES_PER_RUN = 1
CAPTURE_START_SLA_SECONDS = 5 * 60
SOURCE_SYNC_RETRY_ATTEMPTS = 3
SOURCE_SYNC_RETRY_DELAY_SECONDS = 8.0
SOURCE_SYNC_RETRY_REASONS = {"atomic_weather_does_not_include_trigger_max"}
PENDING_RETRY_REASONS = {
    "atomic_event_source_incomplete",
    "atomic_weather_does_not_include_trigger_max",
    "exact_station_date_event_missing_or_duplicate",
}
# Source/event identity can lag the initial station jump for longer than one
# half-hour capture window. Keep the candidate quarantined for a bounded
# intraday window and, if it recovers, use the new causal book.
MAX_PENDING_RETRY_ATTEMPTS = 72
MAX_PENDING_RETRY_AGE_SECONDS = 6 * 60 * 60
MAX_TEMPERATURE_ROUNDING_EPSILON_C = 0.001
REQUIRED_ROLES = (
    "current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes",
)
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}
TIMING_SNAPSHOT_SCHEMA = "station_max_jump_peak_timing_snapshot_v1"
TIMING_PHASES = {
    "BEFORE_EXPECTED_WINDOW",
    "EXPECTED_PEAK_WINDOW",
    "INSIDE_EXPECTED_WINDOW",
    "AFTER_EXPECTED_WINDOW",
}
MAX_TIMING_AS_OF_AGE_SECONDS = 20 * 60


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def atomic_gzip_json(path: Path, payload: Any) -> None:
    """Persist complete replay evidence compactly before pruning temp files."""

    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    with incoming.open("wb") as raw:
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0,
        ) as compressed:
            compressed.write(
                json.dumps(
                    payload, ensure_ascii=False, sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8") + b"\n"
            )
        raw.flush()
        os.fsync(raw.fileno())
    os.replace(incoming, path)


def read_state(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def causal_timing_snapshot(
    path: Path | None,
    *,
    station: str,
    local_date: str,
    captured_at: datetime,
) -> dict[str, Any]:
    """Freeze only timing evidence already knowable before the jump book capture."""

    reasons: list[str] = []
    state = read_state(path) if path is not None else {}
    if state.get("schema_version") != "peak_timing_shadow_state_v2":
        reasons.append("timing_state_schema_mismatch")
    rows = state.get("rows") if isinstance(state.get("rows"), list) else []
    matches = [
        row for row in rows
        if isinstance(row, dict)
        and str(row.get("station") or "").upper() == station.upper()
        and str(row.get("local_date") or "") == local_date
    ]
    if len(matches) != 1:
        reasons.append("timing_station_date_missing_or_duplicate")
        row: dict[str, Any] = {}
    else:
        row = dict(matches[0])
    as_of = _time(row.get("as_of_utc"))
    cutoff = _time(row.get("source_cutoff_utc"))
    if as_of is None or cutoff is None:
        reasons.append("timing_causal_clock_missing")
    else:
        if cutoff > as_of:
            reasons.append("timing_source_cutoff_after_as_of")
        if as_of > captured_at or cutoff > captured_at:
            reasons.append("timing_evidence_after_jump_capture")
        if (captured_at - as_of).total_seconds() > MAX_TIMING_AS_OF_AGE_SECONDS:
            reasons.append("timing_snapshot_stale")
    phase = str(row.get("phase") or "")
    if phase not in TIMING_PHASES:
        reasons.append("timing_phase_invalid")
    normalized_phase = (
        "EXPECTED_PEAK_WINDOW" if phase == "INSIDE_EXPECTED_WINDOW" else phase
    )
    return {
        "schema_version": TIMING_SNAPSHOT_SCHEMA,
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "station": station.upper(),
        "local_date": local_date,
        "captured_at_utc": captured_at.isoformat(),
        "phase": normalized_phase or None,
        "fifth_layer_verdict": row.get("fifth_layer_verdict"),
        "as_of_utc": row.get("as_of_utc"),
        "source_cutoff_utc": row.get("source_cutoff_utc"),
        "minutes_to_peak": row.get("minutes_to_peak"),
        "expected_peak_local": row.get("expected_peak_local"),
        "watch_status": row.get("watch_status"),
        "uncertainty_reasons": row.get("uncertainty_reasons") or [],
        "decision_influence": False,
    }


def request_errors(request: dict[str, Any], reference: datetime) -> list[str]:
    errors: list[str] = []
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    previous_max = _number(request.get("previous_max_native"))
    new_max = _number(request.get("new_max_native"))
    observed = _time(request.get("observed_at_utc"))
    captured = _time(request.get("captured_at_utc"))
    if request.get("schema_version") != REQUEST_SCHEMA_VERSION:
        errors.append("request_schema_mismatch")
    event_authority = request.get("event_source_authority")
    event_authority = event_authority if isinstance(event_authority, dict) else {}
    if event_authority:
        supported_source = bool(
            event_authority.get("status") == "PROVEN"
            and event_authority.get("provider") in {"NOAA_WRH", "WU", "HKO"}
            and str(event_authority.get("station") or "").upper() == station
            and str(event_authority.get("local_date") or "") == local_date
            and event_authority.get("market_unit") in {"C", "F"}
            and str(request.get("event_source_contract_hash") or "")
            == str(event_authority.get("contract_hash") or "")
        )
    else:
        source_passport = market_source_passport(station)
        supported_source = bool(
            station != "HKO"
            and source_passport.market_station == station
            and source_passport.settlement_station == station
            and source_passport.live_temperature_station == station
            and (
                station in WU_META
                or station in NOAA_WRH_SETTLEMENT_STATIONS
            )
        )
    if not supported_source:
        errors.append("station_not_supported")
    if not local_date:
        errors.append("local_date_missing")
    else:
        try:
            datetime.fromisoformat(local_date)
        except ValueError:
            errors.append("local_date_invalid")
    if previous_max is None or new_max is None or new_max <= previous_max:
        errors.append("station_max_did_not_advance")
    expected_unit = (
        str(event_authority.get("market_unit") or "")
        if event_authority
        else "F" if station in WU_META and WU_META[station]["units"] == "e" else "C"
    )
    if str(request.get("native_unit") or "") != expected_unit:
        errors.append("native_unit_mismatch")
    if str(request.get("market_unit") or "") != expected_unit:
        errors.append("market_unit_mismatch")
    if observed is None or captured is None:
        errors.append("causal_clock_missing")
    else:
        if observed > captured:
            errors.append("observation_after_trigger_capture")
        if captured > reference:
            errors.append("trigger_capture_in_future")
        expected_timezone = (
            str(WU_META[station]["timezone"])
            if station in WU_META else str(ICAO_TIMEZONES.get(station) or "")
        )
        if not expected_timezone:
            errors.append("station_timezone_missing")
        elif observed.astimezone(ZoneInfo(expected_timezone)).date().isoformat() != local_date:
            errors.append("observation_local_date_mismatch")
        request_timezone = str(request.get("station_timezone") or "")
        if request_timezone and request_timezone != expected_timezone:
            errors.append("station_timezone_mismatch")
    if request.get("decision_influence") is not False:
        errors.append("trigger_decision_influence_not_false")
    if request.get("paper_only") is not True:
        errors.append("trigger_not_paper_only")
    meta = WU_META.get(station) or {}
    authority_provider = str(event_authority.get("provider") or "").upper()
    # WU station-identity exceptions describe the legacy WU settlement path.
    # They must not veto a request whose exact event contract independently
    # proves another provider (for example NOAA_WRH after a source migration).
    # Invalid/non-proven explicit authorities still fail above through
    # ``station_not_supported``; legacy requests without an authority retain
    # the original fail-closed WU checks.
    requires_wu_identity_guard = bool(
        not event_authority or authority_provider == "WU"
    )
    configured_block = str(meta.get("causal_reached_block_reason") or "")
    configured_expected_id = str(
        meta.get("settlement_expected_observation_id") or ""
    ).upper()
    request_identity_status = str(
        request.get("causal_reached_source_identity_status") or ""
    )
    request_observation_id = str(
        request.get("observed_observation_id") or ""
    ).upper()
    if requires_wu_identity_guard and configured_block:
        errors.append("source_identity_conflict")
    elif requires_wu_identity_guard and configured_expected_id and (
        request_identity_status != "PROVEN"
        or request_observation_id != configured_expected_id
    ):
        errors.append("source_identity_not_proven")
    request_id = str(request.get("request_id") or "")
    if len(request_id) != 64:
        errors.append("request_id_invalid")
    transition_schema = str(
        request.get("transition_identity_schema_version") or ""
    )
    if transition_schema:
        reached = _number(request.get("reached_temperature"))
        target = _number(request.get("target_temperature"))
        source_event_id = str(request.get("source_event_id") or "")
        transition_event_id = str(request.get("transition_event_id") or "")
        if transition_schema == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION:
            reached_bucket = request.get("reached_bucket")
            target_bucket = request.get("target_bucket")
            if not isinstance(reached_bucket, dict) or not isinstance(target_bucket, dict):
                errors.append("transition_market_interval_identity_incomplete")
                expected_transition_id = ""
            else:
                _, expected_transition_id = market_interval_event_identity(
                    station=station,
                    local_date=local_date,
                    source_event_id=source_event_id,
                    reached_bucket=reached_bucket,
                    target_bucket=target_bucket,
                )
                if reached != _number(reached_bucket.get("bucket_market_unit")):
                    errors.append("transition_reached_bucket_mismatch")
                if target != _number(target_bucket.get("bucket_market_unit")):
                    errors.append("transition_target_bucket_mismatch")
                if str(request.get("market_unit") or "") != "F":
                    errors.append("transition_market_interval_unit_mismatch")
                if not value_in_bucket_interval(
                    request.get("source_new_max_c"), reached_bucket,
                ):
                    errors.append("transition_source_max_outside_reached_bucket")
        else:
            transition_identity = {
                "station": station,
                "local_date": local_date,
                "reached_temperature": reached,
                "target_temperature": target,
                "source_event_id": source_event_id,
            }
            expected_transition_id = hashlib.sha256(
                json.dumps(
                    transition_identity, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
            ).hexdigest()
            if transition_schema != "transition_event_identity_v1":
                errors.append("transition_identity_schema_mismatch")
            if reached != new_max or target != new_max + 1.0:
                errors.append("transition_reached_target_mismatch")
        if not source_event_id:
            errors.append("source_event_id_missing")
        if transition_event_id != expected_transition_id:
            errors.append("transition_identity_hash_mismatch")
        if request_id != transition_event_id:
            errors.append("request_transition_identity_mismatch")
    else:
        # Accept already queued pre-boundary v1 requests with their legacy
        # identity.  They remain diagnostic and are not rewritten.
        identity = {
            "station": station,
            "local_date": local_date,
            "previous_max_native": previous_max,
            "new_max_native": new_max,
            "observed_at_utc": str(request.get("observed_at_utc") or ""),
            "captured_at_utc": str(request.get("captured_at_utc") or ""),
        }
        expected_id = hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if request_id != expected_id:
            errors.append("request_identity_hash_mismatch")
    return sorted(set(errors))


def read_request_tail(
    path: Path, offset: int, limit: int,
) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
    """Read only complete JSONL records and never skip a partial EOF line."""

    if not path.exists():
        return [], offset, []
    size = path.stat().st_size
    if offset < 0 or offset > size:
        offset = 0
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    cursor = offset
    with path.open("rb") as handle:
        handle.seek(offset)
        while len(rows) + len(failures) < max(0, limit):
            start = handle.tell()
            raw = handle.readline()
            if not raw or not raw.endswith(b"\n"):
                cursor = start
                break
            cursor = handle.tell()
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                failures.append({
                    "status": "BROKEN",
                    "reason": "request_json_invalid",
                    "journal_offset": start,
                    "safety": dict(SAFETY),
                })
                continue
            if not isinstance(value, dict):
                failures.append({
                    "status": "BROKEN",
                    "reason": "request_not_object",
                    "journal_offset": start,
                    "safety": dict(SAFETY),
                })
                continue
            rows.append(value)
    return rows, cursor, failures


def build_atomic(source: dict[str, Any], reference: datetime) -> dict[str, Any]:
    return build_atomic_probability_passport(
        source,
        calibration_loader=lambda station, local_date: load_normal_error_calibration(
            station, target_local_date=local_date,
        ),
        run_matched_calibration_loader=(
            lambda station, local_date, station_timezone, provenance:
            load_run_matched_normal_error_calibration(
                station,
                target_local_date=local_date,
                station_timezone=station_timezone,
                forecast_run_provenance=provenance,
            )
        ),
        reference_utc=reference,
        max_snapshot_age_minutes=20.0,
    )


def bind_request_source_for_atomic(
    source: dict[str, Any], request: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Bind an interval request to its proven authoritative high-water.

    The shared ladder may also carry faster observational sources.  Those are
    useful shadow evidence, but they must not anchor the request-specific
    current/next roles when the event contract names NOAA/WRH.  This function
    derives an in-memory atomic input only after the request's same-station
    aviation high-water proves the value.  The immutable ladder snapshot is
    still stored separately in the evidence bundle.
    """

    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    authority = request.get("event_source_authority")
    authority = authority if isinstance(authority, dict) else {}
    provider = str(authority.get("provider") or "").upper()
    request_max_c = _number(request.get("source_new_max_c"))
    request_max_native = _number(request.get("new_max_native"))
    market_unit = str(authority.get("market_unit") or "").upper()
    if provider != "NOAA_WRH" or request_max_c is None:
        return source, {
            "status": "NO_EVIDENCE",
            "reason": "request_authoritative_noaa_high_water_not_proven",
            "station": station,
            "local_date": local_date,
            "provider": provider or None,
            "decision_influence": False,
        }

    request_captured = _time(request.get("captured_at_utc"))
    source_first_seen = _time(request.get("source_first_seen_at_utc"))
    source_observed = _time(request.get("observed_at_utc"))
    sequence = [
        value for value in request.get("causal_temperature_sequence") or []
        if isinstance(value, dict)
    ]
    source_event_id = str(request.get("source_event_id") or "")
    source_observation_id = str(request.get("source_observation_id") or "")
    contract_hash = str(authority.get("contract_hash") or "")
    proof_errors: list[str] = []
    if str(authority.get("status") or "") != "PROVEN":
        proof_errors.append("event_source_authority_not_proven")
    if str(authority.get("station") or "").upper() != station:
        proof_errors.append("event_source_authority_station_mismatch")
    if str(authority.get("local_date") or "") != local_date:
        proof_errors.append("event_source_authority_date_mismatch")
    if market_unit not in {"C", "F"}:
        proof_errors.append("event_source_authority_unit_mismatch")
    if (
        str(request.get("native_unit") or "").upper() != market_unit
        or str(request.get("market_unit") or "").upper() != market_unit
    ):
        proof_errors.append("request_market_unit_mismatch")
    if not contract_hash or contract_hash != str(
        request.get("event_source_contract_hash") or ""
    ):
        proof_errors.append("event_source_contract_hash_mismatch")
    if request.get("source_first_seen_status") != "PROVEN":
        proof_errors.append("source_first_seen_not_proven")
    if request.get("causal_temperature_sequence_status") != "PROVEN":
        proof_errors.append("causal_temperature_sequence_not_proven")
    if (
        len(source_event_id) != 64
        or source_event_id != source_observation_id
    ):
        proof_errors.append("source_event_identity_not_proven")
    if request_captured is None or source_first_seen is None or source_observed is None:
        proof_errors.append("request_source_clock_missing")
    elif not source_observed <= source_first_seen <= request_captured:
        proof_errors.append("request_source_clock_order_invalid")
    sequence_values = [
        parsed for parsed in (
            _number(value.get("temp_native")) for value in sequence
        ) if parsed is not None
    ]
    sequence_max = max(sequence_values, default=None)
    sequence_observations = {
        str(value.get("observed_at_utc") or "") for value in sequence
    }
    if (
        not sequence
        or sequence_max is None
        or request_max_native is None
        or abs(sequence_max - request_max_native)
        > MAX_TEMPERATURE_ROUNDING_EPSILON_C
        or str(request.get("observed_at_utc") or "") not in sequence_observations
    ):
        proof_errors.append("causal_temperature_sequence_max_mismatch")
    if (
        request.get("transition_identity_schema_version")
        == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
        and market_unit == "F"
    ):
        # Fahrenheit labels are market-interval identities, not exact Celsius
        # observations.  For example, authoritative 32.0 C belongs to the
        # displayed 90-91 F interval even though 90 F converts to 32.222... C.
        if not value_in_bucket_interval(
            request_max_c, request.get("reached_bucket"),
        ):
            proof_errors.append("request_source_max_outside_reached_interval")
    else:
        converted_request_max_c = (
            (request_max_native - 32.0) * 5.0 / 9.0
            if request_max_native is not None and market_unit == "F"
            else request_max_native
        )
        if (
            converted_request_max_c is None
            or abs(converted_request_max_c - request_max_c)
            > MAX_TEMPERATURE_ROUNDING_EPSILON_C
        ):
            proof_errors.append("request_native_to_celsius_mismatch")

    derived = copy.deepcopy(source)
    matched_rows = 0
    binding_basis_counts = {
        "ladder_aviation_high_water": 0,
        "causal_request_high_water": 0,
    }
    for row in derived.get("rows") or []:
        if not isinstance(row, dict):
            continue
        if (
            str(row.get("icao") or "").upper() != station
            or str(row.get("local_date") or "") != local_date
        ):
            continue
        facts = row.get("weather_facts")
        facts = facts if isinstance(facts, dict) else {}
        contract = facts.get("market_source_contract_v10")
        contract = contract if isinstance(contract, dict) else {}
        aviation = contract.get("aviation_context")
        aviation = aviation if isinstance(aviation, dict) else {}
        evidence_max = _number(
            aviation.get("retained_station_day_high_water_c")
            if aviation.get("retained_station_day_high_water_c") is not None
            else aviation.get("running_daily_max_c")
        )
        ladder_high_water_matches = bool(
            str(aviation.get("station") or "").upper() == station
            and evidence_max is not None
            and abs(evidence_max - request_max_c)
            <= MAX_TEMPERATURE_ROUNDING_EPSILON_C
        )
        row_captured = _time(row.get("captured_at_utc"))
        causal_request_can_advance_stale_ladder = bool(
            not proof_errors
            and str(aviation.get("station") or "").upper() == station
            and evidence_max is not None
            and evidence_max <= request_max_c + MAX_TEMPERATURE_ROUNDING_EPSILON_C
            and request_captured is not None
            and row_captured is not None
            and request_captured <= row_captured
        )
        if not ladder_high_water_matches and not causal_request_can_advance_stale_ladder:
            continue
        binding_basis = (
            "ladder_aviation_high_water"
            if ladder_high_water_matches else
            "causal_request_high_water"
        )
        original_reference = contract.get("market_reference_max_c")
        contract["market_reference_max_c"] = request_max_c
        if request_max_native is not None:
            contract["market_reference_max_market_unit"] = request_max_native
        contract["market_reference_source"] = (
            "request_bound_noaa_wrh_station_day_high_water"
        )
        contract["source_status"] = "proven_request_bound_authoritative_high_water"
        contract["source_observed_at_utc"] = request.get("observed_at_utc")
        contract["source_snapshot_utc"] = row.get("captured_at_utc")
        contract["request_bound_source_evidence"] = {
            "schema_version": "atomic_request_source_binding_v1",
            "station": station,
            "local_date": local_date,
            "provider": provider,
            "source_event_id": request.get("source_event_id"),
            "source_request_id": request.get("request_id"),
            "original_market_reference_max_c": original_reference,
            "authoritative_request_max_c": request_max_c,
            "aviation_high_water_c": evidence_max,
            "binding_basis": binding_basis,
            "request_proof_errors": [],
            "decision_influence": False,
        }
        matched_rows += 1
        binding_basis_counts[binding_basis] += 1

    receipt = {
        "schema_version": "atomic_request_source_binding_v1",
        "status": "PROVEN" if matched_rows else "NO_EVIDENCE",
        "reason": (
            "same_station_noaa_or_causal_request_high_water_bound_to_atomic_generation"
            if matched_rows else
            "same_station_noaa_high_water_missing_from_atomic_generation"
        ),
        "station": station,
        "local_date": local_date,
        "provider": provider,
        "source_event_id": request.get("source_event_id"),
        "source_request_id": request.get("request_id"),
        "authoritative_request_max_c": request_max_c,
        "matched_row_count": matched_rows,
        "binding_basis_counts": binding_basis_counts,
        "request_proof_errors": sorted(set(proof_errors)),
        "decision_influence": False,
    }
    return (derived if matched_rows else source), receipt


def validate_atomic(
    atomic: dict[str, Any], request: dict[str, Any],
) -> tuple[str, list[str], dict[str, Any] | None]:
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    events = [
        row for row in atomic.get("events") or []
        if isinstance(row, dict)
        and str(row.get("icao") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
    ]
    reasons: list[str] = []
    if len(events) != 1:
        reasons.append("exact_station_date_event_missing_or_duplicate")
        # A connection-hub refresh may temporarily publish a healthy but
        # incomplete roster.  That is missing evidence, not proof that the
        # jump request itself is malformed.  The outer lifecycle retains the
        # request and retries it after the quote-cache changes.
        return "NO_EVIDENCE", reasons, events[0] if events else None
    event = events[0]
    if event.get("source_status") != "complete":
        reasons.append("atomic_event_source_incomplete")
    generation = str(event.get("capture_generation_id") or "")
    if not generation or generation != str(atomic.get("capture_generation_id") or ""):
        reasons.append("atomic_generation_mismatch")
    trigger_capture = _time(request.get("captured_at_utc"))
    event_capture = _time(event.get("captured_at_utc"))
    if event_capture is None:
        reasons.append("atomic_capture_time_missing")
    elif trigger_capture is not None and event_capture < trigger_capture:
        reasons.append("atomic_capture_precedes_station_max_trigger")
    weather = event.get("weather") if isinstance(event.get("weather"), dict) else {}
    running_c = _number(weather.get("running_daily_max_c"))
    interval_identity = (
        request.get("transition_identity_schema_version")
        == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
    )
    if interval_identity:
        new_c = _number(request.get("source_new_max_c"))
        source_max_matches_reached = value_in_bucket_interval(
            new_c, request.get("reached_bucket"),
        )
    else:
        new_native = _number(request.get("new_max_native"))
        new_c = (
            (new_native - 32.0) * 5.0 / 9.0
            if new_native is not None and request.get("native_unit") == "F"
            else new_native
        )
        source_max_matches_reached = True
    if (
        running_c is None
        or new_c is None
        or not source_max_matches_reached
        or running_c + MAX_TEMPERATURE_ROUNDING_EPSILON_C < new_c
    ):
        reasons.append("atomic_weather_does_not_include_trigger_max")
    roles = event.get("ladder_roles") if isinstance(event.get("ladder_roles"), dict) else {}
    if interval_identity:
        if not bucket_identity_matches(
            request.get("reached_bucket"), roles.get("current_yes"),
        ):
            reasons.append("atomic_reached_market_interval_identity_mismatch")
        if not bucket_identity_matches(
            request.get("target_bucket"), roles.get("higher_step_1_yes"),
        ):
            reasons.append("atomic_target_market_interval_identity_mismatch")
    elif request.get("transition_identity_schema_version") == "transition_event_identity_v1":
        reached = _number(request.get("reached_temperature"))
        target = _number(request.get("target_temperature"))
        current = roles.get("current_yes") if isinstance(roles.get("current_yes"), dict) else {}
        next_yes = (
            roles.get("higher_step_1_yes")
            if isinstance(roles.get("higher_step_1_yes"), dict) else {}
        )
        if (
            reached is None
            or _number(current.get("bucket_market_unit")) is None
            or abs(_number(current.get("bucket_market_unit")) - reached)
            > MAX_TEMPERATURE_ROUNDING_EPSILON_C
        ):
            reasons.append("atomic_reached_exact_bucket_identity_mismatch")
        if (
            target is None
            or _number(next_yes.get("bucket_market_unit")) is None
            or abs(_number(next_yes.get("bucket_market_unit")) - target)
            > MAX_TEMPERATURE_ROUNDING_EPSILON_C
        ):
            reasons.append("atomic_target_exact_bucket_identity_mismatch")
    expected_sides = {
        "current_yes": "YES",
        "current_no": "NO",
        "higher_step_1_yes": "YES",
        "higher_step_2_yes": "YES",
    }
    structurally_unavailable = set(event.get("market_unavailable_roles") or [])
    for role in REQUIRED_ROLES:
        quote = roles.get(role) if isinstance(roles.get(role), dict) else {}
        if quote.get("present") is not True:
            structural_absence = bool(
                role in structurally_unavailable
                and quote.get("status") == "market_bucket_not_listed"
                and role in {"higher_step_1_yes", "higher_step_2_yes"}
            )
            if not structural_absence:
                reasons.append(f"required_role_missing:{role}")
        elif str(quote.get("capture_generation_id") or "") != generation:
            reasons.append(f"required_role_generation_mismatch:{role}")
        expected_side = expected_sides[role]
        if quote.get("present") is True and str(quote.get("side") or "") != expected_side:
            reasons.append(f"required_role_side_mismatch:{role}")
    status = "PROVEN" if not reasons else "NO_EVIDENCE"
    return status, sorted(set(reasons)), event


def process_request(
    request: dict[str, Any],
    *,
    cache: Path,
    output_dir: Path,
    reference: datetime,
    workers: int,
    timeout: float,
    timing: Path | None = None,
    city_passport: Path | None = None,
    ladder_capture: Callable[..., dict[str, Any]] = capture_ladder,
    atomic_builder: Callable[[dict[str, Any], datetime], dict[str, Any]] = build_atomic,
    source_sync_retry_attempts: int = SOURCE_SYNC_RETRY_ATTEMPTS,
    source_sync_retry_delay_seconds: float = SOURCE_SYNC_RETRY_DELAY_SECONDS,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock: Callable[[], datetime] = utc_now,
    request_attempt_count: int = 1,
    prior_request_attempt_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    errors = request_errors(request, reference)
    request_id = str(request.get("request_id") or "missing")
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    if errors:
        return {
            "schema_version": SCHEMA_VERSION,
            "request_id": request_id,
            "station": station,
            "local_date": local_date,
            "status": "BROKEN",
            "reasons": errors,
            "processed_at_utc": reference.isoformat(),
            "safety": dict(SAFETY),
        }
    capture_dir = output_dir / "captures" / request_id
    books_dir = capture_dir / "books"
    try:
        city_passport_report = read_state(city_passport) if city_passport is not None else {}
        attempts = max(1, min(int(source_sync_retry_attempts), 3))
        retry_delay = max(0.0, min(float(source_sync_retry_delay_seconds), 30.0))
        capture_attempts: list[dict[str, Any]] = []
        timing_snapshot: dict[str, Any] = {}
        ladder_summary: dict[str, Any] = {}
        atomic: dict[str, Any] = {}
        event: dict[str, Any] | None = None
        status = "NO_EVIDENCE"
        reasons: list[str] = []
        city_context: dict[str, Any] = {}
        causal_stage_timing: dict[str, Any] = {
            "schema_version": "transition_exact_capture_stage_timing_v1",
            "source_first_seen_at_utc": request.get("source_first_seen_at_utc"),
            "source_claimed_at_utc": (
                (request.get("pre_ladder_trigger_claim") or {}).get("claimed_at_utc")
                if isinstance(request.get("pre_ladder_trigger_claim"), dict)
                else None
            ),
            "request_created_at_utc": request.get("bridge_emitted_at_utc"),
            "atomic_worker_received_at_utc": reference.isoformat(),
            "decision_influence": False,
        }
        for attempt_index in range(attempts):
            attempt_reference = reference if attempt_index == 0 else clock()
            if attempt_reference.tzinfo is None:
                raise ValueError("source sync retry clock must be timezone-aware")
            attempt_reference = attempt_reference.astimezone(timezone.utc)
            timing_snapshot = causal_timing_snapshot(
                timing,
                station=station,
                local_date=local_date,
                captured_at=attempt_reference,
            )
            ladder_summary = ladder_capture(
                cache,
                books_dir,
                workers,
                timeout,
                {local_date},
                {station},
                None,
                None,
                priority_target={
                    "station": station,
                    "local_date": local_date,
                    "target_temperature": request.get("target_temperature"),
                    "token_id": (
                        (request.get("target_bucket") or {}).get("token_id")
                        if isinstance(request.get("target_bucket"), dict) else None
                    ),
                    "side": "YES",
                },
            )
            capture_completed = clock().astimezone(timezone.utc)
            priority_exact_received = _time(
                ladder_summary.get("priority_exact_received_at_utc")
            ) or capture_completed
            source = json.loads(
                (books_dir / "latest.json").read_text(encoding="utf-8")
            )
            atomic_source, source_binding = bind_request_source_for_atomic(
                source, request,
            )
            atomic = atomic_builder(atomic_source, attempt_reference)
            atomic["request_source_binding"] = source_binding
            city_context = city_passport_causal_context(
                city_passport_report,
                station=station,
                captured_at=attempt_reference,
            )
            # Read-only explanatory context is attached after weather and book
            # construction. validate_atomic() does not read it.
            atomic["city_passport_v2_context"] = city_context
            atomic["event_trigger"] = {
                "schema_version": REQUEST_SCHEMA_VERSION,
                "request_id": request_id,
                "station": station,
                "local_date": local_date,
                "observed_at_utc": request.get("observed_at_utc"),
                "captured_at_utc": request.get("captured_at_utc"),
                "previous_max_native": request.get("previous_max_native"),
                "new_max_native": request.get("new_max_native"),
                "reached_advance": request.get("reached_advance"),
                "decision_influence": False,
            }
            atomic_json(capture_dir / "atomic.json", atomic)
            status, reasons, event = validate_atomic(atomic, request)
            roles = (
                event.get("ladder_roles")
                if isinstance(event, dict) and isinstance(event.get("ladder_roles"), dict)
                else {}
            )
            target_role = (
                roles.get("higher_step_1_yes")
                if isinstance(roles.get("higher_step_1_yes"), dict) else {}
            )
            priority_token_id = str(
                ladder_summary.get("priority_exact_token_id") or ""
            )
            validated_target_token_id = str(target_role.get("token_id") or "")
            if (
                priority_token_id
                and validated_target_token_id
                and priority_token_id != validated_target_token_id
            ):
                reasons = sorted(set(reasons) | {
                    "priority_exact_token_identity_mismatch",
                })
                status = "NO_EVIDENCE"
            causal_stage_timing.update({
                "exact_capture_started_at_utc": attempt_reference.isoformat(),
                "exact_book_fetch_completed_at_utc": (
                    priority_exact_received.isoformat()
                ),
                # Event lookup, token selection and book fetch are one
                # bounded capture call.  We record the common completion
                # clock instead of inventing finer timestamps the collector
                # cannot independently prove.
                "exact_event_resolved_at_utc": priority_exact_received.isoformat(),
                "exact_token_resolved_at_utc": priority_exact_received.isoformat(),
                "resolution_granularity": "combined_event_token_book_capture",
                "exact_event_slug": (
                    event.get("event_slug") or event.get("slug")
                    if isinstance(event, dict) else None
                ),
                "exact_token_id": validated_target_token_id or None,
                "priority_exact_token_id": priority_token_id or None,
                "validated_target_token_id": validated_target_token_id or None,
                "priority_exact_snapshot": ladder_summary.get(
                    "priority_exact_snapshot"
                ),
                "book_snapshot_at_utc": (
                    target_role.get("captured_at_utc")
                    or target_role.get("book_timestamp")
                ),
                "book_snapshot_sha256": (
                    hashlib.sha256(json.dumps(
                        target_role, ensure_ascii=False, sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8")).hexdigest()
                    if target_role else None
                ),
                "validation_status": status,
            })
            capture_attempts.append({
                "attempt": attempt_index + 1,
                "captured_at_utc": attempt_reference.isoformat(),
                "status": status,
                "reasons": reasons,
                "capture_generation_id": (
                    event.get("capture_generation_id")
                    if isinstance(event, dict) else None
                ),
                "decision_influence": False,
            })
            retryable = bool(reasons) and set(reasons) <= SOURCE_SYNC_RETRY_REASONS
            if status == "PROVEN" or not retryable or attempt_index + 1 >= attempts:
                break
            # Do not publish the too-early snapshot.  Give the independently
            # collected station source a bounded chance to reach the atomic
            # generation, then rebuild both weather and all four books.
            shutil.rmtree(books_dir, ignore_errors=True)
            sleep_fn(retry_delay)
        outer_attempt_count = max(1, int(request_attempt_count))
        prior_history = [
            dict(value) for value in (prior_request_attempt_history or [])
            if isinstance(value, dict)
        ]
        lineage_complete = (
            len(prior_history) == outer_attempt_count - 1
            and [value.get("attempt") for value in prior_history]
            == list(range(1, outer_attempt_count))
        )
        request_attempt_history = prior_history + [{
            "attempt": outer_attempt_count,
            "status": status,
            "reasons": list(reasons),
            "capture_attempts": capture_attempts,
            "decision_influence": False,
        }]
        first_valid_request_attempt = bool(
            status == "PROVEN"
            and lineage_complete
            and all(value.get("status") != "PROVEN" for value in prior_history)
        )
        bundle_path = capture_dir / "evidence_bundle.json.gz"
        reached_advance = build_reached_advance(
            station=station,
            local_date=local_date,
            previous_reached=request.get("previous_max_native"),
            new_reached=request.get("new_max_native"),
            native_unit=request.get("native_unit"),
            observation_time_utc=request.get("observed_at_utc"),
            source=request.get("trigger_source"),
            generation=(
                event.get("capture_generation_id")
                if isinstance(event, dict) else None
            ),
        )
        atomic_gzip_json(bundle_path, {
            "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
            "request": request,
            "ladder_summary": ladder_summary,
            "ladder_latest": source,
            "atomic_probability_passport": atomic,
            "request_source_binding": atomic.get("request_source_binding"),
            "causal_stage_timing": causal_stage_timing,
            "peak_timing_snapshot": timing_snapshot,
            "city_passport_v2_context": city_context,
            "capture_attempts": capture_attempts,
            "request_attempt_count": outer_attempt_count,
            "request_attempt_history": request_attempt_history,
            "request_attempt_lineage_complete": lineage_complete,
            "first_valid_request_attempt": first_valid_request_attempt,
            "validation": {"status": status, "reasons": reasons},
            "reached_advance": reached_advance,
            "safety": dict(SAFETY),
        })
        # The gzip bundle contains every causal input and output needed for
        # replay.  Remove only the duplicate uncompressed working tree after
        # the bundle is durably replaced; failures retain the temp evidence.
        shutil.rmtree(books_dir)
        (capture_dir / "atomic.json").unlink()
    except Exception as exc:  # fail closed and retain an auditable result
        return {
            "schema_version": SCHEMA_VERSION,
            "request_id": request_id,
            "station": station,
            "local_date": local_date,
            "status": "BROKEN",
            "reasons": [f"capture_failed:{type(exc).__name__}"],
            "processed_at_utc": reference.isoformat(),
            "safety": dict(SAFETY),
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "station": station,
        "local_date": local_date,
        "status": status,
        "reasons": reasons,
        "trigger": {
            "previous_max_native": request.get("previous_max_native"),
            "new_max_native": request.get("new_max_native"),
            "observed_at_utc": request.get("observed_at_utc"),
            "captured_at_utc": request.get("captured_at_utc"),
            "reached_advance": reached_advance,
        },
        "capture_generation_id": (
            event.get("capture_generation_id") if isinstance(event, dict) else None
        ),
        "atomic_source_status": (
            event.get("source_status") if isinstance(event, dict) else None
        ),
        "required_roles": list(REQUIRED_ROLES),
        "ladder_summary": ladder_summary,
        "artifact": str(bundle_path),
        "artifact_compression": "gzip",
        "capture_attempt_count": len(capture_attempts),
        "causal_stage_timing": causal_stage_timing,
        "request_attempt_history": request_attempt_history,
        "request_attempt_lineage_complete": lineage_complete,
        "first_valid_request_attempt": first_valid_request_attempt,
        "city_passport_v2_context_status": city_context.get("status"),
        "city_passport_v2_sha256": city_context.get("passport_sha256"),
        "processed_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    }


def run_cycle(
    *,
    requests: Path,
    state_path: Path,
    output_dir: Path,
    cache: Path,
    limit: int = MAX_REQUESTS_PER_RUN,
    ingest_limit: int = MAX_REQUESTS_INGEST_PER_RUN,
    workers: int = 8,
    timeout: float = 8.0,
    timing: Path | None = None,
    city_passport: Path | None = None,
    reference: datetime | None = None,
    ladder_capture: Callable[..., dict[str, Any]] = capture_ladder,
    atomic_builder: Callable[[dict[str, Any], datetime], dict[str, Any]] = build_atomic,
    source_sync_retry_attempts: int = SOURCE_SYNC_RETRY_ATTEMPTS,
    source_sync_retry_delay_seconds: float = SOURCE_SYNC_RETRY_DELAY_SECONDS,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock: Callable[[], datetime] = utc_now,
) -> dict[str, Any]:
    now = reference or utc_now()
    previous = read_state(state_path)
    offset = int(previous.get("request_journal_offset") or 0)
    processed_ids = {
        str(value) for value in previous.get("processed_request_ids") or [] if value
    }
    queued_rows = [
        value for value in previous.get("queued_requests") or []
        if isinstance(value, dict) and isinstance(value.get("request"), dict)
    ]
    pending_rows = [
        value for value in previous.get("pending_requests") or []
        if isinstance(value, dict) and isinstance(value.get("request"), dict)
    ]
    run_limit = min(max(0, limit), MAX_REQUESTS_PER_RUN)
    bounded_ingest_limit = min(max(0, ingest_limit), MAX_REQUESTS_INGEST_PER_RUN)
    rows, next_offset, failures = read_request_tail(
        requests, offset, bounded_ingest_limit,
    )
    results = list(failures)
    fresh_candidates = list(queued_rows)
    fresh_candidates.extend({
        "request": request,
        "queued_at_utc": now.isoformat(),
    } for request in rows)

    # A station maximum is perishable evidence.  Newly ingested, never-tried
    # requests therefore take precedence over retrying an older incomplete
    # source generation.  Every unselected row remains explicit in state; no
    # event is skipped or silently consumed when the journal cursor advances.
    fresh_candidates.sort(
        key=lambda value: (
            _time(value["request"].get("captured_at_utc"))
            or datetime.min.replace(tzinfo=timezone.utc),
            str(value["request"].get("request_id") or ""),
        ),
        reverse=True,
    )
    fresh_now = fresh_candidates[:run_limit]
    fresh_later = fresh_candidates[run_limit:]
    remaining_slots = max(0, run_limit - len(fresh_now))
    # Quote-cache replacement wakes this worker. Retrying every pending row
    # with the fresh-request inner retry loop made the canonical worker almost
    # permanently active under an incomplete upstream generation. Process one
    # pending row per cache generation and rotate it to the back when it still
    # needs evidence. Fresh requests keep all slots and their bounded inner
    # source-sync retries.
    pending_slots = min(remaining_slots, MAX_PENDING_RETRIES_PER_RUN)
    pending_now = pending_rows[:pending_slots]
    next_pending = list(pending_rows[pending_slots:])
    queue = [
        (value["request"], 0, now.isoformat(), "FRESH_UNATTEMPTED", [])
        for value in fresh_now
    ]
    queue.extend(
        (
            value["request"],
            int(value.get("attempt_count") or 0),
            str(value.get("first_pending_at_utc") or now.isoformat()),
            "PENDING_RETRY",
            value.get("attempt_history") or [],
        )
        for value in pending_now
    )
    fresh_processed = 0
    pending_retries_processed = 0
    for request, prior_attempts, first_pending_at, queue_class, prior_history in queue:
        request_id = str(request.get("request_id") or "")
        captured_at = _time(request.get("captured_at_utc"))
        queue_delay_seconds = (
            max(0.0, (now - captured_at).total_seconds())
            if captured_at is not None else None
        )
        if request_id in processed_ids:
            results.append({
                "schema_version": SCHEMA_VERSION,
                "request_id": request_id,
                "status": "DUPLICATE_SUPPRESSED",
                "reasons": ["request_already_processed"],
                "processed_at_utc": now.isoformat(),
                "queue_class": queue_class,
                "capture_start_sla_seconds": CAPTURE_START_SLA_SECONDS,
                "source_to_capture_start_seconds": queue_delay_seconds,
                "capture_start_sla_met": (
                    queue_delay_seconds is not None
                    and queue_delay_seconds <= CAPTURE_START_SLA_SECONDS
                ),
                "safety": dict(SAFETY),
            })
            continue
        result = process_request(
            request,
            cache=cache,
            output_dir=output_dir,
            reference=now,
            workers=workers,
            timeout=timeout,
            timing=timing,
            city_passport=city_passport,
            ladder_capture=ladder_capture,
            atomic_builder=atomic_builder,
            source_sync_retry_attempts=(
                source_sync_retry_attempts
                if queue_class == "FRESH_UNATTEMPTED" else 1
            ),
            source_sync_retry_delay_seconds=source_sync_retry_delay_seconds,
            sleep_fn=sleep_fn,
            clock=clock,
            request_attempt_count=prior_attempts + 1,
            prior_request_attempt_history=prior_history,
        )
        attempt_count = prior_attempts + 1
        result["queue_class"] = queue_class
        result["capture_start_sla_seconds"] = CAPTURE_START_SLA_SECONDS
        result["source_to_capture_start_seconds"] = queue_delay_seconds
        result["capture_start_sla_met"] = (
            queue_delay_seconds is not None
            and queue_delay_seconds <= CAPTURE_START_SLA_SECONDS
        )
        if queue_class == "FRESH_UNATTEMPTED":
            fresh_processed += 1
        else:
            pending_retries_processed += 1
        result["request_attempt_count"] = attempt_count
        reason_set = set(result.get("reasons") or [])
        retryable = bool(reason_set) and reason_set <= PENDING_RETRY_REASONS
        first_pending_time = _time(first_pending_at)
        pending_age = (
            (now - first_pending_time).total_seconds()
            if first_pending_time is not None else MAX_PENDING_RETRY_AGE_SECONDS + 1
        )
        if (
            retryable
            and attempt_count < MAX_PENDING_RETRY_ATTEMPTS
            and pending_age <= MAX_PENDING_RETRY_AGE_SECONDS
        ):
            result["retry_scheduled"] = True
            result["retry_reason"] = "atomic_market_or_source_temporarily_incomplete"
            next_pending.append({
                "request": request,
                "attempt_count": attempt_count,
                "attempt_history": result.get("request_attempt_history") or [],
                "first_pending_at_utc": first_pending_at,
                "last_attempt_at_utc": now.isoformat(),
            })
        else:
            if retryable:
                result["status"] = "BROKEN"
                result["reasons"] = sorted(
                    reason_set | {"transient_retry_budget_exhausted"}
                )
                result["retry_scheduled"] = False
            processed_ids.add(request_id)
        results.append(result)
    state = {
        "schema_version": "station_max_jump_atomic_state_v1",
        "updated_at_utc": now.isoformat(),
        "request_journal": str(requests),
        "request_journal_offset": next_offset,
        "processed_request_ids": sorted(processed_ids)[-5000:],
        "queued_requests": fresh_later,
        "queued_request_count": len(fresh_later),
        "pending_requests": next_pending,
        "pending_request_count": len(next_pending),
        "last_results": results,
        "status_counts": {
            status: sum(row.get("status") == status for row in results)
            for status in ("PROVEN", "NO_EVIDENCE", "BROKEN", "DUPLICATE_SUPPRESSED")
        },
        "queue_health": {
            "policy": "fresh_unattempted_newest_first_then_pending_retry",
            "capture_start_sla_seconds": CAPTURE_START_SLA_SECONDS,
            "fresh_requests_ingested": len(rows),
            "fresh_requests_processed": fresh_processed,
            "pending_retries_processed": pending_retries_processed,
            "queued_request_count": len(fresh_later),
            "pending_retry_count": len(next_pending),
            "pending_retry_limit_per_cache_generation": (
                MAX_PENDING_RETRIES_PER_RUN
            ),
            "pending_retry_inner_source_sync_attempts": 1,
        },
        "safety": dict(SAFETY),
    }
    atomic_json(state_path, state)
    atomic_json(output_dir / "latest.json", state)
    append_jsonl(output_dir / "results.jsonl", results)
    completed_bundles = [
        {
            "request_id": row.get("request_id"),
            "artifact": row.get("artifact"),
            "status": row.get("status"),
        }
        for row in results
        if row.get("request_id") and row.get("artifact")
    ]
    if completed_bundles:
        # This is deliberately separate from latest.json.  Empty quote-cache
        # cycles must not wake the Transition V2 observer; only a durably
        # completed evidence bundle is an actionable observation event.
        atomic_json(output_dir / "observer_trigger.json", {
            "schema_version": "station_max_jump_atomic_observer_trigger_v1",
            "generated_at_utc": now.isoformat(),
            "completed_bundles": completed_bundles,
            "decision_influence": False,
            "safety": dict(SAFETY),
        })
    return state


def run_until_request_journal_quiet(
    *,
    requests: Path,
    state_path: Path,
    output_dir: Path,
    cache: Path,
    quiet_seconds: float = 5.0,
    max_passes: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
    **cycle_kwargs: Any,
) -> dict[str, Any]:
    """Drain requests appended while the canonical oneshot is already active.

    systemd path events are coalesced while a triggered oneshot is running. A
    quote-cache replacement can therefore start this worker just before the
    source bridge appends the reached request. One bounded quiet recheck of the
    durable journal closes that race without a second writer or worker.
    """

    bounded_passes = max(1, min(int(max_passes), 5))
    bounded_quiet = max(0.0, min(float(quiet_seconds), 10.0))
    aggregate_results: list[dict[str, Any]] = []
    completed_bundles: list[dict[str, Any]] = []
    state: dict[str, Any] = {}
    passes = 0
    for pass_index in range(bounded_passes):
        passes += 1
        state = run_cycle(
            requests=requests,
            state_path=state_path,
            output_dir=output_dir,
            cache=cache,
            **cycle_kwargs,
        )
        rows = [
            row for row in state.get("last_results") or []
            if isinstance(row, dict)
        ]
        aggregate_results.extend(rows)
        completed_bundles.extend(
            {
                "request_id": row.get("request_id"),
                "artifact": row.get("artifact"),
                "status": row.get("status"),
            }
            for row in rows
            if row.get("request_id") and row.get("artifact")
        )
        if pass_index + 1 >= bounded_passes:
            break
        if bounded_quiet:
            sleep_fn(bounded_quiet)
        offset = int(state.get("request_journal_offset") or 0)
        newly_appended, _, malformed = read_request_tail(requests, offset, 1)
        if not newly_appended and not malformed and not state.get("queued_request_count"):
            break

    state["last_results"] = aggregate_results
    state["status_counts"] = {
        status: sum(row.get("status") == status for row in aggregate_results)
        for status in ("PROVEN", "NO_EVIDENCE", "BROKEN", "DUPLICATE_SUPPRESSED")
    }
    queue_health = dict(state.get("queue_health") or {})
    queue_health.update({
        "journal_drain_policy": "bounded_quiet_recheck_same_canonical_worker",
        "journal_drain_passes": passes,
        "journal_drain_quiet_seconds": bounded_quiet,
        "journal_race_closed": True,
    })
    state["queue_health"] = queue_health
    atomic_json(state_path, state)
    atomic_json(output_dir / "latest.json", state)
    if completed_bundles:
        atomic_json(output_dir / "observer_trigger.json", {
            "schema_version": "station_max_jump_atomic_observer_trigger_v1",
            "generated_at_utc": utc_now().isoformat(),
            "completed_bundles": completed_bundles,
            "decision_influence": False,
            "safety": dict(SAFETY),
        })
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--requests", type=Path,
        default=ROOT / "outputs" / "station_max_jump_atomic_v1" / "requests.jsonl",
    )
    parser.add_argument(
        "--state", type=Path,
        default=ROOT / "outputs" / "station_max_jump_atomic_v1" / "state.json",
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=ROOT / "outputs" / "station_max_jump_atomic_v1",
    )
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument(
        "--timing", type=Path,
        default=ROOT / "outputs" / "peak_timing_shadow_v2" / "state.json",
    )
    parser.add_argument(
        "--city-passport", type=Path,
        default=ROOT / "outputs" / "city_passport_v2" / "latest.json",
    )
    parser.add_argument("--limit", type=int, default=MAX_REQUESTS_PER_RUN)
    parser.add_argument(
        "--ingest-limit", type=int, default=MAX_REQUESTS_INGEST_PER_RUN,
    )
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument(
        "--source-sync-retry-attempts", type=int,
        default=SOURCE_SYNC_RETRY_ATTEMPTS,
    )
    parser.add_argument(
        "--source-sync-retry-delay-seconds", type=float,
        default=SOURCE_SYNC_RETRY_DELAY_SECONDS,
    )
    parser.add_argument("--journal-drain-quiet-seconds", type=float, default=5.0)
    parser.add_argument("--journal-drain-max-passes", type=int, default=3)
    args = parser.parse_args()
    result = run_until_request_journal_quiet(
        requests=args.requests,
        state_path=args.state,
        output_dir=args.output_dir,
        cache=args.cache,
        timing=args.timing,
        city_passport=args.city_passport,
        limit=args.limit,
        ingest_limit=args.ingest_limit,
        workers=args.workers,
        timeout=args.timeout,
        source_sync_retry_attempts=args.source_sync_retry_attempts,
        source_sync_retry_delay_seconds=args.source_sync_retry_delay_seconds,
        quiet_seconds=args.journal_drain_quiet_seconds,
        max_passes=args.journal_drain_max_passes,
    )
    print(json.dumps({
        "status_counts": result["status_counts"],
        "request_journal_offset": result["request_journal_offset"],
        "decision_influence": False,
    }, sort_keys=True))
    return 1 if result["status_counts"]["BROKEN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
