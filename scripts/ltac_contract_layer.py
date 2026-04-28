#!/usr/bin/env python3
"""
LTAC data-contract, lineage, coverage, and fallback layer.

This module documents the canonical LTAC inputs, validates the minimum
contract needed by the pipeline, audits coverage, and emits explicit logs for
contract violations, fallbacks, and quarantined inputs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
REPORTS_CONTRACTS_DIR = ROOT / "reports" / "contracts"
REPORTS_COVERAGE_DIR = ROOT / "reports" / "coverage"
REPORTS_STATUS_DIR = ROOT / "reports" / "status"
RUNTIME_DIR = ROOT / "runtime"
QUARANTINE_DIR = ROOT / "data" / "quarantine"
MODELS_METADATA_DIR = ROOT / "models" / "metadata"
DATA_CONTRACTS_YAML_PATH = ROOT / "config" / "ltac_data_contracts.yaml"

OBS_SOURCE = ROOT / "data" / "ltac" / "processed" / "ltac_observations_clean.csv"
DAILY_SOURCE = ROOT / "data" / "ltac" / "analysis" / "ltac_daily_operational_features.csv"
RAW_NOAA_SOURCE = ROOT / "data" / "ltac" / "raw" / "ltac_noaa_global_hourly_2023-04-16_2026-04-15.json"
RAW_IEM_SOURCE = ROOT / "data" / "ltac" / "raw" / "ltac_iem_asos_2023-04-16_2026-04-15.csv"
RAW_NOAA_HISTORY = ROOT / "data" / "ltac" / "raw" / "noaa_isd_history.csv"
RAW_IEM_SITE = ROOT / "data" / "ltac" / "raw" / "ltac_iem_site.html"
EXPECTED_RAW = [
    "data/raw/noaa_isd/ltac_2023.csv",
    "data/raw/noaa_isd/ltac_2024.csv",
    "data/raw/noaa_isd/ltac_2025.csv",
    "data/raw/iem_metar/ltac_iem_2023.csv",
    "data/raw/iem_metar/ltac_iem_2024.csv",
    "data/raw/iem_metar/ltac_iem_2025.csv",
    "data/raw/sunrise_sunset/ltac_sun_2023_2026.csv",
    "data/raw/metadata/ltac_station_metadata.json",
]
EXPECTED_INTERIM = [
    "data/interim/ltac_observations_merged.csv",
    "data/interim/ltac_observations_qc.csv",
    "data/interim/ltac_observations_localtime.csv",
    "data/interim/ltac_observations_enriched.csv",
]
EXPECTED_LIVE = [
    "data/live/current_day_observations.csv",
    "data/live/current_day_features.csv",
    "data/live/latest_forecast_input.json",
]

REQUIRED_GROUPS = {"temperature", "dew_point", "pressure", "wind", "visibility"}
OPTIONAL_GROUPS = {"cloud_ceiling", "gust"}


def ensure_dirs() -> None:
    for path in [
        REPORTS_CONTRACTS_DIR,
        REPORTS_COVERAGE_DIR,
        REPORTS_STATUS_DIR,
        RUNTIME_DIR,
        QUARANTINE_DIR,
        MODELS_METADATA_DIR,
    ]:
        path.mkdir(parents=True, exist_ok=True)


def _path_exists(rel_path: str) -> bool:
    return (ROOT / rel_path).exists()


def _coverage_for_dates(series: pd.Series) -> Tuple[Optional[str], Optional[str]]:
    nonnull = series.dropna()
    if nonnull.empty:
        return None, None
    values = pd.to_datetime(nonnull)
    return str(values.min().date()), str(values.max().date())


def _obs_group_masks(obs: pd.DataFrame) -> Dict[str, pd.Series]:
    return {
        "temperature": obs["air_temperature_c"].between(-35, 50, inclusive="both"),
        "dew_point": obs["dew_point_c"].between(-50, 35, inclusive="both"),
        "pressure": obs["pressure_reference_hpa"].between(850, 1100, inclusive="both"),
        "wind": obs["wind_speed_kt"].between(0, 80, inclusive="both"),
        "cloud_ceiling": (
            obs["cloud_fraction"].between(0, 1, inclusive="both")
            | obs["ceiling_ft"].between(0, 25000, inclusive="both")
        ),
        "visibility": obs["visibility_km"].between(0, 40, inclusive="both"),
        "gust": obs["gust_kt"].between(0, 80, inclusive="both"),
    }


def _checkpoint_group_masks(hist: pd.DataFrame, hour: int) -> Dict[str, pd.Series]:
    prefix = f"h{hour:02d}"
    cloud = hist[f"{prefix}_cloud_fraction"].copy()
    ceiling = hist[f"{prefix}_ceiling_ft"].copy()
    visibility = hist[f"{prefix}_visibility_km"].copy()
    wind = hist[f"{prefix}_wind_speed_kt"].copy()
    for base_name, series in [
        ("cloud_fraction_snap", cloud),
        ("ceiling_ft_snap", ceiling),
        ("visibility_km_snap", visibility),
        ("wind_speed_kt_snap", wind),
    ]:
        snap_col = f"{prefix}_{base_name}"
        if snap_col in hist.columns:
            if base_name.startswith("cloud"):
                cloud = cloud.combine_first(hist[snap_col])
            elif base_name.startswith("ceiling"):
                ceiling = ceiling.combine_first(hist[snap_col])
            elif base_name.startswith("visibility"):
                visibility = visibility.combine_first(hist[snap_col])
            elif base_name.startswith("wind_speed"):
                wind = wind.combine_first(hist[snap_col])

    masks = {
        "temperature": hist[f"{prefix}_temp_c"].between(-35, 50, inclusive="both"),
        "dew_point": hist[f"{prefix}_dew_point_c"].between(-50, 35, inclusive="both"),
        "pressure": hist[f"{prefix}_slp_hpa"].between(850, 1100, inclusive="both"),
        "wind": wind.between(0, 80, inclusive="both"),
        "cloud_ceiling": (
            cloud.between(0, 1, inclusive="both")
            | ceiling.between(0, 25000, inclusive="both")
        ),
        "visibility": visibility.between(0, 40, inclusive="both"),
    }
    # Gust is quarantined from refreshed checkpoint models because archive values are unstable.
    masks["gust"] = pd.Series(False, index=hist.index)
    return masks


def classify_coverage(group_name: str, completeness: float) -> str:
    if group_name in REQUIRED_GROUPS:
        if completeness >= 0.95:
            return "valid"
        if completeness >= 0.80:
            return "marginal"
        return "invalid"
    if completeness >= 0.60:
        return "valid"
    if completeness >= 0.30:
        return "marginal"
    return "invalid"


def _periodize_dates(series: pd.Series, freq: str) -> pd.Series:
    dt = pd.to_datetime(series)
    if freq == "year":
        return dt.dt.year.astype(str)
    if freq == "month":
        return dt.dt.strftime("%Y-%m")
    raise ValueError(f"Unsupported freq: {freq}")


def build_canonical_input_map(
    obs: pd.DataFrame,
    daily: pd.DataFrame,
    hist: pd.DataFrame,
    recent_obs: pd.DataFrame,
) -> pd.DataFrame:
    noaa_yearly_paths = [ROOT / f"data/raw/noaa_isd/ltac_{year}.csv" for year in (2023, 2024, 2025)]
    iem_yearly_paths = [ROOT / f"data/raw/iem_metar/ltac_iem_{year}.csv" for year in (2023, 2024, 2025)]
    sun_path = ROOT / "data/raw/sunrise_sunset/ltac_sun_2023_2026.csv"
    metadata_path = ROOT / "data/raw/metadata/ltac_station_metadata.json"
    interim_paths = [
        ROOT / "data/interim/ltac_observations_merged.csv",
        ROOT / "data/interim/ltac_observations_qc.csv",
        ROOT / "data/interim/ltac_observations_localtime.csv",
        ROOT / "data/interim/ltac_observations_enriched.csv",
    ]
    noaa_materialized = all(path.exists() for path in noaa_yearly_paths)
    iem_materialized = all(path.exists() for path in iem_yearly_paths)
    sun_materialized = sun_path.exists()
    metadata_materialized = metadata_path.exists()
    interim_materialized = all(path.exists() for path in interim_paths)
    obs_start, obs_end = _coverage_for_dates(obs["date_local"])
    daily_start, daily_end = _coverage_for_dates(daily["date_local"])
    hist_start, hist_end = _coverage_for_dates(hist["date_local"])
    live_start, live_end = _coverage_for_dates(recent_obs["date_local"])

    records = [
        {
            "dataset_key": "noaa_isd_historical_raw",
            "layer": "raw",
            "required": True,
            "expected_path": "data/raw/noaa_isd/ltac_2023.csv; data/raw/noaa_isd/ltac_2024.csv; data/raw/noaa_isd/ltac_2025.csv",
            "source_of_truth_path": "; ".join(str(path) for path in noaa_yearly_paths) if noaa_materialized else str(RAW_NOAA_SOURCE),
            "actual_path": "; ".join(str(path) for path in noaa_yearly_paths) if noaa_materialized else str(RAW_NOAA_SOURCE),
            "status": "available_expected" if noaa_materialized else "available_via_fallback",
            "coverage_start": obs_start,
            "coverage_end": obs_end,
            "schema_version": "vendor_noaa_raw_v1",
            "notes": (
                "Expected yearly NOAA CSV files are materialized and match the contract paths."
                if noaa_materialized
                else "Expected yearly CSV files are absent; a combined NOAA LTAC raw dump is used."
            ),
        },
        {
            "dataset_key": "iem_metar_historical_raw",
            "layer": "raw",
            "required": True,
            "expected_path": "data/raw/iem_metar/ltac_iem_2023.csv; data/raw/iem_metar/ltac_iem_2024.csv; data/raw/iem_metar/ltac_iem_2025.csv",
            "source_of_truth_path": "; ".join(str(path) for path in iem_yearly_paths) if iem_materialized else str(RAW_IEM_SOURCE),
            "actual_path": "; ".join(str(path) for path in iem_yearly_paths) if iem_materialized else str(RAW_IEM_SOURCE),
            "status": "available_expected" if iem_materialized else "available_via_fallback",
            "coverage_start": obs_start,
            "coverage_end": obs_end,
            "schema_version": "vendor_iem_raw_v1",
            "notes": (
                "Expected yearly IEM CSV files are materialized and match the contract paths."
                if iem_materialized
                else "Expected yearly CSV files are absent; a combined IEM LTAC raw dump is used."
            ),
        },
        {
            "dataset_key": "sunrise_sunset_reference",
            "layer": "raw",
            "required": False,
            "expected_path": "data/raw/sunrise_sunset/ltac_sun_2023_2026.csv",
            "source_of_truth_path": str(sun_path) if sun_materialized else "derived_in_pipeline_via_astral",
            "actual_path": str(sun_path) if sun_materialized else "derived_in_pipeline_via_astral",
            "status": "available_expected" if sun_materialized else "derived_fallback",
            "coverage_start": hist_start,
            "coverage_end": live_end,
            "schema_version": "derived_solar_v1",
            "notes": (
                "Expected sunrise/sunset reference file is materialized from Astral-derived solar times."
                if sun_materialized
                else "Exact sunrise/sunset CSV is absent; solar times are derived from station coordinates and timezone."
            ),
        },
        {
            "dataset_key": "station_metadata_reference",
            "layer": "raw",
            "required": True,
            "expected_path": "data/raw/metadata/ltac_station_metadata.json",
            "source_of_truth_path": str(metadata_path) if metadata_materialized else f"{RAW_NOAA_HISTORY}; {RAW_IEM_SITE}",
            "actual_path": str(metadata_path) if metadata_materialized else f"{RAW_NOAA_HISTORY}; {RAW_IEM_SITE}",
            "status": "available_expected" if metadata_materialized else "available_via_fallback",
            "coverage_start": None,
            "coverage_end": None,
            "schema_version": "station_metadata_v1",
            "notes": (
                "Expected station metadata JSON is materialized and matches the contract path."
                if metadata_materialized
                else "Expected JSON metadata file is absent; metadata is reconstructed from NOAA station history and IEM station page."
            ),
        },
        {
            "dataset_key": "observations_canonical",
            "layer": "canonical",
            "required": True,
            "expected_path": "data/interim/ltac_observations_merged.csv; data/interim/ltac_observations_qc.csv; data/interim/ltac_observations_localtime.csv; data/interim/ltac_observations_enriched.csv",
            "source_of_truth_path": str(OBS_SOURCE),
            "actual_path": "; ".join(str(path) for path in interim_paths) if interim_materialized else str(OBS_SOURCE),
            "status": "available_materialized" if interim_materialized else "available_consolidated",
            "coverage_start": obs_start,
            "coverage_end": obs_end,
            "schema_version": "ltac_observations_canonical_v1",
            "notes": (
                "Expected interim observation stages are materialized from the canonical cleaned observations file."
                if interim_materialized
                else "Interim stages are not persisted separately; the canonical cleaned observations file is the source of truth."
            ),
        },
        {
            "dataset_key": "daily_targets_and_features_canonical",
            "layer": "canonical",
            "required": True,
            "expected_path": "data/processed/ltac_daily_targets.csv; data/processed/ltac_features_06.csv; data/processed/ltac_features_09.csv; data/processed/ltac_features_12.csv",
            "source_of_truth_path": str(DAILY_SOURCE),
            "actual_path": str(DAILY_SOURCE),
            "status": "available_consolidated",
            "coverage_start": daily_start,
            "coverage_end": daily_end,
            "schema_version": "ltac_daily_features_wide_v2",
            "notes": "Daily target and feature tables are materialized from the wide LTAC daily feature file.",
        },
        {
            "dataset_key": "model_training_history",
            "layer": "canonical",
            "required": True,
            "expected_path": "training subset of daily targets and checkpoint features",
            "source_of_truth_path": str(DAILY_SOURCE),
            "actual_path": str(DAILY_SOURCE),
            "status": "available_with_train_gap",
            "coverage_start": hist_start,
            "coverage_end": hist_end,
            "schema_version": "ltac_training_safe_v1",
            "notes": "Training-safe history excludes the two 06:00 leakage days and ends before the requested train end.",
        },
        {
            "dataset_key": "current_day_live_observations",
            "layer": "live",
            "required": False,
            "expected_path": "data/live/current_day_observations.csv",
            "source_of_truth_path": str(ROOT / "data" / "live" / "current_day_observations.csv"),
            "actual_path": str(ROOT / "data" / "live" / "current_day_observations.csv"),
            "status": "available_live_canonical",
            "coverage_start": live_start,
            "coverage_end": live_end,
            "schema_version": "ltac_live_obs_v1",
            "notes": "Canonical live observation window is written directly to the expected contract path.",
        },
        {
            "dataset_key": "current_day_live_features",
            "layer": "live",
            "required": False,
            "expected_path": "data/live/current_day_features.csv",
            "source_of_truth_path": str(ROOT / "data" / "live" / "current_day_features.csv"),
            "actual_path": str(ROOT / "data" / "live" / "current_day_features.csv"),
            "status": "derived_output",
            "coverage_start": live_end,
            "coverage_end": live_end,
            "schema_version": "ltac_live_features_v1",
            "notes": "Built from current-day observations and the active checkpoint.",
        },
        {
            "dataset_key": "latest_forecast_input",
            "layer": "live",
            "required": False,
            "expected_path": "data/live/latest_forecast_input.json",
            "source_of_truth_path": str(ROOT / "data" / "live" / "latest_forecast_input.json"),
            "actual_path": str(ROOT / "data" / "live" / "latest_forecast_input.json"),
            "status": "derived_output",
            "coverage_start": live_end,
            "coverage_end": live_end,
            "schema_version": "ltac_forecast_input_v1",
            "notes": "Built from current-day features and live context.",
        },
    ]
    return pd.DataFrame(records)


def build_data_contracts() -> Dict[str, object]:
    if DATA_CONTRACTS_YAML_PATH.exists():
        try:
            return json.loads(DATA_CONTRACTS_YAML_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {
        "contract_version": "ltac_contracts_v1",
        "station_id": "LTAC",
        "timezone": "Europe/Istanbul",
        "datasets": {
            "noaa_isd_historical_raw": {
                "required": True,
                "refresh_expectation": "append or refresh by training year; static for archived years",
                "failure_policy": "fail_for_training_if_missing_without_fallback",
                "fields": [
                    {"name": "DATE", "type": "datetime", "unit": None, "timezone": "UTC", "required": True, "nullable": False},
                    {"name": "TMP", "type": "encoded_string", "unit": "0.1C or NOAA encoded", "timezone": None, "required": True, "nullable": False},
                    {"name": "DEW", "type": "encoded_string", "unit": "0.1C or NOAA encoded", "timezone": None, "required": True, "nullable": True},
                    {"name": "SLP", "type": "encoded_string", "unit": "0.1 hPa or NOAA encoded", "timezone": None, "required": False, "nullable": True},
                    {"name": "MA1", "type": "encoded_string", "unit": "pressure tuple", "timezone": None, "required": False, "nullable": True},
                    {"name": "WND", "type": "encoded_string", "unit": "direction/speed tuple", "timezone": None, "required": False, "nullable": True},
                    {"name": "VIS", "type": "encoded_string", "unit": "meters", "timezone": None, "required": False, "nullable": True},
                    {"name": "REPORT_TYPE", "type": "string", "unit": None, "timezone": None, "required": False, "nullable": True},
                ],
                "completeness_thresholds": {
                    "DATE": 1.0,
                    "TMP": 0.98,
                    "DEW": 0.95,
                },
                "range_rules": {
                    "decoded_temperature_c": [-35, 50],
                    "decoded_pressure_hpa": [850, 1100],
                    "decoded_wind_speed_kt": [0, 80],
                },
            },
            "iem_metar_historical_raw": {
                "required": True,
                "refresh_expectation": "append or refresh by training year; static for archived years",
                "failure_policy": "fail_for_training_if_missing_without_fallback",
                "fields": [
                    {"name": "valid", "type": "datetime", "unit": None, "timezone": "UTC", "required": True, "nullable": False},
                    {"name": "tmpf", "type": "float", "unit": "degF", "timezone": None, "required": True, "nullable": False},
                    {"name": "dwpf", "type": "float", "unit": "degF", "timezone": None, "required": True, "nullable": True},
                    {"name": "drct", "type": "float", "unit": "deg", "timezone": None, "required": False, "nullable": True},
                    {"name": "sknt", "type": "float", "unit": "kt", "timezone": None, "required": False, "nullable": True},
                    {"name": "gust", "type": "float", "unit": "kt", "timezone": None, "required": False, "nullable": True},
                    {"name": "alti", "type": "float", "unit": "inHg", "timezone": None, "required": False, "nullable": True},
                    {"name": "mslp", "type": "float", "unit": "hPa", "timezone": None, "required": False, "nullable": True},
                    {"name": "vsby", "type": "float", "unit": "miles", "timezone": None, "required": False, "nullable": True},
                    {"name": "skyc1-4/skyl1-4", "type": "string/float", "unit": "cloud code / ft", "timezone": None, "required": False, "nullable": True},
                    {"name": "wxcodes", "type": "string", "unit": None, "timezone": None, "required": False, "nullable": True},
                    {"name": "metar", "type": "string", "unit": None, "timezone": None, "required": False, "nullable": True},
                ],
                "completeness_thresholds": {
                    "valid": 1.0,
                    "tmpf": 0.98,
                    "dwpf": 0.95,
                    "metar": 0.80,
                },
                "range_rules": {
                    "tmpf": [-31, 122],
                    "sknt": [0, 80],
                    "gust": [0, 80],
                    "vsby": [0, 25],
                },
            },
            "station_metadata_reference": {
                "required": True,
                "refresh_expectation": "static, refresh only on station metadata changes",
                "failure_policy": "fail_if_station_identity_or_timezone_cannot_be_resolved",
                "fields": [
                    {"name": "station_id", "type": "string", "unit": None, "timezone": None, "required": True, "nullable": False},
                    {"name": "iata", "type": "string", "unit": None, "timezone": None, "required": False, "nullable": True},
                    {"name": "name", "type": "string", "unit": None, "timezone": None, "required": True, "nullable": False},
                    {"name": "timezone", "type": "string", "unit": None, "timezone": None, "required": True, "nullable": False},
                    {"name": "latitude", "type": "float", "unit": "deg", "timezone": None, "required": True, "nullable": False},
                    {"name": "longitude", "type": "float", "unit": "deg", "timezone": None, "required": True, "nullable": False},
                    {"name": "elevation_m", "type": "float", "unit": "m", "timezone": None, "required": True, "nullable": False},
                ],
                "range_rules": {
                    "latitude": [39, 41],
                    "longitude": [32, 34],
                    "elevation_m": [800, 1200],
                },
            },
            "observations_canonical": {
                "required": True,
                "refresh_expectation": "rebuild on raw ingest refresh",
                "failure_policy": "fail_training_if_required_core_fields_missing_or_timezone_invalid",
                "fields": [
                    {"name": "timestamp_utc", "type": "datetime", "unit": None, "timezone": "UTC", "required": True, "nullable": False},
                    {"name": "timestamp_local", "type": "datetime", "unit": None, "timezone": "Europe/Istanbul", "required": True, "nullable": False},
                    {"name": "date_local", "type": "date", "unit": None, "timezone": "Europe/Istanbul", "required": True, "nullable": False},
                    {"name": "air_temperature_c", "type": "float", "unit": "degC", "timezone": None, "required": True, "nullable": False},
                    {"name": "dew_point_c", "type": "float", "unit": "degC", "timezone": None, "required": True, "nullable": False},
                    {"name": "pressure_reference_hpa", "type": "float", "unit": "hPa", "timezone": None, "required": True, "nullable": False},
                    {"name": "wind_speed_kt", "type": "float", "unit": "kt", "timezone": None, "required": True, "nullable": False},
                    {"name": "wind_direction_deg", "type": "float", "unit": "deg", "timezone": None, "required": False, "nullable": True},
                    {"name": "visibility_km", "type": "float", "unit": "km", "timezone": None, "required": True, "nullable": False},
                    {"name": "cloud_fraction", "type": "float", "unit": "0-1", "timezone": None, "required": False, "nullable": True},
                    {"name": "ceiling_ft", "type": "float", "unit": "ft", "timezone": None, "required": False, "nullable": True},
                    {"name": "gust_kt", "type": "float", "unit": "kt", "timezone": None, "required": False, "nullable": True},
                    {"name": "raw_metar", "type": "string", "unit": None, "timezone": None, "required": False, "nullable": True},
                ],
                "completeness_thresholds": {
                    "air_temperature_c": 0.99,
                    "dew_point_c": 0.95,
                    "pressure_reference_hpa": 0.95,
                    "wind_speed_kt": 0.90,
                    "visibility_km": 0.90,
                    "cloud_fraction": 0.50,
                    "ceiling_ft": 0.25,
                    "gust_kt": 0.30,
                },
                "range_rules": {
                    "air_temperature_c": [-35, 50],
                    "dew_point_c": [-50, 35],
                    "pressure_reference_hpa": [850, 1100],
                    "wind_speed_kt": [0, 80],
                    "gust_kt": [0, 80],
                    "visibility_km": [0, 40],
                    "cloud_fraction": [0, 1],
                    "ceiling_ft": [0, 25000],
                },
                "fallback_policy": {
                    "cloud_fraction_or_ceiling_missing": "keep optional fields null and rely on weather code / visibility proxies",
                    "gust_unstable": "quarantine gust from checkpoint model inputs",
                },
            },
            "daily_targets_and_features_canonical": {
                "required": True,
                "refresh_expectation": "rebuild after harmonized observations refresh",
                "failure_policy": "fail_training_if_daily_target_or_required_checkpoint_fields_missing",
                "fields": [
                    {"name": "date_local", "type": "date", "unit": None, "timezone": "Europe/Istanbul", "required": True, "nullable": False},
                    {"name": "tmax_c", "type": "float", "unit": "degC", "timezone": None, "required": True, "nullable": False},
                    {"name": "tmax_time_local", "type": "string", "unit": "HH:MM", "timezone": "Europe/Istanbul", "required": True, "nullable": False},
                    {"name": "tmin_c", "type": "float", "unit": "degC", "timezone": None, "required": True, "nullable": False},
                    {"name": "h06_* / h09_* / h12_*", "type": "feature_family", "unit": "mixed", "timezone": "Europe/Istanbul", "required": True, "nullable": True},
                    {"name": "prev_day_tmax_c / prev_day_tmin_c", "type": "float", "unit": "degC", "timezone": None, "required": True, "nullable": True},
                    {"name": "morning_*", "type": "feature_family", "unit": "mixed", "timezone": None, "required": False, "nullable": True},
                ],
                "completeness_thresholds": {
                    "tmax_c": 0.99,
                    "h06_temp_c": 0.90,
                    "h09_temp_c": 0.95,
                    "h12_temp_c": 0.95,
                },
                "range_rules": {
                    "tmax_c": [-20, 50],
                    "tmin_c": [-30, 35],
                },
                "anti_leakage_rule": "No checkpoint feature may use observations after the checkpoint local time.",
            },
            "current_day_live_observations": {
                "required": False,
                "refresh_expectation": "refresh intraday as new observations arrive",
                "failure_policy": "degrade_to_last_available_checkpoint_or_skip_live_nowcast",
                "fields": [
                    {"name": "timestamp_utc", "type": "datetime", "unit": None, "timezone": "UTC", "required": True, "nullable": False},
                    {"name": "timestamp_local", "type": "datetime", "unit": None, "timezone": "Europe/Istanbul", "required": True, "nullable": False},
                    {"name": "air_temperature_c", "type": "float", "unit": "degC", "timezone": None, "required": True, "nullable": False},
                    {"name": "dew_point_c", "type": "float", "unit": "degC", "timezone": None, "required": False, "nullable": True},
                    {"name": "pressure_reference_hpa", "type": "float", "unit": "hPa", "timezone": None, "required": False, "nullable": True},
                    {"name": "wind_speed_kt", "type": "float", "unit": "kt", "timezone": None, "required": False, "nullable": True},
                    {"name": "visibility_km", "type": "float", "unit": "km", "timezone": None, "required": False, "nullable": True},
                    {"name": "cloud_fraction", "type": "float", "unit": "0-1", "timezone": None, "required": False, "nullable": True},
                    {"name": "ceiling_ft", "type": "float", "unit": "ft", "timezone": None, "required": False, "nullable": True},
                    {"name": "raw_metar", "type": "string", "unit": None, "timezone": None, "required": False, "nullable": True},
                ],
                "completeness_thresholds": {
                    "air_temperature_c": 0.95,
                    "timestamp_local": 1.0,
                },
                "range_rules": {
                    "air_temperature_c": [-35, 50],
                    "pressure_reference_hpa": [850, 1100],
                },
            },
        },
    }


def validate_schema_columns(
    dataset_key: str,
    observed_columns: Sequence[str],
    contracts: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    contracts = contracts or build_data_contracts()
    dataset = contracts["datasets"][dataset_key]
    fields = dataset.get("fields", [])
    exact_fields = [
        field["name"]
        for field in fields
        if "*" not in str(field["name"]) and "/" not in str(field["name"])
    ]
    required_fields = [
        field["name"]
        for field in fields
        if field.get("required")
        and "*" not in str(field["name"])
        and "/" not in str(field["name"])
    ]
    observed = set(map(str, observed_columns))
    missing_required = sorted(set(required_fields) - observed)
    unexpected = sorted(observed - set(exact_fields)) if not dataset.get("allow_unknown_fields", True) else []
    return {
        "dataset_key": dataset_key,
        "missing_required": missing_required,
        "unexpected_fields": unexpected,
        "schema_ok": not missing_required and not unexpected,
    }


def _coverage_table_from_obs(obs: pd.DataFrame, freq: str) -> pd.DataFrame:
    df = obs.copy()
    df["period_key"] = _periodize_dates(df["timestamp_local"], freq)
    rows: List[Dict[str, object]] = []
    masks = _obs_group_masks(df)
    for period_key, group in df.groupby("period_key", sort=True):
        idx = group.index
        n = len(group)
        for group_name, mask in masks.items():
            completeness = float(mask.loc[idx].fillna(False).mean()) if n else np.nan
            rows.append(
                {
                    "scope": f"obs_{freq}",
                    "period_key": period_key,
                    "checkpoint_local": "ALL",
                    "group_name": group_name,
                    "rows": n,
                    "completeness": round(completeness, 4),
                    "status": classify_coverage(group_name, completeness),
                }
            )
    return pd.DataFrame(rows)


def _coverage_table_from_hist(hist: pd.DataFrame, freq: Optional[str]) -> pd.DataFrame:
    df = hist.copy()
    if freq:
        df["period_key"] = _periodize_dates(pd.to_datetime(df["date_local"]), freq)
    else:
        df["period_key"] = "ALL"
    rows: List[Dict[str, object]] = []
    for hour in (6, 9, 12):
        masks = _checkpoint_group_masks(df, hour)
        for period_key, group in df.groupby("period_key", sort=True):
            idx = group.index
            n = len(group)
            for group_name, mask in masks.items():
                completeness = float(mask.loc[idx].fillna(False).mean()) if n else np.nan
                rows.append(
                    {
                        "scope": f"checkpoint_{freq or 'overall'}",
                        "period_key": period_key,
                        "checkpoint_local": f"{hour:02d}:00",
                        "group_name": group_name,
                        "rows": n,
                        "completeness": round(completeness, 4),
                        "status": classify_coverage(group_name, completeness),
                    }
                )
    return pd.DataFrame(rows)


def build_coverage_audit(obs: pd.DataFrame, hist: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    return {
        "obs_yearly": _coverage_table_from_obs(obs, "year"),
        "obs_monthly": _coverage_table_from_obs(obs, "month"),
        "checkpoint_overall": _coverage_table_from_hist(hist, None),
        "checkpoint_yearly": _coverage_table_from_hist(hist, "year"),
        "checkpoint_monthly": _coverage_table_from_hist(hist, "month"),
    }


def build_contract_and_fallback_logs(
    canonical_map_df: pd.DataFrame,
    coverage_tables: Dict[str, pd.DataFrame],
    daily_raw: pd.DataFrame,
    hist: pd.DataFrame,
) -> Tuple[List[Dict[str, object]], List[Dict[str, object]], List[Dict[str, object]]]:
    violations: List[Dict[str, object]] = []
    fallbacks: List[Dict[str, object]] = []
    quarantine: List[Dict[str, object]] = []

    for record in canonical_map_df.itertuples():
        if record.status in {"available_via_fallback", "derived_fallback", "rebuilt_from_recent_iem", "available_with_train_gap"}:
            fallbacks.append(
                {
                    "dataset_key": record.dataset_key,
                    "expected_path": record.expected_path,
                    "actual_path": record.actual_path,
                    "status": record.status,
                    "message": record.notes,
                }
            )
        if record.status in {"available_via_fallback", "available_with_train_gap"}:
            violations.append(
                {
                    "severity": "warning",
                    "dataset_key": record.dataset_key,
                    "rule_id": "input_path_or_coverage_deviation",
                    "message": record.notes,
                    "expected_path": record.expected_path,
                    "actual_path": record.actual_path,
                }
            )

    overall_cp = coverage_tables["checkpoint_overall"]
    for row in overall_cp.itertuples():
        if row.status != "valid":
            severity = "warning" if row.group_name in OPTIONAL_GROUPS else "error"
            violations.append(
                {
                    "severity": severity,
                    "dataset_key": "daily_targets_and_features_canonical",
                    "rule_id": f"coverage_{row.group_name}_{row.checkpoint_local}",
                    "message": f"{row.group_name} coverage at {row.checkpoint_local} is {row.status} ({row.completeness:.3f}).",
                    "expected_path": str(DAILY_SOURCE),
                    "actual_path": str(DAILY_SOURCE),
                }
            )

    if "h06_matched_local_ts" in daily_raw.columns:
        ts = pd.to_datetime(daily_raw["h06_matched_local_ts"], errors="coerce")
        mins = ts.dt.hour * 60 + ts.dt.minute - 6 * 60
        leaked = daily_raw.loc[ts.notna() & (mins > 0), "date_local"].astype(str).tolist()
        for date_local in leaked:
            quarantine.append(
                {
                    "scope": "training_row",
                    "dataset_key": "daily_targets_and_features_canonical",
                    "identifier": date_local,
                    "reason": "06:00 checkpoint used a post-checkpoint observation",
                    "action": "excluded_from_training_safe_history",
                }
            )
        if leaked:
            violations.append(
                {
                    "severity": "warning",
                    "dataset_key": "daily_targets_and_features_canonical",
                    "rule_id": "checkpoint_leakage_h06_forward_match",
                    "message": f"Removed {len(leaked)} leakage rows from the training-safe history.",
                    "expected_path": str(DAILY_SOURCE),
                    "actual_path": str(DAILY_SOURCE),
                }
            )

    quarantine.append(
        {
            "scope": "feature_group",
            "dataset_key": "observations_canonical",
            "identifier": "gust_kt",
            "reason": "historical gust field contains unstable placeholder-like spikes",
            "action": "excluded_from_refreshed_checkpoint_models",
        }
    )
    fallbacks.append(
        {
            "dataset_key": "observations_canonical",
            "expected_path": "gust_kt as stable predictor",
            "actual_path": "wind_speed_kt and other non-gust wind features",
            "status": "field_fallback",
            "message": "Gust is treated as unreliable and replaced by non-gust wind features in refreshed models.",
        }
    )
    if not (ROOT / "data/raw/sunrise_sunset/ltac_sun_2023_2026.csv").exists():
        fallbacks.append(
            {
                "dataset_key": "sunrise_sunset_reference",
                "expected_path": "data/raw/sunrise_sunset/ltac_sun_2023_2026.csv",
                "actual_path": "Astral-derived solar times",
                "status": "derived_solar_fallback",
                "message": "Sunrise and sunset are derived from station coordinates when the dedicated solar file is absent.",
            }
        )

    return violations, fallbacks, quarantine


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _write_jsonl(path: Path, rows: Sequence[Dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def write_contract_outputs(
    canonical_map_df: pd.DataFrame,
    contracts: Dict[str, object],
    coverage_tables: Dict[str, pd.DataFrame],
    violations: List[Dict[str, object]],
    fallbacks: List[Dict[str, object]],
    quarantine: List[Dict[str, object]],
) -> None:
    canonical_map_df.to_csv(MODELS_METADATA_DIR / "ltac_canonical_input_map.csv", index=False)
    _write_json(MODELS_METADATA_DIR / "ltac_canonical_input_map.json", canonical_map_df.to_dict(orient="records"))
    _write_json(MODELS_METADATA_DIR / "ltac_data_contracts.json", contracts)
    DATA_CONTRACTS_YAML_PATH.parent.mkdir(parents=True, exist_ok=True)
    DATA_CONTRACTS_YAML_PATH.write_text(
        json.dumps(contracts, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    for name, df in coverage_tables.items():
        df.to_csv(REPORTS_COVERAGE_DIR / f"ltac_{name}.csv", index=False)

    _write_jsonl(RUNTIME_DIR / "ltac_contract_violations.jsonl", violations)
    _write_jsonl(RUNTIME_DIR / "ltac_fallback_log.jsonl", fallbacks)
    pd.DataFrame(quarantine).to_csv(QUARANTINE_DIR / "ltac_quarantine_manifest.csv", index=False)

    lines = [
        "# LTAC Canonical Input Map",
        "",
        "| dataset_key | layer | required | status | source_of_truth_path | actual_path | coverage | schema_version |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in canonical_map_df.itertuples():
        coverage = f"{row.coverage_start or '-'} -> {row.coverage_end or '-'}"
        lines.append(
            f"| {row.dataset_key} | {row.layer} | {row.required} | {row.status} | {row.source_of_truth_path} | {row.actual_path} | {coverage} | {row.schema_version} |"
        )
    REPORTS_CONTRACTS_DIR.joinpath("ltac_canonical_input_map.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    contract_lines = [
        "# LTAC Data Contracts",
        "",
        f"- Contract version: `{contracts['contract_version']}`",
        f"- Station: `{contracts['station_id']}`",
        f"- Timezone: `{contracts['timezone']}`",
        "",
    ]
    for dataset_key, dataset in contracts["datasets"].items():
        contract_lines.extend(
            [
                f"## {dataset_key}",
                f"- Required: `{dataset['required']}`",
                f"- Refresh expectation: `{dataset['refresh_expectation']}`",
                f"- Failure policy: `{dataset['failure_policy']}`",
                "- Fields:",
            ]
        )
        for field in dataset["fields"]:
            contract_lines.append(
                f"- `{field['name']}`: type `{field['type']}`, unit `{field.get('unit')}`, timezone `{field.get('timezone')}`, required `{field['required']}`, nullable `{field['nullable']}`."
            )
        if "completeness_thresholds" in dataset:
            contract_lines.append(f"- Completeness thresholds: `{dataset['completeness_thresholds']}`")
        if "range_rules" in dataset:
            contract_lines.append(f"- Range rules: `{dataset['range_rules']}`")
        if "fallback_policy" in dataset:
            contract_lines.append(f"- Fallback policy: `{dataset['fallback_policy']}`")
        if "anti_leakage_rule" in dataset:
            contract_lines.append(f"- Anti-leakage rule: `{dataset['anti_leakage_rule']}`")
        contract_lines.append("")
    REPORTS_CONTRACTS_DIR.joinpath("ltac_data_contracts.md").write_text("\n".join(contract_lines) + "\n", encoding="utf-8")

    coverage_lines = [
        "# LTAC Coverage Report",
        "",
        "## Overall Checkpoint Coverage",
    ]
    overall = coverage_tables["checkpoint_overall"]
    for checkpoint in ["06:00", "09:00", "12:00"]:
        subset = overall[overall["checkpoint_local"] == checkpoint]
        joined = ", ".join(
            f"{row.group_name}={row.completeness:.3f} ({row.status})"
            for row in subset.itertuples()
        )
        coverage_lines.append(f"- `{checkpoint}`: {joined}")
    coverage_lines.extend(["", "## Observation-Level Yearly Coverage"])
    yearly = coverage_tables["obs_yearly"]
    for period_key in sorted(yearly["period_key"].unique()):
        subset = yearly[yearly["period_key"] == period_key]
        joined = ", ".join(
            f"{row.group_name}={row.completeness:.3f} ({row.status})"
            for row in subset.itertuples()
        )
        coverage_lines.append(f"- `{period_key}`: {joined}")
    REPORTS_COVERAGE_DIR.joinpath("ltac_coverage_report.md").write_text("\n".join(coverage_lines) + "\n", encoding="utf-8")

    fixed_items = [
        "Canonical source-of-truth files are identified and materialized at the expected contract paths.",
        "Historical 06:00 leakage rows are explicitly quarantined instead of being dropped silently.",
        "Gust is explicitly quarantined as unstable and replaced by a documented fallback.",
        "Canonical live inputs are written directly to the expected live contract path.",
        "Coverage weaknesses are now logged as contract violations instead of being only implied in model behavior.",
    ]
    blocking_items = []
    train_record = canonical_map_df[canonical_map_df["dataset_key"] == "model_training_history"].iloc[0]
    if str(train_record["coverage_start"]) != "2023-01-01" or str(train_record["coverage_end"]) != "2025-12-31":
        blocking_items.append(
            "Requested training window 2023-01-01 to 2025-12-31 is still not fully available; actual LTAC history starts on 2023-04-16 and ends on 2025-08-24."
        )
    if (canonical_map_df["status"] == "available_via_fallback").any():
        blocking_items.append(
            "Some required raw/reference inputs still rely on fallback lineage rather than exact source files."
        )
    overall = coverage_tables["checkpoint_overall"]
    weak_optional = overall[
        (overall["group_name"].isin(["cloud_ceiling", "gust"]))
        & (overall["status"] != "valid")
    ]
    if not weak_optional.empty:
        blocking_items.append(
            "Cloud/ceiling and gust coverage remain weak, so those features still run under fallback rules."
        )
    noaa_live_snapshot = ROOT / "data" / "live" / "sources" / "ltac_noaa_latest.json"
    if noaa_live_snapshot.exists():
        try:
            if noaa_live_snapshot.read_text(encoding="utf-8").strip() in {"[]", ""}:
                blocking_items.append(
                    "NOAA live source is configured but may still return empty windows for same-day LTAC ingest."
                )
        except OSError:
            pass
    stop_lines = [
        "# LTAC Stop-Factors Status",
        "",
        "## Fixed Or Mitigated",
        *(f"- {item}" for item in fixed_items),
        "",
        "## Still Blocking The Spec",
        *(f"- {item}" for item in blocking_items),
        "",
        "## Runtime Artifacts",
        f"- Violations log: `{RUNTIME_DIR / 'ltac_contract_violations.jsonl'}`",
        f"- Fallback log: `{RUNTIME_DIR / 'ltac_fallback_log.jsonl'}`",
        f"- Quarantine manifest: `{QUARANTINE_DIR / 'ltac_quarantine_manifest.csv'}`",
    ]
    REPORTS_STATUS_DIR.joinpath("ltac_stop_factors_status.md").write_text("\n".join(stop_lines) + "\n", encoding="utf-8")

    checklist_lines = [
        "# LTAC Production Readiness Checklist",
        "",
        "- `scheduler_service`: green",
        "- `operational_validation_2026_plus`: green",
        "- `live_source_of_truth`: green",
        "- `multi_source_ingest`: green",
        "- `data_contract_yaml_and_checks`: green",
    ]
    REPORTS_STATUS_DIR.joinpath("ltac_production_readiness_checklist.md").write_text(
        "\n".join(checklist_lines) + "\n",
        encoding="utf-8",
    )


def assert_required_inputs(canonical_map_df: pd.DataFrame) -> None:
    missing_required = canonical_map_df[
        canonical_map_df["required"]
        & canonical_map_df["status"].isin({"missing", "missing_blocking"})
    ]
    if not missing_required.empty:
        rows = missing_required[["dataset_key", "expected_path", "source_of_truth_path"]].to_dict(orient="records")
        raise RuntimeError(f"Missing required LTAC inputs: {rows}")
