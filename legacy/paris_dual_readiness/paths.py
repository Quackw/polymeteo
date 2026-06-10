"""Path and window constants for Paris dual-readiness reports."""

from __future__ import annotations

from pathlib import Path


RAW_TMAX_EVENTS_DIR = Path("data/night_markets/paris/raw/tmax_events")
FORECAST_RAW_PATH = Path("data/night_markets/paris/raw/open_meteo_previous_runs_lfpb_day1_2026-01-24_2026-04-26.json")

PARIS_LFPB_HOURLY_ARCHIVE_FULL_PATH = Path("reports/analysis/paris_lfpb_hourly_archive_full.csv")
PARIS_LFPB_ARCHIVE_BUILD_NOTES_PATH = Path("reports/analysis/paris_lfpb_archive_build_notes.md")
PARIS_LFPB_ARCHIVE_QUALITY_PATH = Path("reports/analysis/paris_lfpb_archive_quality.md")
PARIS_LFPG_HOURLY_ARCHIVE_PATH = Path("reports/analysis/paris_lfpg_hourly_archive.csv")
PARIS_STATION_DELTA_PATH = Path("reports/analysis/paris_station_delta_lfpg_vs_lfpb.md")

PARIS_TMAX_DAILY_SERIES_PATH = Path("reports/analysis/paris_tmax_daily_series.csv")
PARIS_TMAX_SETTLEMENT_VERIFICATION_PATH = Path("reports/analysis/paris_tmax_settlement_verification.csv")
PARIS_TMAX_SETTLEMENT_CONTRACT_PATH = Path("reports/analysis/paris_tmax_settlement_contract.md")
PARIS_TMAX_SETTLEMENT_ROUTER_PATH = Path("reports/analysis/paris_tmax_settlement_router.csv")
PARIS_TMAX_SETTLEMENT_ROUTER_SPEC_PATH = Path("reports/analysis/paris_tmax_settlement_router.md")
PARIS_TMAX_SOURCE_ALIGNED_DAILY_SERIES_PATH = Path("reports/analysis/paris_tmax_source_aligned_daily_series.csv")
PARIS_TMAX_DAY_REGIME_CLASSIFICATION_PATH = Path("reports/analysis/paris_tmax_day_regime_classification.csv")
PARIS_TMAX_REGIME_STATS_PATH = Path("reports/analysis/paris_tmax_regime_stats.md")
PARIS_TMAX_SEASONAL_STATS_PATH = Path("reports/analysis/paris_tmax_seasonal_stats.md")

PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")
PARIS_TMIN_ARCHIVE_EXTENDED_PATH = Path("reports/analysis/paris_tmin_archive_extended.csv")
PARIS_TMIN_NIGHT_TYPE_MONTHLY_STATS_PATH = Path("reports/analysis/paris_tmin_night_type_monthly_stats.csv")
PARIS_TMIN_RCP_SEASONAL_STATS_PATH = Path("reports/analysis/paris_tmin_rcp_seasonal_stats.md")
PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH = Path("reports/analysis/paris_tmin_model_calibration_matrix.csv")
PARIS_TMIN_MODEL_CALIBRATION_EXTENDED_PATH = Path("reports/analysis/paris_tmin_model_calibration_extended.md")

PARIS_TMAX_MODEL_CALIBRATION_PATH = Path("reports/analysis/paris_tmax_model_calibration.csv")
PARIS_TMAX_MODEL_CALIBRATION_SUMMARY_PATH = Path("reports/analysis/paris_tmax_model_calibration_summary.md")
PARIS_TMAX_SOURCE_AWARE_MODEL_CALIBRATION_PATH = Path("reports/analysis/paris_tmax_source_aware_model_calibration.csv")
PARIS_TMAX_SOURCE_AWARE_MODEL_CALIBRATION_SUMMARY_PATH = Path("reports/analysis/paris_tmax_source_aware_model_calibration.md")
PARIS_MODEL_CALIBRATION_COMPARISON_PATH = Path("reports/analysis/paris_model_calibration_comparison.md")

PARIS_TMIN_BUCKET_ANALYSIS_PATH = Path("reports/analysis/paris_tmin_bucket_analysis.md")
PARIS_TMAX_BUCKET_MAPPING_PATH = Path("reports/analysis/paris_tmax_bucket_mapping.md")
PARIS_DUAL_READINESS_PASSPORT_PATH = Path("reports/analysis/paris_dual_readiness_passport.md")
PARIS_DUAL_READINESS_MATRIX_PATH = Path("reports/analysis/paris_dual_readiness_matrix.csv")

DAY_START_HOUR_UTC = 6
DAY_END_HOUR_UTC = 20
EXPECTED_DAY_OBS_COUNT_30MIN = 29
MIN_TMAX_OBS_IN_WINDOW = 8

MODEL_FIELDS = {
    "gfs": "temperature_2m_previous_day1_gfs_seamless",
    "ecmwf": "temperature_2m_previous_day1_ecmwf_ifs025",
}
