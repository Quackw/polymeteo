"""Path and bucket constants for the Paris Tmin market shadow archive."""

from __future__ import annotations

from pathlib import Path


RAW_DIR = Path("data/night_markets/paris/raw")
MARKET_STATION = "LFPB"
SUPPORT_STATION = "LFPG"
LFPB_RAW_PATH = RAW_DIR / "lfpb_iem_asos_2023-01-01_2026-04-25.csv"
LFPG_RAW_PATH = RAW_DIR / "lfpg_iem_asos_2023-01-01_2026-04-25.csv"
LFPB_LIVE_PATH = RAW_DIR / "lfpb_iem_asos_2026-04-25_2026-04-26_live.csv"
LFPG_LIVE_PATH = RAW_DIR / "lfpg_iem_asos_2026-04-25_2026-04-26_live.csv"
POLYMARKET_EVENT_PATH = RAW_DIR / "polymarket_paris_tmin_2026-04-26_event.json"

MARKET_NIGHT_START_HOUR_UTC = 22
MARKET_NIGHT_END_HOUR_UTC = 6
EXPECTED_NIGHT_OBS_COUNT_30MIN = 17

PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")
PARIS_TMIN_ARCHIVE_NOTES_PATH = Path("reports/analysis/paris_tmin_archive_notes.md")
PARIS_TMIN_ARCHIVE_QUALITY_PATH = Path("reports/analysis/paris_tmin_archive_quality.md")
PARIS_NIGHT_TYPE_CLASSIFICATION_PATH = Path("reports/analysis/paris_night_type_classification.csv")
PARIS_NIGHT_TYPE_STATS_PATH = Path("reports/analysis/paris_night_type_stats.md")
PARIS_RADIATION_COOLING_STATS_PATH = Path("reports/analysis/paris_radiation_cooling_stats.csv")
PARIS_UHI_DELTA_NOTES_PATH = Path("reports/analysis/paris_uhi_delta_notes.md")
PARIS_TMIN_MODEL_CALIBRATION_PATH = Path("reports/analysis/paris_tmin_model_calibration.csv")
PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH = Path("reports/analysis/paris_tmin_model_calibration_summary.md")
PARIS_TMIN_SEASONAL_CALIBRATION_PATH = Path("reports/analysis/paris_tmin_seasonal_calibration.md")
PARIS_TMIN_SETTLEMENT_CONTRACT_PATH = Path("reports/analysis/paris_tmin_settlement_contract.md")
PARIS_TMIN_MARKET_BIAS_ANALYSIS_PATH = Path("reports/analysis/paris_tmin_market_bias_analysis.md")
PARIS_TMIN_MARKET_HISTORY_PATH = Path("reports/analysis/paris_tmin_market_history.csv")
PARIS_TMIN_CURRENT_MARKET_EDGE_PATH = Path("reports/analysis/paris_tmin_current_market_edge.md")
PARIS_TMIN_TRADING_RULES_PATH = Path("reports/analysis/paris_tmin_trading_rules_v1.md")
PARIS_TMIN_MONITORING_LOOP_PATH = Path("reports/analysis/paris_tmin_monitoring_loop.md")
PARIS_TMIN_NIGHTLY_LOG_PATH = Path("reports/analysis/paris_tmin_nightly_log.csv")
PARIS_TMIN_CLOSEOUT_LOG_PATH = Path("reports/analysis/paris_tmin_closeout_log.csv")
PARIS_NIGHT_CARD_TEMPLATE_PATH = Path("reports/cards/paris_night_card_template.md")
PARIS_NIGHT_CARD_CURRENT_PATH = Path("reports/cards/paris_night_card_26apr2026.md")
PARIS_TMIN_OPERATIONAL_VERDICT_PATH = Path("reports/analysis/paris_tmin_operational_verdict.md")

TMIN_BUCKETS = ["≤2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "≥12"]
