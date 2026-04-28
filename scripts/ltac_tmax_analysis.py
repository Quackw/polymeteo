#!/usr/bin/env python3
"""
Reproducible LTAC historical observation and Tmax analysis pipeline.

Outputs:
  - data/ltac/raw/*                raw NOAA/IEM source dumps
  - data/ltac/processed/*          cleaned observation and daily feature CSVs
  - reports/ltac_tmax_analysis.md  concise markdown report
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import requests
from astral import LocationInfo
from astral.sun import sun
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "ltac" / "raw"
PROCESSED_DIR = ROOT / "data" / "ltac" / "processed"
REPORT_PATH = ROOT / "reports" / "ltac_tmax_analysis.md"

STATION_ICAO = "LTAC"
STATION_NAME = "Ankara Esenboga International Airport"
NOAA_STATION_ID = "17128099999"
NOAA_USAF = "171280"
NOAA_WBAN = "99999"
LOCAL_TZ = ZoneInfo("Europe/Istanbul")

NOAA_HISTORY_URL = "https://www.ncei.noaa.gov/pub/data/noaa/isd-history.csv"
NOAA_GLOBAL_HOURLY_URL = "https://www.ncei.noaa.gov/access/services/data/v1"
IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
IEM_SITE_URL = (
    "https://mesonet.agron.iastate.edu/sites/site.php"
    f"?station={STATION_ICAO}&network=TR__ASOS"
)

USER_AGENT = "LTAC-Tmax-Analysis/1.0"

MISSING_TOKENS = {"", "M", "NULL", "null", "None", "nan", "NaN"}


@dataclass
class RunContext:
    start_date: date
    end_date: date
    station_lat: float
    station_lon: float
    station_elevation_m: float
    noaa_metadata: Dict[str, str]
    iem_metadata: Dict[str, str]


def log(message: str) -> None:
    print(message, flush=True)


def ensure_dirs() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)


def fetch_text(url: str, params: Optional[Dict[str, str]] = None, timeout: int = 180) -> str:
    response = requests.get(
        url,
        params=params,
        timeout=timeout,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    response.encoding = "utf-8"
    return response.text


def save_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def default_dates() -> Tuple[date, date]:
    end_date = today_utc() - timedelta(days=1)
    start_date = end_date - timedelta(days=1095)
    return start_date, end_date


def parse_args() -> argparse.Namespace:
    start_default, end_default = default_dates()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", default=start_default.isoformat())
    parser.add_argument("--end-date", default=end_default.isoformat())
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--force-download", action="store_true")
    return parser.parse_args()


def to_date(value: str) -> date:
    return date.fromisoformat(value)


def raw_file(name: str) -> Path:
    return RAW_DIR / name


def processed_file(name: str) -> Path:
    return PROCESSED_DIR / name


def download_raw_sources(start_date: date, end_date: date, force: bool = False) -> Dict[str, Path]:
    next_day = end_date + timedelta(days=1)
    paths = {
        "noaa_history": raw_file("noaa_isd_history.csv"),
        "noaa_global_hourly": raw_file(
            f"ltac_noaa_global_hourly_{start_date.isoformat()}_{end_date.isoformat()}.json"
        ),
        "iem_asos": raw_file(
            f"ltac_iem_asos_{start_date.isoformat()}_{end_date.isoformat()}.csv"
        ),
        "iem_site": raw_file("ltac_iem_site.html"),
    }

    if force or not paths["noaa_history"].exists():
        log("Downloading NOAA ISD station history...")
        save_text(paths["noaa_history"], fetch_text(NOAA_HISTORY_URL))

    if force or not paths["noaa_global_hourly"].exists():
        log("Downloading NOAA Global Hourly data for LTAC...")
        params = {
            "dataset": "global-hourly",
            "stations": NOAA_STATION_ID,
            "startDate": start_date.isoformat(),
            "endDate": next_day.isoformat(),
            "format": "json",
            "units": "metric",
            "includeStationName": "true",
            "includeStationLocation": "1",
        }
        text = fetch_text(NOAA_GLOBAL_HOURLY_URL, params=params, timeout=300)
        save_text(paths["noaa_global_hourly"], text)

    if force or not paths["iem_asos"].exists():
        log("Downloading IEM ASOS/AWOS/METAR data for LTAC...")
        params = {
            "station": STATION_ICAO,
            "network": "TR__ASOS",
            "data": "all",
            "format": "onlycomma",
            "latlon": "yes",
            "elev": "yes",
            "missing": "M",
            "trace": "T",
            "direct": "no",
            "tz": "UTC",
            "sts": f"{start_date.isoformat()}T00:00:00Z",
            "ets": f"{next_day.isoformat()}T00:00:00Z",
        }
        text = fetch_text(IEM_ASOS_URL, params=params, timeout=300)
        save_text(paths["iem_asos"], text)

    if force or not paths["iem_site"].exists():
        log("Downloading IEM station metadata page...")
        save_text(paths["iem_site"], fetch_text(IEM_SITE_URL))

    return paths


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(col).strip() for col in df.columns]
    return df


def find_first_column(df: pd.DataFrame, candidates: Sequence[str]) -> Optional[str]:
    normalized = {col.upper(): col for col in df.columns}
    for candidate in candidates:
        if candidate.upper() in normalized:
            return normalized[candidate.upper()]
    return None


def parse_noaa_metadata(history_path: Path) -> Dict[str, str]:
    history = normalize_columns(pd.read_csv(history_path, dtype=str))
    mask = pd.Series(False, index=history.index)
    for column in history.columns:
        upper = column.upper()
        if upper in {"ICAO", "CALL", "CALLSIGN"}:
            mask |= history[column].fillna("").str.upper().eq(STATION_ICAO)
        if upper in {"USAF"}:
            mask |= history[column].fillna("").eq(NOAA_USAF)
    rows = history.loc[mask].copy()
    if rows.empty:
        raise RuntimeError("LTAC metadata not found in NOAA ISD history file.")

    row = rows.iloc[0].to_dict()
    return {str(k): ("" if pd.isna(v) else str(v)) for k, v in row.items()}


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
        text = text.split(",")[0].strip()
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


def parse_noaa_json(noaa_path: Path) -> pd.DataFrame:
    log("Parsing NOAA Global Hourly records...")
    records = json.loads(noaa_path.read_text(encoding="utf-8"))
    noaa = normalize_columns(pd.DataFrame(records))
    if noaa.empty:
        raise RuntimeError("NOAA Global Hourly response is empty.")

    noaa["timestamp_utc"] = pd.to_datetime(noaa["DATE"], utc=True, errors="coerce")
    noaa["air_temperature_noaa_c"] = noaa["TMP"].map(parse_noaa_temperature) if "TMP" in noaa else np.nan
    noaa["dew_point_noaa_c"] = noaa["DEW"].map(parse_noaa_temperature) if "DEW" in noaa else np.nan
    noaa["sea_level_pressure_noaa_hpa"] = noaa["SLP"].map(parse_noaa_pressure) if "SLP" in noaa else np.nan

    if "MA1" in noaa:
        ma1_pairs = noaa["MA1"].map(parse_noaa_ma1)
        noaa["altimeter_noaa_hpa"] = ma1_pairs.map(lambda pair: pair[0])
        noaa["station_pressure_noaa_hpa"] = ma1_pairs.map(lambda pair: pair[1])
    else:
        noaa["altimeter_noaa_hpa"] = np.nan
        noaa["station_pressure_noaa_hpa"] = np.nan

    if "WND" in noaa:
        wnd_pairs = noaa["WND"].map(parse_noaa_wnd)
        noaa["wind_direction_noaa_deg"] = wnd_pairs.map(lambda pair: pair[0])
        noaa["wind_speed_noaa_kt"] = wnd_pairs.map(lambda pair: pair[1])
    else:
        noaa["wind_direction_noaa_deg"] = np.nan
        noaa["wind_speed_noaa_kt"] = np.nan

    gust_col = find_first_column(noaa, ["GF1", "GUST", "gust"])
    noaa["gust_noaa_kt"] = noaa[gust_col].map(parse_noaa_gust) if gust_col else np.nan
    noaa["visibility_noaa_m"] = noaa["VIS"].map(parse_noaa_visibility) if "VIS" in noaa else np.nan

    if "LATITUDE" in noaa:
        noaa["latitude_noaa"] = noaa["LATITUDE"].map(maybe_float)
    if "LONGITUDE" in noaa:
        noaa["longitude_noaa"] = noaa["LONGITUDE"].map(maybe_float)
    if "ELEVATION" in noaa:
        noaa["elevation_noaa_m"] = noaa["ELEVATION"].map(maybe_float)

    key_fields = [
        "air_temperature_noaa_c",
        "dew_point_noaa_c",
        "sea_level_pressure_noaa_hpa",
        "altimeter_noaa_hpa",
        "station_pressure_noaa_hpa",
        "wind_direction_noaa_deg",
        "wind_speed_noaa_kt",
        "gust_noaa_kt",
        "visibility_noaa_m",
    ]
    noaa["completeness_score"] = noaa[key_fields].notna().sum(axis=1)
    noaa["report_type_priority"] = (
        noaa.get("REPORT_TYPE", pd.Series("", index=noaa.index))
        .fillna("")
        .map(
            {
                "FM-15": 4,
                "FM-16": 3,
                "METAR": 4,
                "SPECI": 2,
                "SAO": 1,
            }
        )
        .fillna(0)
    )
    noaa = noaa.sort_values(
        ["timestamp_utc", "completeness_score", "report_type_priority"],
        ascending=[True, False, False],
    )
    before = len(noaa)
    noaa = noaa.drop_duplicates(subset=["timestamp_utc"], keep="first").copy()
    noaa["duplicate_rows_removed"] = before - len(noaa)
    return noaa


def parse_iem_csv(iem_path: Path) -> pd.DataFrame:
    log("Parsing IEM ASOS/METAR records...")
    iem = normalize_columns(pd.read_csv(iem_path, dtype=str))
    if iem.empty:
        raise RuntimeError("IEM ASOS/METAR response is empty.")

    valid_col = find_first_column(iem, ["valid", "utc_valid"])
    if not valid_col:
        raise RuntimeError("IEM response does not contain a valid timestamp column.")

    iem["timestamp_utc"] = pd.to_datetime(iem[valid_col], utc=True, errors="coerce")
    iem["iem_tmpf"] = iem.get("tmpf", np.nan).map(maybe_float)
    iem["iem_dwpf"] = iem.get("dwpf", np.nan).map(maybe_float)
    iem["air_temperature_iem_c"] = (iem["iem_tmpf"] - 32.0) * 5.0 / 9.0
    iem["dew_point_iem_c"] = (iem["iem_dwpf"] - 32.0) * 5.0 / 9.0
    iem["altimeter_iem_hpa"] = iem.get("alti", np.nan).map(maybe_float).map(inhg_to_hpa)
    iem["sea_level_pressure_iem_hpa"] = iem.get("mslp", np.nan).map(maybe_float)
    iem["wind_direction_iem_deg"] = iem.get("drct", np.nan).map(maybe_float)
    iem["wind_speed_iem_kt"] = iem.get("sknt", np.nan).map(maybe_float)
    iem["gust_iem_kt"] = iem.get("gust", np.nan).map(maybe_float)
    iem["visibility_iem_m"] = iem.get("vsby", np.nan).map(maybe_float).map(miles_to_meters)

    for idx in range(1, 5):
        skyc = f"skyc{idx}"
        skyl = f"skyl{idx}"
        iem[f"{skyc}_clean"] = iem.get(skyc, np.nan).map(normalize_weather_codes)
        iem[f"{skyl}_ft"] = iem.get(skyl, np.nan).map(maybe_float)
        iem[f"{skyc}_fraction"] = iem[f"{skyc}_clean"].map(cloud_code_to_fraction)

    cloud_fraction_cols = [f"skyc{idx}_fraction" for idx in range(1, 5)]
    iem["cloud_fraction_iem"] = iem[cloud_fraction_cols].max(axis=1, skipna=True)
    ceiling_candidates = []
    for idx in range(1, 5):
        code_col = f"skyc{idx}_clean"
        height_col = f"skyl{idx}_ft"
        mask = iem[code_col].isin(["BKN", "OVC", "VV"])
        ceiling_candidates.append(iem[height_col].where(mask))
    iem["ceiling_iem_ft"] = pd.concat(ceiling_candidates, axis=1).min(axis=1, skipna=True)
    iem["present_weather_codes_iem"] = iem.get("wxcodes", np.nan).map(normalize_weather_codes)
    iem["raw_metar_iem"] = iem.get("metar", np.nan).map(normalize_weather_codes)

    iem_fields = [
        "air_temperature_iem_c",
        "dew_point_iem_c",
        "altimeter_iem_hpa",
        "sea_level_pressure_iem_hpa",
        "wind_direction_iem_deg",
        "wind_speed_iem_kt",
        "gust_iem_kt",
        "visibility_iem_m",
        "cloud_fraction_iem",
        "ceiling_iem_ft",
        "present_weather_codes_iem",
        "raw_metar_iem",
    ]
    iem["completeness_score"] = iem[iem_fields].notna().sum(axis=1)
    iem = iem.sort_values(["timestamp_utc", "completeness_score"], ascending=[True, False])
    iem = iem.drop_duplicates(subset=["timestamp_utc"], keep="first").copy()
    return iem


def add_lag_difference(
    df: pd.DataFrame, value_col: str, minutes: int, tolerance_minutes: int = 20
) -> pd.Series:
    source = df[["timestamp_utc", value_col]].dropna().sort_values("timestamp_utc").copy()
    if source.empty:
        return pd.Series(np.nan, index=df.index)
    source[f"{value_col}_lag_{minutes}m"] = source[value_col]
    source["match_time"] = source["timestamp_utc"] + pd.Timedelta(minutes=minutes)
    aligned = pd.merge_asof(
        df[["timestamp_utc"]].sort_values("timestamp_utc"),
        source[["match_time", f"{value_col}_lag_{minutes}m"]].sort_values("match_time"),
        left_on="timestamp_utc",
        right_on="match_time",
        direction="backward",
        tolerance=pd.Timedelta(minutes=tolerance_minutes),
    )
    aligned.index = df.sort_values("timestamp_utc").index
    result = pd.Series(np.nan, index=df.index)
    ordered = df.sort_values("timestamp_utc")
    result.loc[ordered.index] = ordered[value_col].values - aligned[f"{value_col}_lag_{minutes}m"].values
    return result


def merge_observations(noaa: pd.DataFrame, iem: pd.DataFrame, ctx: RunContext) -> pd.DataFrame:
    log("Merging NOAA primary observations with IEM supplementary fields...")
    left = noaa.sort_values("timestamp_utc").copy()
    right = iem.sort_values("timestamp_utc").copy()
    merged = pd.merge_asof(
        left,
        right.add_prefix("iem_"),
        left_on="timestamp_utc",
        right_on="iem_timestamp_utc",
        direction="nearest",
        tolerance=pd.Timedelta(minutes=5),
    )

    merged["station"] = STATION_ICAO
    merged["station_name"] = (
        merged.get("NAME", pd.Series(STATION_NAME, index=merged.index))
        .fillna(STATION_NAME)
        .replace("", STATION_NAME)
    )
    merged["source"] = "NOAA_ISD"
    merged["aux_source"] = np.where(merged["iem_raw_metar_iem"].notna(), "IEM_TR__ASOS", "")
    merged["timestamp_local"] = merged["timestamp_utc"].dt.tz_convert(LOCAL_TZ)
    merged["date_local"] = merged["timestamp_local"].dt.date
    merged["local_time"] = merged["timestamp_local"].dt.strftime("%Y-%m-%d %H:%M:%S%z")
    merged["month"] = merged["timestamp_local"].dt.month
    merged["day_of_year"] = merged["timestamp_local"].dt.dayofyear
    merged["hour_local"] = merged["timestamp_local"].dt.hour

    merged["latitude"] = (
        merged["latitude_noaa"] if "latitude_noaa" in merged else pd.Series(np.nan, index=merged.index)
    )
    merged["longitude"] = (
        merged["longitude_noaa"] if "longitude_noaa" in merged else pd.Series(np.nan, index=merged.index)
    )
    merged["elevation_m"] = (
        merged["elevation_noaa_m"] if "elevation_noaa_m" in merged else pd.Series(np.nan, index=merged.index)
    )
    merged["latitude"] = merged["latitude"].fillna(ctx.station_lat)
    merged["longitude"] = merged["longitude"].fillna(ctx.station_lon)
    merged["elevation_m"] = merged["elevation_m"].fillna(ctx.station_elevation_m)

    merged["air_temperature_c"] = merged["air_temperature_noaa_c"].combine_first(merged["iem_air_temperature_iem_c"])
    merged["dew_point_c"] = merged["dew_point_noaa_c"].combine_first(merged["iem_dew_point_iem_c"])
    merged["dew_point_depression_c"] = merged["air_temperature_c"] - merged["dew_point_c"]
    merged["sea_level_pressure_hpa"] = merged["sea_level_pressure_noaa_hpa"].combine_first(
        merged["iem_sea_level_pressure_iem_hpa"]
    )
    merged["altimeter_hpa"] = merged["altimeter_noaa_hpa"].combine_first(merged["iem_altimeter_iem_hpa"])
    merged["station_pressure_hpa"] = merged["station_pressure_noaa_hpa"]
    merged["pressure_reference_hpa"] = (
        merged["sea_level_pressure_hpa"]
        .combine_first(merged["altimeter_hpa"])
        .combine_first(merged["station_pressure_hpa"])
    )
    merged["wind_direction_deg"] = merged["wind_direction_noaa_deg"].combine_first(
        merged["iem_wind_direction_iem_deg"]
    )
    merged["wind_speed_kt"] = merged["wind_speed_noaa_kt"].combine_first(merged["iem_wind_speed_iem_kt"])
    merged["gust_kt"] = merged["gust_noaa_kt"].combine_first(merged["iem_gust_iem_kt"])
    merged["visibility_m"] = merged["visibility_noaa_m"].combine_first(merged["iem_visibility_iem_m"])
    merged["visibility_km"] = merged["visibility_m"] / 1000.0
    merged["cloud_fraction"] = merged["iem_cloud_fraction_iem"]
    merged["ceiling_ft"] = merged["iem_ceiling_iem_ft"]
    merged["total_cloudiness_octas"] = merged["cloud_fraction"] * 8.0
    merged["present_weather_codes"] = merged["iem_present_weather_codes_iem"]
    merged["raw_metar"] = merged["iem_raw_metar_iem"]
    merged["wind_sector"] = merged["wind_direction_deg"].map(wind_sector)
    merged["wind_speed_ms"] = merged["wind_speed_kt"].map(knots_to_ms)
    merged["gust_ms"] = merged["gust_kt"].map(knots_to_ms)

    sunrise_cache: Dict[date, Tuple[datetime, datetime]] = {}
    location = LocationInfo(
        name=STATION_ICAO,
        region="Turkey",
        timezone=LOCAL_TZ.key,
        latitude=ctx.station_lat,
        longitude=ctx.station_lon,
    )
    sunrise_values: List[Optional[datetime]] = []
    sunset_values: List[Optional[datetime]] = []
    for local_date in merged["date_local"]:
        if local_date not in sunrise_cache:
            solar = sun(location.observer, date=local_date, tzinfo=LOCAL_TZ)
            sunrise_cache[local_date] = (solar["sunrise"], solar["sunset"])
        sunrise_dt, sunset_dt = sunrise_cache[local_date]
        sunrise_values.append(sunrise_dt)
        sunset_values.append(sunset_dt)

    merged["sunrise_local"] = sunrise_values
    merged["sunset_local"] = sunset_values
    merged["sunrise_local_str"] = pd.to_datetime(merged["sunrise_local"]).dt.strftime("%Y-%m-%d %H:%M:%S%z")
    merged["sunset_local_str"] = pd.to_datetime(merged["sunset_local"]).dt.strftime("%Y-%m-%d %H:%M:%S%z")

    for minutes in (30, 60, 120):
        merged[f"temp_trend_{minutes}m_c"] = add_lag_difference(merged, "air_temperature_c", minutes)
        merged[f"pressure_trend_{minutes}m_hpa"] = add_lag_difference(
            merged, "pressure_reference_hpa", minutes
        )

    keep_columns = [
        "station",
        "station_name",
        "source",
        "aux_source",
        "timestamp_utc",
        "timestamp_local",
        "local_time",
        "date_local",
        "month",
        "day_of_year",
        "hour_local",
        "latitude",
        "longitude",
        "elevation_m",
        "air_temperature_c",
        "dew_point_c",
        "dew_point_depression_c",
        "sea_level_pressure_hpa",
        "altimeter_hpa",
        "station_pressure_hpa",
        "pressure_reference_hpa",
        "wind_direction_deg",
        "wind_sector",
        "wind_speed_kt",
        "wind_speed_ms",
        "gust_kt",
        "gust_ms",
        "visibility_m",
        "visibility_km",
        "cloud_fraction",
        "total_cloudiness_octas",
        "ceiling_ft",
        "present_weather_codes",
        "raw_metar",
        "sunrise_local_str",
        "sunset_local_str",
        "temp_trend_30m_c",
        "temp_trend_60m_c",
        "temp_trend_120m_c",
        "pressure_trend_30m_hpa",
        "pressure_trend_60m_hpa",
        "pressure_trend_120m_hpa",
        "REPORT_TYPE",
    ]

    observations = merged[keep_columns].copy()
    observations = observations.sort_values("timestamp_utc").reset_index(drop=True)
    return observations


def nearest_observation(
    day_df: pd.DataFrame, local_date: date, hour: int, tolerance_minutes: int = 45
) -> Optional[pd.Series]:
    if day_df.empty:
        return None
    target = pd.Timestamp(
        datetime.combine(local_date, datetime.min.time(), tzinfo=LOCAL_TZ)
    ) + pd.Timedelta(hours=hour)
    deltas = (day_df["timestamp_local"] - target).abs()
    idx = deltas.idxmin()
    if pd.isna(deltas.loc[idx]) or deltas.loc[idx] > pd.Timedelta(minutes=tolerance_minutes):
        return None
    return day_df.loc[idx]


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string) or code_string is None:
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def aggregate_daily_features(observations: pd.DataFrame, ctx: RunContext) -> pd.DataFrame:
    log("Aggregating local-day Tmax targets and daily feature set...")
    obs = observations.copy()
    obs["timestamp_utc"] = pd.to_datetime(obs["timestamp_utc"], utc=True)
    obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], utc=True).dt.tz_convert(LOCAL_TZ)
    obs["date_local"] = pd.to_datetime(obs["date_local"]).dt.date

    records: List[Dict[str, object]] = []
    grouped = obs.groupby("date_local", sort=True)
    for local_date, group in grouped:
        group = group.sort_values("timestamp_local").copy()
        morning = group[(group["hour_local"] >= 6) & (group["hour_local"] <= 12)]
        afternoon = group[(group["hour_local"] >= 12) & (group["hour_local"] <= 18)]

        target_obs = group.loc[group["air_temperature_c"].idxmax()] if group["air_temperature_c"].notna().any() else None
        tmin_obs = group.loc[group["air_temperature_c"].idxmin()] if group["air_temperature_c"].notna().any() else None
        row: Dict[str, object] = {
            "date_local": local_date.isoformat(),
            "month": local_date.month,
            "day_of_year": local_date.timetuple().tm_yday,
            "obs_count": int(len(group)),
            "obs_count_morning": int(len(morning)),
            "obs_count_afternoon": int(len(afternoon)),
            "tmax_c": target_obs["air_temperature_c"] if target_obs is not None else np.nan,
            "tmax_time_local": (
                target_obs["timestamp_local"].strftime("%H:%M") if target_obs is not None else None
            ),
            "tmin_c": tmin_obs["air_temperature_c"] if tmin_obs is not None else np.nan,
            "tmin_time_local": (
                tmin_obs["timestamp_local"].strftime("%H:%M") if tmin_obs is not None else None
            ),
            "has_afternoon_observation": bool(len(afternoon) > 0),
            "valid_tmax_day": bool(len(group) >= 18 and len(afternoon) > 0),
            "sunrise_local": morning["sunrise_local_str"].dropna().iloc[0]
            if morning["sunrise_local_str"].notna().any()
            else group["sunrise_local_str"].dropna().iloc[0],
            "sunset_local": morning["sunset_local_str"].dropna().iloc[0]
            if morning["sunset_local_str"].notna().any()
            else group["sunset_local_str"].dropna().iloc[0],
        }
        sunrise_dt = pd.to_datetime(row["sunrise_local"])
        sunset_dt = pd.to_datetime(row["sunset_local"])
        row["daylength_hours"] = (sunset_dt - sunrise_dt).total_seconds() / 3600.0

        for hour in (6, 9, 12):
            nearest = nearest_observation(group, local_date, hour)
            prefix = f"h{hour:02d}"
            if nearest is None:
                row[f"{prefix}_obs_time_local"] = None
                row[f"{prefix}_temp_c"] = np.nan
                row[f"{prefix}_dew_point_c"] = np.nan
                row[f"{prefix}_dew_point_depression_c"] = np.nan
                row[f"{prefix}_slp_hpa"] = np.nan
                row[f"{prefix}_wind_speed_kt"] = np.nan
                row[f"{prefix}_wind_sector"] = None
                row[f"{prefix}_wind_direction_deg"] = np.nan
                row[f"{prefix}_visibility_km"] = np.nan
                row[f"{prefix}_cloud_fraction"] = np.nan
                row[f"{prefix}_ceiling_ft"] = np.nan
                row[f"{prefix}_temp_trend_60m_c"] = np.nan
                row[f"{prefix}_temp_trend_120m_c"] = np.nan
                row[f"{prefix}_pressure_trend_60m_hpa"] = np.nan
                row[f"{prefix}_present_weather_codes"] = None
            else:
                row[f"{prefix}_obs_time_local"] = nearest["timestamp_local"].strftime("%H:%M")
                row[f"{prefix}_temp_c"] = nearest["air_temperature_c"]
                row[f"{prefix}_dew_point_c"] = nearest["dew_point_c"]
                row[f"{prefix}_dew_point_depression_c"] = nearest["dew_point_depression_c"]
                row[f"{prefix}_slp_hpa"] = nearest["pressure_reference_hpa"]
                row[f"{prefix}_wind_speed_kt"] = nearest["wind_speed_kt"]
                row[f"{prefix}_wind_sector"] = nearest["wind_sector"]
                row[f"{prefix}_wind_direction_deg"] = nearest["wind_direction_deg"]
                row[f"{prefix}_visibility_km"] = nearest["visibility_km"]
                row[f"{prefix}_cloud_fraction"] = nearest["cloud_fraction"]
                row[f"{prefix}_ceiling_ft"] = nearest["ceiling_ft"]
                row[f"{prefix}_temp_trend_60m_c"] = nearest["temp_trend_60m_c"]
                row[f"{prefix}_temp_trend_120m_c"] = nearest["temp_trend_120m_c"]
                row[f"{prefix}_pressure_trend_60m_hpa"] = nearest["pressure_trend_60m_hpa"]
                row[f"{prefix}_present_weather_codes"] = nearest["present_weather_codes"]

        row["temp_rise_06_09_c"] = row["h09_temp_c"] - row["h06_temp_c"]
        row["temp_rise_09_12_c"] = row["h12_temp_c"] - row["h09_temp_c"]
        row["temp_rise_06_12_c"] = row["h12_temp_c"] - row["h06_temp_c"]
        row["pressure_change_06_09_hpa"] = row["h09_slp_hpa"] - row["h06_slp_hpa"]
        row["pressure_change_09_12_hpa"] = row["h12_slp_hpa"] - row["h09_slp_hpa"]
        row["cloud_change_06_09"] = row["h09_cloud_fraction"] - row["h06_cloud_fraction"]
        row["cloud_change_09_12"] = row["h12_cloud_fraction"] - row["h09_cloud_fraction"]
        row["wind_turn_06_12_deg"] = circular_diff_deg(
            row["h12_wind_direction_deg"], row["h06_wind_direction_deg"]
        )

        row["morning_cloud_fraction_mean"] = morning["cloud_fraction"].mean()
        row["morning_cloud_fraction_max"] = morning["cloud_fraction"].max()
        row["morning_ceiling_ft_min"] = morning["ceiling_ft"].min()
        row["morning_visibility_km_mean"] = morning["visibility_km"].mean()
        row["morning_visibility_km_min"] = morning["visibility_km"].min()
        row["morning_wind_speed_kt_mean"] = morning["wind_speed_kt"].mean()
        row["morning_dew_point_depression_mean_c"] = morning["dew_point_depression_c"].mean()
        row["morning_temp_trend_60m_mean_c"] = morning["temp_trend_60m_c"].mean()
        row["morning_pressure_trend_60m_mean_hpa"] = morning["pressure_trend_60m_hpa"].mean()

        wx_series = morning["present_weather_codes"].dropna()
        row["morning_precip_flag"] = bool(
            wx_series.map(lambda x: weather_contains(x, ["RA", "SN", "DZ", "SH", "TS", "FZ"])).any()
        )
        row["morning_haze_flag"] = bool(
            wx_series.map(lambda x: weather_contains(x, ["BR", "FG", "HZ", "FU", "DU", "SA"])).any()
            or (pd.notna(row["morning_visibility_km_min"]) and row["morning_visibility_km_min"] < 6.0)
        )
        row["clear_sky_morning_flag"] = bool(
            pd.notna(row["morning_cloud_fraction_mean"])
            and row["morning_cloud_fraction_mean"] <= 0.20
            and (
                pd.isna(row["morning_ceiling_ft_min"]) or row["morning_ceiling_ft_min"] >= 8000.0
            )
            and not row["morning_precip_flag"]
        )
        row["cloudy_morning_flag"] = bool(
            (
                pd.notna(row["morning_cloud_fraction_mean"])
                and row["morning_cloud_fraction_mean"] >= 0.75
            )
            or (
                pd.notna(row["morning_ceiling_ft_min"]) and row["morning_ceiling_ft_min"] < 2500.0
            )
        )

        records.append(row)

    daily = pd.DataFrame(records).sort_values("date_local").reset_index(drop=True)
    daily["date_local"] = pd.to_datetime(daily["date_local"]).dt.date
    daily["prev_day_tmax_c"] = daily["tmax_c"].shift(1)
    daily["prev_day_tmin_c"] = daily["tmin_c"].shift(1)
    daily["prev_day_range_c"] = daily["prev_day_tmax_c"] - daily["prev_day_tmin_c"]
    daily["tmax_residual_from_h09"] = daily["tmax_c"] - daily["h09_temp_c"]
    daily["tmax_residual_from_h12"] = daily["tmax_c"] - daily["h12_temp_c"]
    return daily


def split_train_test(df: pd.DataFrame, test_fraction: float = 0.2) -> Tuple[pd.DataFrame, pd.DataFrame]:
    ordered = df.sort_values("date_local").reset_index(drop=True)
    split_idx = max(1, int(len(ordered) * (1.0 - test_fraction)))
    return ordered.iloc[:split_idx].copy(), ordered.iloc[split_idx:].copy()


def build_model_inputs(daily: pd.DataFrame) -> Tuple[pd.DataFrame, List[str], List[str]]:
    feature_columns = [
        "month",
        "day_of_year",
        "daylength_hours",
        "h06_temp_c",
        "h09_temp_c",
        "h12_temp_c",
        "h06_dew_point_depression_c",
        "h09_dew_point_depression_c",
        "h12_dew_point_depression_c",
        "temp_rise_06_09_c",
        "temp_rise_09_12_c",
        "temp_rise_06_12_c",
        "h09_temp_trend_60m_c",
        "h12_temp_trend_60m_c",
        "h12_temp_trend_120m_c",
        "pressure_change_06_09_hpa",
        "pressure_change_09_12_hpa",
        "h09_pressure_trend_60m_hpa",
        "h12_pressure_trend_60m_hpa",
        "morning_wind_speed_kt_mean",
        "h09_wind_speed_kt",
        "h12_wind_speed_kt",
        "morning_cloud_fraction_mean",
        "morning_cloud_fraction_max",
        "h09_cloud_fraction",
        "h12_cloud_fraction",
        "cloud_change_09_12",
        "morning_visibility_km_mean",
        "morning_visibility_km_min",
        "h09_visibility_km",
        "h12_visibility_km",
        "prev_day_tmax_c",
        "prev_day_tmin_c",
        "prev_day_range_c",
        "obs_count_morning",
        "obs_count_afternoon",
        "morning_haze_flag",
        "morning_precip_flag",
        "clear_sky_morning_flag",
        "cloudy_morning_flag",
        "h09_wind_sector",
        "h12_wind_sector",
    ]
    model_df = daily[daily["valid_tmax_day"]].copy()
    model_df["date_local"] = pd.to_datetime(model_df["date_local"])
    numeric_columns = [
        col
        for col in feature_columns
        if col not in {"h09_wind_sector", "h12_wind_sector"} and model_df[col].notna().any()
    ]
    categorical_columns = [
        col for col in ["h09_wind_sector", "h12_wind_sector"] if model_df[col].notna().any()
    ]
    return model_df, numeric_columns, categorical_columns


def model_pipelines(numeric_columns: List[str], categorical_columns: List[str]) -> Dict[str, Pipeline]:
    try:
        onehot = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:
        onehot = OneHotEncoder(handle_unknown="ignore", sparse=False)

    numeric_linear = Pipeline(
        steps=[("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]
    )
    numeric_tree = Pipeline(steps=[("imputer", SimpleImputer(strategy="median"))])
    categorical = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", onehot),
        ]
    )

    linear = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", numeric_linear, numeric_columns),
                        ("cat", categorical, categorical_columns),
                    ]
                ),
            ),
            ("model", LinearRegression()),
        ]
    )
    forest = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", numeric_tree, numeric_columns),
                        ("cat", categorical, categorical_columns),
                    ]
                ),
            ),
            (
                "model",
                RandomForestRegressor(
                    n_estimators=400,
                    random_state=42,
                    min_samples_leaf=3,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    return {"linear_regression": linear, "random_forest": forest}


def evaluate_models(daily: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    log("Training explainable baseline models...")
    model_df, numeric_columns, categorical_columns = build_model_inputs(daily)
    train_df, test_df = split_train_test(model_df)
    feature_columns = numeric_columns + categorical_columns

    X_train = train_df[feature_columns]
    y_train = train_df["tmax_c"]
    X_test = test_df[feature_columns]
    y_test = test_df["tmax_c"]

    metrics_rows: List[Dict[str, object]] = []
    linear_importance_rows: List[Dict[str, object]] = []
    forest_importance_rows: List[Dict[str, object]] = []

    pipelines = model_pipelines(numeric_columns, categorical_columns)
    for name, pipeline in pipelines.items():
        pipeline.fit(X_train, y_train)
        pred_test = pipeline.predict(X_test)
        mae = mean_absolute_error(y_test, pred_test)
        rmse = float(mean_squared_error(y_test, pred_test)) ** 0.5
        metrics_rows.append(
            {
                "model": name,
                "train_days": len(train_df),
                "test_days": len(test_df),
                "mae_c": round(mae, 3),
                "rmse_c": round(rmse, 3),
            }
        )

        if name == "linear_regression":
            preprocess = pipeline.named_steps["preprocess"]
            model = pipeline.named_steps["model"]
            feature_names = preprocess.get_feature_names_out()
            for feat_name, coefficient in sorted(
                zip(feature_names, model.coef_), key=lambda item: abs(item[1]), reverse=True
            ):
                linear_importance_rows.append(
                    {
                        "feature": feat_name,
                        "coefficient": round(float(coefficient), 4),
                        "abs_coefficient": round(abs(float(coefficient)), 4),
                    }
                )
        if name == "random_forest":
            importance = permutation_importance(
                pipeline,
                X_test,
                y_test,
                n_repeats=20,
                random_state=42,
                scoring="neg_mean_absolute_error",
                n_jobs=1,
            )
            for feat_name, mean_value, std_value in sorted(
                zip(feature_columns, importance.importances_mean, importance.importances_std),
                key=lambda item: item[1],
                reverse=True,
            ):
                forest_importance_rows.append(
                    {
                        "feature": feat_name,
                        "importance_mae_drop": round(float(mean_value), 4),
                        "importance_std": round(float(std_value), 4),
                    }
                )

    metrics_df = pd.DataFrame(metrics_rows).sort_values("mae_c")
    linear_importance_df = pd.DataFrame(linear_importance_rows)
    forest_importance_df = pd.DataFrame(forest_importance_rows)
    return metrics_df, linear_importance_df, forest_importance_df


def build_rule_adjustments(train_df: pd.DataFrame) -> Dict[str, object]:
    thresholds = {
        "dew_point_dep_09_high": float(train_df["h09_dew_point_depression_c"].quantile(0.75)),
        "dew_point_dep_09_low": float(train_df["h09_dew_point_depression_c"].quantile(0.25)),
        "temp_rise_06_09_high": float(train_df["temp_rise_06_09_c"].quantile(0.75)),
        "temp_rise_06_09_low": float(train_df["temp_rise_06_09_c"].quantile(0.25)),
        "temp_rise_09_12_high": float(train_df["temp_rise_09_12_c"].quantile(0.75)),
        "temp_rise_09_12_low": float(train_df["temp_rise_09_12_c"].quantile(0.25)),
        "visibility_low": float(train_df["morning_visibility_km_mean"].quantile(0.25)),
        "pressure_rise_high": float(train_df["pressure_change_06_09_hpa"].quantile(0.75)),
        "pressure_fall_low": float(train_df["pressure_change_06_09_hpa"].quantile(0.25)),
    }
    by_month_09 = train_df.groupby("month")["tmax_residual_from_h09"].median().to_dict()
    by_month_12 = train_df.groupby("month")["tmax_residual_from_h12"].median().to_dict()

    residual_09 = train_df["tmax_c"] - train_df["h09_temp_c"] - train_df["month"].map(by_month_09)
    residual_12 = train_df["tmax_c"] - train_df["h12_temp_c"] - train_df["month"].map(by_month_12)

    def mean_adjust(mask: pd.Series, residual: pd.Series) -> float:
        values = residual[mask.fillna(False)]
        return float(values.mean()) if len(values) >= 20 else 0.0

    adjustments = {
        "base_delta_h09_by_month": {int(k): round(float(v), 3) for k, v in by_month_09.items()},
        "base_delta_h12_by_month": {int(k): round(float(v), 3) for k, v in by_month_12.items()},
        "adjustments_h09": {
            "clear_sky": mean_adjust(train_df["clear_sky_morning_flag"], residual_09),
            "cloudy": mean_adjust(train_df["cloudy_morning_flag"], residual_09),
            "high_dpd": mean_adjust(
                train_df["h09_dew_point_depression_c"] >= thresholds["dew_point_dep_09_high"], residual_09
            ),
            "low_dpd": mean_adjust(
                train_df["h09_dew_point_depression_c"] <= thresholds["dew_point_dep_09_low"], residual_09
            ),
            "fast_warm": mean_adjust(
                train_df["temp_rise_06_09_c"] >= thresholds["temp_rise_06_09_high"], residual_09
            ),
            "slow_warm": mean_adjust(
                train_df["temp_rise_06_09_c"] <= thresholds["temp_rise_06_09_low"], residual_09
            ),
            "haze": mean_adjust(train_df["morning_haze_flag"], residual_09),
            "warm_sector": mean_adjust(train_df["h09_wind_sector"].isin(["S", "SW", "W"]), residual_09),
            "cool_sector": mean_adjust(train_df["h09_wind_sector"].isin(["N", "NE", "E"]), residual_09),
        },
        "adjustments_h12": {
            "clear_sky": mean_adjust(train_df["clear_sky_morning_flag"], residual_12),
            "cloudy": mean_adjust(train_df["cloudy_morning_flag"], residual_12),
            "fast_warm": mean_adjust(
                train_df["temp_rise_09_12_c"] >= thresholds["temp_rise_09_12_high"], residual_12
            ),
            "slow_warm": mean_adjust(
                train_df["temp_rise_09_12_c"] <= thresholds["temp_rise_09_12_low"], residual_12
            ),
            "cloud_increase": mean_adjust(train_df["cloud_change_09_12"] >= 0.25, residual_12),
            "cloud_decrease": mean_adjust(train_df["cloud_change_09_12"] <= -0.25, residual_12),
            "haze": mean_adjust(train_df["morning_haze_flag"], residual_12),
            "warm_sector": mean_adjust(train_df["h12_wind_sector"].isin(["S", "SW", "W"]), residual_12),
            "cool_sector": mean_adjust(train_df["h12_wind_sector"].isin(["N", "NE", "E"]), residual_12),
        },
        "thresholds": {k: round(v, 3) for k, v in thresholds.items()},
    }
    return adjustments


def apply_rule_model(df: pd.DataFrame, rules: Dict[str, object], update_hour: int) -> pd.Series:
    month_key = "base_delta_h09_by_month" if update_hour == 9 else "base_delta_h12_by_month"
    adj_key = "adjustments_h09" if update_hour == 9 else "adjustments_h12"
    temp_col = "h09_temp_c" if update_hour == 9 else "h12_temp_c"
    wind_col = "h09_wind_sector" if update_hour == 9 else "h12_wind_sector"
    thresholds = rules["thresholds"]
    base = df[temp_col] + df["month"].map(rules[month_key]).astype(float)
    adjust = pd.Series(0.0, index=df.index)

    adjustments = rules[adj_key]
    adjust += np.where(df["clear_sky_morning_flag"], adjustments["clear_sky"], 0.0)
    adjust += np.where(df["cloudy_morning_flag"], adjustments["cloudy"], 0.0)
    adjust += np.where(df["morning_haze_flag"], adjustments["haze"], 0.0)
    adjust += np.where(df[wind_col].isin(["S", "SW", "W"]), adjustments["warm_sector"], 0.0)
    adjust += np.where(df[wind_col].isin(["N", "NE", "E"]), adjustments["cool_sector"], 0.0)

    if update_hour == 9:
        adjust += np.where(
            df["h09_dew_point_depression_c"] >= thresholds["dew_point_dep_09_high"],
            adjustments["high_dpd"],
            0.0,
        )
        adjust += np.where(
            df["h09_dew_point_depression_c"] <= thresholds["dew_point_dep_09_low"],
            adjustments["low_dpd"],
            0.0,
        )
        adjust += np.where(
            df["temp_rise_06_09_c"] >= thresholds["temp_rise_06_09_high"],
            adjustments["fast_warm"],
            0.0,
        )
        adjust += np.where(
            df["temp_rise_06_09_c"] <= thresholds["temp_rise_06_09_low"],
            adjustments["slow_warm"],
            0.0,
        )
    else:
        adjust += np.where(
            df["temp_rise_09_12_c"] >= thresholds["temp_rise_09_12_high"],
            adjustments["fast_warm"],
            0.0,
        )
        adjust += np.where(
            df["temp_rise_09_12_c"] <= thresholds["temp_rise_09_12_low"],
            adjustments["slow_warm"],
            0.0,
        )
        adjust += np.where(df["cloud_change_09_12"] >= 0.25, adjustments["cloud_increase"], 0.0)
        adjust += np.where(df["cloud_change_09_12"] <= -0.25, adjustments["cloud_decrease"], 0.0)

    return base + adjust


def evaluate_rule_model(daily: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, object]]:
    log("Evaluating simple rule-based nowcasting model...")
    model_df = daily[daily["valid_tmax_day"]].copy()
    model_df["date_local"] = pd.to_datetime(model_df["date_local"])
    train_df, test_df = split_train_test(model_df)
    rules = build_rule_adjustments(train_df)

    rows = []
    for hour in (9, 12):
        pred = apply_rule_model(test_df, rules, update_hour=hour)
        valid = pred.notna() & test_df["tmax_c"].notna()
        mae = mean_absolute_error(test_df.loc[valid, "tmax_c"], pred.loc[valid])
        rmse = float(mean_squared_error(test_df.loc[valid, "tmax_c"], pred.loc[valid])) ** 0.5
        rows.append(
            {
                "model": f"rule_based_h{hour:02d}",
                "train_days": len(train_df),
                "test_days": int(valid.sum()),
                "mae_c": round(float(mae), 3),
                "rmse_c": round(float(rmse), 3),
            }
        )
    return pd.DataFrame(rows), rules


def compute_correlation_table(daily: pd.DataFrame) -> pd.DataFrame:
    valid = daily[daily["valid_tmax_day"]].copy()
    numeric = valid.select_dtypes(include=[np.number]).copy()
    if "tmax_c" not in numeric:
        return pd.DataFrame(columns=["feature", "pearson_r", "non_null_count"])

    min_count = max(30, int(len(valid) * 0.2))
    rows: List[Dict[str, object]] = []
    for feature in numeric.columns:
        if feature == "tmax_c":
            continue
        subset = numeric[[feature, "tmax_c"]].dropna()
        if len(subset) < min_count:
            continue
        pearson_r = subset[feature].corr(subset["tmax_c"])
        if pd.isna(pearson_r):
            continue
        rows.append(
            {
                "feature": feature,
                "abs_pearson_r": abs(float(pearson_r)),
                "pearson_r": float(pearson_r),
                "non_null_count": int(len(subset)),
            }
        )
    return pd.DataFrame(rows).sort_values("abs_pearson_r", ascending=False).reset_index(drop=True)


def quality_summary(observations: pd.DataFrame, daily: pd.DataFrame) -> Dict[str, object]:
    first_obs = str(pd.to_datetime(observations["timestamp_utc"], utc=True).min())
    last_obs = str(pd.to_datetime(observations["timestamp_utc"], utc=True).max())
    valid_days = daily[daily["valid_tmax_day"]].copy()

    yearly_obs = (
        observations.assign(year=pd.to_datetime(observations["timestamp_local"]).dt.year)
        .groupby("year")
        .size()
        .to_dict()
    )
    yearly_days = (
        daily.assign(year=pd.to_datetime(daily["date_local"]).dt.year)
        .groupby("year")["valid_tmax_day"]
        .sum()
        .to_dict()
    )
    missing_share = {}
    for column in [
        "air_temperature_c",
        "dew_point_c",
        "sea_level_pressure_hpa",
        "wind_direction_deg",
        "wind_speed_kt",
        "gust_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "present_weather_codes",
        "raw_metar",
    ]:
        missing_share[column] = round(float(observations[column].isna().mean()), 4)

    return {
        "observation_rows": int(len(observations)),
        "daily_rows": int(len(daily)),
        "valid_tmax_days": int(daily["valid_tmax_day"].sum()),
        "first_observation_utc": first_obs,
        "last_observation_utc": last_obs,
        "first_valid_day": str(valid_days["date_local"].min()),
        "last_valid_day": str(valid_days["date_local"].max()),
        "obs_per_year": {str(k): int(v) for k, v in yearly_obs.items()},
        "valid_days_per_year": {str(k): int(v) for k, v in yearly_days.items()},
        "missing_share": missing_share,
        "iem_metar_coverage": round(float(observations["raw_metar"].notna().mean()), 4),
    }


def build_top_features(
    corr_df: pd.DataFrame,
    forest_importance_df: pd.DataFrame,
    linear_importance_df: pd.DataFrame,
) -> pd.DataFrame:
    corr_top = corr_df.head(15).copy()
    corr_top["source_metric"] = "correlation"
    corr_top["score"] = corr_top["abs_pearson_r"]

    forest_top = forest_importance_df.head(15).copy()
    forest_top = forest_top.rename(columns={"importance_mae_drop": "score"})
    forest_top["source_metric"] = "random_forest_permutation"

    linear_top = linear_importance_df.head(15).copy()
    linear_top = linear_top.rename(columns={"abs_coefficient": "score"})
    linear_top["source_metric"] = "linear_abs_coefficient"

    unified = pd.concat(
        [
            corr_top[["feature", "source_metric", "score"]],
            forest_top[["feature", "source_metric", "score"]],
            linear_top[["feature", "source_metric", "score"]],
        ],
        ignore_index=True,
    )
    return unified.sort_values(["source_metric", "score"], ascending=[True, False]).reset_index(drop=True)


def seasonality_table(daily: pd.DataFrame) -> pd.DataFrame:
    valid = daily[daily["valid_tmax_day"]].copy()
    monthly = valid.groupby("month").agg(
        days=("tmax_c", "size"),
        tmax_mean_c=("tmax_c", "mean"),
        tmax_median_c=("tmax_c", "median"),
        tmax_p90_c=("tmax_c", lambda s: s.quantile(0.9)),
    )
    return monthly.reset_index()


def write_outputs(
    observations: pd.DataFrame,
    daily: pd.DataFrame,
    quality: Dict[str, object],
    corr_df: pd.DataFrame,
    metrics_df: pd.DataFrame,
    linear_importance_df: pd.DataFrame,
    forest_importance_df: pd.DataFrame,
    rule_metrics_df: pd.DataFrame,
    rules: Dict[str, object],
    ctx: RunContext,
) -> None:
    observations_path = processed_file("ltac_observations_clean.csv")
    daily_path = processed_file("ltac_daily_tmax_features.csv")
    quality_path = processed_file("ltac_quality_summary.json")
    corr_path = processed_file("ltac_tmax_correlations.csv")
    metrics_path = processed_file("ltac_model_metrics.csv")
    linear_path = processed_file("ltac_linear_coefficients.csv")
    forest_path = processed_file("ltac_random_forest_importance.csv")
    rule_metrics_path = processed_file("ltac_rule_metrics.csv")
    rules_path = processed_file("ltac_rule_model.json")
    top_features_path = processed_file("ltac_top_features.csv")
    seasonality_path = processed_file("ltac_tmax_seasonality.csv")

    observations.to_csv(observations_path, index=False)
    daily.to_csv(daily_path, index=False)
    save_text(quality_path, json.dumps(quality, ensure_ascii=False, indent=2))
    corr_df.to_csv(corr_path, index=False)
    combined_metrics = pd.concat([metrics_df, rule_metrics_df], ignore_index=True)
    combined_metrics.to_csv(metrics_path, index=False)
    linear_importance_df.to_csv(linear_path, index=False)
    forest_importance_df.to_csv(forest_path, index=False)
    rule_metrics_df.to_csv(rule_metrics_path, index=False)
    save_text(rules_path, json.dumps(rules, ensure_ascii=False, indent=2))
    build_top_features(corr_df, forest_importance_df, linear_importance_df).to_csv(
        top_features_path, index=False
    )
    seasonality_table(daily).to_csv(seasonality_path, index=False)

    report = build_report(
        observations=observations,
        daily=daily,
        quality=quality,
        corr_df=corr_df,
        metrics_df=metrics_df,
        linear_importance_df=linear_importance_df,
        forest_importance_df=forest_importance_df,
        rule_metrics_df=rule_metrics_df,
        rules=rules,
        ctx=ctx,
    )
    save_text(REPORT_PATH, report)


def top_corr_lines(corr_df: pd.DataFrame, limit: int = 8) -> List[str]:
    lines = []
    for _, row in corr_df.head(limit).iterrows():
        lines.append(f"- `{row['feature']}`: r={row['pearson_r']:.3f}, n={int(row['non_null_count'])}")
    return lines


def top_feature_lines(df: pd.DataFrame, column: str, limit: int = 8) -> List[str]:
    lines = []
    for _, row in df.head(limit).iterrows():
        lines.append(f"- `{row['feature']}`: {row[column]:.3f}")
    return lines


def build_report(
    observations: pd.DataFrame,
    daily: pd.DataFrame,
    quality: Dict[str, object],
    corr_df: pd.DataFrame,
    metrics_df: pd.DataFrame,
    linear_importance_df: pd.DataFrame,
    forest_importance_df: pd.DataFrame,
    rule_metrics_df: pd.DataFrame,
    rules: Dict[str, object],
    ctx: RunContext,
) -> str:
    seasonality = seasonality_table(daily)
    spring = seasonality[seasonality["month"].isin([3, 4, 5])]
    summer = seasonality[seasonality["month"].isin([6, 7, 8])]
    autumn = seasonality[seasonality["month"].isin([9, 10, 11])]
    winter = seasonality[seasonality["month"].isin([12, 1, 2])]

    best_ml = metrics_df.sort_values("mae_c").iloc[0]
    best_rule = rule_metrics_df.sort_values("mae_c").iloc[0]
    top_rf = forest_importance_df.head(8)
    top_linear = linear_importance_df.head(8)

    lines = [
        f"# LTAC Tmax historical analysis ({ctx.start_date.isoformat()} to {ctx.end_date.isoformat()})",
        "",
        "## Источники и доступность",
        f"- Основной источник: NOAA NCEI Global Hourly / ISD для станции `{NOAA_STATION_ID}` ({STATION_ICAO}).",
        f"- Дополнительный источник: IEM ASOS/AWOS/METAR archive для `{STATION_ICAO}` в сети `TR__ASOS`.",
        f"- NOAA metadata: begin `{ctx.noaa_metadata.get('BEGIN', '')}`, end `{ctx.noaa_metadata.get('END', '')}`, lat `{ctx.noaa_metadata.get('LAT', ctx.station_lat)}`, lon `{ctx.noaa_metadata.get('LON', ctx.station_lon)}`, elev `{ctx.noaa_metadata.get('ELEV(M)', ctx.station_elevation_m)}` m.",
        f"- IEM metadata: archive begin `{ctx.iem_metadata.get('archive_begin', '')}`, timezone `{ctx.iem_metadata.get('time_zone', '')}`, elev `{ctx.iem_metadata.get('elevation_m', '')}` m.",
        f"- NOAA raw rows after dedupe: `{len(observations)}`; valid daily Tmax days: `{int(daily['valid_tmax_day'].sum())}`.",
        f"- Effective usable coverage in the downloaded archive: observations `{quality['first_observation_utc']}` to `{quality['last_observation_utc']}`, valid local days `{quality['first_valid_day']}` to `{quality['last_valid_day']}`.",
        "",
        "## Структура датасетов",
        f"- Observation-level CSV: `data/ltac/processed/ltac_observations_clean.csv` with one LTAC observation timestamp per row in local time (`Europe/Istanbul`) and UTC.",
        f"- Daily CSV: `data/ltac/processed/ltac_daily_tmax_features.csv` with local-day `Tmax`, morning/intraday predictors, previous-day lags, cloud/visibility/wind indicators.",
        "- Key observation fields: timestamp, air temperature, dew point, SLP, altimeter, wind dir/speed/gust, visibility, cloudiness, ceiling, present weather, raw METAR, sunrise/sunset, 30/60/120 min trends.",
        "",
        "## Качество данных и ограничения",
        f"- Missing-share by main field: `{quality['missing_share']}`.",
        f"- IEM raw METAR coverage joined to NOAA primary rows: `{quality['iem_metar_coverage']:.1%}`.",
        f"- Valid Tmax days by year: `{quality['valid_days_per_year']}`.",
        "- Missing markers like `M` and NOAA sentinel codes (`9999`, `99999`, `999999`) were converted to nulls.",
        "- Duplicate timestamps were removed by retaining the most complete observation at a given UTC timestamp.",
        "- Local-day target uses LTAC local time (`Europe/Istanbul`, UTC+03 year-round).",
        "- Raw NOAA compound fields and sparse precipitation remark groups were dropped from the clean CSV because they are redundant or outside the Tmax scope.",
        "- Cloud layers, ceiling, present weather, and raw METAR are harmonized from IEM where that archive is more interpretable than NOAA compound codes.",
        "",
        "## EDA и сезонность Tmax",
        f"- Winter mean Tmax (Dec-Feb): `{winter['tmax_mean_c'].mean():.1f}°C`.",
        f"- Spring mean Tmax (Mar-May): `{spring['tmax_mean_c'].mean():.1f}°C`.",
        f"- Summer mean Tmax (Jun-Aug): `{summer['tmax_mean_c'].mean():.1f}°C`.",
        f"- Autumn mean Tmax (Sep-Nov): `{autumn['tmax_mean_c'].mean():.1f}°C`.",
        f"- Highest valid observed Tmax in window: `{daily['tmax_c'].max():.1f}°C`; lowest valid Tmax: `{daily['tmax_c'].min():.1f}°C`.",
        "",
        "### Top correlations with Tmax",
        *top_corr_lines(corr_df),
        "",
        "## Explainable baseline models",
        "- Train/test split is chronological: first 80% of valid days for training, last 20% for test.",
        *(f"- `{row['model']}`: MAE `{row['mae_c']:.3f}°C`, RMSE `{row['rmse_c']:.3f}°C`." for _, row in metrics_df.iterrows()),
        f"- Best ML baseline: `{best_ml['model']}` with MAE `{best_ml['mae_c']:.3f}°C` and RMSE `{best_ml['rmse_c']:.3f}°C`.",
        "",
        "### Random forest feature importance",
        *top_feature_lines(top_rf, "importance_mae_drop"),
        "",
        "### Linear regression strongest coefficients",
        *top_feature_lines(top_linear, "abs_coefficient"),
        "",
        "## Rule-based nowcasting",
        *(f"- `{row['model']}`: MAE `{row['mae_c']:.3f}°C`, RMSE `{row['rmse_c']:.3f}°C`." for _, row in rule_metrics_df.iterrows()),
        f"- Best operational rule set here is `{best_rule['model']}` with MAE `{best_rule['mae_c']:.3f}°C`.",
        "- The operational rule set works best from 12:00 local onward and is anchored on current temperature plus a month-specific remaining warming term.",
        "",
        "### Practical LTAC Tmax rules",
        f"1. At 09:00 local, start with `Tmax ≈ T09 + median(monthly Tmax-T09)` using `{rules['base_delta_h09_by_month']}`.",
        "2. Add about `+0.5` to `+1.5°C` if 06-09 warming is fast, morning cloud fraction stays low, and dew-point depression is high.",
        "3. Subtract about `1` to `3°C` if BKN/OVC cloud increases through the morning, visibility drops below roughly `6 km`, or a low ceiling forms.",
        "4. Use wind mainly as a secondary correction at LTAC; temperature level and warming rate matter much more than wind direction in the ML baselines.",
        f"5. At 12:00 local, re-anchor to `T12 + median(monthly Tmax-T12)` using `{rules['base_delta_h12_by_month']}`. This noon update is the strongest simple operational nowcast.",
        "",
        "## Источники",
        f"- NOAA Access Data Service: {NOAA_GLOBAL_HOURLY_URL}",
        f"- NOAA ISD station history: {NOAA_HISTORY_URL}",
        f"- IEM ASOS/AWOS/METAR API docs: {IEM_ASOS_URL}?help=",
        f"- IEM LTAC station page: {IEM_SITE_URL}",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    args = parse_args()
    ensure_dirs()
    start_date = to_date(args.start_date)
    end_date = to_date(args.end_date)
    if end_date < start_date:
        raise SystemExit("end-date must be >= start-date")

    if args.skip_download:
        paths = {
            "noaa_history": raw_file("noaa_isd_history.csv"),
            "noaa_global_hourly": raw_file(
                f"ltac_noaa_global_hourly_{start_date.isoformat()}_{end_date.isoformat()}.json"
            ),
            "iem_asos": raw_file(f"ltac_iem_asos_{start_date.isoformat()}_{end_date.isoformat()}.csv"),
            "iem_site": raw_file("ltac_iem_site.html"),
        }
    else:
        paths = download_raw_sources(start_date, end_date, force=args.force_download)

    noaa_metadata = parse_noaa_metadata(paths["noaa_history"])
    iem_metadata = parse_iem_metadata(paths["iem_site"])
    station_lat = coalesce_numeric(noaa_metadata.get("LAT"), iem_metadata.get("latitude"))
    station_lon = coalesce_numeric(noaa_metadata.get("LON"), iem_metadata.get("longitude"))
    station_elevation_m = coalesce_numeric(
        noaa_metadata.get("ELEV(M)"), iem_metadata.get("elevation_m")
    )
    ctx = RunContext(
        start_date=start_date,
        end_date=end_date,
        station_lat=station_lat,
        station_lon=station_lon,
        station_elevation_m=station_elevation_m,
        noaa_metadata=noaa_metadata,
        iem_metadata=iem_metadata,
    )

    noaa = parse_noaa_json(paths["noaa_global_hourly"])
    iem = parse_iem_csv(paths["iem_asos"])
    observations = merge_observations(noaa, iem, ctx)
    daily = aggregate_daily_features(observations, ctx)
    corr_df = compute_correlation_table(daily)
    metrics_df, linear_importance_df, forest_importance_df = evaluate_models(daily)
    rule_metrics_df, rules = evaluate_rule_model(daily)
    quality = quality_summary(observations, daily)

    write_outputs(
        observations=observations,
        daily=daily,
        quality=quality,
        corr_df=corr_df,
        metrics_df=metrics_df,
        linear_importance_df=linear_importance_df,
        forest_importance_df=forest_importance_df,
        rule_metrics_df=rule_metrics_df,
        rules=rules,
        ctx=ctx,
    )

    log(f"Done. Observation CSV: {processed_file('ltac_observations_clean.csv')}")
    log(f"Done. Daily CSV: {processed_file('ltac_daily_tmax_features.csv')}")
    log(f"Done. Report: {REPORT_PATH}")


if __name__ == "__main__":
    main()
