#!/usr/bin/env python3
"""Preserve day-state history while refusing false-green freshness claims."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.weather_pipeline_health import assess_day_state  # noqa: E402

PM_CANDIDATES = [
    Path("/Users/mac/Projects/polymeteo"),
    Path("/opt/polymeteo_executor"),
    ROOT,
]
PM_ROOT = next((path for path in PM_CANDIDATES if path.exists()), ROOT)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def merge_station(base: Any, update: Any) -> dict[str, Any]:
    base = base if isinstance(base, dict) else {}
    if not isinstance(update, dict):
        return dict(base)
    merged = dict(base)
    for key, value in update.items():
        if value in (None, "") and key in merged:
            continue
        if isinstance(value, dict) and not value and isinstance(merged.get(key), dict):
            continue
        merged[key] = value
    return merged


def merge_states(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    merged = {
        str(station).strip().upper(): row
        for station, row in base.items()
        if str(station).strip() and isinstance(row, dict)
    }
    for station, row in update.items():
        key = str(station).strip().upper()
        if key:
            merged[key] = merge_station(merged.get(key), row)
    return merged


def guard(
    *,
    current_path: Path,
    shadow_path: Path,
    floor_path: Path,
    report_path: Path,
    minimum_stations: int = 40,
    as_of_utc: Any = None,
) -> dict[str, Any]:
    current = read_json(current_path)
    shadow = read_json(shadow_path)
    floor = read_json(floor_path)

    if len(current) >= minimum_stations and len(current) >= len(shadow):
        merged, source = current, "current"
    elif len(shadow) >= minimum_stations:
        merged, source = merge_states(shadow, current), "shadow_plus_current"
    elif len(floor) >= minimum_stations:
        merged, source = merge_states(floor, current), "floor_plus_current"
    else:
        merged, source = merge_states(shadow, current), "partial"

    current_health = assess_day_state(
        current,
        as_of_utc=as_of_utc,
        minimum_stations=minimum_stations,
    )
    merged_health = assess_day_state(
        merged,
        as_of_utc=as_of_utc,
        minimum_stations=minimum_stations,
    )
    action = "none"
    if len(merged) > len(current):
        atomic_json(current_path, merged)
        action = "restored_rows_for_observation"

    # A complete but stale merge is useful history, not a fresh shadow.  Only
    # publish it as the new last-good shadow after the direct health contract
    # proves current station-local dates and fresh weather fields.
    if merged_health["status"] == "ok" and len(merged) >= minimum_stations:
        atomic_json(shadow_path, merged)
        action = "refreshed_healthy_shadow" if action == "none" else action + "+refreshed_healthy_shadow"

    payload = {
        "schema_version": "day_state_guard_v2",
        "generated_at_utc": utc_now(),
        "status": merged_health["status"],
        "action": action,
        "source": source,
        "current_count_before": len(current),
        "shadow_count_before": len(shadow),
        "floor_count": len(floor),
        "merged_count": len(merged),
        "current_health": current_health,
        "merged_health": merged_health,
        "stale_rows_preserved_as_observations": True,
        "stale_snapshot_promoted_as_healthy": False,
        "day_state_file": str(current_path),
        "shadow_file": str(shadow_path),
    }
    atomic_json(report_path, payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--current", type=Path, default=PM_ROOT / "data/day_state.json")
    parser.add_argument("--shadow", type=Path, default=ROOT / "outputs/weather_day_state_full_shadow.json")
    parser.add_argument("--floor", type=Path, default=PM_ROOT / "data/day_state_floor.json")
    parser.add_argument("--report", type=Path, default=ROOT / "outputs/weather_day_state_guard.json")
    parser.add_argument("--minimum-stations", type=int, default=40)
    args = parser.parse_args()
    result = guard(
        current_path=args.current,
        shadow_path=args.shadow,
        floor_path=args.floor,
        report_path=args.report,
        minimum_stations=args.minimum_stations,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
