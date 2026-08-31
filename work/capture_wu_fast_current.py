#!/usr/bin/env python3
"""Capture fast WU observations for the hottest open paper markets."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_reached_advance_v1 import build_reached_advance
from work.wu_registry import WU_META, settlement_observation_url


OUT = ROOT / "outputs"
DEFAULT_SETTLEMENT_SOURCE_AUDIT = (
    ROOT / "reports" / "analysis" / "polymarket_settlement_source_audit.json"
)
MAX_HOT_STATIONS = 8
MARKET_FIELDS = (
    "city", "market_date", "market_timing_status", "distance_to_next_bucket",
    "remaining_gain_market", "event_url", "market_unit", "current_bucket",
    "next_bucket", "current_yes_price", "current_no_price", "next_yes_price",
    "next_no_price", "paired_cost", "quote_timestamp_utc", "score",
)


def active_source_rows(path: Path) -> list[dict[str, Any]]:
    """Load compact active station/day coverage without reading the full book."""

    payload = read_json(path)
    targets = payload.get("targets") if isinstance(payload, dict) else None
    if not isinstance(targets, list):
        return []
    return [
        row for row in targets
        if isinstance(row, dict)
        and str(row.get("station") or "").upper() in WU_META
    ]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def collector_sha256() -> str:
    return hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()


def fnum(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def read_csv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8", errors="replace", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _clean_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlsplit(text)
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            parsed.query,
            "",
        )
    )


def event_source_authority(
    payload: dict[str, Any],
    *,
    station: str,
    local_date: str,
    event_url: Any,
) -> dict[str, Any]:
    """Prove that WU is the exact event's settlement provider.

    The fast endpoint is always Weather Underground.  A matching ICAO alone
    is insufficient: the exact station-day event contract must independently
    prove that the market also settles from WU.  Missing, duplicate, stale-day
    or other-provider rows fail closed while the raw weather observation stays
    available for diagnostics.
    """

    expected_url = _clean_url(event_url)
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    exact = [
        row for row in rows
        if isinstance(row, dict)
        and str(row.get("icao") or "").strip().upper() == station
        and str(row.get("local_date") or "").strip() == local_date
        and (
            not expected_url
            or _clean_url(row.get("event_url")) == expected_url
        )
    ]
    base = {
        "schema_version": "wu_fast_event_source_authority_v1",
        "station": station,
        "local_date": local_date,
        "event_url": expected_url or None,
        "operational_provider": "WU",
        "contract_hash": None,
        "contract_fetched_at_utc": None,
        "settlement_provider": None,
        "status": "SETTLEMENT_IDENTITY_MISSING",
        "reason": "exact_event_contract_missing",
        "decision_influence": False,
    }
    if len(exact) != 1:
        if len(exact) > 1:
            base.update({
                "status": "OFFICIAL_SOURCE_CONTRADICTION",
                "reason": "duplicate_exact_event_contracts",
            })
        return base

    row = exact[0]
    provider = str(row.get("polymarket_resolution_family") or "").strip().upper()
    base.update({
        "settlement_provider": provider or None,
        "contract_hash": row.get("contract_hash"),
        "contract_fetched_at_utc": row.get("contract_fetched_at_utc"),
        "declared_station_code": str(
            row.get("declared_station_code") or ""
        ).strip().upper() or None,
        "resolution_source_url": row.get("resolution_source_url"),
        "source_match_status": row.get("source_match_status"),
        "settlement_identity_status": row.get("settlement_identity_status"),
        "settlement_identity_ready": row.get("settlement_identity_ready"),
    })
    if row.get("event_found") is not True:
        base["reason"] = "exact_event_not_found"
    elif provider != "WU":
        base.update({
            "status": "SOURCE_IDENTITY_CONFLICT",
            "reason": (
                f"operational_wu_vs_settlement_"
                f"{(provider or 'unknown').lower()}"
            ),
        })
    elif row.get("settlement_identity_ready") is not True:
        base["reason"] = "event_settlement_identity_unproven"
    elif row.get("source_match_status") != "match":
        base.update({
            "status": "SOURCE_IDENTITY_CONFLICT",
            "reason": "event_source_contract_not_config_aligned",
        })
    elif not str(row.get("contract_hash") or "").strip():
        base["reason"] = "event_contract_hash_missing"
    elif str(row.get("declared_station_code") or "").strip().upper() != station:
        base.update({
            "status": "SOURCE_IDENTITY_CONFLICT",
            "reason": "event_declared_station_mismatch",
        })
    else:
        base.update({
            "status": "PROVEN",
            "reason": "exact_event_wu_provider_station_date",
        })
    return base


def apply_event_source_authority(
    row: dict[str, Any], authority: dict[str, Any],
) -> dict[str, Any]:
    """Combine event-provider proof with any stricter endpoint identity."""

    updated = dict(row)
    endpoint_status = str(
        row.get("causal_reached_source_identity_status") or "NOT_REQUIRED"
    )
    endpoint_reason = row.get("causal_reached_source_identity_reason")
    event_status = str(authority.get("status") or "SETTLEMENT_IDENTITY_MISSING")
    if endpoint_status in {"SOURCE_IDENTITY_CONFLICT", "SOURCE_IDENTITY_MISSING"}:
        combined_status = endpoint_status
        combined_reason = endpoint_reason
    elif event_status != "PROVEN":
        combined_status = event_status
        combined_reason = authority.get("reason")
    else:
        combined_status = "PROVEN"
        combined_reason = "event_provider_station_date_proven"
    updated.update({
        "operational_observation_identity_status": endpoint_status,
        "operational_observation_identity_reason": endpoint_reason,
        "event_source_contract": authority,
        "event_source_contract_status": event_status,
        "event_source_contract_reason": authority.get("reason"),
        "event_source_contract_hash": authority.get("contract_hash"),
        "causal_reached_source_identity_required": True,
        "causal_reached_source_identity_status": combined_status,
        "causal_reached_source_identity_reason": combined_reason,
    })
    return updated


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def station_max_jump_request(
    row: dict[str, Any],
    *,
    previous_max_native: float | None,
) -> dict[str, Any] | None:
    """Create a paper-only request for a same-station atomic book capture.

    The fast source is only a trigger.  It never authorizes a strategy or a
    position; the downstream capture must independently rebuild the exact
    station/date weather passport and all market books.
    """

    station = str(row.get("station") or "").upper()
    local_date = str(row.get("observed_local_date") or "")
    market_date = str(row.get("market_date") or "")
    new_max = fnum(row.get("local_day_max_native"))
    observed_at = str(row.get("observed_at_utc") or "")
    captured_at = str(row.get("captured_at_utc") or "")
    identity_required = row.get("causal_reached_source_identity_required") is True
    identity_status = str(row.get("causal_reached_source_identity_status") or "")
    event_contract_status = str(row.get("event_source_contract_status") or "")
    if (
        station not in WU_META
        or not local_date
        or market_date != local_date
        or previous_max_native is None
        or new_max is None
        or new_max <= previous_max_native
        or not observed_at
        or not captured_at
        or not identity_required
        or identity_status != "PROVEN"
        or event_contract_status != "PROVEN"
    ):
        return None
    source_event_id = str(row.get("obs_id") or "")
    if not source_event_id:
        source_event_id = hashlib.sha256(json.dumps({
            "station": station,
            "local_date": local_date,
            "observed_at_utc": observed_at,
            "reached_temperature": new_max,
            "trigger_source": "wu_fast_current",
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    transition_identity = {
        "station": station,
        "local_date": local_date,
        "reached_temperature": new_max,
        "target_temperature": new_max + 1.0,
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
        "previous_max_native": previous_max_native,
        "new_max_native": new_max,
        "observed_at_utc": observed_at,
        "captured_at_utc": captured_at,
    }
    request_id = transition_event_id
    reached_advance = build_reached_advance(
        station=station,
        local_date=local_date,
        previous_reached=previous_max_native,
        new_reached=new_max,
        native_unit=row.get("native_unit"),
        observation_time_utc=observed_at,
        source="wu_fast_current",
    )
    return {
        "schema_version": "station_max_jump_atomic_request_v1",
        "request_id": request_id,
        **identity,
        "transition_identity_schema_version": "transition_event_identity_v1",
        "transition_event_id": transition_event_id,
        "source_event_id": source_event_id,
        "reached_temperature": new_max,
        "target_temperature": new_max + 1.0,
        "city": row.get("city"),
        "event_url": row.get("event_url"),
        "native_unit": row.get("native_unit"),
        "market_unit": row.get("market_unit"),
        "station_timezone": (WU_META.get(station) or {}).get("timezone"),
        "jump_native": round(new_max - previous_max_native, 6),
        "trigger_source": "wu_fast_current",
        "trigger_source_role": "observation_only",
        "reason": (
            reached_advance.get("reason_code")
            if reached_advance else "station_day_max_advanced"
        ),
        "reached_advance": reached_advance,
        "causal_reached_source_identity_required": identity_required,
        "causal_reached_source_identity_status": identity_status or "NOT_REQUIRED",
        "causal_reached_source_identity_reason": row.get(
            "causal_reached_source_identity_reason"
        ),
        "event_source_contract_status": event_contract_status,
        "event_source_contract_reason": row.get("event_source_contract_reason"),
        "event_source_contract_hash": row.get("event_source_contract_hash"),
        "settlement_provider": (
            row.get("event_source_contract") or {}
        ).get("settlement_provider") if isinstance(
            row.get("event_source_contract"), dict
        ) else None,
        "expected_observation_id": row.get("expected_observation_id"),
        "observed_observation_id": row.get("obs_id"),
        "decision_influence": False,
        "paper_only": True,
        "shadow_only": True,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }


def load_api_key() -> str:
    value = os.getenv("WU_HISTORY_API_KEY") or os.getenv("WU_API_KEY")
    if value:
        return value.strip()
    for candidate in (Path("/opt/polymeteo_executor"), Path("/Users/mac/Projects/polymeteo")):
        if candidate.exists() and str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
    try:
        from project_config import WU_HISTORY_API_KEY  # type: ignore
    except (ImportError, AttributeError):
        return ""
    return str(WU_HISTORY_API_KEY or "").strip()


def hot_score(row: dict[str, Any]) -> float:
    score = 0.0
    timing = str(row.get("market_timing_status") or "")
    if timing == "open_window":
        score += 5
    elif timing == "near_market_end":
        score += 2
    distance = fnum(row.get("distance_to_next_bucket"))
    if distance is not None and distance <= 1:
        score += 3
    remaining = fnum(row.get("remaining_gain_market"))
    if remaining is not None and 0 < remaining <= 2.5:
        score += 2
    age = fnum(row.get("quote_age_minutes"))
    if age is not None and age <= 5:
        score += 1
    return score


def select_hot_stations(
    rows: list[dict[str, Any]], limit: int = MAX_HOT_STATIONS, cycle_slot: int = 0
) -> list[dict[str, Any]]:
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        station = str(row.get("station") or "")
        if station not in WU_META or str(row.get("market_timing_status") or "") == "after_market_window":
            continue
        candidate = {
            "station": station,
            "city": row.get("city"),
            "market_date": row.get("date"),
            "market_timing_status": row.get("market_timing_status"),
            "distance_to_next_bucket": fnum(row.get("distance_to_next_bucket")),
            "remaining_gain_market": fnum(row.get("remaining_gain_market")),
            "event_url": row.get("event_url"),
            "market_unit": row.get("market_unit"),
            "current_bucket": row.get("current_bucket"),
            "next_bucket": row.get("next_bucket"),
            "current_yes_price": fnum(row.get("current_yes_price")),
            "current_no_price": fnum(row.get("current_no_price")),
            "next_yes_price": fnum(row.get("next_yes_price")),
            "next_no_price": fnum(row.get("next_no_price")),
            "paired_cost": fnum(row.get("paired_cost")),
            "quote_timestamp_utc": row.get("quote_timestamp_utc"),
            "score": hot_score(row),
        }
        if station not in best or candidate["score"] > best[station]["score"]:
            best[station] = candidate
    ranked = sorted(best.values(), key=lambda item: (-item["score"], item["station"]))
    limit = max(0, limit)
    if len(ranked) <= limit or limit <= 1:
        return ranked[:limit]
    pinned_count = max(1, limit // 2)
    pinned = ranked[:pinned_count]
    rotating = ranked[pinned_count:]
    rotating_count = limit - pinned_count
    offset = (max(0, cycle_slot) * rotating_count) % len(rotating)
    selected = [rotating[(offset + index) % len(rotating)] for index in range(rotating_count)]
    return pinned + selected


def aligned_market_candidate(
    rows: list[dict[str, Any]], station: str, observed_local_date: str
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Return only a market for the same station day as the observation.

    A stale market may still make a station interesting enough to observe, but
    it must never be attached to a fresh weather row from another local day.
    The rejected reference is retained as diagnostics instead of disappearing.
    """
    station_rows = [row for row in rows if str(row.get("station") or "") == station]
    exact = [
        row for row in station_rows
        if str(row.get("date") or "") == observed_local_date
    ]
    selected = select_hot_stations(exact, limit=1)
    if selected:
        return selected[0], None
    rejected = select_hot_stations(station_rows, limit=1)
    reference = rejected[0] if rejected else None
    return {
        "station": station,
        "market_date": None,
        "market_timing_status": "no_aligned_market",
        "event_url": None,
        "market_unit": None,
        "score": 0.0,
    }, reference


