from __future__ import annotations

import pickle
from typing import Dict

import numpy as np
import pandas as pd

from scripts.ltac_publish_expected_outputs_tables import full_feature_list
from scripts.ltac_publish_paths import CHECKPOINT_MODELS_DIR
from scripts.ltac_today_nowcast import TARGET, model_factory


def serialize_best_models(
    hist: pd.DataFrame,
    summary_df: pd.DataFrame,
    residuals: Dict[object, np.ndarray],
    checkpoint_hours: tuple[int, ...],
) -> Dict[str, Dict[str, object]]:
    metadata: Dict[str, Dict[str, object]] = {}
    for hour in checkpoint_hours:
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
