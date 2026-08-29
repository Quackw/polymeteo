#!/usr/bin/env python3
"""Capture every active temperature ladder token from the canonical quote cache."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from core.peak_timing_advisory import ICAO_TIMEZONES, ZoneInfo  # noqa: E402
from core.weather_market_source_contract import (  # noqa: E402
    build_weather_market_source_contract,
    classify_physical_bucket_state,
)
from work.hko_source_roles import apply_hko_official_weather  # noqa: E402


OUT = ROOT / "outputs" / "temperature_ladder_books"
DEFAULT_CACHE = Path("/Users/mac/Projects/polymeteo/data/polymarket_connection_quote_cache.json")
MODEL_DIR = ROOT / "outputs" / "models"
HERBIE_FUSION = ROOT / "outputs" / "weather_herbie_live_fusion.csv"
DAY_STATE = Path(os.environ.get("WEATHER_DAY_STATE_PATH", ROOT / "outputs" / "weather_day_state_full_shadow.json"))
SOURCE_FIRST_SEEN_STATE = Path(
    os.environ.get(
        "WEATHER_SOURCE_FIRST_SEEN_STATE_PATH",
        "/opt/polymeteo_executor/data/day_state.json",
    )
)
US_OFFICIAL_SNAPSHOT = ROOT / "outputs" / "us_official_source_snapshot.json"
HKO_OFFICIAL_SNAPSHOT = ROOT / "outputs" / "hko_official_temperature_latest.json"
HKO_OFFICIAL_ARCHIVE_DIR = (
    ROOT / "outputs" / "hko_official_temperature_archive"
)
WU_HISTORY_SNAPSHOT = Path(
    os.environ.get(
        "WEATHER_WU_HISTORY_CONFIRM_PATH",
        ROOT / "runtime" / "wu_daily_history_confirm.json",
    )
)
WU_FAST_CURRENT_STATE = Path(
    os.environ.get(
        "WEATHER_WU_FAST_CURRENT_PATH",
        ROOT / "outputs" / "wu_fast_current_state.json",
    )
)
WU_INTRADAY_SETTLEMENT_STATE = Path(
    os.environ.get(
        "WEATHER_WU_INTRADAY_SETTLEMENT_PATH",
        ROOT / "outputs" / "wu_intraday_station_observations" / "state.json",
    )
)
WU_INTRADAY_SETTLEMENT_COLLECTOR = (
    ROOT / "work" / "capture_wu_intraday_station_observations.py"
)
_EVENT_SOURCE_CONTRACT_ENV = os.environ.get(
    "WEATHER_SETTLEMENT_SOURCE_CONTRACT_PATH", ""
).strip()
EVENT_SOURCE_CONTRACT_PATH = (
    Path(_EVENT_SOURCE_CONTRACT_ENV) if _EVENT_SOURCE_CONTRACT_ENV else None
)
ACTIVE_POSITION_STATE = Path(
    os.environ.get(
        "WEATHER_AIRPORT_TRANSITION_STATE_PATH",
        ROOT / "outputs" / "airport_degree_transition_shadow_v1" / "state.json",
    )
)
V12_OBSERVER_STATE = Path(
    os.environ.get(
        "WEATHER_V12_REPLACEMENT_OBSERVER_STATE_PATH",
        ROOT / "outputs" / "v12_replacement_economics_observer" / "state.json",
    )
)
US_GUIDANCE_SNAPSHOTS = {
    "hrrr": ROOT / "outputs" / "us_hrrr_shadow_snapshot.json",
    "nbm": ROOT / "outputs" / "us_nbm_shadow_snapshot.json",
}
CAPTURE_SCHEMA_VERSION = "temperature_ladder_books_v2"
LATEST_SCHEMA_VERSION = "temperature_ladder_books_latest_v2"
EVIDENCE_SCHEMA_VERSION = "temperature_ladder_evidence_v1"


def code_sha256(path: Path | None = None) -> str:
    """Identify the exact evidence builder without changing paper decisions."""

    if path is not None:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    digest = hashlib.sha256()
    for source in (
        Path(__file__).resolve(),
        ROOT / "core/weather_market_source_contract.py",
        ROOT / "work/hko_source_roles.py",
    ):
        digest.update(source.name.encode("utf-8"))
        digest.update(source.read_bytes())
    return digest.hexdigest()


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def causal_clock_utc(value: datetime) -> str:
    """Preserve sub-second precision for causal request/receive clocks.

    Polymarket's book timestamp is millisecond precision.  Rounding the local
    receive clock down to the whole second can therefore make an already
    received snapshot look as if it came from the future.
    """

    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def first_number(*values: Any) -> float | None:
    for value in values:
        number = fnum(value)
        if number is not None:
            return number
    return None


def wind_direction_degrees(value: Any, speed_knots: Any = None) -> float | None:
    """Normalize METAR wind direction without turning VRB or calm into north."""
    text = str(value or "").strip().upper()
    if not text or text == "VRB":
        return None
    direction = fnum(value)
    if direction is None or direction < 0 or direction > 360:
        return None
    speed = fnum(speed_knots)
    if direction in {0, 360} and (speed is None or speed <= 0):
        return None
    return round(direction % 360, 3)


def c_to_market_unit(value_c: Any, unit: Any) -> float | None:
    """Preserve source precision when projecting Celsius into market units."""
    value = fnum(value_c)
    if value is None:
        return None
    converted = value * 9.0 / 5.0 + 32.0 if str(unit or "C").upper() == "F" else value
    return round(converted, 4)


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def parse_observation_time(value: Any) -> datetime | None:
    """Accept both ISO timestamps and official-source Unix epochs."""

    number = fnum(value)
    if number is not None and number > 1_000_000_000:
        try:
            if number > 10_000_000_000:
                number /= 1000.0
            return datetime.fromtimestamp(number, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    parsed = parse_time(value)
    return parsed.astimezone(timezone.utc) if parsed else None


def official_observation_time_utc(
    official: dict[str, Any] | None,
    captured_at: Any,
) -> datetime | None:
    """Recover the freshest timestamp carried by US official source rows."""

    captured = parse_time(captured_at)
    candidates: dict[str, datetime] = {}
    for source_name in ("awc", "nws", "synoptic"):
        source = official.get(source_name) if isinstance(official, dict) else None
        if not isinstance(source, dict):
            continue
        observed = parse_observation_time(
            source.get("observation_utc")
            or source.get("observed_at_utc")
            or source.get("valid_time_utc")
        )
        if observed is None:
            continue
        if captured is None or observed <= captured.astimezone(timezone.utc) + timedelta(minutes=5):
            candidates[source_name] = observed
    preferred = {
        "aviationweather_metar": "awc",
        "nws_madis_latest": "nws",
        "synoptic": "synoptic",
    }.get(str((official or {}).get("freshest_source") or ""))
    if preferred in candidates:
        return candidates[preferred]
    return max(candidates.values()) if candidates else None


def metar_observation_time_utc(
    metar: dict[str, Any], captured_at: Any
) -> datetime | None:
    """Recover the actual METAR observation instant without using fetch time.

    Some NOAA parser rows retain only the canonical DDHHMMZ group and leave
    ``obs_dt`` empty.  Resolve that group against the nearby capture date so
    month boundaries remain deterministic and the evidence passport keeps the
    observation time that was actually available at entry.
    """

    for key in ("obs_dt", "observed_at_utc", "timestamp_utc", "valid_time_utc"):
        direct = parse_time(metar.get(key))
        if direct is not None:
            return direct.astimezone(timezone.utc)

    captured = parse_time(captured_at)
    if captured is None:
        return None
    captured = captured.astimezone(timezone.utc)

    raw = str(metar.get("raw") or metar.get("_source_raw") or "")
    match = re.search(r"(?:^|\s)(\d{2})(\d{2})(\d{2})Z(?:\s|$)", raw)
    candidates: list[datetime] = []
    if match:
        day, hour, minute = (int(part) for part in match.groups())
        for delta in range(-31, 32):
            candidate_date = (captured + timedelta(days=delta)).date()
            if candidate_date.day != day:
                continue
            candidates.append(
                datetime(
                    candidate_date.year,
                    candidate_date.month,
                    candidate_date.day,
                    hour,
                    minute,
                    tzinfo=timezone.utc,
                )
            )
    else:
        clock = re.fullmatch(
            r"\s*(\d{1,2}):(\d{2})Z?\s*", str(metar.get("time_utc") or "")
        )
        if clock:
            hour, minute = (int(part) for part in clock.groups())
            for delta in (-1, 0, 1):
                candidate_date = (captured + timedelta(days=delta)).date()
                candidates.append(
                    datetime(
                        candidate_date.year,
                        candidate_date.month,
                        candidate_date.day,
                        hour,
                        minute,
                        tzinfo=timezone.utc,
                    )
                )

    return min(candidates, key=lambda value: abs(value - captured)) if candidates else None


def station_local_iso(icao: str, value: datetime | None) -> str | None:
    """Return an offset-aware station-local timestamp only for known stations."""

    timezone_name = ICAO_TIMEZONES.get(icao)
    if value is None or not timezone_name or ZoneInfo is None:
        return None
    try:
        return value.astimezone(ZoneInfo(timezone_name)).isoformat(timespec="seconds")
    except Exception:
        return None


def market_day_elapsed(
    target: dict[str, Any], observed_at_utc: datetime
) -> bool:
    """Return true only after the target airport's calendar day has ended.

    Gamma can briefly keep an already-finished market marked active while the
    CLOB book endpoint has removed its tokens.  Preserve that target as an
    explicit observation instead of converting the expected station-day
    rollover into a generic fetch failure.
    """

    # An already opened paper position still needs a real exit book until the
    # exchange resolves it.  Do not silently stop polling merely because the
    # airport local date rolled over.  A removed CLOB token is retained as an
    # explicit fetch error / missing bid instead of being fabricated.
    if target.get("active_paper_position") is True:
        return False
    station = str(target.get("icao") or "").upper()
    timezone_name = ICAO_TIMEZONES.get(station)
    if not timezone_name or ZoneInfo is None:
        return False
    try:
        target_date = datetime.fromisoformat(
            str(target.get("local_date") or "")
        ).date()
        station_date = observed_at_utc.astimezone(
            ZoneInfo(timezone_name)
        ).date()
    except Exception:
        return False
    return target_date < station_date


def levels(value: Any, reverse: bool = False) -> list[dict[str, float]]:
    rows = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        price, size = fnum(item.get("price")), fnum(item.get("size"))
        if price is not None and size is not None and price > 0 and size > 0:
            rows.append({"price": price, "size": size})
    return sorted(rows, key=lambda row: row["price"], reverse=reverse)


def simulate_one_dollar(asks: list[dict[str, float]]) -> dict[str, Any]:
    remaining, shares, cost = 1.0, 0.0, 0.0
    for level in asks:
        available_cost = level["price"] * level["size"]
        used = min(remaining, available_cost)
        shares += used / level["price"]
        cost += used
        remaining -= used
        if remaining <= 1e-9:
            break
    return {"fully_filled": remaining <= 1e-9, "avg_price": round(cost / shares, 8) if shares else None, "shares": round(shares, 8), "cost_usd": round(cost, 8)}


def simulate_sell_to_bids(bids: list[dict[str, float]], shares: float) -> dict[str, Any]:
    remaining, proceeds = shares, 0.0
    for level in bids:
        used = min(remaining, level["size"])
        proceeds += used * level["price"]
        remaining -= used
        if remaining <= 1e-9: break
    sold = shares - remaining
    return {"fully_filled": remaining <= 1e-9, "shares_sold": round(sold, 8), "avg_price": round(proceeds / sold, 8) if sold else None, "proceeds_usd": round(proceeds, 8)}


def read_json_snapshot(path: Path, attempts: int = 4, delay_seconds: float = 0.1) -> Any:
    """Read a shared JSON snapshot, tolerating a writer's short truncate/write window."""
    last_error: OSError | json.JSONDecodeError | None = None
    for attempt in range(max(1, attempts)):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt + 1 < max(1, attempts):
                time.sleep(max(0.0, delay_seconds))
    assert last_error is not None
    raise last_error


def load_event_source_contract_rows(
    path: Path | None,
) -> tuple[list[dict[str, Any]], str]:
    """Load exact event-date source contracts without any nearest fallback."""

    if path is None:
        return [], "NOT_REQUIRED"
    try:
        payload = read_json_snapshot(path)
    except (OSError, json.JSONDecodeError):
        return [], "SOURCE_CONTRACT_INPUT_MISSING"
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return [], "SOURCE_CONTRACT_INPUT_INVALID"
    return [dict(row) for row in rows if isinstance(row, dict)], "AVAILABLE"