def retain_same_day_stations(
    selected: list[dict[str, Any]], stations: dict[str, dict[str, Any]],
    date: str, limit: int,
) -> list[dict[str, Any]]:
    """Keep admitted stations observed through their local day.

    Market timing controls market linkage, not whether already-admitted
    weather observations continue.  This keeps the running maximum monotonic
    through a late or repeated heating peak without increasing the request
    ceiling.
    """
    retained = [
        {key: row.get(key) for key in ("station", *MARKET_FIELDS)}
        for row in stations.values()
        if isinstance(row, dict)
        and row.get("station") in WU_META
        and str(row.get("observed_local_date") or "") == date
    ]
    # The freshly selected rows must come first.  Putting retained rows first
    # pins the first ``limit`` stations for the whole day and silently defeats
    # the rotating half of ``select_hot_stations``.  Previous station-day
    # maxima remain in state even when a station is not fetched this minute,
    # so selected-first preserves monotonic evidence while allowing the full
    # active set to receive bounded, rotating refreshes.
    by_station: dict[str, dict[str, Any]] = {}
    for row in [*selected, *retained]:
        station = str(row.get("station") or "")
        if station and station not in by_station:
            by_station[station] = row
    return list(by_station.values())[:max(0, limit)]


def current_url(station: str, api_key: str) -> str:
    meta = WU_META[station]
    return (
        settlement_observation_url(meta, "current")
        +
        f"?apiKey={api_key}&units={meta['units']}&language=en-US"
    )


