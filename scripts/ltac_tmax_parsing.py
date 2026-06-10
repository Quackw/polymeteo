"""Parsing and unit helpers for the LTAC Tmax analysis pipeline."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


MISSING_TOKENS = {"", "M", "NULL", "null", "None", "nan", "NaN"}


def extract_label(html_text: str, label: str) -> str:
    plain = re.sub(r"<[^>]+>", "\n", html_text)
    plain = re.sub(r"[ \t\r\f\v]+", " ", plain)
    plain = re.sub(r"\n+", "\n", plain)
    pattern = re.compile(rf"{re.escape(label)}\s*[:|]?\s*\n?\s*([^\n]+)", re.IGNORECASE)
    match = pattern.search(plain)
    return match.group(1).strip() if match else ""


def parse_iem_metadata(site_path: Path) -> Dict[str, str]:
    html_text = site_path.read_text(encoding="utf-8", errors="replace")
    return {
        "station_identifier": extract_label(html_text, "Station Identifier"),
        "station_name": extract_label(html_text, "Station Name"),
        "network": extract_label(html_text, "Network"),
        "latitude": extract_label(html_text, "Latitude"),
        "longitude": extract_label(html_text, "Longitude"),
        "elevation_m": extract_label(html_text, "Elevation [m]"),
        "time_zone": extract_label(html_text, "Time Zone"),
        "archive_begin": extract_label(html_text, "Archive Begin"),
        "archive_end": extract_label(html_text, "Archive End"),
    }


def maybe_float(value: object) -> float:
    if pd.isna(value):
        return np.nan
    text = str(value).strip()
    if text in MISSING_TOKENS:
        return np.nan
    try:
        return float(text)
    except ValueError:
        return np.nan


def coalesce_numeric(*values: object) -> float:
    for value in values:
        number = maybe_float(value)
        if pd.notna(number):
            return float(number)
    return np.nan


def parse_encoded_number(value: object, missing_codes: Sequence[str], scale: float = 1.0) -> float:
    if pd.isna(value):
        return np.nan
    text = str(value).strip()
    if text in MISSING_TOKENS:
        return np.nan
    if "," in text:
        text = text.split(",", 1)[0].strip()
    if text in missing_codes:
        return np.nan
    try:
        return float(text) / scale
    except ValueError:
        return np.nan


def parse_noaa_temperature(value: object) -> float:
    text = "" if pd.isna(value) else str(value).strip()
    if "," in text:
        return parse_encoded_number(text, missing_codes={"9999", "+9999", "-9999"}, scale=10.0)
    number = maybe_float(value)
    if pd.notna(number) and abs(number) > 200:
        return number / 10.0
    return number


def parse_noaa_pressure(value: object) -> float:
    text = "" if pd.isna(value) else str(value).strip()
    if "," in text:
        return parse_encoded_number(text, missing_codes={"99999", "9999"}, scale=10.0)
    number = maybe_float(value)
    if pd.notna(number) and number > 2000:
        return number / 10.0
    return number


def parse_noaa_ma1(value: object) -> Tuple[float, float]:
    if pd.isna(value):
        return np.nan, np.nan
    text = str(value).strip()
    if text in MISSING_TOKENS:
        return np.nan, np.nan
    parts = [part.strip() for part in text.split(",")]
    altimeter_hpa = np.nan
    station_pressure_hpa = np.nan
    if len(parts) >= 1 and parts[0] not in {"99999", "9999", "+9999", "-9999"}:
        try:
            raw = float(parts[0])
            altimeter_hpa = raw / 10.0 if raw > 2000 else raw
        except ValueError:
            pass
    if len(parts) >= 3 and parts[2] not in {"99999", "9999", "+9999", "-9999"}:
        try:
            raw = float(parts[2])
            station_pressure_hpa = raw / 10.0 if raw > 2000 else raw
        except ValueError:
            pass
    return altimeter_hpa, station_pressure_hpa


def parse_noaa_wnd(value: object) -> Tuple[float, float]:
    if pd.isna(value):
        return np.nan, np.nan
    parts = [part.strip() for part in str(value).split(",")]
    wind_dir = np.nan
    wind_speed = np.nan
    if len(parts) >= 1 and parts[0] not in {"999"}:
        try:
            wind_dir = float(parts[0])
        except ValueError:
            pass
    if len(parts) >= 4 and parts[3] not in {"9999"}:
        try:
            wind_speed = float(parts[3]) / 10.0
        except ValueError:
            pass
    return wind_dir, wind_speed


def parse_noaa_gust(value: object) -> float:
    if pd.isna(value):
        return np.nan
    parts = [part.strip() for part in str(value).split(",")]
    for part in parts:
        if part and part not in {"9999", "99999"}:
            try:
                raw = float(part)
            except ValueError:
                continue
            return raw / 10.0 if raw > 200 else raw
    return np.nan


def parse_noaa_visibility(value: object) -> float:
    text = "" if pd.isna(value) else str(value).strip()
    if "," in text:
        return parse_encoded_number(text, missing_codes={"999999", "99999"}, scale=1.0)
    return maybe_float(value)


def ft_to_m(ft_value: float) -> float:
    return ft_value * 0.3048 if pd.notna(ft_value) else np.nan


def inhg_to_hpa(inhg: float) -> float:
    return inhg * 33.8638866667 if pd.notna(inhg) else np.nan


def miles_to_meters(miles: float) -> float:
    return miles * 1609.344 if pd.notna(miles) else np.nan


def knots_to_ms(knots: float) -> float:
    return knots * 0.514444 if pd.notna(knots) else np.nan


def normalize_weather_codes(value: object) -> Optional[str]:
    if pd.isna(value):
        return None
    text = str(value).strip()
    return None if text in MISSING_TOKENS else text


def cloud_code_to_fraction(code: object) -> float:
    if pd.isna(code):
        return np.nan
    code_upper = str(code).strip().upper()
    mapping = {
        "CLR": 0.0,
        "SKC": 0.0,
        "NSC": 0.0,
        "NCD": 0.0,
        "FEW": 0.125,
        "SCT": 0.375,
        "BKN": 0.75,
        "OVC": 1.0,
        "VV": 1.0,
    }
    return mapping.get(code_upper, np.nan)


def wind_sector(direction_deg: float) -> Optional[str]:
    if pd.isna(direction_deg):
        return None
    sectors = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    idx = int(((direction_deg % 360) + 22.5) // 45) % 8
    return sectors[idx]


def circular_diff_deg(a: float, b: float) -> float:
    if pd.isna(a) or pd.isna(b):
        return np.nan
    return ((a - b + 180.0) % 360.0) - 180.0
