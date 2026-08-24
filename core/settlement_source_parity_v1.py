"""Read-only operational-to-finalized settlement-source parity evidence.

The module compares a complete intraday observation series for the exact
settlement station-day with the later finalized official closeout passport.
It never grants decision or trading authority and never substitutes nearby
stations, dates, units, or late values for missing evidence.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any, Mapping
from zoneinfo import ZoneInfo


SCHEMA_VERSION = "settlement_source_parity_board_v1"
ROW_SCHEMA_VERSION = "settlement_source_parity_row_v1"
PARITY_STATIONS = frozenset({"EDDM", "EFHK", "EPWA", "ZSPD"})
PARITY_TIMEZONES = {
    "EDDM": "Europe/Berlin",
    "EFHK": "Europe/Helsinki",
    "EPWA": "Europe/Warsaw",
    "ZSPD": "Asia/Shanghai",
}


def _hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or ""))
    except ValueError:
        return None


def _parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def build_parity_row(
    *,
    station: str,
    local_date: str,
    operational: Mapping[str, Any] | None,
    finalized: Mapping[str, Any] | None,
    evaluated_at_utc: str,
) -> dict[str, Any]:
    station = station.upper()
    reasons: list[str] = []
    operational = operational if isinstance(operational, Mapping) else {}
    finalized = finalized if isinstance(finalized, Mapping) else {}
    operational_present = bool(operational)

    if station not in PARITY_STATIONS:
        reasons.append("station_not_in_parity_scope")
    if str(operational.get("station") or "").upper() != station:
        reasons.append("operational_station_mismatch")
    if str(operational.get("local_date") or "") != local_date:
        reasons.append("operational_local_date_mismatch")
    if operational.get("status") != "PROVEN":
        reasons.append("operational_capture_not_proven")
    if operational.get("all_observations_retained") is not True:
        reasons.append("operational_series_not_retained")

    operational_unit = str(operational.get("native_unit") or "").upper()
    observations = []
    for raw in operational.get("normalized_observations") or []:
        if not isinstance(raw, Mapping):
            continue
        if str(raw.get("station") or "").upper() != station:
            continue
        if str(raw.get("local_date") or "") != local_date:
            continue
        if str(raw.get("native_unit") or "").upper() != operational_unit:
            continue
        value = _number(raw.get("temp_native"))
        if value is not None:
            observations.append((value, str(raw.get("observed_at_utc") or "")))
    if not operational_unit:
        reasons.append("operational_unit_missing")
    if not observations:
        reasons.append("operational_station_day_observations_missing")
    operational_max = max((value for value, _ in observations), default=None)
    first_max_at = min(
        (clock for value, clock in observations if value == operational_max and clock),
        default=None,
    )

    final_station = str(finalized.get("station") or "").upper()
    final_date = str(finalized.get("market_date") or "")
    final_unit = str(
        finalized.get("market_temperature_unit")
        or finalized.get("official_source_unit")
        or ""
    ).upper()
    final_max = _number(finalized.get("official_daily_max_market_unit"))
    is_final = (
        finalized.get("status") == "PROVEN"
        and finalized.get("source_finalized") is True
    )

    if finalized:
        if final_station != station:
            reasons.append("finalized_station_mismatch")
        if final_date != local_date:
            reasons.append("finalized_local_date_mismatch")
        if is_final or final_max is not None:
            if finalized.get("settlement_source_identity_status") != "PROVEN":
                reasons.append("finalized_settlement_identity_not_proven")
            if final_unit and operational_unit and final_unit != operational_unit:
                reasons.append("operational_finalized_unit_mismatch")

    blocking_identity_reasons = [
        reason
        for reason in reasons
        if reason
        not in {
            "finalized_value_not_yet_available",
        }
    ]
    if not operational_present:
        status = "NO_OPERATIONAL_EVIDENCE"
    elif blocking_identity_reasons:
        status = "INVALID"
    elif not is_final or final_max is None:
        status = "WAITING_FINALIZED"
        reasons.append("finalized_value_not_yet_available")
    elif operational_max == final_max:
        status = "PROVEN_MATCH"
    else:
        status = "PROVEN_MISMATCH"
        reasons.append("operational_max_differs_from_finalized_max")

    target_day = _parse_date(local_date)
    finalized_at = (
        _parse_time(
            finalized.get("market_contract_frozen_at_utc")
            or finalized.get("collected_at_utc")
        )
        if is_final
        else None
    )
    publication_lag_days = None
    finalized_at_local = None
    if target_day is not None and finalized_at is not None:
        finalized_at_local = finalized_at.astimezone(ZoneInfo(PARITY_TIMEZONES[station]))
        publication_lag_days = (finalized_at_local.date() - target_day).days

    material = {
        "station": station,
        "local_date": local_date,
        "operational_source_payload_sha256": operational.get(
            "last_successful_source_payload_sha256"
        ),
        "finalized_passport_sha256": finalized.get("passport_sha256"),
        "operational_max": operational_max,
        "finalized_max": final_max,
        "unit": operational_unit or final_unit or None,
        "status": status,
    }
    return {
        "schema_version": ROW_SCHEMA_VERSION,
        **material,
        "operational_first_max_observed_at_utc": first_max_at,
        "operational_last_observation_at_utc": operational.get(
            "latest_observation_at_utc"
        ),
        "operational_observation_count": len(observations),
        "finalized_at_utc": (
            finalized_at.isoformat(timespec="seconds") if finalized_at else None
        ),
        "finalized_at_local": (
            finalized_at_local.isoformat(timespec="seconds")
            if finalized_at_local
            else None
        ),
        "publication_lag_days_local": publication_lag_days,
        "reasons": reasons,
        "parity_proven": status in {"PROVEN_MATCH", "PROVEN_MISMATCH"},
        "parity_match": True if status == "PROVEN_MATCH" else (
            False if status == "PROVEN_MISMATCH" else None
        ),
        "gate_clearance_candidate": status == "PROVEN_MATCH",
        "automatic_gate_change": False,
        "decision_influence": False,
        "paper_only": True,
        "shadow_only": True,
        "evaluated_at_utc": evaluated_at_utc,
        "parity_row_sha256": _hash(material),
    }


def build_parity_board(
    *,
    operational_state: Mapping[str, Any],
    finalized_board: Mapping[str, Any],
    evaluated_at_utc: str,
    target_date: str | None = None,
) -> dict[str, Any]:
    operational_rows = operational_state.get("station_days")
    finalized_rows = finalized_board.get("passports")
    operational_rows = operational_rows if isinstance(operational_rows, Mapping) else {}
    finalized_rows = finalized_rows if isinstance(finalized_rows, Mapping) else {}

    keys = sorted(
        key
        for key in set(operational_rows) | set(finalized_rows)
        if str(key).partition("|")[0] in PARITY_STATIONS
        and (target_date is None or str(key).partition("|")[2] == target_date)
    )
    rows = []
    for key in keys:
        station, separator, local_date = str(key).partition("|")
        if not separator:
            continue
        rows.append(
            build_parity_row(
                station=station,
                local_date=local_date,
                operational=operational_rows.get(key),
                finalized=finalized_rows.get(key),
                evaluated_at_utc=evaluated_at_utc,
            )
        )
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": evaluated_at_utc,
        "target_date": target_date,
        "rows": rows,
        "summary": {
            "rows": len(rows),
            "status_counts": dict(sorted(counts.items())),
            "proven": sum(row["parity_proven"] for row in rows),
            "matches": sum(row["parity_match"] is True for row in rows),
            "mismatches": sum(row["parity_match"] is False for row in rows),
            "waiting": sum(row["status"] == "WAITING_FINALIZED" for row in rows),
            "no_operational_evidence": sum(
                row["status"] == "NO_OPERATIONAL_EVIDENCE" for row in rows
            ),
            "automatic_gate_changes": 0,
        },
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "automatic_gate_change": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }
