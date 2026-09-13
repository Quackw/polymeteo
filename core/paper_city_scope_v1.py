"""Operator admission policy. Never use this to filter observations or closeouts.

The policy applies at the time a NEW paper exposure is considered, including
replacement entries and previously unfilled intents. Historical station scope,
model identity, and existing-position accounting are separate contracts.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

POLICY_PATH = Path(__file__).resolve().parents[1] / "config/paper_city_scope_v1.json"


def load_policy(path: Path = POLICY_PATH) -> dict[str, Any]:
    raw = path.read_bytes()
    if len(raw) > 16384:
        raise ValueError("paper_city_scope_policy_too_large")
    policy = json.loads(raw)
    if (policy.get("schema_version") != "paper_city_scope_v1"
            or policy.get("default_new_entries_allowed") is not False
            or policy.get("existing_positions_preserved") is not True
            or policy.get("background_weather_preserved") is not True
            or policy.get("live_orders_allowed") is not False
            or policy.get("archive_deletion_allowed") is not False):
        raise ValueError("paper_city_scope_invalid_contract")
    stations = policy.get("active_stations")
    if (not isinstance(stations, list) or not stations
            or any(not isinstance(s, str) or s != s.upper() or not s.isalnum() for s in stations)
            or len(stations) != len(set(stations))
            or set(stations) & {"ZSJN", "ZHCC"}):
        raise ValueError("paper_city_scope_invalid_stations")
    return {**policy, "policy_sha256": hashlib.sha256(raw).hexdigest()}


def station_of(value: Any) -> str:
    if isinstance(value, str):
        return value.strip().upper()
    if not isinstance(value, Mapping):
        return ""
    # Do not infer stations from city names, nearest airports or token strings.
    present = [value.get(k) for k in ("station", "icao", "settlement_station") if value.get(k)]
    values = {v.strip().upper() for v in present if isinstance(v, str)}
    return next(iter(values)) if len(values) == 1 and len(present) == sum(isinstance(v, str) for v in present) else ""


def new_entry_allowed(value: Any, policy: Mapping[str, Any] | None = None) -> bool:
    try:
        policy = load_policy() if policy is None else policy
        return bool(station_of(value)) and station_of(value) in policy["active_stations"]
    except (OSError, ValueError, KeyError, TypeError):
        # A broken operator policy must block new exposure, not stop closeouts.
        return False


def project_passport(passport: Mapping[str, Any], policy: Mapping[str, Any], source_sha256: str) -> dict[str, Any]:
    events = passport.get("events")
    if not isinstance(events, list):
        raise ValueError("paper_city_scope_passport_events_missing")
    retained = [event for event in events if new_entry_allowed(event, policy)]
    return {**passport, "events": retained, "paper_city_scope": {
        "revision": policy["revision"], "policy_sha256": policy["policy_sha256"],
        "parent_passport_sha256": source_sha256, "purpose": "new_paper_entries_only",
        "retained_events": len(retained), "excluded_events": len(events)-len(retained),
        "existing_position_source": "original_unfiltered_passport",
    }}
