"""Causal FULL model cards for the isolated source-lead shadow.

The producer observes exact authoritative station-day advances and freezes a
FULL/SIMPLIFIED model receipt from an already-existing atomic probability
passport.  It owns no Transition V2, owner, position or PnL state.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Mapping

from core.source_lead_shadow_v1 import instant, mapping, validate_contract
from core.transition_shadow_observer_v1 import observe_bundle


STATE_SCHEMA = "source_lead_causal_model_state_v1"
CARD_SCHEMA = "source_lead_causal_model_card_v1"
REPORT_SCHEMA = "source_lead_causal_model_report_v1"


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(state))
    result["integrity_sha256"] = digest({
        key: value for key, value in result.items() if key != "integrity_sha256"
    })
    return result


def new_state(contract: Mapping[str, Any]) -> dict[str, Any]:
    boundary, _fee, _threshold = validate_contract(contract)
    return seal({
        "schema_version": STATE_SCHEMA,
        "contract_id": contract.get("contract_id"),
        "activated_at_utc": boundary.isoformat(),
        "authoritative_high_water": {},
        "cards": {},
        "attempt_fingerprints": [],
    })


def validate_state(state: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    validate_contract(contract)
    expected = digest({
        key: value for key, value in state.items() if key != "integrity_sha256"
    })
    if not (
        state.get("schema_version") == STATE_SCHEMA
        and state.get("contract_id") == contract.get("contract_id")
        and isinstance(state.get("authoritative_high_water"), dict)
        and isinstance(state.get("cards"), dict)
        and state.get("integrity_sha256") == expected
    ):
        raise ValueError("SOURCE_LEAD_CAUSAL_MODEL_STATE_INVALID")


def case_key(row: Mapping[str, Any]) -> str:
    return "|".join((
        str(row.get("station") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("event_slug") or ""),
    ))


def _atomic_event(passport: Mapping[str, Any], row: Mapping[str, Any]) -> Mapping[str, Any]:
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    matches = [
        event for event in passport.get("events") or []
        if isinstance(event, Mapping)
        and str(event.get("icao") or "").upper() == station
        and str(event.get("local_date") or "") == local_date
    ]
    return mapping(matches[0]) if len(matches) == 1 else {}


def _timing_snapshot(timing_state: Mapping[str, Any], row: Mapping[str, Any]) -> dict[str, Any]:
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    matches = [
        value for value in timing_state.get("rows") or []
        if isinstance(value, Mapping)
        and str(value.get("station") or "").upper() == station
        and str(value.get("local_date") or "") == local_date
    ]
    if len(matches) != 1:
        return {"status": "NO_EVIDENCE"}
    value = dict(matches[0])
    return {
        "status": "PROVEN" if value.get("fifth_layer_verdict") else "NO_EVIDENCE",
        "source_cutoff_utc": value.get("source_cutoff_utc"),
        "as_of_utc": value.get("as_of_utc"),
        "minutes_to_peak": value.get("minutes_to_peak"),
        "phase": value.get("phase"),
    }


def _authority_identity(row: Mapping[str, Any]) -> tuple[float | None, str | None]:
    authority = mapping(row.get("source_authority"))
    coverage = mapping(row.get("book_coverage"))
    contract = mapping(coverage.get("event_source_contract"))
    value = number(authority.get("authorized_max_c"))
    provider = str(authority.get("event_source_contract_provider") or "")
    valid = (
        row.get("verdict") == "GREEN"
        and row.get("new_positive_paper_entry_allowed") is True
        and authority.get("event_source_contract_required") is True
        and authority.get("event_source_contract_status") == "PROVEN"
        and coverage.get("event_source_contract_match_status") == "EXACT_MATCH"
        and contract.get("settlement_identity_status") == "MATCH"
        and str(contract.get("declared_station_code") or "").upper()
            == str(row.get("station") or "").upper()
        and str(contract.get("local_date") or "") == str(row.get("local_date") or "")
        and str(contract.get("market_unit") or "").upper() == "C"
        and bool(authority.get("event_source_contract_hash"))
        and value is not None and bool(provider)
    )
    return (value, provider) if valid else (None, None)


def build_card(
    row: Mapping[str, Any], passport: Mapping[str, Any], timing_state: Mapping[str, Any],
    registry: Mapping[str, Any], profiles: Mapping[str, Any], *, previous_value: float,
    recorded_at_utc: str,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Build one immutable causal model card or an explicit rejection receipt."""

    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    key = case_key(row)
    current, provider = _authority_identity(row)
    receipt = {
        "schema_version": "source_lead_causal_model_receipt_v1",
        "case_key": key, "station": station, "local_date": local_date,
        "status": "NEEDS_EVIDENCE", "reason_code": "AUTHORITATIVE_IDENTITY_UNPROVEN",
        "card_id": None, "trading_mutations": 0,
    }
    if current is None or provider is None:
        return None, receipt
    if current <= previous_value:
        receipt["reason_code"] = "AUTHORITATIVE_MAX_DID_NOT_ADVANCE"
        return None, receipt
    if current != previous_value + 1.0:
        receipt["reason_code"] = "NON_ADJACENT_AUTHORITATIVE_ADVANCE"
        return None, receipt

    event = _atomic_event(passport, row)
    generation = str(passport.get("capture_generation_id") or "")
    event_generation = str(event.get("capture_generation_id") or "")
    event_clock = instant(event.get("captured_at_utc"))
    recorded_clock = instant(recorded_at_utc)
    weather = mapping(event.get("weather"))
    running = number(weather.get("running_daily_max_c"))
    observed = instant(weather.get("source_observed_at_utc"))
    source_snapshot = instant(weather.get("source_snapshot_utc"))
    roles = mapping(event.get("ladder_roles"))
    exact = mapping(roles.get("higher_step_1_yes"))
    target = current + 1.0
    token = str(exact.get("token_id") or "")
    atomic_valid = (
        bool(event) and generation and event_generation == generation
        and str(row.get("capture_generation_id") or "") == generation
        and event.get("source_status") == "complete"
        and event_clock is not None and recorded_clock is not None
        and event_clock <= recorded_clock
        and observed is not None and observed <= event_clock
        and source_snapshot is not None and source_snapshot <= event_clock
        and running == current
        and exact.get("present") is True and exact.get("side") == "YES"
        and number(exact.get("bucket_market_unit")) == target
        and str(exact.get("capture_generation_id") or "") == generation
        and bool(token)
    )
    if not atomic_valid:
        receipt["reason_code"] = "CAUSAL_ATOMIC_MODEL_SNAPSHOT_UNPROVEN"
        return None, receipt

    request_id = digest({
        "contract": "SOURCE_LEAD_CAUSAL_MODEL_V1", "case": key,
        "previous": previous_value, "current": current,
        "generation": generation, "token": token,
    })
    bundle = {
        "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
        "request": {
            "schema_version": "station_max_jump_atomic_request_v1",
            "request_id": request_id, "station": station, "local_date": local_date,
            "previous_max_native": previous_value, "new_max_native": current,
            "observed_at_utc": observed.isoformat(),
            "captured_at_utc": event_clock.isoformat(),
            "native_unit": "C", "market_unit": "C", "city": row.get("city"),
            "timezone": mapping(mapping(row.get("book_coverage")).get("event_source_contract")).get("configured_timezone"),
            "trigger_source": f"authoritative_{provider.lower()}_shadow",
            "local_day_max_provenance": {
                "status": "PROVEN", "provider": provider,
                "contract_hash": mapping(row.get("source_authority")).get("event_source_contract_hash"),
            },
            "causal_temperature_sequence_status": "NO_EVIDENCE",
        },
        "atomic_probability_passport": {
            "schema_version": passport.get("schema_version"),
            "capture_generation_id": generation,
            "captured_at_utc": passport.get("captured_at_utc"),
            "events": [deepcopy(dict(event))],
        },
        "peak_timing_snapshot": _timing_snapshot(timing_state, row),
        "validation": {"status": "PROVEN", "reasons": []},
        "safety": {
            "paper_only": True, "shadow_only": True,
            "decision_influence": False, "orders_sent": False,
        },
    }
    model = observe_bundle(registry, profiles, bundle, recorded_at_utc=event_clock.isoformat())
    if model.get("status") != "SCORED":
        receipt["reason_code"] = str(model.get("reason_code") or "FULL_MODEL_NOT_SCORED")
        receipt["model_status"] = model.get("status")
        receipt["feature_diagnostics"] = model.get("feature_diagnostics")
        return None, receipt
    outputs = model.get("probability_outputs") or []
    full = [value for value in outputs if value.get("model_role") == "FULL_CONTROL"]
    if not (
        len(full) == 1 and model.get("reached_value") == current
        and number(mapping(model.get("exact_next")).get("bucket_native_value")) == target
        and str(mapping(model.get("exact_next")).get("token_id") or "") == token
    ):
        receipt["reason_code"] = "FULL_MODEL_IDENTITY_MISMATCH"
        return None, receipt

    card_id = digest({"request": request_id, "model": model.get("shadow_observation_id")})
    card = {
        "schema_version": CARD_SCHEMA, "card_id": card_id,
        "case_key": key, "station": station, "local_date": local_date,
        "event_slug": row.get("event_slug"), "official_provider": provider,
        "official_reached": current, "target": target, "exact_token_id": token,
        "model_decision_at_utc": model.get("decision_at_utc"),
        "model_recorded_at_utc": model.get("observer_recorded_at_utc"),
        "atomic_snapshot_at_utc": event_clock.isoformat(),
        "capture_generation_id": generation,
        "atomic_capture_id": model.get("atomic_capture_id"),
        "transition_evaluation_id": model.get("transition_evaluation_id"),
        "source_request_id": request_id,
        "probability_outputs": deepcopy(outputs),
        "safety": {
            "paper_only": True, "shadow_only": True,
            "main_pnl_influence": False, "trading_mutations": 0,
        },
    }
    receipt.update(status="PROVEN", reason_code="CAUSAL_FULL_MODEL_CARD_CREATED", card_id=card_id)
    return card, receipt


