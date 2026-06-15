"""Pure utility helpers for the weather-brain go/no-go control board."""

from __future__ import annotations

import json
import math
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
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def rows_grouped_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped.setdefault(icao, []).append(row)
    return grouped


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def supported_rows(
    payload: Mapping[str, Any],
    *,
    supported_permission: str,
    closed_outcomes: set[str],
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    supported = [row for row in rows(payload) if str(row.get("paper_permission") or "") == supported_permission]
    closed = [row for row in supported if str(row.get("paper_outcome") or "") in closed_outcomes]
    return supported, closed


def money_lane_strategies(
    payload: Mapping[str, Any],
    *,
    fallback_strategies: set[str],
) -> set[str]:
    summary_map = summary(payload)
    strategies = {
        str(item).strip()
        for item in (summary_map.get("money_candidate_strategies") or [])
        if str(item).strip()
    }
    return strategies or set(fallback_strategies)
