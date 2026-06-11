"""IO and local-date helpers for ``polymeteo_2_0_daily_shortlist``.

These helpers only read JSON and answer whether a row belongs to the current
market-local day. They do not rank shortlist rows or change operator actions.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from core.time_oracle import TimeOracle


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default
    return payload if isinstance(payload, type(default)) else default


def current_market_local_date(icao: Any, *, now: Optional[datetime] = None) -> Optional[str]:
    code = str(icao or "").strip().upper()
    if not code:
        return None
    current = now or datetime.now(timezone.utc)
    try:
        return TimeOracle.get_local_time(code, now_utc=current).date().isoformat()
    except Exception:
        return None


def is_current_market_day(row: Mapping[str, Any], *, now: Optional[datetime] = None) -> bool:
    local_date = str(row.get("local_date") or "").strip()
    current_date = current_market_local_date(row.get("icao"), now=now)
    return bool(local_date and current_date and local_date == current_date)
