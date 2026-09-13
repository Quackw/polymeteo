"""Fail-closed runtime authority for one exact Polymarket weather event.

The settlement-source audit is the canonical runtime answer to a question
which cannot be encoded safely in a station-only constant: which provider,
station, unit and local day the *current event* declares.  Consumers must use
the exact station/day row and may never promote the configured legacy source
when the event contract is missing or ambiguous.
"""

from __future__ import annotations

from typing import Any, Mapping


NOAA_WRH = "NOAA_WRH"
PROVEN = "PROVEN"


def _rows(payload: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping):
        return []
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, Mapping)]


def exact_event_source_authority(
    payload: Mapping[str, Any] | None,
    *,
    station: Any,
    local_date: Any,
) -> tuple[dict[str, Any] | None, str]:
    """Return a proven exact event authority or a stable fail-closed reason."""

    station_code = str(station or "").strip().upper()
    date = str(local_date or "").strip()
    if not station_code or not date:
        return None, "event_source_identity_incomplete"
    if not isinstance(payload, Mapping):
        return None, "event_source_contract_unavailable"
    if payload.get("schema_version") != 1:
        return None, "event_source_contract_schema_mismatch"
    if payload.get("publication_status") != "PUBLISHED":
        return None, "event_source_contract_not_published"

    matches = [
        row
        for row in _rows(payload)
        if str(row.get("icao") or "").strip().upper() == station_code
        and str(row.get("local_date") or "").strip() == date
    ]
    if len(matches) != 1:
        return None, (
            "event_source_contract_missing"
            if not matches
            else "event_source_contract_duplicate"
        )
    row = matches[0]
    provider = str(row.get("polymarket_resolution_family") or "").upper()
    unit = str(row.get("market_unit") or "").upper()
    contract_hash = str(row.get("contract_hash") or "")
    event_slug = str(row.get("event_slug") or "")
    station_identities = {
        str(row.get(key) or "").strip().upper()
        for key in ("icao", "declared_station_code", "polymarket_station_hint")
    }
    reasons: list[str] = []
    if row.get("event_found") is not True:
        reasons.append("event_not_found")
    if row.get("settlement_identity_ready") is not True:
        reasons.append("settlement_identity_not_ready")
    if str(row.get("settlement_identity_status") or "").upper() != "MATCH":
        reasons.append("settlement_identity_not_match")
    if str(row.get("source_match_status") or "").lower() != "match":
        reasons.append("source_identity_not_match")
    if station_identities != {station_code}:
        reasons.append("event_station_identity_mismatch")
    if provider not in {"NOAA_WRH", "WU", "HKO"}:
        reasons.append("event_provider_invalid")
    if unit not in {"C", "F"}:
        reasons.append("event_market_unit_invalid")
    if not contract_hash or not event_slug:
        reasons.append("event_contract_identity_incomplete")
    if reasons:
        return None, reasons[0]

    return {
        "status": PROVEN,
        "provider": provider,
        "station": station_code,
        "local_date": date,
        "market_unit": unit,
        "event_slug": event_slug,
        "event_url": row.get("event_url"),
        "contract_hash": contract_hash,
        "contract_fetched_at_utc": row.get("contract_fetched_at_utc"),
        "resolution_source_url": row.get("resolution_source_url"),
        "resolution_table_or_field": row.get("resolution_table_or_field"),
        "source_precision": row.get("source_precision"),
        "rule_excerpt": row.get("rule_excerpt"),
        "station_timezone": (
            row.get("configured_timezone")
            if str(row.get("timezone_status") or "").lower() == "match"
            else None
        ),
        "bucket_rule": row.get("passport_bucket_rule"),
        "event_active": row.get("event_active") is True,
        "event_closed": row.get("event_closed") is True,
        "decision_influence": False,
    }, "event_source_authority_proven"


def proven_event_station_dates(
    payload: Mapping[str, Any] | None,
    *,
    provider: str,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Enumerate only exact, independently revalidated event authorities."""

    wanted = str(provider or "").upper()
    authorities: dict[tuple[str, str], dict[str, Any]] = {}
    for row in _rows(payload):
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        authority, _ = exact_event_source_authority(
            payload, station=station, local_date=local_date,
        )
        if authority is not None and authority["provider"] == wanted:
            authorities[(station, local_date)] = authority
    return authorities


def declared_event_station_dates(
    payload: Mapping[str, Any] | None,
    *,
    provider: str,
) -> set[tuple[str, str]]:
    """Expose the raw declared universe so failed proof remains observable."""

    wanted = str(provider or "").upper()
    return {
        (
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
        )
        for row in _rows(payload)
        if str(row.get("polymarket_resolution_family") or "").upper() == wanted
        and str(row.get("icao") or "").strip()
        and str(row.get("local_date") or "").strip()
    }


def runtime_source_passport(authority: Mapping[str, Any]) -> dict[str, Any]:
    """Project the exact event authority into the immutable request receipt."""

    station = str(authority.get("station") or "").upper()
    return {
        "market_station": station,
        "settlement_station": station,
        "physical_pass_station": station,
        "nearby_aviation_references": [],
        "strict_source_identity": True,
        "live_temperature_station": station,
        "settlement_source": (
            f"NOAA WRH timeseries Temp / {station}"
            if authority.get("provider") == NOAA_WRH
            else str(authority.get("provider") or "")
        ),
        "bucket_rule": authority.get("bucket_rule"),
        "source_reporting_rule": authority.get("source_precision"),
        "market_bucket_rule": "nearest_integer",
        "event_source_authority": dict(authority),
    }
