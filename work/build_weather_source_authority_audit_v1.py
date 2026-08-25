#!/usr/bin/env python3
"""Audit weather-market coverage and source authority without trading effects.

The audit keeps three questions separate:

1. Is every captured market represented in the atomic probability passport?
2. Do market, registry, settlement, station, date, and unit identities agree?
3. Did an operational-only source control the probability surface while a
   settlement-aligned source disagreed?

The output is deliberately fail-closed.  A non-green row never authorizes a
new positive paper entry.  This script does not change formulas, positions,
orders, risk, live trading, or Telegram.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
if str(WORK) not in sys.path:
    sys.path.insert(0, str(WORK))

from build_weatherbuck_v2 import iter_json_array_field  # noqa: E402
from wu_registry import WU_META  # noqa: E402


OUTPUTS = ROOT / "outputs"
BOOKS_LATEST = OUTPUTS / "temperature_ladder_books" / "latest.json"
ATOMIC_LATEST = OUTPUTS / "atomic_probability_passport" / "latest.json"
OUT_DIR = OUTPUTS / "weather_source_authority_audit_v1"
OUT_JSON = OUT_DIR / "latest.json"
OUT_MD = OUT_DIR / "latest.md"
REPLAY_STATE = OUT_DIR / "replay_state.json"
REPLAY_STATE_SCHEMA = "weather_source_authority_replay_state_v1"
REPLAY_RECENT_GENERATION_LIMIT = 24
AUTHORITY_RECEIPT_GENERATION_LIMIT = 12

# These markets have explicit non-WU settlement adapters in the canonical
# source contract.  Absence from WU_META is therefore expected, not a registry
# omission.  LTFM resolves through its NOAA/METAR station series.
NON_WU_SETTLEMENT_STATIONS = {"HKO", "LTFM", "UUWW"}
MAX_DELTA_EPSILON_C = 0.25


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"unreadable JSON input {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object in {path}")
    return payload


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_station(value: Any) -> str:
    return str(value or "").strip().upper()


def event_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        normalize_station(row.get("icao") or row.get("station")),
        str(row.get("local_date") or row.get("market_date") or "").strip(),
        str(row.get("event_slug") or "").strip(),
    )


def max_native_to_c(value: Any, unit: Any) -> float | None:
    parsed = fnum(value)
    if parsed is None:
        return None
    return round((parsed - 32.0) * 5.0 / 9.0, 6) if str(unit or "").upper() == "F" else parsed


def unique_book_events(rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    events: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        key = event_key(row)
        if not all(key):
            continue
        weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), Mapping) else {}
        contract = (
            weather.get("market_source_contract_v10")
            if isinstance(weather.get("market_source_contract_v10"), Mapping)
            else {}
        )
        compact = {
            "icao": key[0],
            "local_date": key[1],
            "event_slug": key[2],
            "city": row.get("city"),
            "market_unit": str(row.get("market_unit") or "").upper(),
            "capture_generation_id": row.get("capture_generation_id"),
            "market_station": normalize_station(contract.get("market_station")),
            "settlement_station": normalize_station(contract.get("settlement_station")),
            "contract_market_unit": str(contract.get("market_temperature_unit") or "").upper(),
            "event_source_contract_required": row.get("event_source_contract_required") is True,
            "event_source_contract_match_status": row.get("event_source_contract_match_status"),
            "event_source_contract": dict(row.get("event_source_contract"))
            if isinstance(row.get("event_source_contract"), Mapping)
            else {},
        }
        previous = events.get(key)
        if previous is None:
            compact["book_row_count"] = 1
            compact["book_identity_conflicts"] = []
            events[key] = compact
            continue
        previous["book_row_count"] = int(previous.get("book_row_count") or 0) + 1
        for field in (
            "market_unit",
            "capture_generation_id",
            "market_station",
            "settlement_station",
            "contract_market_unit",
            "event_source_contract_required",
            "event_source_contract_match_status",
            "event_source_contract",
        ):
            if compact.get(field) != previous.get(field):
                previous.setdefault("book_identity_conflicts", []).append(field)
    return events


def settlement_evidence(
    event: Mapping[str, Any], book: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    station = normalize_station(event.get("icao"))
    market_unit = str(event.get("market_unit") or "").upper()
    intraday = (
        weather.get("wu_intraday_settlement_station_observation")
        if isinstance(weather.get("wu_intraday_settlement_station_observation"), Mapping)
        else {}
    )
    aviation = weather.get("aviation_context") if isinstance(weather.get("aviation_context"), Mapping) else {}
    event_contract = (
        book.get("event_source_contract")
        if isinstance(book, Mapping) and isinstance(book.get("event_source_contract"), Mapping)
        else {}
    )
    contract_provider = str(event_contract.get("polymarket_resolution_family") or "").upper()
    exact_contract_proven = bool(
        event_contract
        and book.get("event_source_contract_match_status") == "EXACT_MATCH"
        and event_contract.get("settlement_identity_status") == "MATCH"
        and event_contract.get("settlement_identity_ready") is True
        and normalize_station(event_contract.get("icao")) == station
        and str(event_contract.get("local_date") or "") == str(event.get("local_date") or "")
        and str(event_contract.get("event_slug") or "") == str(event.get("event_slug") or "")
        and str(event_contract.get("market_unit") or "").upper() == market_unit
        and bool(event_contract.get("contract_hash"))
    )

    basis = "missing"
    authorized_c: float | None = None
    if weather.get("official_history_finalized") is True and fnum(weather.get("official_final_c")) is not None:
        basis = "official_final"
        authorized_c = fnum(weather.get("official_final_c"))
    elif exact_contract_proven and contract_provider == "HKO" and fnum(weather.get("hko_running_daily_max_c")) is not None:
        basis = "hko_official_live"
        authorized_c = fnum(weather.get("hko_running_daily_max_c"))
    elif (
        exact_contract_proven
        and contract_provider == "NOAA_WRH"
        and weather.get("source") in {"accumulated_noaa_metar", "accumulated_metar"}
        and fnum(weather.get("running_daily_max_c")) is not None
    ):
        basis = "noaa_event_contract_running_max"
        authorized_c = fnum(weather.get("running_daily_max_c"))
    # Legacy fallbacks remain for old evidence created before exact event-date
    # source contracts became mandatory.
    elif not event_contract and station == "HKO" and fnum(weather.get("hko_running_daily_max_c")) is not None:
        basis = "hko_official_live"
        authorized_c = fnum(weather.get("hko_running_daily_max_c"))
    elif station == "UUWW" and fnum(aviation.get("retained_station_day_high_water_c")) is not None:
        basis = "special_settlement_adapter_aviation"
        authorized_c = fnum(aviation.get("retained_station_day_high_water_c"))
    elif station == "LTFM" and fnum(aviation.get("retained_station_day_high_water_c")) is not None:
        basis = "noaa_metar_settlement_station"
        authorized_c = fnum(aviation.get("retained_station_day_high_water_c"))
    retained = (
        intraday.get("station_day_high_water_evidence")
        if isinstance(intraday.get("station_day_high_water_evidence"), Mapping)
        else {}
    )
    retained_identity_proven = bool(
        retained.get("schema_version")
        == "wu_intraday_station_day_high_water_evidence_v1"
        and normalize_station(retained.get("station")) == station
        and str(retained.get("local_date") or "") == str(event.get("local_date") or "")
        and str(retained.get("native_unit") or "").upper() == market_unit
        and retained.get("query_role") == "settlement"
        and retained.get("settlement_source_identity_status") == "PROVEN"
        and retained.get("settlement_query_matches_registry") is True
        and retained.get("provisional_not_final") is True
        and retained.get("decision_influence") is False
        and fnum(retained.get("station_day_max_native")) is not None
    )
    retained_regression = bool(
        intraday.get("status") == "NO_EVIDENCE"
        and intraday.get("reason") == "source_max_regression_retained"
        and "source_station_day_max_regressed"
        in (intraday.get("rejection_reasons") or [])
    )
    wu_may_authorize = not event_contract or (exact_contract_proven and contract_provider == "WU")
    if basis == "missing" and wu_may_authorize and retained_regression and retained_identity_proven:
        basis = "wu_intraday_retained_station_day_high_water"
        authorized_c = max_native_to_c(
            retained.get("station_day_max_native"),
            retained.get("native_unit") or market_unit,
        )
    elif basis == "missing" and wu_may_authorize and intraday.get("status") == "PROVEN":
        basis = "wu_intraday_settlement_station"
        authorized_c = max_native_to_c(
            intraday.get("station_day_max_native"),
            intraday.get("native_unit") or market_unit,
        )

    return {
        "basis": basis,
        "authorized_max_c": authorized_c,
        "event_source_contract_required": bool(
            isinstance(book, Mapping) and book.get("event_source_contract_required") is True
        ),
        "event_source_contract_status": "PROVEN" if exact_contract_proven else (
            "MISSING" if not event_contract else "UNPROVEN"
        ),
        "event_source_contract_provider": contract_provider or None,
        "event_source_contract_hash": event_contract.get("contract_hash"),
        "intraday_status": intraday.get("status"),
        "intraday_station": normalize_station(intraday.get("station")),
        "intraday_local_date": str(intraday.get("local_date") or ""),
        "intraday_native_unit": str(intraday.get("native_unit") or "").upper(),
        "intraday_station_day_max_native": fnum(intraday.get("station_day_max_native")),
        "intraday_observation_ids": sorted(
            normalize_station(value)
            for value in (intraday.get("observation_ids") or [])
            if normalize_station(value)
        ),
        "intraday_identity_status": intraday.get("settlement_source_identity_status"),
        "intraday_positive_yes_candidate": intraday.get("positive_yes_proof_candidate"),
        "intraday_reason": intraday.get("reason"),
        "retained_high_water_used": basis == "wu_intraday_retained_station_day_high_water",
        "retained_high_water_identity_proven": retained_identity_proven,
        "raw_station_day_max_native": fnum(intraday.get("raw_station_day_max_native")),
        "intraday_rejection_reasons": sorted(
            str(value) for value in (intraday.get("rejection_reasons") or []) if value
        ),
        "intraday_collector_coverage": dict(intraday.get("collector_coverage"))
        if isinstance(intraday.get("collector_coverage"), Mapping)
        else {},
        "aviation_max_c": fnum(aviation.get("retained_station_day_high_water_c")),
        "operational_max_c": fnum(weather.get("operational_running_daily_max_c")),
        "running_max_c": fnum(weather.get("running_daily_max_c")),
        "atomic_source": weather.get("source"),
        "atomic_source_status": weather.get("source_status"),
        "market_station": normalize_station(weather.get("market_station")),
        "settlement_station": normalize_station(weather.get("settlement_station")),
    }


def expected_observation_id(station: str, registry: Mapping[str, Mapping[str, Any]]) -> str:
    meta = registry.get(station) if isinstance(registry.get(station), Mapping) else {}
    return normalize_station(meta.get("settlement_expected_observation_id") or station)


def audit_event(
    event: Mapping[str, Any],
    book: Mapping[str, Any] | None,
    *,
    registry: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    station, local_date, slug = event_key(event)
    capture_local_date = str(event.get("capture_local_date") or "")
    future_event_pending = bool(capture_local_date and local_date > capture_local_date)
    market_unit = str(event.get("market_unit") or "").upper()
    evidence = settlement_evidence(event, book)
    blockers: list[str] = []
    warnings: list[str] = []

    if not station or not local_date or not slug:
        blockers.append("atomic_event_identity_incomplete")
    if market_unit not in {"C", "F"}:
        blockers.append("atomic_market_unit_invalid")
    if book is None:
        blockers.append("atomic_event_missing_from_book_roster")
    else:
        if book.get("book_identity_conflicts"):
            blockers.append("book_rows_identity_inconsistent")
        if str(book.get("market_unit") or "").upper() != market_unit:
            blockers.append("book_atomic_market_unit_mismatch")
        if book.get("contract_market_unit") and book.get("contract_market_unit") != market_unit:
            blockers.append("contract_market_unit_mismatch")
        for field in ("market_station", "settlement_station"):
            value = normalize_station(book.get(field))
            if value and value != station:
                blockers.append(f"book_{field}_mismatch")
        if book.get("capture_generation_id") != event.get("capture_generation_id"):
            blockers.append("book_atomic_generation_mismatch")

    if evidence["market_station"] and evidence["market_station"] != station:
        blockers.append("atomic_market_station_mismatch")
    if evidence["settlement_station"] and evidence["settlement_station"] != station:
        blockers.append("atomic_settlement_station_mismatch")

    exact_provider = evidence["event_source_contract_provider"]
    if evidence["event_source_contract_required"] and evidence["event_source_contract_status"] != "PROVEN":
        blockers.append("event_source_contract_unproven")

    wu_is_authoritative = exact_provider == "WU" or not exact_provider
    if wu_is_authoritative and station not in registry and station not in NON_WU_SETTLEMENT_STATIONS:
        blockers.append("settlement_station_missing_from_registry")

    if station in registry and wu_is_authoritative:
        intraday_station = evidence["intraday_station"]
        if intraday_station and intraday_station != station:
            blockers.append("intraday_station_substitution")
        intraday_date = evidence["intraday_local_date"]
        if intraday_date and intraday_date != local_date:
            blockers.append("intraday_local_date_mismatch")
        native_unit = evidence["intraday_native_unit"]
        if native_unit and native_unit != market_unit:
            blockers.append("intraday_market_unit_mismatch")
        if evidence["intraday_status"] == "PROVEN":
            if evidence["intraday_identity_status"] != "PROVEN":
                blockers.append("intraday_settlement_identity_not_proven")
            expected = expected_observation_id(station, registry)
            observed_ids = evidence["intraday_observation_ids"]
            if observed_ids and expected not in observed_ids:
                blockers.append("intraday_observation_id_substitution")

    authorized = fnum(evidence["authorized_max_c"])
    operational = fnum(evidence["operational_max_c"])
    running = fnum(evidence["running_max_c"])
    diagnostic_settlement_c = None
    if (
        evidence["intraday_identity_status"] == "PROVEN"
        and evidence["intraday_station"] == station
        and evidence["intraday_local_date"] == local_date
        and evidence["intraday_native_unit"] == market_unit
    ):
        diagnostic_settlement_c = max_native_to_c(
            evidence["intraday_station_day_max_native"], market_unit,
        )
    delta = abs(operational - authorized) if operational is not None and authorized is not None else None
    operational_above_authorized = bool(
        operational is not None and authorized is not None
        and operational - authorized > MAX_DELTA_EPSILON_C
    )
    operational_below_authorized = bool(
        operational is not None and authorized is not None
        and authorized - operational > MAX_DELTA_EPSILON_C
    )
    diagnostic_delta = (
        abs(operational - diagnostic_settlement_c)
        if operational is not None and diagnostic_settlement_c is not None
        else None
    )
    potential_stale_conflict = bool(
        authorized is None
        and diagnostic_delta is not None
        and diagnostic_delta > MAX_DELTA_EPSILON_C
    )
    registry_meta = registry.get(station) if isinstance(registry.get(station), Mapping) else {}
    known_physical_settlement_divergence = bool(
        str(registry_meta.get("physical_settlement_role_divergence") or "").lower() == "true"
        and potential_stale_conflict
        and evidence["atomic_source"] == "wu_fast_station_day_high_water"
    )
    # A slower operational source may temporarily sit below an identity-bound,
    # monotonic settlement high-water.  That is source lag, not a contradiction.
    # The inverse remains fail-closed because an operational-only higher max can
    # move the probability surface beyond settlement-authorized evidence.
    source_conflict = operational_above_authorized
    unauthorized_controls_surface = bool(
        source_conflict
        and running is not None
        and operational is not None
        and abs(running - operational) <= MAX_DELTA_EPSILON_C
        and abs(running - authorized) > MAX_DELTA_EPSILON_C
    )
    if source_conflict:
        warnings.append("operational_settlement_max_conflict")
    if operational_below_authorized:
        warnings.append("operational_source_lags_settlement_high_water")
    if unauthorized_controls_surface:
        blockers.append("operational_only_source_controls_probability_surface")
    if potential_stale_conflict:
        warnings.append("stale_settlement_max_disagrees_with_operational")
    if (
        evidence["atomic_source"] == "wu_fast_station_day_high_water"
        and authorized is None
    ):
        warnings.append("operational_source_identity_not_proven_for_settlement")
    if known_physical_settlement_divergence:
        blockers.append("known_physical_settlement_divergence_controls_probability_surface")
    if authorized is None:
        warnings.append("settlement_authorized_max_missing")

    if blockers:
        verdict = "BROKEN"
    elif future_event_pending:
        verdict = "FUTURE_PENDING"
    elif source_conflict:
        verdict = "SOURCE_CONFLICT"
    elif authorized is None:
        verdict = "NO_EVIDENCE"
    else:
        verdict = "GREEN"

    return {
        "station": station,
        "city": event.get("city") or (book or {}).get("city"),
        "local_date": local_date,
        "event_slug": slug,
        "market_unit": market_unit,
        "capture_generation_id": event.get("capture_generation_id"),
        "capture_local_date": capture_local_date or None,
        "verdict": verdict,
        "new_positive_paper_entry_allowed": verdict == "GREEN",
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "source_authority": {
            **evidence,
            "operational_settlement_delta_c": round(delta, 6) if delta is not None else None,
            "diagnostic_settlement_max_c": diagnostic_settlement_c,
            "diagnostic_operational_delta_c": (
                round(diagnostic_delta, 6) if diagnostic_delta is not None else None
            ),
            "potential_stale_source_conflict": potential_stale_conflict,
            "known_physical_settlement_divergence": known_physical_settlement_divergence,
            "source_conflict": source_conflict,
            "operational_source_lags_settlement_high_water": operational_below_authorized,
            "operational_only_source_controls_probability_surface": unauthorized_controls_surface,
        },
        "book_coverage": dict(book or {}),
        "decision_influence": False,
        "paper_only": True,
    }


def build_audit(
    *,
    book_rows: Iterable[Mapping[str, Any]],
    atomic: Mapping[str, Any],
    registry: Mapping[str, Mapping[str, Any]] = WU_META,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    books = unique_book_events(book_rows)
    events = atomic.get("events") if isinstance(atomic.get("events"), list) else []
    atomic_map = {
        event_key(event): event
        for event in events
        if isinstance(event, Mapping) and all(event_key(event))
    }
    rows = [audit_event(event, books.get(key), registry=registry) for key, event in sorted(atomic_map.items())]

    for key, book in sorted(books.items()):
        if key in atomic_map:
            continue
        rows.append(
            {
                "station": key[0],
                "city": book.get("city"),
                "local_date": key[1],
                "event_slug": key[2],
                "market_unit": book.get("market_unit"),
                "capture_generation_id": book.get("capture_generation_id"),
                "verdict": "BROKEN",
                "new_positive_paper_entry_allowed": False,
                "blockers": ["book_market_missing_from_atomic_probability_passport"],
                "warnings": [],
                "source_authority": {},
                "book_coverage": dict(book),
                "decision_influence": False,
                "paper_only": True,
            }
        )

    rows.sort(key=lambda row: (str(row.get("station")), str(row.get("local_date")), str(row.get("event_slug"))))
    counts = Counter(str(row.get("verdict")) for row in rows)
    rejection_reasons = Counter(
        reason
        for row in rows
        for reason in (
            (row.get("source_authority") or {}).get("intraday_rejection_reasons") or []
        )
    )
    overall = "PROVEN" if rows and counts == {"GREEN": len(rows)} else "BROKEN" if counts.get("BROKEN") else "NO_EVIDENCE"
    return {
        "schema_version": "weather_source_authority_audit_v1",
        "generated_at_utc": generated_at_utc or now_utc(),
        "capture_generation_id": atomic.get("capture_generation_id"),
        "overall_status": overall,
        "summary": {
            "event_count": len(rows),
            "green_count": counts.get("GREEN", 0),
            "source_conflict_count": counts.get("SOURCE_CONFLICT", 0),
            "broken_count": counts.get("BROKEN", 0),
            "no_evidence_count": counts.get("NO_EVIDENCE", 0),
            "future_pending_count": counts.get("FUTURE_PENDING", 0),
            "positive_entry_allowed_count": sum(bool(row.get("new_positive_paper_entry_allowed")) for row in rows),
            "book_event_count": len(books),
            "atomic_event_count": len(atomic_map),
            "intraday_rejection_reason_counts": dict(sorted(rejection_reasons.items())),
            "potential_stale_source_conflict_count": sum(
                bool((row.get("source_authority") or {}).get("potential_stale_source_conflict"))
                for row in rows
            ),
        },
        "rows": rows,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "live_changed": False,
            "risk_changed": False,
            "orders_sent": False,
            "telegram_sent": False,
        },
    }


def empty_replay_state(*, generated_at_utc: str) -> dict[str, Any]:
    return {
        "schema_version": REPLAY_STATE_SCHEMA,
        "activation_boundary_utc": generated_at_utc,
        "updated_at_utc": generated_at_utc,
        "generation_count": 0,
        "seen_capture_generation_ids": [],
        "verdict_counts": {},
        "blocker_counts": {},
        "warning_counts": {},
        "stations": {},
        "recent_generations": [],
        "recent_authority_generations": [],
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "live_changed": False,
            "risk_changed": False,
            "orders_sent": False,
            "telegram_sent": False,
        },
    }


def _increment_counts(target: dict[str, Any], values: Iterable[Any]) -> None:
    for raw in values:
        key = str(raw or "").strip()
        if key:
            target[key] = int(target.get(key) or 0) + 1


_REPLAY_VERDICT_PRIORITY = {
    "GREEN": 0,
    "FUTURE_PENDING": 1,
    "NO_EVIDENCE": 2,
    "SOURCE_CONFLICT": 3,
    "BROKEN": 4,
}


def _authority_generation_receipt(generation: str, generated: str,
                                  rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "capture_generation_id": generation,
        "generated_at_utc": generated,
        "rows": [{
            "station": normalize_station(row.get("station")),
            "local_date": str(row.get("local_date") or ""),
            "event_slug": str(row.get("event_slug") or ""),
            "capture_generation_id": str(row.get("capture_generation_id") or generation),
            "verdict": row.get("verdict"),
            "new_positive_paper_entry_allowed": row.get("new_positive_paper_entry_allowed") is True,
            "source_authority": dict(row.get("source_authority") or {}),
            "blockers": list(row.get("blockers") or []),
            "warnings": list(row.get("warnings") or []),
        } for row in rows if isinstance(row, Mapping)],
    }


def update_replay_state(
    state: Mapping[str, Any] | None,
    audit: Mapping[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Accumulate one exact audit generation without double-counting retries."""

    generated = str(audit.get("generated_at_utc") or now_utc())
    if state:
        if state.get("schema_version") != REPLAY_STATE_SCHEMA:
            raise ValueError("source authority replay state schema mismatch")
        # Copy the compact aggregate fields first and never serialize the
        # oversized exact-generation arrays a second time.  The previous
        # json.dumps/json.loads deepcopy briefly held two expanded 17-MB state
        # trees and crossed the service's 160-MB memory budget during migration.
        next_state = {
            key: json.loads(json.dumps(value))
            for key, value in state.items()
            if key not in {"recent_generations", "recent_authority_generations"}
        }
        next_state["recent_generations"] = json.loads(json.dumps(list(
            state.get("recent_generations") or []
        )[-REPLAY_RECENT_GENERATION_LIMIT:]))
        next_state["recent_authority_generations"] = json.loads(json.dumps(list(
            state.get("recent_authority_generations") or []
        )[-AUTHORITY_RECEIPT_GENERATION_LIMIT:]))
    else:
        next_state = empty_replay_state(generated_at_utc=generated)

    generation = str(audit.get("capture_generation_id") or "").strip()
    if not generation:
        raise ValueError("source authority audit capture generation missing")
    seen = {
        str(value) for value in next_state.get("seen_capture_generation_ids") or []
        if str(value)
    }
    rows = audit.get("rows") if isinstance(audit.get("rows"), list) else []
    if generation in seen:
        authority_recent = list(next_state.get("recent_authority_generations") or [])
        if not any(str(row.get("capture_generation_id") or "") == generation
                   for row in authority_recent if isinstance(row, Mapping)):
            authority_recent.append(_authority_generation_receipt(generation, generated, rows))
            next_state["recent_authority_generations"] = authority_recent[-AUTHORITY_RECEIPT_GENERATION_LIMIT:]
        next_state["updated_at_utc"] = generated
        return next_state, False

    generation_verdicts: Counter[str] = Counter()
    generation_blockers: Counter[str] = Counter()
    station_verdicts: dict[str, str] = {}
    station_generation_rows: dict[str, dict[str, Any]] = {}
    stations = next_state.setdefault("stations", {})
    if not isinstance(stations, dict):
        raise ValueError("source authority replay stations state invalid")
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        station = normalize_station(row.get("station"))
        verdict = str(row.get("verdict") or "NO_EVIDENCE")
        blockers = [str(value) for value in row.get("blockers") or [] if value]
        warnings = [str(value) for value in row.get("warnings") or [] if value]
        generation_verdicts[verdict] += 1
        generation_blockers.update(blockers)
        if station:
            station_generation = station_generation_rows.setdefault(station, {
                "station": station,
                "city": row.get("city"),
                "verdicts": set(),
                "blockers": set(),
                "warnings": set(),
                "last_local_date": row.get("local_date"),
                "last_event_slug": row.get("event_slug"),
            })
            station_generation["city"] = row.get("city") or station_generation.get("city")
            station_generation["verdicts"].add(verdict)
            station_generation["blockers"].update(blockers)
            station_generation["warnings"].update(warnings)
            if str(row.get("local_date") or "") >= str(station_generation.get("last_local_date") or ""):
                station_generation["last_local_date"] = row.get("local_date")
                station_generation["last_event_slug"] = row.get("event_slug")

    # A station can have today's and tomorrow's markets in the same atomic
    # generation.  Replay counts evidence once per generation+station so a
    # single capture cannot manufacture a "recurring" blocker.
    for station, station_generation in sorted(station_generation_rows.items()):
            verdicts = station_generation.get("verdicts") or {"NO_EVIDENCE"}
            verdict = max(
                verdicts,
                key=lambda value: (_REPLAY_VERDICT_PRIORITY.get(str(value), 2), str(value)),
            )
            blockers = sorted(station_generation.get("blockers") or [])
            warnings = sorted(station_generation.get("warnings") or [])
            station_verdicts[station] = str(verdict)
            station_state = stations.setdefault(station, {
                "station": station,
                "city": station_generation.get("city"),
                "generation_count": 0,
                "verdict_counts": {},
                "blocker_counts": {},
                "warning_counts": {},
            })
            if not isinstance(station_state, dict):
                raise ValueError("source authority replay station row invalid")
            station_state["city"] = station_generation.get("city") or station_state.get("city")
            station_state["generation_count"] = int(station_state.get("generation_count") or 0) + 1
            _increment_counts(station_state.setdefault("verdict_counts", {}), [verdict])
            _increment_counts(station_state.setdefault("blocker_counts", {}), blockers)
            _increment_counts(station_state.setdefault("warning_counts", {}), warnings)
            station_state["last_verdict"] = verdict
            station_state["last_local_date"] = station_generation.get("last_local_date")
            station_state["last_event_slug"] = station_generation.get("last_event_slug")
            station_state["last_generation_id"] = generation
            station_state["last_seen_at_utc"] = generated

    _increment_counts(next_state.setdefault("verdict_counts", {}), generation_verdicts.elements())
    _increment_counts(next_state.setdefault("blocker_counts", {}), generation_blockers.elements())
    _increment_counts(
        next_state.setdefault("warning_counts", {}),
        (
            warning
            for row in rows if isinstance(row, Mapping)
            for warning in row.get("warnings") or []
        ),
    )
    recent = list(next_state.get("recent_generations") or [])
    recent.append({
        "capture_generation_id": generation,
        "generated_at_utc": generated,
        "verdict_counts": dict(sorted(generation_verdicts.items())),
        "blocker_counts": dict(sorted(generation_blockers.items())),
        "station_verdicts": dict(sorted(station_verdicts.items())),
    })
    authority_recent = list(next_state.get("recent_authority_generations") or [])
    authority_recent.append(_authority_generation_receipt(generation, generated, rows))
    seen.add(generation)
    next_state["generation_count"] = int(next_state.get("generation_count") or 0) + 1
    next_state["seen_capture_generation_ids"] = sorted(seen)[-2000:]
    next_state["recent_generations"] = recent[-REPLAY_RECENT_GENERATION_LIMIT:]
    next_state["recent_authority_generations"] = authority_recent[-AUTHORITY_RECEIPT_GENERATION_LIMIT:]
    next_state["updated_at_utc"] = generated
    return next_state, True


