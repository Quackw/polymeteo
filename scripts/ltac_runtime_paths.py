#!/usr/bin/env python3
"""
Shared LTAC runtime paths and small file helpers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Optional


ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"
LTAC_DATA_DIR = DATA_DIR / "ltac"
LTAC_CURRENT_DIR = LTAC_DATA_DIR / "current"
PROCESSED_DIR = DATA_DIR / "processed"
LIVE_DIR = DATA_DIR / "live"
LIVE_SOURCES_DIR = LIVE_DIR / "sources"
LIVE_ARCHIVE_DIR = LIVE_DIR / "archive"
RAW_DIR = DATA_DIR / "raw"
INTERIM_DIR = DATA_DIR / "interim"
CONFIG_DIR = ROOT / "config"

MODELS_DIR = ROOT / "models"
CHECKPOINT_MODELS_DIR = MODELS_DIR / "checkpoints"
MODELS_METADATA_DIR = MODELS_DIR / "metadata"

REPORTS_DIR = ROOT / "reports"
REPORTS_OPERATIONAL_DIR = REPORTS_DIR / "operational"
REPORTS_DATA_QUALITY_DIR = REPORTS_DIR / "data_quality"
REPORTS_ANALYSIS_DIR = REPORTS_DIR / "analysis"
REPORTS_CONTRACTS_DIR = REPORTS_DIR / "contracts"
REPORTS_COVERAGE_DIR = REPORTS_DIR / "coverage"
REPORTS_STATUS_DIR = REPORTS_DIR / "status"

OPS_DIR = ROOT / "ops" / "ltac"
OPS_SYSTEMD_DIR = OPS_DIR / "systemd"

RUNTIME_DIR = ROOT / "runtime"
QUARANTINE_DIR = DATA_DIR / "quarantine"
TODAY_QUARANTINE_DIR = QUARANTINE_DIR / "ltac_today_staging"

LIVE_CANONICAL_PATH = LIVE_DIR / "current_day_observations.csv"
LIVE_CANONICAL_META_PATH = LIVE_DIR / "current_day_observations.meta.json"
LIVE_TODAY_VIEW_PATH = LIVE_DIR / "current_day_observations_today.csv"
LIVE_FEATURES_PATH = LIVE_DIR / "current_day_features.csv"
LIVE_CANONICAL_RESULT_PATH = LIVE_DIR / "ltac_published_result.json"
LIVE_FORECAST_INPUT_PATH = LIVE_DIR / "latest_forecast_input.json"
LIVE_INGEST_STATUS_PATH = LIVE_DIR / "ltac_ingest_status.json"
LIVE_DNS_CACHE_PATH = LIVE_DIR / "ltac_dns_cache.json"

LIVE_IEM_SNAPSHOT_PATH = LIVE_SOURCES_DIR / "ltac_iem_latest.csv"
LIVE_NOAA_SNAPSHOT_PATH = LIVE_SOURCES_DIR / "ltac_noaa_latest.json"
LIVE_METAR_API_SNAPSHOT_PATH = LIVE_SOURCES_DIR / "ltac_metar_api_latest.json"
LIVE_MADIS_SNAPSHOT_PATH = LIVE_SOURCES_DIR / "ltac_madis_latest.json"

LIVE_ARCHIVE_LOG_PATH = LIVE_ARCHIVE_DIR / "ltac_live_observation_log.csv"
LIVE_ARCHIVE_MANIFEST_PATH = LIVE_ARCHIVE_DIR / "ltac_live_archive_manifest.json"

OPERATIONAL_ACTUALS_PATH = PROCESSED_DIR / "ltac_operational_actuals.csv"

INGEST_LOG_PATH = RUNTIME_DIR / "ltac_live_ingest_log.jsonl"
MONITOR_LOG_PATH = RUNTIME_DIR / "ltac_live_monitor_log.jsonl"
OPERATIONAL_ALERT_LOG_PATH = RUNTIME_DIR / "ltac_operational_alerts.jsonl"
QUALITY_ALERT_LOG_PATH = RUNTIME_DIR / "ltac_quality_alerts.jsonl"
CONTRACT_VIOLATION_LOG_PATH = RUNTIME_DIR / "ltac_contract_violations.jsonl"
FALLBACK_LOG_PATH = RUNTIME_DIR / "ltac_fallback_log.jsonl"
TODAY_VALIDATION_LOG_PATH = RUNTIME_DIR / "ltac_today_validation_log.jsonl"
DNS_PREFLIGHT_LOG_PATH = RUNTIME_DIR / "ltac_dns_preflight_log.jsonl"
INFERENCE_AUDIT_LOG_PATH = RUNTIME_DIR / "ltac_inference_audit_log.jsonl"
TODAY_QUARANTINE_MANIFEST_PATH = QUARANTINE_DIR / "ltac_today_quarantine_manifest.csv"

LATEST_FORECAST_PATH = REPORTS_OPERATIONAL_DIR / "latest_forecast.md"
FORECAST_LOG_PATH = REPORTS_OPERATIONAL_DIR / "daily_forecast_log.csv"
ROLLING_LOG_PATH = REPORTS_OPERATIONAL_DIR / "rolling_update_log.csv"
PUBLISH_HISTORY_PATH = REPORTS_OPERATIONAL_DIR / "ltac_publish_history.csv"
WEEKLY_ACCURACY_PATH = REPORTS_OPERATIONAL_DIR / "weekly_accuracy.md"
VALIDATION_LOG_PATH = REPORTS_OPERATIONAL_DIR / "ltac_forecast_validation_log.csv"
VALIDATION_CLOSEOUT_PATH = REPORTS_OPERATIONAL_DIR / "ltac_closeout_validation.md"
DAILY_REVIEW_DRAFT_PATH = REPORTS_OPERATIONAL_DIR / "ltac_daily_review_auto.md"
WEEKLY_REVIEW_DRAFT_PATH = REPORTS_OPERATIONAL_DIR / "ltac_weekly_review_auto.md"
ACTUALS_CLOSEOUT_PATH = REPORTS_OPERATIONAL_DIR / "ltac_actuals_closeout.md"
INGEST_HEALTH_PATH = REPORTS_OPERATIONAL_DIR / "ltac_ingest_health.md"
SERVICE_HEALTH_PATH = REPORTS_OPERATIONAL_DIR / "ltac_service_health.md"
SERVICE_STATUS_PATH = REPORTS_OPERATIONAL_DIR / "ltac_cycle_status.md"
OPERATIONAL_VERIFICATION_PATH = REPORTS_OPERATIONAL_DIR / "ltac_operational_verification.md"

DATA_CONTRACTS_YAML_PATH = CONFIG_DIR / "ltac_data_contracts.yaml"
DNS_RESOLVER_CONFIG_PATH = CONFIG_DIR / "ltac_dns_resolver.json"
READINESS_CHECKLIST_PATH = REPORTS_STATUS_DIR / "ltac_production_readiness_checklist.md"


def ensure_runtime_dirs() -> None:
    for path in [
        PROCESSED_DIR,
        LIVE_DIR,
        LIVE_SOURCES_DIR,
        LIVE_ARCHIVE_DIR,
        RAW_DIR,
        INTERIM_DIR,
        CONFIG_DIR,
        CHECKPOINT_MODELS_DIR,
        MODELS_METADATA_DIR,
        REPORTS_OPERATIONAL_DIR,
        REPORTS_DATA_QUALITY_DIR,
        REPORTS_ANALYSIS_DIR,
        REPORTS_CONTRACTS_DIR,
        REPORTS_COVERAGE_DIR,
        REPORTS_STATUS_DIR,
        OPS_SYSTEMD_DIR,
        RUNTIME_DIR,
        QUARANTINE_DIR,
        TODAY_QUARANTINE_DIR,
    ]:
        path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _latest_existing_file(candidates: Iterable[Path]) -> Optional[Path]:
    existing = [path for path in candidates if path.exists() and path.is_file()]
    if not existing:
        return None
    return max(existing, key=lambda path: (path.stat().st_mtime, path.name))


def resolve_latest_ltac_recent_iem_path() -> Optional[Path]:
    """Return the freshest LTAC recent-IEM style snapshot available locally."""
    candidates = [LIVE_IEM_SNAPSHOT_PATH]
    if LTAC_CURRENT_DIR.exists():
        candidates.extend(sorted(LTAC_CURRENT_DIR.glob("ltac_iem_recent_*.csv")))
    return _latest_existing_file(candidates)
