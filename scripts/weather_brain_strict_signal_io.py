"""IO and small normalization helpers for strict paper signal board.

Pure helpers only. They do not classify strict candidates, relax gates, send
Telegram messages, or touch live/risk/order state.
"""

from __future__ import annotations

import json
import math
from collections import Counter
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


def rows_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def rows_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def rows_by_icao_date_strategy(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        strategy = str(row.get("strategy") or "").strip()
        if icao and local_date and strategy:
            out[(icao, local_date, strategy)] = row
    return out


def rows_grouped_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], list[Mapping[str, Any]]]:
    out: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out.setdefault((icao, local_date), []).append(row)
    return out


def timing_summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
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


def safe_int(value: Any) -> int | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        return int(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def signal_signature(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("strategy") or ""),
            str(row.get("side") or ""),
            str(row.get("strategy_bucket") or ""),
            str(row.get("entry_price_raw") or row.get("entry_price") or ""),
        ]
    )


def top_counter_rows(counter: Counter[Any], *, limit: int = 12) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key, count in counter.most_common(limit):
        if isinstance(key, tuple):
            item = {f"key_{idx + 1}": value for idx, value in enumerate(key)}
        else:
            item = {"key": key}
        item["rows"] = count
        out.append(item)
    return out
