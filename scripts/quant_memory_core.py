#!/usr/bin/env python3
"""Tier 1 Quant Memory profiler for high-quality station archives.

This module is intentionally standalone and read-only. It estimates empirical
Tmax strike probabilities by matching today's state against historical station
archives. It is not wired to execution; callers decide how to use probability.

Role: this is the weather-side probability judge, not a trading executor. It
must never bypass Temporal/Sanity gates or inflate confidence when history is
sparse.

Primary mode, when historical morning anchors exist, is Forecast Error Memory:
    actual_tmax - morning_anchor_tmax = forecast_error

That answers the trading question directly: given today's morning anchor, how
often did this city beat/miss that anchor enough to resolve the strike? If
anchor history is missing or too sparse, the module falls back to the older
intraday analogue search by month/hour/current temperature/regime.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, Optional


try:
    from project_paths import BASE_DIR
except ModuleNotFoundError:  # pragma: no cover - supports direct script execution.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from project_paths import BASE_DIR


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


@dataclass(frozen=True)
class StationProfile:
    station_id: str
    city: str
    hourly_path: Path
    daily_path: Path
    hourly_time_column: str
    hourly_temp_column: str
    daily_date_column: str
    daily_tmax_column: str


STATION_PROFILES: Dict[str, StationProfile] = {
    "EGLC": StationProfile(
        station_id="EGLC",
        city="London",
        hourly_path=BASE_DIR / "reports" / "analysis" / "london_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "london_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temperature_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "LFPB": StationProfile(
        station_id="LFPB",
        city="Paris",
        hourly_path=BASE_DIR / "reports" / "analysis" / "paris_lfpb_hourly_archive_full.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "paris_tmax_daily_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="date",
        daily_tmax_column="tmax_lfpb",
    ),
    "LTFM": StationProfile(
        station_id="LTFM",
        city="Istanbul",
        hourly_path=BASE_DIR / "reports" / "analysis" / "istanbul_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "istanbul_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="date",
        daily_tmax_column="tmax_ltfm",
    ),
    "UUWW": StationProfile(
        station_id="UUWW",
        city="Moscow",
        hourly_path=BASE_DIR / "reports" / "analysis" / "moscow_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "moscow_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temperature_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "LEMD": StationProfile(
        station_id="LEMD",
        city="Madrid",
        hourly_path=BASE_DIR / "reports" / "analysis" / "LEMD_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "LEMD_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "EDDM": StationProfile(
        station_id="EDDM",
        city="Munich",
        hourly_path=BASE_DIR / "reports" / "analysis" / "EDDM_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "EDDM_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "EFHK": StationProfile(
        station_id="EFHK",
        city="Helsinki",
        hourly_path=BASE_DIR / "reports" / "analysis" / "EFHK_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "EFHK_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "EHAM": StationProfile(
        station_id="EHAM",
        city="Amsterdam",
        hourly_path=BASE_DIR / "reports" / "analysis" / "EHAM_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "EHAM_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "EPWA": StationProfile(
        station_id="EPWA",
        city="Warsaw",
        hourly_path=BASE_DIR / "reports" / "analysis" / "EPWA_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "EPWA_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "LLBG": StationProfile(
        station_id="LLBG",
        city="Tel Aviv",
        hourly_path=BASE_DIR / "reports" / "analysis" / "llbg_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "LLBG_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temperature_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "LTAC": StationProfile(
        station_id="LTAC",
        city="Ankara",
        hourly_path=BASE_DIR / "reports" / "analysis" / "LTAC_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "LTAC_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "RJTT": StationProfile(
        station_id="RJTT",
        city="Tokyo",
        hourly_path=BASE_DIR / "reports" / "analysis" / "RJTT_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "RJTT_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "RKSI": StationProfile(
        station_id="RKSI",
        city="Seoul",
        hourly_path=BASE_DIR / "reports" / "analysis" / "RKSI_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "RKSI_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "RKPK": StationProfile(
        station_id="RKPK",
        city="Busan",
        hourly_path=BASE_DIR / "reports" / "analysis" / "RKPK_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "RKPK_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "HKO": StationProfile(
        station_id="HKO",
        city="Hong Kong",
        hourly_path=BASE_DIR / "reports" / "analysis" / "VHHH_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "HKO_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KLGA": StationProfile(
        station_id="KLGA",
        city="New York City",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KLGA_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KLGA_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KLAX": StationProfile(
        station_id="KLAX",
        city="Los Angeles",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KLAX_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KLAX_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KSEA": StationProfile(
        station_id="KSEA",
        city="Seattle",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KSEA_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KSEA_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KAUS": StationProfile(
        station_id="KAUS",
        city="Austin",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KAUS_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KAUS_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KDAL": StationProfile(
        station_id="KDAL",
        city="Dallas",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KDAL_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KDAL_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KATL": StationProfile(
        station_id="KATL",
        city="Atlanta",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KATL_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KATL_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KHOU": StationProfile(
        station_id="KHOU",
        city="Houston",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KHOU_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KHOU_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KORD": StationProfile(
        station_id="KORD",
        city="Chicago",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KORD_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KORD_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KMIA": StationProfile(
        station_id="KMIA",
        city="Miami",
        hourly_path=BASE_DIR / "reports" / "analysis" / "KMIA_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "KMIA_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "LIMC": StationProfile(
        station_id="LIMC",
        city="Milan",
        hourly_path=BASE_DIR / "reports" / "analysis" / "LIMC_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "LIMC_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "NZWN": StationProfile(
        station_id="NZWN",
        city="Wellington",
        hourly_path=BASE_DIR / "reports" / "analysis" / "NZWN_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "NZWN_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "RCSS": StationProfile(
        station_id="RCSS",
        city="Taipei",
        hourly_path=BASE_DIR / "reports" / "analysis" / "RCSS_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "RCSS_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "ZSPD": StationProfile(
        station_id="ZSPD",
        city="Shanghai",
        hourly_path=BASE_DIR / "reports" / "analysis" / "ZSPD_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "ZSPD_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "ZGSZ": StationProfile(
        station_id="ZGSZ",
        city="Shenzhen",
        hourly_path=BASE_DIR / "reports" / "analysis" / "ZGSZ_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "ZGSZ_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "ZUUU": StationProfile(
        station_id="ZUUU",
        city="Chengdu",
        hourly_path=BASE_DIR / "reports" / "analysis" / "ZUUU_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "ZUUU_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "OMDB": StationProfile(
        station_id="OMDB",
        city="Dubai",
        hourly_path=BASE_DIR / "reports" / "analysis" / "OMDB_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "OMDB_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "WSSS": StationProfile(
        station_id="WSSS",
        city="Singapore",
        hourly_path=BASE_DIR / "reports" / "analysis" / "WSSS_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "WSSS_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "VTBS": StationProfile(
        station_id="VTBS",
        city="Bangkok",
        hourly_path=BASE_DIR / "reports" / "analysis" / "VTBS_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "VTBS_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "LIRF": StationProfile(
        station_id="LIRF",
        city="Rome",
        hourly_path=BASE_DIR / "reports" / "analysis" / "LIRF_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "LIRF_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "EDDB": StationProfile(
        station_id="EDDB",
        city="Berlin",
        hourly_path=BASE_DIR / "reports" / "analysis" / "EDDB_hourly_archive.csv",
        daily_path=BASE_DIR / "reports" / "analysis" / "EDDB_daily_max_series.csv",
        hourly_time_column="timestamp_local",
        hourly_temp_column="temp_c",
        daily_date_column="local_date",
        daily_tmax_column="daily_max_c",
    ),
    "KBKF": StationProfile("KBKF", "Denver", BASE_DIR / "reports" / "analysis" / "KDEN_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "KDEN_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "KDEN": StationProfile("KDEN", "Denver", BASE_DIR / "reports" / "analysis" / "KDEN_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "KDEN_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "MMMX": StationProfile("MMMX", "Mexico City", BASE_DIR / "reports" / "analysis" / "MMMX_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "MMMX_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "ZBAA": StationProfile("ZBAA", "Beijing", BASE_DIR / "reports" / "analysis" / "ZBAA_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "ZBAA_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "SAEZ": StationProfile("SAEZ", "Buenos Aires", BASE_DIR / "reports" / "analysis" / "SAEZ_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "SAEZ_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "WMKK": StationProfile("WMKK", "Kuala Lumpur", BASE_DIR / "reports" / "analysis" / "WMKK_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "WMKK_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "RPLL": StationProfile("RPLL", "Manila", BASE_DIR / "reports" / "analysis" / "RPLL_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "RPLL_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "OEJN": StationProfile("OEJN", "Jeddah", BASE_DIR / "reports" / "analysis" / "OEJN_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "OEJN_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "VILK": StationProfile("VILK", "Lucknow", BASE_DIR / "reports" / "analysis" / "VILK_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "VILK_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "ZHHH": StationProfile("ZHHH", "Wuhan", BASE_DIR / "reports" / "analysis" / "ZHHH_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "ZHHH_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "KSFO": StationProfile("KSFO", "San Francisco", BASE_DIR / "reports" / "analysis" / "KSFO_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "KSFO_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "ZUCK": StationProfile("ZUCK", "Chongqing", BASE_DIR / "reports" / "analysis" / "ZUCK_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "ZUCK_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "SBGR": StationProfile("SBGR", "Sao Paulo", BASE_DIR / "reports" / "analysis" / "SBGR_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "SBGR_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "OPKC": StationProfile("OPKC", "Karachi", BASE_DIR / "reports" / "analysis" / "OPKC_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "OPKC_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "CYYZ": StationProfile("CYYZ", "Toronto", BASE_DIR / "reports" / "analysis" / "CYYZ_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "CYYZ_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
    "FACT": StationProfile("FACT", "Cape Town", BASE_DIR / "reports" / "analysis" / "FACT_hourly_archive.csv", BASE_DIR / "reports" / "analysis" / "FACT_daily_max_series.csv", "timestamp_local", "temp_c", "local_date", "daily_max_c"),
}

DEFAULT_ANCHOR_TOLERANCE_C = 1.0
DEFAULT_FORECAST_ERROR_MIN_BASE_DAYS = 8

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
PROBABILITY_EPSILON_C = 1e-6
WIDE_TEMP_TOLERANCE_C = 2.0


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
        # A row can contain SCT + BKN layers; the max layer is the physical cap.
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
    # Older WU-derived archives store wind_speed in km/h.
    value = _safe_float(row.get("wind_speed"))
    return value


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
    # Paris archive stores values like "2023-01-01 02:00 CET". We only need
    # local calendar/month/hour, so ignore the timezone suffix safely.
    match = re.search(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})", text)
    if not match:
        return None
    try:
        return datetime.fromisoformat(f"{match.group(1)}T{match.group(2)}:{match.group(3)}:00")
    except ValueError:
        return None


def _station_profile(station_id: str) -> StationProfile:
    key = str(station_id or "").upper()
    try:
        return STATION_PROFILES[key]
    except KeyError as exc:
        raise ValueError(f"Unsupported Quant Memory station: {station_id}") from exc


def load_daily_tmax(station_id: str) -> Dict[str, float]:
    """Load local_date -> daily Tmax for a Tier 1 station."""
    profile = _station_profile(station_id)
    daily: Dict[str, float] = {}
    with profile.daily_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            local_date = str(row.get(profile.daily_date_column) or "").strip()
            tmax = _safe_float(row.get(profile.daily_tmax_column))
            if local_date and tmax is not None:
                daily[local_date] = tmax
    return daily


def _daily_has_forecast_anchor_archive(profile: StationProfile) -> bool:
    try:
        with profile.daily_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = set(reader.fieldnames or [])
    except FileNotFoundError:
        return False
    return any(key in fieldnames for key in FORECAST_ERROR_ANCHOR_COLUMNS)


def find_forecast_error_days(
    *,
    station_id: str,
    current_month: int,
    anchor_tmax: float,
    anchor_tolerance: float = DEFAULT_ANCHOR_TOLERANCE_C,
    current_wind_speed_kmh: Optional[float] = None,
    wind_tolerance_kmh: float = 10.0,
    current_cloud_cover_pct: Optional[float] = None,
    cloud_tolerance_pct: float = 25.0,
    current_shortwave_radiation: Optional[float] = None,
    shortwave_tolerance_wm2: float = 200.0,
    regime_strictness: bool = False,
) -> list[ForecastErrorDay]:
    """Find historical days whose morning forecast anchor resembled today."""
    profile = _station_profile(station_id)
    lower = float(anchor_tmax) - float(anchor_tolerance)
    upper = float(anchor_tmax) + float(anchor_tolerance)
    matches: list[ForecastErrorDay] = []

    with profile.daily_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            local_date = str(row.get(profile.daily_date_column) or row.get("local_date") or row.get("date") or "").strip()
            local_dt = _parse_local_datetime(local_date)
            historical_anchor = _row_anchor_tmax(row)
            tmax = _safe_float(row.get(profile.daily_tmax_column))
            if local_dt is None or historical_anchor is None or tmax is None:
                continue
            if local_dt.month != int(current_month):
                continue
            if not (lower <= historical_anchor <= upper):
                continue

            wind_kmh = _row_daily_wind_speed_kmh(row)
            cloud_pct = _row_daily_cloud_cover_pct(row)
            shortwave_wm2 = _row_daily_shortwave_radiation(row)
            if regime_strictness:
                regime_ok, _reason = _regime_matches(
                    row_wind_kmh=wind_kmh,
                    current_wind_kmh=_safe_float(current_wind_speed_kmh),
                    wind_tolerance_kmh=wind_tolerance_kmh,
                    row_cloud_pct=cloud_pct,
                    current_cloud_pct=_safe_float(current_cloud_cover_pct),
                    cloud_tolerance_pct=cloud_tolerance_pct,
                    row_shortwave_wm2=shortwave_wm2,
                    current_shortwave_wm2=_safe_float(current_shortwave_radiation),
                    shortwave_tolerance_wm2=shortwave_tolerance_wm2,
                )
                if not regime_ok:
                    continue

            matches.append(
                ForecastErrorDay(
                    local_date=local_dt.date().isoformat(),
                    anchor_tmax_c=round(float(historical_anchor), 2),
                    daily_tmax_c=round(float(tmax), 2),
                    forecast_error_c=round(float(tmax) - float(historical_anchor), 2),
                    wind_speed_kmh=None if wind_kmh is None else round(float(wind_kmh), 1),
                    cloud_cover_pct=None if cloud_pct is None else round(float(cloud_pct), 1),
                    shortwave_radiation_wm2=None if shortwave_wm2 is None else round(float(shortwave_wm2), 1),
                )
            )
    return sorted(matches, key=lambda day: day.local_date)


def _iter_hourly_rows(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def find_similar_days(
    *,
    station_id: str,
    current_month: int,
    current_hour: int,
    current_temp: float,
    temp_tolerance: float = 0.5,
    current_wind_speed_kmh: Optional[float] = None,
    wind_tolerance_kmh: float = 10.0,
    current_cloud_cover_pct: Optional[float] = None,
    cloud_tolerance_pct: float = 25.0,
    current_shortwave_radiation: Optional[float] = None,
    shortwave_tolerance_wm2: float = 200.0,
    regime_strictness: bool = False,
) -> list[SimilarDay]:
    """Find historical days with similar temp at same month/hour."""
    profile = _station_profile(station_id)
    daily_tmax = load_daily_tmax(profile.station_id)
    lower = float(current_temp) - float(temp_tolerance)
    upper = float(current_temp) + float(temp_tolerance)

    # One date can have multiple observations inside the same hour; keep the
    # closest match so each historical day contributes exactly once.
    best_by_date: Dict[str, tuple[float, float, Optional[float], Optional[float], Optional[float]]] = {}
    for row in _iter_hourly_rows(profile.hourly_path):
        local_dt = _parse_local_datetime(row.get(profile.hourly_time_column))
        temp = _safe_float(row.get(profile.hourly_temp_column))
        if local_dt is None or temp is None:
            continue
        if local_dt.month != int(current_month) or local_dt.hour != int(current_hour):
            continue
        if not (lower <= temp <= upper):
            continue

        wind_kmh = _row_wind_speed_kmh(row)
        cloud_pct = _row_cloud_cover_pct(row)
        shortwave_wm2 = _row_shortwave_radiation(row)
        if regime_strictness:
            matches, _reason = _regime_matches(
                row_wind_kmh=wind_kmh,
                current_wind_kmh=_safe_float(current_wind_speed_kmh),
                wind_tolerance_kmh=wind_tolerance_kmh,
                row_cloud_pct=cloud_pct,
                current_cloud_pct=_safe_float(current_cloud_cover_pct),
                cloud_tolerance_pct=cloud_tolerance_pct,
                row_shortwave_wm2=shortwave_wm2,
                current_shortwave_wm2=_safe_float(current_shortwave_radiation),
                shortwave_tolerance_wm2=shortwave_tolerance_wm2,
            )
            if not matches:
                continue

        local_date = local_dt.date().isoformat()
        delta = abs(temp - float(current_temp))
        previous = best_by_date.get(local_date)
        if previous is None or delta < previous[0]:
            best_by_date[local_date] = (delta, temp, wind_kmh, cloud_pct, shortwave_wm2)

    similar: list[SimilarDay] = []
    for local_date, (_delta, observed_temp, wind_kmh, cloud_pct, shortwave_wm2) in sorted(best_by_date.items()):
        tmax = daily_tmax.get(local_date)
        if tmax is not None:
            similar.append(
                SimilarDay(
                    local_date=local_date,
                    observed_temp_c=observed_temp,
                    daily_tmax_c=tmax,
                    wind_speed_kmh=None if wind_kmh is None else round(float(wind_kmh), 1),
                    cloud_cover_pct=None if cloud_pct is None else round(float(cloud_pct), 1),
                    shortwave_radiation_wm2=None if shortwave_wm2 is None else round(float(shortwave_wm2), 1),
                )
            )
    return similar


def _count_temperature_only_similar_days(
    *,
    station_id: str,
    current_month: int,
    current_hour: int,
    current_temp: float,
    temp_tolerance: float,
) -> int:
    return len(
        find_similar_days(
            station_id=station_id,
            current_month=current_month,
            current_hour=current_hour,
            current_temp=current_temp,
            temp_tolerance=temp_tolerance,
            regime_strictness=False,
        )
    )


def _adjacent_hours(current_hour: int) -> list[int]:
    hour = int(current_hour)
    return [candidate for candidate in (hour - 1, hour + 1) if 0 <= candidate <= 23]


def _find_similar_days_for_hours(
    *,
    hours: Iterable[int],
    station_id: str,
    current_month: int,
    current_temp: float,
    temp_tolerance: float,
    current_wind_speed_kmh: Optional[float],
    wind_tolerance_kmh: float,
    current_cloud_cover_pct: Optional[float],
    cloud_tolerance_pct: float,
    current_shortwave_radiation: Optional[float],
    shortwave_tolerance_wm2: float,
    regime_strictness: bool,
) -> tuple[list[SimilarDay], list[int]]:
    seen_dates: set[str] = set()
    combined: list[SimilarDay] = []
    used_hours: list[int] = []
    for hour in hours:
        rows = find_similar_days(
            station_id=station_id,
            current_month=current_month,
            current_hour=int(hour),
            current_temp=current_temp,
            temp_tolerance=temp_tolerance,
            current_wind_speed_kmh=current_wind_speed_kmh,
            wind_tolerance_kmh=wind_tolerance_kmh,
            current_cloud_cover_pct=current_cloud_cover_pct,
            cloud_tolerance_pct=cloud_tolerance_pct,
            current_shortwave_radiation=current_shortwave_radiation,
            shortwave_tolerance_wm2=shortwave_tolerance_wm2,
            regime_strictness=regime_strictness,
        )
        if rows:
            used_hours.append(int(hour))
        for row in rows:
            if row.local_date in seen_dates:
                continue
            seen_dates.add(row.local_date)
            combined.append(row)
    return combined, used_hours


def get_tmax_probability(
    station_id: str,
    current_month: int,
    current_hour: int,
    current_temp: float,
    target_strike: float,
    temp_tolerance: float = 0.5,
    anchor_tmax: Optional[float] = None,
    anchor_tolerance: float = DEFAULT_ANCHOR_TOLERANCE_C,
    forecast_error_min_base_days: int = DEFAULT_FORECAST_ERROR_MIN_BASE_DAYS,
    current_wind_speed_kmh: Optional[float] = None,
    wind_tolerance_kmh: float = 10.0,
    current_cloud_cover_pct: Optional[float] = None,
    cloud_tolerance_pct: float = 25.0,
    current_shortwave_radiation: Optional[float] = None,
    shortwave_tolerance_wm2: float = 200.0,
    regime_strictness: bool = False,
) -> dict:
    """Return empirical P(Tmax >= target_strike) for similar Tier 1 days.

    When historical anchor columns are present, ``anchor_tmax`` activates true
    Forecast Error Memory. Otherwise the function falls back to the safer
    intraday analogue search and exposes the fallback reason in the payload.
    """
    profile = _station_profile(station_id)
    anchor_value = _safe_float(anchor_tmax)
    forecast_error_status = "not_requested"
    forecast_error_base_days = 0
    if anchor_value is not None:
        if not _daily_has_forecast_anchor_archive(profile):
            forecast_error_status = "missing_historical_anchor_archive"
        else:
            forecast_error_days = find_forecast_error_days(
                station_id=profile.station_id,
                current_month=current_month,
                anchor_tmax=anchor_value,
                anchor_tolerance=anchor_tolerance,
                current_wind_speed_kmh=current_wind_speed_kmh,
                wind_tolerance_kmh=wind_tolerance_kmh,
                current_cloud_cover_pct=current_cloud_cover_pct,
                cloud_tolerance_pct=cloud_tolerance_pct,
                current_shortwave_radiation=current_shortwave_radiation,
                shortwave_tolerance_wm2=shortwave_tolerance_wm2,
                regime_strictness=regime_strictness,
            )
            if not forecast_error_days and regime_strictness:
                forecast_error_days = find_forecast_error_days(
                    station_id=profile.station_id,
                    current_month=current_month,
                    anchor_tmax=anchor_value,
                    anchor_tolerance=anchor_tolerance,
                    regime_strictness=False,
                )
                if forecast_error_days:
                    forecast_error_status = "regime_fallback_used"
            forecast_error_base_days = len(forecast_error_days)
            min_base = max(1, int(forecast_error_min_base_days))
            if forecast_error_base_days >= min_base:
                required_delta = round(float(target_strike) - anchor_value, 2)
                exceed = sum(
                    1
                    for day in forecast_error_days
                    if day.forecast_error_c + PROBABILITY_EPSILON_C >= required_delta
                )
                probability_pct = round((exceed / forecast_error_base_days) * 100.0, 2)
                return {
                    "station": profile.station_id,
                    "city": profile.city,
                    "method": "forecast_error_memory",
                    "inputs": {
                        "station_id": profile.station_id,
                        "current_month": int(current_month),
                        "current_hour": int(current_hour),
                        "current_temp": float(current_temp),
                        "target_strike": float(target_strike),
                        "temp_tolerance": float(temp_tolerance),
                        "effective_temp_tolerance": float(temp_tolerance),
                        "anchor_tmax": anchor_value,
                        "anchor_tolerance": float(anchor_tolerance),
                        "forecast_error_min_base_days": min_base,
                        "regime_strictness": bool(regime_strictness),
                        "current_wind_speed_kmh": _safe_float(current_wind_speed_kmh),
                        "wind_tolerance_kmh": float(wind_tolerance_kmh),
                        "current_cloud_cover_pct": _safe_float(current_cloud_cover_pct),
                        "cloud_tolerance_pct": float(cloud_tolerance_pct),
                        "current_shortwave_radiation": _safe_float(current_shortwave_radiation),
                        "shortwave_tolerance_wm2": float(shortwave_tolerance_wm2),
                    },
                    "temperature_only_similar_days": None,
                    "strict_regime_similar_days": None,
                    "regime_fallback_used": forecast_error_status == "regime_fallback_used",
                    "hour_fallback_used": False,
                    "hour_fallback_hours": [],
                    "wide_temp_fallback_used": False,
                    "regime_filtered_out_days": None,
                    "forecast_error_memory_used": True,
                    "forecast_error_memory_status": "used",
                    "forecast_error_base_days": forecast_error_base_days,
                    "forecast_error_min_base_days": min_base,
                    "total_similar_days": forecast_error_base_days,
                    "exceeding_strike_days": exceed,
                    "probability_pct": probability_pct,
                    "required_delta_c": required_delta,
                    "matching_date_range": (
                        f"{forecast_error_days[0].local_date} -> {forecast_error_days[-1].local_date}"
                        if forecast_error_days
                        else None
                    ),
                    "sample_matches": [
                        {
                            "date": day.local_date,
                            "anchor_tmax_c": day.anchor_tmax_c,
                            "daily_tmax_c": day.daily_tmax_c,
                            "forecast_error_c": day.forecast_error_c,
                            "wind_speed_kmh": day.wind_speed_kmh,
                            "cloud_cover_pct": day.cloud_cover_pct,
                            "shortwave_radiation_wm2": day.shortwave_radiation_wm2,
                        }
                        for day in forecast_error_days[:10]
                    ],
                    "delta_samples": [
                        {
                            "date": day.local_date,
                            "anchor_tmax_c": day.anchor_tmax_c,
                            "daily_tmax_c": day.daily_tmax_c,
                            "forecast_error_c": day.forecast_error_c,
                            "hit_required_delta": day.forecast_error_c + PROBABILITY_EPSILON_C >= required_delta,
                        }
                        for day in forecast_error_days[:10]
                    ],
                }
            forecast_error_status = (
                "empty_historical_anchor_matches"
                if forecast_error_base_days == 0
                else "sparse_historical_anchor_matches"
            )

    similar = find_similar_days(
        station_id=profile.station_id,
        current_month=current_month,
        current_hour=current_hour,
        current_temp=current_temp,
        temp_tolerance=temp_tolerance,
        current_wind_speed_kmh=current_wind_speed_kmh,
        wind_tolerance_kmh=wind_tolerance_kmh,
        current_cloud_cover_pct=current_cloud_cover_pct,
        cloud_tolerance_pct=cloud_tolerance_pct,
        current_shortwave_radiation=current_shortwave_radiation,
        shortwave_tolerance_wm2=shortwave_tolerance_wm2,
        regime_strictness=regime_strictness,
    )
    temperature_only_total = None
    strict_regime_total = len(similar)
    regime_fallback_used = False
    hour_fallback_used = False
    hour_fallback_hours: list[int] = []
    wide_temp_fallback_used = False
    effective_temp_tolerance = float(temp_tolerance)
    if regime_strictness:
        temperature_only_total = _count_temperature_only_similar_days(
            station_id=profile.station_id,
            current_month=current_month,
            current_hour=current_hour,
            current_temp=current_temp,
            temp_tolerance=temp_tolerance,
        )
        if strict_regime_total == 0:
            similar = find_similar_days(
                station_id=profile.station_id,
                current_month=current_month,
                current_hour=current_hour,
                current_temp=current_temp,
                temp_tolerance=temp_tolerance,
                regime_strictness=False,
            )
            regime_fallback_used = True
    if not similar:
        adjacent = _adjacent_hours(int(current_hour))
        similar, hour_fallback_hours = _find_similar_days_for_hours(
            hours=adjacent,
            station_id=profile.station_id,
            current_month=current_month,
            current_temp=current_temp,
            temp_tolerance=temp_tolerance,
            current_wind_speed_kmh=current_wind_speed_kmh,
            wind_tolerance_kmh=wind_tolerance_kmh,
            current_cloud_cover_pct=current_cloud_cover_pct,
            cloud_tolerance_pct=cloud_tolerance_pct,
            current_shortwave_radiation=current_shortwave_radiation,
            shortwave_tolerance_wm2=shortwave_tolerance_wm2,
            regime_strictness=regime_strictness and not regime_fallback_used,
        )
        if not similar and regime_strictness:
            similar, hour_fallback_hours = _find_similar_days_for_hours(
                hours=adjacent,
                station_id=profile.station_id,
                current_month=current_month,
                current_temp=current_temp,
                temp_tolerance=temp_tolerance,
                current_wind_speed_kmh=None,
                wind_tolerance_kmh=wind_tolerance_kmh,
                current_cloud_cover_pct=None,
                cloud_tolerance_pct=cloud_tolerance_pct,
                current_shortwave_radiation=None,
                shortwave_tolerance_wm2=shortwave_tolerance_wm2,
                regime_strictness=False,
            )
            if similar:
                regime_fallback_used = True
        hour_fallback_used = bool(similar)
    if not similar and float(temp_tolerance) < WIDE_TEMP_TOLERANCE_C:
        wide_temp_fallback_used = True
        effective_temp_tolerance = WIDE_TEMP_TOLERANCE_C
        similar = find_similar_days(
            station_id=profile.station_id,
            current_month=current_month,
            current_hour=current_hour,
            current_temp=current_temp,
            temp_tolerance=effective_temp_tolerance,
            regime_strictness=False,
        )
        if not similar:
            similar, hour_fallback_hours = _find_similar_days_for_hours(
                hours=_adjacent_hours(int(current_hour)),
                station_id=profile.station_id,
                current_month=current_month,
                current_temp=current_temp,
                temp_tolerance=effective_temp_tolerance,
                current_wind_speed_kmh=None,
                wind_tolerance_kmh=wind_tolerance_kmh,
                current_cloud_cover_pct=None,
                cloud_tolerance_pct=cloud_tolerance_pct,
                current_shortwave_radiation=None,
                shortwave_tolerance_wm2=shortwave_tolerance_wm2,
                regime_strictness=False,
            )
            hour_fallback_used = bool(similar)
    total = len(similar)
    exceed = sum(1 for day in similar if day.daily_tmax_c + PROBABILITY_EPSILON_C >= float(target_strike))
    probability_pct = round((exceed / total) * 100.0, 2) if total else 0.0
    required_delta = None
    delta_exceed = exceed
    delta_samples = []
    if wide_temp_fallback_used and hour_fallback_used:
        method = "wide_temp_hour_adjacent_absolute_intraday_similarity"
    elif wide_temp_fallback_used:
        method = "wide_temp_absolute_intraday_similarity"
    elif hour_fallback_used and regime_strictness and regime_fallback_used:
        method = "hour_adjacent_regime_fallback_absolute_intraday_similarity"
    elif hour_fallback_used and regime_strictness:
        method = "hour_adjacent_regime_strict_intraday_similarity"
    elif hour_fallback_used:
        method = "hour_adjacent_absolute_intraday_similarity"
    elif regime_strictness and regime_fallback_used:
        method = "regime_strict_fallback_absolute_intraday_similarity"
    elif regime_strictness:
        method = "regime_strict_intraday_similarity"
    else:
        method = "absolute_intraday_similarity"

    if anchor_value is not None:
        required_delta = round(float(target_strike) - anchor_value, 2)
        delta_samples = [
            {
                "date": day.local_date,
                "hour_temp_c": day.observed_temp_c,
                "daily_tmax_c": day.daily_tmax_c,
                "delta_vs_anchor_c": round(day.daily_tmax_c - anchor_value, 2),
                "hit_required_delta": (day.daily_tmax_c - anchor_value) + PROBABILITY_EPSILON_C >= required_delta,
            }
            for day in similar[:10]
        ]
        delta_exceed = sum(
            1
            for day in similar
            if (day.daily_tmax_c - anchor_value) + PROBABILITY_EPSILON_C >= required_delta
        )
        if wide_temp_fallback_used and hour_fallback_used:
            method = "wide_temp_hour_adjacent_forecast_error_fallback_intraday_similarity"
        elif wide_temp_fallback_used:
            method = "wide_temp_forecast_error_fallback_intraday_similarity"
        elif hour_fallback_used and regime_strictness and regime_fallback_used:
            method = "hour_adjacent_regime_fallback_forecast_error_fallback_intraday_similarity"
        elif hour_fallback_used and regime_strictness:
            method = "hour_adjacent_regime_strict_forecast_error_fallback_intraday_similarity"
        elif hour_fallback_used:
            method = "hour_adjacent_forecast_error_fallback_intraday_similarity"
        elif regime_strictness and regime_fallback_used:
            method = "regime_strict_fallback_forecast_error_fallback_intraday_similarity"
        elif regime_strictness:
            method = "regime_strict_forecast_error_fallback_intraday_similarity"
        else:
            method = "forecast_error_fallback_intraday_similarity"

    return {
        "station": profile.station_id,
        "city": profile.city,
        "method": method,
        "inputs": {
            "station_id": profile.station_id,
            "current_month": int(current_month),
            "current_hour": int(current_hour),
            "current_temp": float(current_temp),
            "target_strike": float(target_strike),
            "temp_tolerance": float(temp_tolerance),
            "effective_temp_tolerance": float(effective_temp_tolerance),
            "anchor_tmax": anchor_value,
            "anchor_tolerance": float(anchor_tolerance),
            "forecast_error_min_base_days": max(1, int(forecast_error_min_base_days)),
            "regime_strictness": bool(regime_strictness),
            "current_wind_speed_kmh": _safe_float(current_wind_speed_kmh),
            "wind_tolerance_kmh": float(wind_tolerance_kmh),
            "current_cloud_cover_pct": _safe_float(current_cloud_cover_pct),
            "cloud_tolerance_pct": float(cloud_tolerance_pct),
            "current_shortwave_radiation": _safe_float(current_shortwave_radiation),
            "shortwave_tolerance_wm2": float(shortwave_tolerance_wm2),
        },
        "temperature_only_similar_days": temperature_only_total,
        "strict_regime_similar_days": strict_regime_total if regime_strictness else None,
        "regime_fallback_used": regime_fallback_used,
        "hour_fallback_used": hour_fallback_used,
        "hour_fallback_hours": hour_fallback_hours,
        "wide_temp_fallback_used": wide_temp_fallback_used,
        "forecast_error_memory_used": False,
        "forecast_error_memory_status": forecast_error_status,
        "forecast_error_base_days": forecast_error_base_days,
        "forecast_error_min_base_days": max(1, int(forecast_error_min_base_days)),
        "regime_filtered_out_days": (
            None
            if temperature_only_total is None
            else max(0, int(temperature_only_total) - int(strict_regime_total))
        ),
        "total_similar_days": total,
        "exceeding_strike_days": delta_exceed,
        "probability_pct": probability_pct,
        "required_delta_c": required_delta,
        "matching_date_range": (
            f"{similar[0].local_date} -> {similar[-1].local_date}" if similar else None
        ),
        "sample_matches": [
            {
                "date": day.local_date,
                "hour_temp_c": day.observed_temp_c,
                "daily_tmax_c": day.daily_tmax_c,
                "wind_speed_kmh": day.wind_speed_kmh,
                "cloud_cover_pct": day.cloud_cover_pct,
                "shortwave_radiation_wm2": day.shortwave_radiation_wm2,
            }
            for day in similar[:10]
        ],
        "delta_samples": delta_samples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Tier 1 Quant Memory profiler")
    parser.add_argument("--station", default="EGLC", choices=sorted(STATION_PROFILES))
    parser.add_argument("--month", type=int, default=5)
    parser.add_argument("--hour", type=int, default=11)
    parser.add_argument("--temp", type=float, default=15.0)
    parser.add_argument("--strike", type=float, default=20.0)
    parser.add_argument("--tolerance", type=float, default=0.5)
    parser.add_argument("--anchor-tmax", type=float, default=None)
    parser.add_argument("--anchor-tolerance", type=float, default=DEFAULT_ANCHOR_TOLERANCE_C)
    parser.add_argument("--forecast-error-min-base-days", type=int, default=DEFAULT_FORECAST_ERROR_MIN_BASE_DAYS)
    parser.add_argument("--regime-strict", action="store_true", help="Filter analogues by live wind/cloud/solar regime.")
    parser.add_argument("--wind-kmh", type=float, default=None)
    parser.add_argument("--wind-tolerance-kmh", type=float, default=10.0)
    parser.add_argument("--cloud-pct", type=float, default=None)
    parser.add_argument("--cloud-tolerance-pct", type=float, default=25.0)
    parser.add_argument("--shortwave", type=float, default=None)
    parser.add_argument("--shortwave-tolerance", type=float, default=200.0)
    args = parser.parse_args()

    result = get_tmax_probability(
        station_id=args.station,
        current_month=args.month,
        current_hour=args.hour,
        current_temp=args.temp,
        target_strike=args.strike,
        temp_tolerance=args.tolerance,
        anchor_tmax=args.anchor_tmax,
        anchor_tolerance=args.anchor_tolerance,
        forecast_error_min_base_days=args.forecast_error_min_base_days,
        current_wind_speed_kmh=args.wind_kmh,
        wind_tolerance_kmh=args.wind_tolerance_kmh,
        current_cloud_cover_pct=args.cloud_pct,
        cloud_tolerance_pct=args.cloud_tolerance_pct,
        current_shortwave_radiation=args.shortwave,
        shortwave_tolerance_wm2=args.shortwave_tolerance,
        regime_strictness=args.regime_strict,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
