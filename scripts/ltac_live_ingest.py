#!/usr/bin/env python3
"""
LTAC live observation ingest.

Primary goal:
  refresh the canonical LTAC live observation window without breaking the
  operational nowcast cycle when one or more providers fail.

Source priority:
  1. IEM TR__ASOS current window
  2. AviationWeather METAR API
  3. NOAA Global Hourly current window
  4. MADIS adapter if configured
  5. Local fallback snapshots already present in the workspace
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import requests
from zoneinfo import ZoneInfo

from scripts.ltac_dns_layer import (
    DNSUnavailableError,
    dns_preflight,
    fetch_text_via_resolve,
    load_dns_config,
    log_dns_preflight,
)
from scripts.ltac_tmax_analysis import (
    IEM_ASOS_URL,
    NOAA_GLOBAL_HOURLY_URL,
    USER_AGENT,
    add_lag_difference,
    parse_iem_csv,
    parse_noaa_json,
    wind_sector,
)
from scripts.ltac_contract_layer import build_data_contracts, validate_schema_columns
from scripts.ltac_runtime_paths import (
    CONTRACT_VIOLATION_LOG_PATH,
    INGEST_HEALTH_PATH,
    LIVE_ARCHIVE_LOG_PATH,
    LIVE_ARCHIVE_MANIFEST_PATH,
    LIVE_CANONICAL_META_PATH,
    LIVE_CANONICAL_PATH,
    LIVE_INGEST_STATUS_PATH,
    LIVE_IEM_SNAPSHOT_PATH,
    LIVE_MADIS_SNAPSHOT_PATH,
    LIVE_METAR_API_SNAPSHOT_PATH,
    LIVE_NOAA_SNAPSHOT_PATH,
    LIVE_TODAY_VIEW_PATH,
    TODAY_QUARANTINE_DIR,
    TODAY_QUARANTINE_MANIFEST_PATH,
    TODAY_VALIDATION_LOG_PATH,
    ensure_runtime_dirs,
    resolve_latest_ltac_recent_iem_path,
    write_json,
)

INGEST_LOG_PATH = ROOT / "runtime" / "ltac_live_ingest_log.jsonl"
FALLBACK_CANONICAL_PATH = LIVE_CANONICAL_PATH

LOCAL_TZ = ZoneInfo("Europe/Istanbul")
UTC = ZoneInfo("UTC")
STATION_ID = "LTAC"
NOAA_STATION_ID = "17128099999"
METAR_API_URL = "https://aviationweather.gov/api/data/metar"
TODAY_REQUIRED_FIELDS = [
    "timestamp_utc",
    "timestamp_local",
    "date_local",
    "air_temperature_c",
    "dew_point_c",
    "pressure_reference_hpa",
    "wind_speed_kt",
    "visibility_km",
]


@dataclass
class SourceFetchResult:
    name: str
    status: str
    rows: int
    latest_obs_utc: Optional[str]
    detail: str
    path: Optional[str]


def ensure_dirs() -> None:
    ensure_runtime_dirs()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-date", default=None, help="Anchor local date in YYYY-MM-DD. Defaults to today in Europe/Istanbul.")
    parser.add_argument("--lookback-hours", type=int, default=36, help="How much local-history to keep so prev-day features remain available.")
    parser.add_argument("--no-network", action="store_true", help="Skip live network fetch and use only local fallbacks.")
    parser.add_argument("--prefer-noaa-primary", action="store_true", help="Use NOAA as canonical primary if IEM is missing or stale.")
    return parser.parse_args()


def now_local() -> datetime:
    return datetime.now(tz=LOCAL_TZ)


def local_date_arg(value: Optional[str]) -> date:
    return date.fromisoformat(value) if value else now_local().date()


def time_window(local_day: date, lookback_hours: int) -> Tuple[datetime, datetime]:
    end_local = now_local() + timedelta(hours=1)
    start_local = datetime.combine(local_day, time(0, 0), tzinfo=LOCAL_TZ) - timedelta(hours=lookback_hours)
    return start_local, end_local


def fetch_text(url: str, params: Dict[str, str], timeout: int = 120) -> str:
    response = requests.get(
        url,
        params=params,
        timeout=timeout,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    response.encoding = "utf-8"
    return response.text


def fetch_iem_raw(
    start_local: datetime,
    end_local: datetime,
    allow_network: bool,
    dns_resolution: Optional[Dict[str, object]] = None,
    curl_timeout_seconds: int = 60,
) -> Tuple[Optional[pd.DataFrame], SourceFetchResult]:
    if not allow_network:
        return None, SourceFetchResult("IEM_TR__ASOS", "skipped_no_network", 0, None, "network disabled", None)
    if dns_resolution and dns_resolution.get("status") == "unresolved":
        return None, SourceFetchResult("IEM_TR__ASOS", "dns_unavailable", 0, None, dns_resolution.get("detail", "DNS unavailable"), None)

    sts = start_local.astimezone(UTC)
    ets = end_local.astimezone(UTC)
    params = {
        "station": STATION_ID,
        "network": "TR__ASOS",
        "data": "all",
        "format": "onlycomma",
        "latlon": "yes",
        "elev": "yes",
        "missing": "M",
        "trace": "T",
        "direct": "no",
        "tz": "UTC",
        "sts": sts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ets": ets.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    try:
        if dns_resolution:
            text = fetch_text_via_resolve(
                IEM_ASOS_URL,
                params,
                resolution=dns_resolution,
                curl_timeout_seconds=curl_timeout_seconds,
            )
        else:
            text = fetch_text(IEM_ASOS_URL, params, timeout=180)
        LIVE_IEM_SNAPSHOT_PATH.write_text(text, encoding="utf-8")
        iem = parse_iem_csv(LIVE_IEM_SNAPSHOT_PATH)
        latest = str(iem["timestamp_utc"].max()) if not iem.empty else None
        return iem, SourceFetchResult("IEM_TR__ASOS", "success", int(len(iem)), latest, "fetched live current window", str(LIVE_IEM_SNAPSHOT_PATH))
    except DNSUnavailableError as exc:
        return None, SourceFetchResult("IEM_TR__ASOS", "dns_unavailable", 0, None, str(exc), None)
    except Exception as exc:
        return None, SourceFetchResult("IEM_TR__ASOS", "error", 0, None, f"{type(exc).__name__}: {exc}", None)


def fetch_noaa_raw(
    start_local: datetime,
    end_local: datetime,
    allow_network: bool,
    dns_resolution: Optional[Dict[str, object]] = None,
    curl_timeout_seconds: int = 60,
) -> Tuple[Optional[pd.DataFrame], SourceFetchResult]:
    if not allow_network:
        return None, SourceFetchResult("NOAA_ISD", "skipped_no_network", 0, None, "network disabled", None)
    if dns_resolution and dns_resolution.get("status") == "unresolved":
        return None, SourceFetchResult("NOAA_ISD", "dns_unavailable", 0, None, dns_resolution.get("detail", "DNS unavailable"), None)

    params = {
        "dataset": "global-hourly",
        "stations": NOAA_STATION_ID,
        "startDate": start_local.date().isoformat(),
        "endDate": end_local.date().isoformat(),
        "format": "json",
        "units": "metric",
        "includeStationName": "true",
        "includeStationLocation": "1",
    }
    try:
        if dns_resolution:
            text = fetch_text_via_resolve(
                NOAA_GLOBAL_HOURLY_URL,
                params,
                resolution=dns_resolution,
                curl_timeout_seconds=curl_timeout_seconds,
            )
        else:
            text = fetch_text(NOAA_GLOBAL_HOURLY_URL, params, timeout=180)
        LIVE_NOAA_SNAPSHOT_PATH.write_text(text, encoding="utf-8")
        noaa = parse_noaa_json(LIVE_NOAA_SNAPSHOT_PATH)
        latest = str(noaa["timestamp_utc"].max()) if not noaa.empty else None
        if noaa.empty:
            raise RuntimeError("NOAA Global Hourly response is empty.")
        return noaa, SourceFetchResult("NOAA_ISD", "success", int(len(noaa)), latest, "fetched current hourly window", str(LIVE_NOAA_SNAPSHOT_PATH))
    except DNSUnavailableError as exc:
        return None, SourceFetchResult("NOAA_ISD", "dns_unavailable", 0, None, str(exc), None)
    except Exception as exc:
        return None, SourceFetchResult("NOAA_ISD", "error", 0, None, f"{type(exc).__name__}: {exc}", None)


def fetch_metar_api_raw(
    start_local: datetime,
    end_local: datetime,
    allow_network: bool,
    dns_resolution: Optional[Dict[str, object]] = None,
    curl_timeout_seconds: int = 60,
) -> Tuple[Optional[pd.DataFrame], SourceFetchResult]:
    if not allow_network:
        return None, SourceFetchResult("METAR_API", "skipped_no_network", 0, None, "network disabled", None)
    if dns_resolution and dns_resolution.get("status") == "unresolved":
        return None, SourceFetchResult("METAR_API", "dns_unavailable", 0, None, dns_resolution.get("detail", "DNS unavailable"), None)

    hours = max(12, int(np.ceil((end_local - start_local).total_seconds() / 3600.0)) + 1)
    params = {
        "ids": STATION_ID,
        "format": "json",
        "hours": str(hours),
    }
    try:
        if dns_resolution:
            text = fetch_text_via_resolve(
                METAR_API_URL,
                params,
                resolution=dns_resolution,
                curl_timeout_seconds=curl_timeout_seconds,
            )
        else:
            text = fetch_text(METAR_API_URL, params, timeout=180)
        LIVE_METAR_API_SNAPSHOT_PATH.write_text(text, encoding="utf-8")
        payload = json.loads(text)
        metar = pd.json_normalize(payload)
        latest_ts = None
        if not metar.empty:
            latest_ts = pd.to_datetime(
                metar.get("reportTime", metar.get("obsTime")),
                errors="coerce",
                utc=True,
            ).max()
        latest = str(latest_ts) if pd.notna(latest_ts) else None
        if metar.empty:
            raise RuntimeError("METAR API response is empty.")
        return metar, SourceFetchResult("METAR_API", "success", int(len(metar)), latest, "fetched live METAR JSON window", str(LIVE_METAR_API_SNAPSHOT_PATH))
    except DNSUnavailableError as exc:
        return None, SourceFetchResult("METAR_API", "dns_unavailable", 0, None, str(exc), None)
    except Exception as exc:
        return None, SourceFetchResult("METAR_API", "error", 0, None, f"{type(exc).__name__}: {exc}", None)


def fetch_madis_raw(start_local: datetime, end_local: datetime, allow_network: bool) -> Tuple[Optional[pd.DataFrame], SourceFetchResult]:
    madis_file = os.getenv("LTAC_MADIS_FILE", "").strip()
    madis_url = os.getenv("LTAC_MADIS_URL", "").strip()
    if madis_file:
        path = Path(madis_file)
        if not path.exists():
            return None, SourceFetchResult("MADIS", "error", 0, None, f"configured file not found: {madis_file}", None)
        try:
            if path.suffix.lower() == ".csv":
                df = pd.read_csv(path)
            else:
                df = pd.json_normalize(json.loads(path.read_text(encoding="utf-8")))
            latest = None
            if "timestamp_utc" in df.columns:
                latest_dt = pd.to_datetime(df["timestamp_utc"], errors="coerce", utc=True).max()
                latest = str(latest_dt) if pd.notna(latest_dt) else None
            LIVE_MADIS_SNAPSHOT_PATH.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            return df, SourceFetchResult("MADIS", "success", int(len(df)), latest, "loaded configured MADIS file source", str(path))
        except Exception as exc:
            return None, SourceFetchResult("MADIS", "error", 0, None, f"{type(exc).__name__}: {exc}", None)
    if not madis_url:
        return None, SourceFetchResult("MADIS", "disabled_no_credentials", 0, None, "MADIS source not configured", None)
    if not allow_network:
        return None, SourceFetchResult("MADIS", "skipped_no_network", 0, None, "network disabled", None)
    try:
        text = fetch_text(
            madis_url,
            {
                "station": STATION_ID,
                "start": start_local.astimezone(UTC).isoformat(),
                "end": end_local.astimezone(UTC).isoformat(),
            },
            timeout=180,
        )
        LIVE_MADIS_SNAPSHOT_PATH.write_text(text, encoding="utf-8")
        df = pd.json_normalize(json.loads(text))
        latest = None
        if "timestamp_utc" in df.columns:
            latest_dt = pd.to_datetime(df["timestamp_utc"], errors="coerce", utc=True).max()
            latest = str(latest_dt) if pd.notna(latest_dt) else None
        return df, SourceFetchResult("MADIS", "success", int(len(df)), latest, "fetched configured MADIS source", str(LIVE_MADIS_SNAPSHOT_PATH))
    except Exception as exc:
        return None, SourceFetchResult("MADIS", "error", 0, None, f"{type(exc).__name__}: {exc}", None)


def iem_to_canonical(iem: pd.DataFrame) -> pd.DataFrame:
    obs = pd.DataFrame(
        {
            "station_id": STATION_ID,
            "source": "IEM_TR__ASOS",
            "aux_source": "",
            "timestamp_utc": pd.to_datetime(iem["timestamp_utc"], utc=True),
            "air_temperature_c": iem["air_temperature_iem_c"],
            "dew_point_c": iem["dew_point_iem_c"],
            "pressure_reference_hpa": iem["sea_level_pressure_iem_hpa"].combine_first(iem["altimeter_iem_hpa"]),
            "wind_direction_deg": iem["wind_direction_iem_deg"],
            "wind_speed_kt": iem["wind_speed_iem_kt"],
            "gust_kt": iem["gust_iem_kt"],
            "visibility_km": iem["visibility_iem_m"] / 1000.0,
            "cloud_fraction": iem["cloud_fraction_iem"],
            "ceiling_ft": iem["ceiling_iem_ft"],
            "present_weather_codes": iem["present_weather_codes_iem"],
            "raw_metar": iem["raw_metar_iem"],
        }
    ).sort_values("timestamp_utc").reset_index(drop=True)
    obs["timestamp_local"] = obs["timestamp_utc"].dt.tz_convert(LOCAL_TZ)
    obs["date_local"] = obs["timestamp_local"].dt.date
    obs["hour_local"] = obs["timestamp_local"].dt.hour
    obs["month"] = obs["timestamp_local"].dt.month
    obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
    obs["dew_point_depression_c"] = obs["air_temperature_c"] - obs["dew_point_c"]
    obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector)
    for minutes in (30, 60, 120):
        obs[f"temp_trend_{minutes}m_c"] = add_lag_difference(obs, "air_temperature_c", minutes)
        obs[f"pressure_trend_{minutes}m_hpa"] = add_lag_difference(obs, "pressure_reference_hpa", minutes)
    return obs


def noaa_to_canonical(noaa: pd.DataFrame) -> pd.DataFrame:
    obs = pd.DataFrame(
        {
            "station_id": STATION_ID,
            "source": "NOAA_ISD",
            "aux_source": "",
            "timestamp_utc": pd.to_datetime(noaa["timestamp_utc"], utc=True),
            "air_temperature_c": noaa["air_temperature_noaa_c"],
            "dew_point_c": noaa["dew_point_noaa_c"],
            "pressure_reference_hpa": noaa["sea_level_pressure_noaa_hpa"].combine_first(noaa["altimeter_noaa_hpa"]).combine_first(noaa["station_pressure_noaa_hpa"]),
            "wind_direction_deg": noaa["wind_direction_noaa_deg"],
            "wind_speed_kt": noaa["wind_speed_noaa_kt"],
            "gust_kt": noaa["gust_noaa_kt"],
            "visibility_km": noaa["visibility_noaa_m"] / 1000.0,
            "cloud_fraction": np.nan,
            "ceiling_ft": np.nan,
            "present_weather_codes": None,
            "raw_metar": None,
        }
    ).sort_values("timestamp_utc").reset_index(drop=True)
    obs["timestamp_local"] = obs["timestamp_utc"].dt.tz_convert(LOCAL_TZ)
    obs["date_local"] = obs["timestamp_local"].dt.date
    obs["hour_local"] = obs["timestamp_local"].dt.hour
    obs["month"] = obs["timestamp_local"].dt.month
    obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
    obs["dew_point_depression_c"] = obs["air_temperature_c"] - obs["dew_point_c"]
    obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector)
    for minutes in (30, 60, 120):
        obs[f"temp_trend_{minutes}m_c"] = add_lag_difference(obs, "air_temperature_c", minutes)
        obs[f"pressure_trend_{minutes}m_hpa"] = add_lag_difference(obs, "pressure_reference_hpa", minutes)
    return obs


def parse_visibility_km(value: object) -> float:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    text = str(value).strip()
    if not text:
        return np.nan
    if text.endswith("+"):
        text = text[:-1]
    try:
        return float(text) * 1.60934
    except ValueError:
        return np.nan


def cloud_fraction_from_cover(cover: object) -> float:
    mapping = {
        "CLR": 0.0,
        "SKC": 0.0,
        "NSC": 0.0,
        "NCD": 0.0,
        "FEW": 0.1875,
        "SCT": 0.4375,
        "BKN": 0.75,
        "OVC": 1.0,
        "VV": 1.0,
    }
    if cover is None or (isinstance(cover, float) and np.isnan(cover)):
        return np.nan
    return mapping.get(str(cover).strip().upper(), np.nan)


def ceiling_from_metar_clouds(clouds_value: object) -> float:
    if clouds_value is None or (isinstance(clouds_value, float) and np.isnan(clouds_value)):
        return np.nan
    bases: List[float] = []
    if isinstance(clouds_value, list):
        for item in clouds_value:
            if not isinstance(item, dict):
                continue
            cover = str(item.get("cover", "")).upper()
            base = item.get("base")
            if cover in {"BKN", "OVC", "VV"} and base not in {None, ""}:
                try:
                    bases.append(float(base))
                except (TypeError, ValueError):
                    continue
    return float(min(bases)) if bases else np.nan


def metar_api_to_canonical(metar: pd.DataFrame) -> pd.DataFrame:
    if metar.empty:
        return pd.DataFrame()
    report_time = pd.to_datetime(metar.get("reportTime"), errors="coerce", utc=True)
    if report_time.isna().all() and "obsTime" in metar.columns:
        report_time = pd.to_datetime(metar["obsTime"], unit="s", errors="coerce", utc=True)
    cloud_codes = metar.get("cover", pd.Series(index=metar.index, dtype=object))
    cloud_fraction = cloud_codes.map(cloud_fraction_from_cover)
    if "clouds" in metar.columns:
        cloud_fraction = cloud_fraction.combine_first(
            metar["clouds"].map(
                lambda items: max(
                    [cloud_fraction_from_cover(item.get("cover")) for item in items if isinstance(item, dict)]
                ) if isinstance(items, list) and items else np.nan
            )
        )
        ceiling_ft = metar["clouds"].map(ceiling_from_metar_clouds)
    else:
        ceiling_ft = pd.Series(np.nan, index=metar.index)
    obs = pd.DataFrame(
        {
            "station_id": STATION_ID,
            "source": "METAR_API",
            "aux_source": "",
            "timestamp_utc": report_time,
            "air_temperature_c": pd.to_numeric(metar.get("temp"), errors="coerce"),
            "dew_point_c": pd.to_numeric(metar.get("dewp"), errors="coerce"),
            "pressure_reference_hpa": pd.to_numeric(metar.get("altim"), errors="coerce"),
            "wind_direction_deg": pd.to_numeric(metar.get("wdir"), errors="coerce"),
            "wind_speed_kt": pd.to_numeric(metar.get("wspd"), errors="coerce"),
            "gust_kt": pd.to_numeric(metar.get("wgst"), errors="coerce"),
            "visibility_km": metar.get("visib", pd.Series(index=metar.index, dtype=object)).map(parse_visibility_km),
            "cloud_fraction": cloud_fraction,
            "ceiling_ft": ceiling_ft,
            "present_weather_codes": metar.get("wxString", pd.Series(index=metar.index, dtype=object)),
            "raw_metar": metar.get("rawOb", pd.Series(index=metar.index, dtype=object)),
        }
    ).dropna(subset=["timestamp_utc"], how="all")
    obs = obs.sort_values("timestamp_utc").reset_index(drop=True)
    if obs.empty:
        return obs
    obs["timestamp_local"] = obs["timestamp_utc"].dt.tz_convert(LOCAL_TZ)
    obs["date_local"] = obs["timestamp_local"].dt.date
    obs["hour_local"] = obs["timestamp_local"].dt.hour
    obs["month"] = obs["timestamp_local"].dt.month
    obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
    obs["dew_point_depression_c"] = obs["air_temperature_c"] - obs["dew_point_c"]
    obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector)
    for minutes in (30, 60, 120):
        obs[f"temp_trend_{minutes}m_c"] = add_lag_difference(obs, "air_temperature_c", minutes)
        obs[f"pressure_trend_{minutes}m_hpa"] = add_lag_difference(obs, "pressure_reference_hpa", minutes)
    return obs


def madis_to_canonical(madis: pd.DataFrame) -> pd.DataFrame:
    if madis.empty:
        return pd.DataFrame()
    # Accept a small normalized subset if MADIS is configured later.
    source_cols = {str(col).lower(): col for col in madis.columns}
    timestamp_col = source_cols.get("timestamp_utc") or source_cols.get("valid")
    temp_col = source_cols.get("air_temperature_c") or source_cols.get("temp_c")
    dew_col = source_cols.get("dew_point_c") or source_cols.get("dewpoint_c")
    pressure_col = source_cols.get("pressure_reference_hpa") or source_cols.get("slp_hpa")
    wind_dir_col = source_cols.get("wind_direction_deg")
    wind_speed_col = source_cols.get("wind_speed_kt")
    visibility_col = source_cols.get("visibility_km")
    if not timestamp_col or not temp_col:
        return pd.DataFrame()
    obs = pd.DataFrame(
        {
            "station_id": STATION_ID,
            "source": "MADIS",
            "aux_source": "",
            "timestamp_utc": pd.to_datetime(madis[timestamp_col], errors="coerce", utc=True),
            "air_temperature_c": pd.to_numeric(madis[temp_col], errors="coerce"),
            "dew_point_c": pd.to_numeric(madis[dew_col], errors="coerce") if dew_col else np.nan,
            "pressure_reference_hpa": pd.to_numeric(madis[pressure_col], errors="coerce") if pressure_col else np.nan,
            "wind_direction_deg": pd.to_numeric(madis[wind_dir_col], errors="coerce") if wind_dir_col else np.nan,
            "wind_speed_kt": pd.to_numeric(madis[wind_speed_col], errors="coerce") if wind_speed_col else np.nan,
            "gust_kt": np.nan,
            "visibility_km": pd.to_numeric(madis[visibility_col], errors="coerce") if visibility_col else np.nan,
            "cloud_fraction": np.nan,
            "ceiling_ft": np.nan,
            "present_weather_codes": None,
            "raw_metar": None,
        }
    ).dropna(subset=["timestamp_utc"], how="all")
    obs = obs.sort_values("timestamp_utc").reset_index(drop=True)
    if obs.empty:
        return obs
    obs["timestamp_local"] = obs["timestamp_utc"].dt.tz_convert(LOCAL_TZ)
    obs["date_local"] = obs["timestamp_local"].dt.date
    obs["hour_local"] = obs["timestamp_local"].dt.hour
    obs["month"] = obs["timestamp_local"].dt.month
    obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
    obs["dew_point_depression_c"] = obs["air_temperature_c"] - obs["dew_point_c"]
    obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector)
    for minutes in (30, 60, 120):
        obs[f"temp_trend_{minutes}m_c"] = add_lag_difference(obs, "air_temperature_c", minutes)
        obs[f"pressure_trend_{minutes}m_hpa"] = add_lag_difference(obs, "pressure_reference_hpa", minutes)
    return obs


def load_fallback_obs() -> Tuple[Optional[pd.DataFrame], str]:
    canonical_fallback: Optional[pd.DataFrame] = None
    if FALLBACK_CANONICAL_PATH.exists():
        df = pd.read_csv(FALLBACK_CANONICAL_PATH)
        required = {"timestamp_utc", "timestamp_local", "air_temperature_c", "pressure_reference_hpa"}
        if required.issubset(df.columns):
            df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")
            df["timestamp_local"] = pd.to_datetime(df["timestamp_local"], errors="coerce")
            if df["timestamp_local"].dt.tz is None:
                df["timestamp_local"] = df["timestamp_local"].dt.tz_localize(LOCAL_TZ, nonexistent="NaT", ambiguous="NaT")
            else:
                df["timestamp_local"] = df["timestamp_local"].dt.tz_convert(LOCAL_TZ)
            df["date_local"] = pd.to_datetime(df["date_local"], errors="coerce").dt.date
            if df["date_local"].nunique() >= 2:
                canonical_fallback = df.sort_values("timestamp_local").reset_index(drop=True)

    raw_fallback: Optional[pd.DataFrame] = None
    raw_fallback_label = "no_recent_iem_snapshot"
    recent_iem_path = resolve_latest_ltac_recent_iem_path()
    if recent_iem_path is not None:
        try:
            iem = parse_iem_csv(recent_iem_path)
            raw_fallback = iem_to_canonical(iem)
            raw_fallback_label = f"recent_iem_raw_fallback:{recent_iem_path.name}"
        except Exception:
            raw_fallback = None

    if canonical_fallback is not None and raw_fallback is not None:
        canonical_latest = pd.to_datetime(canonical_fallback["timestamp_local"], errors="coerce").max()
        raw_latest = pd.to_datetime(raw_fallback["timestamp_local"], errors="coerce").max()
        if pd.notna(raw_latest) and (pd.isna(canonical_latest) or raw_latest > canonical_latest):
            return raw_fallback, raw_fallback_label
        return canonical_fallback, "existing_live_canonical"
    if canonical_fallback is not None:
        return canonical_fallback, "existing_live_canonical"
    if raw_fallback is not None:
        return raw_fallback, raw_fallback_label
    return None, "no_fallback_available"


def filter_window(obs: pd.DataFrame, start_local: datetime, end_local: datetime) -> pd.DataFrame:
    filtered = obs[
        (obs["timestamp_local"] >= pd.Timestamp(start_local))
        & (obs["timestamp_local"] <= pd.Timestamp(end_local))
    ].copy()
    return filtered.sort_values("timestamp_local").reset_index(drop=True)


def merge_canonical_pair(primary: pd.DataFrame, secondary: pd.DataFrame) -> pd.DataFrame:
    merged = primary.copy().sort_values("timestamp_utc").reset_index(drop=True)
    merged["aux_source"] = merged["aux_source"].fillna("")

    secondary_prefixed = secondary.sort_values("timestamp_utc").reset_index(drop=True).add_prefix("secondary__")
    merged = pd.merge_asof(
        merged,
        secondary_prefixed,
        left_on="timestamp_utc",
        right_on="secondary__timestamp_utc",
        direction="nearest",
        tolerance=pd.Timedelta(minutes=5),
    )

    fill_cols = [
        "air_temperature_c",
        "dew_point_c",
        "dew_point_depression_c",
        "pressure_reference_hpa",
        "wind_direction_deg",
        "wind_sector",
        "wind_speed_kt",
        "gust_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "present_weather_codes",
        "raw_metar",
        "temp_trend_30m_c",
        "temp_trend_60m_c",
        "temp_trend_120m_c",
        "pressure_trend_30m_hpa",
        "pressure_trend_60m_hpa",
        "pressure_trend_120m_hpa",
    ]
    for col in fill_cols:
        sec_col = f"secondary__{col}"
        if sec_col in merged.columns:
            merged[col] = merged[col].combine_first(merged[sec_col])

    match_mask = merged["secondary__timestamp_utc"].notna()
    merged.loc[match_mask, "aux_source"] = np.where(
        merged.loc[match_mask, "aux_source"].astype(str).str.len() > 0,
        merged.loc[match_mask, "aux_source"].astype(str) + "; " + merged.loc[match_mask, "secondary__source"].astype(str),
        merged.loc[match_mask, "secondary__source"].astype(str),
    )

    secondary_only = secondary[
        ~secondary["timestamp_utc"].isin(
            merged.loc[match_mask, "secondary__timestamp_utc"].dropna().tolist()
        )
    ].copy()
    combined = pd.concat(
        [merged[[col for col in merged.columns if not col.startswith("secondary__")]], secondary_only],
        ignore_index=True,
        sort=False,
    )
    return combined.sort_values(["timestamp_utc", "source"]).drop_duplicates(subset=["timestamp_utc"], keep="first").reset_index(drop=True)


def canonical_union(
    iem_obs: Optional[pd.DataFrame],
    noaa_obs: Optional[pd.DataFrame],
    metar_obs: Optional[pd.DataFrame],
    madis_obs: Optional[pd.DataFrame],
    prefer_noaa_primary: bool,
) -> Tuple[pd.DataFrame, str]:
    available: List[pd.DataFrame] = []
    if prefer_noaa_primary:
        candidates = [noaa_obs, iem_obs, metar_obs, madis_obs]
    else:
        candidates = [iem_obs, metar_obs, noaa_obs, madis_obs]
    for item in candidates:
        if item is not None and not item.empty:
            available.append(item)
    if not available:
        raise RuntimeError("No live sources available to build canonical LTAC observations.")
    if len(available) == 1:
        source_name = str(available[0]["source"].iloc[0]).lower()
        return available[0].copy(), f"{source_name}_only"

    combined = available[0].copy()
    for secondary in available[1:]:
        combined = merge_canonical_pair(combined, secondary)
    return combined.reset_index(drop=True), "multi_source_union"


def compute_delay_and_gaps(obs: pd.DataFrame, as_of_local: datetime) -> Dict[str, object]:
    if obs.empty:
        return {
            "latest_obs_local": None,
            "delay_minutes": None,
            "max_gap_minutes": None,
            "gap_count_over_90m": 0,
        }
    ordered = obs.sort_values("timestamp_local").copy()
    latest_obs_local = pd.Timestamp(ordered["timestamp_local"].max()).to_pydatetime()
    delay_minutes = float((as_of_local - latest_obs_local).total_seconds() / 60.0)
    gap_minutes = ordered["timestamp_local"].diff().dropna().dt.total_seconds().div(60.0)
    return {
        "latest_obs_local": latest_obs_local.isoformat(),
        "delay_minutes": round(delay_minutes, 1),
        "max_gap_minutes": round(float(gap_minutes.max()), 1) if not gap_minutes.empty else None,
        "gap_count_over_90m": int((gap_minutes > 90).sum()) if not gap_minutes.empty else 0,
    }


def write_jsonl(path: Path, row: Dict[str, object]) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def archive_live_observations(canonical: pd.DataFrame, run_id: str, as_of_local: datetime, merge_mode: str) -> Dict[str, object]:
    archived = canonical.copy()
    archived["ingest_run_id"] = run_id
    archived["ingested_at_local"] = as_of_local.isoformat()
    archived["ingest_merge_mode"] = merge_mode
    if LIVE_ARCHIVE_LOG_PATH.exists():
        existing = pd.read_csv(LIVE_ARCHIVE_LOG_PATH)
        combined = pd.concat([existing, archived], ignore_index=True, sort=False)
    else:
        combined = archived.copy()
    combined["timestamp_utc"] = pd.to_datetime(combined["timestamp_utc"], errors="coerce", utc=True)
    combined["timestamp_local"] = pd.to_datetime(combined["timestamp_local"], errors="coerce")
    combined["ingested_at_local"] = pd.to_datetime(combined["ingested_at_local"], errors="coerce")
    combined = combined.sort_values(["timestamp_utc", "ingested_at_local"]).drop_duplicates(subset=["timestamp_utc"], keep="last")
    combined.to_csv(LIVE_ARCHIVE_LOG_PATH, index=False)
    manifest = {
        "rows": int(len(combined)),
        "run_id": run_id,
        "updated_at_local": as_of_local.isoformat(),
        "archive_start_local": pd.Timestamp(combined["timestamp_local"].min()).isoformat() if not combined.empty else None,
        "archive_end_local": pd.Timestamp(combined["timestamp_local"].max()).isoformat() if not combined.empty else None,
    }
    write_json(LIVE_ARCHIVE_MANIFEST_PATH, manifest)
    return manifest


def build_today_view(canonical: pd.DataFrame, target_local_day: date) -> pd.DataFrame:
    ordered = canonical.copy()
    ordered["timestamp_local"] = pd.to_datetime(ordered["timestamp_local"], errors="coerce")
    today = ordered[ordered["timestamp_local"].dt.date == target_local_day].copy()
    return today.sort_values("timestamp_local").reset_index(drop=True)


def validate_today_observations(canonical: pd.DataFrame, target_local_day: date) -> Dict[str, object]:
    if canonical.empty:
        return {
            "status": "no_live_data_today",
            "target_local_day": target_local_day.isoformat(),
            "today_rows": 0,
            "latest_obs_local": None,
            "latest_obs_date_local": None,
            "reasons": ["expected_row_count_zero"],
            "quarantine_mode": True,
            "validation_checks": {
                "expected_row_count_gt_zero": False,
                "latest_obs_date_equals_today": False,
                "no_accidental_carryover_from_yesterday": True,
                "required_fields_present": False,
            },
        }

    ordered = canonical.copy()
    ordered["timestamp_local"] = pd.to_datetime(ordered["timestamp_local"], errors="coerce")
    if "date_local" in ordered.columns:
        ordered["date_local"] = pd.to_datetime(ordered["date_local"], errors="coerce").dt.date
    else:
        ordered["date_local"] = ordered["timestamp_local"].dt.date
    ordered = ordered.dropna(subset=["timestamp_local"]).sort_values("timestamp_local")
    if ordered.empty:
        return {
            "status": "no_live_data_today",
            "target_local_day": target_local_day.isoformat(),
            "today_rows": 0,
            "latest_obs_local": None,
            "latest_obs_date_local": None,
            "reasons": ["no_valid_timestamp_rows"],
            "quarantine_mode": True,
            "validation_checks": {
                "expected_row_count_gt_zero": False,
                "latest_obs_date_equals_today": False,
                "no_accidental_carryover_from_yesterday": True,
                "required_fields_present": False,
            },
        }

    latest_obs = pd.Timestamp(ordered["timestamp_local"].max())
    latest_obs_date = latest_obs.date()
    today = ordered[ordered["timestamp_local"].dt.date == target_local_day].copy()
    today_rows = int(len(today))
    missing_required_columns = [col for col in TODAY_REQUIRED_FIELDS if col not in ordered.columns]
    latest_today_row = today.iloc[-1] if today_rows > 0 else None
    missing_required_values = []
    if latest_today_row is not None and not missing_required_columns:
        missing_required_values = [
            col for col in TODAY_REQUIRED_FIELDS if pd.isna(latest_today_row[col])
        ]
    carryover_rows = 0
    if today_rows > 0 and "date_local" in today.columns:
        carryover_rows = int((today["date_local"] != target_local_day).sum())

    validation_checks = {
        "expected_row_count_gt_zero": today_rows > 0,
        "latest_obs_date_equals_today": latest_obs_date == target_local_day,
        "no_accidental_carryover_from_yesterday": carryover_rows == 0,
        "required_fields_present": not missing_required_columns and not missing_required_values,
    }
    reasons: List[str] = []

    if latest_obs_date < target_local_day:
        status = "stale_today_data"
        reasons.append("latest_obs_date_before_today")
    elif today_rows <= 0:
        status = "no_live_data_today"
        reasons.append("expected_row_count_zero")
    elif latest_obs_date != target_local_day:
        status = "partial_today_data"
        reasons.append("latest_obs_date_not_equal_today")
    else:
        if missing_required_columns:
            reasons.append(f"missing_required_columns:{','.join(missing_required_columns)}")
        if missing_required_values:
            reasons.append(f"missing_required_fields_on_latest_today_row:{','.join(missing_required_values)}")
        if carryover_rows > 0:
            reasons.append(f"accidental_carryover_rows:{carryover_rows}")
        status = "partial_today_data" if reasons else "fresh_today_data"
    return {
        "status": status,
        "target_local_day": target_local_day.isoformat(),
        "today_rows": today_rows,
        "latest_obs_local": latest_obs.isoformat(),
        "latest_obs_date_local": latest_obs_date.isoformat(),
        "reasons": reasons,
        "quarantine_mode": status != "fresh_today_data",
        "validation_checks": validation_checks,
        "missing_required_columns": missing_required_columns,
        "missing_required_values": missing_required_values,
        "carryover_rows": carryover_rows,
    }


def quarantine_today_view(
    canonical: pd.DataFrame,
    validation: Dict[str, object],
    run_id: str,
    as_of_local: datetime,
) -> Dict[str, object]:
    staging_base = f"ltac_today_{validation['status']}_{validation['target_local_day']}_{run_id}"
    staging_csv = TODAY_QUARANTINE_DIR / f"{staging_base}.csv"
    staging_meta = TODAY_QUARANTINE_DIR / f"{staging_base}.json"
    canonical.to_csv(staging_csv, index=False)
    write_json(
        staging_meta,
        {
            "run_id": run_id,
            "as_of_local": as_of_local.isoformat(),
            "status": validation["status"],
            "target_local_day": validation["target_local_day"],
            "reasons": validation.get("reasons", []),
            "validation_checks": validation.get("validation_checks", {}),
            "today_rows": validation.get("today_rows"),
            "latest_obs_local": validation.get("latest_obs_local"),
        },
    )
    manifest_row = pd.DataFrame(
        [
            {
                "run_id": run_id,
                "as_of_local": as_of_local.isoformat(),
                "status": validation["status"],
                "target_local_day": validation["target_local_day"],
                "today_rows": validation.get("today_rows"),
                "latest_obs_local": validation.get("latest_obs_local"),
                "reasons": "|".join(validation.get("reasons", [])),
                "staging_csv_path": str(staging_csv),
                "staging_meta_path": str(staging_meta),
            }
        ]
    )
    if TODAY_QUARANTINE_MANIFEST_PATH.exists():
        existing = pd.read_csv(TODAY_QUARANTINE_MANIFEST_PATH)
        manifest_row = pd.concat([existing, manifest_row], ignore_index=True, sort=False)
    manifest_row.to_csv(TODAY_QUARANTINE_MANIFEST_PATH, index=False)
    validation["quarantine_staging_path"] = str(staging_csv)
    validation["quarantine_meta_path"] = str(staging_meta)
    return validation


def log_today_validation(validation: Dict[str, object], run_id: str, as_of_local: datetime) -> None:
    write_jsonl(
        TODAY_VALIDATION_LOG_PATH,
        {
            "run_id": run_id,
            "as_of_local": as_of_local.isoformat(),
            "status": validation["status"],
            "target_local_day": validation["target_local_day"],
            "today_rows": validation.get("today_rows"),
            "latest_obs_local": validation.get("latest_obs_local"),
            "latest_obs_date_local": validation.get("latest_obs_date_local"),
            "reasons": validation.get("reasons", []),
            "validation_checks": validation.get("validation_checks", {}),
            "quarantine_mode": validation.get("quarantine_mode", False),
            "today_view_published": validation.get("today_view_published", False),
            "quarantine_staging_path": validation.get("quarantine_staging_path"),
        },
    )


def publish_today_view(
    canonical: pd.DataFrame,
    target_local_day: date,
    run_id: str,
    as_of_local: datetime,
    dns_summary: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    validation = validate_today_observations(canonical, target_local_day)
    if dns_summary and dns_summary.get("status") == "dns_unavailable":
        validation["status"] = "dns_unavailable"
        validation["reasons"] = ["dns_preflight_unavailable"] + validation.get("reasons", [])
        validation["quarantine_mode"] = True
    if validation["status"] == "fresh_today_data":
        build_today_view(canonical, target_local_day).to_csv(LIVE_TODAY_VIEW_PATH, index=False)
        validation["today_view_published"] = True
    else:
        if LIVE_TODAY_VIEW_PATH.exists():
            LIVE_TODAY_VIEW_PATH.unlink()
        validation["today_view_published"] = False
        validation = quarantine_today_view(canonical, validation, run_id, as_of_local)
    log_today_validation(validation, run_id, as_of_local)
    return validation


def schema_validation_payload(canonical: pd.DataFrame) -> Dict[str, object]:
    contracts = build_data_contracts()
    validation = validate_schema_columns("current_day_live_observations", canonical.columns, contracts)
    if validation["missing_required"]:
        write_jsonl(
            CONTRACT_VIOLATION_LOG_PATH,
            {
                "severity": "error",
                "dataset_key": "current_day_live_observations",
                "rule_id": "live_schema_missing_required",
                "message": f"Missing required live columns: {validation['missing_required']}",
                "actual_path": str(LIVE_CANONICAL_PATH),
            },
        )
    return validation


def write_ingest_health_report(status_payload: Dict[str, object]) -> None:
    source_rows = status_payload.get("source_status", [])
    dns_preflight = status_payload.get("dns_preflight", {})
    lines = [
        "# LTAC Ingest Health",
        "",
        f"- As of local time: `{status_payload.get('as_of_local')}`",
        f"- Canonical live path: `{LIVE_CANONICAL_PATH}`",
        f"- Window rows: `{status_payload.get('canonical_rows')}`",
        f"- Merge mode: `{status_payload.get('merge_mode')}`",
        f"- Fallback used: `{status_payload.get('fallback_used')}`",
        f"- Today data status: `{status_payload.get('today_data_status')}`",
        f"- Today rows: `{status_payload.get('today_rows')}`",
        f"- Today view published: `{status_payload.get('today_view_published')}`",
        f"- Quarantine mode: `{status_payload.get('quarantine_mode')}`",
        f"- Today validation reasons: `{status_payload.get('today_validation_reasons')}`",
        f"- Switch reasons: `{status_payload.get('switch_reasons')}`",
        f"- Delay minutes: `{status_payload.get('delay_and_gaps', {}).get('delay_minutes')}`",
        "",
        "## DNS Preflight",
        f"- DNS preflight status: `{dns_preflight.get('status')}`",
        f"- Fetch failure kind: `{status_payload.get('fetch_failure_kind')}`",
    ]
    for source_name, row in dns_preflight.get("checked_hosts", {}).items():
        lines.append(
            f"- `{source_name}` / `{row.get('hostname')}`: status `{row.get('status')}`, resolver `{row.get('selected_resolver')}`, ip `{row.get('selected_ip')}`, detail `{row.get('detail')}`."
        )
    lines.extend(
        [
            "",
        "## Source Health",
        ]
    )
    for row in source_rows:
        lines.append(
            f"- `{row['name']}`: status `{row['status']}`, rows `{row['rows']}`, latest `{row['latest_obs_utc']}`, detail `{row['detail']}`."
        )
    schema_validation = status_payload.get("schema_validation", {})
    lines.extend(
        [
            "",
            "## Schema Validation",
            f"- Missing required columns: `{schema_validation.get('missing_required', [])}`",
            f"- Unexpected columns: `{schema_validation.get('unexpected_fields', [])}`",
        ]
    )
    INGEST_HEALTH_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_ingest(
    local_day: Optional[date] = None,
    lookback_hours: int = 36,
    allow_network: bool = True,
    prefer_noaa_primary: bool = False,
) -> Dict[str, object]:
    ensure_dirs()
    target_local_day = local_day or now_local().date()
    as_of_local = now_local()
    run_id = as_of_local.strftime("%Y%m%dT%H%M%S%z")
    start_local, end_local = time_window(target_local_day, lookback_hours)

    dns_config = load_dns_config()
    dns_summary = dns_preflight(dns_config.get("hosts", {}), allow_network=allow_network)
    log_dns_preflight(dns_summary, run_id, as_of_local)
    dns_hosts = dns_summary.get("checked_hosts", {})

    curl_timeout_seconds = int(dns_summary.get("curl_timeout_seconds", 60))
    iem_raw, iem_status = fetch_iem_raw(
        start_local,
        end_local,
        allow_network,
        dns_hosts.get("IEM_TR__ASOS"),
        curl_timeout_seconds,
    )
    noaa_raw, noaa_status = fetch_noaa_raw(
        start_local,
        end_local,
        allow_network,
        dns_hosts.get("NOAA_ISD"),
        curl_timeout_seconds,
    )
    metar_raw, metar_status = fetch_metar_api_raw(
        start_local,
        end_local,
        allow_network,
        dns_hosts.get("METAR_API"),
        curl_timeout_seconds,
    )
    madis_raw, madis_status = fetch_madis_raw(start_local, end_local, allow_network)

    iem_obs = iem_to_canonical(iem_raw) if iem_raw is not None and not iem_raw.empty else None
    noaa_obs = noaa_to_canonical(noaa_raw) if noaa_raw is not None and not noaa_raw.empty else None
    metar_obs = metar_api_to_canonical(metar_raw) if metar_raw is not None and not metar_raw.empty else None
    madis_obs = madis_to_canonical(madis_raw) if madis_raw is not None and not madis_raw.empty else None

    fallback_used = None
    merge_mode = None
    if iem_obs is None and noaa_obs is None and metar_obs is None and madis_obs is None:
        fallback_obs, fallback_used = load_fallback_obs()
        if fallback_obs is None or fallback_obs.empty:
            raise RuntimeError("Live ingest failed and no local fallback observations are available.")
        canonical = filter_window(fallback_obs, start_local, end_local)
        merge_mode = "fallback_only"
    else:
        canonical, merge_mode = canonical_union(
            iem_obs,
            noaa_obs,
            metar_obs,
            madis_obs,
            prefer_noaa_primary=prefer_noaa_primary,
        )
        canonical = filter_window(canonical, start_local, end_local)

    canonical = canonical.copy()
    canonical["station_id"] = STATION_ID
    canonical["date_local"] = pd.to_datetime(canonical["date_local"]).dt.date
    canonical = canonical.sort_values("timestamp_local").reset_index(drop=True)
    canonical.to_csv(LIVE_CANONICAL_PATH, index=False)
    today_guard = publish_today_view(canonical, target_local_day, run_id, as_of_local, dns_summary)
    archive_manifest = archive_live_observations(canonical, run_id, as_of_local, merge_mode)

    delay_gap = compute_delay_and_gaps(canonical, as_of_local)
    completeness = {
        "air_temperature_c": round(float(canonical["air_temperature_c"].notna().mean()), 4) if not canonical.empty else 0.0,
        "dew_point_c": round(float(canonical["dew_point_c"].notna().mean()), 4) if "dew_point_c" in canonical else 0.0,
        "pressure_reference_hpa": round(float(canonical["pressure_reference_hpa"].notna().mean()), 4) if "pressure_reference_hpa" in canonical else 0.0,
        "wind_speed_kt": round(float(canonical["wind_speed_kt"].notna().mean()), 4) if "wind_speed_kt" in canonical else 0.0,
        "visibility_km": round(float(canonical["visibility_km"].notna().mean()), 4) if "visibility_km" in canonical else 0.0,
        "cloud_fraction": round(float(canonical["cloud_fraction"].notna().mean()), 4) if "cloud_fraction" in canonical else 0.0,
        "ceiling_ft": round(float(canonical["ceiling_ft"].notna().mean()), 4) if "ceiling_ft" in canonical else 0.0,
        "gust_kt": round(float(canonical["gust_kt"].notna().mean()), 4) if "gust_kt" in canonical else 0.0,
    }
    schema_validation = schema_validation_payload(canonical)
    switch_reasons = []
    if dns_summary.get("status") == "dns_unavailable":
        switch_reasons.append("DNS preflight failed for all configured live hosts")
    if iem_status.status != "success":
        switch_reasons.append(f"IEM unavailable ({iem_status.status})")
    if metar_status.status == "success" and iem_status.status != "success":
        switch_reasons.append("METAR API promoted to primary fallback")
    if noaa_status.status == "success" and iem_status.status != "success" and metar_status.status != "success":
        switch_reasons.append("NOAA promoted because higher-priority live sources were unavailable")
    if madis_status.status == "success" and all(
        status.status != "success" for status in [iem_status, metar_status, noaa_status]
    ):
        switch_reasons.append("MADIS promoted because all higher-priority sources were unavailable")
    if fallback_used:
        switch_reasons.append(f"local fallback used: {fallback_used}")

    fetch_failure_kind = None
    if dns_summary.get("status") == "dns_unavailable":
        fetch_failure_kind = "dns_failure"
    elif allow_network and all(status.status != "success" for status in [iem_status, metar_status, noaa_status, madis_status]):
        fetch_failure_kind = "source_failure"
    elif not allow_network:
        fetch_failure_kind = "skipped_no_network"
    else:
        fetch_failure_kind = "live_fetch_success"

    status_payload = {
        "station_id": STATION_ID,
        "run_id": run_id,
        "as_of_local": as_of_local.isoformat(),
        "live_data_target_date": target_local_day.isoformat(),
        "window_start_local": start_local.isoformat(),
        "window_end_local": end_local.isoformat(),
        "canonical_rows": int(len(canonical)),
        "canonical_live_path": str(LIVE_CANONICAL_PATH),
        "today_view_path": str(LIVE_TODAY_VIEW_PATH),
        "merge_mode": merge_mode,
        "fallback_used": fallback_used,
        "today_data_status": today_guard["status"],
        "today_rows": today_guard["today_rows"],
        "today_latest_obs_local": today_guard["latest_obs_local"],
        "today_view_published": today_guard["today_view_published"],
        "quarantine_mode": today_guard.get("quarantine_mode", False),
        "today_validation_reasons": today_guard.get("reasons", []),
        "today_validation_checks": today_guard.get("validation_checks", {}),
        "today_quarantine_staging_path": today_guard.get("quarantine_staging_path"),
        "dns_preflight": dns_summary,
        "fetch_failure_kind": fetch_failure_kind,
        "source_status": [
            iem_status.__dict__,
            metar_status.__dict__,
            noaa_status.__dict__,
            madis_status.__dict__,
        ],
        "delay_and_gaps": delay_gap,
        "completeness": completeness,
        "schema_validation": schema_validation,
        "archive_manifest": archive_manifest,
        "switch_reasons": switch_reasons,
    }
    write_json(LIVE_CANONICAL_META_PATH, {
        "run_id": run_id,
        "updated_at_local": as_of_local.isoformat(),
        "live_data_target_date": target_local_day.isoformat(),
        "canonical_live_path": str(LIVE_CANONICAL_PATH),
        "today_view_path": str(LIVE_TODAY_VIEW_PATH),
        "window_start_local": start_local.isoformat(),
        "window_end_local": end_local.isoformat(),
        "merge_mode": merge_mode,
        "today_data_status": today_guard["status"],
        "today_rows": today_guard["today_rows"],
        "today_validation_reasons": today_guard.get("reasons", []),
        "quarantine_mode": today_guard.get("quarantine_mode", False),
        "dns_preflight_status": dns_summary.get("status"),
        "fetch_failure_kind": fetch_failure_kind,
        "source_priority": [
            "IEM_TR__ASOS",
            "METAR_API",
            "NOAA_ISD",
            "MADIS",
            "local_fallback",
        ],
    })
    write_json(LIVE_INGEST_STATUS_PATH, status_payload)
    write_ingest_health_report(status_payload)
    write_jsonl(INGEST_LOG_PATH, status_payload)
    return status_payload


def main() -> None:
    args = parse_args()
    payload = run_ingest(
        local_day=local_date_arg(args.local_date),
        lookback_hours=args.lookback_hours,
        allow_network=not args.no_network,
        prefer_noaa_primary=args.prefer_noaa_primary,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
