from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from project_paths import data_file


MOSCOW_ICAO = "UUWW"
LIVE_ARCHIVE_PATH = data_file("moscow/live_archive.jsonl")
SCHEMA_VERSION = 1


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_round(value: Any, digits: int = 1) -> Optional[float]:
    number = _safe_float(value)
    return round(number, digits) if number is not None else None


def _safe_int(value: Any) -> Optional[int]:
    if value in (None, "", "?"):
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _parse_now(now_utc: Optional[datetime]) -> datetime:
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _derive_observation_time_utc(metar: Dict[str, Any], now_utc: datetime) -> Optional[str]:
    time_text = _clean(metar.get("time_utc")).replace("Z", "")
    if ":" in time_text:
        try:
            hour_text, minute_text = time_text.split(":", 1)[:2]
            candidate = now_utc.replace(
                hour=int(hour_text),
                minute=int(minute_text),
                second=0,
                microsecond=0,
            )
        except ValueError:
            candidate = None
        if candidate is not None:
            if candidate > now_utc + timedelta(hours=2):
                candidate -= timedelta(days=1)
            elif now_utc - candidate > timedelta(hours=22):
                candidate += timedelta(days=1)
            return candidate.isoformat(timespec="minutes").replace("+00:00", "Z")

    age_min = _safe_float(metar.get("obs_age_min"))
    if age_min is not None and 0 <= age_min <= 36 * 60:
        observed = now_utc - timedelta(minutes=age_min)
        observed = observed.replace(second=0, microsecond=0)
        return observed.isoformat(timespec="minutes").replace("+00:00", "Z")

    return None


def _row_key(row: Dict[str, Any]) -> str:
    raw_hash = hashlib.sha1(_clean(row.get("raw_observation")).encode("utf-8")).hexdigest()[:12]
    parts = [
        _clean(row.get("icao")),
        _clean(row.get("obs_time_utc")),
        _clean(row.get("source_name")),
        _clean(row.get("temperature_c")),
        raw_hash,
    ]
    return "|".join(parts)


def _source_quality(source_name: str, metar: Dict[str, Any], missing_fields: List[str]) -> str:
    source = source_name.lower()
    if "cache" in source:
        return "cached_support_only"
    if "noaa" in source:
        return "primary_live" if not missing_fields else "primary_live_partial"
    if "aviation" in source or "checkwx" in source:
        return "fallback_live" if not missing_fields else "fallback_live_partial"
    if metar:
        return "support_live_partial" if missing_fields else "support_live"
    return "missing"


def build_moscow_live_archive_row(
    *,
    cfg: Dict[str, Any],
    station_state: Dict[str, Any],
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    icao = _clean(cfg.get("icao") or station_state.get("icao") or MOSCOW_ICAO).upper()
    if icao != MOSCOW_ICAO:
        return None
    metar = station_state.get("last_metar") or {}
    if not metar:
        return None
    temp_c = _safe_round(
        metar.get("temp_c_precise") if metar.get("temp_c_precise") is not None else metar.get("temp_c"),
        1,
    )
    if temp_c is None:
        return None
    now = _parse_now(now_utc)
    obs_time_utc = _derive_observation_time_utc(metar, now)
    raw_observation = _clean(metar.get("raw") or metar.get("_source_raw") or station_state.get("last_metar_raw"))
    source_name = _clean(metar.get("source") or station_state.get("last_good_metar_source") or "unknown")
    missing_fields = [
        name
        for name, value in {
            "obs_time_utc": obs_time_utc,
            "dew_point_c": metar.get("dewpoint_c_precise") if metar.get("dewpoint_c_precise") is not None else metar.get("dewpoint_c"),
            "pressure_hpa": metar.get("qnh_hpa"),
            "wind_speed_kt": metar.get("wind_kt"),
            "wind_direction": metar.get("wind_dir"),
            "visibility_m": metar.get("visibility_m"),
            "raw_observation": raw_observation,
        }.items()
        if value in (None, "")
    ]
    row: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "recorded_at_utc": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "icao": MOSCOW_ICAO,
        "city": cfg.get("name") or "Moscow",
        "station_tz": cfg.get("tz") or "Europe/Moscow",
        "obs_time_utc": obs_time_utc,
        "obs_age_min": _safe_int(metar.get("obs_age_min")),
        "temperature_c": temp_c,
        "dew_point_c": _safe_round(
            metar.get("dewpoint_c_precise") if metar.get("dewpoint_c_precise") is not None else metar.get("dewpoint_c"),
            1,
        ),
        "pressure_hpa": _safe_round(metar.get("qnh_hpa"), 1),
        "wind_speed_kt": _safe_round(metar.get("wind_kt"), 1),
        "wind_direction": metar.get("wind_dir"),
        "wind_gust_kt": _safe_round(metar.get("wind_gust"), 1),
        "clouds": ",".join(str(item) for item in (metar.get("sky") or [])),
        "cavok": bool(metar.get("cavok")),
        "visibility_m": _safe_int(metar.get("visibility_m")),
        "phenomena": ",".join(str(item) for item in (metar.get("phenomena") or [])),
        "source_name": source_name,
        "source_quality": _source_quality(source_name, metar, missing_fields),
        "missing_fields": ";".join(missing_fields),
        "raw_observation": raw_observation,
        "runtime_day_max_c": _safe_round(station_state.get("day_max"), 1),
        "runtime_day_max_time_local": station_state.get("day_max_time_local"),
        "runtime_predicted_max_c": _safe_round(station_state.get("predicted_max"), 1),
        "runtime_confidence": _safe_round(station_state.get("confidence"), 1),
    }
    row["row_key"] = _row_key(row)
    return row


def _tail_lines(path: Path, max_lines: int = 500) -> List[str]:
    if not path.exists():
        return []
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            end = handle.tell()
            size = min(end, 256 * 1024)
            handle.seek(end - size)
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    return text.splitlines()[-max_lines:]


def _recent_keys(path: Path) -> set[str]:
    keys: set[str] = set()
    for line in _tail_lines(path):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = _clean(payload.get("row_key"))
        if key:
            keys.add(key)
    return keys


def append_moscow_live_archive_row(
    *,
    cfg: Dict[str, Any],
    station_state: Dict[str, Any],
    path: Optional[Path] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    archive_path = path or LIVE_ARCHIVE_PATH
    row = build_moscow_live_archive_row(cfg=cfg, station_state=station_state, now_utc=now_utc)
    if row is None:
        return {"status": "skipped", "reason": "not_moscow_or_missing_observation", "path": str(archive_path)}
    if row["row_key"] in _recent_keys(archive_path):
        return {"status": "duplicate", "reason": "row_key_seen_recently", "row_key": row["row_key"], "path": str(archive_path)}
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with archive_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    return {"status": "appended", "row_key": row["row_key"], "path": str(archive_path), "obs_time_utc": row.get("obs_time_utc")}


def load_moscow_live_archive(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    archive_path = path or LIVE_ARCHIVE_PATH
    if not archive_path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with archive_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows
