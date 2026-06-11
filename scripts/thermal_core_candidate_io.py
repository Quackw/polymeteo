"""Input/time helpers for ``thermal_core_candidate_generator``.

These helpers keep the active generator focused on candidate construction. They
only read recent feature-log rows and normalize current local-date grouping.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from core.time_oracle import TimeOracle


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_recent_jsonl(path: Path, *, max_rows: int) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines: deque[str]
    try:
        with path.open("r", encoding="utf-8") as handle:
            lines = deque(handle, maxlen=max_rows)
    except OSError:
        return []
    rows: list[dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def current_market_local_date(icao: str, *, current: Optional[datetime] = None) -> Optional[str]:
    current = current or datetime.now(timezone.utc)
    try:
        return TimeOracle.get_local_time(icao, now_utc=current).date().isoformat()
    except Exception:
        return None


def grouped_current_feature_rows(
    feature_rows: Sequence[Mapping[str, Any]],
    *,
    current: Optional[datetime] = None,
) -> dict[tuple[str, str], list[Mapping[str, Any]]]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    current_dt = current or datetime.now(timezone.utc)
    for row in feature_rows:
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("target_local_date") or "").strip()
        if not icao or not local_date:
            continue
        today = current_market_local_date(icao, current=current_dt)
        if today and local_date != today:
            continue
        grouped[(icao, local_date)].append(row)
    return dict(grouped)
