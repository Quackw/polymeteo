from __future__ import annotations

"""Read-only City Passport v2 context helpers.

The passport is explanatory evidence.  It cannot select a bucket, change a
gate, size an entry, mutate a cohort, or authorize money.  Missing knowledge is
represented explicitly as ``NO_EVIDENCE`` rather than guessed.
"""

from copy import deepcopy
from datetime import datetime
import hashlib
import json
from typing import Any, Mapping


SCHEMA_VERSION = "city_passport_v2"
REPORT_SCHEMA_VERSION = "city_passport_v2_report_v1"
EVIDENCE_GRADES = frozenset({"PROVEN", "PARTIAL", "NO_EVIDENCE", "CONTRADICTED"})
REQUIRED_CLAIMS = (
    "settlement_station",
    "geography",
    "elevation_m",
    "terrain_exposure",
    "timezone",
    "market_temperature_unit",
    "bucket_rules",
    "typical_heating",
    "peak_window",
    "weather_regimes",
    "source_quality_and_lag",
    "historical_reversals",
    "historical_reached_next",
    "station_to_market_lag",
)
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "read_only": True,
    "context_only": True,
    "decision_influence": False,
    "bucket_selection_influence": False,
    "gate_influence": False,
    "sizing_influence": False,
    "cohort_influence": False,
    "pnl_influence": False,
    "monetary_permission": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def digest(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def evidence_claim(
    value: Any,
    grade: str,
    provenance: list[Mapping[str, Any]] | None = None,
    rationale: str = "",
) -> dict[str, Any]:
    normalized_grade = str(grade or "NO_EVIDENCE").upper()
    if normalized_grade not in EVIDENCE_GRADES:
        raise ValueError(f"unsupported City Passport evidence grade: {grade}")
    return {
        "value": deepcopy(value),
        "evidence_grade": normalized_grade,
        "provenance": [dict(row) for row in (provenance or [])],
        "rationale": str(rationale or ""),
    }


def validate_passport(passport: Mapping[str, Any]) -> None:
    if passport.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("City Passport v2 schema mismatch")
    station = str(passport.get("station_icao") or "").strip().upper()
    if not station:
        raise ValueError("City Passport v2 station identity missing")
    claims = passport.get("claims")
    if not isinstance(claims, Mapping):
        raise ValueError("City Passport v2 claims missing")
    if set(claims) != set(REQUIRED_CLAIMS):
        raise ValueError("City Passport v2 required claim coverage mismatch")
    for name in REQUIRED_CLAIMS:
        claim = claims[name]
        if not isinstance(claim, Mapping):
            raise ValueError(f"City Passport v2 claim is not an object: {name}")
        if str(claim.get("evidence_grade") or "") not in EVIDENCE_GRADES:
            raise ValueError(f"City Passport v2 claim grade invalid: {name}")
        if not isinstance(claim.get("provenance"), list):
            raise ValueError(f"City Passport v2 claim provenance invalid: {name}")
    if passport.get("safety") != SAFETY:
        raise ValueError("City Passport v2 safety mismatch")


def no_evidence_passport(station: str, *, reason: str) -> dict[str, Any]:
    station = str(station or "").strip().upper() or "UNKNOWN"
    claims = {
        name: evidence_claim(
            None,
            "NO_EVIDENCE",
            [],
            f"{reason}; no value was inferred",
        )
        for name in REQUIRED_CLAIMS
    }
    result = {
        "schema_version": SCHEMA_VERSION,
        "station_icao": station,
        "city": None,
        "claims": claims,
        "claim_counts": {"PROVEN": 0, "PARTIAL": 0, "NO_EVIDENCE": len(claims), "CONTRADICTED": 0},
        "safety": dict(SAFETY),
    }
    result["passport_sha256"] = digest(result)
    return result


def passport_index(report: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    if report.get("schema_version") != REPORT_SCHEMA_VERSION:
        return {}
    index: dict[str, Mapping[str, Any]] = {}
    for row in report.get("passports") or []:
        if not isinstance(row, Mapping):
            continue
        try:
            validate_passport(row)
        except ValueError:
            continue
        station = str(row.get("station_icao") or "").upper()
        if station and station not in index:
            index[station] = row
    return index


def causal_context(
    report: Mapping[str, Any],
    *,
    station: str,
    captured_at: datetime,
) -> dict[str, Any]:
    station = str(station or "").strip().upper()
    passport = passport_index(report).get(station)
    if passport is None:
        passport = no_evidence_passport(
            station, reason="passport_missing_from_causal_input",
        )
        status = "NO_EVIDENCE"
    else:
        passport = deepcopy(dict(passport))
        status = "RECORDED"
    return {
        "schema_version": "city_passport_v2_causal_context_v1",
        "status": status,
        "station_icao": station,
        "captured_at_utc": captured_at.isoformat(),
        "passport": passport,
        "passport_sha256": passport.get("passport_sha256"),
        "safety": dict(SAFETY),
    }


__all__ = [
    "EVIDENCE_GRADES",
    "REPORT_SCHEMA_VERSION",
    "REQUIRED_CLAIMS",
    "SAFETY",
    "SCHEMA_VERSION",
    "causal_context",
    "digest",
    "evidence_claim",
    "no_evidence_passport",
    "passport_index",
    "validate_passport",
]
