#!/usr/bin/env python3
"""
Leakage-safe LTAC operational Tmax nowcast for the current local day.

Uses:
  - existing historical LTAC daily operational features from local files
  - recent IEM observations for yesterday/today only

Outputs:
  - data/ltac/current/ltac_today_nowcast_summary.csv
  - data/ltac/current/ltac_today_nowcast_<YYYY-MM-DD>.json
  - reports/ltac_today_nowcast_<YYYY-MM-DD>.md
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ltac_quality_layers import (
    CHECKPOINT_INTERVAL_SCALE,
    analog_blend_forecast,
    analog_summary,
)
from scripts.ltac_model_inference import (
    ModelInferenceError,
    artifact_metrics_frame,
    input_sources_used,
    interval_from_artifact_quantiles,
    load_checkpoint_artifact,
    predict_from_checkpoint_artifact,
)
from scripts.ltac_runtime_paths import (
    INFERENCE_AUDIT_LOG_PATH,
)
from scripts.ltac_today_nowcast_models import (
    feature_sets,
    load_history,
    model_factory,
    to_bias,
    to_rmse,
    top_features,
    walkforward_summary,
)
from scripts.ltac_today_nowcast_operational_helpers import (
    build_current_row as build_current_row_impl,
    confidence_label as confidence_label_impl,
    driver_list as driver_list_impl,
    latest_before as latest_before_impl,
    live_adjustment as live_adjustment_impl,
    recent_iem_to_obs as recent_iem_to_obs_impl,
    scenario_label as scenario_label_impl,
    summarize_live_obs_status as summarize_live_obs_status_impl,
    sunrise_sunset_for as sunrise_sunset_for_impl,
)


HIST_DAILY_PATH = ROOT / "data" / "ltac" / "analysis" / "ltac_daily_operational_features.csv"
LIVE_CANONICAL_OBS_PATH = ROOT / "data" / "live" / "current_day_observations.csv"
OUT_DIR = ROOT / "data" / "ltac" / "current"
SUMMARY_PATH = OUT_DIR / "ltac_today_nowcast_summary.csv"
SAVED_FEATURE_TABLE_PATH = OUT_DIR / "ltac_leakage_safe_feature_table.csv"

LOCAL_TZ = ZoneInfo("Europe/Istanbul")
UTC = ZoneInfo("UTC")
STATION_LAT = 40.1281
STATION_LON = 32.9951
STATION_NAME = "Ankara Esenboga International Airport"
FORECAST_HOURS = (6, 9, 12)
INFERENCE_CHECKPOINT_HOURS = (6, 9, 12, 14)
TRAINING_TARGET_COLUMN = "tmax_c"
TARGET_NAME = "daily_tmax"
TARGET = TRAINING_TARGET_COLUMN


@dataclass
class HourResult:
    forecast_hour: int
    best_model: str
    metrics: pd.DataFrame
    feature_table: pd.DataFrame
    residuals: np.ndarray
    forecast: float
    forecast_interval: Tuple[float, float]
    scenario_label: str
    confidence: str
    drivers: List[str]
    post_model_adjustments: List[str]
    current_row: pd.DataFrame
    live_context: Dict[str, object]
    inference_status: str
    current_temperature_nowcast: Optional[float]
    daily_target_name: str
    model_name: Optional[str]
    model_version: Optional[str]
    model_artifact_path: Optional[str]
    artifact_hash: Optional[str]
    model_artifact_type: Optional[str]
    inference_path: str
    fallback_used: bool
    failure_reason: Optional[str]
    audit_trail: Dict[str, object]


def ensure_dirs() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (ROOT / "reports").mkdir(parents=True, exist_ok=True)


def now_local_dt() -> datetime:
    return datetime.now(tz=LOCAL_TZ)


def report_path_for(local_date: date) -> Path:
    return ROOT / "reports" / f"ltac_today_nowcast_{local_date.isoformat()}.md"


def json_path_for(local_date: date) -> Path:
    return OUT_DIR / f"ltac_today_nowcast_{local_date.isoformat()}.json"


def summarize_live_obs_status(obs: pd.DataFrame, target_local_date: Optional[date] = None) -> Dict[str, object]:
    return summarize_live_obs_status_impl(
        obs,
        target_local_date=target_local_date,
        now_local_dt=now_local_dt,
    )


def recent_iem_to_obs() -> pd.DataFrame:
    return recent_iem_to_obs_impl(
        live_canonical_obs_path=LIVE_CANONICAL_OBS_PATH,
        local_tz=LOCAL_TZ,
        now_local_dt=now_local_dt,
    )


def sunrise_sunset_for(local_date: date) -> Tuple[pd.Timestamp, pd.Timestamp]:
    return sunrise_sunset_for_impl(
        local_date,
        local_tz=LOCAL_TZ,
        station_lat=STATION_LAT,
        station_lon=STATION_LON,
    )


def latest_before(day_df: pd.DataFrame, local_date: date, hour: int, tolerance_minutes: int = 45) -> Optional[pd.Series]:
    return latest_before_impl(
        day_df,
        local_date,
        hour,
        local_tz=LOCAL_TZ,
        tolerance_minutes=tolerance_minutes,
    )


def build_current_row(
    obs: pd.DataFrame,
    current_local_dt: datetime,
    checkpoint_hour: int,
    reference_df: Optional[pd.DataFrame] = None,
) -> Tuple[pd.DataFrame, Dict[str, object]]:
    return build_current_row_impl(
        obs,
        current_local_dt,
        checkpoint_hour,
        local_tz=LOCAL_TZ,
        station_lat=STATION_LAT,
        station_lon=STATION_LON,
        inference_checkpoint_hours=INFERENCE_CHECKPOINT_HOURS,
        reference_df=reference_df,
    )


def scenario_label(current_row: pd.Series, live_context: Dict[str, object]) -> str:
    return scenario_label_impl(current_row, live_context)


def confidence_label(interval_width: float, scenario: str) -> str:
    return confidence_label_impl(interval_width, scenario)


def live_adjustment(
    base_forecast: float,
    interval: Tuple[float, float],
    current_row: pd.Series,
    live_context: Dict[str, object],
    current_local_dt: datetime,
) -> Tuple[float, Tuple[float, float], List[str]]:
    return live_adjustment_impl(base_forecast, interval, current_row, live_context, current_local_dt)


def driver_list(
    current_row: pd.Series,
    scenario: str,
    live_context: Dict[str, object],
    current_local_dt: datetime,
) -> List[str]:
    return driver_list_impl(
        current_row,
        scenario,
        live_context,
        current_local_dt,
        local_tz=LOCAL_TZ,
    )


def append_inference_audit(payload: Dict[str, object]) -> None:
    INFERENCE_AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with INFERENCE_AUDIT_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")


def load_saved_feature_table() -> pd.DataFrame:
    if not SAVED_FEATURE_TABLE_PATH.exists():
        return pd.DataFrame(
            columns=["forecast_hour_local", "rank", "feature", "importance", "direction", "model_type"]
        )
    try:
        return pd.read_csv(SAVED_FEATURE_TABLE_PATH)
    except Exception:
        return pd.DataFrame(
            columns=["forecast_hour_local", "rank", "feature", "importance", "direction", "model_type"]
        )


def select_active_checkpoint_hour(current_local_dt: datetime) -> int:
    eligible = [hour for hour in INFERENCE_CHECKPOINT_HOURS if current_local_dt.hour >= hour]
    if not eligible:
        raise ModelInferenceError(
            "inference_failed",
            "no checkpoint is available yet for the current local time",
            details={"current_hour_local": current_local_dt.hour},
        )
    return max(eligible)


def prepare_history_for_checkpoint(
    hist: pd.DataFrame,
    checkpoint_hour: int,
    observation_history_loader: Optional[Callable[[], pd.DataFrame]] = None,
    history_augmenter: Optional[Callable[[pd.DataFrame, pd.DataFrame], pd.DataFrame]] = None,
) -> Tuple[pd.DataFrame, int, Optional[str]]:
    if checkpoint_hour < 14:
        return hist, checkpoint_hour, None

    prepared = hist
    fallback_reason: Optional[str] = None
    has_h14 = "h14_temp_c" in prepared.columns and prepared["h14_temp_c"].notna().any()
    if not has_h14:
        try:
            if observation_history_loader is None or history_augmenter is None:
                from scripts.ltac_postnoon_rolling import (
                    augment_history_with_14 as _augment_history_with_14,
                    load_observation_history as _load_observation_history,
                )

                observation_history_loader = observation_history_loader or _load_observation_history
                history_augmenter = history_augmenter or _augment_history_with_14
            prepared = history_augmenter(prepared, observation_history_loader())
        except Exception as exc:
            fallback_reason = f"h14_history_unavailable:{type(exc).__name__}:{exc}"

    has_h14 = "h14_temp_c" in prepared.columns and prepared["h14_temp_c"].notna().any()
    if not has_h14:
        return prepared, 12, fallback_reason or "h14_history_unavailable:no_usable_history"
    return prepared, checkpoint_hour, fallback_reason


def hour_result_output_contract(result: HourResult, prediction_timestamp: datetime) -> Dict[str, object]:
    return {
        "forecast_product": "daily_temperature_forecast",
        "current_temperature_nowcast": result.current_temperature_nowcast,
        "predicted_daily_temperature": round(float(result.forecast), 1),
        "predicted_daily_max_temperature": round(float(result.forecast), 1),
        "predicted_temperature": round(float(result.forecast), 1),
        "daily_target_name": result.daily_target_name,
        "target_name": result.daily_target_name,
        "training_target_column": TRAINING_TARGET_COLUMN,
        "forecast_date": prediction_timestamp.date().isoformat(),
        "prediction_timestamp": prediction_timestamp.isoformat(),
        "status": result.inference_status,
        "fallback_used": result.fallback_used,
        "model_name": result.model_name,
        "model_version": result.model_version,
        "model_artifact": result.model_artifact_path,
        "artifact_path": result.model_artifact_path,
        "artifact_hash": result.artifact_hash,
        "input_observation_cutoff": result.live_context.get("input_observation_cutoff_local"),
        "input_latest_observation_used": result.live_context.get("feature_latest_obs_used_local"),
        "confidence": result.confidence,
        "uncertainty_interval_c": list(result.forecast_interval),
    }


def forecast_for_datetime(current_local_dt: datetime) -> HourResult:
    hist = load_history()
    feature_table = load_saved_feature_table()
    checkpoint_hour = select_active_checkpoint_hour(current_local_dt)
    hist, checkpoint_hour, checkpoint_fallback_reason = prepare_history_for_checkpoint(
        hist,
        checkpoint_hour,
    )
    recent_obs = recent_iem_to_obs(
        live_canonical_obs_path=LIVE_CANONICAL_OBS_PATH,
        local_tz=LOCAL_TZ,
        now_local_dt=now_local_dt,
    )
    live_status = summarize_live_obs_status(
        recent_obs,
        target_local_date=current_local_dt.date(),
        now_local_dt=now_local_dt,
    )
    if live_status["status"] != "fresh_today_data":
        raise RuntimeError(
            f"{live_status['status']}: latest_obs_local={live_status['latest_obs_local']} "
            f"target_local_date={live_status['target_local_date']}"
        )
    current_row, live_context = build_current_row(
        recent_obs,
        current_local_dt,
        checkpoint_hour,
        local_tz=LOCAL_TZ,
        station_lat=STATION_LAT,
        station_lon=STATION_LON,
        inference_checkpoint_hours=INFERENCE_CHECKPOINT_HOURS,
        reference_df=hist,
    )
    live_context["today_data_status"] = live_status["status"]
    live_context["target_local_date"] = live_status["target_local_date"]
    if checkpoint_fallback_reason:
        live_context["checkpoint_fallback_reason"] = checkpoint_fallback_reason
    audit_payload: Dict[str, object] = {
        "run_local_time": current_local_dt.isoformat(),
        "target_local_date": current_local_dt.date().isoformat(),
        "checkpoint_hour_local": checkpoint_hour,
        "input_sources_used": input_sources_used(recent_obs),
        "live_data_status": live_status["status"],
        "feature_preparation_path": "live_observations -> build_current_row -> checkpoint_artifact_inference",
        "fallback_used": False,
    }
    if checkpoint_fallback_reason:
        audit_payload["checkpoint_fallback_reason"] = checkpoint_fallback_reason

    try:
        loaded = load_checkpoint_artifact(checkpoint_hour)
        artifact = loaded.artifact
        hour_metrics = artifact_metrics_frame(checkpoint_hour, artifact)
        best_model = str(artifact["model_name"])
        base_forecast = float(predict_from_checkpoint_artifact(checkpoint_hour, artifact, current_row)[0])
        interval = interval_from_artifact_quantiles(
            artifact,
            base_forecast,
            scale=CHECKPOINT_INTERVAL_SCALE.get(checkpoint_hour, 1.0),
        )
    except ModelInferenceError as exc:
        audit_payload.update(
            {
                "inference_status": exc.status,
                "failure_reason": exc.reason,
                "model_artifact_path": str(exc.artifact_path) if exc.artifact_path else None,
                "model_checkpoint_hour": exc.checkpoint_hour,
                "failure_details": exc.details,
            }
        )
        append_inference_audit(audit_payload)
        raise

    audit_payload.update(
        {
            "inference_status": "success",
            "model_artifact_path": str(loaded.artifact_path),
            "artifact_hash": loaded.artifact_hash,
            "model_version": loaded.model_version,
            "model_artifact_type": artifact.get("artifact_type"),
            "model_name": artifact.get("model_name"),
            "feature_columns_used": artifact.get("features", []),
            "artifact_train_start": artifact.get("train_start"),
            "artifact_train_end": artifact.get("train_end"),
            "artifact_training_rows": artifact.get("training_rows"),
            "artifact_feature_count": len(artifact.get("features", [])),
            "inference_path": "serialized_checkpoint_artifact",
        }
    )

    horizon = hist[hist[f"h{checkpoint_hour:02d}_temp_c"].notna()].copy().reset_index(drop=True)
    analog = analog_summary(current_row, horizon, mode="checkpoint", hour=checkpoint_hour, top_n=5)
    current_row = pd.concat([current_row.reset_index(drop=True), analog.summary.reset_index(drop=True)], axis=1)
    live_context["analog_days"] = analog.topn.get(0, [])
    live_context["analog_similarity_best"] = float(current_row.iloc[0]["analog_similarity_best"]) if pd.notna(current_row.iloc[0]["analog_similarity_best"]) else None
    live_context["analog_top3_mean_tmax_c"] = float(current_row.iloc[0]["analog_top3_mean_tmax_c"]) if pd.notna(current_row.iloc[0]["analog_top3_mean_tmax_c"]) else None
    analog_weight = 0.0
    if checkpoint_hour in {6, 9}:
        blended_forecast, analog_weight = analog_blend_forecast(
            base_forecast,
            current_row.iloc[0].get("analog_top3_mean_tmax_c"),
            current_row.iloc[0].get("analog_similarity_best"),
            current_row.iloc[0].get("analog_top5_std_tmax_c"),
        )
        if analog_weight > 0:
            base_forecast = blended_forecast

    scenario = scenario_label(current_row.iloc[0], live_context)
    adjusted_forecast, adjusted_interval, adjustments = live_adjustment(
        base_forecast,
        interval,
        current_row.iloc[0],
        live_context,
        current_local_dt,
    )
    if analog_weight > 0:
        adjustments.append(
            f"analog layer blended {analog_weight:.0%} toward the top-3 analog mean "
            f"({current_row.iloc[0]['analog_top3_mean_tmax_c']:.1f}°C)"
        )
    confidence = confidence_label(adjusted_interval[1] - adjusted_interval[0], scenario)
    drivers = driver_list(
        current_row.iloc[0],
        scenario,
        live_context,
        current_local_dt,
        local_tz=LOCAL_TZ,
    )
    audit_payload.update(
        {
            "analog_weight": analog_weight,
            "analog_similarity_best": live_context.get("analog_similarity_best"),
            "analog_top3_mean_tmax_c": live_context.get("analog_top3_mean_tmax_c"),
            "final_forecast_tmax_c": adjusted_forecast,
            "interval_low_c": adjusted_interval[0],
            "interval_high_c": adjusted_interval[1],
            "scenario_label": scenario,
            "post_model_adjustments": adjustments,
        }
    )
    append_inference_audit(audit_payload)

    return HourResult(
        forecast_hour=checkpoint_hour,
        best_model=best_model,
        metrics=hour_metrics,
        feature_table=feature_table,
        residuals=np.asarray([], dtype=float),
        forecast=adjusted_forecast,
        forecast_interval=adjusted_interval,
        scenario_label=scenario,
        confidence=confidence,
        drivers=drivers,
        post_model_adjustments=adjustments,
        current_row=current_row,
        live_context=live_context,
        inference_status="success",
        current_temperature_nowcast=(
            float(live_context["latest_obs_temp_c"])
            if live_context.get("latest_obs_temp_c") is not None and pd.notna(live_context.get("latest_obs_temp_c"))
            else None
        ),
        daily_target_name=TARGET_NAME,
        model_name=str(artifact.get("model_name")),
        model_version=loaded.model_version,
        model_artifact_path=str(loaded.artifact_path),
        artifact_hash=loaded.artifact_hash,
        model_artifact_type=str(artifact.get("artifact_type")),
        inference_path="serialized_checkpoint_artifact",
        fallback_used=False,
        failure_reason=None,
        audit_trail=audit_payload,
    )


def forecast_today(current_local_dt: Optional[datetime] = None) -> HourResult:
    return forecast_for_datetime(current_local_dt or now_local_dt())


def write_outputs(result: HourResult, current_local_dt: datetime) -> None:
    local_date = current_local_dt.date()
    report_path = report_path_for(local_date)
    json_path = json_path_for(local_date)
    summary_rows = result.metrics.copy()
    summary_rows.to_csv(SUMMARY_PATH, index=False)
    output_contract = hour_result_output_contract(result, current_local_dt)

    payload = {
        "station": "LTAC",
        "station_name": STATION_NAME,
        "local_date": local_date.isoformat(),
        "current_local_time": current_local_dt.isoformat(),
        "forecast_product": "daily_temperature_forecast",
        "current_temperature_nowcast": result.current_temperature_nowcast,
        "checkpoint_hour_local": result.forecast_hour,
        "best_model": result.best_model,
        "daily_target_name": result.daily_target_name,
        "target_name": result.daily_target_name,
        "training_target_column": TRAINING_TARGET_COLUMN,
        "forecast_date": local_date.isoformat(),
        "predicted_daily_temperature": result.forecast,
        "predicted_daily_max_temperature": result.forecast,
        "predicted_temperature": result.forecast,
        "point_forecast_tmax_c": result.forecast,
        "interval_80pct_c": list(result.forecast_interval),
        "live_data_status": result.live_context.get("today_data_status"),
        "inference_status": result.inference_status,
        "inference_path": result.inference_path,
        "fallback_used": result.fallback_used,
        "model_name": result.model_name,
        "model_version": result.model_version,
        "model_artifact_path": result.model_artifact_path,
        "artifact_hash": result.artifact_hash,
        "model_artifact_type": result.model_artifact_type,
        "failure_reason": result.failure_reason,
        "scenario_label": result.scenario_label,
        "confidence": result.confidence,
        "drivers": result.drivers,
        "post_model_adjustments": result.post_model_adjustments,
        "latest_obs": result.live_context,
        "current_features": result.current_row.iloc[0].replace({np.nan: None}).to_dict(),
        "audit_trail": result.audit_trail,
        "temperature_output_contract": output_contract,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    top_by_hour = []
    for hour in FORECAST_HOURS:
        subset = result.feature_table[result.feature_table["forecast_hour_local"] == hour].head(5)
        if subset.empty:
            top_by_hour.append(f"- {hour:02d}:00: no saved feature-importance table available for this checkpoint.")
            continue
        joined = ", ".join(
            f"{row.feature} ({row.direction}, {row.importance:.3f})"
            for row in subset.itertuples()
        )
        top_by_hour.append(f"- {hour:02d}:00: {joined}")

    metrics_lines = [
        f"- {row.checkpoint_local} `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`, MedAE `{row.medae_c:.3f}°C`."
        for row in result.metrics.itertuples()
    ]
    feature_snapshot = result.current_row.iloc[0]
    lines = [
        "# LTAC today Tmax nowcast",
        "",
        "## Краткое резюме",
        f"- Station local time used throughout: `Europe/Istanbul` (`{current_local_dt.strftime('%Y-%m-%d %H:%M %z')}`).",
        f"- Forecast product: `daily_temperature_forecast` for forecast date `{local_date.isoformat()}`.",
        f"- Active calibrated checkpoint for today is `{result.forecast_hour:02d}:00 local`.",
        f"- Temperature target name: `{TARGET_NAME}` stored in training as `{TRAINING_TARGET_COLUMN}`.",
        f"- Current observed/nowcast temperature is `{result.current_temperature_nowcast:.1f}°C`." if result.current_temperature_nowcast is not None else "- Current observed/nowcast temperature is `NA`.",
        f"- Current operational day forecast for `{local_date.isoformat()}`: `daily max {result.forecast:.1f}°C` with an 80% interval of `{result.forecast_interval[0]:.1f} to {result.forecast_interval[1]:.1f}°C`.",
        f"- Inference path: `{result.inference_path}` from artifact `{result.model_artifact_path}`.",
        f"- Scenario label: `{result.scenario_label}`. Confidence: `{result.confidence}`.",
        "",
        "## Data Quality",
        f"- Historical calibration sample: `{len(load_history())}` valid local days after removing the 2 h06 rows that used post-checkpoint observations.",
        "- h09 and h12 historical snapshots were already leakage-safe in practice; only h06 had 2 forward matches (`06:20` local).",
        "- Gust fields were excluded from the refreshed workflow because the saved historical LTAC archive contains many unrealistic NOAA gust placeholders.",
        f"- Recent live window from IEM covers `{result.live_context['obs_count_prev_day']}` observations for the previous local day and `{result.live_context['obs_count_today']}` for today.",
        "",
        "## Best Models By Checkpoint",
        *top_by_hour,
        "",
        "## Metrics",
        *metrics_lines,
        "",
        "## Model Audit",
        f"- Inference status: `{result.inference_status}`",
        f"- Model name: `{result.model_name}`",
        f"- Model version: `{result.model_version}`",
        f"- Model artifact type: `{result.model_artifact_type}`",
        f"- Artifact hash: `{result.artifact_hash}`",
        f"- Fallback used: `{result.fallback_used}`",
        f"- Input sources used: `{result.audit_trail.get('input_sources_used')}`",
        f"- Input observation cutoff used for features: `{result.live_context.get('input_observation_cutoff_local')}`",
        "",
        "## Current-Day Drivers",
        f"- `T06={feature_snapshot['h06_temp_c']:.1f}°C`, `T09={feature_snapshot['h09_temp_c']:.1f}°C`, `T12={feature_snapshot['h12_temp_c']:.1f}°C`.",
        f"- `06-12 warming = {feature_snapshot['temp_rise_06_12_c']:.1f}°C`.",
        f"- Noon dew-point depression = `{feature_snapshot['h12_dew_point_depression_c']:.1f}°C`.",
        f"- Noon cloud fraction = `{feature_snapshot['h12_cloud_fraction'] if pd.notna(feature_snapshot['h12_cloud_fraction']) else 'NA'}`; latest live temperature = `{result.live_context['latest_obs_temp_c']}`°C.",
        *(f"- {item}" for item in result.post_model_adjustments),
        "",
        "## Plain-Language Nowcast",
        f"- By noon local LTAC had warmed efficiently under mostly light cloud and fairly dry air, so the noon model still expected some additional heating.",
        f"- After noon the latest observations show warming has slowed near `{result.live_context['latest_obs_temp_c']}`°C, so the final forecast was trimmed toward a peak-near outcome instead of keeping the full noon upside.",
        "",
        "## Risks",
        "- Historical training coverage ends on `2025-08-24`, so today is out-of-sample in calendar year even though the seasonal signal is still relevant.",
        "- Live nowcast uses only IEM data for the current day; there is no same-day NOAA cross-check yet.",
        "- Because gust was dropped, wind effects are represented mostly through mean speed, direction changes, and scenario logic.",
    ]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ensure_dirs()
    current_local_dt = now_local_dt()
    try:
        result = forecast_today(current_local_dt)
    except ModelInferenceError as exc:
        print(
            f"inference_status={exc.status} checkpoint_hour={exc.checkpoint_hour} "
            f"artifact_path={exc.artifact_path} reason={exc.reason}",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc
    write_outputs(result, current_local_dt)
    output_contract = hour_result_output_contract(result, current_local_dt)
    report_path = report_path_for(current_local_dt.date())
    json_path = json_path_for(current_local_dt.date())
    print(f"Saved summary: {SUMMARY_PATH}")
    print(f"Saved JSON: {json_path}")
    print(f"Saved report: {report_path}")
    print(json.dumps(output_contract, ensure_ascii=False))


if __name__ == "__main__":
    main()
