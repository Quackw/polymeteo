#!/usr/bin/env python3
"""Read-only freshness diagnostic for the persisted day-state cache."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR


MISSING = "[KEY NOT FOUND]"


DEFAULT_STATE_PATHS = (
    BASE_DIR / "data" / "day_state.json",
    BASE_DIR / "day_state.json",
    BASE_DIR / "data" / "state" / "day_state.jsonl",
)


def _load_json_or_jsonl(path: Path) -> Dict[str, Any]:
    if path.suffix == ".jsonl":
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not lines:
            return {}
        payload = json.loads(lines[-1])
    else:
        payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected object at {path}, got {type(payload).__name__}")
    return payload


def _find_state_path(explicit_path: Optional[str] = None) -> Path:
    if explicit_path:
        path = Path(explicit_path)
        if not path.is_absolute():
            path = BASE_DIR / path
        if not path.exists():
            raise FileNotFoundError(path)
        return path

    for path in DEFAULT_STATE_PATHS:
        if path.exists():
            return path
    raise FileNotFoundError("No day-state cache found in default locations")


def _get_nested(payload: Dict[str, Any], paths: Sequence[Sequence[str]]) -> Tuple[str, str]:
    for path in paths:
        current: Any = payload
        found = True
        for key in path:
            if isinstance(current, dict) and key in current and current.get(key) is not None:
                current = current.get(key)
            else:
                found = False
                break
        if found:
            return str(current), ".".join(path)
    return MISSING, MISSING


def _station_items(state: Dict[str, Any]) -> Iterable[Tuple[str, Dict[str, Any]]]:
    for icao, payload in sorted(state.items()):
        if str(icao).startswith("_") or not isinstance(payload, dict):
            continue
        if "last_day_state_info" in payload or "last_source_qc_info" in payload or "last_good_metar" in payload:
            yield str(icao), payload


def _format_daymax_timestamp(station: Dict[str, Any]) -> Tuple[str, str]:
    day_value, day_key = _get_nested(station, (("date",),))
    time_value, time_key = _get_nested(
        station,
        (
            ("day_max_time_local",),
            ("last_day_state_info", "day_max_time_local"),
            ("observed", "day_max_time_local"),
        ),
    )
    if day_value == MISSING and time_value == MISSING:
        return MISSING, MISSING
    if day_value == MISSING:
        return time_value, time_key
    if time_value == MISSING:
        return day_value, day_key
    return f"{day_value} {time_value} local", f"{day_key}+{time_key}"


def _row_for_station(icao: str, station: Dict[str, Any]) -> List[str]:
    grade, grade_key = _get_nested(
        station,
        (
            ("last_source_qc_info", "source_quality_grade"),
            ("source_quality_grade",),
            ("quality_grade",),
        ),
    )
    metar_time, metar_key = _get_nested(
        station,
        (
            ("last_good_metar", "obs_dt"),
            ("last_good_metar", "time_utc"),
            ("last_metar", "obs_dt"),
            ("last_metar", "time_utc"),
            ("metar", "time_utc"),
        ),
    )
    daymax_time, daymax_key = _format_daymax_timestamp(station)
    fetched_at, fetched_key = _get_nested(
        station,
        (
            ("last_good_metar_at",),
            ("last_source_qc_info", "cycle_utc"),
            ("last_updated_at",),
            ("updated_at",),
            ("fetched_at",),
        ),
    )
    cycle_utc, cycle_key = _get_nested(
        station,
        (
            ("last_source_qc_info", "cycle_utc"),
            ("cycle_utc",),
            ("runtime_cycle_utc",),
        ),
    )
    metar_age, metar_age_key = _get_nested(
        station,
        (
            ("last_source_qc_info", "metar_age_min"),
            ("last_good_metar", "obs_age_min"),
            ("metar", "age_min"),
        ),
    )
    state_value, state_key = _get_nested(
        station,
        (
            ("last_day_state_info", "state"),
            ("day_state",),
        ),
    )

    return [
        icao,
        grade,
        metar_time,
        daymax_time,
        fetched_at,
        cycle_utc,
        metar_age,
        state_value,
        f"grade={grade_key}; metar={metar_key}; daymax={daymax_key}; fetched={fetched_key}; cycle={cycle_key}; age={metar_age_key}; state={state_key}",
    ]


def _ascii_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [len(header) for header in headers]
    for row in rows:
        for idx, value in enumerate(row):
            widths[idx] = max(widths[idx], len(str(value)))

    def fmt(row: Sequence[str]) -> str:
        return "| " + " | ".join(str(value).ljust(widths[idx]) for idx, value in enumerate(row)) + " |"

    border = "+-" + "-+-".join("-" * width for width in widths) + "-+"
    lines = [border, fmt(headers), border]
    lines.extend(fmt(row) for row in rows)
    lines.append(border)
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Print freshness diagnostics for day_state.json.")
    parser.add_argument("--path", help="Optional day-state JSON/JSONL path relative to project root.")
    args = parser.parse_args()

    path = _find_state_path(args.path)
    state = _load_json_or_jsonl(path)
    rows = [_row_for_station(icao, station) for icao, station in _station_items(state)]

    headers = [
        "ICAO",
        "Grade",
        "METAR obs time",
        "Day max recorded",
        "Fetched/updated at",
        "QC cycle UTC",
        "METAR age min",
        "Day state",
        "Resolved keys",
    ]

    print(f"State file: {path}")
    print(f"Stations: {len(rows)}")
    print(_ascii_table(headers, rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
