#!/usr/bin/env python3
"""Bridge proven same-station NOAA high-water jumps into atomic evidence capture.

This bridge is observation-only.  It reads the compact weather generation
published by ``capture_temperature_ladder_books.py`` and emits the existing
``station_max_jump_atomic_request_v1`` contract only when the retained
same-station high-water advances with complete causal identity.  It cannot
select a bucket, open a position, alter sizing, or send an order.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.market_source_passports import (  # noqa: E402
    NOAA_WRH_SETTLEMENT_STATIONS,
    market_source_passport,
)
from core.event_source_authority_v1 import (  # noqa: E402
    NOAA_WRH,
    declared_event_station_dates,
    exact_event_source_authority,
    runtime_source_passport,
)
from core.peak_timing_advisory import ICAO_TIMEZONES  # noqa: E402
from core.noaa_direct_intake_v1 import observed_temperature_c  # noqa: E402
from core.transition_reached_advance_v1 import build_reached_advance  # noqa: E402
from core.transition_market_interval_v1 import (  # noqa: E402
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
    adjacent_market_interval_transition,
    transition_event_identity as market_interval_event_identity,
)
from work.wu_registry import WU_META  # noqa: E402
from work.stream_json_fields import read_mapping_subset  # noqa: E402


SCHEMA_VERSION = "station_max_jump_source_bridge_v1"
REQUEST_SCHEMA_VERSION = "station_max_jump_atomic_request_v1"
WEATHER_SCHEMA_VERSION = "temperature_ladder_weather_latest_v1"
EVIDENCE_SCHEMA_VERSION = "aviation_station_day_high_water_v1"
TRIGGER_CLAIM_SCHEMA_VERSION = "source_first_seen_reached_trigger_claim_state_v2"
DEFAULT_TRIGGER_CLAIM_STATE = Path(
    "/var/lib/weather-source-first-seen-reached-trigger-v1/state.json"
)
DEFAULT_SOURCE_CONTRACT = Path(
    "/opt/weather-hunt/state/server68/outputs/"
    "settlement_source_identity_runtime_v1/latest.json"
)
DEFAULT_WU_INTRADAY_STATE = Path(
    "/opt/weather-hunt/new-chat/outputs/"
    "wu_intraday_station_observations/state.json"
)
DEFAULT_HKO_OFFICIAL_SNAPSHOT = Path(
    "/opt/weather-hunt/new-chat/outputs/hko_official_temperature_latest.json"
)
DEFAULT_SOURCE_RECEIPT = Path(
    "/opt/weather-hunt/new-chat/outputs/source_high_water_receipt_v1/latest.json"
)
DEFAULT_FAST_PATH_STATE = Path(
    "/opt/weather-hunt/new-chat/outputs/"
    "station_max_jump_source_bridge_v1/fast_path_state.json"
)
FAST_PATH_SCHEMA_VERSION = "source_receipt_reached_fast_path_v1"
SOURCE_RECEIPT_PRECISE_TEMPERATURE_BOUNDARY_UTC = datetime(
    2026, 9, 1, 6, 22, 38, tzinfo=timezone.utc,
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

TRANSITION_IDENTITY_SCHEMA_VERSION = "transition_event_identity_v1"
MAX_TEMPERATURE_ROUNDING_EPSILON_C = 0.001
SEPARATE_SOURCE_PROVIDERS = {"WU", "HKO"}
PROVIDER_ROUTE_BOUNDARY_ID = (
    "HKO_WU_EXACT_SOURCE_TRANSITION_ROUTE_V1_20260828T131600Z"
)
FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID = (
    "FAHRENHEIT_MARKET_INTERVAL_ROUTE_V1_20260828T141500Z"
)
FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC = datetime(
    2026, 8, 28, 14, 15, tzinfo=timezone.utc,
)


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


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_relevant_wu_state(
    path: Path,
    source_contract: dict[str, Any],
) -> dict[str, Any]:
    """Read only WU station-days named by the current event-source contract."""

    wanted = {
        f"{station}|{local_date}"
        for station, local_date in declared_event_station_dates(
            source_contract,
            provider="WU",
        )
    }
    try:
        return read_mapping_subset(
            path,
            "station_days",
            wanted,
            value_fields={"schema_version", "safety"},
        )
    except (OSError, ValueError):
        # Preserve the prior fail-closed contract. An unreadable or malformed
        # WU state becomes an empty payload and cannot emit a transition.
        return {}


def _reported_whole_f(value_c: float) -> float:
    """Match the market contract's positive whole-degree Fahrenheit display."""

    return float(math.floor((value_c * 9.0 / 5.0 + 32.0) + 0.5))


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


def fahrenheit_forward_station_days_from_requests(
    path: Path,
) -> set[tuple[str, str]]:
    """Recover durable forward route proof from immutable request receipts."""

    station_days: set[tuple[str, str]] = set()
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return station_days
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or row.get("market_unit") != "F":
                continue
            first_seen = _time(row.get("source_first_seen_at_utc"))
            station = str(row.get("station") or "").upper()
            local_date = str(row.get("local_date") or "")
            if (
                first_seen is not None
                and first_seen >= FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC
                and station
                and local_date
            ):
                station_days.add((station, local_date))
    return station_days


def _sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _market_reached(raw_max: float, authority: dict[str, Any]) -> float:
    """Project a source maximum into the exact event bucket semantics."""

    provider = str(authority.get("provider") or "").upper()
    bucket_rule = str(authority.get("bucket_rule") or "").lower()
    if provider == "HKO" and bucket_rule == "one_decimal_floor":
        return float(math.floor(raw_max + 1e-9))
    if provider == "WU" and bucket_rule == "reported_whole_degree":
        if abs(raw_max - round(raw_max)) > MAX_TEMPERATURE_ROUNDING_EPSILON_C:
            raise ValueError("wu_reported_whole_degree_not_integral")
        return float(round(raw_max))
    raise ValueError("provider_bucket_semantics_not_supported")


def _wu_receipt(
    authority: dict[str, Any], payload: dict[str, Any], captured: datetime,
) -> tuple[dict[str, Any] | None, str]:
    station = str(authority.get("station") or "").upper()
    local_date = str(authority.get("local_date") or "")
    if payload.get("schema_version") != "wu_intraday_station_observations_state_v1":
        return None, "wu_intraday_state_schema_mismatch"
    safety = payload.get("safety") if isinstance(payload.get("safety"), dict) else {}
    if not (
        safety.get("paper_only") is True
        and safety.get("shadow_only") is True
        and safety.get("decision_influence") is False
        and safety.get("orders_sent") is False
        and safety.get("telegram_sent") is False
        and safety.get("live_changed") is False
        and safety.get("risk_changed") is False
    ):
        return None, "wu_intraday_state_safety_invalid"
    rows = payload.get("station_days")
    rows = rows if isinstance(rows, dict) else {}
    row = rows.get(f"{station}|{local_date}")
    if not isinstance(row, dict):
        matches = [
            value for value in rows.values()
            if isinstance(value, dict)
            and str(value.get("station") or "").upper() == station
            and str(value.get("local_date") or "") == local_date
        ]
        if len(matches) != 1:
            return None, "wu_exact_station_day_missing_or_duplicate"
        row = matches[0]
    evidence = row.get("station_day_high_water_evidence")
    evidence = evidence if isinstance(evidence, dict) else row
    expected_id = str(evidence.get("expected_observation_id") or "").upper()
    observed_ids = {
        str(value or "").upper() for value in evidence.get("observation_ids") or []
        if str(value or "")
    }
    raw_max = _number(evidence.get("station_day_max_native"))
    observed = _time(evidence.get("station_day_max_observed_at_utc"))
    first_seen = _time(evidence.get("station_day_max_first_seen_at_utc"))
    payload_hash = str(
        evidence.get("station_day_max_source_payload_sha256") or ""
    ).lower()
    reasons: list[str] = []
    if row.get("status") != "PROVEN":
        reasons.append("wu_station_day_not_proven")
    if str(evidence.get("station") or "").upper() != station:
        reasons.append("wu_station_mismatch")
    if str(evidence.get("local_date") or "") != local_date:
        reasons.append("wu_local_date_mismatch")
    if str(evidence.get("native_unit") or "").upper() != "C":
        reasons.append("wu_unit_mismatch")
    if evidence.get("query_role") != "settlement":
        reasons.append("wu_query_role_not_settlement")
    if evidence.get("settlement_source_identity_status") != "PROVEN":
        reasons.append("wu_source_identity_not_proven")
    if evidence.get("settlement_query_matches_registry") is not True:
        reasons.append("wu_registry_identity_not_proven")
    if not expected_id or expected_id != station or observed_ids != {station}:
        reasons.append("wu_observation_identity_not_exact")
    if raw_max is None or observed is None or first_seen is None:
        reasons.append("wu_high_water_receipt_incomplete")
    elif not observed <= first_seen <= captured:
        reasons.append("wu_high_water_clock_invalid")
    try:
        timezone_name = str(
            (WU_META.get(station) or {}).get("timezone")
            or ICAO_TIMEZONES.get(station) or ""
        )
        if not timezone_name or observed is None or (
            observed.astimezone(ZoneInfo(timezone_name)).date().isoformat()
            != local_date
        ):
            reasons.append("wu_observation_local_date_mismatch")
    except (KeyError, ValueError):
        reasons.append("wu_observation_local_date_mismatch")
    if len(payload_hash) != 64 or any(c not in "0123456789abcdef" for c in payload_hash):
        reasons.append("wu_source_payload_hash_invalid")
    if reasons:
        return None, sorted(set(reasons))[0]
    sequence: list[dict[str, Any]] = []
    for value in row.get("normalized_observations") or []:
        if not isinstance(value, dict):
            continue
        item_time = _time(value.get("observed_at_utc"))
        item_temp = _number(value.get("temp_native"))
        if item_time is not None and item_temp is not None and item_time <= captured:
            sequence.append({
                "observed_at_utc": item_time.isoformat(),
                "observed_at_local": value.get("observed_at_local"),
                "temp_native": item_temp,
                "native_unit": "C",
            })
    source_event_id = _sha256({
        "provider": "WU", "station": station, "local_date": local_date,
        "raw_max_native": raw_max, "observed_at_utc": observed.isoformat(),
        "source_payload_sha256": payload_hash,
    })
    return {
        "provider": "WU", "station": station, "local_date": local_date,
        "raw_max_native": raw_max,
        "reached_native": _market_reached(raw_max, authority),
        "observed_at_utc": observed.isoformat(),
        "first_seen_at_utc": first_seen.isoformat(),
        "source_observation_id": expected_id,
        "source_event_id": source_event_id,
        "source_payload_sha256": payload_hash,
        "causal_temperature_sequence": sequence,
        "trigger_source": "wu_intraday_settlement_station_high_water",
    }, "provider_source_receipt_proven"