def exact_event_source_contract(
    target: dict[str, Any],
    rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], str]:
    """Match only station + local date + exact event slug.

    Diagnostic similarities are used solely to explain a miss. They never
    select a different row.
    """

    station = str(target.get("icao") or "").upper()
    local_date = str(target.get("local_date") or "")
    event_slug = str(target.get("event_slug") or "")
    if not station:
        return {}, "SOURCE_CONTRACT_TARGET_STATION_MISSING"
    if not local_date:
        return {}, "SOURCE_CONTRACT_TARGET_DATE_MISSING"
    if not event_slug:
        return {}, "SOURCE_CONTRACT_TARGET_EVENT_SLUG_MISSING"
    exact = [
        row for row in rows
        if str(row.get("icao") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
        and str(row.get("event_slug") or "") == event_slug
    ]
    if len(exact) == 1:
        return exact[0], "EXACT_MATCH"
    if len(exact) > 1:
        return {}, "SOURCE_CONTRACT_EXACT_MATCH_AMBIGUOUS"
    if any(
        str(row.get("icao") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
        for row in rows
    ):
        return {}, "SOURCE_CONTRACT_EVENT_SLUG_MISMATCH"
    if any(
        str(row.get("icao") or "").upper() == station
        and str(row.get("event_slug") or "") == event_slug
        for row in rows
    ):
        return {}, "SOURCE_CONTRACT_LOCAL_DATE_MISMATCH"
    if any(
        str(row.get("local_date") or "") == local_date
        and str(row.get("event_slug") or "") == event_slug
        for row in rows
    ):
        return {}, "SOURCE_CONTRACT_STATION_MISMATCH"
    return {}, "SOURCE_CONTRACT_EXACT_MATCH_MISSING"


def load_targets(path: Path, dates: set[str] | None = None, stations: set[str] | None = None) -> list[dict[str, Any]]:
    payload = read_json_snapshot(path)
    source = payload.get("rows", []) if isinstance(payload, dict) else []
    targets, seen = [], set()
    for row in source:
        if not isinstance(row, dict) or not row.get("active") or row.get("closed") or not row.get("accepting_orders"):
            continue
        if dates and str(row.get("local_date")) not in dates:
            continue
        if stations and str(row.get("icao") or "").upper() not in stations:
            continue
        token = str(row.get("token_id") or "")
        if not token or token in seen:
            continue
        seen.add(token)
        target = {key: row.get(key) for key in ("icao", "city", "city_slug", "local_date", "market_unit", "bucket_c", "bucket_label", "side", "token_id", "condition_id", "market_slug", "event_slug", "event_url", "min_tick", "order_min_size", "liquidity", "volume")}
        target["market_roster_target"] = True
        targets.append(target)
    return targets


def load_active_position_targets(
    path: Path,
    dates: set[str] | None = None,
    stations: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Keep held paper tokens observable after the market roster rolls over."""

    try:
        payload = read_json_snapshot(path)
    except (OSError, json.JSONDecodeError):
        return []
    active = payload.get("active_positions") if isinstance(payload, dict) else {}
    if not isinstance(active, dict):
        return []
    targets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for exposure_key, position in active.items():
        if not isinstance(position, dict):
            continue
        station = str(
            position.get("settlement_station") or position.get("icao") or ""
        ).upper()
        local_date = str(position.get("market_date") or "")
        token = str(position.get("token_id") or "")
        if not station or not local_date or not token or token in seen:
            continue
        if dates and local_date not in dates:
            continue
        if stations and station not in stations:
            continue
        seen.add(token)
        bucket_label = position.get("bucket_label")
        targets.append({
            "icao": station,
            "city": position.get("city"),
            "city_slug": None,
            "local_date": local_date,
            "market_unit": position.get("market_temperature_unit"),
            "bucket_c": fnum(bucket_label),
            "bucket_label": bucket_label,
            "side": position.get("side"),
            "token_id": token,
            "condition_id": None,
            "market_slug": None,
            "event_slug": position.get("event_slug"),
            "event_url": None,
            "min_tick": None,
            "order_min_size": None,
            "liquidity": None,
            "volume": None,
            "active_paper_position": True,
            "active_position_key": str(exposure_key),
            "active_position_source": "airport_degree_transition_shadow_v1_state",
            "market_roster_target": False,
            "decision_influence": False,
        })
    return targets


def load_tracked_shadow_position_targets(
    path: Path,
    dates: set[str] | None = None,
    stations: set[str] | None = None,
    *,
    reference_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Keep frozen v12 paper tokens observable while their station day is open.

    These are evidence-only observations.  They never enter the four-role
    decision corridor and are not polled after the airport local day ends.
    """

    try:
        payload = read_json_snapshot(path)
    except (OSError, json.JSONDecodeError):
        return []
    frozen = (
        payload.get("frozen_first_selection_by_station_date")
        if isinstance(payload, dict) else {}
    )
    if not isinstance(frozen, dict):
        return []
    reference = (reference_utc or datetime.now(timezone.utc)).astimezone(
        timezone.utc
    )
    targets: list[dict[str, Any]] = []
    seen: set[str] = set()
    for station_date, selection in frozen.items():
        if not isinstance(selection, dict):
            continue
        try:
            station, local_date = str(station_date).split("|", 1)
        except ValueError:
            continue
        station = station.upper()
        timezone_name = ICAO_TIMEZONES.get(station)
        token = str(selection.get("token_id") or "")
        if not station or not local_date or not timezone_name or not token:
            continue
        if token in seen or (dates and local_date not in dates):
            continue
        if stations and station not in stations:
            continue
        if reference.astimezone(ZoneInfo(timezone_name)).date().isoformat() != local_date:
            continue
        seen.add(token)
        bucket_label = selection.get("bucket_label")
        targets.append({
            "icao": station,
            "city": selection.get("city"),
            "city_slug": None,
            "local_date": local_date,
            "market_unit": selection.get("market_temperature_unit"),
            "bucket_c": fnum(bucket_label),
            "bucket_label": bucket_label,
            "side": selection.get("side"),
            "token_id": token,
            "condition_id": None,
            "market_slug": None,
            "event_slug": selection.get("event_slug"),
            "event_url": None,
            "min_tick": None,
            "order_min_size": None,
            "liquidity": None,
            "volume": None,
            "tracked_shadow_position": True,
            "tracked_position_key": str(station_date),
            "tracked_position_source": "v12_replacement_economics_observer_state",
            "market_roster_target": False,
            "decision_influence": False,
        })
    return targets


def align_observation_targets_to_market_events(
    market_targets: list[dict[str, Any]],
    observation_targets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Attach immutable event metadata without changing the observed token."""

    by_case: dict[tuple[str, str], dict[str, Any]] = {}
    for target in market_targets:
        key = (
            str(target.get("icao") or "").upper(),
            str(target.get("local_date") or ""),
        )
        if key[0] and key[1] and target.get("event_slug"):
            by_case.setdefault(key, target)
    aligned: list[dict[str, Any]] = []
    metadata = (
        "city", "city_slug", "market_unit", "condition_id", "market_slug",
        "event_slug", "event_url", "min_tick", "order_min_size",
    )
    for target in observation_targets:
        row = dict(target)
        key = (
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
        )
        source = by_case.get(key) or {}
        for name in metadata:
            if row.get(name) in {None, ""} and source.get(name) not in {None, ""}:
                row[name] = source.get(name)
        aligned.append(row)
    return aligned


def merge_targets(
    market_targets: list[dict[str, Any]],
    active_targets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge by immutable token while preferring complete market metadata."""

    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for target in [*market_targets, *active_targets]:
        token = str(target.get("token_id") or "")
        if not token:
            continue
        if token not in merged:
            merged[token] = dict(target)
            order.append(token)
            continue
        existing = merged[token]
        for key, value in target.items():
            if (
                key.startswith("active_")
                or key.startswith("tracked_")
                or key == "decision_influence"
            ):
                existing[key] = value
            elif key == "market_roster_target":
                existing[key] = bool(existing.get(key) or value)
            elif existing.get(key) in {None, ""} and value not in {None, ""}:
                existing[key] = value
    return [merged[token] for token in order]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists(): return []
    out=[]
    for line in path.read_text(encoding="utf-8",errors="replace").splitlines():
        try: row=json.loads(line)
        except json.JSONDecodeError: continue
        if isinstance(row,dict): out.append(row)
    return out


def latest_model(path: Path) -> dict[tuple[str,str],dict[str,Any]]:
    out={}
    for row in read_jsonl(path):
        key=(str(row.get("icao") or "").upper(),str(row.get("local_date") or ""))
        if key[0] and key[1] and (key not in out or str(row.get("generated_at_utc") or "")>str(out[key].get("generated_at_utc") or "")): out[key]=row
    return out


def latest_herbie(path: Path) -> dict[tuple[str,str],dict[str,Any]]:
    if not path.exists(): return {}
    with path.open(encoding="utf-8",errors="replace",newline="") as h: rows=list(csv.DictReader(h))
    return {(str(r.get("station") or "").upper(),str(r.get("date") or "")):r for r in rows}


def load_day_state(path: Path) -> dict[str, dict[str, Any]]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return {str(key).upper(): row for key, row in value.items() if isinstance(row, dict)} if isinstance(value, dict) else {}


def overlay_source_first_seen_clocks(
    weather_states: dict[str, dict[str, Any]],
    source_states: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Copy only proven receipt clocks into the full weather projection.

    The health-guarded weather shadow and the canonical executor state have
    different responsibilities.  A degraded weather refresh must not be
    promoted as healthy merely to expose a receipt clock.  Conversely, the
    ladder must not lose an already proven first-seen clock.  This overlay is
    deliberately narrow and requires exact station/date identity.
    """

    merged = {
        str(station).upper(): dict(row)
        for station, row in weather_states.items()
        if isinstance(row, dict)
    }
    for station, source in source_states.items():
        key = str(station).upper()
        target = merged.get(key)
        if not isinstance(target, dict) or not isinstance(source, dict):
            continue
        if str(target.get("date") or "") != str(source.get("date") or ""):
            continue
        observation_id = source.get("day_max_source_observation_id")
        first_seen_at = source.get("day_max_source_first_seen_at")
        first_seen_status = source.get("day_max_source_first_seen_status")
        if not observation_id or not first_seen_at:
            observation_id = source.get("last_good_metar_observation_id")
            first_seen_at = source.get("last_good_metar_first_seen_at")
            first_seen_status = source.get("last_good_metar_first_seen_status")
        if (
            first_seen_status != "PROVEN"
            or not observation_id
            or not first_seen_at
        ):
            continue
        target["last_good_metar_observation_id"] = observation_id
        target["last_good_metar_first_seen_at"] = first_seen_at
        target["last_good_metar_first_seen_status"] = "PROVEN"
        target["last_good_metar_first_seen_by_id"] = dict(
            source.get("last_good_metar_first_seen_by_id") or {}
        )
        for field in (
            "day_max_source_provider",
            "day_max_source_observation",
            "day_max_source_observation_id",
            "day_max_source_first_seen_at",
            "day_max_source_first_seen_status",
            "day_max_source_first_seen_by_id",
        ):
            if source.get(field) is not None:
                target[field] = source.get(field)
    return merged


def load_us_official(path: Path) -> dict[str, dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    rows = payload.get("rows") if isinstance(payload, dict) else []
    return {str(row.get("station") or "").upper(): row for row in rows if isinstance(row, dict) and row.get("station")}


def load_hko_official(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return payload if isinstance(payload, dict) else {}


def load_hko_official_for_market_date(
    latest_path: Path,
    archive_dir: Path,
    market_date: str,
    *,
    reference_utc: Any,
) -> dict[str, Any]:
    """Select the newest causal HKO snapshot for one station-day.

    After local midnight the latest file correctly rolls to the new HKO day.
    Still-open prior-day market rows must use their immutable archived HKO
    snapshot instead of being mislabeled as a generic source failure.
    """

    reference = parse_time(reference_utc)

    def eligible(payload: Any) -> bool:
        if not isinstance(payload, dict):
            return False
        if str(payload.get("station") or "").upper() != "HKO":
            return False
        if (
            str(payload.get("actual_observation_station") or "").upper()
            != "HKO"
        ):
            return False
        if str(payload.get("date") or "") != market_date:
            return False
        generated = parse_time(payload.get("generated_at_utc"))
        if generated is not None and generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        if reference is not None and reference.tzinfo is None:
            reference_with_zone = reference.replace(tzinfo=timezone.utc)
        else:
            reference_with_zone = reference
        return bool(
            generated is not None
            and (
                reference_with_zone is None
                or generated <= reference_with_zone
            )
        )

    latest = load_hko_official(latest_path)
    if eligible(latest):
        return latest

    archive = archive_dir / f"snapshots_{market_date}.jsonl"
    selected: dict[str, Any] = {}
    selected_at: datetime | None = None
    for payload in read_jsonl(archive):
        if not eligible(payload):
            continue
        generated = parse_time(payload.get("generated_at_utc"))
        if generated is not None and generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        if generated is not None and (
            selected_at is None or generated > selected_at
        ):
            selected = payload
            selected_at = generated
    return selected or latest


def load_wu_history_confirm(path: Path) -> dict[str, dict[str, Any]]:
    """Load the independent WU settlement-source cache, if available."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    cities = payload.get("cities") if isinstance(payload, dict) else None
    if not isinstance(cities, dict):
        return {}
    return {
        str(station).upper(): row
        for station, row in cities.items()
        if isinstance(row, dict)
    }


def load_wu_fast_current(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Load station-day fast observations without granting decision influence."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    if not isinstance(payload, dict):
        return {}
    rows: list[dict[str, Any]] = []
    station_days = payload.get("station_days")
    if isinstance(station_days, dict):
        rows.extend(row for row in station_days.values() if isinstance(row, dict))
    stations = payload.get("stations")
    if isinstance(stations, dict):
        rows.extend(row for row in stations.values() if isinstance(row, dict))
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (
            str(row.get("station") or "").upper(),
            str(row.get("observed_local_date") or ""),
        )
        if key[0] and key[1]:
            result[key] = row
    return result


def load_wu_intraday_settlement_observations(
    path: Path,
    *,
    collector_path: Path = WU_INTRADAY_SETTLEMENT_COLLECTOR,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Load the provisional exact settlement-station observer artifact."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    if not isinstance(payload, dict):
        return {}
    station_days = payload.get("station_days")
    if not isinstance(station_days, dict):
        return {}
    artifact_reasons: list[str] = []
    if payload.get("schema_version") != "wu_intraday_station_observations_state_v1":
        artifact_reasons.append("intraday_artifact_schema_mismatch")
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
        artifact_reasons.append("intraday_artifact_safety_contract_invalid")
    artifact_collector_sha = str(payload.get("collector_sha256") or "").lower()
    try:
        expected_collector_sha = code_sha256(collector_path).lower()
    except OSError:
        expected_collector_sha = ""
    if (
        len(artifact_collector_sha) != 64
        or artifact_collector_sha != expected_collector_sha
    ):
        artifact_reasons.append("intraday_collector_code_identity_mismatch")
    collector_coverage = {
        "schema_version": "wu_intraday_priority_coverage_v1",
        "updated_at_utc": payload.get("updated_at_utc"),
        "active_target_count": payload.get("active_target_count"),
        "selected_target_count": payload.get("selected_target_count"),
        "request_limit": payload.get("request_limit"),
        "priority_source_status": payload.get("priority_source_status"),
        "priority_target_count": payload.get("priority_target_count"),
        "priority_selected_count": payload.get("priority_selected_count"),
        "priority_overflow_count": payload.get("priority_overflow_count"),
        "decision_relevant_coverage_status": payload.get(
            "decision_relevant_coverage_status"
        ),
        "decision_influence": False,
    }
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for value in station_days.values():
        if not isinstance(value, dict):
            continue
        row = dict(value)
        row["collector_sha256"] = artifact_collector_sha or None
        row["collector_code_identity_status"] = (
            "PROVEN" if not artifact_reasons else "NO_EVIDENCE"
        )
        row["collector_coverage"] = dict(collector_coverage)
        row["artifact_rejection_reasons"] = sorted(set(artifact_reasons))
        if artifact_reasons:
            row["status"] = "NO_EVIDENCE"
            row["reason"] = "intraday_artifact_contract_not_usable"
            row["rejection_reasons"] = sorted(set([
                *(row.get("rejection_reasons") or []),
                *artifact_reasons,
            ]))
        key = (
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
        )
        if key[0] and key[1]:
            result[key] = row
    return result


def wu_intraday_settlement_snapshot(
    station: str,
    local_date: str,
    market_unit: str,
    rows: dict[tuple[str, str], dict[str, Any]],
    captured_at: str,
) -> dict[str, Any]:
    """Revalidate provisional WU station evidence at the book-capture clock."""

    row = rows.get((station, local_date))
    captured = parse_time(captured_at)
    if not isinstance(row, dict):
        other_dates = sorted(date for code, date in rows if code == station)
        return {
            "schema_version": "wu_intraday_settlement_station_capture_v1",
            "status": "NO_EVIDENCE",
            "reason": "intraday_settlement_station_observation_missing",
            "rejection_reasons": [
                "intraday_local_date_mismatch" if other_dates
                else "intraday_source_missing"
            ],
            "station": station,
            "local_date": local_date,
            "native_unit": str(market_unit or "").upper() or None,
            "available_other_dates": other_dates[-3:],
            "provisional_not_final": True,
            "captured_with_book": False,
            "decision_influence": False,
        }

    proof = dict(row)
    reasons: list[str] = []
    fetched = parse_time(proof.get("fetched_at_utc"))
    latest_observation = parse_time(proof.get("latest_observation_at_utc"))
    maximum_observation = parse_time(
        proof.get("station_day_max_observed_at_utc")
    )
    maximum_first_seen = parse_time(
        proof.get("station_day_max_first_seen_at_utc")
    )
    timezone_name = str(ICAO_TIMEZONES.get(station) or "")
    maximum_matches_local_date = False
    latest_matches_local_date = False
    if timezone_name:
        try:
            zone = ZoneInfo(timezone_name)
            maximum_matches_local_date = bool(
                maximum_observation is not None
                and maximum_observation.astimezone(zone).date().isoformat()
                == local_date
            )
            latest_matches_local_date = bool(
                latest_observation is not None
                and latest_observation.astimezone(zone).date().isoformat()
                == local_date
            )
        except (KeyError, ValueError):
            pass
    if station == "HKO":
        reasons.append("hko_uses_dedicated_observation_contract")
    if proof.get("status") != "PROVEN":
        reasons.append("intraday_observer_status_not_proven")
    if str(proof.get("station") or "").upper() != station:
        reasons.append("intraday_station_mismatch")
    if str(proof.get("local_date") or "") != local_date:
        reasons.append("intraday_local_date_mismatch")
    if not maximum_matches_local_date:
        reasons.append("intraday_maximum_observation_local_date_mismatch")
    if not latest_matches_local_date:
        reasons.append("intraday_latest_observation_local_date_mismatch")
    if str(proof.get("native_unit") or "").upper() != str(
        market_unit or ""
    ).upper():
        reasons.append("intraday_market_unit_mismatch")
    if proof.get("query_role") != "settlement":
        reasons.append("intraday_query_role_not_settlement")
    if proof.get("settlement_source_identity_status") != "PROVEN":
        reasons.append("intraday_settlement_identity_not_proven")
    if proof.get("settlement_query_matches_registry") is not True:
        reasons.append("intraday_settlement_registry_match_not_proven")
    if proof.get("collector_code_identity_status") != "PROVEN":
        reasons.append("intraday_collector_code_identity_not_proven")
    collector_hash = str(proof.get("collector_sha256") or "").lower()
    if len(collector_hash) != 64 or any(
        character not in "0123456789abcdef" for character in collector_hash
    ):
        reasons.append("intraday_collector_hash_invalid")
    expected_id = str(proof.get("expected_observation_id") or "").upper()
    observed_ids = {
        str(value or "").upper()
        for value in (proof.get("observation_ids") or [])
        if str(value or "").strip()
    }
    if not expected_id or observed_ids != {expected_id}:
        reasons.append("intraday_observation_identity_set_not_exact")
    expected_name = str(proof.get("expected_observation_name") or "").strip()
    observed_names = {
        str(value or "").strip()
        for value in (proof.get("observation_names") or [])
        if str(value or "").strip()
    }
    if expected_name and observed_names != {expected_name}:
        reasons.append("intraday_observation_name_set_not_exact")
    if proof.get("provisional_not_final") is not True:
        reasons.append("intraday_provisional_contract_missing")
    if proof.get("decision_influence") is not False:
        reasons.append("intraday_observer_decision_influence_invalid")
    if proof.get("paper_only") is not True:
        reasons.append("intraday_paper_only_contract_missing")
    if proof.get("new_money_authorized") is not False:
        reasons.append("intraday_collector_must_not_authorize_money")
    if proof.get("all_observations_retained") is not True:
        reasons.append("intraday_observation_retention_not_proven")
    payload_hash = str(proof.get("source_payload_sha256") or "").lower()
    if len(payload_hash) != 64 or any(
        character not in "0123456789abcdef" for character in payload_hash
    ):
        reasons.append("intraday_source_payload_hash_invalid")
    maximum_payload_hash = str(
        proof.get("station_day_max_source_payload_sha256") or ""
    ).lower()
    if len(maximum_payload_hash) != 64 or any(
        character not in "0123456789abcdef"
        for character in maximum_payload_hash
    ):
        reasons.append("intraday_maximum_source_payload_hash_invalid")
    if int(fnum(proof.get("observation_count")) or 0) <= 0:
        reasons.append("intraday_observations_empty")
    if fnum(proof.get("station_day_max_native")) is None:
        reasons.append("intraday_station_day_max_missing")
    if None in {
        captured, fetched, latest_observation,
        maximum_observation, maximum_first_seen,
    }:
        reasons.append("intraday_causal_time_missing")
    elif not (
        maximum_observation <= maximum_first_seen <= fetched <= captured
        and latest_observation <= fetched
    ):
        reasons.append("intraday_causal_time_order_invalid")
    receipt_age = (
        (captured - fetched).total_seconds() / 60.0
        if captured is not None and fetched is not None else None
    )
    observation_age = (
        (captured - latest_observation).total_seconds() / 60.0
        if captured is not None and latest_observation is not None else None
    )
    if receipt_age is None or not (-1.0 <= receipt_age <= 5.0):
        reasons.append("intraday_receipt_not_fresh_at_book_capture")
    if observation_age is None or not (-5.0 <= observation_age <= 90.0):
        reasons.append("intraday_latest_observation_outside_cadence")

    status = "PROVEN" if not reasons else "NO_EVIDENCE"
    return {
        **proof,
        "schema_version": "wu_intraday_settlement_station_capture_v1",
        "status": status,
        "reason": (
            "intraday_settlement_station_observation_causal_and_fresh"
            if not reasons else "intraday_settlement_station_observation_not_usable"
        ),
        "rejection_reasons": sorted(set(reasons)),
        "latest_observation_age_minutes": (
            round(observation_age, 3) if observation_age is not None else None
        ),
        "receipt_age_minutes_at_book_capture": (
            round(receipt_age, 3) if receipt_age is not None else None
        ),
        "provisional_not_final": True,
        "captured_with_book": False,
        "positive_yes_proof_candidate": status == "PROVEN",
        "decision_influence": False,
    }


def wu_fast_current_snapshot(
    station: str,
    local_date: str,
    rows: dict[tuple[str, str], dict[str, Any]],
    captured_at: str,
) -> dict[str, Any]:
    """Describe WU current evidence separately from METAR and settlement.

    The block is observation-only.  Raw C/F values are retained, while bucket
    projection is explicitly forbidden because a station's settlement
    precision belongs to its separate market-source contract.
    """
    row = rows.get((station, local_date))
    captured = parse_time(captured_at)
    if not isinstance(row, dict):
        other_dates = sorted(date for code, date in rows if code == station)
        return {
            "schema_version": "wu_fast_current_capture_v1",
            "decision_influence": False,
            "source_status": "date_mismatch" if other_dates else "source_missing",
            "station": station,
            "local_date": local_date,
            "available_other_dates": other_dates[-3:],
            "bucket_projection_status": "not_permitted",
        }
    observed = parse_time(row.get("observed_at_utc"))
    age_minutes = (
        (captured - observed).total_seconds() / 60.0
        if captured is not None and observed is not None else None
    )
    if observed is None:
        status = "observation_time_missing"
    elif age_minutes is not None and age_minutes < -5:
        status = "future_observation"
    elif age_minutes is None or age_minutes > 90:
        status = "stale"
    else:
        status = "available"
    native_unit = str(row.get("native_unit") or "").upper()
    running_native = fnum(row.get("local_day_max_native"))
    effective_running_native = fnum(row.get("effective_local_day_max_native"))

    def native_to_c(value: float | None) -> float | None:
        if value is None:
            return None
        return round((value - 32.0) * 5.0 / 9.0, 4) if native_unit == "F" else value

    return {
        "schema_version": "wu_fast_current_capture_v1",
        "decision_influence": False,
        "source_status": status,
        "station": station,
        "local_date": local_date,
        "observed_at_utc": row.get("observed_at_utc"),
        "observed_local_time": row.get("observed_local_time"),
        "observation_age_minutes": (
            round(age_minutes, 3) if age_minutes is not None else None
        ),
        "native_unit": row.get("native_unit"),
        "temp_native": fnum(row.get("temp_native")),
        "temp_c": fnum(row.get("temp_c")),
        "temp_f": fnum(row.get("temp_f")),
        # WU's rolling 24-hour high is useful context, but it is not the
        # calendar-day maximum used by the temperature market.  Keep it
        # explicit so a downstream consumer cannot silently substitute it.
        "temp_max_24h_native": fnum(row.get("temp_max_24h_native")),
        "running_daily_max_native": running_native,
        "running_daily_max_c": native_to_c(running_native),
        "effective_running_daily_max_native": effective_running_native,
        "effective_running_daily_max_c": native_to_c(effective_running_native),
        "market_alignment_status": row.get("market_alignment_status"),
        "source": row.get("source"),
        "collector_sha256": row.get("collector_sha256"),
        "bucket_projection_status": "not_permitted",
        "settlement_role": "operational_observation_only",
    }


def load_us_guidance(paths: dict[str, Path]) -> dict[tuple[str, str], dict[str, Any]]:
    guidance: dict[tuple[str, str], dict[str, Any]] = {}
    for model, path in paths.items():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or payload.get("decision_influence") is not False:
            continue
        for row in payload.get("rows") if isinstance(payload.get("rows"), list) else []:
            if not isinstance(row, dict) or row.get("decision_influence") is not False:
                continue
            key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
            if key[0] and key[1]:
                guidance.setdefault(key, {})[model] = row
    return guidance


def weather_snapshot(target: dict[str, Any], states: dict[str, dict[str, Any]], captured_at: str, source_utc: str | None, us_official: dict[str, dict[str, Any]] | None = None, us_guidance: dict[tuple[str, str], dict[str, Any]] | None = None) -> dict[str, Any]:
    station = str(target.get("icao") or "").upper()
    state = states.get(station, {})
    metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
    day_max_source = (
        state.get("day_max_source_observation")
        if isinstance(state.get("day_max_source_observation"), dict)
        else metar
    )
    phase = state.get("last_day_state_info") if isinstance(state.get("last_day_state_info"), dict) else {}
    qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}
    captured = parse_time(captured_at)
    observed = metar_observation_time_utc(day_max_source, captured_at)
    official = (us_official or {}).get(station)
    official_aligned = bool(
        isinstance(official, dict)
        and str(official.get("local_date") or "")
        == str(target.get("local_date") or "")
    )
    official_observed = official_observation_time_utc(official, captured_at)
    date_aligned = str(state.get("date") or "") == str(target.get("local_date") or "")
    evidence_observed = (
        observed if date_aligned else official_observed if official_aligned else None
    )
    age_minutes = (
        (captured - evidence_observed).total_seconds() / 60
        if captured and evidence_observed
        else fnum(day_max_source.get("obs_age_min")) if date_aligned else None
    )
    # Keep the frozen v9 eligibility meaning unchanged: an official fallback
    # enriches the passport but does not turn a mismatched day-state fresh.
    fresh = bool(date_aligned and age_minutes is not None and -5 <= age_minutes <= 90)
    guidance = (us_guidance or {}).get((station, str(target.get("local_date") or "")))
    market_unit = str(target.get("market_unit") or "C").upper()
    current_c = fnum(day_max_source.get("temp_c")) if date_aligned else None
    observed_c = fnum(state.get("day_max")) if date_aligned else None
    official_c = fnum(official.get("freshest_temp_c")) if isinstance(official, dict) else None
    official_day_max_c = (
        fnum(official.get("day_max_c")) if official_aligned else None
    )
    # Immediately after a local-day reset the main state can briefly expose a
    # fresh current observation before day_max is initialized. A running
    # maximum can never be below a same-day current observation, so preserve
    # dimensional completeness with a monotonic floor instead of emitting a
    # missing native-F maximum.
    observed_floor = [
        value for value in (observed_c, current_c)
        if value is not None
    ]
    state_observed_c = max(observed_floor) if observed_floor else None
    if official_day_max_c is not None:
        observed_floor.append(official_day_max_c)
    elif official_aligned and official_c is not None:
        # Preserve the legacy observation-only fallback while the v3
        # collector state has not yet established a station-day maximum.
        observed_floor.append(official_c)
    observed_c = max(observed_floor) if observed_floor else None
    official_high_water_identity_complete = bool(
        official_aligned
        and official_day_max_c is not None
        and official.get("day_max_first_seen_status") == "PROVEN"
        and official.get("day_max_source_observation_id")
        and parse_time(official.get("day_max_observation_utc")) is not None
        and parse_time(official.get("day_max_first_seen_at_utc")) is not None
    )
    # AviationWeather exposes the precise T-group temperature (for example
    # 33.7 C), while the primary METAR day-state can retain the same report as
    # a rounded whole Celsius value (34.0 C).  Numeric equality is therefore
    # too strict for identity selection.  Treat the official row as the exact
    # high-water identity when both paths point at the very same observation
    # timestamp; this cannot substitute a later/adjacent observation merely
    # because it falls in the same Fahrenheit market bucket.
    state_high_water_observation = (
        state.get("day_max_source_observation")
        if isinstance(state.get("day_max_source_observation"), dict)
        else {}
    )
    official_matches_state_observation = bool(
        official_high_water_identity_complete
        and parse_time(official.get("day_max_observation_utc")) is not None
        and parse_time(state_high_water_observation.get("obs_dt")) is not None
        and parse_time(official.get("day_max_observation_utc"))
        == parse_time(state_high_water_observation.get("obs_dt"))
    )
    official_high_water_selected = bool(
        official_day_max_c is not None
        and observed_c is not None
        and (
            abs(official_day_max_c - observed_c) <= 1e-9
            or official_matches_state_observation
        )
        and (
            state_observed_c is None
            or official_day_max_c > state_observed_c + 1e-9
            or official_high_water_identity_complete
        )
    )
    official_high_water_proven = bool(
        official_high_water_selected and official_high_water_identity_complete
    )
    if official_high_water_proven:
        official_high_water_observed = parse_time(
            official.get("day_max_observation_utc")
        )
        official_high_water_first_seen = parse_time(
            official.get("day_max_first_seen_at_utc")
        )
        if not (
            official_high_water_observed
            and official_high_water_first_seen
            and captured
            and official_high_water_observed <= official_high_water_first_seen <= captured
        ):
            official_high_water_proven = False
    if official_high_water_proven:
        evidence_observed = official_high_water_observed
        age_minutes = (
            (captured - evidence_observed).total_seconds() / 60
            if captured and evidence_observed
            else None
        )
    # A daily maximum can arrive in a SPECI between two routine METARs.  A
    # later routine report may be cooler (for example after TSRA), but it
    # cannot erase the maximum already observed for this market day.
    max_semantic_key = str(state.get("last_max_alert_semantic_key") or "")
    max_confirmation = (
        "official" if "market_confirmed_max" in max_semantic_key else None
    )
    max_time_local = (
        str(state.get("day_max_time_local") or "") if date_aligned else ""
    )
    max_observation_id = None
    if observed_c is not None and max_time_local:
        max_observation_id = (
            f"{station}|{target.get('local_date')}|{observed_c:g}|{max_time_local}"
        )
    precision = None
    if isinstance(official, dict):
        freshest = str(official.get("freshest_source") or "")
        source_row = official.get("awc") if freshest == "aviationweather_metar" else official.get("nws") if freshest == "nws_madis_latest" else None
        if isinstance(source_row, dict):
            precision = source_row.get("temp_precision")
    wind_speed = first_number(metar.get("wind_speed_knots"), metar.get("wind_speed")) if date_aligned else None
    capture_local_time = station_local_iso(station, captured)
    observation_local_time = station_local_iso(station, evidence_observed)
    evidence_source = (
        official.get("day_max_source")
        if official_high_water_proven
        else day_max_source.get("source")
        if date_aligned and day_max_source.get("source")
        else official.get("freshest_source")
        if official_aligned and isinstance(official, dict)
        else None
    )
    return {
        "captured_with_book": True,
        "weather_snapshot_utc": captured_at,
        "source_snapshot_utc": source_utc,
        "date_aligned": date_aligned,
        "fresh": fresh,
        "observation_utc": evidence_observed.isoformat(timespec="seconds") if evidence_observed else None,
        "source_first_seen_at_utc": (
            official.get("day_max_first_seen_at_utc")
            if official_high_water_proven
            else None
            if official_high_water_selected
            else (
                state.get("day_max_source_first_seen_at")
                or state.get("last_good_metar_first_seen_at")
            ) if date_aligned else None
        ),
        "source_observation_id": (
            official.get("day_max_source_observation_id")
            if official_high_water_proven
            else None
            if official_high_water_selected
            else (
                state.get("day_max_source_observation_id")
                or state.get("last_good_metar_observation_id")
            ) if date_aligned else None
        ),
        "source_first_seen_status": (
            "PROVEN"
            if official_high_water_proven
            else "NO_EVIDENCE"
            if official_high_water_selected
            else (
                state.get("day_max_source_first_seen_status")
                or state.get("last_good_metar_first_seen_status")
            )
            if date_aligned else "NO_EVIDENCE"
        ),
        "observation_local_time": observation_local_time,
        "observation_age_minutes": round(age_minutes, 3) if age_minutes is not None else None,
        "current_temp_c": current_c,
        "observed_max_c": observed_c,
        "market_temperature_unit": market_unit,
        "current_temp_market_unit": c_to_market_unit(current_c, market_unit),
        "observed_max_market_unit": c_to_market_unit(observed_c, market_unit),
        "official_temp_c_precise": official_c,
        "official_day_max_c": official_day_max_c,
        "official_day_max_identity_status": (
            "PROVEN" if official_high_water_proven else "NO_EVIDENCE"
        ),
        "high_water_source_identity_required": official_high_water_selected,
        "official_temp_market_unit_precise": c_to_market_unit(official_c, market_unit),
        "official_temp_precision": precision,
        "temperature_conversion": {
            "source_unit": "C",
            "market_unit": market_unit,
            "formula": "C*9/5+32" if market_unit == "F" else "identity",
            "rounding": "none_before_bucket_comparison",
        },
        "observed_max_time_local": max_time_local or None,
        "observed_max_observation_id": max_observation_id,
        "observed_max_confirmation": max_confirmation,
        "observed_max_semantic_key": max_semantic_key or None,
        "day_state": phase.get("state") if date_aligned else None,
        "temperature_phase": phase.get("temperature_phase") if date_aligned else None,
        "time_of_day_phase": phase.get("time_of_day_phase") if date_aligned else None,
        "local_time": phase.get("local_time") or capture_local_time,
        "capture_local_time": capture_local_time,
        "station_timezone": ICAO_TIMEZONES.get(station),
        "remaining_gain_c": fnum(phase.get("remaining_gain")) if date_aligned else None,
        "closeout_mode": bool(phase.get("closeout_mode")) if date_aligned else None,
        "trading_bias": phase.get("trading_bias") if date_aligned else None,
        "phenomena": metar.get("phenomena") if date_aligned and isinstance(metar.get("phenomena"), list) else [],
        "cloud_cover_category": metar.get("cloud_cover_category") if date_aligned else None,
        "wind_speed_knots": wind_speed,
        "wind_gust_knots": first_number(metar.get("wind_gust_knots"), metar.get("wind_gust")) if date_aligned else None,
        "wind_direction_deg": wind_direction_degrees(
            metar.get("wind_direction_deg", metar.get("wind_dir")), wind_speed
        ) if date_aligned else None,
        "dewpoint_c": first_number(
            metar.get("dewpoint_c_precise"), metar.get("dewpoint_c"), metar.get("dew_point_c")
        ) if date_aligned else None,
        "source": evidence_source,
        "source_role": (
            "us_official_station_day_high_water"
            if official_high_water_proven
            else "us_official_station_day_high_water_unproven"
            if official_high_water_selected
            else "day_state_metar"
            if date_aligned and metar.get("source")
            else "us_official_fallback"
            if evidence_source
            else "unavailable"
        ),
        "source_quality_grade": qc.get("source_quality_grade") if date_aligned else None,
        "observation_trust_score": fnum(qc.get("observation_trust_score")) if date_aligned else None,
        "source_consistency_score": fnum(qc.get("source_consistency_score")) if date_aligned else None,
        "observation_preference": qc.get("observation_preference") if date_aligned else None,
        "verification_ready": bool(qc.get("verification_ready_flag")) if date_aligned else False,
        "wu_present": bool(qc.get("wu_present")) if date_aligned else False,
        "wu_age_minutes": fnum(qc.get("wu_age_min")) if date_aligned else None,
        "wu_metar_delta_c": fnum(qc.get("wu_metar_delta")) if date_aligned else None,
        "source_conflict_flags": qc.get("source_conflict_flags") if date_aligned and isinstance(qc.get("source_conflict_flags"), list) else [],
        "stale_flags": qc.get("stale_flags") if date_aligned and isinstance(qc.get("stale_flags"), list) else [],
        "us_official_sources": official if isinstance(official, dict) and str(official.get("local_date")) == str(target.get("local_date")) else None,
        "us_model_guidance_shadow": guidance if isinstance(guidance, dict) else None,
    }


def normalized_bucket_c(target: dict[str,Any]) -> float | None:
    value=fnum(target.get("bucket_c"))
    if value is None:return None
    return round((value-32)*5/9,4) if str(target.get("market_unit") or "C").upper()=="F" else value


def bucket_interval_c(target: dict[str, Any]) -> tuple[float | None, float | None] | None:
    """Return resolution boundaries for an exact/range bucket.

    A US label such as 92 with slug 92-93f resolves for either integer
    report, so its continuous interval is [91.5F, 93.5F), not a single 1F
    bucket around 92F.
    """
    label = str(target.get("bucket_label") or "").strip().lower()
    unit = str(target.get("market_unit") or "C").upper()
    value = fnum(target.get("bucket_c"))
    if value is None:
        return None
    # Forecasts are continuous, while the market resolves to a reported whole
    # degree. Include the half-degree rounding boundary for open-ended buckets.
    half_step = 0.5 if unit == "C" else 5.0 / 18.0
    normalized = normalized_bucket_c(target)
    if normalized is None:
        return None
    lower_tail = label.startswith(("<=", "<", "≤")) or "or below" in label
    upper_tail = label.startswith((">=", ">", "≥")) or "or higher" in label
    # Hong Kong resolves from HKO Absolute Daily Max reported to 0.1 C.  Its
    # integer labels are decimal ranges: 28 means [28.0, 29.0), not 28 +/- .5.
    hko_decimal_floor = (
        str(target.get("icao") or "").upper() == "HKO" and unit == "C"
    )
    if hko_decimal_floor:
        if lower_tail:
            return None, round(normalized + 1.0, 6)
        if upper_tail:
            return round(normalized, 6), None
        return round(normalized, 6), round(normalized + 1.0, 6)
    if lower_tail:
        return None, round(normalized + half_step, 6)
    if upper_tail:
        return round(normalized - half_step, 6), None
    low_reported = high_reported = value
    if unit == "F":
        slug = str(target.get("market_slug") or "").lower()
        match = re.search(r"-(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)f(?:-|$)", slug)
        if match:
            low_reported, high_reported = float(match.group(1)), float(match.group(2))
        low = (low_reported - 0.5 - 32.0) * 5.0 / 9.0
        high = (high_reported + 0.5 - 32.0) * 5.0 / 9.0
    else:
        low, high = low_reported - 0.5, high_reported + 0.5
    return round(low, 6), round(high, 6)


def bucket_interval_market_unit(target: dict[str, Any], interval_c: tuple[float | None, float | None] | None = None) -> dict[str, Any] | None:
    interval = interval_c if interval_c is not None else bucket_interval_c(target)
    if interval is None:
        return None
    unit = str(target.get("market_unit") or "C").upper()
    low, high = interval
    return {
        "low": c_to_market_unit(low, unit),
        "high": c_to_market_unit(high, unit),
        "unit": unit,
        "boundary_semantics": "low_inclusive_high_exclusive",
    }


def interval_contains(value: float, interval: tuple[float | None, float | None]) -> bool:
    low, high = interval
    return (low is None or value >= low) and (high is None or value < high)


def model_relation(tmax: float | None, strike: float | None, side: str, interval: tuple[float | None, float | None] | None = None) -> str:
    if tmax is None or strike is None:return "missing"
    supports_yes = interval_contains(tmax, interval) if interval else abs(tmax-strike)<0.5
    return "supports" if (supports_yes if side=="YES" else not supports_yes) else "against"


def exact_bucket_probability(values: list[float], strike_c: float | None, unit: str, interval: tuple[float | None, float | None] | None = None) -> dict[str, Any]:
    clean = [float(x) for x in values if x is not None]
    if len(clean) < 2 or strike_c is None:
        return {"status": "missing", "probability": None, "mean_c": None, "sigma_c": None}
    mean = sum(clean) / len(clean)
    disagreement = max(clean) - min(clean)
    sigma = max(0.75, disagreement, 0.5)
    lower = interval[0] if interval else strike_c - (0.5 if str(unit).upper() == "C" else 5.0 / 18.0)
    upper = interval[1] if interval else strike_c + (0.5 if str(unit).upper() == "C" else 5.0 / 18.0)
    half_width = (upper - lower) / 2.0 if lower is not None and upper is not None else None
    root2 = math.sqrt(2.0)
    cdf = lambda x: 0.5 * (1.0 + math.erf((x - mean) / (sigma * root2)))
    lower_cdf = 0.0 if lower is None else cdf(lower)
    upper_cdf = 1.0 if upper is None else cdf(upper)
    probability = max(0.0, min(1.0, upper_cdf - lower_cdf))
    return {"status": "shadow_proxy_uncalibrated", "probability": round(probability, 6), "mean_c": round(mean, 4), "sigma_c": round(sigma, 4), "half_width_c": None if half_width is None else round(half_width, 4), "interval_low_c": None if lower is None else round(lower, 4), "interval_high_c": None if upper is None else round(upper, 4), "model_count": len(clean)}


def cycle_age_hours(value: Any, reference: str) -> float | None:
    cycle, captured = parse_time(value), parse_time(reference)
    if not cycle or not captured:
        return None
    return round((captured - cycle).total_seconds() / 3600.0, 3)


def fresh_relation(tmax: float | None, strike: float | None, side: str, interval: tuple[float | None, float | None] | None, cycle_utc: Any, reference: str, max_age_hours: float = 18.0) -> tuple[str, float | None]:
    age = cycle_age_hours(cycle_utc, reference)
    if age is None:
        return ("missing" if tmax is None else "cycle_missing"), age
    if age < -1 or age > max_age_hours:
        return "stale", age
    return model_relation(tmax, strike, side, interval), age


def enrich_targets(
    targets: list[dict[str, Any]],
    *,
    hko_official_path: Path = HKO_OFFICIAL_SNAPSHOT,
    hko_archive_dir: Path = HKO_OFFICIAL_ARCHIVE_DIR,
    wu_history_path: Path = WU_HISTORY_SNAPSHOT,
    wu_fast_current_path: Path = WU_FAST_CURRENT_STATE,
    wu_intraday_settlement_path: Path = WU_INTRADAY_SETTLEMENT_STATE,
    event_source_contract_path: Path | None = EVENT_SOURCE_CONTRACT_PATH,
) -> list[dict[str, Any]]:
    ifs=latest_model(MODEL_DIR/"ifs_tmax_shadow.jsonl");aifs=latest_model(MODEL_DIR/"aifs_tmax_shadow.jsonl");herbie=latest_herbie(HERBIE_FUSION)
    hm=datetime.fromtimestamp(HERBIE_FUSION.stat().st_mtime,timezone.utc).replace(microsecond=0).isoformat() if HERBIE_FUSION.exists() else None
    states=overlay_source_first_seen_clocks(load_day_state(DAY_STATE), load_day_state(SOURCE_FIRST_SEEN_STATE)); official=load_us_official(US_OFFICIAL_SNAPSHOT); guidance=load_us_guidance(US_GUIDANCE_SNAPSHOTS); wu_history=load_wu_history_confirm(wu_history_path); wu_fast_current=load_wu_fast_current(wu_fast_current_path); wu_intraday_settlement=load_wu_intraday_settlement_observations(wu_intraday_settlement_path); weather_time=now_utc(); hko_by_date={}
    event_source_rows, event_source_input_status = load_event_source_contract_rows(
        event_source_contract_path
    )
    dm=datetime.fromtimestamp(DAY_STATE.stat().st_mtime,timezone.utc).replace(microsecond=0).isoformat() if DAY_STATE.exists() else None
    out=[]
    for target in targets:
        target = dict(target)
        if event_source_contract_path is not None:
            target["event_source_contract_required"] = True
            if event_source_input_status == "AVAILABLE":
                event_source_contract, event_source_match_status = (
                    exact_event_source_contract(target, event_source_rows)
                )
            else:
                event_source_contract, event_source_match_status = (
                    {}, event_source_input_status
                )
            target["event_source_contract"] = event_source_contract
            target["event_source_contract_match_status"] = (
                event_source_match_status
            )
            target["event_source_contract_path"] = str(
                event_source_contract_path
            )
        key=(str(target.get("icao") or "").upper(),str(target.get("local_date") or ""));strike=normalized_bucket_c(target);interval=bucket_interval_c(target);side=str(target.get("side") or "").upper();i,a,h=ifs.get(key,{}),aifs.get(key,{}),herbie.get(key,{})
        iv,av,hv=fnum(i.get("tmax_c")),fnum(a.get("tmax_c")),fnum(h.get("adjusted_tmax_c"))
        herbie_decision_influence = h.get("decision_influence") is True
        probability_values = [x for x in (iv, av) if x is not None]
        if herbie_decision_influence and hv is not None:
            probability_values.append(hv)
        probability = exact_bucket_probability(probability_values, strike, str(target.get("market_unit") or "C"), interval)
        ir,ia=fresh_relation(iv,strike,side,interval,i.get("cycle_utc"),weather_time); ar,aa=fresh_relation(av,strike,side,interval,a.get("cycle_utc"),weather_time); hr,ha=fresh_relation(hv,strike,side,interval,h.get("cycle_utc"),weather_time)
        interval_payload=None if not interval else {"low":interval[0],"high":interval[1]}
        native_interval = bucket_interval_market_unit(target, interval)
        features={"captured_with_book":True,"bucket_interval_c":interval_payload,"exact_bucket_probability":probability,"ifs":{"tmax_c":iv,"relation":ir,"cycle_age_hours":ia,"cycle_utc":i.get("cycle_utc"),"generated_at_utc":i.get("generated_at_utc"),"coverage_status":i.get("coverage_status"),"full_day_coverage":i.get("full_day_coverage"),"first_local_hour":i.get("first_local_hour"),"last_local_hour":i.get("last_local_hour"),"lead_count":i.get("lead_count")},"aifs":{"tmax_c":av,"relation":ar,"cycle_age_hours":aa,"cycle_utc":a.get("cycle_utc"),"generated_at_utc":a.get("generated_at_utc"),"coverage_status":a.get("coverage_status"),"full_day_coverage":a.get("full_day_coverage"),"first_local_hour":a.get("first_local_hour"),"last_local_hour":a.get("last_local_hour"),"lead_count":a.get("lead_count")},"herbie":{"adjusted_tmax_c":hv,"relation":hr,"cycle_age_hours":ha,"cycle_utc":h.get("cycle_utc"),"source_snapshot_utc":hm,"fusion_status":h.get("fusion_status"),"decision_influence":herbie_decision_influence,"bias_truth_policy":h.get("bias_truth_policy")}}
        facts = weather_snapshot(target,states,weather_time,dm,official,guidance)
        facts["wu_fast_current"] = wu_fast_current_snapshot(
            key[0], key[1], wu_fast_current, weather_time
        )
        facts["wu_intraday_settlement_station_observation"] = (
            wu_intraday_settlement_snapshot(
                key[0], key[1], str(target.get("market_unit") or "C"),
                wu_intraday_settlement, weather_time,
            )
        )
        if key[0] == "HKO":
            if key[1] not in hko_by_date:
                hko_by_date[key[1]] = load_hko_official_for_market_date(
                    hko_official_path,
                    hko_archive_dir,
                    key[1],
                    reference_utc=weather_time,
                )
            facts = apply_hko_official_weather(
                facts,
                station="HKO",
                market_date=key[1],
                official_payload=hko_by_date[key[1]],
                reference_utc=weather_time,
            )
        source_state = dict(states.get(key[0], {}))
        if key[0] in wu_history:
            source_state["last_wu_history_confirm"] = wu_history[key[0]]
        facts["market_source_contract_v10"] = build_weather_market_source_contract(
            target,
            source_state,
            facts,
            interval_market_unit=native_interval,
            captured_at_utc=weather_time,
        )
        out.append({**target,"bucket_c_normalized":strike,"bucket_interval_c":interval_payload,"bucket_interval_market_unit":native_interval,"model_features":features,"weather_facts":facts})
    return out


def fetch(target: dict[str, Any], timeout: float) -> dict[str, Any]:
    token = str(target["token_id"])
    url = "https://clob.polymarket.com/book?token_id=" + urllib.parse.quote(token, safe="")
    started = datetime.now(timezone.utc)
    if market_day_elapsed(target, started):
        started_text = causal_clock_utc(started)
        return {
            **target,
            "request_started_at_utc": started_text,
            "received_at_utc": started_text,
            "captured_at_utc": started_text,
            "request_duration_ms": 0.0,
            "fetch_status": "market_day_elapsed",
            "market_availability_reason": "station_local_date_has_advanced",
            "error": "",
            "best_ask": None,
            "best_bid": None,
            "spread": None,
            "ask_depth_usd": 0.0,
            "bid_depth_usd": 0.0,
            "asks_top": [],
            "bids_top": [],
            "fill_1usd": {
                "fully_filled": False,
                "avg_price": None,
                "shares": 0.0,
                "cost_usd": 0.0,
            },
            "book_timestamp": None,
            "book_hash": None,
        }
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "PolymeteoLadderCapture/1.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        received = datetime.now(timezone.utc)
        asks, bids = levels(payload.get("asks")), levels(payload.get("bids"), reverse=True)
        fill = simulate_one_dollar(asks)
        started_text = causal_clock_utc(started)
        received_text = causal_clock_utc(received)
        return {**target, "request_started_at_utc": started_text, "received_at_utc": received_text, "captured_at_utc": received_text, "request_duration_ms": round((received - started).total_seconds() * 1000, 3), "fetch_status": "ok", "error": "", "best_ask": asks[0]["price"] if asks else None, "best_bid": bids[0]["price"] if bids else None, "spread": round(asks[0]["price"] - bids[0]["price"], 8) if asks and bids else None, "ask_depth_usd": round(sum(x["price"] * x["size"] for x in asks), 6), "bid_depth_usd": round(sum(x["price"] * x["size"] for x in bids), 6), "asks_top": asks[:10], "bids_top": bids[:10], "fill_1usd": fill, "book_timestamp": payload.get("timestamp"), "book_hash": payload.get("hash"), "order_min_size": payload.get("min_order_size"), "min_tick": payload.get("tick_size"), "book_asset_id": payload.get("asset_id"), "book_market": payload.get("market")}
    except Exception as exc:
        received = datetime.now(timezone.utc)
        started_text = causal_clock_utc(started)
        received_text = causal_clock_utc(received)
        return {**target, "request_started_at_utc": started_text, "received_at_utc": received_text, "captured_at_utc": received_text, "request_duration_ms": round((received - started).total_seconds() * 1000, 3), "fetch_status": "error", "error": f"{type(exc).__name__}: {exc}", "best_ask": None, "best_bid": None, "spread": None, "ask_depth_usd": 0.0, "bid_depth_usd": 0.0, "asks_top": [], "bids_top": [], "fill_1usd": {"fully_filled": False, "avg_price": None, "shares": 0.0, "cost_usd": 0.0}, "book_timestamp": None, "book_hash": None}


def evidence_status(row: dict[str, Any]) -> dict[str, Any]:
    """Describe evidence availability without filtering or inventing values."""

    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    market_contract = (
        weather.get("market_source_contract_v10")
        if isinstance(weather.get("market_source_contract_v10"), dict)
        else {}
    )
    physical_state = (
        market_contract.get("physical_bucket_state")
        if isinstance(market_contract.get("physical_bucket_state"), dict)
        else {}
    )
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    required = (
        "capture_generation_id",
        "captured_at_utc",
        "fetch_status",
        "best_ask",
        "best_bid",
        "ask_depth_usd",
        "bid_depth_usd",
        "asks_top",
        "bids_top",
        "spread",
        "fill_1usd",
        "book_timestamp",
        "book_hash",
        "weather_facts",
    )
    missing_structure = [field for field in required if field not in row]
    has_ask = row.get("best_ask") is not None
    has_bid = row.get("best_bid") is not None
    if has_ask and has_bid:
        market_status = "two_sided"
    elif has_ask:
        market_status = "ask_only"
    elif has_bid:
        market_status = "bid_only"
    else:
        market_status = "book_unavailable"
    weather_status = str(weather.get("source_status") or "")
    if not weather_status:
        if weather.get("source"):
            weather_status = "available"
        elif weather.get("date_aligned") is not True:
            weather_status = "date_misaligned"
        else:
            weather_status = "source_missing"
    observation_time_status = (
        "available" if weather.get("observation_utc") else "source_missing"
    )
    return {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "decision_influence": False,
        "structure_complete": not missing_structure,
        "missing_structure_fields": missing_structure,
        "market_status": market_status,
        "spread_status": "available" if row.get("spread") is not None else "unavailable",
        "entry_fill_status": "executable" if fill.get("fully_filled") is True else "unavailable",
        "weather_source_status": weather_status,
        "observation_time_status": observation_time_status,
        "market_source_contract_status": (
            str(market_contract.get("source_status") or "source_missing")
        ),
        "physical_bucket_state": (
            str(physical_state.get("state") or "source_missing")
        ),
        "market_source_contract_decision_influence": market_contract.get(
            "decision_influence"
        ),
    }


def add_generation_metadata(
    rows: list[dict[str, Any]],
    *,
    generation_id: str,
    builder_sha256: str,
) -> None:
    """Bind weather and every market book to one capture generation."""

    for row in rows:
        row["capture_schema_version"] = CAPTURE_SCHEMA_VERSION
        row["capture_generation_id"] = generation_id
        row["evidence_builder_sha256"] = builder_sha256
        weather = row.get("weather_facts")
        if not isinstance(weather, dict):
            weather = {}
            row["weather_facts"] = weather
        weather["capture_schema_version"] = CAPTURE_SCHEMA_VERSION
        weather["capture_generation_id"] = generation_id
        weather["evidence_builder_sha256"] = builder_sha256
        wu_fast = weather.get("wu_fast_current")
        if isinstance(wu_fast, dict):
            wu_fast["captured_with_book"] = True
            wu_fast["capture_generation_id"] = generation_id
            wu_fast["evidence_builder_sha256"] = builder_sha256
        wu_intraday = weather.get(
            "wu_intraday_settlement_station_observation"
        )
        if isinstance(wu_intraday, dict):
            wu_intraday["captured_with_book"] = True
            wu_intraday["capture_generation_id"] = generation_id
            wu_intraday["evidence_builder_sha256"] = builder_sha256
        market_contract = weather.get("market_source_contract_v10")
        if isinstance(market_contract, dict):
            contract_intraday = market_contract.get(
                "wu_intraday_settlement_station_observation"
            )
            if isinstance(contract_intraday, dict):
                contract_intraday["captured_with_book"] = True
                contract_intraday["capture_generation_id"] = generation_id
                contract_intraday["evidence_builder_sha256"] = builder_sha256
            provenance = market_contract.get("source_provenance")
            if isinstance(provenance, dict):
                provenance_intraday = provenance.get(
                    "wu_intraday_settlement_station_observation"
                )
                if isinstance(provenance_intraday, dict):
                    provenance_intraday["captured_with_book"] = True
                    provenance_intraday["capture_generation_id"] = generation_id
                    provenance_intraday["evidence_builder_sha256"] = builder_sha256
        weather["source_status"] = (
            "official_fallback_available"
            if weather.get("source_role") == "us_official_fallback"
            else "available"
            if weather.get("source")
            else "date_misaligned"
            if weather.get("date_aligned") is not True
            else "source_missing"
        )
        weather["observation_time_status"] = (
            "available" if weather.get("observation_utc") else "source_missing"
        )
        row["execution_cost_observation"] = {
            "decision_influence": False,
            "stake_usd": 1.0,
            "gross_book_cost_usd": (row.get("fill_1usd") or {}).get("cost_usd"),
            "fee_rate": None,
            "fee_usd": None,
            "fee_status": "applied_by_versioned_paper_contract",
        }
        row["evidence_status"] = evidence_status(row)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            journal_row = compact_journal_row(row)
            handle.write(
                json.dumps(journal_row, ensure_ascii=False, sort_keys=True) + "\n"
            )


def journal_heartbeat_cycles() -> int:
    """Bound full-journal resync cadence without changing five-minute latest snapshots."""
    raw = os.getenv("WEATHER_LADDER_HEARTBEAT_CYCLES", "12")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 12
    return max(12, min(value, 288))


INTRADAY_JOURNAL_PROOF_PATH = (
    "weather_facts.market_source_contract_v10."
    "wu_intraday_settlement_station_observation"
)


def intraday_proof_fingerprint(proof: dict[str, Any]) -> str:
    raw = json.dumps(
        proof,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def compact_journal_row(row: dict[str, Any]) -> dict[str, Any]:
    """Drop duplicate intraday proof copies from the append-only journal.

    The complete current snapshot and in-memory row are deliberately left
    untouched.  The authoritative source-contract copy is retained because
    the atomic passport reads that exact path.  A duplicate is removed only
    when it is value-identical to the authoritative proof; divergent evidence
    remains fully visible and therefore fails closed downstream.
    """

    compacted = dict(row)
    source_weather = row.get("weather_facts")
    if not isinstance(source_weather, dict):
        return compacted
    weather = dict(source_weather)
    compacted["weather_facts"] = weather

    source_contract = source_weather.get("market_source_contract_v10")
    if not isinstance(source_contract, dict):
        return compacted
    contract = dict(source_contract)
    weather["market_source_contract_v10"] = contract

    authoritative = source_contract.get(
        "wu_intraday_settlement_station_observation"
    )
    if not isinstance(authoritative, dict):
        return compacted

    removed = 0
    direct = source_weather.get("wu_intraday_settlement_station_observation")
    if isinstance(direct, dict) and direct == authoritative:
        weather.pop("wu_intraday_settlement_station_observation", None)
        removed += 1

    source_provenance = source_contract.get("source_provenance")
    if isinstance(source_provenance, dict):
        provenance = dict(source_provenance)
        provenance_intraday = source_provenance.get(
            "wu_intraday_settlement_station_observation"
        )
        if isinstance(provenance_intraday, dict) and provenance_intraday == authoritative:
            provenance.pop("wu_intraday_settlement_station_observation", None)
            removed += 1
        contract["source_provenance"] = provenance

    if removed:
        weather["wu_intraday_settlement_station_observation_ref"] = {
            "schema_version": "wu_intraday_journal_proof_ref_v1",
            "authoritative_path": INTRADAY_JOURNAL_PROOF_PATH,
            "sha256": intraday_proof_fingerprint(authoritative),
            "duplicate_copies_removed": removed,
            "decision_influence": False,
        }
    return compacted


def atomic_json(path: Path, payload: dict[str, Any], *, compact: bool = False) -> None:
    """Publish JSON by same-directory replace so readers never see half a file."""

    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(
                payload,
                stream,
                ensure_ascii=False,
                indent=None if compact else 2,
                separators=(",", ":") if compact else None,
            )
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_latest_snapshot(
    path: Path,
    rows: list[dict[str, Any]],
    captured_at: str,
    *,
    generation_id: str | None = None,
    builder_sha256: str | None = None,
) -> None:
    """Publish one complete capture generation for downstream paper layers."""
    atomic_json(
        path,
        {
            "schema_version": LATEST_SCHEMA_VERSION,
            "captured_at_utc": captured_at,
            "capture_generation_id": generation_id,
            "evidence_builder_sha256": builder_sha256,
            "row_count": len(rows),
            "safety": {
                "paper_only": True,
                "live_enabled": False,
                "orders_sent": False,
                "telegram_sent": False,
                "risk_changed": False,
            },
            "rows": rows,
        },
        compact=True,
    )


def write_weather_latest_snapshot(
    path: Path,
    rows: list[dict[str, Any]],
    captured_at: str,
    *,
    generation_id: str | None = None,
    builder_sha256: str | None = None,
) -> None:
    """Publish one compact weather row per station/day.

    The complete books remain in ``latest.json`` and the append-only journal.
    This sidecar only prevents weather-only consumers from materialising the
    many repeated order-book rows in memory.
    """

    peak_weather_fields = (
        "date_aligned",
        "source",
        "source_role",
        "source_status",
        "observation_utc",
        "current_temp_c",
        "observed_max_c",
        "hko_current_temp_c",
        "hko_running_daily_max_c",
        "aviation_source_reported_running_daily_max_c",
        "aviation_retained_station_day_high_water_c",
        "same_station_aviation_high_water_evidence",
        "temperature_phase",
        "remaining_gain_c",
        "cloud_change_signal",
        "precip_mm_h",
        "recent_precipitation_60m",
        "sea_breeze_arrived",
        "cold_advection",
    )

    def peak_weather_facts(source: dict[str, Any]) -> dict[str, Any]:
        compact = {key: source.get(key) for key in peak_weather_fields}
        contract = source.get("market_source_contract_v10")
        if isinstance(contract, dict):
            compact["market_source_contract_v10"] = {
                "date_aligned": contract.get("date_aligned"),
                "source_observed_at_utc": contract.get(
                    "source_observed_at_utc"
                ),
            }
        return compact

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    variants: dict[tuple[str, str], set[str]] = {}
    source_counts: dict[tuple[str, str], int] = {}
    interval_rosters: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for row in rows:
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        facts = row.get("weather_facts")
        if not station or not local_date or not isinstance(facts, dict):
            continue
        key = (station, local_date)
        source_counts[key] = source_counts.get(key, 0) + 1
        if str(row.get("side") or "").upper() == "YES" and row.get("token_id"):
            interval = row.get("bucket_interval_c")
            if isinstance(interval, dict):
                interval_rosters.setdefault(key, {})[str(row.get("token_id"))] = {
                    "side": "YES",
                    "bucket_label": row.get("bucket_label"),
                    "bucket_market_unit": row.get("bucket_c"),
                    "bucket_interval_c": {
                        "low": interval.get("low"),
                        "high": interval.get("high"),
                    },
                    "token_id": row.get("token_id"),
                    "condition_id": row.get("condition_id"),
                    "market_slug": row.get("market_slug"),
                }
        compact_facts = peak_weather_facts(facts)
        facts_text = json.dumps(
            compact_facts,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        variants.setdefault(key, set()).add(
            hashlib.sha256(facts_text.encode("utf-8")).hexdigest()
        )
        candidate = {
            "icao": station,
            "city": row.get("city") or station,
            "local_date": local_date,
            "captured_at_utc": row.get("captured_at_utc") or captured_at,
            "capture_generation_id": (
                row.get("capture_generation_id") or generation_id
            ),
            "weather_facts": compact_facts,
        }
        previous = grouped.get(key)
        candidate_score = sum(
            value is not None for value in compact_facts.values()
        )
        previous_facts = previous.get("weather_facts") if previous else {}
        previous_score = sum(
            value is not None for value in previous_facts.values()
        )
        if previous is None or candidate_score > previous_score:
            grouped[key] = candidate

    compact_rows = []
    for key in sorted(grouped):
        compact_rows.append(
            {
                **grouped[key],
                "source_row_count": source_counts[key],
                "weather_variant_count": len(variants[key]),
                "weather_variant_hashes": sorted(variants[key]),
                "market_interval_roster": sorted(
                    interval_rosters.get(key, {}).values(),
                    key=lambda item: (
                        item["bucket_interval_c"]["low"] is not None,
                        item["bucket_interval_c"]["low"]
                        if item["bucket_interval_c"]["low"] is not None else -999.0,
                    ),
                ),
                "decision_influence": False,
            }
        )
    atomic_json(
        path,
        {
            "schema_version": "temperature_ladder_weather_latest_v1",
            "captured_at_utc": captured_at,
            "capture_generation_id": generation_id,
            "evidence_builder_sha256": builder_sha256,
            "row_count": len(compact_rows),
            "source_full_snapshot": "latest.json",
            "observations_preserved_in_full_snapshot": True,
            "safety": {
                "paper_only": True,
                "decision_influence": False,
                "live_enabled": False,
                "orders_sent": False,
                "telegram_sent": False,
                "risk_changed": False,
            },
            "rows": compact_rows,
        },
        compact=True,
    )


def write_active_source_targets(
    path: Path,
    rows: list[dict[str, Any]],
    captured_at: str,
    *,
    generation_id: str,
) -> None:
    """Publish a compact station/day inventory for bounded source rotation."""

    targets: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not station or not local_date:
            continue
        targets.setdefault(
            (station, local_date),
            {
                "station": station,
                "city": row.get("city") or station,
                "date": local_date,
                "event_slug": row.get("event_slug"),
                "market_unit": row.get("market_unit"),
                "market_timing_status": "source_coverage",
            },
        )
    atomic_json(
        path,
        {
            "schema_version": "active_weather_source_targets_v1",
            "captured_at_utc": captured_at,
            "capture_generation_id": generation_id,
            "target_count": len(targets),
            "targets": [targets[key] for key in sorted(targets)],
            "safety": {
                "paper_only": True,
                "orders_sent": False,
                "telegram_sent": False,
                "risk_changed": False,
            },
        },
        compact=True,
    )


def read_state(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def enforce_monotonic_market_max(
    rows: list[dict[str, Any]],
    previous_by_case: dict[str, Any],
) -> dict[str, float]:
    """Keep a same-day running maximum monotonic without hiding revisions.

    Missing sources remain missing.  If a source later reports a lower maximum,
    both the lower revision and the retained high-water mark are recorded.
    """

    updated = {
        str(key): float(value)
        for key, value in previous_by_case.items()
        if fnum(value) is not None
    }
    for row in rows:
        facts = row.get("weather_facts") or {}
        contract = facts.get("market_source_contract_v10") or {}
        if not isinstance(contract, dict):
            continue
        if contract.get("date_aligned") is not True:
            # Preserve the mismatched source in the passport, but never seed
            # another local day's high-water mark from it.
            continue
        case_key = f"{str(row.get('icao') or '').upper()}|{row.get('local_date')}"
        reported_c = fnum(contract.get("market_running_daily_max_c"))
        if reported_c is None:
            continue
        previous_c = fnum(updated.get(case_key))
        operational_c = fnum(contract.get("operational_running_daily_max_c"))
        history_c = fnum(contract.get("official_history_running_daily_max_c"))
        history_finalized = contract.get("official_history_finalized") is True
        station_day_consensus = bool(
            operational_c is not None
            and abs(operational_c - reported_c) < 1e-9
            and (
                history_c is None
                or abs(history_c - reported_c) < 1e-9
                or not history_finalized
            )
        )
        station_day_revision = bool(
            previous_c is not None
            and reported_c < previous_c
            and station_day_consensus
            and str(contract.get("market_reference_source") or "").startswith("wu_")
        )
        retained_c = (
            reported_c
            if station_day_revision
            else max(reported_c, previous_c)
            if previous_c is not None
            else reported_c
        )
        if station_day_revision:
            contract["superseded_running_daily_max_c"] = previous_c
            contract["monotonic_max_status"] = (
                "authoritative_station_day_revision_accepted"
            )
            contract["station_day_revision_evidence"] = {
                "operational_running_daily_max_c": operational_c,
                "official_history_running_daily_max_c": history_c,
                "official_history_finalized": history_finalized,
                "rolling_24h_decision_influence": False,
                "metar_decision_influence": False,
            }
        if retained_c > reported_c:
            contract["source_reported_running_daily_max_c"] = reported_c
            contract["market_running_daily_max_c"] = retained_c
            if contract.get("market_final_daily_max_c") is None:
                contract["market_reference_max_c"] = retained_c
                unit = str(contract.get("market_temperature_unit") or row.get("market_unit") or "C").upper()
                retained_market = c_to_market_unit(retained_c, unit)
                contract["market_reference_max_market_unit"] = retained_market
                interval = row.get("bucket_interval_market_unit") or {}
                contract["physical_bucket_state"] = classify_physical_bucket_state(
                    retained_market,
                    low=interval.get("low"),
                    high=interval.get("high"),
                    date_aligned=contract.get("date_aligned") is True,
                    source_status=str(contract.get("source_status") or ""),
                )
            contract["monotonic_max_status"] = "lower_source_revision_retained_as_observation"
        elif not station_day_revision:
            contract["monotonic_max_status"] = "monotonic"
        updated[case_key] = retained_c
    return updated


def enforce_monotonic_aviation_max(
    rows: list[dict[str, Any]],
    previous_by_case: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Retain causal same-station/day METAR high-water before atomic publish.

    ``weather_snapshot`` exposes the raw current observation and the primary
    day-state maximum.  For WU-backed markets the latter can legitimately be
    lower than a newly observed METAR temperature, so the per-cycle legacy
    ``observed_max_c`` can fall again when the next METAR is cooler.  Keep that
    raw lower observation, but never relabel it as a decreasing aviation
    running maximum.  This is evidence-only and does not alter the official
    WU/HKO settlement maximum.
    """

    updated: dict[str, dict[str, Any]] = {}
    for key, value in previous_by_case.items():
        key_station, _, key_date = str(key).partition("|")
        key_station = key_station.upper()
        if not key_station or not key_date or key_station == "HKO":
            continue
        if isinstance(value, dict):
            high_water = fnum(value.get("retained_station_day_high_water_c"))
            value_station = str(value.get("station") or key_station).upper()
            value_date = str(value.get("local_date") or key_date)
            if (
                high_water is not None
                and value_station == key_station
                and value_date == key_date
            ):
                updated[str(key)] = dict(value)
        else:
            high_water = fnum(value)
            if high_water is not None:
                updated[str(key)] = {
                    "schema_version": "aviation_station_day_high_water_state_v1",
                    "status": "NO_EVIDENCE",
                    "reason": "legacy_numeric_state_has_no_causal_timestamp",
                    "station": key_station,
                    "local_date": key_date,
                    "retained_station_day_high_water_c": high_water,
                    "migration_source": "legacy_numeric_state",
                    "decision_influence": False,
                    "physical_pass_guard_influence": False,
                    "positive_selection_influence": False,
                }

    for row in rows:
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        facts = row.get("weather_facts")
        facts = facts if isinstance(facts, dict) else {}
        contract = facts.get("market_source_contract_v10")
        contract = contract if isinstance(contract, dict) else {}
        context = contract.get("aviation_context")
        context = context if isinstance(context, dict) else {}
        aviation_station = str(context.get("station") or "").upper()
        settlement_station = str(
            contract.get("settlement_station") or ""
        ).upper()
        market_station = str(contract.get("market_station") or "").upper()
        reported_c = fnum(context.get("running_daily_max_c"))
        current_c = fnum(context.get("current_temp_c"))
        capture_time = parse_time(facts.get("weather_snapshot_utc"))
        observation_time = parse_time(context.get("observation_utc"))
        observation_local = station_local_iso(station, observation_time)
        observation_local_date = (
            observation_local[:10] if observation_local else None
        )
        key = f"{station}|{local_date}"
        prior = updated.get(key) if isinstance(updated.get(key), dict) else {}
        prior_sequence = (
            prior.get("recent_observations_c")
            if isinstance(prior.get("recent_observations_c"), list) else []
        )
        prior_high_water_candidate = fnum(
            prior.get("retained_station_day_high_water_c")
        )
        prior_high_water_time = parse_time(
            prior.get("high_water_observation_utc")
        )
        prior_high_water_local = station_local_iso(
            station, prior_high_water_time
        )
        prior_high_water_local_date = (
            prior_high_water_local[:10] if prior_high_water_local else None
        )
        prior_is_causal = bool(
            prior_high_water_candidate is not None
            and str(prior.get("station") or "").upper() == station
            and str(prior.get("local_date") or "") == local_date
            and prior.get("physical_pass_guard_influence") is True
            and prior.get("positive_selection_influence") is False
            and prior_high_water_time is not None
            and capture_time is not None
            and prior_high_water_time <= capture_time
            and prior_high_water_local_date == local_date
        )
        prior_high_water = (
            prior_high_water_candidate if prior_is_causal else None
        )
        prior_rejection_reason = None
        if prior_high_water_candidate is not None and not prior_is_causal:
            if prior.get("physical_pass_guard_influence") is not True:
                prior_rejection_reason = "prior_state_not_authorized_for_physical_guard"
            elif prior_high_water_time is None:
                prior_rejection_reason = "prior_high_water_time_missing"
            elif capture_time is None:
                prior_rejection_reason = "capture_time_missing"
            elif prior_high_water_time > capture_time:
                prior_rejection_reason = "prior_high_water_after_capture"
            elif prior_high_water_local_date != local_date:
                prior_rejection_reason = "prior_high_water_local_date_mismatch"
            else:
                prior_rejection_reason = "prior_station_day_identity_mismatch"

        rejection_reason = None
        if station == "HKO":
            rejection_reason = "hko_uses_dedicated_official_source_contract"
        elif not station or not local_date:
            rejection_reason = "station_or_local_date_missing"
        elif (
            aviation_station != station
            or settlement_station != station
            or market_station != station
        ):
            rejection_reason = "aviation_station_identity_mismatch"
        elif contract.get("date_aligned") is not True:
            rejection_reason = "source_contract_date_mismatch"
        elif observation_time is None:
            rejection_reason = "aviation_observation_time_missing"
        elif observation_local_date != local_date:
            rejection_reason = "aviation_observation_local_date_mismatch"
        elif capture_time is None:
            rejection_reason = "capture_time_missing"
        elif observation_time > capture_time:
            rejection_reason = "aviation_observation_after_capture"
        elif reported_c is None and current_c is None:
            rejection_reason = "aviation_temperature_missing"

        if rejection_reason is not None:
            evidence = {
                "schema_version": "aviation_station_day_high_water_v1",
                "status": "NO_EVIDENCE",
                "reason": rejection_reason,
                "station": station or None,
                "settlement_station": settlement_station or None,
                "market_station": market_station or None,
                "aviation_station": aviation_station or None,
                "local_date": local_date or None,
                "observation_local_date": observation_local_date,
                "observation_utc": context.get("observation_utc"),
                "capture_utc": facts.get("weather_snapshot_utc"),
                "raw_current_temp_c": current_c,
                "source_reported_running_daily_max_c": reported_c,
                "retained_station_day_high_water_c": prior_high_water,
                "quarantined_prior_high_water_c": (
                    prior_high_water_candidate
                    if prior_rejection_reason is not None else None
                ),
                "prior_state_rejection_reason": prior_rejection_reason,
                "raw_observation_retained": True,
                "all_observations_retained": True,
                "decision_influence": False,
                "physical_pass_guard_influence": False,
                "positive_selection_influence": False,
            }
            context["station_day_high_water_evidence"] = evidence
            facts["same_station_aviation_high_water_evidence"] = evidence
            continue

        raw_values = [
            value for value in (reported_c, current_c) if value is not None
        ]
        source_reported = max(raw_values)
        retained = (
            max(source_reported, prior_high_water)
            if prior_high_water is not None else source_reported
        )
        regression = bool(
            prior_high_water is not None
            and source_reported < prior_high_water - 1e-9
        )
        current_matches_retained_observation = bool(
            prior_high_water is not None
            and abs(source_reported - prior_high_water) <= 1e-9
            and context.get("observation_utc")
            and context.get("observation_utc")
            == prior.get("high_water_observation_utc")
        )
        enrich_missing_prior_clock = bool(
            current_matches_retained_observation
            and not prior.get("high_water_first_seen_at_utc")
            and not prior.get("high_water_source_observation_id")
            and context.get("source_first_seen_status") == "PROVEN"
        )
        exact_identity_required = (
            context.get("high_water_source_identity_required") is True
        )
        context_first_seen_time = parse_time(
            context.get("source_first_seen_at_utc")
        )
        # A precise official row can arrive after a rounded day-state already
        # retained the same numeric high water.  When the exact identity is
        # explicitly required, allow the later equal-temperature observation
        # to replace an invalid/legacy clock with a complete conservative
        # receipt.  This is identity enrichment only: ``retained`` does not
        # advance, so it cannot manufacture a new reached step.
        refresh_exact_prior_identity = bool(
            exact_identity_required
            and prior_high_water is not None
            and abs(source_reported - prior_high_water) <= 1e-9
            and context.get("source_first_seen_status") == "PROVEN"
            and context.get("source_observation_id")
            and observation_time is not None
            and context_first_seen_time is not None
            and capture_time is not None
            and observation_time <= context_first_seen_time <= capture_time
        )
        high_water_observation_utc = (
            context.get("observation_utc")
            if (
                prior_high_water is None
                or source_reported > prior_high_water
                or refresh_exact_prior_identity
            )
            else prior.get("high_water_observation_utc")
        )
        high_water_first_seen_at_utc = (
            context.get("source_first_seen_at_utc")
            if (
                prior_high_water is None
                or source_reported > prior_high_water
                or enrich_missing_prior_clock
                or refresh_exact_prior_identity
            )
            else prior.get("high_water_first_seen_at_utc")
        )
        high_water_source_observation_id = (
            context.get("source_observation_id")
            if (
                prior_high_water is None
                or source_reported > prior_high_water
                or enrich_missing_prior_clock
                or refresh_exact_prior_identity
            )
            else prior.get("high_water_source_observation_id")
        )
        first_seen_time = parse_time(high_water_first_seen_at_utc)
        first_seen_status = (
            "PROVEN"
            if observation_time is not None
            and first_seen_time is not None
            and capture_time is not None
            and observation_time <= first_seen_time <= capture_time
            and high_water_source_observation_id
            else "NO_EVIDENCE"
        )
        evidence_status = (
            "NO_EVIDENCE"
            if regression or (exact_identity_required and first_seen_status != "PROVEN")
            else "PROVEN"
        )
        evidence = {
            "schema_version": "aviation_station_day_high_water_v1",
            "status": evidence_status,
            "reason": (
                "lower_source_observation_retained_below_station_day_high_water"
                if regression
                else "high_water_source_identity_unproven"
                if exact_identity_required and first_seen_status != "PROVEN"
                else "same_station_day_high_water_monotonic"
            ),
            "station": station,
            "settlement_station": settlement_station,
            "market_station": market_station,
            "aviation_station": aviation_station,
            "local_date": local_date,
            "observation_local_date": observation_local_date,
            "observation_utc": context.get("observation_utc"),
            "capture_utc": facts.get("weather_snapshot_utc"),
            "raw_current_temp_c": current_c,
            "source_reported_running_daily_max_c": source_reported,
            "previous_station_day_high_water_c": prior_high_water,
            "quarantined_prior_high_water_c": (
                prior_high_water_candidate
                if prior_rejection_reason is not None else None
            ),
            "prior_state_rejection_reason": prior_rejection_reason,
            "retained_station_day_high_water_c": retained,
            "high_water_observation_utc": high_water_observation_utc,
            "high_water_first_seen_at_utc": high_water_first_seen_at_utc,
            "high_water_source_observation_id": high_water_source_observation_id,
            "high_water_first_seen_status": first_seen_status,
            "recent_observations_c": [],
            "source_regression_detected": regression,
            "source_regression_delta_c": (
                round(prior_high_water - source_reported, 4)
                if regression and prior_high_water is not None else 0.0
            ),
            "raw_observation_retained": True,
            "all_observations_retained": True,
            "decision_influence": False,
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }
        causal_sequence: list[dict[str, Any]] = []
        for item in prior_sequence:
            if not isinstance(item, dict):
                continue
            item_time = parse_time(item.get("observed_at_utc"))
            item_temp = fnum(item.get("temp_c"))
            item_local = station_local_iso(station, item_time)
            if (
                item_time is not None
                and item_temp is not None
                and capture_time is not None
                and item_time <= capture_time
                and item_local
                and item_local[:10] == local_date
            ):
                causal_sequence.append({
                    "observed_at_utc": item_time.isoformat(),
                    "observed_at_local": item_local,
                    "temp_c": item_temp,
                })
        if observation_time is not None and current_c is not None:
            causal_sequence.append({
                "observed_at_utc": observation_time.isoformat(),
                "observed_at_local": observation_local,
                "temp_c": current_c,
            })
        deduplicated_sequence = {
            (item["observed_at_utc"], item["temp_c"]): item
            for item in causal_sequence
        }
        causal_sequence = sorted(
            deduplicated_sequence.values(), key=lambda item: item["observed_at_utc"]
        )[-24:]
        evidence["recent_observations_c"] = causal_sequence
        context["raw_current_temp_c"] = current_c
        context["source_reported_running_daily_max_c"] = source_reported
        context["retained_station_day_high_water_c"] = retained
        context["station_day_high_water_evidence"] = evidence
        facts["aviation_source_reported_running_daily_max_c"] = source_reported
        facts["aviation_retained_station_day_high_water_c"] = retained
        facts["same_station_aviation_high_water_evidence"] = evidence
        updated[key] = {
            "schema_version": "aviation_station_day_high_water_state_v1",
            "status": "PROVEN",
            "station": station,
            "local_date": local_date,
            "retained_station_day_high_water_c": retained,
            "high_water_observation_utc": high_water_observation_utc,
            "high_water_first_seen_at_utc": high_water_first_seen_at_utc,
            "high_water_source_observation_id": high_water_source_observation_id,
            "high_water_first_seen_status": first_seen_status,
            "latest_observation_utc": context.get("observation_utc"),
            "latest_source_reported_running_daily_max_c": source_reported,
            "latest_raw_current_temp_c": current_c,
            "recent_observations_c": causal_sequence,
            "source_regression_detected": regression,
            "all_observations_retained": True,
            "decision_influence": False,
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }

    return updated


def operational_weather_journal_signal(weather: dict[str, Any]) -> dict[str, Any]:
    """Keep causal source changes while ignoring receipt-refresh bookkeeping."""

    wu_fast = weather.get("wu_fast_current")
    if not isinstance(wu_fast, dict):
        wu_fast = {}
    wu_intraday = weather.get("wu_intraday_settlement_station_observation")
    if not isinstance(wu_intraday, dict):
        wu_intraday = {}
    contract = weather.get("market_source_contract_v10")
    if not isinstance(contract, dict):
        contract = {}
    physical = contract.get("physical_bucket_state")
    if not isinstance(physical, dict):
        physical = {}
    return {
        "wu_fast": {
            key: wu_fast.get(key)
            for key in (
                "source_status", "station", "local_date", "observed_at_utc",
                "temp_native", "temp_c", "running_daily_max_native",
                "running_daily_max_c", "effective_running_daily_max_native",
                "effective_running_daily_max_c", "market_alignment_status",
                "collector_sha256",
            )
        },
        "wu_intraday": {
            key: wu_intraday.get(key)
            for key in (
                "status", "station", "local_date", "native_unit", "query_role",
                "settlement_source_identity_status",
                "settlement_query_matches_registry", "observation_ids",
                "observation_names", "latest_observation_at_utc",
                "station_day_max_native", "station_day_max_observed_at_utc",
                "station_day_max_first_seen_at_utc", "source_payload_sha256",
                "station_day_max_source_payload_sha256", "rejection_reasons",
            )
        },
        "source_contract": {
            key: contract.get(key)
            for key in (
                "source_status", "market_station", "settlement_station",
                "bucket_rule", "market_temperature_unit", "authorized_max_c",
                "operational_max_c", "market_running_daily_max_c",
                "market_current_temp_c", "source_conflict",
                "new_money_authorized", "event_source_contract_status",
                "event_source_contract_provider", "event_source_contract_hash",
                "event_source_contract_event_slug",
            )
        },
        "physical_bucket_state": {
            key: physical.get(key)
            for key in (
                "state", "reached_bucket_c", "exact_next_bucket_c",
                "crossing_status",
            )
        },
    }


def causal_weather_journal_signal(weather: dict[str, Any]) -> dict[str, Any]:
    """Return only durable weather state that merits duplicating every token.

    The complete current weather payload remains in ``latest.json`` and in
    every row written because its book/model changed.  The append-only ladder
    journal must not duplicate all market tokens merely because a collector
    refreshed an observation timestamp, wind field, or raw payload hash.  A
    new reached maximum or a source-contract/physical-bucket change is causal
    and therefore still forces an immediate journal row.
    """

    contract = weather.get("market_source_contract_v10")
    if not isinstance(contract, dict):
        contract = {}
    physical = contract.get("physical_bucket_state")
    if not isinstance(physical, dict):
        physical = {}
    intraday = weather.get("wu_intraday_settlement_station_observation")
    if not isinstance(intraday, dict):
        intraday = {}
    return {
        "observed_max_c": weather.get("observed_max_c"),
        "observed_max_market_unit": weather.get("observed_max_market_unit"),
        "source_conflict_flags": weather.get("source_conflict_flags"),
        "station_day_max_native": intraday.get("station_day_max_native"),
        "source_contract": {
            key: contract.get(key)
            for key in (
                "market_station", "settlement_station", "bucket_rule",
                "market_temperature_unit", "authorized_max_c",
                "operational_max_c", "market_running_daily_max_c",
                "source_conflict", "new_money_authorized",
                "event_source_contract_status",
                "event_source_contract_provider",
                "event_source_contract_hash",
                "event_source_contract_event_slug",
            )
        },
        "physical_bucket_state": {
            key: physical.get(key)
            for key in (
                "state", "reached_bucket_c", "exact_next_bucket_c",
                "crossing_status",
            )
        },
    }


def compact_signature(row: dict[str, Any]) -> str:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    model_signal = []
    for model in ("herbie", "ifs", "aifs"):
        item = features.get(model) if isinstance(features.get(model), dict) else {}
        model_signal.extend([item.get("relation"), item.get("adjusted_tmax_c") if model == "herbie" else item.get("tmax_c"), item.get("cycle_utc")])
    model_signal.append(features.get("exact_bucket_probability"))
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    weather_signal = causal_weather_journal_signal(weather)
    # Level sizes and receipt bookkeeping fluctuate constantly. Price/model,
    # reached-maximum, or source-contract changes trigger an immediate row;
    # the periodic heartbeat preserves an unchanged complete generation.
    values = [row.get("fetch_status"), row.get("best_ask"), row.get("best_bid"), fill.get("fully_filled"), fill.get("avg_price"), model_signal, weather_signal]
    return json.dumps(values, separators=(",", ":"))


def target_matches_priority(
    target: dict[str, Any], priority_target: dict[str, Any] | None,
) -> bool:
    priority = priority_target if isinstance(priority_target, dict) else {}
    priority_station = str(priority.get("station") or "").upper()
    priority_date = str(priority.get("local_date") or "")
    priority_side = str(priority.get("side") or "YES").upper()
    priority_bucket = fnum(priority.get("target_temperature"))
    priority_token = str(priority.get("token_id") or "")

    identity_matches = bool(
        priority_token and str(target.get("token_id") or "") == priority_token
    ) or bool(
        not priority_token
        and priority_date
        and priority_bucket is not None
        and str(target.get("side") or "").upper() == priority_side
        and fnum(target.get("bucket_c")) == priority_bucket
    )
    return bool(
        priority_station
        and str(target.get("icao") or "").upper() == priority_station
        and str(target.get("local_date") or "") == priority_date
        and identity_matches
    )


def prioritize_exact_target(
    targets: list[dict[str, Any]], priority_target: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Return a stable exact-next-first order without nearest-bucket fallback."""

    def priority_rank(item: tuple[int, dict[str, Any]]) -> tuple[int, int]:
        index, target = item
        exact = target_matches_priority(target, priority_target)
        return (0 if exact else 1, index)

    return [target for _, target in sorted(enumerate(targets), key=priority_rank)]


def capture(
    cache: Path,
    out_dir: Path,
    workers: int = 12,
    timeout: float = 8.0,
    dates: set[str] | None = None,
    stations: set[str] | None = None,
    active_position_state: Path | None = ACTIVE_POSITION_STATE,
    tracked_position_state: Path | None = V12_OBSERVER_STATE,
    priority_target: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state_path = out_dir / "state.json"
    state = read_state(state_path)
    market_targets = load_targets(cache, dates, stations)
    active_targets = (
        load_active_position_targets(active_position_state, dates, stations)
        if active_position_state is not None else []
    )
    tracked_targets = (
        load_tracked_shadow_position_targets(
            tracked_position_state, dates, stations,
        )
        if tracked_position_state is not None else []
    )
    observation_targets = align_observation_targets_to_market_events(
        market_targets, [*active_targets, *tracked_targets],
    )
    targets = enrich_targets(merge_targets(market_targets, observation_targets))
    # Fetch exact-next first inside the existing writer. The complete ladder
    # is still captured and validated before a card can be published. Missing
    # exact buckets remain missing; no adjacent-token fallback is introduced.
    targets = prioritize_exact_target(targets, priority_target)
    market_max_by_case = enforce_monotonic_market_max(
        targets,
        state.get("market_max_by_case", {})
        if isinstance(state.get("market_max_by_case"), dict)
        else {},
    )
    aviation_max_by_case = enforce_monotonic_aviation_max(
        targets,
        state.get("aviation_max_by_case", {})
        if isinstance(state.get("aviation_max_by_case"), dict)
        else {},
    )
    generation_id = str(uuid.uuid4())
    builder_sha256 = code_sha256()
    rows = []
    priority_snapshot: dict[str, Any] | None = None
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(fetch, target, timeout): target for target in targets
        }
        for future in as_completed(futures):
            row = future.result()
            rows.append(row)
            if priority_snapshot is None and target_matches_priority(
                futures[future], priority_target,
            ):
                add_generation_metadata(
                    [row], generation_id=generation_id,
                    builder_sha256=builder_sha256,
                )
                row_sha256 = hashlib.sha256(json.dumps(
                    row, ensure_ascii=False, sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")).hexdigest()
                priority_snapshot = {
                    "schema_version": "temperature_ladder_priority_exact_snapshot_v1",
                    "capture_generation_id": generation_id,
                    "evidence_builder_sha256": builder_sha256,
                    "received_at_utc": row.get("received_at_utc"),
                    "token_id": row.get("token_id"),
                    "row_sha256": row_sha256,
                    "row": row,
                    "safety": {
                        "paper_only": True,
                        "decision_influence": False,
                        "orders_sent": False,
                        "live_enabled": False,
                        "risk_changed": False,
                        "telegram_sent": False,
                    },
                }
                atomic_json(
                    out_dir / "priority_exact_snapshot.json",
                    priority_snapshot,
                )
    rows.sort(key=lambda row: (str(row.get("local_date")), str(row.get("icao")), fnum(row.get("bucket_c")) or -999, str(row.get("side"))))
    date = datetime.now(timezone.utc).date().isoformat()
    previous = state.get("signatures", {}) if isinstance(state.get("signatures"), dict) else {}
    cycle = int(state.get("cycle", 0)) + 1
    heartbeat = cycle % journal_heartbeat_cycles() == 0
    captured_at = now_utc()
    add_generation_metadata(
        rows,
        generation_id=generation_id,
        builder_sha256=builder_sha256,
    )
    changed = [row for row in rows if heartbeat or previous.get(str(row.get("token_id"))) != compact_signature(row)]
    append_jsonl(out_dir / f"books_{date}.jsonl", changed)
    # The journal intentionally records only changes.  A complete atomic
    # snapshot is also required so WeatherBuck can hand current/+1/+2 books to
    # one calculation even when one of those books did not change this cycle.
    write_latest_snapshot(
        out_dir / "latest.json",
        rows,
        captured_at,
        generation_id=generation_id,
        builder_sha256=builder_sha256,
    )
    write_weather_latest_snapshot(
        out_dir / "weather_latest.json",
        rows,
        captured_at,
        generation_id=generation_id,
        builder_sha256=builder_sha256,
    )
    write_active_source_targets(
        out_dir / "active_source_targets.json",
        rows,
        captured_at,
        generation_id=generation_id,
    )
    signatures = {str(row.get("token_id")): compact_signature(row) for row in rows}
    atomic_json(state_path, {"cycle": cycle, "updated_at_utc": now_utc(), "capture_generation_id": generation_id, "signatures": signatures, "market_max_by_case": market_max_by_case, "aviation_max_by_case": aviation_max_by_case}, compact=True)
    active_rows = [row for row in rows if row.get("active_paper_position") is True]
    tracked_rows = [row for row in rows if row.get("tracked_shadow_position") is True]
    summary = {"schema_version": CAPTURE_SCHEMA_VERSION, "captured_at_utc": captured_at, "capture_generation_id": generation_id, "evidence_builder_sha256": builder_sha256, "cache": str(cache), "targets": len(targets), "active_position_targets": len(active_targets), "active_position_books_ok": sum(row["fetch_status"] == "ok" for row in active_rows), "active_position_books_missing": sum(row["fetch_status"] != "ok" for row in active_rows), "tracked_shadow_position_targets": len(tracked_targets), "tracked_shadow_position_books_ok": sum(row["fetch_status"] == "ok" for row in tracked_rows), "tracked_shadow_position_books_missing": sum(row["fetch_status"] != "ok" for row in tracked_rows), "ok": sum(row["fetch_status"] == "ok" for row in rows), "market_day_elapsed": sum(row["fetch_status"] == "market_day_elapsed" for row in rows), "errors": sum(row["fetch_status"] == "error" for row in rows), "written": len(changed), "heartbeat": heartbeat, "cities": len({row.get("icao") for row in rows}), "events": len({row.get("event_slug") for row in rows}), "dates": sorted({str(row.get("local_date")) for row in rows}), "journal": str(out_dir / f"books_{date}.jsonl"), "latest_snapshot": str(out_dir / "latest.json"), "latest_snapshot_rows": len(rows), "safety": {"paper_only": True, "live_enabled": False, "orders_sent": False, "telegram_sent": False, "risk_changed": False}}
    summary["priority_exact_snapshot"] = (
        str(out_dir / "priority_exact_snapshot.json")
        if priority_snapshot is not None else None
    )
    summary["priority_exact_token_id"] = (
        priority_snapshot.get("token_id")
        if isinstance(priority_snapshot, dict) else None
    )
    summary["priority_exact_received_at_utc"] = (
        priority_snapshot.get("received_at_utc")
        if isinstance(priority_snapshot, dict) else None
    )
    atomic_json(out_dir / "status.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--date", action="append", dest="dates")
    parser.add_argument("--station", action="append", dest="stations")
    parser.add_argument(
        "--active-position-state",
        type=Path,
        default=ACTIVE_POSITION_STATE,
    )
    parser.add_argument(
        "--tracked-position-state",
        type=Path,
        default=V12_OBSERVER_STATE,
    )
    args = parser.parse_args()
    print(json.dumps(capture(args.cache, args.out_dir, args.workers, args.timeout, set(args.dates) if args.dates else None, {x.upper() for x in args.stations} if args.stations else None, args.active_position_state, args.tracked_position_state), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
