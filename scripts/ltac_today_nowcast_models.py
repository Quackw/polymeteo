from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from scripts.ltac_quality_layers import augment_checkpoint_history
from scripts.ltac_today_nowcast_features import feature_sets

ROOT = Path(__file__).resolve().parents[1]
HIST_DAILY_PATH = ROOT / "data" / "ltac" / "analysis" / "ltac_daily_operational_features.csv"
FORECAST_HOURS = (6, 9, 12)
TARGET = "tmax_c"


def to_rmse(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    return float(mean_squared_error(y_true, y_pred)) ** 0.5


def to_bias(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    y_true_arr = np.asarray(y_true)
    y_pred_arr = np.asarray(y_pred)
    return float(np.mean(y_pred_arr - y_true_arr))


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string):
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def circular_diff_deg(a: object, b: object) -> float:
    if pd.isna(a) or pd.isna(b):
        return np.nan
    return ((float(a) - float(b) + 180.0) % 360.0) - 180.0


def season_from_month(month: int) -> str:
    if month in {12, 1, 2}:
        return "winter"
    if month in {3, 4, 5}:
        return "spring"
    if month in {6, 7, 8}:
        return "summer"
    return "autumn"


def onehot_encoder() -> OneHotEncoder:
    try:
        return OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:
        return OneHotEncoder(handle_unknown="ignore", sparse=False)


def load_history() -> pd.DataFrame:
    df = pd.read_csv(HIST_DAILY_PATH)
    df["date_local"] = pd.to_datetime(df["date_local"]).dt.date
    for col in ["sunrise_dt", "sunset_dt"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    for hour in FORECAST_HOURS:
        ts_col = f"h{hour:02d}_matched_local_ts"
        if ts_col in df.columns:
            df[ts_col] = pd.to_datetime(df[ts_col], errors="coerce")

    bool_cols = [col for col in df.columns if col.endswith("_flag") or col in {"valid_tmax_day", "has_afternoon_observation"}]
    for col in bool_cols:
        df[col] = (
            df[col]
            .astype(str)
            .str.lower()
            .map({"true": True, "false": False})
            .fillna(False)
        )

    gust_cols = [col for col in df.columns if "gust" in col.lower()]
    for col in gust_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        df.loc[df[col] > 80, col] = np.nan

    # Strict no-future-data filter: remove days where a checkpoint feature was matched after the checkpoint.
    keep_mask = pd.Series(True, index=df.index)
    for hour in FORECAST_HOURS:
        ts_col = f"h{hour:02d}_matched_local_ts"
        if ts_col not in df.columns:
            continue
        matched = df[ts_col]
        mins_from_checkpoint = matched.dt.hour * 60 + matched.dt.minute - hour * 60
        keep_mask &= ~(matched.notna() & (mins_from_checkpoint > 0))

    df = df.loc[keep_mask].copy()
    df = df[df["valid_tmax_day"]].sort_values("date_local").reset_index(drop=True)
    reference = df.copy()
    for hour in FORECAST_HOURS:
        df = augment_checkpoint_history(df, hour, reference_df=reference)
    return df


def model_factory(numeric_cols: List[str], categorical_cols: List[str]) -> Dict[str, Pipeline]:
    cat = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", onehot_encoder()),
        ]
    )
    ridge = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), numeric_cols),
                        ("cat", cat, categorical_cols),
                    ]
                ),
            ),
            ("model", Ridge(alpha=1.0)),
        ]
    )
    forest = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", Pipeline([("imputer", SimpleImputer(strategy="median"))]), numeric_cols),
                        ("cat", cat, categorical_cols),
                    ]
                ),
            ),
            ("model", RandomForestRegressor(n_estimators=300, random_state=42, n_jobs=-1, min_samples_leaf=4)),
        ]
    )
    return {"ridge": ridge, "random_forest": forest}


def evaluate_baselines(train_df: pd.DataFrame, test_df: pd.DataFrame, hour: int) -> Dict[str, np.ndarray]:
    month_train = train_df.groupby("month")[TARGET].median()
    global_median = float(train_df[TARGET].median())
    monthly_clim = test_df["month"].map(month_train).fillna(global_median).to_numpy()
    persistence = test_df["prev_day_tmax_c"].fillna(global_median).to_numpy()

    anchor_col = f"h{hour:02d}_temp_c"
    residuals = train_df[TARGET] - train_df[anchor_col]
    residual_by_month = residuals.groupby(train_df["month"]).median()
    residual_global = float(residuals.median())
    hour_anchor = test_df[anchor_col] + test_df["month"].map(residual_by_month).fillna(residual_global)

    return {
        "monthly_climatology": monthly_clim,
        "persistence_prev_day": persistence,
        f"hour_anchor_h{hour:02d}": hour_anchor.to_numpy(),
    }


