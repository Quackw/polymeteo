"""Display-only Today Strategy Desk context for station cards."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from project_paths import BASE_DIR


DEFAULT_DESK_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.json"

_CACHE: Dict[Path, Tuple[float, Mapping[Tuple[str, str], list[Mapping[str, Any]]]]] = {}


def _safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _round_half_up(value: Any) -> Optional[int]:
    parsed = _safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


def _load_index(path: Path) -> Mapping[Tuple[str, str], list[Mapping[str, Any]]]:
    if not path.exists():
        return {}
    mtime = path.stat().st_mtime
    cached = _CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    rows = payload.get("rows") if isinstance(payload, dict) else []
    indexed: Dict[Tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            indexed.setdefault((icao, local_date), []).append(row)

    _CACHE[path] = (mtime, indexed)
    return indexed


def _priority_rank(row: Mapping[str, Any]) -> tuple[int, float]:
    priority = {"high": 0, "medium": 1, "low": 2}.get(str(row.get("priority") or ""), 3)
    score = _safe_float(row.get("priority_score")) or 0.0
    return priority, -score


def desk_context_for(
    icao: str,
    local_date: str,
    *,
    target_bucket: Any = None,
    desk_json: Path = DEFAULT_DESK_JSON,
) -> Optional[Dict[str, Any]]:
    """Return compact strategy desk hint for card display.

    This is shadow-only. It reads an already-built report and must not affect
    actual orders, sizing, or live BUY/WAIT/NO strength.
    """

    key = (str(icao or "").upper(), str(local_date or ""))
    if not key[0] or not key[1]:
        return None
    rows = list(_load_index(desk_json).get(key) or [])
    if not rows:
        return None

    target = _round_half_up(target_bucket)
    if target is not None:
        target_rows = [row for row in rows if _round_half_up(row.get("bucket_c")) == target]
        if target_rows:
            rows = target_rows

    rows.sort(key=_priority_rank)
    row = rows[0]
    priority = str(row.get("priority") or "low")
    battle_side = str(row.get("battle_side") or "")
    if not battle_side:
        battle_side = "NO" if priority in {"high", "medium"} else "WATCH"
    battle_label = str(row.get("battle_label") or ("NO" if battle_side == "NO" else "только наблюдать"))
    return {
        "available": True,
        "mode": "shadow_only",
        "source": "today_strategy_desk",
        "desk_json": str(desk_json),
        "icao": key[0],
        "local_date": key[1],
        "bucket_c": _round_half_up(row.get("bucket_c")),
        "battle_side": battle_side,
        "battle_label": battle_label,
        "priority": priority,
        "desk_action": row.get("desk_action"),
        "priority_score": _safe_float(row.get("priority_score")),
        "yes_probability": _safe_float(row.get("yes_probability")),
        "no_price": _safe_float(row.get("no_price")),
        "edge_pct": _safe_float(row.get("edge_pct")),
        "reason": row.get("watch_instruction") or row.get("why_model_no") or "today desk shadow-only",
    }