def _hko_receipt(
    authority: dict[str, Any], payload: dict[str, Any], captured: datetime,
) -> tuple[dict[str, Any] | None, str]:
    station = str(authority.get("station") or "").upper()
    local_date = str(authority.get("local_date") or "")
    raw_max = _number(payload.get("hko_running_daily_max_c"))
    observed = _time(payload.get("observed_at_utc"))
    first_seen = _time(payload.get("generated_at_utc"))
    reasons: list[str] = []
    if payload.get("schema_version") != "hko_official_temperature_v5":
        reasons.append("hko_snapshot_schema_mismatch")
    if station != "HKO" or str(payload.get("station") or "").upper() != station:
        reasons.append("hko_station_mismatch")
    if str(payload.get("actual_observation_station") or "").upper() != station:
        reasons.append("hko_observation_station_mismatch")
    if str(payload.get("date") or "") != local_date:
        reasons.append("hko_local_date_mismatch")
    if payload.get("settlement_source_status") != "verified_live_provisional":
        reasons.append("hko_live_settlement_source_not_verified")
    if payload.get("live_source_status") != "live_provisional_available":
        reasons.append("hko_live_source_unavailable")
    if raw_max is None or observed is None or first_seen is None:
        reasons.append("hko_high_water_receipt_incomplete")
    elif not observed <= first_seen <= captured:
        reasons.append("hko_high_water_clock_invalid")
    elif observed.astimezone(ZoneInfo("Asia/Hong_Kong")).date().isoformat() != local_date:
        reasons.append("hko_observation_local_date_mismatch")
    safety = payload.get("safety") if isinstance(payload.get("safety"), dict) else {}
    if not (
        safety.get("paper_only") is True
        and safety.get("orders_sent") is False
        and safety.get("telegram_sent") is False
        and safety.get("live_enabled") is False
        and safety.get("risk_changed") is False
    ):
        reasons.append("hko_safety_contract_invalid")
    if reasons:
        return None, sorted(set(reasons))[0]
    source_payload_hash = _sha256({
        key: payload.get(key) for key in (
            "schema_version", "collector_sha256", "station", "date",
            "observed_at_utc", "hko_current_temp_c", "hko_running_daily_max_c",
            "live_source", "live_source_url", "settlement_source_status",
        )
    })
    source_event_id = _sha256({
        "provider": "HKO", "station": station, "local_date": local_date,
        "raw_max_native": raw_max, "observed_at_utc": observed.isoformat(),
        "source_payload_sha256": source_payload_hash,
    })
    return {
        "provider": "HKO", "station": station, "local_date": local_date,
        "raw_max_native": raw_max,
        "reached_native": _market_reached(raw_max, authority),
        "observed_at_utc": observed.isoformat(),
        "first_seen_at_utc": first_seen.isoformat(),
        "source_observation_id": "HKO",
        "source_event_id": source_event_id,
        "source_payload_sha256": source_payload_hash,
        "causal_temperature_sequence": [{
            "observed_at_utc": observed.isoformat(),
            "observed_at_local": observed.astimezone(
                ZoneInfo("Asia/Hong_Kong")
            ).isoformat(),
            "temp_native": raw_max,
            "native_unit": "C",
        }],
        "trigger_source": "hko_official_running_daily_max",
    }, "provider_source_receipt_proven"


def provider_source_receipt(
    authority: dict[str, Any], *, wu_state: dict[str, Any],
    hko_snapshot: dict[str, Any], captured: datetime,
) -> tuple[dict[str, Any] | None, str]:
    provider = str(authority.get("provider") or "").upper()
    if authority.get("status") != "PROVEN":
        return None, "event_source_authority_not_proven"
    if authority.get("market_unit") != "C":
        return None, "market_unit_not_supported_by_celsius_transition_bridge"
    try:
        if provider == "WU":
            return _wu_receipt(authority, wu_state, captured)
        if provider == "HKO":
            return _hko_receipt(authority, hko_snapshot, captured)
    except ValueError as exc:
        return None, str(exc)
    return None, "provider_source_route_not_supported"


def build_provider_request(
    row: dict[str, Any], *, authority: dict[str, Any], receipt: dict[str, Any],
    previous_reached: float, weather_generation_id: str,
    weather_captured_at_utc: str,
) -> dict[str, Any]:
    station = str(authority["station"]).upper()
    local_date = str(authority["local_date"])
    reached = float(receipt["reached_native"])
    target = reached + 1.0
    transition_identity = {
        "station": station, "local_date": local_date,
        "reached_temperature": reached, "target_temperature": target,
        "source_event_id": receipt["source_event_id"],
    }
    transition_event_id = _sha256(transition_identity)
    reached_advance = build_reached_advance(
        station=station, local_date=local_date,
        previous_reached=previous_reached, new_reached=reached,
        native_unit="C", observation_time_utc=receipt["observed_at_utc"],
        source=receipt["trigger_source"], generation=weather_generation_id,
    )
    return {
        "schema_version": REQUEST_SCHEMA_VERSION,
        "request_id": transition_event_id,
        "station": station,
        "local_date": local_date,
        "previous_max_native": float(previous_reached),
        "new_max_native": reached,
        "observed_at_utc": receipt["observed_at_utc"],
        "captured_at_utc": weather_captured_at_utc,
        "transition_identity_schema_version": TRANSITION_IDENTITY_SCHEMA_VERSION,
        "transition_event_id": transition_event_id,
        "source_event_id": receipt["source_event_id"],
        "reached_temperature": reached,
        "target_temperature": target,
        "city": row.get("city"),
        "native_unit": "C",
        "market_unit": "C",
        "station_timezone": str(
            (WU_META.get(station) or {}).get("timezone")
            or ICAO_TIMEZONES.get(station) or ""
        ),
        "jump_native": round(reached - previous_reached, 6),
        "trigger_source": receipt["trigger_source"],
        "trigger_source_role": "authoritative_event_source",
        "trigger_generation_id": weather_generation_id,
        "source_first_seen_at_utc": receipt["first_seen_at_utc"],
        "source_observation_id": receipt["source_observation_id"],
        "observed_observation_id": receipt["source_observation_id"],
        "causal_reached_source_identity_status": "PROVEN",
        "source_first_seen_status": "PROVEN",
        "source_payload_sha256": receipt["source_payload_sha256"],
        "bridge_emitted_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_passport": runtime_source_passport(authority),
        "event_source_authority": authority,
        "event_source_contract_hash": authority["contract_hash"],
        "causal_temperature_sequence": receipt["causal_temperature_sequence"],
        "causal_temperature_sequence_status": "PROVEN",
        "reason": reached_advance.get("reason_code") if reached_advance else (
            "proven_provider_station_day_max_advanced"
        ),
        "reached_advance": reached_advance,
        **SAFETY,
    }