def walkforward_summary(daily: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[Tuple[int, str], np.ndarray], Dict[Tuple[int, str], Pipeline], Dict[int, List[str]]]:
    rows: List[Dict[str, object]] = []
    residual_map: Dict[Tuple[int, str], List[np.ndarray]] = {}
    fitted_models: Dict[Tuple[int, str], Pipeline] = {}
    active_features: Dict[int, List[str]] = {}
    tscv = TimeSeriesSplit(n_splits=5)

    for hour, feature_list in feature_sets().items():
        anchor_col = f"h{hour:02d}_temp_c"
        horizon = daily[daily[anchor_col].notna()].copy().reset_index(drop=True)
        features = [col for col in feature_list if col in horizon.columns and horizon[col].notna().any()]
        active_features[hour] = features
        numeric_cols = [col for col in features if pd.api.types.is_numeric_dtype(horizon[col])]
        categorical_cols = [col for col in features if col not in numeric_cols]
        models = model_factory(numeric_cols, categorical_cols)

        prediction_store: Dict[str, List[np.ndarray]] = {}
        truth_store: Dict[str, List[np.ndarray]] = {}
        for train_idx, test_idx in tscv.split(horizon):
            train_df = horizon.iloc[train_idx].copy()
            test_df = horizon.iloc[test_idx].copy()
            y_train = train_df[TARGET].to_numpy()
            y_test = test_df[TARGET].to_numpy()
            baselines = evaluate_baselines(train_df, test_df, hour)
            X_train = train_df[features]
            X_test = test_df[features]

            for name, pred in baselines.items():
                prediction_store.setdefault(name, []).append(pred)
                truth_store.setdefault(name, []).append(y_test)

            for name, pipeline in models.items():
                pipeline.fit(X_train, y_train)
                pred = pipeline.predict(X_test)
                prediction_store.setdefault(name, []).append(pred)
                truth_store.setdefault(name, []).append(y_test)

        for name, preds in prediction_store.items():
            y_true = np.concatenate(truth_store[name])
            y_pred = np.concatenate(preds)
            residual_map[(hour, name)] = y_true - y_pred
            rows.append(
                {
                    "forecast_hour_local": hour,
                    "model": name,
                    "n_predictions": int(len(y_true)),
                    "mae_c": round(float(mean_absolute_error(y_true, y_pred)), 4),
                    "rmse_c": round(to_rmse(y_true, y_pred), 4),
                    "bias_c": round(to_bias(y_true, y_pred), 4),
                    "medae_c": round(float(median_absolute_error(y_true, y_pred)), 4),
                }
            )

        full_X = horizon[features]
        full_y = horizon[TARGET].to_numpy()
        for name, pipeline in models.items():
            pipeline.fit(full_X, full_y)
            fitted_models[(hour, name)] = pipeline

    summary = pd.DataFrame(rows).sort_values(["forecast_hour_local", "mae_c", "rmse_c"]).reset_index(drop=True)
    residuals = {key: np.concatenate(value) if isinstance(value, list) else value for key, value in residual_map.items()}
    return summary, residuals, fitted_models, active_features


def top_features(
    daily: pd.DataFrame,
    summary_df: pd.DataFrame,
    fitted_models: Dict[Tuple[int, str], Pipeline],
    active_features: Dict[int, List[str]],
) -> pd.DataFrame:
    rows: List[Dict[str, object]] = []
    for hour in FORECAST_HOURS:
        subset = summary_df[(summary_df["forecast_hour_local"] == hour) & (summary_df["model"].isin(["ridge", "random_forest"]))]
        if subset.empty:
            continue
        best_learned = subset.iloc[0]["model"]
        pipeline = fitted_models[(hour, best_learned)]
        features = active_features[hour]
        horizon = daily[daily[f"h{hour:02d}_temp_c"].notna()].copy()
        X = horizon[features]

        if best_learned == "ridge":
            preprocess = pipeline.named_steps["preprocess"]
            ridge = pipeline.named_steps["model"]
            names = preprocess.get_feature_names_out()
            order = np.argsort(np.abs(ridge.coef_))[::-1][:10]
            for rank, idx in enumerate(order, start=1):
                coef = float(ridge.coef_[idx])
                rows.append(
                    {
                        "forecast_hour_local": hour,
                        "rank": rank,
                        "feature": names[idx],
                        "importance": round(abs(coef), 4),
                        "direction": "warmer" if coef > 0 else "cooler",
                        "model_type": best_learned,
                    }
                )
        else:
            preprocess = pipeline.named_steps["preprocess"]
            forest = pipeline.named_steps["model"]
            names = preprocess.get_feature_names_out()
            X_t = preprocess.transform(X)
            importances = forest.feature_importances_
            order = np.argsort(importances)[::-1][:10]
            for rank, idx in enumerate(order, start=1):
                rows.append(
                    {
                        "forecast_hour_local": hour,
                        "rank": rank,
                        "feature": names[idx],
                        "importance": round(float(importances[idx]), 4),
                        "direction": "nonlinear",
                        "model_type": best_learned,
                    }
                )
    return pd.DataFrame(rows)
