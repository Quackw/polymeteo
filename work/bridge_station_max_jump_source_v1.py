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
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.market_source_passports import (  # noqa: E402
    NOAA_WRH_SETTLEMENT_STATIONS,
    market_source_passport,
)
from core.peak_timing_advisory import ICAO_TIMEZONES  # noqa: E402
from core.transition_reached_advance_v1 import build_reached_advance  # noqa: E402


SCHEMA_VERSION = "station_max_jump_source_bridge_v1"
REQUEST_SCHEMA_VERSION = "station_max_jump_atomic_request_v1"
WEATHER_SCHEMA_VERSION = "temperature_ladder_weather_latest_v1"
EVIDENCE_SCHEMA_VERSION = "aviation_station_day_high_water_v1"
TRIGGER_CLAIM_SCHEMA_VERSION = "source_first_seen_reached_trigger_claim_state_v2"
DEFAULT_TRIGGER_CLAIM_STATE = Path(
    "/var/lib/weather-source-first-seen-reached-trigger-v1/state.json"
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


def apply_exact_trigger_claim(
    row: dict[str, Any],
    *,
    trigger_claim_state: dict[str, Any],
    weather_generation_id: str,
    weather_captured_at_utc: str,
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
    observation_id = str(evidence.get("high_water_source_observation_id") or "")
    claim_key = f"{station}|{local_date}|{observation_id}"
    claims = trigger_claim_state.get("claims")
    claims = claims if isinstance(claims, dict) else {}
    claim = claims.get(claim_key)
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
    retained = _number(evidence.get("retained_station_day_high_water_c"))
    if str(row.get("capture_generation_id") or "") != weather_generation_id:
        return row, "trigger_claim_weather_generation_mismatch"
    if str(claim.get("station") or "").upper() != station:
        return row, "trigger_claim_station_mismatch"
    if str(claim.get("local_date") or "") != local_date:
        return row, "trigger_claim_local_date_mismatch"
    if str(claim.get("source_observation_id") or "") != observation_id:
        return row, "trigger_claim_observation_id_mismatch"
    if previous_max is None or source_high is None or source_high <= previous_max:
        return row, "trigger_claim_transition_invalid"
    if retained is None or retained != source_high:
        return row, "trigger_claim_high_water_mismatch"
    if (
        captured is None
        or claimed is None
        or first_seen is None
        or observed is None
        or claim_first_seen != first_seen
        or claim_observed != observed
        or not observed <= first_seen <= claimed <= captured
    ):
        return row, "trigger_claim_causal_clock_mismatch"

    carried = copy.deepcopy(row)
    carried_evidence = carried["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]
    carried_evidence["previous_station_day_high_water_c"] = previous_max
    carried_evidence["pre_ladder_trigger_claim"] = {
        "schema_version": TRIGGER_CLAIM_SCHEMA_VERSION,
        "claim_key": claim_key,
        "claimed_at_utc": claimed.isoformat(),
        "previous_station_day_high_water_c": previous_max,
        "new_station_day_high_water_c": source_high,
        "weather_generation_id": weather_generation_id,
        "decision_influence": False,
    }
    return carried, "exact_pre_ladder_trigger_claim_carried"


def build_request(
    row: dict[str, Any],
    *,
    weather_generation_id: str,
    weather_captured_at_utc: str,
) -> tuple[dict[str, Any] | None, str]:
    station = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    if station not in NOAA_WRH_SETTLEMENT_STATIONS:
        return None, "not_noaa_wrh_settlement_station"
    passport = market_source_passport(station)
    if not (
        passport.market_station == station
        and passport.settlement_station == station
        and passport.live_temperature_station == station
    ):
        return None, "source_passport_identity_mismatch"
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
    previous_max = _number(evidence.get("previous_station_day_high_water_c"))
    new_max = _number(evidence.get("retained_station_day_high_water_c"))
    if previous_max is None:
        return None, "previous_high_water_missing"
    if new_max is None or new_max <= previous_max:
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
            "temp_native": item_temp,
            "native_unit": "C",
        })
    causal_sequence.sort(key=lambda item: item["observed_at_utc"])
    source_event_id = first_seen_observation_id
    if not source_event_id:
        return None, "source_event_identity_incomplete"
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
        native_unit="C",
        observation_time_utc=observed.isoformat(),
        source="same_station_aviation_high_water",
        generation=weather_generation_id,
    )
    request = {
        "schema_version": REQUEST_SCHEMA_VERSION,
        "request_id": request_id,
        **identity,
        "transition_identity_schema_version": TRANSITION_IDENTITY_SCHEMA_VERSION,
        "transition_event_id": transition_event_id,
        "source_event_id": source_event_id,
        "reached_temperature": reached_temperature,
        "target_temperature": target_temperature,
        "city": row.get("city"),
        "native_unit": "C",
        "market_unit": "C",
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
        "source_passport": passport.to_dict(),
        "causal_temperature_sequence": causal_sequence,
        "causal_temperature_sequence_status": (
            "PROVEN" if causal_sequence else "NO_EVIDENCE"
        ),
        "reason": (
            reached_advance.get("reason_code")
            if reached_advance else "proven_same_station_day_max_advanced"
        ),
        "reached_advance": reached_advance,
        **SAFETY,
    }
    trigger_claim = evidence.get("pre_ladder_trigger_claim")
    if isinstance(trigger_claim, dict):
        request["pre_ladder_trigger_claim"] = trigger_claim
    return request, "request_created"