def replay_summary(state: Mapping[str, Any]) -> dict[str, Any]:
    stations = state.get("stations") if isinstance(state.get("stations"), Mapping) else {}
    station_rows: list[dict[str, Any]] = []
    for station, raw in sorted(stations.items()):
        row = raw if isinstance(raw, Mapping) else {}
        blockers = {
            str(reason): int(count)
            for reason, count in (row.get("blocker_counts") or {}).items()
            if int(count or 0) > 0
        }
        recurring = {
            reason: count for reason, count in blockers.items() if count >= 2
        }
        station_rows.append({
            "station": station,
            "city": row.get("city"),
            "generation_count": int(row.get("generation_count") or 0),
            "verdict_counts": dict(row.get("verdict_counts") or {}),
            "blocker_counts": dict(sorted(blockers.items())),
            "recurring_blocker_counts": dict(sorted(recurring.items())),
            "last_verdict": row.get("last_verdict"),
            "last_local_date": row.get("last_local_date"),
            "last_generation_id": row.get("last_generation_id"),
        })
    return {
        "schema_version": "weather_source_authority_replay_summary_v1",
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "updated_at_utc": state.get("updated_at_utc"),
        "generation_count": int(state.get("generation_count") or 0),
        "station_count": len(station_rows),
        "verdict_counts": dict(state.get("verdict_counts") or {}),
        "blocker_counts": dict(state.get("blocker_counts") or {}),
        "warning_counts": dict(state.get("warning_counts") or {}),
        "stations_with_recurring_blockers": sum(
            bool(row["recurring_blocker_counts"]) for row in station_rows
        ),
        "station_rows": station_rows,
        "recent_generations": list(state.get("recent_generations") or []),
        "decision_influence": False,
        "paper_only": True,
    }


