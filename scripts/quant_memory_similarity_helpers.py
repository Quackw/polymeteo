from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, Optional


@dataclass(frozen=True)
class SimilarDay:
    local_date: str
    observed_temp_c: float
    daily_tmax_c: float
    wind_speed_kmh: Optional[float] = None
    cloud_cover_pct: Optional[float] = None
    shortwave_radiation_wm2: Optional[float] = None


@dataclass(frozen=True)
class ForecastErrorDay:
    local_date: str
    anchor_tmax_c: float
    daily_tmax_c: float
    forecast_error_c: float
    wind_speed_kmh: Optional[float] = None
    cloud_cover_pct: Optional[float] = None
    shortwave_radiation_wm2: Optional[float] = None


FORECAST_ERROR_ANCHOR_COLUMNS = (
    "anchor_tmax_c",
    "anchor_tmax",
    "gamma_anchor_tmax_c",
    "gamma_anchor_tmax",
    "morning_anchor_tmax_c",
    "morning_anchor_tmax",
    "open_meteo_anchor_tmax_c",
    "open_meteo_anchor_tmax",
    "open_meteo_tmax_c",
    "open_meteo_tmax",
    "forecast_anchor_tmax_c",
    "forecast_anchor_tmax",
    "forecast_tmax_c",
    "forecast_tmax",
    "predicted_max_c",
    "predicted_max",
)

DAILY_WIND_KMH_COLUMNS = (
    "avg_wind_speed_kmh",
    "wind_speed_kmh",
    "wind_kmh",
    "peak_hour_wind_kmh",
)
DAILY_WIND_KT_COLUMNS = (
    "avg_wind_speed_kt",
    "wind_speed_kt",
    "wind_kt",
    "peak_hour_wind_kt",
)
DAILY_CLOUD_COLUMNS = (
    "avg_cloud_cover_pct",
    "cloud_cover_pct",
    "cloud_pct",
    "peak_hour_cloud_cover_pct",
)
DAILY_SHORTWAVE_COLUMNS = (
    "avg_shortwave_radiation_wm2",
    "shortwave_radiation_wm2",
    "shortwave_wm2",
    "peak_hour_shortwave_wm2",
)

_CLOUD_CODE_TO_PCT = {
    "CAVOK": 0.0,
    "CLR": 0.0,
    "SKC": 0.0,
    "NSC": 0.0,
    "NCD": 0.0,
    "FEW": 20.0,
    "SCT": 45.0,
    "BKN": 75.0,
    "OVC": 100.0,
}


def _safe_float(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        text = str(value).strip()
        if text == "" or text.lower() in {"nan", "none", "null"}:
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def _clamp_pct(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return max(0.0, min(100.0, float(value)))


def _cloud_cover_from_text(value: object) -> Optional[float]:
    text = str(value or "").strip().upper()
    if not text:
        return None
    numeric = _safe_float(text)
    if numeric is not None:
        return _clamp_pct(numeric * 12.5 if numeric <= 8 else numeric)

    matches = []
    for code, pct in _CLOUD_CODE_TO_PCT.items():
        if re.search(rf"\b{code}\d{{0,4}}\b", text) or code in text.split():
            matches.append(pct)
    if matches:
        return max(matches)
    if "CIG" in text:
        return 100.0
    return None


def _row_wind_speed_kmh(row: Dict[str, object]) -> Optional[float]:
    for key in ("wind_speed_kmh", "wind_kmh"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    for key in ("wind_speed_kt", "wind_kt", "sknt"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value * 1.852
    for key in ("wind_speed_ms", "wind_ms"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value * 3.6
    return _safe_float(row.get("wind_speed"))


def _row_cloud_cover_pct(row: Dict[str, object]) -> Optional[float]:
    for key in ("cloud_cover_pct", "cloud_cover", "cloud_total", "cloud_fraction"):
        value = _safe_float(row.get(key))
        if value is not None:
            return _clamp_pct(value * 100.0 if key == "cloud_fraction" and value <= 1 else value)
    for key in ("cloud_cover_category", "cloud_code", "cloud_oktas", "clouds", "sky"):
        value = _cloud_cover_from_text(row.get(key))
        if value is not None:
            return value
    return None


def _row_shortwave_radiation(row: Dict[str, object]) -> Optional[float]:
    for key in ("shortwave_radiation", "shortwave", "sun_shortwave_wm2", "radiation"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    return None


def _first_float(row: Dict[str, object], keys: Iterable[str]) -> Optional[float]:
    for key in keys:
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    return None


def _row_anchor_tmax(row: Dict[str, object]) -> Optional[float]:
    return _first_float(row, FORECAST_ERROR_ANCHOR_COLUMNS)


def _row_daily_wind_speed_kmh(row: Dict[str, object]) -> Optional[float]:
    value = _first_float(row, DAILY_WIND_KMH_COLUMNS)
    if value is not None:
        return value
    value = _first_float(row, DAILY_WIND_KT_COLUMNS)
    if value is not None:
        return value * 1.852
    return None


def _row_daily_cloud_cover_pct(row: Dict[str, object]) -> Optional[float]:
    value = _first_float(row, DAILY_CLOUD_COLUMNS)
    if value is not None:
        return _clamp_pct(value)
    return _cloud_cover_from_text(
        row.get("cloud_cover_category")
        or row.get("cloud_code")
        or row.get("clouds")
        or row.get("sky")
        or ""
    )


def _row_daily_shortwave_radiation(row: Dict[str, object]) -> Optional[float]:
    return _first_float(row, DAILY_SHORTWAVE_COLUMNS)


def _regime_matches(
    *,
    row_wind_kmh: Optional[float],
    current_wind_kmh: Optional[float],
    wind_tolerance_kmh: float,
    row_cloud_pct: Optional[float],
    current_cloud_pct: Optional[float],
    cloud_tolerance_pct: float,
    row_shortwave_wm2: Optional[float],
    current_shortwave_wm2: Optional[float],
    shortwave_tolerance_wm2: float,
) -> tuple[bool, str]:
    if current_wind_kmh is not None:
        if row_wind_kmh is None:
            return False, "wind_missing"
        if abs(float(row_wind_kmh) - float(current_wind_kmh)) > float(wind_tolerance_kmh):
            return False, "wind_mismatch"

    if current_cloud_pct is not None:
        if row_cloud_pct is None:
            return False, "cloud_missing"
        if abs(float(row_cloud_pct) - float(current_cloud_pct)) > float(cloud_tolerance_pct):
            return False, "cloud_mismatch"

    if current_shortwave_wm2 is not None:
        if row_shortwave_wm2 is None:
            return False, "shortwave_missing"
        if abs(float(row_shortwave_wm2) - float(current_shortwave_wm2)) > float(shortwave_tolerance_wm2):
            return False, "shortwave_mismatch"

    return True, ""


def _parse_local_datetime(value: object) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    match = re.search(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})", text)
    if not match:
        return None
    try:
        return datetime.fromisoformat(f"{match.group(1)}T{match.group(2)}:{match.group(3)}:00")
    except ValueError:
        return None


def _iter_hourly_rows(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)
