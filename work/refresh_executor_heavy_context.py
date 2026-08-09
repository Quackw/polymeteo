#!/usr/bin/env python3
"""Refresh a bounded batch of heavy weather context outside the collector.

This worker is deliberately short lived.  It never trades, sends Telegram, or
changes risk.  Each run refreshes only a bounded station batch, atomically
merges successful rows into a compact artifact, and exits so temporary model
and JSON allocations are returned to the OS.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import polymeteo_unified as pm  # noqa: E402


SCHEMA_VERSION = "executor_heavy_weather_context_v1"
MAX_BATCH_LIMIT = 8
ROW_FIELDS = (
    "model_max_avg",
    "model_max_range",
    "model_maxes",
    "model_maxes_tomorrow",
    "model_maxes_by_day",
    "model_cycle_updated_at",
    "forecast_full",
    "forecast_loaded_at",
    "satellite_radiation",
    "satellite_loaded_at",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_json(path: Path, default: Any) -> Any:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return copy.deepcopy(default)
    return payload


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.incoming")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def select_batch(stations: list[str], cursor: int, limit: int) -> tuple[list[str], int]:
    if not stations:
        return [], 0
    safe_limit = max(1, min(int(limit), MAX_BATCH_LIMIT, len(stations)))
    start = int(cursor or 0) % len(stations)
    selected = [stations[(start + offset) % len(stations)] for offset in range(safe_limit)]
    return selected, (start + safe_limit) % len(stations)


def build_row(icao: str, refreshed_at_utc: str) -> dict[str, Any]:
    station_state = pm.state[icao]
    row = {
        "station": icao,
        "refreshed_at_utc": refreshed_at_utc,
        "paper_only": True,
        "decision_influence": False,
    }
    for field in ROW_FIELDS:
        row[field] = copy.deepcopy(station_state.get(field))
    row["has_model_context"] = station_state.get("model_max_avg") is not None
    row["has_forecast_context"] = isinstance(station_state.get("forecast_full"), dict)
    row["has_satellite_context"] = isinstance(station_state.get("satellite_radiation"), dict)
    return row


def refresh_station(icao: str) -> dict[str, Any]:
    started_at = utc_now_iso()
    errors: list[str] = []
    try:
        pm._load_model_once(icao)
    except Exception as exc:
        errors.append(f"models:{type(exc).__name__}:{exc}")
    try:
        pm.load_full_forecast(icao)
    except Exception as exc:
        errors.append(f"forecast:{type(exc).__name__}:{exc}")
    try:
        pm.load_satellite_radiation(icao)
    except Exception as exc:
        errors.append(f"satellite:{type(exc).__name__}:{exc}")
    row = build_row(icao, utc_now_iso())
    row["attempt_started_at_utc"] = started_at
    row["errors"] = errors
    row["status"] = (
        "PROVEN"
        if row["has_model_context"] or row["has_forecast_context"] or row["has_satellite_context"]
        else "NO_EVIDENCE"
    )
    return row


def run_cycle(*, output: Path, limit: int, deadline_seconds: int) -> dict[str, Any]:
    previous = load_json(output, {})
    previous_rows = previous.get("rows") if isinstance(previous, dict) else {}
    rows = copy.deepcopy(previous_rows) if isinstance(previous_rows, dict) else {}
    stations = sorted(str(icao).upper() for icao in pm.STATIONS)
    cursor = int((previous or {}).get("cursor") or 0) if isinstance(previous, dict) else 0
    selected, next_cursor = select_batch(stations, cursor, limit)
    started_monotonic = time.monotonic()
    attempts = []
    completed = []
    for icao in selected:
        if time.monotonic() - started_monotonic >= max(1, int(deadline_seconds)):
            attempts.append({"station": icao, "status": "NO_EVIDENCE", "reason": "cycle_deadline_reached"})
            break
        row = refresh_station(icao)
        attempts.append(
            {
                "station": icao,
                "status": row["status"],
                "errors": row["errors"],
                "refreshed_at_utc": row["refreshed_at_utc"],
            }
        )
        if row["status"] == "PROVEN":
            rows[icao] = row
            completed.append(icao)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utc_now_iso(),
        "paper_only": True,
        "shadow_only": True,
        "live_trading_allowed": False,
        "orders_allowed": False,
        "telegram_allowed": False,
        "cursor": next_cursor,
        "batch_limit": min(max(1, int(limit)), MAX_BATCH_LIMIT),
        "selected_stations": selected,
        "completed_stations": completed,
        "attempts": attempts,
        "rows": rows,
    }
    atomic_write_json(output, payload)
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--deadline-seconds", type=int, default=420)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = run_cycle(
        output=args.output,
        limit=args.limit,
        deadline_seconds=args.deadline_seconds,
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "selected": len(payload["selected_stations"]),
                "completed": len(payload["completed_stations"]),
                "output": str(args.output),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
