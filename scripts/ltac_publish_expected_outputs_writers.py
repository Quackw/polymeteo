from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from scripts.ltac_runtime_paths import (
    MODELS_METADATA_DIR,
    REPORTS_ANALYSIS_DIR,
    REPORTS_DATA_QUALITY_DIR,
    REPORTS_OPERATIONAL_DIR,
)
from scripts.ltac_publish_expected_outputs_reports import (
    intraday_rolling_report_text,
    model_14_report_text,
    model_comparison_report_text,
    operational_rules_text,
    peak_detection_rules_text,
)


def write_feature_schema(
    obs: pd.DataFrame,
    hist: pd.DataFrame,
    daily_targets: pd.DataFrame,
    best_models_df: pd.DataFrame,
    checkpoint_metadata: Dict[str, Dict[str, object]],
    checkpoint_hours: tuple[int, ...],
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
        "forecast_checkpoints": [f"{hour:02d}:00" for hour in checkpoint_hours],
        "observations_schema": obs.columns.tolist(),
        "daily_targets_schema": daily_targets.columns.tolist(),
        "feature_tables": {
            f"{hour:02d}:00": checkpoint_metadata[f"{hour:02d}"]["features"]
            for hour in checkpoint_hours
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


def write_model_comparison_report(best_models_df: pd.DataFrame, feature_df: pd.DataFrame, checkpoint_hours: tuple[int, ...]) -> None:
    (REPORTS_ANALYSIS_DIR / "ltac_model_comparison.md").write_text(
        model_comparison_report_text(best_models_df, feature_df, checkpoint_hours),
        encoding="utf-8",
    )


def write_operational_rules(best_models_df: pd.DataFrame) -> None:
    (REPORTS_OPERATIONAL_DIR / "ltac_operational_rules.yaml").write_text(
        operational_rules_text(best_models_df),
        encoding="utf-8",
    )


def write_model_14_report(
    summary14: pd.DataFrame,
    learned_ranking_14: pd.DataFrame,
    best_12_row: pd.Series,
) -> None:
    (REPORTS_ANALYSIS_DIR / "ltac_model_14_comparison.md").write_text(
        model_14_report_text(summary14, learned_ranking_14, best_12_row),
        encoding="utf-8",
    )


def write_intraday_rolling_report(
    rolling_overall: pd.DataFrame,
    rolling_hourly: pd.DataFrame,
    best_12_row: pd.Series,
    best_14_row: pd.Series,
) -> None:
    (REPORTS_ANALYSIS_DIR / "ltac_intraday_rolling_evaluation.md").write_text(
        intraday_rolling_report_text(rolling_overall, rolling_hourly, best_12_row, best_14_row),
        encoding="utf-8",
    )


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
    (REPORTS_OPERATIONAL_DIR / "peak_detection_rules.yaml").write_text(
        peak_detection_rules_text(),
        encoding="utf-8",
    )