def run_cycle(
    *,
    weather: Path,
    requests: Path,
    state_path: Path,
    trigger_claim_state_path: Path | None = None,
) -> dict[str, Any]:
    payload = read_json(weather)
    previous = read_json(state_path)
    generation = str(payload.get("capture_generation_id") or "")
    captured_at = str(payload.get("captured_at_utc") or "")
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    trigger_claim_state = (
        read_json(trigger_claim_state_path) if trigger_claim_state_path else {}
    )
    emitted_ids = {
        str(value) for value in previous.get("emitted_request_ids") or [] if value
    }
    emitted_transition_ids = {
        str(value)
        for value in previous.get("emitted_transition_event_ids") or []
        if value
    }
    requests_to_append: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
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
                )
            request, reason = build_request(
                candidate_row,
                weather_generation_id=generation,
                weather_captured_at_utc=captured_at,
            )
            station = str(raw.get("icao") or "").upper()
            if request is None:
                if station in NOAA_WRH_SETTLEMENT_STATIONS:
                    diagnostics.append({"station": station, "local_date": raw.get("local_date"), "status": "OBSERVATION_ONLY", "reason": carry_reason or reason})
                continue
            request_id = str(request["request_id"])
            transition_event_id = str(request.get("transition_event_id") or request_id)
            if request_id in emitted_ids or transition_event_id in emitted_transition_ids:
                diagnostics.append({"station": station, "local_date": raw.get("local_date"), "status": "DUPLICATE_SUPPRESSED", "reason": "request_already_emitted", "request_id": request_id})
                continue
            requests_to_append.append(request)
            emitted_ids.add(request_id)
            emitted_transition_ids.add(transition_event_id)
            diagnostics.append({"station": station, "local_date": raw.get("local_date"), "status": "REQUEST_EMITTED", "reason": reason, "request_id": request_id})
    append_jsonl(requests, requests_to_append)
    state = {
        "schema_version": SCHEMA_VERSION,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_weather_generation_id": generation or None,
        "emitted_request_ids": sorted(emitted_ids),
        "emitted_transition_event_ids": sorted(emitted_transition_ids),
        "last_emitted": requests_to_append,
        "last_diagnostics": diagnostics,
        "safety": dict(SAFETY),
    }
    atomic_json(state_path, state)
    return {
        "schema_version": SCHEMA_VERSION,
        "source_weather_generation_id": generation or None,
        "emitted": len(requests_to_append),
        "diagnostics": diagnostics,
        "safety": dict(SAFETY),
    }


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
    args = parser.parse_args()
    print(json.dumps(run_cycle(
        weather=args.weather,
        requests=args.requests,
        state_path=args.state,
        trigger_claim_state_path=args.trigger_claim_state,
    ), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