def apply_exact_trigger_claim(
    row: dict[str, Any],
    *,
    trigger_claim_state: dict[str, Any],
    weather_generation_id: str,
    weather_captured_at_utc: str,
    bridge_captured_at_utc: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Carry a pre-ladder reached transition into its post-ladder row.

    The trigger claim is written before the ladder updates canonical high-water.
    It is accepted only when every causal identity field matches the resulting
    same-station evidence.  This is a forward carry, never a price or weather
    fallback.
    """

    if trigger_claim_state.get("schema_version") != TRIGGER_CLAIM_SCHEMA_VERSION:
        return row, "trigger_claim_state_unavailable"
    facts = row.get("weather_facts")
    facts = facts if isinstance(facts, dict) else {}
    evidence = facts.get("same_station_aviation_high_water_evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    station = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    claims = trigger_claim_state.get("claims")
    claims = claims if isinstance(claims, dict) else {}
    observation_id = str(evidence.get("high_water_source_observation_id") or "")
    claim_key = f"{station}|{local_date}|{observation_id}"
    claim = claims.get(claim_key)
    # Before the full ladder catches up, its row still names the previous
    # observation.  Select one exact immutable pending claim by station/date
    # and the row's retained high-water.  Ambiguity fails closed and the full
    # ladder remains the fallback path.
    retained = _number(evidence.get("retained_station_day_high_water_c"))
    if not isinstance(claim, dict) and retained is not None:
        pending = [
            (key, value) for key, value in claims.items()
            if isinstance(value, dict)
            and str(value.get("station") or "").upper() == station
            and str(value.get("local_date") or "") == local_date
            and _number(value.get("canonical_ladder_high_water_c")) == retained
            and (_number(value.get("source_high_water_c")) or retained) > retained
        ]
        if len(pending) == 1:
            claim_key, claim = pending[0]
    if not isinstance(claim, dict):
        return row, "exact_trigger_claim_missing"

    captured = _time(evidence.get("capture_utc") or weather_captured_at_utc)
    claimed = _time(claim.get("claimed_at_utc"))
    first_seen = _time(evidence.get("high_water_first_seen_at_utc"))
    observed = _time(evidence.get("high_water_observation_utc"))
    claim_first_seen = _time(claim.get("source_first_seen_at_utc"))
    claim_observed = _time(claim.get("source_observed_at_utc"))
    previous_max = _number(claim.get("canonical_ladder_high_water_c"))
    source_high = _number(claim.get("source_high_water_c"))
    bridge_captured = _time(bridge_captured_at_utc or weather_captured_at_utc)
    if (
        claim.get("source_receipt_id")
        and claim_first_seen is not None
        and claim_first_seen < SOURCE_RECEIPT_PRECISE_TEMPERATURE_BOUNDARY_UTC
    ):
        return row, "trigger_claim_preboundary_replay_blocked"
    if str(row.get("capture_generation_id") or "") != weather_generation_id:
        return row, "trigger_claim_weather_generation_mismatch"
    if str(claim.get("station") or "").upper() != station:
        return row, "trigger_claim_station_mismatch"
    if str(claim.get("local_date") or "") != local_date:
        return row, "trigger_claim_local_date_mismatch"
    claim_observation_id = str(claim.get("source_observation_id") or "")
    if observation_id and retained == source_high and claim_observation_id != observation_id:
        return row, "trigger_claim_observation_id_mismatch"
    if previous_max is None or source_high is None or source_high <= previous_max:
        return row, "trigger_claim_transition_invalid"
    if retained is None or retained not in {previous_max, source_high}:
        return row, "trigger_claim_high_water_mismatch"
    if (
        captured is None
        or claimed is None
        or first_seen is None
        or observed is None
        or (
            retained == source_high
            and (
                claim_first_seen != first_seen
                or claim_observed != observed
                or claimed > captured
            )
        )
        or bridge_captured is None
        or not observed <= claim_observed <= claim_first_seen <= claimed <= bridge_captured
    ):
        return row, "trigger_claim_causal_clock_mismatch"

    carried = copy.deepcopy(row)
    carried_evidence = carried["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]
    carried_evidence["previous_station_day_high_water_c"] = previous_max
    carried_evidence["retained_station_day_high_water_c"] = source_high
    carried_evidence["high_water_observation_utc"] = claim_observed.isoformat()
    carried_evidence["high_water_first_seen_at_utc"] = claim_first_seen.isoformat()
    carried_evidence["high_water_source_observation_id"] = claim_observation_id
    carried_evidence["high_water_first_seen_status"] = "PROVEN"
    carried_evidence["capture_utc"] = bridge_captured.isoformat()
    sequence = [
        value for value in carried_evidence.get("recent_observations_c") or []
        if isinstance(value, dict)
    ]
    if not any(
        str(value.get("observed_at_utc") or "") == claim_observed.isoformat()
        for value in sequence
    ):
        sequence.append({
            "observed_at_utc": claim_observed.isoformat(),
            "temp_c": source_high,
        })
    carried_evidence["recent_observations_c"] = sequence
    carried["captured_at_utc"] = bridge_captured.isoformat()
    carried_evidence["pre_ladder_trigger_claim"] = {
        "schema_version": TRIGGER_CLAIM_SCHEMA_VERSION,
        "claim_key": claim_key,
        "claimed_at_utc": claimed.isoformat(),
        "previous_station_day_high_water_c": previous_max,
        "new_station_day_high_water_c": source_high,
        "weather_generation_id": weather_generation_id,
        "fast_path": retained == previous_max,
        "decision_influence": False,
    }
    return carried, "exact_pre_ladder_trigger_claim_carried"


def build_request(
    row: dict[str, Any],
    *,
    weather_generation_id: str,
    weather_captured_at_utc: str,
    event_source_authority: dict[str, Any] | None = None,
    require_event_source_authority: bool = False,
    market_rows: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    station = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    if event_source_authority is not None:
        if event_source_authority.get("status") != "PROVEN":
            return None, "event_source_authority_not_proven"
        if event_source_authority.get("provider") != NOAA_WRH:
            return None, "event_source_provider_not_noaa_wrh"
        if (
            event_source_authority.get("station") != station
            or event_source_authority.get("local_date") != local_date
        ):
            return None, "event_source_station_date_mismatch"
        if event_source_authority.get("market_unit") not in {"C", "F"}:
            return None, "market_unit_not_supported_by_transition_bridge"
        passport_payload = runtime_source_passport(event_source_authority)
    elif require_event_source_authority:
        return None, "event_source_authority_missing"
    else:
        if station not in NOAA_WRH_SETTLEMENT_STATIONS:
            return None, "not_noaa_wrh_settlement_station"
        passport = market_source_passport(station)
        if not (
            passport.market_station == station
            and passport.settlement_station == station
            and passport.live_temperature_station == station
        ):
            return None, "source_passport_identity_mismatch"
        passport_payload = passport.to_dict()
    timezone_name = str(ICAO_TIMEZONES.get(station) or "")
    if not timezone_name:
        return None, "station_timezone_missing"
    if str(row.get("capture_generation_id") or "") != weather_generation_id:
        return None, "weather_generation_mismatch"
    facts = row.get("weather_facts")
    facts = facts if isinstance(facts, dict) else {}
    contract = facts.get("market_source_contract_v10")
    contract = contract if isinstance(contract, dict) else {}
    evidence = facts.get("same_station_aviation_high_water_evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    if contract.get("date_aligned") is not True:
        return None, "source_contract_date_mismatch"
    if evidence.get("schema_version") != EVIDENCE_SCHEMA_VERSION:
        return None, "high_water_evidence_schema_mismatch"
    if evidence.get("status") != "PROVEN":
        return None, "high_water_evidence_not_proven"
    if evidence.get("physical_pass_guard_influence") is not True:
        return None, "high_water_physical_identity_unproven"
    if evidence.get("positive_selection_influence") is not False:
        return None, "high_water_selection_influence_not_false"
    identity_values = {
        str(evidence.get("station") or "").upper(),
        str(evidence.get("settlement_station") or "").upper(),
        str(evidence.get("market_station") or "").upper(),
        str(evidence.get("aviation_station") or "").upper(),
    }
    if identity_values != {station}:
        return None, "high_water_station_identity_mismatch"
    if str(evidence.get("local_date") or "") != local_date:
        return None, "high_water_local_date_mismatch"
    previous_max_c = _number(evidence.get("previous_station_day_high_water_c"))
    new_max_c = _number(evidence.get("retained_station_day_high_water_c"))
    if previous_max_c is None:
        return None, "previous_high_water_missing"
    if new_max_c is None or new_max_c <= previous_max_c:
        return None, "station_max_did_not_advance"
    observed = _time(evidence.get("high_water_observation_utc"))
    captured = _time(evidence.get("capture_utc") or weather_captured_at_utc)
    if observed is None or captured is None:
        return None, "causal_clock_missing"
    if observed > captured:
        return None, "observation_after_capture"
    if observed.astimezone(ZoneInfo(timezone_name)).date().isoformat() != local_date:
        return None, "observation_local_date_mismatch"
    first_seen = _time(evidence.get("high_water_first_seen_at_utc"))
    first_seen_observation_id = str(
        evidence.get("high_water_source_observation_id") or ""
    )
    first_seen_status = "NO_EVIDENCE"
    if evidence.get("high_water_first_seen_status") == "PROVEN":
        if first_seen is None or not first_seen_observation_id:
            return None, "source_first_seen_identity_incomplete"
        if not observed <= first_seen <= captured:
            return None, "source_first_seen_clock_invalid"
        first_seen_status = "PROVEN"
    raw_sequence = (
        evidence.get("recent_observations_c")
        if isinstance(evidence.get("recent_observations_c"), list) else []
    )
    market_unit = str(
        (event_source_authority or {}).get("market_unit") or "C"
    ).upper()
    causal_sequence: list[dict[str, Any]] = []
    for item in raw_sequence:
        if not isinstance(item, dict):
            continue
        item_time = _time(item.get("observed_at_utc"))
        item_temp = _number(item.get("temp_c"))
        if (
            item_time is None
            or item_temp is None
            or item_time > captured
            or item_time.astimezone(ZoneInfo(timezone_name)).date().isoformat()
            != local_date
        ):
            return None, "causal_temperature_sequence_invalid"
        causal_sequence.append({
            "observed_at_utc": item_time.isoformat(),
            "observed_at_local": item_time.astimezone(ZoneInfo(timezone_name)).isoformat(),
            "temp_native": (
                _reported_whole_f(item_temp) if market_unit == "F" else item_temp
            ),
            "native_unit": market_unit,
        })
    causal_sequence.sort(key=lambda item: item["observed_at_utc"])
    source_event_id = first_seen_observation_id
    if not source_event_id:
        return None, "source_event_identity_incomplete"
    previous_max = (
        _reported_whole_f(previous_max_c) if market_unit == "F" else previous_max_c
    )
    new_max = _reported_whole_f(new_max_c) if market_unit == "F" else new_max_c
    reached_bucket = None
    target_bucket = None
    if market_unit == "F":
        interval_transition, interval_reason = adjacent_market_interval_transition(
            market_rows or [],
            previous_max_c=previous_max_c,
            new_max_c=new_max_c,
        )
        if interval_transition is None:
            return None, interval_reason
        reached_bucket = interval_transition["reached_bucket"]
        target_bucket = interval_transition["target_bucket"]
        reached_temperature = reached_bucket["bucket_market_unit"]
        target_temperature = target_bucket["bucket_market_unit"]
        transition_identity, transition_event_id = market_interval_event_identity(
            station=station,
            local_date=local_date,
            source_event_id=source_event_id,
            reached_bucket=reached_bucket,
            target_bucket=target_bucket,
        )
        transition_identity_schema_version = MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
    else:
        reached_temperature = new_max
        target_temperature = new_max + 1.0
        transition_identity = {
            "station": station,
            "local_date": local_date,
            "reached_temperature": reached_temperature,
            "target_temperature": target_temperature,
            "source_event_id": source_event_id,
        }
        transition_event_id = hashlib.sha256(
            json.dumps(
                transition_identity, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        transition_identity_schema_version = TRANSITION_IDENTITY_SCHEMA_VERSION
    identity = {
        "station": station,
        "local_date": local_date,
        "previous_max_native": previous_max,
        "new_max_native": new_max,
        "observed_at_utc": observed.isoformat(),
        "captured_at_utc": captured.isoformat(),
    }
    # From this boundary forward a request is the transition event, not the
    # station-day.  This preserves 33->34 and 34->35 as separate candidates,
    # while replaying the same source event remains idempotent.
    request_id = transition_event_id
    reached_advance = build_reached_advance(
        station=station,
        local_date=local_date,
        previous_reached=previous_max,
        new_reached=new_max,
        native_unit=market_unit,
        observation_time_utc=observed.isoformat(),
        source="same_station_aviation_high_water",
        generation=weather_generation_id,
    )
    request = {
        "schema_version": REQUEST_SCHEMA_VERSION,
        "request_id": request_id,
        **identity,
        "transition_identity_schema_version": transition_identity_schema_version,
        "transition_event_id": transition_event_id,
        "source_event_id": source_event_id,
        "reached_temperature": reached_temperature,
        "target_temperature": target_temperature,
        "city": row.get("city"),
        "native_unit": market_unit,
        "market_unit": market_unit,
        "station_timezone": timezone_name,
        "jump_native": round(new_max - previous_max, 6),
        "trigger_source": "same_station_aviation_high_water",
        "trigger_source_role": "observation_only",
        "trigger_generation_id": weather_generation_id,
        "source_first_seen_at_utc": (
            first_seen.isoformat() if first_seen_status == "PROVEN" else None
        ),
        "source_observation_id": (
            first_seen_observation_id if first_seen_status == "PROVEN" else None
        ),
        "source_first_seen_status": first_seen_status,
        "bridge_emitted_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_passport": passport_payload,
        "event_source_authority": event_source_authority,
        "event_source_contract_hash": (
            event_source_authority.get("contract_hash")
            if event_source_authority else None
        ),
        "causal_temperature_sequence": causal_sequence,
        "causal_temperature_sequence_status": (
            "PROVEN" if causal_sequence else "NO_EVIDENCE"
        ),
        "reason": (
            reached_advance.get("reason_code")
            if reached_advance else "proven_same_station_day_max_advanced"
        ),
        "reached_advance": reached_advance,
        "source_previous_max_c": previous_max_c,
        "source_new_max_c": new_max_c,
        "reached_bucket": reached_bucket,
        "target_bucket": target_bucket,
        "fahrenheit_interval_route_boundary_id": (
            FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID
            if market_unit == "F" else None
        ),
        **SAFETY,
    }
    trigger_claim = evidence.get("pre_ladder_trigger_claim")
    if isinstance(trigger_claim, dict):
        request["pre_ladder_trigger_claim"] = trigger_claim
    return request, "request_created"


def expand_transition_requests(request: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand one observed max jump into every newly reached exact step.

    One source observation can advance the retained maximum by more than one
    market degree.  Delaying the intermediate steps until later ladder cycles
    makes their causal clock stale and can lose otherwise valid exact-next
    candidates.  Every expanded request keeps the same immutable source event
    and book-trigger generation, while its transition identity is unique by
    reached/target.
    """

    if (
        request.get("transition_identity_schema_version")
        == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
    ):
        # Range markets emit exactly one request when the observed maximum
        # enters a new listed market interval.  Expanding every Fahrenheit
        # degree would duplicate a two-degree bucket and invent a nonexistent
        # X+1 token.
        return [request]
    previous = _number(request.get("previous_max_native"))
    new = _number(request.get("new_max_native"))
    if previous is None or new is None or new <= previous:
        return []
    first_step = math.floor(previous + MAX_TEMPERATURE_ROUNDING_EPSILON_C) + 1
    last_step = math.floor(new + MAX_TEMPERATURE_ROUNDING_EPSILON_C)
    levels = [float(level) for level in range(first_step, last_step + 1)]
    if not levels:
        return [request]

    expanded: list[dict[str, Any]] = []
    for reached in levels:
        prior = reached - 1.0
        target = reached + 1.0
        transition_identity = {
            "station": request.get("station"),
            "local_date": request.get("local_date"),
            "reached_temperature": reached,
            "target_temperature": target,
            "source_event_id": request.get("source_event_id"),
        }
        transition_event_id = hashlib.sha256(
            json.dumps(
                transition_identity, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        row = dict(request)
        row.update({
            "request_id": transition_event_id,
            "transition_event_id": transition_event_id,
            "previous_max_native": prior,
            "new_max_native": reached,
            "reached_temperature": reached,
            "target_temperature": target,
            "jump_native": 1.0,
            "source_observed_max_native": new,
            "reason": "REACHED_STEP_FROM_MULTI_DEGREE_ADVANCE"
            if len(levels) > 1 else request.get("reason"),
            "reached_advance": build_reached_advance(
                station=str(request.get("station") or ""),
                local_date=str(request.get("local_date") or ""),
                previous_reached=prior,
                new_reached=reached,
                native_unit="C",
                observation_time_utc=str(request.get("observed_at_utc") or ""),
                source=str(request.get("trigger_source") or ""),
                generation=str(request.get("trigger_generation_id") or ""),
            ),
        })
        expanded.append(row)
    return expanded


def _semantic_request_projection(request: dict[str, Any]) -> dict[str, Any]:
    """Project only fields which must match the ladder-derived request.

    Capture/generation clocks intentionally differ: the fast request is
    created from the immutable receipt before the next full ladder generation.
    Source and transition identity, temperatures and causal observations must
    remain identical.
    """

    projection = {
        key: copy.deepcopy(request.get(key))
        for key in (
            "station", "local_date", "previous_max_native", "new_max_native",
            "reached_temperature", "target_temperature", "native_unit",
            "market_unit", "source_event_id", "source_observation_id",
            "observed_at_utc", "source_first_seen_at_utc",
            "source_previous_max_c", "source_new_max_c", "reached_bucket",
            "target_bucket", "causal_temperature_sequence",
        )
    }
    authority = request.get("event_source_authority")
    authority = authority if isinstance(authority, dict) else {}
    projection["event_source_identity"] = {
        key: authority.get(key) for key in (
            "status", "provider", "station", "local_date", "market_unit",
            "bucket_rule", "event_slug", "resolution_source_url",
            "resolution_table_or_field",
        )
    }
    return projection


def _request_rows_by_id(path: Path) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return rows
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("request_id"):
                rows[str(row["request_id"])] = row
    return rows


class RequestReadCache:
    """One invocation's bounded request lookup; never a shared/persistent writer."""

    def __init__(self) -> None:
        self.identity: tuple[Any, ...] | None = None
        self.wanted: set[str] = set()
        self.rows: dict[str, dict[str, Any]] = {}
        self.fahrenheit_days: set[tuple[str, str]] = set()
        self.request_ids: set[str] = set()
        self.transition_ids: set[str] = set()
        self.scans = 0

    def read(self, path: Path, wanted: set[str]) -> None:
        try:
            stat = path.stat()
            identity = (str(path.resolve()), stat.st_dev, stat.st_ino,
                        stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        except FileNotFoundError:
            identity = (str(path.resolve()), "missing")
        if identity == self.identity and wanted <= self.wanted:
            return
        self.identity = None
        self.wanted = set(wanted)
        self.rows = {}
        self.fahrenheit_days = set()
        self.request_ids = set()
        self.transition_ids = set()
        self.scans += 1
        try:
            handle = path.open("r", encoding="utf-8")
        except FileNotFoundError:
            self.identity = identity
            return
        with handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                request_id = str(row.get("request_id") or "")
                if request_id:
                    self.request_ids.add(request_id)
                    if row.get("transition_event_id"):
                        self.transition_ids.add(str(row["transition_event_id"]))
                if request_id in wanted:
                    self.rows[request_id] = row
                if row.get("market_unit") == "F":
                    first_seen = _time(row.get("source_first_seen_at_utc"))
                    station = str(row.get("station") or "").upper()
                    day = str(row.get("local_date") or "")
                    if (first_seen is not None
                            and first_seen >= FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC
                            and station and day):
                        self.fahrenheit_days.add((station, day))
        # Cache only a stable file. A later append/replacement forces a rescan.
        try:
            stat = path.stat()
            after = (str(path.resolve()), stat.st_dev, stat.st_ino,
                     stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        except FileNotFoundError:
            after = None
        if after == identity:
            self.identity = identity


def claimed_source_receipts(
    *, trigger_claim_state: dict[str, Any], receipt_dir: Path | None,
    single_receipt: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Load every immutable receipt referenced by the durable claim queue.

    A collector batch may contain several station transitions. ``latest.json``
    represents only one and is not a lossless queue. The durable claims carry
    each immutable ``source_receipt_id``; the canonical bridge resolves those
    IDs without introducing another writer.
    """

    by_id: dict[str, dict[str, Any]] = {}
    claims = trigger_claim_state.get("claims")
    claims = claims if isinstance(claims, dict) else {}
    if receipt_dir is not None:
        ordered_claims = sorted(
            (row for row in claims.values() if isinstance(row, dict)),
            key=lambda row: (
                str(row.get("claimed_at_utc") or ""),
                str(row.get("source_receipt_id") or ""),
            ),
        )
        for claim in ordered_claims:
            receipt_id = str(claim.get("source_receipt_id") or "")
            if not receipt_id or receipt_id in by_id:
                continue
            receipt = read_json(receipt_dir / f"{receipt_id}.json")
            if str(receipt.get("receipt_id") or "") == receipt_id:
                by_id[receipt_id] = receipt
    if isinstance(single_receipt, dict) and single_receipt:
        receipt_id = str(single_receipt.get("receipt_id") or "")
        if receipt_id:
            by_id.setdefault(receipt_id, single_receipt)
    return list(by_id.values())


def build_requests_from_source_receipt(
    *, receipt: dict[str, Any], trigger_claim_state: dict[str, Any],
    weather_payload: dict[str, Any], source_contract: dict[str, Any],
    captured_at_utc: str,
) -> tuple[list[dict[str, Any]], str]:
    """Build the canonical request directly from one immutable NOAA receipt.

    The cached ladder row supplies only stable market roster/city metadata and
    already-causal observations preceding the new receipt.  Its retained high
    water is never used.  Every weather/source identity comes from the exact
    immutable receipt plus the claim which the existing trigger validated.
    """

    if receipt.get("schema_version") != "source_high_water_receipt_v1":
        return [], "fast_path_receipt_schema_mismatch"
    station = str(receipt.get("station") or "").upper()
    local_date = str(receipt.get("local_date") or "")
    observation_id = str(receipt.get("source_observation_id") or "")
    previous_max = _number(receipt.get("previous_max_c"))
    new_max = _number(receipt.get("new_max_c"))
    first_seen = _time(receipt.get("source_first_seen_at_utc"))
    persisted = _time(receipt.get("source_persisted_at_utc"))
    captured = _time(captured_at_utc)
    identity = {
        "station": station,
        "local_date": local_date,
        "previous_max_c": receipt.get("previous_max_c"),
        "new_max_c": receipt.get("new_max_c"),
        "source_observation_id": observation_id,
        "source_first_seen_at_utc": str(
            receipt.get("source_first_seen_at_utc") or ""
        ),
        "source_persisted_at_utc": str(
            receipt.get("source_persisted_at_utc") or ""
        ),
    }
    if str(receipt.get("receipt_id") or "") != _sha256(identity):
        return [], "fast_path_receipt_identity_hash_mismatch"
    safety = receipt.get("safety")
    safety = safety if isinstance(safety, dict) else {}
    if not (
        safety.get("paper_only") is True
        and safety.get("decision_influence") is False
        and safety.get("orders_sent") is False
        and safety.get("live_changed") is False
        and safety.get("risk_changed") is False
        and safety.get("telegram_sent") is False
    ):
        return [], "fast_path_receipt_safety_invalid"
    if (
        not station or not local_date or not observation_id
        or previous_max is None or new_max is None or new_max <= previous_max
        or first_seen is None or persisted is None or captured is None
        or not first_seen <= persisted <= captured
        or receipt.get("source_first_seen_status") != "PROVEN"
    ):
        return [], "fast_path_receipt_identity_or_clock_incomplete"

    claims = trigger_claim_state.get("claims")
    claims = claims if isinstance(claims, dict) else {}
    claim = claims.get(f"{station}|{local_date}|{observation_id}")
    if not isinstance(claim, dict):
        return [], "fast_path_exact_claim_missing"
    observed = _time(claim.get("source_observed_at_utc"))
    claimed = _time(claim.get("claimed_at_utc"))
    if not (
        str(claim.get("station") or "").upper() == station
        and str(claim.get("local_date") or "") == local_date
        and str(claim.get("source_observation_id") or "") == observation_id
        and _number(claim.get("canonical_ladder_high_water_c")) == previous_max
        and _number(claim.get("source_high_water_c")) == new_max
        and _time(claim.get("source_first_seen_at_utc")) == first_seen
        and observed is not None and claimed is not None
        and observed <= first_seen <= claimed <= captured
    ):
        return [], "fast_path_claim_identity_or_clock_mismatch"

    observation = receipt.get("source_observation")
    observation = observation if isinstance(observation, dict) else {}
    if str(observation.get("icao") or station).upper() != station:
        return [], "fast_path_observation_station_mismatch"
    # The direct intake derives its high-water from ``temp_c_precise`` when
    # NOAA/AWC supplies it, falling back to the reported whole-degree token.
    # Validate the immutable receipt with that same projection rule.  Comparing
    # only ``temp_c`` rejects valid METARs such as 24.8C/25C and unnecessarily
    # sends the event back through the background full-ladder path.
    projected_temperature = observed_temperature_c(observation)
    if projected_temperature != new_max:
        return [], "fast_path_observation_temperature_mismatch"
    rounded_temperature = _number(observation.get("temp_c"))
    if (
        projected_temperature != rounded_temperature
        and first_seen < SOURCE_RECEIPT_PRECISE_TEMPERATURE_BOUNDARY_UTC
    ):
        # This correction is forward-only. Replaying old receipts with a new
        # transition identity would append historical requests long after their
        # causal book window. Keep those receipts explicit but diagnostic.
        return [], "fast_path_precise_temperature_preboundary"
    if str(receipt.get("source_observation_sha256") or "") != _sha256(observation):
        return [], "fast_path_observation_hash_mismatch"

    authority, authority_reason = exact_event_source_authority(
        source_contract, station=station, local_date=local_date,
    )
    if authority is None:
        return [], authority_reason
    claim_authority = claim.get("event_source_authority")
    claim_authority = claim_authority if isinstance(claim_authority, dict) else {}
    authority_identity_fields = (
        "status", "provider", "station", "local_date", "market_unit",
        "bucket_rule", "event_slug", "resolution_source_url",
        "resolution_table_or_field",
    )
    if not (
        authority.get("provider") == NOAA_WRH
        and authority.get("status") == "PROVEN"
        and claim_authority.get("contract_hash")
        and all(
            authority.get(key) == claim_authority.get(key)
            for key in authority_identity_fields
        )
    ):
        return [], "fast_path_event_source_authority_mismatch"

    rows = [
        row for row in weather_payload.get("rows") or []
        if isinstance(row, dict)
        and str(row.get("icao") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
    ]
    if len(rows) != 1:
        return [], "fast_path_cached_market_row_missing_or_duplicate"
    row = copy.deepcopy(rows[0])
    facts = row.get("weather_facts")
    facts = facts if isinstance(facts, dict) else {}
    old_evidence = facts.get("same_station_aviation_high_water_evidence")
    old_evidence = old_evidence if isinstance(old_evidence, dict) else {}
    timezone_name = str(ICAO_TIMEZONES.get(station) or "")
    if not timezone_name or observed.astimezone(ZoneInfo(timezone_name)).date().isoformat() != local_date:
        return [], "fast_path_observation_local_date_mismatch"

    sequence_by_clock: dict[str, dict[str, Any]] = {}
    for item in old_evidence.get("recent_observations_c") or []:
        if not isinstance(item, dict):
            continue
        item_time = _time(item.get("observed_at_utc"))
        item_temp = _number(item.get("temp_c"))
        if item_time is not None and item_temp is not None and item_time <= observed:
            sequence_by_clock[item_time.isoformat()] = {
                "observed_at_utc": item_time.isoformat(), "temp_c": item_temp,
            }
    sequence_by_clock[observed.isoformat()] = {
        "observed_at_utc": observed.isoformat(), "temp_c": new_max,
    }
    sequence = [sequence_by_clock[key] for key in sorted(sequence_by_clock)]
    synthetic_generation = f"source-receipt:{receipt['receipt_id']}"
    facts["market_source_contract_v10"] = copy.deepcopy(
        facts.get("market_source_contract_v10") or {"date_aligned": True}
    )
    facts["market_source_contract_v10"]["date_aligned"] = True
    facts["same_station_aviation_high_water_evidence"] = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "status": "PROVEN",
        "reason": "immutable_source_receipt_high_water_advance",
        "station": station,
        "settlement_station": station,
        "market_station": station,
        "aviation_station": station,
        "local_date": local_date,
        "previous_station_day_high_water_c": previous_max,
        "retained_station_day_high_water_c": new_max,
        "high_water_observation_utc": observed.isoformat(),
        "high_water_first_seen_at_utc": first_seen.isoformat(),
        "high_water_source_observation_id": observation_id,
        "high_water_first_seen_status": "PROVEN",
        "capture_utc": captured.isoformat(),
        "recent_observations_c": sequence,
        "physical_pass_guard_influence": True,
        "positive_selection_influence": False,
        "decision_influence": False,
        "source_receipt_id": receipt.get("receipt_id"),
    }
    row["weather_facts"] = facts
    row["capture_generation_id"] = synthetic_generation
    row["captured_at_utc"] = captured.isoformat()
    request, reason = build_request(
        row,
        weather_generation_id=synthetic_generation,
        weather_captured_at_utc=captured.isoformat(),
        event_source_authority=claim_authority,
        require_event_source_authority=True,
        market_rows=(
            row.get("market_interval_roster")
            if isinstance(row.get("market_interval_roster"), list) else []
        ),
    )
    if request is None:
        return [], f"fast_path_request_not_created:{reason}"
    request["source_receipt_fast_path"] = {
        "schema_version": FAST_PATH_SCHEMA_VERSION,
        "receipt_id": receipt.get("receipt_id"),
        "claimed_at_utc": claimed.isoformat(),
        "mode": "candidate",
        "decision_influence": False,
    }
    return expand_transition_requests(request), "fast_path_request_created"


def run_cycle(
    *,
    weather: Path,
    requests: Path,
    state_path: Path,
    trigger_claim_state_path: Path | None = None,
    source_contract_path: Path | None = None,
    wu_state_path: Path | None = None,
    hko_snapshot_path: Path | None = None,
    source_receipt_path: Path | None = None,
    source_receipt_dir_path: Path | None = None,
    fast_path_state_path: Path | None = None,
    fast_path_mode: str = "off",
    request_read_cache: RequestReadCache | None = None,
    wu_state_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    bridge_captured_at = datetime.now(timezone.utc).isoformat()
    payload = read_json(weather)
    previous = read_json(state_path)
    generation = str(payload.get("capture_generation_id") or "")
    captured_at = str(payload.get("captured_at_utc") or "")
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    trigger_claim_state = (
        read_json(trigger_claim_state_path) if trigger_claim_state_path else {}
    )
    source_contract = read_json(source_contract_path) if source_contract_path else None
    wu_state = (
        wu_state_payload
        if wu_state_payload is not None
        else read_relevant_wu_state(wu_state_path, source_contract or {})
        if wu_state_path
        else {}
    )
    hko_snapshot = read_json(hko_snapshot_path) if hko_snapshot_path else {}
    source_receipt = read_json(source_receipt_path) if source_receipt_path else {}
    source_receipts = claimed_source_receipts(
        trigger_claim_state=trigger_claim_state,
        receipt_dir=source_receipt_dir_path,
        single_receipt=source_receipt,
    )
    fast_path_state = (
        read_json(fast_path_state_path) if fast_path_state_path else {}
    )
    require_event_source_authority = source_contract_path is not None
    declared_noaa_station_dates = (
        declared_event_station_dates(source_contract, provider=NOAA_WRH)
        if require_event_source_authority else set()
    )
    emitted_ids = {
        str(value) for value in previous.get("emitted_request_ids") or [] if value
    }
    emitted_transition_ids = {
        str(value)
        for value in previous.get("emitted_transition_event_ids") or []
        if value
    }
    provider_baselines = {
        str(key): dict(value)
        for key, value in (previous.get("provider_high_water_baselines") or {}).items()
        if isinstance(value, dict)
    }
    requests_to_append: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    fast_candidates: dict[str, dict[str, Any]] = {
        str(key): dict(value)
        for key, value in (fast_path_state.get("candidates") or {}).items()
        if isinstance(value, dict)
    }
    fast_comparisons: dict[str, dict[str, Any]] = {
        str(key): dict(value)
        for key, value in (fast_path_state.get("comparisons") or {}).items()
        if isinstance(value, dict)
    }
    direct_requests: list[dict[str, Any]] = []
    request_read_cache = request_read_cache or RequestReadCache()
    fast_path_reason = "fast_path_off"
    if fast_path_mode in {"shadow", "active"} and source_receipts:
        reason_counts: dict[str, int] = {}
        receipt_batches = []
        for receipt in source_receipts:
            receipt_requests, reason = build_requests_from_source_receipt(
                receipt=receipt,
                trigger_claim_state=trigger_claim_state,
                weather_payload=payload,
                source_contract=source_contract or {},
                captured_at_utc=bridge_captured_at,
            )
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
            direct_requests.extend(receipt_requests)
            receipt_batches.append((receipt, receipt_requests))
        request_read_cache.read(requests, {
            str(row.get("request_id") or "") for row in direct_requests
        })
        existing_requests = request_read_cache.rows
        for receipt, receipt_requests in receipt_batches:
            for direct in receipt_requests:
                request_id = str(direct.get("request_id") or "")
                projection = _semantic_request_projection(direct)
                fast_candidates[request_id] = {
                    "request_id": request_id,
                    "receipt_id": receipt.get("receipt_id"),
                    "created_at_utc": bridge_captured_at,
                    "projection": projection,
                    "mode": fast_path_mode,
                    "decision_influence": False,
                }
                old = existing_requests.get(request_id)
                if old is not None:
                    old_projection = _semantic_request_projection(old)
                    match = projection == old_projection
                    fast_comparisons[request_id] = {
                        "request_id": request_id,
                        "status": "MATCH" if match else "MISMATCH",
                        "compared_at_utc": bridge_captured_at,
                        "fast_projection_sha256": _sha256(projection),
                        "ladder_projection_sha256": _sha256(old_projection),
                        "decision_influence": False,
                    }
                    if not match:
                        diagnostics.append({
                            "station": direct.get("station"),
                            "local_date": direct.get("local_date"),
                            "status": "NO_EVIDENCE",
                            "reason": "fast_path_ladder_semantic_mismatch",
                            "request_id": request_id,
                        })
                        continue
                if (fast_path_mode == "active" and request_id not in emitted_ids
                        and request_id not in request_read_cache.request_ids):
                    requests_to_append.append(direct)
                    emitted_ids.add(request_id)
                    emitted_transition_ids.add(str(
                        direct.get("transition_event_id") or request_id
                    ))
                    diagnostics.append({
                        "station": direct.get("station"),
                        "local_date": direct.get("local_date"),
                        "status": "REQUEST_EMITTED",
                        "reason": "immutable_source_receipt_fast_path",
                        "request_id": request_id,
                    })
        fast_path_reason = ",".join(
            f"{reason}:{count}" for reason, count in sorted(reason_counts.items())
        )
    elif fast_path_mode in {"shadow", "active"}:
        fast_path_reason = "fast_path_claimed_receipts_missing"
    source_transition_candidates_observed = 0
    authoritative_high_water_advances_observed = 0
    unsupported_transition_observations = 0
    intake_delivery_gaps: list[dict[str, Any]] = []
    noaa_station_days_seen: set[tuple[str, str]] = set()
    celsius_station_days_seen: set[tuple[str, str]] = set()
    fahrenheit_station_days_seen: set[tuple[str, str]] = set()
    request_read_cache.read(requests, set())
    fahrenheit_forward_station_days_seen = set(request_read_cache.fahrenheit_days)
    fahrenheit_preboundary_source_events = 0
    if payload.get("schema_version") != WEATHER_SCHEMA_VERSION:
        diagnostics.append({"status": "NO_EVIDENCE", "reason": "weather_schema_mismatch"})
    elif not generation or _time(captured_at) is None:
        diagnostics.append({"status": "NO_EVIDENCE", "reason": "weather_causal_clock_missing"})
    else:
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            candidate_row = raw
            carry_reason = None
            facts = raw.get("weather_facts")
            facts = facts if isinstance(facts, dict) else {}
            evidence = facts.get("same_station_aviation_high_water_evidence")
            evidence = evidence if isinstance(evidence, dict) else {}
            previous_max = _number(evidence.get("previous_station_day_high_water_c"))
            retained_max = _number(evidence.get("retained_station_day_high_water_c"))
            if retained_max is not None and previous_max == retained_max:
                candidate_row, carry_reason = apply_exact_trigger_claim(
                    raw,
                    trigger_claim_state=trigger_claim_state,
                    weather_generation_id=generation,
                    weather_captured_at_utc=captured_at,
                    bridge_captured_at_utc=bridge_captured_at,
                )
            station = str(raw.get("icao") or "").upper()
            local_date = str(raw.get("local_date") or "")
            authority: dict[str, Any] | None = None
            authority_reason = "legacy_static_authority"
            if require_event_source_authority:
                authority, authority_reason = exact_event_source_authority(
                    source_contract, station=station, local_date=local_date,
                )
            is_noaa_authority = bool(
                authority is not None and authority.get("provider") == NOAA_WRH
            )
            is_declared_noaa = (station, local_date) in declared_noaa_station_dates
            if authority is not None and authority.get("provider") in SEPARATE_SOURCE_PROVIDERS:
                captured = _time(captured_at)
                if captured is None:
                    diagnostics.append({
                        "station": station, "local_date": local_date,
                        "status": "NO_EVIDENCE", "reason": "weather_causal_clock_missing",
                    })
                    continue
                receipt, receipt_reason = provider_source_receipt(
                    authority, wu_state=wu_state, hko_snapshot=hko_snapshot,
                    captured=captured,
                )
                if receipt is None:
                    diagnostics.append({
                        "station": station, "local_date": local_date,
                        "status": "NO_EVIDENCE", "reason": receipt_reason,
                        "event_source_provider": authority.get("provider"),
                        "market_unit": authority.get("market_unit"),
                    })
                    continue
                baseline_key = f"{authority['provider']}|{station}|{local_date}"
                prior = provider_baselines.get(baseline_key)
                prior_reached = _number((prior or {}).get("reached_native"))
                new_reached = float(receipt["reached_native"])
                provider_baselines[baseline_key] = {
                    "provider": authority["provider"], "station": station,
                    "local_date": local_date, "reached_native": new_reached,
                    "raw_max_native": receipt["raw_max_native"],
                    "source_event_id": receipt["source_event_id"],
                    "source_first_seen_at_utc": receipt["first_seen_at_utc"],
                    "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                    "decision_influence": False,
                }
                if prior_reached is None:
                    diagnostics.append({
                        "station": station, "local_date": local_date,
                        "status": "BASELINE_INITIALIZED",
                        "reason": "forward_only_provider_high_water_baseline",
                        "event_source_provider": authority["provider"],
                        "reached_native": new_reached,
                    })
                    continue
                if new_reached <= prior_reached:
                    diagnostics.append({
                        "station": station, "local_date": local_date,
                        "status": "OBSERVATION_ONLY",
                        "reason": "provider_high_water_did_not_advance",
                        "event_source_provider": authority["provider"],
                        "reached_native": new_reached,
                    })
                    continue
                request = build_provider_request(
                    raw, authority=authority, receipt=receipt,
                    previous_reached=prior_reached,
                    weather_generation_id=generation,
                    weather_captured_at_utc=captured_at,
                )
                expanded_requests = expand_transition_requests(request)
                authoritative_high_water_advances_observed += 1
                source_transition_candidates_observed += len(expanded_requests)
                for expanded in expanded_requests:
                    request_id = str(expanded["request_id"])
                    transition_event_id = str(
                        expanded.get("transition_event_id") or request_id
                    )
                    if request_id in emitted_ids or transition_event_id in emitted_transition_ids:
                        diagnostics.append({
                            "station": station, "local_date": local_date,
                            "status": "DUPLICATE_SUPPRESSED",
                            "reason": "request_already_emitted", "request_id": request_id,
                        })
                        continue
                    requests_to_append.append(expanded)
                    emitted_ids.add(request_id)
                    emitted_transition_ids.add(transition_event_id)
                    diagnostics.append({
                        "station": station, "local_date": local_date,
                        "status": "REQUEST_EMITTED",
                        "reason": expanded.get("reason"), "request_id": request_id,
                        "event_source_provider": authority["provider"],
                    })
                continue
            if is_noaa_authority:
                noaa_station_days_seen.add((station, local_date))
                if authority.get("market_unit") == "C":
                    celsius_station_days_seen.add((station, local_date))
                elif authority.get("market_unit") == "F":
                    fahrenheit_station_days_seen.add((station, local_date))

            candidate_facts = candidate_row.get("weather_facts")
            candidate_facts = (
                candidate_facts if isinstance(candidate_facts, dict) else {}
            )
            candidate_evidence = candidate_facts.get(
                "same_station_aviation_high_water_evidence"
            )
            candidate_evidence = (
                candidate_evidence if isinstance(candidate_evidence, dict) else {}
            )
            candidate_previous = _number(
                candidate_evidence.get("previous_station_day_high_water_c")
            )
            candidate_retained = _number(
                candidate_evidence.get("retained_station_day_high_water_c")
            )
            has_authoritative_advance = bool(
                (is_noaa_authority or not require_event_source_authority)
                and candidate_evidence.get("schema_version") == EVIDENCE_SCHEMA_VERSION
                and candidate_evidence.get("status") == "PROVEN"
                and candidate_previous is not None
                and candidate_retained is not None
                and candidate_retained > candidate_previous
            )
            has_source_transition = bool(
                has_authoritative_advance
                and (
                    not require_event_source_authority
                    or authority.get("market_unit") in {"C", "F"}
                )
            )
            if has_authoritative_advance:
                authoritative_high_water_advances_observed += 1
            if not has_source_transition and has_authoritative_advance:
                unsupported_transition_observations += 1
            request, reason = build_request(
                candidate_row,
                weather_generation_id=generation,
                weather_captured_at_utc=captured_at,
                event_source_authority=authority,
                require_event_source_authority=require_event_source_authority,
                market_rows=(
                    candidate_row.get("market_interval_roster")
                    if isinstance(candidate_row.get("market_interval_roster"), list)
                    else []
                ),
            )
            if request is None:
                visible = (
                    is_declared_noaa
                    if require_event_source_authority
                    else station in NOAA_WRH_SETTLEMENT_STATIONS
                )
                if visible:
                    display_reason = (
                        authority_reason
                        if require_event_source_authority and authority is None
                        else reason
                        if reason.startswith("event_source_")
                        or reason.startswith("market_unit_")
                        else carry_reason or reason or authority_reason
                    )
                    no_transition = reason in {
                        "market_interval_did_not_advance",
                        "market_interval_has_no_higher_target",
                    }
                    diagnostic = {
                        "station": station,
                        "local_date": local_date,
                        "status": (
                            "NO_TRANSITION" if no_transition else
                            "NO_EVIDENCE" if has_source_transition else
                            "OBSERVATION_ONLY"
                        ),
                        "reason": display_reason,
                        "event_source_provider": authority.get("provider") if authority else None,
                        "market_unit": authority.get("market_unit") if authority else None,
                    }
                    diagnostics.append(diagnostic)
                    if has_source_transition and not no_transition:
                        intake_delivery_gaps.append({
                            **diagnostic,
                            "reason_code": "TRANSITION_REQUEST_NOT_CREATED_AT_INTAKE",
                        })
                continue
            if authority and authority.get("market_unit") == "F":
                source_first_seen = _time(request.get("source_first_seen_at_utc"))
                if (
                    source_first_seen is None
                    or source_first_seen < FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC
                ):
                    fahrenheit_preboundary_source_events += 1
                    diagnostics.append({
                        "station": station,
                        "local_date": local_date,
                        "status": "PREBOUNDARY_DIAGNOSTIC",
                        "reason": "FAHRENHEIT_ROUTE_PREBOUNDARY_SOURCE_EVENT",
                        "event_source_provider": authority.get("provider"),
                        "market_unit": "F",
                        "source_first_seen_at_utc": request.get(
                            "source_first_seen_at_utc"
                        ),
                        "fahrenheit_interval_route_boundary_id": (
                            FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID
                        ),
                        "fahrenheit_interval_route_boundary_utc": (
                            FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC.isoformat()
                        ),
                    })
                    continue
                fahrenheit_forward_station_days_seen.add((station, local_date))
            expanded_requests = expand_transition_requests(request)
            source_transition_candidates_observed += len(expanded_requests)
            for expanded in expanded_requests:
                request_id = str(expanded["request_id"])
                transition_event_id = str(
                    expanded.get("transition_event_id") or request_id
                )
                if (
                    request_id in emitted_ids
                    or transition_event_id in emitted_transition_ids
                    or request_id in request_read_cache.request_ids
                    or transition_event_id in request_read_cache.transition_ids
                ):
                    diagnostics.append({"station": station, "local_date": raw.get("local_date"), "status": "DUPLICATE_SUPPRESSED", "reason": "request_already_emitted", "request_id": request_id})
                    continue
                requests_to_append.append(expanded)
                emitted_ids.add(request_id)
                emitted_transition_ids.add(transition_event_id)
                diagnostics.append({"station": station, "local_date": raw.get("local_date"), "status": "REQUEST_EMITTED", "reason": expanded.get("reason") or reason, "request_id": request_id})
    if fast_path_mode == "shadow" and direct_requests:
        old_rows = _request_rows_by_id(requests)
        old_rows.update({
            str(row.get("request_id") or ""): row for row in requests_to_append
            if row.get("request_id")
        })
        for direct in direct_requests:
            request_id = str(direct.get("request_id") or "")
            old = old_rows.get(request_id)
            if old is None:
                continue
            fast_projection = _semantic_request_projection(direct)
            old_projection = _semantic_request_projection(old)
            match = fast_projection == old_projection
            fast_comparisons[request_id] = {
                "request_id": request_id,
                "status": "MATCH" if match else "MISMATCH",
                "compared_at_utc": bridge_captured_at,
                "fast_projection_sha256": _sha256(fast_projection),
                "ladder_projection_sha256": _sha256(old_projection),
                "decision_influence": False,
            }
    append_jsonl(requests, requests_to_append)
    if fast_path_state_path is not None:
        matches = sum(
            row.get("status") == "MATCH" for row in fast_comparisons.values()
        )
        mismatches = sum(
            row.get("status") == "MISMATCH" for row in fast_comparisons.values()
        )
        atomic_json(fast_path_state_path, {
            "schema_version": FAST_PATH_SCHEMA_VERSION,
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "mode": fast_path_mode,
            "last_reason": fast_path_reason,
            "candidate_count": len(fast_candidates),
            "comparison_count": len(fast_comparisons),
            "match_count": matches,
            "mismatch_count": mismatches,
            "status": (
                "BROKEN" if mismatches else
                "PROVEN" if matches else
                "AWAITING_NATURAL_EQUIVALENCE"
            ),
            "candidates": fast_candidates,
            "comparisons": fast_comparisons,
            "safety": dict(SAFETY),
        })
    state = {
        "schema_version": SCHEMA_VERSION,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_weather_generation_id": generation or None,
        "emitted_request_ids": sorted(emitted_ids),
        "emitted_transition_event_ids": sorted(emitted_transition_ids),
        "provider_high_water_baselines": provider_baselines,
        "provider_routes_supported": ["HKO", "NOAA_WRH", "WU"],
        "provider_route_boundary_id": PROVIDER_ROUTE_BOUNDARY_ID,
        "last_emitted": requests_to_append,
        "last_diagnostics": diagnostics,
        "source_contract_path": str(source_contract_path) if source_contract_path else None,
        "source_transition_candidates_observed": source_transition_candidates_observed,
        "authoritative_high_water_advances_observed": authoritative_high_water_advances_observed,
        "unsupported_transition_observations": unsupported_transition_observations,
        "transition_requests_created_this_cycle": len(requests_to_append),
        "intake_delivery_gaps": len(intake_delivery_gaps),
        "fast_path_mode": fast_path_mode,
        "fast_path_reason": fast_path_reason,
        "fast_path_direct_candidates": len(direct_requests),
        "fast_path_receipts_loaded": len(source_receipts),
        "intake_delivery_gap_rows": intake_delivery_gaps[-50:],
        "noaa_station_days_seen": len(noaa_station_days_seen),
        "celsius_station_days_seen": len(celsius_station_days_seen),
        "fahrenheit_station_days_seen": len(fahrenheit_station_days_seen),
        "fahrenheit_interval_route_boundary_id": (
            FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_ID
        ),
        "fahrenheit_interval_route_boundary_utc": (
            FAHRENHEIT_INTERVAL_ROUTE_BOUNDARY_UTC.isoformat()
        ),
        "fahrenheit_preboundary_source_events": (
            fahrenheit_preboundary_source_events
        ),
        "fahrenheit_forward_station_days_seen": len(
            fahrenheit_forward_station_days_seen
        ),
        "fahrenheit_forward_station_day_ids": [
            f"{station}|{local_date}"
            for station, local_date in sorted(fahrenheit_forward_station_days_seen)
        ],
        "fahrenheit_interval_route_status": (
            "PROVEN"
            if fahrenheit_forward_station_days_seen and not intake_delivery_gaps
            else "AWAITING_EVIDENCE"
        ),
        "safety": dict(SAFETY),
    }
    atomic_json(state_path, state)
    return {
        "schema_version": SCHEMA_VERSION,
        "source_weather_generation_id": generation or None,
        "emitted": len(requests_to_append),
        "source_transition_candidates_observed": source_transition_candidates_observed,
        "authoritative_high_water_advances_observed": authoritative_high_water_advances_observed,
        "unsupported_transition_observations": unsupported_transition_observations,
        "intake_delivery_gaps": len(intake_delivery_gaps),
        "fast_path_mode": fast_path_mode,
        "fast_path_reason": fast_path_reason,
        "fast_path_direct_candidates": len(direct_requests),
        "fast_path_receipts_loaded": len(source_receipts),
        "diagnostics": diagnostics,
        "safety": dict(SAFETY),
    }


def _claim_generation(path: Path | None) -> str:
    """Return a stable identity for the durable trigger-claim queue."""

    if path is None:
        return ""
    payload = read_json(path)
    claims = payload.get("claims") if isinstance(payload.get("claims"), dict) else {}
    return hashlib.sha256(
        json.dumps(claims, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        .encode("utf-8")
    ).hexdigest()


def run_until_claim_queue_quiet(
    *,
    weather: Path,
    requests: Path,
    state_path: Path,
    trigger_claim_state_path: Path | None = None,
    source_contract_path: Path | None = None,
    wu_state_path: Path | None = None,
    hko_snapshot_path: Path | None = None,
    source_receipt_path: Path | None = None,
    source_receipt_dir_path: Path | None = None,
    fast_path_state_path: Path | None = None,
    fast_path_mode: str = "off",
    quiet_checks: int = 2,
    quiet_seconds: float = 1.0,
    max_cycles: int = 4,
) -> dict[str, Any]:
    """Drain claims which arrive while this canonical writer is active.

    systemd deliberately serializes this bridge.  A second ``start`` while a
    run is active is therefore a no-op, so the existing worker must observe a
    quiet durable claim queue before it exits.  ``run_cycle`` remains the only
    writer and request identities keep every rerun idempotent.
    """

    cycles: list[dict[str, Any]] = []
    last_generation = _claim_generation(trigger_claim_state_path)
    stable = 0
    while len(cycles) < max(1, max_cycles):
        result = run_cycle(
            weather=weather,
            requests=requests,
            state_path=state_path,
            trigger_claim_state_path=trigger_claim_state_path,
            source_contract_path=source_contract_path,
            wu_state_path=wu_state_path,
            hko_snapshot_path=hko_snapshot_path,
            source_receipt_path=source_receipt_path,
            source_receipt_dir_path=source_receipt_dir_path,
            fast_path_state_path=fast_path_state_path,
            fast_path_mode=fast_path_mode,
        )
        cycles.append(result)
        time.sleep(max(0.0, quiet_seconds))
        current_generation = _claim_generation(trigger_claim_state_path)
        if current_generation == last_generation:
            stable += 1
        else:
            stable = 0
            last_generation = current_generation
        if stable >= max(1, quiet_checks):
            break
    final = dict(cycles[-1])
    final["drain_cycles"] = len(cycles)
    final["claim_queue_quiet"] = stable >= max(1, quiet_checks)
    final["emitted_total"] = sum(int(row.get("emitted") or 0) for row in cycles)
    return final


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--weather", type=Path, required=True)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument(
        "--trigger-claim-state",
        type=Path,
        default=DEFAULT_TRIGGER_CLAIM_STATE,
    )
    parser.add_argument(
        "--source-contract",
        type=Path,
        default=DEFAULT_SOURCE_CONTRACT,
    )
    parser.add_argument("--wu-state", type=Path, default=DEFAULT_WU_INTRADAY_STATE)
    parser.add_argument(
        "--hko-snapshot", type=Path, default=DEFAULT_HKO_OFFICIAL_SNAPSHOT,
    )
    parser.add_argument(
        "--source-receipt", type=Path, default=DEFAULT_SOURCE_RECEIPT,
    )
    parser.add_argument("--source-receipt-dir", type=Path)
    parser.add_argument(
        "--fast-path-state", type=Path, default=DEFAULT_FAST_PATH_STATE,
    )
    parser.add_argument(
        "--fast-path-mode", choices=("off", "shadow", "active"),
        default="off",
    )
    args = parser.parse_args()
    print(json.dumps(run_until_claim_queue_quiet(
        weather=args.weather,
        requests=args.requests,
        state_path=args.state,
        trigger_claim_state_path=args.trigger_claim_state,
        source_contract_path=args.source_contract,
        wu_state_path=args.wu_state,
        hko_snapshot_path=args.hko_snapshot,
        source_receipt_path=args.source_receipt,
        source_receipt_dir_path=args.source_receipt_dir,
        fast_path_state_path=args.fast_path_state,
        fast_path_mode=args.fast_path_mode,
    ), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