def authority_receipt_replay(state: Mapping[str, Any]) -> dict[str, Any]:
    """Expose bounded exact rows; aggregate replay alone cannot authorize an entry."""
    generations = [
        dict(row) for row in (state.get("recent_authority_generations") or [])
        if isinstance(row, Mapping)
    ]
    return {
        "schema_version": "weather_source_authority_receipt_replay_v1",
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "updated_at_utc": state.get("updated_at_utc"),
        "generation_count": len(generations),
        "generations": generations,
        "decision_influence": False,
        "paper_only": True,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Source Authority Audit v1",
        "",
        f"- Overall: `{payload.get('overall_status')}`",
        f"- Generation: `{payload.get('capture_generation_id')}`",
        f"- Events: `{summary.get('event_count')}`",
        f"- GREEN: `{summary.get('green_count')}`",
        f"- SOURCE_CONFLICT: `{summary.get('source_conflict_count')}`",
        f"- BROKEN: `{summary.get('broken_count')}`",
        f"- NO_EVIDENCE: `{summary.get('no_evidence_count')}`",
        f"- FUTURE_PENDING: `{summary.get('future_pending_count')}`",
        "",
        "| Station | Date | Verdict | Authorized max | Operational max | Running max | Blockers / warnings |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") if isinstance(payload.get("rows"), list) else []:
        authority = row.get("source_authority") if isinstance(row.get("source_authority"), Mapping) else {}
        reasons = list(row.get("blockers") or []) + list(row.get("warnings") or [])
        lines.append(
            "| {station} | {date} | {verdict} | {authorized} | {operational} | {running} | {reasons} |".format(
                station=row.get("station"),
                date=row.get("local_date"),
                verdict=row.get("verdict"),
                authorized=authority.get("authorized_max_c"),
                operational=authority.get("operational_max_c"),
                running=authority.get("running_max_c"),
                reasons="; ".join(reasons) or "—",
            )
        )
    replay = payload.get("history_replay") if isinstance(payload.get("history_replay"), Mapping) else {}
    lines.extend([
        "",
        "## Generation replay",
        "",
        f"- Generations retained: `{replay.get('generation_count', 0)}`",
        f"- Stations observed: `{replay.get('station_count', 0)}`",
        f"- Stations with recurring blockers: `{replay.get('stations_with_recurring_blockers', 0)}`",
        "",
        "| Station | Generations | Last verdict | Recurring blockers |",
        "|---|---:|---|---|",
    ])
    for row in replay.get("station_rows") if isinstance(replay.get("station_rows"), list) else []:
        recurring = row.get("recurring_blocker_counts") or {}
        lines.append(
            f"| {row.get('station')} | {row.get('generation_count')} | "
            f"{row.get('last_verdict')} | "
            f"{'; '.join(f'{key}={value}' for key, value in recurring.items()) or '—'} |"
        )
    lines.extend(["", "Paper/shadow audit only. Live, risk, orders and Telegram are unchanged.", ""])
    return "\n".join(lines)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.incoming")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--books", type=Path, default=BOOKS_LATEST)
    parser.add_argument("--atomic", type=Path, default=ATOMIC_LATEST)
    parser.add_argument("--output-json", type=Path, default=OUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUT_MD)
    parser.add_argument("--replay-state", type=Path, default=REPLAY_STATE)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--fail-on-non-proven",
        action="store_true",
        help="return exit 2 for a non-PROVEN audit (runtime observer defaults to exit 0)",
    )
    args = parser.parse_args()

    payload = build_audit(
        book_rows=iter_json_array_field(args.books, "rows"),
        atomic=read_json(args.atomic),
    )
    previous_replay_state = read_json(args.replay_state) if args.replay_state.exists() else {}
    next_replay_state, replay_generation_added = update_replay_state(
        previous_replay_state, payload,
    )
    payload["history_replay"] = replay_summary(next_replay_state)
    payload["authority_receipt_replay"] = authority_receipt_replay(next_replay_state)
    payload["summary"]["replay_generation_added"] = replay_generation_added
    if not args.dry_run:
        atomic_write(
            args.replay_state,
            json.dumps(next_replay_state, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
        atomic_write(args.output_json, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        atomic_write(args.output_md, render_markdown(payload))
    print(json.dumps({"overall_status": payload["overall_status"], **payload["summary"]}, sort_keys=True))
    if args.fail_on_non_proven and payload["overall_status"] != "PROVEN":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
