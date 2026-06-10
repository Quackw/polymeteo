"""Path contracts and file helpers for LTAC expected-output publishing."""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, List, Tuple

from scripts.ltac_runtime_paths import (
    CHECKPOINT_MODELS_DIR,
    LIVE_DIR,
    MODELS_METADATA_DIR,
    PROCESSED_DIR,
    REPORTS_ANALYSIS_DIR,
    REPORTS_DATA_QUALITY_DIR,
    REPORTS_OPERATIONAL_DIR,
    ROOT,
    ensure_runtime_dirs,
)


OBS_SOURCE = ROOT / "data" / "ltac" / "processed" / "ltac_observations_clean.csv"
DAILY_SOURCE = ROOT / "data" / "ltac" / "analysis" / "ltac_daily_operational_features.csv"
QUALITY_SOURCE = ROOT / "data" / "ltac" / "analysis" / "ltac_data_quality_table.csv"
CONSISTENCY_SOURCE = ROOT / "data" / "ltac" / "analysis" / "ltac_source_consistency.csv"

RAW_EXPECTED = [
    "data/raw/noaa_isd/ltac_2023.csv",
    "data/raw/noaa_isd/ltac_2024.csv",
    "data/raw/noaa_isd/ltac_2025.csv",
    "data/raw/iem_metar/ltac_iem_2023.csv",
    "data/raw/iem_metar/ltac_iem_2024.csv",
    "data/raw/iem_metar/ltac_iem_2025.csv",
    "data/raw/sunrise_sunset/ltac_sun_2023_2026.csv",
    "data/raw/metadata/ltac_station_metadata.json",
]
INTERIM_EXPECTED = [
    "data/interim/ltac_observations_merged.csv",
    "data/interim/ltac_observations_qc.csv",
    "data/interim/ltac_observations_localtime.csv",
    "data/interim/ltac_observations_enriched.csv",
]
LIVE_EXPECTED = [
    "data/live/current_day_observations.csv",
    "data/live/current_day_features.csv",
    "data/live/latest_forecast_input.json",
]


def ensure_publish_dirs(*, ensure_contract_dirs: Callable[[], None]) -> None:
    ensure_runtime_dirs()
    for path in [
        PROCESSED_DIR,
        LIVE_DIR,
        CHECKPOINT_MODELS_DIR,
        MODELS_METADATA_DIR,
        REPORTS_DATA_QUALITY_DIR,
        REPORTS_ANALYSIS_DIR,
        REPORTS_OPERATIONAL_DIR,
    ]:
        path.mkdir(parents=True, exist_ok=True)
    ensure_contract_dirs()


def path_status(rel_paths: Iterable[str], *, root: Path = ROOT) -> Tuple[List[str], List[str]]:
    present: List[str] = []
    missing: List[str] = []
    for rel in rel_paths:
        if (root / rel).exists():
            present.append(rel)
        else:
            missing.append(rel)
    return present, missing


def direct_today_result_path(local_dt: datetime) -> Path:
    return ROOT / "data" / "ltac" / "current" / f"ltac_today_nowcast_{local_dt.date().isoformat()}.json"


def checkpoint_artifact_path(hour_local: int) -> Path:
    return CHECKPOINT_MODELS_DIR / f"ltac_model_{hour_local:02d}.pkl"


def file_sha256(path: Path | None) -> str | None:
    if path is None or not path.exists() or not path.is_file():
        return None
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        return None
