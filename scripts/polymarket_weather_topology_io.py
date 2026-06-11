"""IO helpers for ``polymarket_weather_topology_watchdog``.

These helpers only parse/read JSON and count open child markets in already
built payloads. They do not discover markets, fetch network data, or change
topology policy decisions.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json_text(raw: str) -> Any:
    try:
        return json.loads(raw)
    except Exception:
        return None


def read_json_file(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def open_child_markets(payload: Mapping[str, Any]) -> int:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    if summary.get("open_child_markets") is not None:
        try:
            return int(summary.get("open_child_markets") or 0)
        except (TypeError, ValueError):
            return 0
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    return sum(int(row.get("open_child_market_count") or 0) for row in rows if isinstance(row, Mapping))
