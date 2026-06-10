"""Observation and METAR parsing helpers for signal_alerter.

Pure helpers only: no runtime reads, no Telegram sends, no alert decisions.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, Mapping, Optional

from scripts.signal_alerter_formatting import _safe_float
from scripts.signal_alerter_runtime_config import FALSE_CAP_CLEAR_SKY_CODES


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _metar_observation_time(raw_metar: Any, reference_time: Optional[datetime]) -> Optional[datetime]:
    match = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", str(raw_metar or ""))
    if not match:
        return None
    reference = reference_time or datetime.now(timezone.utc)
    day = int(match.group(1))
    hour = int(match.group(2))
    minute = int(match.group(3))
    try:
        observed = reference.replace(day=day, hour=hour, minute=minute, second=0, microsecond=0)
    except ValueError:
        return None

    # METAR day stamps can cross month boundaries around UTC midnight.
    if observed - reference > timedelta(days=15):
        observed = observed - timedelta(days=31)
    elif reference - observed > timedelta(days=15):
        observed = observed + timedelta(days=31)
    return observed.astimezone(timezone.utc)


def _parse_metar_temp_token(value: str) -> Optional[float]:
    value = str(value or "").strip().upper()
    if not value:
        return None
    sign = -1.0 if value.startswith("M") else 1.0
    digits = value[1:] if value.startswith("M") else value
    if not digits.isdigit():
        return None
    return sign * float(int(digits))


def _metar_air_temp(raw_metar: Any) -> Optional[float]:
    match = re.search(r"\b(M?\d{2})/(M?\d{2})\b", str(raw_metar or "").upper())
    if not match:
        return None
    return _parse_metar_temp_token(match.group(1))


def _metar_dew_point(raw_metar: Any) -> Optional[float]:
    match = re.search(r"\b(M?\d{2})/(M?\d{2})\b", str(raw_metar or "").upper())
    if not match:
        return None
    return _parse_metar_temp_token(match.group(2))


def _metar_wind_kt(raw_metar: Any) -> Optional[float]:
    match = re.search(r"\b(?:\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?KT\b", str(raw_metar or "").upper())
    if not match:
        return None
    return _safe_float(match.group(1))


def _metar_cloud_category(raw_metar: Any) -> str:
    raw = str(raw_metar or "").upper()
    if "CAVOK" in raw:
        return "CAVOK"
    for code in ("CLR", "SKC", "NSC", "NCD", "FEW", "SCT", "BKN", "OVC"):
        if re.search(rf"\b{code}\d{{0,3}}\b", raw):
            return code
    return ""


def _metar_value(metar: Mapping[str, Any], keys: Iterable[str]) -> Optional[float]:
    for key in keys:
        value = _safe_float(metar.get(key))
        if value is not None:
            return value
    return None


def _metar_cloud_value(metar: Mapping[str, Any], raw_metar: Any) -> str:
    value = str(metar.get("cloud_cover_category") or "").strip().upper()
    if not value and metar.get("cavok"):
        value = "CAVOK"
    if not value:
        sky = metar.get("sky")
        if isinstance(sky, list) and sky:
            value = str(sky[0] or "").strip().upper()[:3]
    return value or _metar_cloud_category(raw_metar)


def _first_non_null(*values: Optional[float]) -> Optional[float]:
    for value in values:
        if value is not None:
            return value
    return None


def _is_clear_sky_category(value: Any) -> bool:
    return str(value or "").strip().upper() in FALSE_CAP_CLEAR_SKY_CODES


def _observation_sample(station_payload: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    metar = station_payload.get("last_good_metar")
    if not isinstance(metar, Mapping):
        metar = station_payload.get("last_metar")
    if not isinstance(metar, Mapping):
        metar = {}

    temp = None
    for candidate in (
        metar.get("temp_c_precise"),
        metar.get("temp_c"),
        station_payload.get("current_temp"),
        station_payload.get("temperature_c"),
        station_payload.get("temp_c"),
    ):
        temp = _safe_float(candidate)
        if temp is not None:
            break
    if temp is None:
        return None

    fetched_at = _parse_iso_datetime(station_payload.get("last_good_metar_at"))
    raw_metar = metar.get("raw") or station_payload.get("last_good_metar_raw") or station_payload.get("last_metar_raw")
    observed_at = _metar_observation_time(raw_metar, fetched_at) or fetched_at
    if observed_at is None:
        return None

    raw_key = str(raw_metar or "").strip()
    key = raw_key or f"{observed_at.isoformat(timespec='minutes')}|{temp:.1f}"
    return {
        "temp": temp,
        "dew_point": _first_non_null(
            _metar_value(metar, ("dew_point_c", "dewpoint_c", "dew_point")),
            _metar_dew_point(raw_metar),
        ),
        "wind_kt": _first_non_null(
            _metar_value(metar, ("wind_speed_knots", "wind_kt")),
            _metar_wind_kt(raw_metar),
        ),
        "cloud_category": _metar_cloud_value(metar, raw_metar),
        "timestamp": observed_at.isoformat(timespec="seconds"),
        "key": key,
    }


def compute_temperature_velocity(
    previous: Optional[Mapping[str, Any]],
    current: Optional[Mapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Return temperature momentum metrics, or None when samples are not comparable."""
    if not isinstance(previous, Mapping) or not isinstance(current, Mapping):
        return None

    current_time = _parse_iso_datetime(current.get("timestamp"))
    previous_time = _parse_iso_datetime(previous.get("timestamp"))
    current_temp = _safe_float(current.get("temp"))
    previous_temp = _safe_float(previous.get("temp"))
    if current_time is None or previous_time is None or current_temp is None or previous_temp is None:
        return None

    minutes = (current_time - previous_time).total_seconds() / 60.0
    if minutes <= 0:
        return None

    delta_t = current_temp - previous_temp
    return {
        "delta_t": delta_t,
        "minutes": minutes,
        "temp_velocity": delta_t / (minutes / 60.0),
    }