def fetch_current(station: str, api_key: str, timeout: int = 10) -> tuple[dict[str, Any], str]:
    if not api_key:
        return {}, "api_key_missing"
    request = urllib.request.Request(
        current_url(station, api_key),
        headers={"User-Agent": "PolymeteoWUFastObserver/1.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        return {}, f"http_{exc.code}"
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return {}, "network_or_json_error"
    return (payload, "ok") if isinstance(payload, dict) else ({}, "invalid_payload")


def parse_current(station: str, payload: dict[str, Any], captured: datetime) -> dict[str, Any] | None:
    observation = payload.get("observation")
    if not isinstance(observation, dict):
        return None
    meta = WU_META[station]
    native_name = "imperial" if meta["units"] == "e" else "metric"
    native = observation.get(native_name)
    metric = observation.get("metric")
    imperial = observation.get("imperial")
    if not isinstance(native, dict):
        return None
    native_temp = fnum(native.get("temp"))
    obs_epoch = fnum(observation.get("obs_time"))
    if native_temp is None or obs_epoch is None:
        return None
    obs_dt = datetime.fromtimestamp(obs_epoch, timezone.utc)
    local_dt = obs_dt.astimezone(ZoneInfo(meta["timezone"]))
    temp_c = fnum(metric.get("temp")) if isinstance(metric, dict) else None
    temp_f = fnum(imperial.get("temp")) if isinstance(imperial, dict) else None
    if temp_c is None and meta["units"] == "e":
        temp_c = (native_temp - 32.0) * 5.0 / 9.0
    if temp_f is None and meta["units"] == "m":
        temp_f = native_temp * 9.0 / 5.0 + 32.0
    observation_id = str(
        observation.get("obs_id") or observation.get("key") or ""
    ).strip()
    observation_name = str(observation.get("obs_name") or "").strip()
    block_reason = str(meta.get("causal_reached_block_reason") or "").strip()
    expected_id = str(meta.get("settlement_expected_observation_id") or "").strip()
    identity_required = bool(block_reason or expected_id)
    if block_reason:
        identity_status = "SOURCE_IDENTITY_CONFLICT"
        identity_reason = block_reason
    elif expected_id and not observation_id:
        identity_status = "SOURCE_IDENTITY_MISSING"
        identity_reason = "settlement_observation_id_missing"
    elif expected_id and observation_id.upper() != expected_id.upper():
        identity_status = "SOURCE_IDENTITY_CONFLICT"
        identity_reason = "settlement_observation_id_mismatch"
    elif expected_id:
        identity_status = "PROVEN"
        identity_reason = "settlement_observation_id_exact"
    else:
        identity_status = "NOT_REQUIRED"
        identity_reason = "legacy_station_location_identity"
    return {
        "schema_version": "wu-fast-current-v1",
        "station": station,
        "location_id": meta["location_id"],
        "timezone": meta["timezone"],
        "native_unit": "F" if meta["units"] == "e" else "C",
        "temp_native": native_temp,
        "temp_c": round(temp_c, 3) if temp_c is not None else None,
        "temp_f": round(temp_f, 3) if temp_f is not None else None,
        "temp_max_24h_native": fnum(native.get("temp_max_24hour")),
        "obs_epoch": int(obs_epoch),
        "observed_at_utc": obs_dt.isoformat(),
        "observed_local_date": local_dt.date().isoformat(),
        "observed_local_time": local_dt.isoformat(),
        "captured_at_utc": captured.replace(microsecond=0).isoformat(),
        "received_at_utc": captured.replace(microsecond=0).isoformat(),
        "observation_age_sec": max(0, int((captured - obs_dt).total_seconds())),
        "obs_id": observation_id or None,
        "obs_name": observation_name or None,
        "expected_observation_id": expected_id or None,
        "causal_reached_source_identity_required": identity_required,
        "causal_reached_source_identity_status": identity_status,
        "causal_reached_source_identity_reason": identity_reason,
        "source": "weather.com/Wunderground current API",
        "paper_only": True,
        "telegram_enabled": False,
        "orders_enabled": False,
    }


def update_station_state(previous: dict[str, Any], observation: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    same_day = previous.get("observed_local_date") == observation["observed_local_date"]
    old_max = fnum(previous.get("local_day_max_native")) if same_day else None
    new_temp = float(observation["temp_native"])
    new_high = old_max is None or new_temp > old_max
    maximum = new_temp if new_high else old_max
    first_seen = observation["captured_at_utc"] if new_high else previous.get("local_day_max_first_seen_utc")
    merged = dict(observation)
    merged.update(
        {
            "local_day_max_native": maximum,
            "local_day_max_first_seen_utc": first_seen,
            "is_new_local_day_max": new_high,
        }
    )
    return merged, new_high


def merge_confirmed_daily_max(
    previous: dict[str, Any], observation: dict[str, Any], historical: dict[str, Any]
) -> tuple[dict[str, Any], bool]:
    """Merge fast and historical WU without backdating when we learned a value.

    The historical endpoint can expose a higher daily maximum than the current
    observer.  That value is valid evidence, but its first market-usable time is
    the capture that first observed it, not WU's retrospective observation time.
    """
    same_day = previous.get("observed_local_date") == observation.get("observed_local_date")
    previous_effective = fnum(previous.get("effective_local_day_max_native")) if same_day else None
    fast_max = fnum(observation.get("local_day_max_native"))
    historical_max = fnum(historical.get("wu_max"))
    candidates = [value for value in (fast_max, historical_max) if value is not None]
    effective = max(candidates) if candidates else None
    is_new = effective is not None and (previous_effective is None or effective > previous_effective)
    if historical_max is not None and (fast_max is None or historical_max > fast_max):
        source = "wu_history"
    elif fast_max is not None:
        source = "wu_fast_current"
    else:
        source = "missing"
    first_seen = (
        observation.get("captured_at_utc")
        if is_new
        else previous.get("effective_local_day_max_first_seen_utc")
    )
    if historical_max is None:
        confirmation_status = "provisional_history_missing"
    elif fast_max is not None and fast_max > historical_max:
        confirmation_status = "provisional_fast_ahead_of_history"
    else:
        confirmation_status = "confirmed_by_history"
    return {
        "effective_local_day_max_native": effective,
        "effective_local_day_max_first_seen_utc": first_seen,
        "effective_local_day_max_source": source,
        "effective_local_day_max_source_observed_at_utc": (
            historical.get("wu_first_max_utc") if source == "wu_history" else observation.get("observed_at_utc")
        ),
        "is_new_effective_local_day_max": is_new,
        "effective_local_day_max_confirmation_status": confirmation_status,
        "settlement_confirmed_local_day_max_native": historical_max,
        "settlement_confirmation_source": "wu_history" if historical_max is not None else None,
    }, is_new


def historical_map(date: str) -> dict[str, dict[str, Any]]:
    path = OUT / f"weather_peak_shift_wu_watch_{date}.csv"
    return {str(row.get("station") or ""): row for row in read_csv(path)}


def reconcile_history_for_state(
    stations: dict[str, dict[str, Any]], history: dict[str, dict[str, Any]], captured_at_utc: str
) -> list[dict[str, Any]]:
    """Apply newly learned historical maxima to every observed station.

    This does not call WU and does not backdate market knowledge. It only
    reconciles stations already present in the fast observer state.
    """
    journal_rows = []
    for station, previous in list(stations.items()):
        official = history.get(station) or {}
        official_date = official.get("local_date") or official.get("date")
        if not official or previous.get("observed_local_date") != official_date:
            continue
        observation = {**previous, "captured_at_utc": captured_at_utc}
        fields, is_new = merge_confirmed_daily_max(previous, observation, official)
        confirmation_changed = any(
            previous.get(key) != fields.get(key)
            for key in (
                "effective_local_day_max_confirmation_status",
                "settlement_confirmed_local_day_max_native",
                "settlement_confirmation_source",
            )
        )
        if not is_new and not confirmation_changed:
            continue
        updated = {**previous, **fields}
        updated["historical_wu_status"] = official.get("wu_status")
        updated["historical_wu_max_native"] = fnum(official.get("wu_max"))
        updated["historical_wu_first_max_utc"] = official.get("wu_first_max_utc")
        fast_max = fnum(updated.get("local_day_max_native"))
        historical_max = fnum(official.get("wu_max"))
        if historical_max is None:
            updated["historical_confirmation_status"] = "history_missing"
        elif fast_max is None or historical_max > fast_max:
            updated["historical_confirmation_status"] = "history_ahead_of_fast_observer"
        elif fast_max > historical_max:
            updated["historical_confirmation_status"] = "current_ahead_of_history"
        else:
            updated["historical_confirmation_status"] = "aligned"
        updated["current_minus_history_native"] = (
            round(fast_max - historical_max, 3)
            if fast_max is not None and historical_max is not None
            else None
        )
        stations[station] = updated
        journal_rows.append(updated)
    return journal_rows


def run(
    date: str,
    pult_path: Path,
    state_path: Path,
    limit: int,
    timeout: int,
    active_targets_path: Path | None = None,
    max_jump_request_journal: Path | None = None,
    settlement_source_audit_path: Path | None = None,
) -> dict[str, Any]:
    captured = now_utc()
    rows: list[dict[str, Any]] = read_csv(pult_path)
    coverage_path = active_targets_path or (
        OUT / "temperature_ladder_books" / "active_source_targets.json"
    )
    coverage_rows = active_source_rows(coverage_path)
    rows.extend(coverage_rows)
    source_audit_path = (
        settlement_source_audit_path or DEFAULT_SETTLEMENT_SOURCE_AUDIT
    )
    source_audit = read_json(source_audit_path)
    state = read_json(state_path)
    stations = state.get("stations") if isinstance(state.get("stations"), dict) else {}
    station_days = (
        state.get("station_days")
        if isinstance(state.get("station_days"), dict)
        else {}
    )
    selected = select_hot_stations(rows, limit, cycle_slot=int(captured.timestamp() // 60))
    hot = retain_same_day_stations(selected, stations, date, limit)
    api_key = load_api_key()
    history = historical_map(date)
    results = []
    max_jump_requests: list[dict[str, Any]] = []
    journal_rows = reconcile_history_for_state(
        stations, history, captured.replace(microsecond=0).isoformat()
    )
    # A confirmed history row can raise the same-day maximum. Carry that
    # repaired value into the day-keyed state before the next live fetch.
    for station, row in stations.items():
        state_date = str(row.get("observed_local_date") or "").strip()
        if state_date:
            station_days[f"{station}|{state_date}"] = dict(row)
    for candidate in hot:
        station = candidate["station"]
        payload, status = fetch_current(station, api_key, timeout=timeout)
        parsed = parse_current(station, payload, now_utc()) if status == "ok" else None
        if parsed is None:
            results.append({**candidate, "fetch_status": status if status != "ok" else "parse_error"})
            continue
        observed_date = str(parsed.get("observed_local_date") or "")
        station_day_key = f"{station}|{observed_date}"
        previous = station_days.get(station_day_key)
        if not isinstance(previous, dict):
            latest = stations.get(station)
            previous = (
                latest if isinstance(latest, dict)
                and latest.get("observed_local_date") == observed_date
                else {}
            )
        previous_local_max = fnum(previous.get("local_day_max_native"))
        updated, new_high = update_station_state(previous, parsed)
        official = history.get(station) or {}
        effective_fields, effective_new_high = merge_confirmed_daily_max(
            previous, updated, official
        )
        updated.update(effective_fields)
        updated["historical_wu_status"] = official.get("wu_status")
        updated["historical_wu_max_native"] = fnum(official.get("wu_max"))
        updated["historical_wu_first_max_utc"] = official.get("wu_first_max_utc")
        historical_max = updated["historical_wu_max_native"]
        if historical_max is None:
            updated["historical_confirmation_status"] = "history_missing"
            updated["current_minus_history_native"] = None
        else:
            difference = round(float(updated["local_day_max_native"]) - historical_max, 3)
            updated["current_minus_history_native"] = difference
            updated["historical_confirmation_status"] = (
                "current_ahead_of_history" if difference > 0
                else "history_ahead_of_fast_observer" if difference < 0
                else "aligned"
            )
        aligned, rejected = aligned_market_candidate(rows, station, observed_date)
        market_aligned = str(aligned.get("market_date") or "") == observed_date
        row = {
            **aligned,
            **updated,
            "fetch_status": "ok",
            "market_alignment_status": (
                "aligned" if market_aligned else
                "date_mismatch" if rejected is not None else
                "source_missing"
            ),
            "weather_collection_status": (
                "market_aligned" if market_aligned
                else "continued_without_aligned_market"
            ),
            "mismatched_market_reference": (
                {
                    key: rejected.get(key)
                    for key in ("market_date", "market_timing_status", "event_url")
                }
                if isinstance(rejected, dict) else None
            ),
            "collector_sha256": collector_sha256(),
        }
        if market_aligned:
            authority = event_source_authority(
                source_audit,
                station=station,
                local_date=observed_date,
                event_url=row.get("event_url"),
            )
            row = apply_event_source_authority(row, authority)
        stations[station] = row
        station_days[station_day_key] = row
        results.append(row)
        if new_high or effective_new_high:
            journal_rows.append(row)
        request = station_max_jump_request(
            row,
            previous_max_native=previous_local_max,
        )
        if request is not None:
            max_jump_requests.append(request)
    state_payload = {
        "schema_version": "wu-fast-current-state-v2",
        "generated_at_utc": captured.replace(microsecond=0).isoformat(),
        "date": date,
        "strategy_scope": "observation_only",
        "collector_sha256": collector_sha256(),
        "telegram_enabled": False,
        "orders_enabled": False,
        "selected_station_count": len(hot),
        "successful_station_count": sum(row.get("fetch_status") == "ok" for row in results),
        "daily_request_ceiling_at_60s": limit * 1440,
        "active_source_target_count": len(coverage_rows),
        "settlement_source_audit_path": str(source_audit_path),
        "settlement_source_audit_generated_at_utc": source_audit.get(
            "generated_at_utc"
        ),
        "stations": stations,
        "station_days": station_days,
        "last_cycle": results,
        "station_max_jump_request_count": len(max_jump_requests),
        "source_identity_suppressed_jump_count": sum(
            1 for row in results
            if row.get("is_new_local_day_max") is True
            and row.get("causal_reached_source_identity_required") is True
            and row.get("causal_reached_source_identity_status") != "PROVEN"
        ),
        "event_source_contract_proven_count": sum(
            1 for row in results
            if row.get("event_source_contract_status") == "PROVEN"
        ),
    }
    atomic_json(state_path, state_payload)
    journal = OUT / f"wu_fast_current_snapshots_{date}.jsonl"
    append_jsonl(journal, journal_rows)
    append_jsonl(
        max_jump_request_journal or OUT / "station_max_jump_atomic_v1" / "requests.jsonl",
        max_jump_requests,
    )
    report_path = OUT / f"wu_fast_current_{date}.json"
    atomic_json(report_path, state_payload)
    md = [
        f"# WU Fast Current - {date}", "",
        "Быстрый WU-наблюдатель. Только наблюдение, Telegram и ордера выключены.", "",
        f"- выбранных горячих станций: `{len(hot)}`",
        f"- успешных ответов: `{state_payload['successful_station_count']}`",
        f"- верхняя граница дополнительных запросов в сутки: `{limit * 1440}`", "",
        "| Station | City | Native | Day max | Age sec | Historical max | Status |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in results:
        md.append(
            f"| {row.get('station')} | {row.get('city') or ''} | "
            f"{row.get('temp_native', '')} {row.get('native_unit', '')} | "
            f"{row.get('local_day_max_native', '')} | {row.get('observation_age_sec', '')} | "
            f"{row.get('historical_wu_max_native', '')} | {row.get('fetch_status')} |"
        )
    (OUT / f"wu_fast_current_{date}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return state_payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now().astimezone().date().isoformat())
    parser.add_argument("--pult", type=Path)
    parser.add_argument("--state", type=Path, default=OUT / "wu_fast_current_state.json")
    parser.add_argument("--limit", type=int, default=MAX_HOT_STATIONS)
    parser.add_argument("--timeout", type=int, default=10)
    parser.add_argument("--active-targets", type=Path)
    parser.add_argument("--max-jump-request-journal", type=Path)
    parser.add_argument(
        "--settlement-source-audit",
        type=Path,
        default=DEFAULT_SETTLEMENT_SOURCE_AUDIT,
    )
    args = parser.parse_args()
    pult = args.pult or OUT / f"weather_live_preprint_pult_{args.date}.csv"
    report = run(
        args.date,
        pult,
        args.state,
        max(0, min(args.limit, MAX_HOT_STATIONS)),
        args.timeout,
        args.active_targets,
        args.max_jump_request_journal,
        args.settlement_source_audit,
    )
    print(json.dumps({k: report[k] for k in ("date", "selected_station_count", "successful_station_count")}, sort_keys=True))
    return 0 if report["successful_station_count"] or report["selected_station_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
