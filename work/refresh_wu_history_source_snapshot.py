#!/usr/bin/env python3
"""Atomically publish a local-date-aware WU daily-history source snapshot.

The executable imports the already installed Polymeteo station registry and
WU fetcher from an executor root, but writes through an isolated temporary
runtime directory.  Only the validated cache is atomically published.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.wu_market_units import (
    api_units_for_market_unit,
    normalize_history_entry,
    wu_market_unit,
)


SCHEMA_VERSION = "wu_history_source_snapshot_producer_v1"


def wu_stations_from_event_contract(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Project proven WU event identities into the collector registry."""

    if (
        payload.get("schema_version") != 1
        or payload.get("publication_status") != "PUBLISHED"
    ):
        return {}
    stations: dict[str, dict[str, Any]] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, dict):
            continue
        station = str(row.get("icao") or "").strip().upper()
        provider = str(row.get("polymarket_resolution_family") or "").upper()
        unit = str(row.get("market_unit") or "").upper()
        timezone_name = str(row.get("configured_timezone") or "").strip()
        source_url = str(row.get("resolution_source_url") or "").strip()
        identities = {
            str(row.get(key) or "").strip().upper()
            for key in ("icao", "declared_station_code", "polymarket_station_hint")
        }
        if (
            provider != "WU"
            or not station
            or unit not in {"C", "F"}
            or not timezone_name
            or "wunderground.com/history/daily" not in source_url.lower()
            or identities != {station}
            or row.get("event_found") is not True
            or row.get("settlement_identity_ready") is not True
            or str(row.get("settlement_identity_status") or "").upper() != "MATCH"
            or str(row.get("source_match_status") or "").lower() != "match"
        ):
            continue
        stations[station] = {
            "name": row.get("city") or row.get("declared_station_name") or station,
            "tz": timezone_name,
            "source_url": source_url,
            "market_temperature_unit": unit,
        }
    return stations


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def closure_local_dates(config: dict[str, Any], now_utc: datetime) -> tuple[str, str]:
    timezone_name = str(config.get("tz") or config.get("timezone") or "UTC")
    local_today = now_utc.astimezone(ZoneInfo(timezone_name)).date()
    return tuple((local_today - timedelta(days=days)).isoformat() for days in (1, 2))


