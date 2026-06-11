"""Canonical observation transforms for LTAC live ingest.

These helpers convert provider-specific observation frames into the canonical
LTAC live-observation schema. They do not fetch network sources or write
runtime files.
"""

from __future__ import annotations

from typing import List

import numpy as np
import pandas as pd
from zoneinfo import ZoneInfo

from scripts.ltac_tmax_analysis import add_lag_difference, wind_sector


LOCAL_TZ = ZoneInfo("Europe/Istanbul")
STATION_ID = "LTAC"


def add_common_canonical_features(obs: pd.DataFrame) -> pd.DataFrame:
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
    return add_common_canonical_features(obs)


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
    return add_common_canonical_features(obs)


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
    return add_common_canonical_features(obs)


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
    return add_common_canonical_features(obs)
