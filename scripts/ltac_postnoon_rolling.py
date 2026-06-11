#!/usr/bin/env python3
"""
LTAC 14:00 checkpoint and post-noon rolling updater.

This module keeps the existing 06/09/12 workflow intact and adds:
  - a dedicated 14:00 local checkpoint
  - one universal post-noon updater for hourly refreshes after 12:00
  - a simple peak-detection layer for late-day operational trimming
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from scripts.ltac_today_nowcast import (
    LOCAL_TZ,
    TARGET,
    build_current_row,
    confidence_label,
    feature_sets as checkpoint_feature_sets_12,
    forecast_for_datetime,
    load_history,
    model_factory,
    recent_iem_to_obs,
    sunrise_sunset_for,
    to_bias,
    to_rmse,
)
from scripts.ltac_quality_layers import (
    CHECKPOINT_INTERVAL_SCALE,
    ROLLING_INTERVAL_SCALE,
    analog_summary,
    augment_checkpoint_history,
    augment_rolling_frame,
    predicted_peak_stage,
    scaled_interval_from_residuals,
)
from scripts.ltac_postnoon_snapshots import circular_diff_deg, latest_before_timestamp, load_observation_history, snapshot_payload, weather_contains
from scripts.ltac_postnoon_modeling import (
    POSTNOON_UPDATE_HOURS,
    augment_history_with_14,
    build_intraday_rolling_dataset,
    evaluate_hour_14,
    evaluate_intraday_rolling,
    feature_set_14,
    fit_checkpoint_artifact,
    fit_rolling_artifact,
    learned_feature_ranking,
    predict_checkpoint_artifact,
    predict_rolling_artifact,
    rolling_feature_columns,
)
from scripts.ltac_postnoon_operational_helpers import (
    apply_postnoon_adjustments as apply_postnoon_adjustments_impl,
    build_current_14_row as build_current_14_row_impl,
    build_current_rolling_row as build_current_rolling_row_impl,
    build_driver_list as build_driver_list_impl,
    interval_from_residuals as interval_from_residuals_impl,
    peak_detection as peak_detection_impl,
    postnoon_scenario_label as postnoon_scenario_label_impl,
)


ROOT = Path(__file__).resolve().parents[1]
OBS_HISTORY_PATH = ROOT / "data" / "ltac" / "processed" / "ltac_observations_clean.csv"


@dataclass
class OperationalForecast:
    as_of_local: datetime
    mode: str
    base_checkpoint_hour: int
    checkpoint_model: str
    checkpoint_forecast_c: float
    rolling_model: Optional[str]
    rolling_forecast_c: Optional[float]
    final_forecast_c: float
    interval_low_c: float
    interval_high_c: float
    scenario_label: str
    confidence: str
    peak_state: str
    peak_near: bool
    peak_reasons: List[str]
    drivers: List[str]
    adjustments: List[str]
    checkpoint_row: pd.DataFrame
    rolling_row: Optional[pd.DataFrame]
    live_context: Dict[str, object]

def build_current_14_row(
    recent_obs: pd.DataFrame,
    current_local_dt: datetime,
    current_row_12: pd.DataFrame,
) -> pd.DataFrame:
    return build_current_14_row_impl(
        recent_obs,
        current_local_dt,
        current_row_12,
        local_tz=LOCAL_TZ,
        latest_before_timestamp=latest_before_timestamp,
        snapshot_payload=snapshot_payload,
        circular_diff_deg=circular_diff_deg,
        augment_checkpoint_history=augment_checkpoint_history,
    )


def build_current_rolling_row(
    recent_obs: pd.DataFrame,
    current_local_dt: datetime,
    checkpoint_row_14: pd.DataFrame,
) -> Tuple[Optional[pd.DataFrame], Dict[str, object]]:
    return build_current_rolling_row_impl(
        recent_obs,
        current_local_dt,
        checkpoint_row_14,
        local_tz=LOCAL_TZ,
        sunrise_sunset_for=sunrise_sunset_for,
        weather_contains=weather_contains,
        circular_diff_deg=circular_diff_deg,
        augment_rolling_frame=augment_rolling_frame,
    )


def interval_from_residuals(
    residuals: np.ndarray,
    base_forecast: float,
    *,
    scale: float = 1.0,
) -> Tuple[float, float]:
    return interval_from_residuals_impl(
        residuals,
        base_forecast,
        scale=scale,
        scaled_interval_from_residuals=scaled_interval_from_residuals,
    )


def postnoon_scenario_label(rolling_row: pd.Series, checkpoint_row: pd.Series) -> str:
    return postnoon_scenario_label_impl(rolling_row, checkpoint_row)


def peak_detection(
    rolling_row: pd.Series,
    current_local_dt: datetime,
    forecast_c: float,
) -> Tuple[str, bool, List[str]]:
    return peak_detection_impl(
        rolling_row,
        current_local_dt,
        forecast_c,
        predicted_peak_stage=predicted_peak_stage,
    )


def apply_postnoon_adjustments(
    forecast_c: float,
    interval: Tuple[float, float],
    rolling_row: pd.Series,
    current_local_dt: datetime,
    peak_state: str,
    peak_near: bool,
    peak_reasons: List[str],
) -> Tuple[float, Tuple[float, float], List[str]]:
    return apply_postnoon_adjustments_impl(
        forecast_c,
        interval,
        rolling_row,
        current_local_dt,
        peak_state,
        peak_near,
        peak_reasons,
    )


def build_driver_list(
    checkpoint_forecast_c: float,
    rolling_forecast_c: Optional[float],
    checkpoint_row: pd.Series,
    rolling_row: Optional[pd.Series],
    scenario: str,
) -> List[str]:
    return build_driver_list_impl(
        checkpoint_forecast_c,
        rolling_forecast_c,
        checkpoint_row,
        rolling_row,
        scenario,
    )


def operational_forecast(
    current_local_dt: datetime,
    hist14: pd.DataFrame,
    summary12: pd.DataFrame,
    residuals12: Dict[Tuple[int, str], np.ndarray],
    fitted_models12: Dict[Tuple[int, str], object],
    active_features12: Dict[int, List[str]],
    summary14: pd.DataFrame,
    residuals14: Dict[str, np.ndarray],
    artifact14: Dict[str, object],
    rolling_summary: pd.DataFrame,
    rolling_hourly: pd.DataFrame,
    rolling_residuals: Dict[str, np.ndarray],
    rolling_artifact: Dict[str, object],
    rolling_feature_cols: List[str],
    rolling_df: pd.DataFrame,
) -> OperationalForecast:
    base_result = forecast_for_datetime(current_local_dt)
    recent_obs = recent_iem_to_obs()
    live_context: Dict[str, object] = dict(base_result.live_context)
    checkpoint_row_14 = build_current_14_row(recent_obs, current_local_dt, base_result.current_row)

    checkpoint_row = checkpoint_row_14.iloc[0]
    checkpoint_model = str(summary14.iloc[0]["model"]) if current_local_dt.hour >= 14 else base_result.best_model
    checkpoint_forecast_c = base_result.forecast
    checkpoint_interval = base_result.forecast_interval

    if current_local_dt.hour >= 14 and pd.notna(checkpoint_row.get("h14_temp_c")):
        checkpoint_row_14 = checkpoint_row_14.drop(
            columns=[col for col in checkpoint_row_14.columns if str(col).startswith("analog_")],
            errors="ignore",
        )
        checkpoint_forecast_c = float(predict_checkpoint_artifact(artifact14, checkpoint_row_14)[0])
        checkpoint_interval = interval_from_residuals(
            residuals14[checkpoint_model],
            checkpoint_forecast_c,
            scale=CHECKPOINT_INTERVAL_SCALE.get(14, 1.0),
        )
        checkpoint_analog = analog_summary(
            checkpoint_row_14,
            hist14[hist14["h14_temp_c"].notna()].copy().reset_index(drop=True),
            mode="checkpoint",
            hour=14,
            top_n=5,
        )
        checkpoint_row_14 = pd.concat([checkpoint_row_14.reset_index(drop=True), checkpoint_analog.summary.reset_index(drop=True)], axis=1)
        checkpoint_row = checkpoint_row_14.iloc[0]
        live_context["checkpoint_analog_days"] = checkpoint_analog.topn.get(0, [])

    rolling_row, rolling_live_context = build_current_rolling_row(recent_obs, current_local_dt, checkpoint_row_14)
    live_context.update(rolling_live_context)
    rolling_forecast_c: Optional[float] = None
    rolling_interval = checkpoint_interval
    rolling_model_name = str(rolling_artifact["model_name"])

    if rolling_row is not None and current_local_dt.hour >= 13:
        rolling_row = rolling_row.drop(
            columns=[col for col in rolling_row.columns if str(col).startswith("analog_")],
            errors="ignore",
        )
        rolling_row = augment_rolling_frame(rolling_row, reference_df=rolling_df)
        rolling_analog = analog_summary(
            rolling_row,
            rolling_df.copy().reset_index(drop=True),
            mode="rolling",
            top_n=5,
        )
        rolling_row = pd.concat([rolling_row.reset_index(drop=True), rolling_analog.summary.reset_index(drop=True)], axis=1)
        rolling_forecast_c = float(predict_rolling_artifact(rolling_artifact, rolling_row[rolling_feature_cols])[0])
        residual_key = rolling_model_name
        hour_subset = rolling_hourly[
            (rolling_hourly["model"] == rolling_model_name)
            & (rolling_hourly["update_hour_local"] == int(rolling_row.iloc[0]["update_hour_local"]))
        ]
        if hour_subset.empty:
            rolling_interval = interval_from_residuals(
                rolling_residuals[residual_key],
                rolling_forecast_c,
                scale=ROLLING_INTERVAL_SCALE,
            )
        else:
            rolling_interval = interval_from_residuals(
                rolling_residuals[residual_key],
                rolling_forecast_c,
                scale=ROLLING_INTERVAL_SCALE,
            )
        live_context["rolling_analog_days"] = rolling_analog.topn.get(0, [])

    mode = "checkpoint_only"
    base_forecast = checkpoint_forecast_c
    interval = checkpoint_interval
    if rolling_row is not None and rolling_forecast_c is not None and current_local_dt.hour >= 13:
        mode = "rolling_updater"
        base_forecast = rolling_forecast_c
        interval = rolling_interval

    rolling_series = rolling_row.iloc[0] if rolling_row is not None else None
    scenario = postnoon_scenario_label(rolling_series, checkpoint_row) if rolling_series is not None else base_result.scenario_label
    peak_state, peak_near, peak_reasons = peak_detection(rolling_series, current_local_dt, base_forecast) if rolling_series is not None else ("uncertain", False, [])
    final_forecast, final_interval, adjustments = apply_postnoon_adjustments(
        base_forecast,
        interval,
        rolling_series if rolling_series is not None else checkpoint_row,
        current_local_dt,
        peak_state,
        peak_near,
        peak_reasons,
    )
    drivers = build_driver_list(
        checkpoint_forecast_c,
        rolling_forecast_c,
        checkpoint_row,
        rolling_series,
        scenario,
    )
    confidence = confidence_label(final_interval[1] - final_interval[0], scenario)

    return OperationalForecast(
        as_of_local=current_local_dt,
        mode=mode,
        base_checkpoint_hour=14 if current_local_dt.hour >= 14 and pd.notna(checkpoint_row.get("h14_temp_c")) else base_result.forecast_hour,
        checkpoint_model=checkpoint_model,
        checkpoint_forecast_c=round(checkpoint_forecast_c, 1),
        rolling_model=rolling_model_name if rolling_forecast_c is not None else None,
        rolling_forecast_c=round(rolling_forecast_c, 1) if rolling_forecast_c is not None else None,
        final_forecast_c=final_forecast,
        interval_low_c=final_interval[0],
        interval_high_c=final_interval[1],
        scenario_label=scenario,
        confidence=confidence,
        peak_state=peak_state,
        peak_near=peak_near,
        peak_reasons=peak_reasons,
        drivers=drivers,
        adjustments=adjustments,
        checkpoint_row=checkpoint_row_14,
        rolling_row=rolling_row,
        live_context=live_context,
    )
