"""IO and index helpers for ``weather_brain_gap_repair_board``.

These helpers intentionally avoid gap classification or repair-priority logic.
They only normalize board inputs into small lookup maps used by the active
gap-repair entrypoint.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def ladder_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped.setdefault(icao, []).append(row)

    def score(row: Mapping[str, Any]) -> tuple[int, str]:
        action = str(row.get("action") or "")
        is_historical_backfill = action == "backfill_market_bucket_coverage_lesson"
        date = str(row.get("local_date") or row.get("latest_surface_date") or "")
        return (0 if is_historical_backfill else 1, date)

    return {icao: max(candidates, key=score) for icao, candidates in grouped.items()}


def ladder_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def select_ladder_row(
    *,
    icao: str,
    local_date: str,
    ladder_map: Mapping[str, Mapping[str, Any]],
    ladder_date_map: Mapping[tuple[str, str], Mapping[str, Any]],
) -> Mapping[str, Any]:
    if local_date and (icao, local_date) in ladder_date_map:
        return ladder_date_map[(icao, local_date)]
    fallback = ladder_map.get(icao, {})
    fallback_date = str(fallback.get("local_date") or "")
    if local_date and fallback_date and fallback_date != local_date:
        return {}
    return fallback


def latest_truth_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        key = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or "")
        old_row = out.get(icao) or {}
        old_key = str(old_row.get("detected_at_utc") or old_row.get("snapshot_hour_utc") or "")
        if icao not in out or key >= old_key:
            out[icao] = row
    return out