def process(
    state: Mapping[str, Any], authority_payload: Mapping[str, Any],
    passport: Mapping[str, Any], timing_state: Mapping[str, Any],
    registry: Mapping[str, Any], profiles: Mapping[str, Any],
    contract: Mapping[str, Any], *, recorded_at_utc: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    validate_state(state, contract)
    boundary, _fee, _threshold = validate_contract(contract)
    updated = deepcopy(dict(state))
    receipts: list[dict[str, Any]] = []
    for row in authority_payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = case_key(row)
        if not all(key.split("|")):
            continue
        current, _provider = _authority_identity(row)
        if current is None:
            continue
        event = _atomic_event(passport, row)
        event_clock = instant(event.get("captured_at_utc"))
        if event_clock is None or event_clock <= boundary:
            continue
        previous = number(mapping(updated.get("authoritative_high_water")).get(key))
        if previous is None:
            updated["authoritative_high_water"][key] = current
            receipts.append({
                "schema_version": "source_lead_causal_model_receipt_v1",
                "case_key": key, "station": row.get("station"),
                "local_date": row.get("local_date"), "status": "BASELINE_ONLY",
                "reason_code": "FORWARD_AUTHORITATIVE_BASELINE_RECORDED",
                "card_id": None, "trading_mutations": 0,
            })
            continue
        if current <= previous:
            continue
        if current != previous + 1.0:
            updated["authoritative_high_water"][key] = current
            receipts.append({
                "schema_version": "source_lead_causal_model_receipt_v1",
                "case_key": key, "station": row.get("station"),
                "local_date": row.get("local_date"), "status": "NEEDS_EVIDENCE",
                "reason_code": "NON_ADJACENT_AUTHORITATIVE_ADVANCE",
                "previous_value": previous, "current_value": current,
                "card_id": None, "trading_mutations": 0,
            })
            continue
        fingerprint = digest({"case": key, "previous": previous, "current": current,
                              "generation": passport.get("capture_generation_id")})
        if fingerprint in set(updated.get("attempt_fingerprints") or []):
            continue
        card, receipt = build_card(
            row, passport, timing_state, registry, profiles,
            previous_value=previous, recorded_at_utc=recorded_at_utc,
        )
        receipt["attempt_fingerprint"] = fingerprint
        receipts.append(receipt)
        updated.setdefault("attempt_fingerprints", []).append(fingerprint)
        if card is not None:
            updated["cards"][card["card_id"]] = card
            updated["authoritative_high_water"][key] = current
    return seal(updated), receipts


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], *,
                 generated_at_utc: str, new_receipts: list[Mapping[str, Any]]) -> dict[str, Any]:
    validate_state(state, contract)
    cards = list(mapping(state.get("cards")).values())
    return {
        "schema_version": REPORT_SCHEMA, "generated_at_utc": generated_at_utc,
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "baseline_station_days": len(mapping(state.get("authoritative_high_water"))),
        "causal_model_cards": len(cards),
        "new_causal_model_cards": sum(row.get("status") == "PROVEN" for row in new_receipts),
        "new_receipts": len(new_receipts),
        "latest_cards": cards[-30:],
        "health": {
            "state_integrity": "PROVEN", "forward_only": True,
            "main_pnl_mutations": 0, "trading_mutations": 0,
            "live_order_mutations": 0, "telegram_mutations": 0,
        },
    }
