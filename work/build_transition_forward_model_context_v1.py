#!/usr/bin/env python3
"""Build forward-only prior-day context candidates from exact source requests.

The artifact produced here is deliberately not consumed by Transition V2.
It proves which previously cold-start stations have enough causally recorded,
officially closed station-days for a later, separately reviewed model-context
activation.  No historical requests are reconstructed and no profile is made
eligible before its official closeout was known.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "transition_forward_model_context_v1"
PROFILE_SCHEMA_VERSION = "transition_forward_daily_profile_v1"
REQUEST_SCHEMA_VERSION = "station_max_jump_atomic_request_v1"
DEFAULT_BOUNDARY_ID = "TRANSITION_FORWARD_MODEL_CONTEXT_V1_20260828T133000Z"
DEFAULT_BOUNDARY_UTC = "2026-08-28T13:30:00Z"
DEFAULT_STATIONS = ("HKO", "ZSJN", "UUWW", "LTFM", "MPMG", "ZHCC")
SUPPORTED_PROVIDERS = {"HKO", "NOAA_WRH", "WU"}
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "economic_eligible": False,
    "model_activation_allowed": False,
    "historical_backfill_allowed": False,
    "live_changed": False,
    "orders_sent": False,
    "risk_changed": False,
    "telegram_sent": False,
}


def _time(value: Any) -> datetime | None:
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
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    try:
        source = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    with source:
        return tuple(
            row for line in source if line.strip()
            for row in [_decode(line)] if row is not None
        )


def _decode(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def _request_identity(request: dict[str, Any]) -> str | None:
    identity = request.get("transition_event_identity")
    if isinstance(identity, dict):
        value = identity.get("transition_event_id") or request.get("transition_event_id")
    else:
        value = request.get("transition_event_id") or request.get("request_id")
    return str(value) if value else None


def request_is_eligible(
    request: dict[str, Any], *, boundary: datetime, stations: set[str],
) -> bool:
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    captured = _time(request.get("captured_at_utc"))
    observed = _time(request.get("observed_at_utc"))
    first_seen = _time(request.get("source_first_seen_at_utc"))
    authority = request.get("event_source_authority")
    authority = authority if isinstance(authority, dict) else {}
    contract_hash = str(request.get("event_source_contract_hash") or "")
    return bool(
        request.get("schema_version") == REQUEST_SCHEMA_VERSION
        and station in stations
        and len(local_date) == 10
        and captured is not None and captured >= boundary
        and observed is not None and first_seen is not None
        and observed <= first_seen <= captured
        and _request_identity(request)
        and _number(request.get("new_max_native")) is not None
        and _number(request.get("target_temperature")) is not None
        and authority.get("status") == "PROVEN"
        and str(authority.get("provider") or "").upper() in SUPPORTED_PROVIDERS
        and str(authority.get("station") or "").upper() == station
        and str(authority.get("local_date") or "") == local_date
        and str(authority.get("market_unit") or "").upper() == "C"
        and len(contract_hash) == 64
        and contract_hash == str(authority.get("contract_hash") or "")
    )


def closeout_for(
    closeouts: dict[str, Any], station: str, local_date: str,
) -> dict[str, Any] | None:
    passports = closeouts.get("passports")
    passports = passports if isinstance(passports, dict) else {}
    row = passports.get(f"{station}|{local_date}")
    if not isinstance(row, dict):
        return None
    known = _time(row.get("collected_at_utc"))
    maximum = _number(row.get("official_daily_max_market_unit"))
    if not (
        row.get("settlement_source_identity_status") == "PROVEN"
        and str(row.get("market_date") or "") == local_date
        and str(row.get("market_temperature_unit") or "").upper() == "C"
        and row.get("date_aligned") is True
        and known is not None and maximum is not None
    ):
        return None
    return row


def _has_reversal(requests: list[dict[str, Any]]) -> bool:
    observations: dict[str, float] = {}
    for request in requests:
        for item in request.get("causal_temperature_sequence") or []:
            if not isinstance(item, dict):
                continue
            observed = _time(item.get("observed_at_utc"))
            value = _number(item.get("temp_native"))
            if observed is not None and value is not None:
                observations[observed.isoformat()] = value
    values = [observations[key] for key in sorted(observations)]
    for peak_index in range(len(values) - 2):
        for low_index in range(peak_index + 1, len(values) - 1):
            if values[peak_index] - values[low_index] >= 1.0 and (
                max(values[low_index + 1:]) >= values[peak_index]
            ):
                return True
    return False


def build(
    requests: Iterable[dict[str, Any]], closeouts: dict[str, Any], *,
    boundary_id: str = DEFAULT_BOUNDARY_ID,
    boundary_utc: str = DEFAULT_BOUNDARY_UTC,
    stations: Iterable[str] = DEFAULT_STATIONS,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    boundary = _time(boundary_utc)
    if boundary is None:
        raise ValueError("FORWARD_MODEL_CONTEXT_BOUNDARY_INVALID")
    station_set = {str(value).upper() for value in stations}
    grouped: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    rejected = 0
    for request in requests:
        if not request_is_eligible(request, boundary=boundary, stations=station_set):
            rejected += 1
            continue
        identity = _request_identity(request)
        assert identity is not None
        key = (str(request["station"]).upper(), str(request["local_date"]))
        grouped[key].setdefault(identity, request)

    profiles: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for (station, local_date), unique in sorted(grouped.items()):
        rows = list(unique.values())
        closeout = closeout_for(closeouts, station, local_date)
        if closeout is None:
            pending.append({
                "station": station, "local_date": local_date,
                "transition_count": len(rows), "reason": "OFFICIAL_CLOSEOUT_NOT_PROVEN",
            })
            continue
        known = _time(closeout.get("collected_at_utc"))
        clocks = sorted(
            value for value in (_time(row.get("observed_at_utc")) for row in rows)
            if value is not None
        )
        if known is None or not clocks or known <= max(clocks):
            pending.append({
                "station": station, "local_date": local_date,
                "transition_count": len(rows), "reason": "CLOSEOUT_CLOCK_NOT_CAUSAL",
            })
            continue
        gaps = [
            (later - earlier).total_seconds() / 60.0
            for earlier, later in zip(clocks, clocks[1:])
        ]
        official_max = float(closeout["official_daily_max_market_unit"])
        profile = {
            "schema_version": PROFILE_SCHEMA_VERSION,
            "station": station,
            "market_date": local_date,
            "known_at_utc": known.isoformat(),
            "transition_count": len(rows),
            "plateau_terminal_count": sum(
                float(row["target_temperature"]) > official_max for row in rows
            ),
            "reheat_after_120m": any(value >= 120.0 for value in gaps),
            "maximum_reached_gap_minutes": max(gaps) if gaps else None,
            "reversal_observed": _has_reversal(rows),
            "official_daily_max_market_unit": official_max,
            "official_closeout_passport_sha256": closeout.get("passport_sha256"),
            "transition_event_ids": sorted(unique),
            "profile_sha256": None,
        }
        profile["profile_sha256"] = _sha256({
            key: value for key, value in profile.items() if key != "profile_sha256"
        })
        profiles.append(profile)

    covered = {row["station"] for row in profiles}
    now = generated_at_utc or datetime.now(timezone.utc).isoformat()
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": now,
        "boundary_id": boundary_id,
        "boundary_utc": boundary.astimezone(timezone.utc).isoformat(),
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "stations": sorted(station_set),
        "profiles": profiles,
        "pending_station_days": pending,
        "summary": {
            "stations_targeted": len(station_set),
            "stations_with_proven_prior_day_profile": len(covered),
            "station_days_proven": len(profiles),
            "station_days_pending_closeout": len(pending),
            "requests_rejected_as_preboundary_or_incomplete": rejected,
            "model_activation_mutations": 0,
        },
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--boundary-id", default=DEFAULT_BOUNDARY_ID)
    parser.add_argument("--boundary-utc", default=DEFAULT_BOUNDARY_UTC)
    parser.add_argument("--station", action="append", dest="stations")
    args = parser.parse_args()
    artifact = build(
        read_jsonl(args.requests), read_json(args.official_closeouts),
        boundary_id=args.boundary_id, boundary_utc=args.boundary_utc,
        stations=args.stations or DEFAULT_STATIONS,
    )
    atomic_json(args.output, artifact)
    print(json.dumps({"status": artifact["status"], **artifact["summary"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
