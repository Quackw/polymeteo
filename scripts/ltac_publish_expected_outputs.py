#!/usr/bin/env python3
"""
Publish the LTAC Tmax project outputs into the expected project layout.

This script reuses the existing LTAC historical pipeline, exports the
requested processed datasets, serializes the best checkpoint models, and
produces operational artifacts for the latest available local day.
"""

from __future__ import annotations

import json
import hashlib
import pickle
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ltac_canonical_surface import build_canonical_ltac_surface
from scripts.ltac_today_nowcast import (
    FORECAST_HOURS,
    LOCAL_TZ,
    ModelInferenceError,
    TARGET,
    TARGET_NAME,
    TRAINING_TARGET_COLUMN,
    feature_sets as checkpoint_feature_sets_12,
    forecast_for_datetime,
    hour_result_output_contract,
    load_history,
    model_factory,
    now_local_dt,
    recent_iem_to_obs,
    summarize_live_obs_status,
    top_features,
    walkforward_summary,
)
from scripts.ltac_postnoon_rolling import (
    OperationalForecast,
    augment_history_with_14,
    build_intraday_rolling_dataset,
    evaluate_hour_14,
    evaluate_intraday_rolling,
    feature_set_14,
    learned_feature_ranking,
    load_observation_history,
)
from scripts.ltac_contract_layer import (
    assert_required_inputs,
    build_canonical_input_map,
    build_contract_and_fallback_logs,
    build_coverage_audit,
    build_data_contracts,
    ensure_dirs as ensure_contract_dirs,
    write_contract_outputs,
)
from scripts.ltac_materialize_contract_inputs import materialize_expected_contract_inputs
from scripts.ltac_runtime_paths import (
    LIVE_FEATURES_PATH,
    LIVE_CANONICAL_RESULT_PATH,
    LIVE_FORECAST_INPUT_PATH,
    LIVE_INGEST_STATUS_PATH,
    LIVE_TODAY_VIEW_PATH,
    LATEST_FORECAST_PATH,
    PUBLISH_HISTORY_PATH,
    REPORTS_ANALYSIS_DIR,
    REPORTS_DATA_QUALITY_DIR,
    REPORTS_OPERATIONAL_DIR,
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

PROCESSED_DIR = ROOT / "data" / "processed"
LIVE_DIR = ROOT / "data" / "live"
MODELS_DIR = ROOT / "models"
CHECKPOINT_MODELS_DIR = MODELS_DIR / "checkpoints"
MODELS_METADATA_DIR = MODELS_DIR / "metadata"
CHECKPOINT_HOURS = tuple(list(FORECAST_HOURS) + [14])


def ensure_dirs() -> None:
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


def load_core_frames() -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    obs = pd.read_csv(OBS_SOURCE)
    daily = pd.read_csv(DAILY_SOURCE)
    quality = pd.read_csv(QUALITY_SOURCE)
    consistency = pd.read_csv(CONSISTENCY_SOURCE)
    return obs, daily, quality, consistency


def path_status(rel_paths: List[str]) -> Tuple[List[str], List[str]]:
    present: List[str] = []
    missing: List[str] = []
    for rel in rel_paths:
        if (ROOT / rel).exists():
            present.append(rel)
        else:
            missing.append(rel)
    return present, missing


def best_models_table(summary_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for hour in CHECKPOINT_HOURS:
        subset = summary_df[summary_df["forecast_hour_local"] == hour].copy()
        if subset.empty:
            continue
        rows.append(subset.iloc[0].to_dict())
    return pd.DataFrame(rows)


def full_feature_list(hist: pd.DataFrame, hour: int) -> List[str]:
    if hour == 14:
        feature_candidates = feature_set_14(hist)
    else:
        feature_candidates = checkpoint_feature_sets_12()[hour]
    return [
        col
        for col in feature_candidates
        if col in hist.columns and hist[col].notna().any()
    ]


def serialize_best_models(
    hist: pd.DataFrame,
    summary_df: pd.DataFrame,
    residuals: Dict[object, np.ndarray],
) -> Dict[str, Dict[str, object]]:
    metadata: Dict[str, Dict[str, object]] = {}
    for hour in CHECKPOINT_HOURS:
        subset = summary_df[summary_df["forecast_hour_local"] == hour].copy().reset_index(drop=True)
        best = subset.iloc[0]
        model_name = str(best["model"])
        checkpoint_key = f"{hour:02d}"
        horizon = hist[hist[f"h{hour:02d}_temp_c"].notna()].copy().reset_index(drop=True)
        features = full_feature_list(hist, hour)
        residual_key = (hour, model_name) if (hour, model_name) in residuals else model_name
        residual_arr = residuals[residual_key]
        artifact: Dict[str, object] = {
            "station_id": "LTAC",
            "timezone": "Europe/Istanbul",
            "checkpoint_local": f"{hour:02d}:00",
            "target": "daily_tmax",
            "model_name": model_name,
            "features": features,
            "train_start": str(horizon["date_local"].min()),
            "train_end": str(horizon["date_local"].max()),
            "training_rows": int(len(horizon)),
            "metrics": {
                "mae_c": float(best["mae_c"]),
                "rmse_c": float(best["rmse_c"]),
                "bias_c": float(best["bias_c"]),
                "medae_c": float(best["medae_c"]),
            },
            "interval_residual_quantiles": {
                "q10": float(np.quantile(residual_arr, 0.10)),
                "q90": float(np.quantile(residual_arr, 0.90)),
            },
        }

        if model_name == "persistence_prev_day":
            artifact["artifact_type"] = "baseline_persistence"
            artifact["prediction_rule"] = "predict previous-day Tmax"
            artifact["fallback_global_median"] = float(horizon[TARGET].median())
        elif model_name == "monthly_climatology":
            artifact["artifact_type"] = "baseline_monthly_climatology"
            artifact["prediction_rule"] = "predict monthly median Tmax"
            artifact["monthly_medians"] = {
                str(k): float(v) for k, v in horizon.groupby("month")[TARGET].median().items()
            }
        elif model_name.startswith("hour_anchor_"):
            anchor_col = f"h{hour:02d}_temp_c"
            residual_by_month = (horizon[TARGET] - horizon[anchor_col]).groupby(horizon["month"]).median()
            artifact["artifact_type"] = "baseline_hour_anchor"
            artifact["anchor_col"] = anchor_col
            artifact["residual_by_month"] = {str(k): float(v) for k, v in residual_by_month.items()}
            artifact["residual_global"] = float((horizon[TARGET] - horizon[anchor_col]).median())
        else:
            numeric_cols = [col for col in features if pd.api.types.is_numeric_dtype(horizon[col])]
            categorical_cols = [col for col in features if col not in numeric_cols]
            pipeline = model_factory(numeric_cols, categorical_cols)[model_name]
            pipeline.fit(horizon[features], horizon[TARGET].to_numpy())
            artifact["artifact_type"] = "sklearn_pipeline"
            artifact["pipeline"] = pipeline
            artifact["numeric_features"] = numeric_cols
            artifact["categorical_features"] = categorical_cols

        out_path = CHECKPOINT_MODELS_DIR / f"ltac_model_{checkpoint_key}.pkl"
        with out_path.open("wb") as fh:
            pickle.dump(artifact, fh)

        metadata[checkpoint_key] = {
            "model_name": model_name,
            "path": str(out_path),
            "features": features,
            "train_start": artifact["train_start"],
            "train_end": artifact["train_end"],
            "training_rows": artifact["training_rows"],
        }
    return metadata


def build_daily_targets(daily: pd.DataFrame) -> pd.DataFrame:
    daily = daily.copy()
    daily["valid_tmax_day"] = (
        daily["valid_tmax_day"].astype(str).str.lower().map({"true": True, "false": False}).fillna(False)
    )
    target_cols = [
        "date_local",
        "tmax_c",
        "tmax_time_local",
        "tmin_c",
        "tmin_time_local",
        "sunrise_local",
        "sunset_local",
        "daylength_hours",
        "obs_count",
        "obs_count_morning",
        "obs_count_afternoon",
        "valid_tmax_day",
        "has_afternoon_observation",
    ]
    out = daily.loc[daily["valid_tmax_day"], target_cols].copy()
    out = out.rename(columns={"tmax_c": "daily_tmax", "tmin_c": "daily_tmin"})
    return out


def build_intraday_feature_table(hist: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for hour in CHECKPOINT_HOURS:
        cols = ["date_local", "tmax_c", "tmin_c"] + full_feature_list(hist, hour)
        frame = hist[cols].copy()
        frame.insert(1, "checkpoint_local", f"{hour:02d}:00")
        frames.append(frame)
    return pd.concat(frames, ignore_index=True, sort=False)


def latest_available_local_datetime(recent_obs: pd.DataFrame) -> datetime:
    today_date = recent_obs["timestamp_local"].dt.date.max()
    today = recent_obs[recent_obs["timestamp_local"].dt.date == today_date].copy()
    return pd.Timestamp(today["timestamp_local"].max()).to_pydatetime()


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


def write_ltac_published_surface(
    payload: Dict[str, object],
    *,
    published_at: datetime,
    source_payload_kind: str,
) -> Dict[str, object]:
    canonical_surface = build_canonical_ltac_surface(
        payload,
        published_at=published_at,
        source_payload_kind=source_payload_kind,
        canonical_path=LIVE_CANONICAL_RESULT_PATH,
        legacy_payload_path=LIVE_FORECAST_INPUT_PATH,
        report_path=LATEST_FORECAST_PATH,
        direct_today_result_path=direct_today_result_path(published_at),
        live_today_view_path=LIVE_TODAY_VIEW_PATH,
        live_features_path=LIVE_FEATURES_PATH,
    )
    LIVE_CANONICAL_RESULT_PATH.write_text(
        json.dumps(canonical_surface, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    legacy_payload = dict(payload)
    legacy_payload["legacy_surface"] = True
    legacy_payload["canonical_surface_path"] = str(LIVE_CANONICAL_RESULT_PATH)
    legacy_payload["canonical_surface_name"] = canonical_surface.get("surface_name")
    legacy_payload["canonical_surface_version"] = canonical_surface.get("surface_version")
    LIVE_FORECAST_INPUT_PATH.write_text(
        json.dumps(legacy_payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return canonical_surface


def append_publish_history(canonical_surface: Dict[str, object]) -> None:
    support = canonical_surface.get("supporting_artifacts", {}) if isinstance(canonical_surface.get("supporting_artifacts"), dict) else {}
    source_freshness = canonical_surface.get("source_freshness", {}) if isinstance(canonical_surface.get("source_freshness"), dict) else {}
    model_identity = canonical_surface.get("model_identity", {}) if isinstance(canonical_surface.get("model_identity"), dict) else {}
    live_context = canonical_surface.get("live_context", {}) if isinstance(canonical_surface.get("live_context"), dict) else {}
    row = pd.DataFrame(
        [
            {
                "forecast_date_local": canonical_surface.get("forecast_date"),
                "generated_at": canonical_surface.get("generated_at"),
                "published_at": canonical_surface.get("published_at"),
                "station_id": canonical_surface.get("station_id"),
                "status": canonical_surface.get("status"),
                "canonical_state": canonical_surface.get("canonical_state"),
                "publish_status": canonical_surface.get("publish_status"),
                "publish_eligible": canonical_surface.get("publish_eligible"),
                "source_payload_kind": support.get("source_payload_kind"),
                "live_data_status": source_freshness.get("live_data_status") or canonical_surface.get("live_data_status"),
                "fetch_failure_kind": source_freshness.get("fetch_failure_kind") or canonical_surface.get("fetch_failure_kind"),
                "validation_reasons": "|".join(source_freshness.get("validation_reasons", []) or canonical_surface.get("validation_reasons", [])),
                "inference_status": canonical_surface.get("inference_status"),
                "inference_path": canonical_surface.get("inference_path"),
                "publish_block_reason": canonical_surface.get("publish_block_reason"),
                "error_reason": canonical_surface.get("error_reason"),
                "current_temperature_nowcast": canonical_surface.get("current_temperature_nowcast"),
                "predicted_daily_temperature": canonical_surface.get("predicted_daily_temperature"),
                "daily_target_name": canonical_surface.get("daily_target_name") or canonical_surface.get("target_name"),
                "model_name": model_identity.get("model_name") or canonical_surface.get("model_name"),
                "model_version": model_identity.get("model_version") or canonical_surface.get("model_version"),
                "model_artifact_path": model_identity.get("artifact_path") or canonical_surface.get("model_artifact_path"),
                "artifact_hash": model_identity.get("artifact_hash") or canonical_surface.get("artifact_hash"),
                "fallback_used": model_identity.get("fallback_used") if "fallback_used" in model_identity else canonical_surface.get("fallback_used"),
                "checkpoint_local": canonical_surface.get("checkpoint_local"),
                "forecast_mode": canonical_surface.get("forecast_mode"),
                "latest_obs_local": source_freshness.get("latest_obs_local") or live_context.get("latest_obs_local") or canonical_surface.get("latest_obs_local"),
                "today_rows": source_freshness.get("today_rows"),
                "canonical_surface_path": support.get("canonical_surface_path"),
            }
        ]
    )
    if PUBLISH_HISTORY_PATH.exists():
        existing = pd.read_csv(PUBLISH_HISTORY_PATH)
        combined = pd.concat([existing, row], ignore_index=True, sort=False)
    else:
        combined = row
    combined = combined.drop_duplicates(
        subset=["published_at", "source_payload_kind", "status", "publish_status"],
        keep="last",
    ).sort_values(["forecast_date_local", "published_at"], na_position="last")
    combined.to_csv(PUBLISH_HISTORY_PATH, index=False)


def clear_stale_today_outputs() -> None:
    for path in [LIVE_TODAY_VIEW_PATH, LIVE_FEATURES_PATH]:
        if path.exists():
            path.unlink()


def clear_today_forecast_outputs() -> None:
    for path in [LIVE_FEATURES_PATH]:
        if path.exists():
            path.unlink()


def publish_temperature_output_contract(result, prediction_timestamp: datetime) -> Dict[str, object]:
    if isinstance(result, OperationalForecast):
        return {
            "forecast_product": "daily_temperature_forecast",
            "current_temperature_nowcast": result.live_context.get("latest_obs_temp_c"),
            "predicted_daily_temperature": round(float(result.final_forecast_c), 1),
            "predicted_daily_max_temperature": round(float(result.final_forecast_c), 1),
            "predicted_temperature": round(float(result.final_forecast_c), 1),
            "target_name": TARGET_NAME,
            "daily_target_name": TARGET_NAME,
            "training_target_column": TRAINING_TARGET_COLUMN,
            "forecast_date": prediction_timestamp.date().isoformat(),
            "prediction_timestamp": prediction_timestamp.isoformat(),
            "status": "success",
            "fallback_used": False,
            "model_name": result.checkpoint_model,
            "model_version": None,
            "model_artifact": None,
            "artifact_path": None,
            "artifact_hash": None,
            "input_observation_cutoff": (
                result.rolling_row.iloc[0]["current_obs_local"].isoformat()
                if result.rolling_row is not None and pd.notna(result.rolling_row.iloc[0].get("current_obs_local"))
                else result.live_context.get("input_observation_cutoff_local")
            ),
            "confidence": result.confidence,
            "uncertainty_interval_c": [result.interval_low_c, result.interval_high_c],
        }
    return hour_result_output_contract(result, prediction_timestamp)


def merge_today_status_with_ingest(today_status: Dict[str, object]) -> Dict[str, object]:
    enriched = dict(today_status)
    if not LIVE_INGEST_STATUS_PATH.exists():
        return enriched
    try:
        ingest_payload = json.loads(LIVE_INGEST_STATUS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return enriched
    if ingest_payload.get("today_data_status") != today_status.get("status"):
        return enriched
    if not enriched.get("reasons"):
        enriched["reasons"] = ingest_payload.get("today_validation_reasons", [])
    if "validation_checks" not in enriched or not enriched.get("validation_checks"):
        enriched["validation_checks"] = ingest_payload.get("today_validation_checks", {})
    if "quarantine_staging_path" not in enriched or not enriched.get("quarantine_staging_path"):
        enriched["quarantine_staging_path"] = ingest_payload.get("today_quarantine_staging_path")
    if "quarantine_mode" not in enriched:
        enriched["quarantine_mode"] = ingest_payload.get("quarantine_mode", False)
    if "fetch_failure_kind" not in enriched:
        enriched["fetch_failure_kind"] = ingest_payload.get("fetch_failure_kind")
    return enriched


def write_live_status_only(today_status: Dict[str, object], as_of_local: datetime) -> None:
    today_status = merge_today_status_with_ingest(today_status)
    clear_stale_today_outputs()
    publish_block_reason = f"live_data_status:{today_status['status']}"
    payload = {
        "station_id": "LTAC",
        "local_date": str(as_of_local.date()),
        "as_of_local": as_of_local.isoformat(),
        "live_data_status": today_status["status"],
        "publish_status": "blocked",
        "publish_block_reason": publish_block_reason,
        "forecast_product": "daily_temperature_forecast",
        "target_name": TARGET_NAME,
        "daily_target_name": TARGET_NAME,
        "training_target_column": TRAINING_TARGET_COLUMN,
        "forecast_date": str(as_of_local.date()),
        "current_temperature_nowcast": (
            None if today_status.get("latest_obs_local") is None else None
        ),
        "latest_obs_local": today_status.get("latest_obs_local"),
        "latest_obs_date_local": today_status.get("latest_obs_date_local"),
        "today_rows": today_status.get("today_rows"),
        "validation_reasons": today_status.get("reasons", []),
        "validation_checks": today_status.get("validation_checks", {}),
        "quarantine_mode": today_status.get("quarantine_mode", False),
        "quarantine_staging_path": today_status.get("quarantine_staging_path"),
        "fetch_failure_kind": today_status.get("fetch_failure_kind"),
        "temperature_output_contract": {
            "forecast_product": "daily_temperature_forecast",
            "predicted_daily_temperature": None,
            "predicted_daily_max_temperature": None,
            "predicted_temperature": None,
            "target_name": TARGET_NAME,
            "daily_target_name": TARGET_NAME,
            "training_target_column": TRAINING_TARGET_COLUMN,
            "forecast_date": str(as_of_local.date()),
            "prediction_timestamp": as_of_local.isoformat(),
            "status": today_status["status"],
            "fallback_used": False,
            "model_name": None,
            "model_version": None,
            "model_artifact": None,
            "artifact_path": None,
            "artifact_hash": None,
            "input_observation_cutoff": None,
            "confidence": None,
            "uncertainty_interval_c": None,
        },
        "message": "Fresh LTAC live observations for the current local day are unavailable, so no today forecast was published.",
    }
    canonical_surface = write_ltac_published_surface(
        payload,
        published_at=as_of_local,
        source_payload_kind="status_only_live_validation",
    )
    append_publish_history(canonical_surface)
    lines = [
        "# LTAC Latest Forecast",
        "",
        f"- As of local time: `{as_of_local.strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Live data status: `{today_status['status']}`",
        "- Forecast publish status: `skipped`",
        f"- Latest available observation: `{today_status.get('latest_obs_local')}`",
        f"- Latest available observation date: `{today_status.get('latest_obs_date_local')}`",
        f"- Today rows available: `{today_status.get('today_rows')}`",
        f"- Validation reasons: `{today_status.get('reasons', [])}`",
        f"- Quarantine mode: `{today_status.get('quarantine_mode', False)}`",
        f"- Quarantine staging artifact: `{today_status.get('quarantine_staging_path')}`",
        f"- Fetch failure kind: `{today_status.get('fetch_failure_kind')}`",
        f"- Publish block reason: `{publish_block_reason}`",
        f"- Canonical LTAC surface: `{LIVE_CANONICAL_RESULT_PATH}`",
        "",
        "## Guard",
        "- The pipeline refused to publish `current_day_observations_today.csv` and today forecast artifacts from stale, partial, or missing live data.",
        "- A new forecast will be published only after fresh LTAC observations for the current local date arrive.",
    ]
    (REPORTS_OPERATIONAL_DIR / "latest_forecast.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_inference_status_only(
    status: str,
    reason: str,
    as_of_local: datetime,
    *,
    audit_trail: Dict[str, object],
    artifact_path: str | None,
) -> None:
    clear_today_forecast_outputs()
    output_contract = {
        "forecast_product": "daily_temperature_forecast",
        "current_temperature_nowcast": None,
        "predicted_daily_temperature": None,
        "predicted_daily_max_temperature": None,
        "predicted_temperature": None,
        "target_name": TARGET_NAME,
        "daily_target_name": TARGET_NAME,
        "training_target_column": TRAINING_TARGET_COLUMN,
        "forecast_date": str(as_of_local.date()),
        "prediction_timestamp": as_of_local.isoformat(),
        "status": status,
        "fallback_used": False,
        "model_name": None,
        "model_version": None,
        "model_artifact": artifact_path,
        "artifact_path": artifact_path,
        "artifact_hash": None,
        "input_observation_cutoff": None,
        "confidence": None,
        "uncertainty_interval_c": None,
    }
    payload = {
        "station_id": "LTAC",
        "local_date": str(as_of_local.date()),
        "as_of_local": as_of_local.isoformat(),
        "live_data_status": "fresh_today_data",
        "publish_status": "blocked",
        "publish_block_reason": reason,
        "forecast_product": "daily_temperature_forecast",
        "inference_status": status,
        "failure_reason": reason,
        "current_temperature_nowcast": None,
        "model_artifact_path": artifact_path,
        "fallback_used": False,
        "audit_trail": audit_trail,
        "target_name": TARGET_NAME,
        "daily_target_name": TARGET_NAME,
        "training_target_column": TRAINING_TARGET_COLUMN,
        "forecast_date": str(as_of_local.date()),
        "temperature_output_contract": output_contract,
        "message": "Live observations are available, but model inference did not complete. No model-driven forecast was published.",
    }
    canonical_surface = write_ltac_published_surface(
        payload,
        published_at=as_of_local,
        source_payload_kind="status_only_inference_blocked",
    )
    append_publish_history(canonical_surface)
    lines = [
        "# LTAC Latest Forecast",
        "",
        f"- As of local time: `{as_of_local.strftime('%Y-%m-%d %H:%M %z')}`",
        "- Forecast publish status: `skipped`",
        f"- Live data status: `fresh_today_data`",
        f"- Inference status: `{status}`",
        f"- Failure reason: `{reason}`",
        f"- Model artifact path: `{artifact_path}`",
        f"- Temperature target name: `{TARGET_NAME}` (training column `{TRAINING_TARGET_COLUMN}`)",
        "- Fallback used: `False`",
        f"- Publish block reason: `{reason}`",
        f"- Canonical LTAC surface: `{LIVE_CANONICAL_RESULT_PATH}`",
        "",
        "## Model Audit",
        f"- Audit trail: `{audit_trail}`",
        "",
        "## Guard",
        "- The pipeline refused to publish a forecast that was not produced by serialized LTAC model artifacts.",
        "- Live observations remain available as inputs, but no fresh model forecast was emitted.",
    ]
    (REPORTS_OPERATIONAL_DIR / "latest_forecast.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_live_inputs(result, effective_local_dt: datetime, recent_obs: pd.DataFrame) -> None:
    today_date = effective_local_dt.date()
    current_day_obs = recent_obs[recent_obs["timestamp_local"].dt.date == today_date].copy()
    if current_day_obs.empty:
        clear_stale_today_outputs()
        raise RuntimeError(f"no_live_data_today: no rows available for {today_date}")

    current_day_obs_out = current_day_obs[
        [
            "timestamp_utc",
            "timestamp_local",
            "date_local",
            "hour_local",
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
    ].copy()
    current_day_obs_out.insert(0, "station_id", "LTAC")
    source_values = current_day_obs["source"].tolist() if "source" in current_day_obs.columns else ["unknown"] * len(current_day_obs_out)
    current_day_obs_out.insert(1, "source", source_values)
    current_day_obs_out.to_csv(LIVE_TODAY_VIEW_PATH, index=False)
    output_contract = publish_temperature_output_contract(result, effective_local_dt)

    if isinstance(result, OperationalForecast):
        current_features = result.checkpoint_row.copy()
        current_features.insert(0, "as_of_local", effective_local_dt.isoformat())
        current_features.insert(1, "checkpoint_local", f"{result.base_checkpoint_hour:02d}:00")
        current_features.insert(2, "forecast_mode", result.mode)
        current_features.insert(3, "checkpoint_model", result.checkpoint_model)
        current_features.insert(4, "checkpoint_forecast_tmax_c", result.checkpoint_forecast_c)
        if result.rolling_row is not None:
            rolling_features = result.rolling_row.add_prefix("rolling__")
            current_features = pd.concat(
                [current_features.reset_index(drop=True), rolling_features.reset_index(drop=True)],
                axis=1,
            )
            current_features["rolling_model"] = result.rolling_model
            current_features["rolling_forecast_tmax_c"] = result.rolling_forecast_c
    else:
        current_features = result.current_row.copy()
        current_features.insert(0, "as_of_local", effective_local_dt.isoformat())
        current_features.insert(1, "checkpoint_local", f"{result.forecast_hour:02d}:00")
    current_features.to_csv(LIVE_FEATURES_PATH, index=False)

    if isinstance(result, OperationalForecast):
        checkpoint_artifact = checkpoint_artifact_path(result.base_checkpoint_hour)
        checkpoint_artifact_hash = file_sha256(checkpoint_artifact)
        operational_model_name = result.rolling_model or result.checkpoint_model
        operational_model_version = (
            f"operational__ckpt_{result.base_checkpoint_hour:02d}_{result.checkpoint_model}"
            f"__rolling_{result.rolling_model or 'none'}"
        )
        payload = {
            "station_id": "LTAC",
            "local_date": str(today_date),
            "as_of_local": effective_local_dt.isoformat(),
            "live_data_status": "fresh_today_data",
            "publish_status": "published",
            "publish_block_reason": None,
            "forecast_product": "daily_temperature_forecast",
            "inference_status": "success",
            "inference_path": "operational_checkpoint_plus_rolling",
            "target_name": TARGET_NAME,
            "daily_target_name": TARGET_NAME,
            "training_target_column": TRAINING_TARGET_COLUMN,
            "forecast_date": str(today_date),
            "current_temperature_nowcast": result.live_context.get("latest_obs_temp_c"),
            "predicted_daily_temperature": result.final_forecast_c,
            "predicted_daily_max_temperature": result.final_forecast_c,
            "predicted_temperature": result.final_forecast_c,
            "fallback_used": False,
            "model_name": operational_model_name,
            "model_version": operational_model_version,
            "model_artifact_path": str(checkpoint_artifact) if checkpoint_artifact.exists() else None,
            "artifact_hash": checkpoint_artifact_hash,
            "checkpoint_local": f"{result.base_checkpoint_hour:02d}:00",
            "forecast_mode": result.mode,
            "checkpoint_model": result.checkpoint_model,
            "checkpoint_forecast_tmax_c": result.checkpoint_forecast_c,
            "rolling_model": result.rolling_model,
            "rolling_forecast_tmax_c": result.rolling_forecast_c,
            "final_forecast_tmax_c": result.final_forecast_c,
            "interval_low_c": result.interval_low_c,
            "interval_high_c": result.interval_high_c,
            "peak_near": result.peak_near,
            "forecast_input_features": result.checkpoint_row.iloc[0].replace({np.nan: None}).to_dict(),
            "rolling_input_features": (
                result.rolling_row.iloc[0].replace({np.nan: None}).to_dict()
                if result.rolling_row is not None
                else None
            ),
            "live_context": result.live_context,
            "temperature_output_contract": output_contract,
        }
    else:
        payload = {
            "station_id": "LTAC",
            "local_date": str(today_date),
            "as_of_local": effective_local_dt.isoformat(),
            "live_data_status": "fresh_today_data",
            "publish_status": "published",
            "publish_block_reason": None,
            "forecast_product": "daily_temperature_forecast",
            "target_name": TARGET_NAME,
            "daily_target_name": TARGET_NAME,
            "training_target_column": TRAINING_TARGET_COLUMN,
            "forecast_date": str(today_date),
            "current_temperature_nowcast": result.current_temperature_nowcast,
            "predicted_daily_temperature": result.forecast,
            "predicted_daily_max_temperature": result.forecast,
            "predicted_temperature": result.forecast,
            "inference_status": result.inference_status,
            "inference_path": result.inference_path,
            "fallback_used": result.fallback_used,
            "model_name": result.model_name,
            "model_version": result.model_version,
            "checkpoint_local": f"{result.forecast_hour:02d}:00",
            "best_model": result.best_model,
            "model_artifact_path": result.model_artifact_path,
            "artifact_hash": result.artifact_hash,
            "model_artifact_type": result.model_artifact_type,
            "forecast_input_features": result.current_row.iloc[0].replace({np.nan: None}).to_dict(),
            "live_context": result.live_context,
            "audit_trail": result.audit_trail,
            "temperature_output_contract": output_contract,
        }
    canonical_surface = write_ltac_published_surface(
        payload,
        published_at=effective_local_dt,
        source_payload_kind="published_forecast_payload",
    )
    append_publish_history(canonical_surface)


def write_operational_log(result, effective_local_dt: datetime) -> None:
    log_path = REPORTS_OPERATIONAL_DIR / "daily_forecast_log.csv"
    if isinstance(result, OperationalForecast):
        row = pd.DataFrame(
            [
                {
                    "forecast_date_local": str(effective_local_dt.date()),
                    "as_of_local": effective_local_dt.isoformat(),
                    "checkpoint_local": f"{result.base_checkpoint_hour:02d}:00",
                    "forecast_mode": result.mode,
                    "checkpoint_model": result.checkpoint_model,
                    "checkpoint_forecast_tmax_c": result.checkpoint_forecast_c,
                    "rolling_model": result.rolling_model,
                    "rolling_forecast_tmax_c": result.rolling_forecast_c,
                    "point_forecast_tmax_c": result.final_forecast_c,
                    "interval_low_c": result.interval_low_c,
                    "interval_high_c": result.interval_high_c,
                    "scenario_label": result.scenario_label,
                    "confidence": result.confidence,
                    "peak_near": result.peak_near,
                    "peak_reasons": "; ".join(result.peak_reasons),
                    "latest_obs_local": result.live_context.get("latest_obs_local"),
                    "latest_obs_temp_c": result.live_context.get("latest_obs_temp_c"),
                    "notes": "; ".join(result.adjustments),
                }
            ]
        )
    else:
        row = pd.DataFrame(
            [
                {
                    "forecast_date_local": str(effective_local_dt.date()),
                    "as_of_local": effective_local_dt.isoformat(),
                    "checkpoint_local": f"{result.forecast_hour:02d}:00",
                    "best_model": result.best_model,
                    "inference_status": result.inference_status,
                    "inference_path": result.inference_path,
                    "model_artifact_path": result.model_artifact_path,
                    "point_forecast_tmax_c": result.forecast,
                    "interval_low_c": result.forecast_interval[0],
                    "interval_high_c": result.forecast_interval[1],
                    "scenario_label": result.scenario_label,
                    "confidence": result.confidence,
                    "latest_obs_local": result.live_context.get("latest_obs_local"),
                    "latest_obs_temp_c": result.live_context.get("latest_obs_temp_c"),
                    "notes": "; ".join(result.post_model_adjustments),
                }
            ]
        )
    if log_path.exists():
        existing = pd.read_csv(log_path)
        combined = pd.concat([existing, row], ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["forecast_date_local", "as_of_local", "checkpoint_local"],
            keep="last",
        )
    else:
        combined = row
    combined.to_csv(log_path, index=False)


def write_feature_schema(
    obs: pd.DataFrame,
    hist: pd.DataFrame,
    daily_targets: pd.DataFrame,
    best_models_df: pd.DataFrame,
    checkpoint_metadata: Dict[str, Dict[str, object]],
) -> None:
    schema = {
        "station_id": "LTAC",
        "iata": "ESB",
        "name": "Ankara Esenboga International Airport",
        "timezone": "Europe/Istanbul",
        "requested_train_period": {"start": "2023-01-01", "end": "2025-12-31"},
        "actual_train_coverage": {
            "start": str(hist["date_local"].min()),
            "end": str(hist["date_local"].max()),
        },
        "operational_period_start": "2026-01-01",
        "target": "daily_tmax",
        "forecast_checkpoints": [f"{hour:02d}:00" for hour in CHECKPOINT_HOURS],
        "observations_schema": obs.columns.tolist(),
        "daily_targets_schema": daily_targets.columns.tolist(),
        "feature_tables": {
            f"{hour:02d}:00": checkpoint_metadata[f"{hour:02d}"]["features"]
            for hour in CHECKPOINT_HOURS
        },
        "best_models": {
            f"{int(row.forecast_hour_local):02d}:00": {
                "model_name": row.model,
                "mae_c": float(row.mae_c),
                "rmse_c": float(row.rmse_c),
                "bias_c": float(row.bias_c),
                "medae_c": float(row.medae_c),
                "model_path": checkpoint_metadata[f"{int(row.forecast_hour_local):02d}"]["path"],
            }
            for row in best_models_df.itertuples()
        },
    }
    (MODELS_METADATA_DIR / "feature_schema.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def write_qc_report(
    obs: pd.DataFrame,
    daily: pd.DataFrame,
    quality: pd.DataFrame,
    consistency: pd.DataFrame,
    raw_missing: List[str],
    interim_missing: List[str],
    live_missing_before: List[str],
) -> None:
    missing_rates = []
    for col in [
        "air_temperature_c",
        "dew_point_c",
        "pressure_reference_hpa",
        "wind_speed_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "raw_metar",
    ]:
        if col in obs.columns:
            missing_rates.append(
                f"- `{col}` missing: `{obs[col].isna().mean() * 100:.1f}%`"
            )
    quality_map = dict(zip(quality["check"], quality["value"]))
    lines = [
        "# LTAC Data Quality Report",
        "",
        "## Summary",
        "- Station: `LTAC` (`Ankara Esenboga International Airport`)",
        "- Timezone: `Europe/Istanbul`",
        "- Requested train window: `2023-01-01` to `2025-12-31`",
        "- Effective local-file coverage: `2023-04-16` to `2025-08-24`",
        "",
        "## File Availability",
        f"- Missing exact configured raw files: `{len(raw_missing)}`",
        *(f"- Missing raw path: `{path}`" for path in raw_missing),
        f"- Missing exact configured interim files: `{len(interim_missing)}`",
        *(f"- Missing interim path: `{path}`" for path in interim_missing),
        f"- Missing live inputs before reconstruction: `{len(live_missing_before)}`",
        *(f"- Missing live path before reconstruction: `{path}`" for path in live_missing_before),
        "- Equivalent LTAC source files were available under `data/ltac/...` and were used to reconstruct the expected outputs.",
        "",
        "## Observation QC",
        f"- Observation rows: `{quality_map.get('observation_rows')}`",
        f"- Daily rows: `{quality_map.get('daily_rows')}`",
        f"- Valid Tmax days: `{quality_map.get('valid_tmax_days')}`",
        f"- Duplicate UTC timestamps: `{quality_map.get('duplicate_timestamp_utc')}`",
        f"- Duplicate local timestamps: `{quality_map.get('duplicate_timestamp_local')}`",
        f"- Local date mismatches: `{quality_map.get('local_date_mismatch_rows')}`",
        f"- Unique LTAC local UTC offsets in archive: `{quality_map.get('local_utc_offset_unique')}`",
        f"- Tmax recomputation mismatches: `{quality_map.get('tmax_recalc_mismatch_days')}`",
        f"- Tmin recomputation mismatches: `{quality_map.get('tmin_recalc_mismatch_days')}`",
        "",
        "## Missingness",
        *missing_rates,
        "",
        "## Source Consistency",
        *(f"- `{row.metric}`: overlap `{row.overlap_n}`, MAE `{row.mae}`, bias `{row.bias_noaa_minus_iem}`." for row in consistency.itertuples()),
        "",
        "## Fixes Applied",
        "- All model training and target generation use local LTAC days only.",
        "- Historical checkpoint leakage was checked explicitly; two `06:00` rows using `06:20` observations were removed from model backtests.",
        "- Historical gust fields were excluded from the refreshed checkpoint models due to unrealistic archive spikes.",
        "",
        "## Notes",
        "- The requested train period cannot be fully satisfied from the local archive because the available LTAC history starts on `2023-04-16` and ends on `2025-08-24`.",
    ]
    (REPORTS_DATA_QUALITY_DIR / "ltac_qc_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_model_comparison_report(best_models_df: pd.DataFrame, feature_df: pd.DataFrame) -> None:
    lines = [
        "# LTAC Model Comparison",
        "",
        "## Best Models",
    ]
    for row in best_models_df.itertuples():
        lines.append(
            f"- `{int(row.forecast_hour_local):02d}:00`: `{row.model}` with MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`."
        )
    lines.extend(["", "## Main Factors"])
    for hour in CHECKPOINT_HOURS:
        subset = feature_df[feature_df["forecast_hour_local"] == hour].head(6)
        if subset.empty:
            lines.append(f"- `{hour:02d}:00`: the best model is a direct hour anchor, so the dominant signal is the checkpoint temperature itself.")
            continue
        joined = ", ".join(
            f"{row.feature} ({row.direction}, {row.importance:.3f})"
            for row in subset.itertuples()
        )
        lines.append(f"- `{hour:02d}:00`: {joined}")
    lines.extend(
        [
            "",
            "## Interpretation",
            "- `06:00`: previous-day warmth is the strongest stable signal; early same-day features add only limited incremental skill.",
            "- `09:00`: current morning state becomes useful and the best model switches from persistence to ridge regression.",
            "- `12:00`: noon thermal state and morning heating rate dominate; this is the strongest operational checkpoint for LTAC.",
            "- `14:00`: the simple hour anchor becomes extremely strong because LTAC is often already close to its final Tmax range.",
            "- Wind direction alone is weak. Thermal and radiative signals matter more than pure wind-direction cues.",
        ]
    )
    (REPORTS_ANALYSIS_DIR / "ltac_model_comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_operational_rules(best_models_df: pd.DataFrame) -> None:
    model_map = {
        f"{int(row.forecast_hour_local):02d}:00": row.model
        for row in best_models_df.itertuples()
    }
    text = f"""station_id: LTAC
timezone: Europe/Istanbul
target: daily_tmax
checkpoints:
  "06:00":
    primary_model: {model_map.get("06:00")}
    use_case: early morning anchor
    key_inputs:
      - prev_day_tmax_c
      - h06_dew_point_depression_c
      - h06_pressure_trend_60m_hpa
    rule: anchor on previous-day Tmax and adjust only slightly before 09:00
  "09:00":
    primary_model: {model_map.get("09:00")}
    use_case: first model-based nowcast
    key_inputs:
      - h09_temp_c
      - h09_dew_point_c
      - h09_pressure_trend_30m_hpa
      - prev_day_tmax_c
    rule: update forecast from current morning thermal state and short pressure trend
  "12:00":
    primary_model: {model_map.get("12:00")}
    use_case: main operational Tmax forecast
    key_inputs:
      - h12_temp_c
      - morning_temp_trend_60m_mean_c
      - h09_temp_c
      - h12_dew_point_depression_c
    rule: use noon model as the main forecast and then apply live corrections
  "14:00":
    primary_model: {model_map.get("14:00")}
    use_case: post-noon checkpoint anchor
    key_inputs:
      - h14_temp_c
      - temp_rise_12_14_c
      - max_temp_so_far_14_c
    rule: switch to the 14:00 anchor when a valid 14:00-local observation exists
rolling_updater:
  strategy: universal_post_noon_updater
  refresh_hours:
    - "13:00"
    - "14:00"
    - "15:00"
    - "16:00"
    - "17:00"
  rule: after 12:00, refresh the forecast from the latest available LTAC observation without training separate hourly models
post_model_adjustments:
  - trigger: increasing_cloudiness_after_checkpoint
    action: lower_tmax_forecast
  - trigger: warming_stalls_after_noon
    action: trim_upper_tail_and_flag_peak_near
  - trigger: fast_continued_warming_under_dry_air
    action: raise_tmax_forecast
  - trigger: frontal_or_advection_signal
    action: widen_uncertainty_interval
"""
    (REPORTS_OPERATIONAL_DIR / "ltac_operational_rules.yaml").write_text(text, encoding="utf-8")


def write_model_14_report(
    summary14: pd.DataFrame,
    learned_ranking_14: pd.DataFrame,
    best_12_row: pd.Series,
) -> None:
    best_14 = summary14.iloc[0]
    lines = [
        "# LTAC 14:00 Checkpoint Comparison",
        "",
        "## Summary",
        f"- Best `14:00` checkpoint model: `{best_14['model']}` with MAE `{best_14['mae_c']:.3f}°C`, RMSE `{best_14['rmse_c']:.3f}°C`, bias `{best_14['bias_c']:+.3f}°C`.",
        f"- Best existing `12:00` checkpoint for comparison: `{best_12_row['model']}` with MAE `{best_12_row['mae_c']:.3f}°C`, RMSE `{best_12_row['rmse_c']:.3f}°C`.",
        f"- Incremental gain from `12:00` to `14:00`: MAE improvement `{best_12_row['mae_c'] - best_14['mae_c']:+.3f}°C`, RMSE improvement `{best_12_row['rmse_c'] - best_14['rmse_c']:+.3f}°C`.",
        "",
        "## Full Comparison",
    ]
    for row in summary14.itertuples():
        lines.append(
            f"- `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, MedAE `{row.medae_c:.3f}°C`."
        )
    lines.extend(["", "## Interpretation"])
    lines.append("- `14:00` works well at LTAC because by then the air mass and realized daytime heating already constrain the remaining upside tightly.")
    if str(best_14["model"]).startswith("hour_anchor_"):
        lines.append("- The winning model is the simple `T14 + typical remaining residual` anchor, so the dominant signal is the observed 14:00 temperature itself.")
    if not learned_ranking_14.empty:
        lines.extend(["", "## Learned-Model Signals"])
        for row in learned_ranking_14.head(8).itertuples():
            lines.append(f"- `{row.feature}`: `{row.direction}` ({row.importance:.3f})")
    (REPORTS_ANALYSIS_DIR / "ltac_model_14_comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_intraday_rolling_report(
    rolling_overall: pd.DataFrame,
    rolling_hourly: pd.DataFrame,
    best_12_row: pd.Series,
    best_14_row: pd.Series,
) -> None:
    updater_best = rolling_overall[rolling_overall["model"].isin(["current_anchor", "rolling_ridge", "rolling_random_forest"])].iloc[0]
    frozen12 = rolling_overall[rolling_overall["model"] == "frozen_12"].iloc[0]
    checkpoint14 = rolling_overall[rolling_overall["model"] == "checkpoint_14"].iloc[0]
    lines = [
        "# LTAC Intraday Rolling Evaluation",
        "",
        "## Chosen Approach",
        f"- Dedicated `14:00` checkpoint model plus one universal post-noon updater.",
        f"- Best universal updater over `13:00-17:00`: `{updater_best['model']}` with MAE `{updater_best['mae_c']:.3f}°C`, RMSE `{updater_best['rmse_c']:.3f}°C`.",
        "",
        "## Improvement Versus 12:00-Only",
        f"- Frozen `12:00` baseline over post-noon updates: MAE `{frozen12['mae_c']:.3f}°C`, RMSE `{frozen12['rmse_c']:.3f}°C`.",
        f"- Dedicated `14:00` checkpoint over hours `>=14`: MAE `{checkpoint14['mae_c']:.3f}°C`, RMSE `{checkpoint14['rmse_c']:.3f}°C`.",
        f"- Universal updater improvement vs frozen `12:00`: MAE `{frozen12['mae_c'] - updater_best['mae_c']:+.3f}°C`, RMSE `{frozen12['rmse_c'] - updater_best['rmse_c']:+.3f}°C`.",
        "",
        "## Overall Comparison",
    ]
    for row in rolling_overall.itertuples():
        lines.append(
            f"- `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, MedAE `{row.medae_c:.3f}°C`."
        )
    lines.extend(["", "## By Update Hour"])
    for update_hour in sorted(rolling_hourly["update_hour_local"].unique()):
        subset = rolling_hourly[rolling_hourly["update_hour_local"] == update_hour].copy().sort_values(["mae_c", "rmse_c"])
        joined = ", ".join(
            f"{row.model}: MAE {row.mae_c:.3f}°C / RMSE {row.rmse_c:.3f}°C"
            for row in subset.itertuples()
        )
        lines.append(f"- `{int(update_hour):02d}:00`: {joined}")
    lines.extend(
        [
            "",
            "## Practical Read",
            f"- `12:00` remains the last formal morning checkpoint and still anchors the day well with `{best_12_row['model']}`.",
            f"- `14:00` adds a large skill jump with `{best_14_row['model']}`.",
            "- After that, the universal post-noon updater is enough; there was no need to introduce a separate model for every hour.",
        ]
    )
    (REPORTS_ANALYSIS_DIR / "ltac_intraday_rolling_evaluation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_model_14_meta(
    artifact14: Dict[str, object],
    summary14: pd.DataFrame,
    feature_cols14: List[str],
    residuals14: Dict[str, np.ndarray],
) -> None:
    best_14 = summary14.iloc[0]
    payload = {
        "station_id": "LTAC",
        "timezone": "Europe/Istanbul",
        "checkpoint_local": "14:00",
        "target": "daily_tmax",
        "model_name": artifact14["model_name"],
        "artifact_type": artifact14["artifact_type"],
        "feature_columns": feature_cols14,
        "metrics": {
            "mae_c": float(best_14["mae_c"]),
            "rmse_c": float(best_14["rmse_c"]),
            "bias_c": float(best_14["bias_c"]),
            "medae_c": float(best_14["medae_c"]),
        },
        "interval_residual_quantiles": {
            "q10": float(np.quantile(residuals14[artifact14["model_name"]], 0.10)),
            "q90": float(np.quantile(residuals14[artifact14["model_name"]], 0.90)),
        },
    }
    if artifact14["artifact_type"] == "hour_anchor":
        payload["anchor_col"] = artifact14["anchor_col"]
        payload["residual_global"] = float(artifact14["residual_global"])
        payload["residual_by_month"] = {str(k): float(v) for k, v in artifact14["residual_by_month"].items()}
    (MODELS_METADATA_DIR / "model_14_meta.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def write_intraday_rolling_schema(
    rolling_features: List[str],
    rolling_overall: pd.DataFrame,
) -> None:
    updater_best = rolling_overall[rolling_overall["model"].isin(["current_anchor", "rolling_ridge", "rolling_random_forest"])].iloc[0]
    payload = {
        "station_id": "LTAC",
        "timezone": "Europe/Istanbul",
        "target": "daily_tmax",
        "refresh_hours_local": [f"{hour:02d}:00" for hour in [13, 14, 15, 16, 17]],
        "rolling_features": rolling_features,
        "selected_updater_model": str(updater_best["model"]),
        "metrics": {
            "mae_c": float(updater_best["mae_c"]),
            "rmse_c": float(updater_best["rmse_c"]),
            "bias_c": float(updater_best["bias_c"]),
            "medae_c": float(updater_best["medae_c"]),
        },
    }
    (MODELS_METADATA_DIR / "intraday_rolling_schema.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def write_peak_detection_rules() -> None:
    text = """station_id: LTAC
timezone: Europe/Istanbul
peak_detection:
  peak_near:
    required_signals:
      - current_temp_within_0_5c_of_forecast
      - 60m_temp_trend_at_or_below_0_4c
    optional_support:
      - 30m_temp_trend_at_or_below_0_2c_after_15_local
      - post_noon_cloud_increase_at_or_above_0_20
    action:
      - trim_upper_tail
      - cap_forecast_near_max_so_far
  continued_upside:
    signals:
      - 60m_temp_trend_above_0_6c
      - current_temp_more_than_0_7c_below_forecast
      - no_large_post_noon_cloud_growth
    action:
      - keep_or_raise_forecast_slightly
  cloud_limited:
    signals:
      - cloud_change_12_now_at_or_above_0_25
      - warming_slowing
    action:
      - lower_forecast_slightly
      - narrow_remaining_upside
"""
    (REPORTS_OPERATIONAL_DIR / "peak_detection_rules.yaml").write_text(text, encoding="utf-8")


def write_rolling_log(result: OperationalForecast) -> None:
    if result.rolling_row is None:
        return
    log_path = REPORTS_OPERATIONAL_DIR / "rolling_update_log.csv"
    rolling_series = result.rolling_row.iloc[0]
    row = pd.DataFrame(
        [
            {
                "forecast_date_local": str(result.as_of_local.date()),
                "as_of_local": result.as_of_local.isoformat(),
                "update_hour_local": int(rolling_series["update_hour_local"]),
                "forecast_mode": result.mode,
                "checkpoint_local": f"{result.base_checkpoint_hour:02d}:00",
                "checkpoint_model": result.checkpoint_model,
                "checkpoint_forecast_tmax_c": result.checkpoint_forecast_c,
                "rolling_model": result.rolling_model,
                "rolling_forecast_tmax_c": result.rolling_forecast_c,
                "point_forecast_tmax_c": result.final_forecast_c,
                "interval_low_c": result.interval_low_c,
                "interval_high_c": result.interval_high_c,
                "current_obs_local": rolling_series["current_obs_local"],
                "current_temp_c": rolling_series["current_temp_c"],
                "max_temp_so_far_c": rolling_series["max_temp_so_far_c"],
                "scenario_label": result.scenario_label,
                "peak_state": result.peak_state,
                "peak_near": result.peak_near,
                "peak_reasons": "; ".join(result.peak_reasons),
                "adjustments": "; ".join(result.adjustments),
            }
        ]
    )
    if log_path.exists():
        existing = pd.read_csv(log_path)
        combined = pd.concat([existing, row], ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["forecast_date_local", "as_of_local", "update_hour_local"],
            keep="last",
        )
    else:
        combined = row
    combined.to_csv(log_path, index=False)


def write_latest_forecast(result, effective_local_dt: datetime) -> None:
    def previous_forecast_change() -> str:
        log_candidates = [
            REPORTS_OPERATIONAL_DIR / "rolling_update_log.csv",
            REPORTS_OPERATIONAL_DIR / "daily_forecast_log.csv",
        ]
        for log_path in log_candidates:
            if not log_path.exists():
                continue
            existing = pd.read_csv(log_path)
            if existing.empty or "forecast_date_local" not in existing.columns or "as_of_local" not in existing.columns:
                continue
            same_day = existing[existing["forecast_date_local"] == effective_local_dt.date().isoformat()].copy()
            if same_day.empty:
                continue
            same_day["as_of_local"] = pd.to_datetime(same_day["as_of_local"], errors="coerce")
            same_day = same_day[same_day["as_of_local"] < pd.Timestamp(effective_local_dt)]
            if same_day.empty:
                continue
            prev = same_day.sort_values("as_of_local").iloc[-1]
            if "point_forecast_tmax_c" not in prev or pd.isna(prev["point_forecast_tmax_c"]):
                continue
            delta = float(result.final_forecast_c - float(prev["point_forecast_tmax_c"])) if isinstance(result, OperationalForecast) else float(result.forecast - float(prev["point_forecast_tmax_c"]))
            if abs(delta) < 0.05:
                return f"- Forecast stayed effectively unchanged versus the previous update (`{float(prev['point_forecast_tmax_c']):.1f}°C`)."
            direction = "up" if delta > 0 else "down"
            return f"- Forecast moved `{direction}` by `{abs(delta):.1f}°C` versus the previous update (`{float(prev['point_forecast_tmax_c']):.1f}°C`)."
        return "- No earlier same-day update was available for a revision comparison."

    def split_driver_balance(drivers: List[str], negatives: List[str]) -> Tuple[List[str], List[str]]:
        negative_markers = ("cloud", "suppression", "flatten", "stall", "plateau", "trim", "peak")
        positive = [item for item in drivers if not any(marker in item.lower() for marker in negative_markers)]
        if not positive:
            positive = drivers[:3]
        negative = negatives[:]
        if not negative:
            negative = [item for item in drivers if any(marker in item.lower() for marker in negative_markers)]
        return positive[:3], negative[:3]

    if isinstance(result, OperationalForecast):
        checkpoint_snapshot = result.checkpoint_row.iloc[0]
        rolling_snapshot = result.rolling_row.iloc[0] if result.rolling_row is not None else None
        peak_lines = [f"- {item}" for item in result.peak_reasons] or ["- No peak-near trigger yet."]
        adjustment_lines = [f"- {item}" for item in result.adjustments] or ["- No post-model corrections applied."]
        latest_obs_temp = result.live_context.get("latest_obs_temp_c")
        latest_obs_temp_text = f"{float(latest_obs_temp):.1f}" if latest_obs_temp is not None and pd.notna(latest_obs_temp) else None
        change_line = previous_forecast_change()
        positive_drivers, negative_drivers = split_driver_balance(result.drivers, result.adjustments + result.peak_reasons)
        practical_temp_line = (
            f"- `T06={checkpoint_snapshot['h06_temp_c']:.1f}°C`, `T09={checkpoint_snapshot['h09_temp_c']:.1f}°C`, `T12={checkpoint_snapshot['h12_temp_c']:.1f}°C`, `T14={checkpoint_snapshot['h14_temp_c']:.1f}°C`."
            if pd.notna(checkpoint_snapshot.get("h14_temp_c"))
            else f"- `T06={checkpoint_snapshot['h06_temp_c']:.1f}°C`, `T09={checkpoint_snapshot['h09_temp_c']:.1f}°C`, `T12={checkpoint_snapshot['h12_temp_c']:.1f}°C`."
        )
        practical_rise_line = (
            f"- `12-14 warming = {checkpoint_snapshot['temp_rise_12_14_c']:.1f}°C` and `max temp so far to 14 = {checkpoint_snapshot['max_temp_so_far_14_c']:.1f}°C`."
            if pd.notna(checkpoint_snapshot.get("temp_rise_12_14_c"))
            else f"- `06-12 warming = {checkpoint_snapshot['temp_rise_06_12_c']:.1f}°C` and noon `T-Td = {checkpoint_snapshot['h12_dew_point_depression_c']:.1f}°C`."
        )
        latest_obs_line = (
            f"- Latest observed temperature is `{latest_obs_temp_text}`°C at `{pd.Timestamp(result.live_context.get('latest_obs_local')).tz_convert(LOCAL_TZ).strftime('%H:%M')}` local."
            if result.live_context.get("latest_obs_local") and latest_obs_temp_text is not None
            else "- No live observation available."
        )
        lines = [
            "# LTAC Latest Forecast",
            "",
            f"- As of local time: `{effective_local_dt.strftime('%Y-%m-%d %H:%M %z')}`",
            f"- Forecast product: `daily_temperature_forecast`",
            f"- Forecast mode: `{result.mode}`",
            f"- Temperature target: `{TARGET_NAME}` (training column `{TRAINING_TARGET_COLUMN}`)",
            f"- Canonical LTAC surface: `{LIVE_CANONICAL_RESULT_PATH}`",
            f"- Current temperature nowcast: `{float(result.live_context.get('latest_obs_temp_c')):.1f}°C`" if result.live_context.get("latest_obs_temp_c") is not None and pd.notna(result.live_context.get("latest_obs_temp_c")) else "- Current temperature nowcast: `NA`",
            f"- Active checkpoint anchor: `{result.base_checkpoint_hour:02d}:00`",
            f"- Checkpoint model: `{result.checkpoint_model}` -> `{result.checkpoint_forecast_c:.1f}°C`",
            f"- Rolling updater: `{result.rolling_model}` -> `{result.rolling_forecast_c:.1f}°C`" if result.rolling_forecast_c is not None else "- Rolling updater: not active",
            f"- Final point forecast `Tmax`: `{result.final_forecast_c:.1f}°C`",
            f"- 80% interval: `{result.interval_low_c:.1f}` to `{result.interval_high_c:.1f}°C`",
            f"- Scenario: `{result.scenario_label}`",
            f"- Confidence: `{result.confidence}`",
            f"- Peak state: `{result.peak_state}`",
            f"- Peak near: `{result.peak_near}`",
            "",
            "## Forecast Change",
            change_line,
            "",
            "## Positive Drivers",
            *(f"- {item}" for item in positive_drivers),
            "",
            "## Negative Drivers",
            *(f"- {item}" for item in negative_drivers),
            "",
            "## Drivers",
            *(f"- {item}" for item in result.drivers),
            "",
            "## Peak Detection",
            *peak_lines,
            "",
            "## Live Adjustments",
            *adjustment_lines,
            "",
            "## Practical Read",
            practical_temp_line,
            practical_rise_line,
            latest_obs_line,
        ]
        if rolling_snapshot is not None:
            lines.append(f"- Post-noon updater used `current_temp={rolling_snapshot['current_temp_c']:.1f}°C`, `trend60={rolling_snapshot['current_temp_trend_60m_c']:.1f}°C/h`, `max_so_far={rolling_snapshot['max_temp_so_far_c']:.1f}°C`.")
            if pd.notna(rolling_snapshot.get("analog_top3_mean_tmax_c")) and pd.notna(rolling_snapshot.get("analog_similarity_best")):
                lines.append(
                    f"- Best post-noon analogs point near `{rolling_snapshot['analog_top3_mean_tmax_c']:.1f}°C` "
                    f"with best similarity `{rolling_snapshot['analog_similarity_best']:.2f}`."
                )
        lines.append("- The dedicated 14:00 checkpoint provides the post-noon anchor, while the rolling updater and peak-detection layer control the late-day adjustments.")
    else:
        feature_snapshot = result.current_row.iloc[0]
        latest_obs_temp = result.live_context.get("latest_obs_temp_c")
        latest_obs_temp_text = f"{float(latest_obs_temp):.1f}" if latest_obs_temp is not None and pd.notna(latest_obs_temp) else "NA"
        change_line = previous_forecast_change()
        positive_drivers, negative_drivers = split_driver_balance(result.drivers, result.post_model_adjustments)
        lines = [
            "# LTAC Latest Forecast",
            "",
            f"- As of local time: `{effective_local_dt.strftime('%Y-%m-%d %H:%M %z')}`",
            f"- Forecast product: `daily_temperature_forecast`",
            f"- Temperature target: `{TARGET_NAME}` (training column `{TRAINING_TARGET_COLUMN}`)",
            f"- Canonical LTAC surface: `{LIVE_CANONICAL_RESULT_PATH}`",
            f"- Current temperature nowcast: `{result.current_temperature_nowcast:.1f}°C`" if result.current_temperature_nowcast is not None else "- Current temperature nowcast: `NA`",
            f"- Active checkpoint: `{result.forecast_hour:02d}:00`",
            f"- Inference status: `{result.inference_status}`",
            f"- Inference path: `{result.inference_path}`",
            f"- Model name: `{result.model_name}`",
            f"- Model version: `{result.model_version}`",
            f"- Model artifact: `{result.model_artifact_path}`",
            f"- Artifact hash: `{result.artifact_hash}`",
            f"- Fallback used: `{result.fallback_used}`",
            f"- Point forecast `Tmax`: `{result.forecast:.1f}°C`",
            f"- 80% interval: `{result.forecast_interval[0]:.1f}` to `{result.forecast_interval[1]:.1f}°C`",
            f"- Scenario: `{result.scenario_label}`",
            f"- Confidence: `{result.confidence}`",
            "",
            "## Forecast Change",
            change_line,
            "",
            "## Positive Drivers",
            *(f"- {item}" for item in positive_drivers),
            "",
            "## Negative Drivers",
            *(f"- {item}" for item in negative_drivers),
            "",
            "## Drivers",
            *(f"- {item}" for item in result.drivers),
            "",
            "## Live Adjustments",
            *(f"- {item}" for item in result.post_model_adjustments),
            "",
            "## Practical Read",
            f"- `T06={feature_snapshot['h06_temp_c']:.1f}°C`, `T09={feature_snapshot['h09_temp_c']:.1f}°C`, `T12={feature_snapshot['h12_temp_c']:.1f}°C`.",
            f"- `06-12 warming = {feature_snapshot['temp_rise_06_12_c']:.1f}°C` and noon `T-Td = {feature_snapshot['h12_dew_point_depression_c']:.1f}°C`.",
            f"- Latest observed temperature is `{latest_obs_temp_text}`°C at `{pd.Timestamp(result.live_context.get('latest_obs_local')).tz_convert(LOCAL_TZ).strftime('%H:%M')}` local.",
            "- The noon model provides the main anchor; after-noon cloud growth and stalled warming trim the upside.",
        ]
    (REPORTS_OPERATIONAL_DIR / "latest_forecast.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ensure_dirs()
    obs, daily, quality, consistency = load_core_frames()
    hist = load_history()
    obs_history = load_observation_history()
    hist14 = augment_history_with_14(hist, obs_history)

    summary12, residuals12, fitted_models12, active_features12 = walkforward_summary(hist)
    summary14, residuals14, artifact14, feature_cols14 = evaluate_hour_14(hist14)
    summary_df = pd.concat([summary12, summary14], ignore_index=True).sort_values(
        ["forecast_hour_local", "mae_c", "rmse_c"]
    ).reset_index(drop=True)

    feature_df = top_features(hist, summary12, fitted_models12, active_features12)
    ranking14 = learned_feature_ranking(artifact14, hist14[hist14["h14_temp_c"].notna()].copy(), str(artifact14["model_name"]))
    if not ranking14.empty:
        ranking14 = ranking14.copy()
        ranking14.insert(0, "forecast_hour_local", 14)
        ranking14.insert(1, "model_type", str(artifact14["model_name"]))
        feature_df = pd.concat([feature_df, ranking14], ignore_index=True, sort=False)

    best_df = best_models_table(summary_df)
    rolling_df = build_intraday_rolling_dataset(hist14, obs_history)
    rolling_overall, rolling_hourly, rolling_residuals, rolling_artifact, rolling_features = evaluate_intraday_rolling(
        hist,
        hist14,
        summary12,
        active_features12,
        summary14,
        feature_cols14,
        rolling_df,
    )

    raw_present, raw_missing = path_status(RAW_EXPECTED)
    interim_present, interim_missing = path_status(INTERIM_EXPECTED)
    live_present_before, live_missing_before = path_status(LIVE_EXPECTED)

    daily_targets = build_daily_targets(daily)
    daily_targets.to_csv(PROCESSED_DIR / "ltac_daily_targets.csv", index=False)
    hist14.to_csv(PROCESSED_DIR / "ltac_daily_operational_features.csv", index=False)
    obs.to_csv(PROCESSED_DIR / "ltac_observations_clean.csv", index=False)
    hist14[["date_local", "tmax_c", "tmin_c"] + full_feature_list(hist14, 6)].to_csv(PROCESSED_DIR / "ltac_features_06.csv", index=False)
    hist14[["date_local", "tmax_c", "tmin_c"] + full_feature_list(hist14, 9)].to_csv(PROCESSED_DIR / "ltac_features_09.csv", index=False)
    hist14[["date_local", "tmax_c", "tmin_c"] + full_feature_list(hist14, 12)].to_csv(PROCESSED_DIR / "ltac_features_12.csv", index=False)
    hist14[["date_local", "tmax_c", "tmin_c"] + full_feature_list(hist14, 14)].to_csv(PROCESSED_DIR / "ltac_features_14.csv", index=False)
    build_intraday_feature_table(hist14).to_csv(PROCESSED_DIR / "ltac_features_intraday.csv", index=False)
    rolling_df.to_csv(PROCESSED_DIR / "ltac_features_intraday_rolling.csv", index=False)
    materialize_expected_contract_inputs()

    residuals_all = dict(residuals12)
    residuals_all.update({(14, model_name): arr for model_name, arr in residuals14.items()})
    checkpoint_metadata = serialize_best_models(hist14, summary_df, residuals_all)
    write_feature_schema(obs, hist14, daily_targets, best_df, checkpoint_metadata)
    write_model_14_meta(artifact14, summary14, feature_cols14, residuals14)
    write_intraday_rolling_schema(rolling_features, rolling_overall)
    write_qc_report(obs, daily, quality, consistency, raw_missing, interim_missing, live_missing_before)
    write_model_comparison_report(best_df, feature_df)
    write_operational_rules(best_df)
    write_model_14_report(
        summary14,
        ranking14 if not ranking14.empty else pd.DataFrame(),
        summary12[summary12["forecast_hour_local"] == 12].iloc[0],
    )
    write_intraday_rolling_report(
        rolling_overall,
        rolling_hourly,
        summary12[summary12["forecast_hour_local"] == 12].iloc[0],
        summary14.iloc[0],
    )
    write_peak_detection_rules()

    recent_obs = recent_iem_to_obs()
    canonical_map_df = build_canonical_input_map(obs, daily, hist14, recent_obs)
    assert_required_inputs(canonical_map_df)
    contracts = build_data_contracts()
    coverage_tables = build_coverage_audit(obs, hist14)
    violations, fallbacks, quarantine = build_contract_and_fallback_logs(
        canonical_map_df,
        coverage_tables,
        daily,
        hist14,
    )
    write_contract_outputs(
        canonical_map_df,
        contracts,
        coverage_tables,
        violations,
        fallbacks,
        quarantine,
    )

    current_local_dt = now_local_dt()
    live_today_status = summarize_live_obs_status(recent_obs, current_local_dt.date())
    if live_today_status["status"] != "fresh_today_data":
        write_live_status_only(live_today_status, current_local_dt)
        print(f"Published LTAC expected outputs with live status: {live_today_status['status']}.")
        return

    effective_local_dt = latest_available_local_datetime(recent_obs)
    try:
        result = forecast_for_datetime(effective_local_dt)
    except ModelInferenceError as exc:
        write_inference_status_only(
            exc.status,
            exc.reason,
            effective_local_dt,
            audit_trail={
                "checkpoint_hour_local": exc.checkpoint_hour,
                "artifact_path": str(exc.artifact_path) if exc.artifact_path else None,
                "failure_details": exc.details,
                "inference_path": "serialized_checkpoint_artifact",
                "fallback_used": False,
                "live_data_status": "fresh_today_data",
            },
            artifact_path=str(exc.artifact_path) if exc.artifact_path else None,
        )
        print(f"Published LTAC outputs with inference status: {exc.status}.")
        return
    write_live_inputs(result, effective_local_dt, recent_obs)
    write_latest_forecast(result, effective_local_dt)
    write_operational_log(result, effective_local_dt)
    if isinstance(result, OperationalForecast):
        write_rolling_log(result)

    print("Published LTAC expected outputs.")


if __name__ == "__main__":
    main()
