"""IO and index helpers for weather brain paper simulation.

Pure normalization helpers only. They do not decide paper permissions, score
outcomes, update history, publish Telegram, or touch live/order state.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timezone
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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def parse_date(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def latest_truth_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if not icao or not local_date:
            continue
        key_tuple = (icao, local_date)
        key = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or "")
        old_key = str((out.get(key_tuple) or {}).get("detected_at_utc") or (out.get(key_tuple) or {}).get("snapshot_hour_utc") or "")
        if key_tuple not in out or key >= old_key:
            out[key_tuple] = row
    return out


def preflip_by_icao_date_bucket(payload: Mapping[str, Any]) -> dict[tuple[str, str, int], Mapping[str, Any]]:
    out: dict[tuple[str, str, int], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        bucket = bucket_int(row.get("candidate_next_bucket"))
        if bucket is None and str(row.get("candidate_bucket_source") or "") == "bucket_hold_primary":
            bucket = bucket_int(row.get("primary_bucket"))
        if icao and local_date and bucket is not None:
            out[(icao, local_date, bucket)] = row
    return out


def preflip_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def latest_decision_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        old_key = str((out.get(icao) or {}).get("generated_at_utc") or (out.get(icao) or {}).get("snapshot_hour_utc") or "")
        key = str(row.get("generated_at_utc") or row.get("snapshot_hour_utc") or "")
        if icao not in out or key >= old_key:
            out[icao] = row
    return out
