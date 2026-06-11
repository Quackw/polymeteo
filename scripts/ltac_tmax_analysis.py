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
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import requests
from astral import LocationInfo
from astral.sun import sun
from zoneinfo import ZoneInfo

from scripts.ltac_tmax_parsing import (
    circular_diff_deg,
    cloud_code_to_fraction,
    coalesce_numeric,
    inhg_to_hpa,
    knots_to_ms,
    maybe_float,
    miles_to_meters,
    normalize_weather_codes,
    parse_iem_metadata,
    parse_noaa_gust,
    parse_noaa_ma1,
    parse_noaa_pressure,
    parse_noaa_temperature,
    parse_noaa_visibility,
    parse_noaa_wnd,
    wind_sector,
)
from scripts.ltac_tmax_models import (
    apply_rule_model,
    build_model_inputs,
    build_rule_adjustments,
    evaluate_models,
    evaluate_rule_model,
    model_pipelines,
    split_train_test,
)
from scripts.ltac_tmax_daily_features import (
    aggregate_daily_features,
    build_top_features,
    compute_correlation_table,
    quality_summary,
    seasonality_table,
)
from scripts.ltac_tmax_report import build_ltac_tmax_report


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
    return build_ltac_tmax_report(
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
        seasonality=seasonality_table(daily),
        station_icao=STATION_ICAO,
        noaa_station_id=NOAA_STATION_ID,
        noaa_global_hourly_url=NOAA_GLOBAL_HOURLY_URL,
        noaa_history_url=NOAA_HISTORY_URL,
        iem_asos_url=IEM_ASOS_URL,
        iem_site_url=IEM_SITE_URL,
    )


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
    log("Aggregating local-day Tmax targets and daily feature set...")
    daily = aggregate_daily_features(observations, local_tz=LOCAL_TZ)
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