def refresh_closing_history(
    *,
    stations: dict[str, dict[str, Any]],
    source: Any,
    state_path: Path,
    journal_path: Path,
    limit: int,
    now_utc: datetime,
) -> dict[str, Any]:
    """Capture D+1/D+2 final history without influencing paper decisions."""
    state = read_json(state_path)
    station_days = state.get("station_days") if isinstance(state.get("station_days"), dict) else {}
    unresolved: list[str] = []
    for station in sorted(stations):
        config = stations.get(station) or {}
        requires_history = getattr(source, "requires_wu_history_confirm", None)
        if callable(requires_history) and not bool(requires_history(config)):
            continue
        targets = closure_local_dates(config, now_utc)
        if any(
            not bool((station_days.get(f"{station}|{target}") or {}).get("finalized"))
            for target in targets
        ):
            unresolved.append(station)
    cursor = int(state.get("rotation_cursor") or 0)
    selected = [
        unresolved[(cursor + index) % len(unresolved)]
        for index in range(min(max(0, limit), len(unresolved)))
    ] if unresolved else []
    journal_rows: list[dict[str, Any]] = []
    failures = 0
    for station in selected:
        config = stations.get(station) or {}
        unit = wu_market_unit(station, config)
        try:
            params = {
                "apiKey": source.WU_HISTORY_API_KEY,
                "icaoCode": station,
                "units": api_units_for_market_unit(unit),
                "language": "en-US",
                "format": "json",
            }
            url = f"{source.WU_HISTORY_API_URL}?{urllib.parse.urlencode(params)}"
            with urllib.request.urlopen(url, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
            for target in closure_local_dates(config, now_utc):
                built = source.build_wu_history_confirm_entry(
                    station, config, payload,
                    target_local_date=target, now_utc=now_utc,
                )
                row = normalize_history_entry(built, market_unit=unit)
                row.update({
                    "schema_version": "wu_closing_history_receipt_v1",
                    "station": station,
                    "local_date": target,
                    "fetched_at_utc": now_utc.isoformat(timespec="seconds"),
                    "cohort_type": "FORWARD_MEASUREMENT",
                    "eligible_for_profit_proof": False,
                    "decision_influence": False,
                    "paper_only": True,
                    "orders_sent": False,
                    "telegram_sent": False,
                    "live_changed": False,
                    "risk_changed": False,
                })
                station_days[f"{station}|{target}"] = row
                journal_rows.append(row)
        except Exception as exc:
            failures += 1
            journal_rows.append({
                "schema_version": "wu_closing_history_receipt_v1",
                "station": station,
                "fetched_at_utc": now_utc.isoformat(timespec="seconds"),
                "status": "RECEIPT_ERROR",
                "error": type(exc).__name__,
                "decision_influence": False,
                "paper_only": True,
                "orders_sent": False,
            })
    payload = {
        "schema_version": "wu_closing_history_state_v1",
        "generated_at_utc": now_utc.isoformat(timespec="seconds"),
        "rotation_cursor": (cursor + len(selected)) % len(unresolved) if unresolved else 0,
        "unresolved_station_count": len(unresolved),
        "selected_station_count": len(selected),
        "failure_count": failures,
        "station_days": station_days,
        "decision_influence": False,
        "safety": {
            "paper_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
    atomic_json(state_path, payload)
    append_jsonl(journal_path, journal_rows)
    return payload


def validate_cache(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("WU cache must be an object")
    cities = payload.get("cities")
    if not isinstance(cities, dict) or not cities:
        raise ValueError("WU cache has no station rows")
    invalid = [
        station for station, row in cities.items()
        if not isinstance(row, dict)
        or not row.get("target_local_date")
        or not row.get("confirm_status")
    ]
    if invalid:
        raise ValueError(f"invalid WU station rows: {','.join(sorted(invalid)[:8])}")
    statuses = Counter(str(row.get("confirm_status")) for row in cities.values())
    dates = Counter(str(row.get("target_local_date")) for row in cities.values())
    return {
        "stations": len(cities),
        "statuses": dict(sorted(statuses.items())),
        "local_dates": dict(sorted(dates.items())),
        "source_confirmed_intraday": sum(
            row.get("source_confirmed_intraday") is True
            for row in cities.values()
        ),
        "native_market_unit_preserved": sum(
            row.get("native_market_unit_preserved") is True
            for row in cities.values()
        ),
    }


def normalize_cache_market_units(
    cache: dict[str, dict[str, Any]],
    stations: dict[str, dict[str, Any]],
    source: Any,
) -> dict[str, dict[str, Any]]:
    """Replace lossy metric rows for Fahrenheit markets with native WU rows."""

    normalized: dict[str, dict[str, Any]] = {}
    for station, row in cache.items():
        config = stations.get(station) if isinstance(stations.get(station), dict) else {}
        unit = wu_market_unit(station, config)
        candidate = dict(row)
        if unit == "F":
            try:
                params = {
                    "apiKey": source.WU_HISTORY_API_KEY,
                    "icaoCode": station,
                    "units": api_units_for_market_unit(unit),
                    "language": "en-US",
                    "format": "json",
                }
                url = f"{source.WU_HISTORY_API_URL}?{urllib.parse.urlencode(params)}"
                with urllib.request.urlopen(url, timeout=20) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                candidate = source.build_wu_history_confirm_entry(
                    station,
                    config,
                    payload,
                    target_local_date=str(row.get("target_local_date") or ""),
                    now_utc=datetime.now(timezone.utc),
                )
            except Exception as exc:
                candidate.update(
                    {
                        "fallback_metric_source_summary_max_c": candidate.get(
                            "source_summary_max_c"
                        ),
                        "fallback_metric_source_summary_min_c": candidate.get(
                            "source_summary_min_c"
                        ),
                        "source_summary_max_c": None,
                        "source_summary_min_c": None,
                        "source_summary_bucket": None,
                        "source_summary_max_market_unit": None,
                        "source_summary_min_market_unit": None,
                        "source_summary_bucket_market_unit": None,
                        "source_summary_unit": "F",
                        "source_query_units": "e",
                        "source_confirmed_intraday": False,
                        "finalized": False,
                        "confirm_status": "native_market_unit_fetch_failed",
                        "native_market_unit_preserved": False,
                        "market_unit_status": "native_fetch_failed",
                        "native_fetch_error": str(exc),
                    }
                )
                normalized[station] = candidate
                continue
        normalized[station] = normalize_history_entry(
            candidate, market_unit=unit
        )
        normalized[station]["market_unit_status"] = "native_preserved"
    return normalized


def refresh(
    executor_root: Path,
    output: Path,
    *,
    event_source_contract: Path | None = None,
    closure_state: Path | None = None,
    closure_journal: Path | None = None,
    closure_limit: int = 12,
) -> dict[str, Any]:
    executor_root = executor_root.resolve()
    if not (executor_root / "polymeteo_unified.py").exists():
        raise FileNotFoundError("executor root lacks polymeteo_unified.py")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_runtime = Path(
        tempfile.mkdtemp(prefix=".wu-refresh.", dir=output.parent)
    )
    previous_runtime = os.environ.get("POLYMETEO_RUNTIME_DIR")
    try:
        os.environ["POLYMETEO_RUNTIME_DIR"] = str(temporary_runtime)
        sys.path.insert(0, str(executor_root))
        unified = importlib.import_module("polymeteo_unified")
        source = importlib.import_module("sources.project_wu_history_confirm")
        stations = dict(unified.STATIONS)
        if event_source_contract is not None:
            for station, config in wu_stations_from_event_contract(
                read_json(event_source_contract)
            ).items():
                stations.setdefault(station, config)
        cache = source.refresh_wu_history_confirm_cache(
            stations,
            state={},
            force_refresh=True,
            cache_ttl_minutes=0,
        )
        raw_path = temporary_runtime / "wu_daily_history_confirm.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        if set(cache) != set(raw.get("cities") or {}):
            raise ValueError("returned WU cache differs from published temporary cache")
        normalized_cities = normalize_cache_market_units(
            dict(raw.get("cities") or {}), stations, source
        )
        raw["cities"] = normalized_cities
        summary = validate_cache(raw)
        payload = {
            **raw,
            "producer_schema_version": SCHEMA_VERSION,
            "producer_generated_at_utc": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "producer_summary": summary,
            "decision_influence": False,
            "safety": {
                "paper_only": True,
                "telegram_sent": False,
                "orders_sent": False,
                "live_changed": False,
                "risk_changed": False,
            },
        }
        atomic_json(output, payload)
        if closure_state is not None and closure_journal is not None:
            payload["closing_history"] = refresh_closing_history(
                stations=stations,
                source=source,
                state_path=closure_state,
                journal_path=closure_journal,
                limit=closure_limit,
                now_utc=datetime.now(timezone.utc),
            )
        return payload
    finally:
        if str(executor_root) in sys.path:
            sys.path.remove(str(executor_root))
        if previous_runtime is None:
            os.environ.pop("POLYMETEO_RUNTIME_DIR", None)
        else:
            os.environ["POLYMETEO_RUNTIME_DIR"] = previous_runtime
        shutil.rmtree(temporary_runtime, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--executor-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--event-source-contract", type=Path)
    parser.add_argument("--closure-state", type=Path)
    parser.add_argument("--closure-journal", type=Path)
    parser.add_argument("--closure-limit", type=int, default=12)
    args = parser.parse_args()
    payload = refresh(
        args.executor_root,
        args.output,
        event_source_contract=args.event_source_contract,
        closure_state=args.closure_state,
        closure_journal=args.closure_journal,
        closure_limit=max(0, args.closure_limit),
    )
    print(json.dumps(payload["producer_summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
