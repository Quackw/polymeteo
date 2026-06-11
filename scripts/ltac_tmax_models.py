from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from scripts.ltac_tmax_model_features import CATEGORICAL_FEATURE_COLUMNS, MODEL_FEATURE_COLUMNS


def log(message: str) -> None:
    print(message, flush=True)


def split_train_test(df: pd.DataFrame, test_fraction: float = 0.2) -> Tuple[pd.DataFrame, pd.DataFrame]:
    ordered = df.sort_values("date_local").reset_index(drop=True)
    split_idx = max(1, int(len(ordered) * (1.0 - test_fraction)))
    return ordered.iloc[:split_idx].copy(), ordered.iloc[split_idx:].copy()


def build_model_inputs(daily: pd.DataFrame) -> Tuple[pd.DataFrame, List[str], List[str]]:
    model_df = daily[daily["valid_tmax_day"]].copy()
    model_df["date_local"] = pd.to_datetime(model_df["date_local"])
    numeric_columns = [
        col
        for col in MODEL_FEATURE_COLUMNS
        if col not in CATEGORICAL_FEATURE_COLUMNS and model_df[col].notna().any()
    ]
    categorical_columns = [
        col for col in CATEGORICAL_FEATURE_COLUMNS if model_df[col].notna().any()
    ]
    return model_df, numeric_columns, categorical_columns


def model_pipelines(numeric_columns: List[str], categorical_columns: List[str]) -> Dict[str, Pipeline]:
    try:
        onehot = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:
        onehot = OneHotEncoder(handle_unknown="ignore", sparse=False)

    numeric_linear = Pipeline(
        steps=[("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]
    )
    numeric_tree = Pipeline(steps=[("imputer", SimpleImputer(strategy="median"))])
    categorical = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", onehot),
        ]
    )

    linear = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", numeric_linear, numeric_columns),
                        ("cat", categorical, categorical_columns),
                    ]
                ),
            ),
            ("model", LinearRegression()),
        ]
    )
    forest = Pipeline(
        steps=[
            (
                "preprocess",
                ColumnTransformer(
                    transformers=[
                        ("num", numeric_tree, numeric_columns),
                        ("cat", categorical, categorical_columns),
                    ]
                ),
            ),
            (
                "model",
                RandomForestRegressor(
                    n_estimators=400,
                    random_state=42,
                    min_samples_leaf=3,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    return {"linear_regression": linear, "random_forest": forest}


def evaluate_models(daily: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    log("Training explainable baseline models...")
    model_df, numeric_columns, categorical_columns = build_model_inputs(daily)
    train_df, test_df = split_train_test(model_df)
    feature_columns = numeric_columns + categorical_columns

    X_train = train_df[feature_columns]
    y_train = train_df["tmax_c"]
    X_test = test_df[feature_columns]
    y_test = test_df["tmax_c"]

    metrics_rows: List[Dict[str, object]] = []
    linear_importance_rows: List[Dict[str, object]] = []
    forest_importance_rows: List[Dict[str, object]] = []

    pipelines = model_pipelines(numeric_columns, categorical_columns)
    for name, pipeline in pipelines.items():
        pipeline.fit(X_train, y_train)
        pred_test = pipeline.predict(X_test)
        mae = mean_absolute_error(y_test, pred_test)
        rmse = float(mean_squared_error(y_test, pred_test)) ** 0.5
        metrics_rows.append(
            {
                "model": name,
                "train_days": len(train_df),
                "test_days": len(test_df),
                "mae_c": round(mae, 3),
                "rmse_c": round(rmse, 3),
            }
        )

        if name == "linear_regression":
            preprocess = pipeline.named_steps["preprocess"]
            model = pipeline.named_steps["model"]
            feature_names = preprocess.get_feature_names_out()
            for feat_name, coefficient in sorted(
                zip(feature_names, model.coef_), key=lambda item: abs(item[1]), reverse=True
            ):
                linear_importance_rows.append(
                    {
                        "feature": feat_name,
                        "coefficient": round(float(coefficient), 4),
                        "abs_coefficient": round(abs(float(coefficient)), 4),
                    }
                )
        if name == "random_forest":
            importance = permutation_importance(
                pipeline,
                X_test,
                y_test,
                n_repeats=20,
                random_state=42,
                scoring="neg_mean_absolute_error",
                n_jobs=1,
            )
            for feat_name, mean_value, std_value in sorted(
                zip(feature_columns, importance.importances_mean, importance.importances_std),
                key=lambda item: item[1],
                reverse=True,
            ):
                forest_importance_rows.append(
                    {
                        "feature": feat_name,
                        "importance_mae_drop": round(float(mean_value), 4),
                        "importance_std": round(float(std_value), 4),
                    }
                )

    metrics_df = pd.DataFrame(metrics_rows).sort_values("mae_c")
    linear_importance_df = pd.DataFrame(linear_importance_rows)
    forest_importance_df = pd.DataFrame(forest_importance_rows)
    return metrics_df, linear_importance_df, forest_importance_df


def build_rule_adjustments(train_df: pd.DataFrame) -> Dict[str, object]:
    thresholds = {
        "dew_point_dep_09_high": float(train_df["h09_dew_point_depression_c"].quantile(0.75)),
        "dew_point_dep_09_low": float(train_df["h09_dew_point_depression_c"].quantile(0.25)),
        "temp_rise_06_09_high": float(train_df["temp_rise_06_09_c"].quantile(0.75)),
        "temp_rise_06_09_low": float(train_df["temp_rise_06_09_c"].quantile(0.25)),
        "temp_rise_09_12_high": float(train_df["temp_rise_09_12_c"].quantile(0.75)),
        "temp_rise_09_12_low": float(train_df["temp_rise_09_12_c"].quantile(0.25)),
        "visibility_low": float(train_df["morning_visibility_km_mean"].quantile(0.25)),
        "pressure_rise_high": float(train_df["pressure_change_06_09_hpa"].quantile(0.75)),
        "pressure_fall_low": float(train_df["pressure_change_06_09_hpa"].quantile(0.25)),
    }
    by_month_09 = train_df.groupby("month")["tmax_residual_from_h09"].median().to_dict()
    by_month_12 = train_df.groupby("month")["tmax_residual_from_h12"].median().to_dict()

    residual_09 = train_df["tmax_c"] - train_df["h09_temp_c"] - train_df["month"].map(by_month_09)
    residual_12 = train_df["tmax_c"] - train_df["h12_temp_c"] - train_df["month"].map(by_month_12)

    def mean_adjust(mask: pd.Series, residual: pd.Series) -> float:
        values = residual[mask.fillna(False)]
        return float(values.mean()) if len(values) >= 20 else 0.0

    adjustments = {
        "base_delta_h09_by_month": {int(k): round(float(v), 3) for k, v in by_month_09.items()},
        "base_delta_h12_by_month": {int(k): round(float(v), 3) for k, v in by_month_12.items()},
        "adjustments_h09": {
            "clear_sky": mean_adjust(train_df["clear_sky_morning_flag"], residual_09),
            "cloudy": mean_adjust(train_df["cloudy_morning_flag"], residual_09),
            "high_dpd": mean_adjust(
                train_df["h09_dew_point_depression_c"] >= thresholds["dew_point_dep_09_high"], residual_09
            ),
            "low_dpd": mean_adjust(
                train_df["h09_dew_point_depression_c"] <= thresholds["dew_point_dep_09_low"], residual_09
            ),
            "fast_warm": mean_adjust(
                train_df["temp_rise_06_09_c"] >= thresholds["temp_rise_06_09_high"], residual_09
            ),
            "slow_warm": mean_adjust(
                train_df["temp_rise_06_09_c"] <= thresholds["temp_rise_06_09_low"], residual_09
            ),
            "haze": mean_adjust(train_df["morning_haze_flag"], residual_09),
            "warm_sector": mean_adjust(train_df["h09_wind_sector"].isin(["S", "SW", "W"]), residual_09),
            "cool_sector": mean_adjust(train_df["h09_wind_sector"].isin(["N", "NE", "E"]), residual_09),
        },
        "adjustments_h12": {
            "clear_sky": mean_adjust(train_df["clear_sky_morning_flag"], residual_12),
            "cloudy": mean_adjust(train_df["cloudy_morning_flag"], residual_12),
            "fast_warm": mean_adjust(
                train_df["temp_rise_09_12_c"] >= thresholds["temp_rise_09_12_high"], residual_12
            ),
            "slow_warm": mean_adjust(
                train_df["temp_rise_09_12_c"] <= thresholds["temp_rise_09_12_low"], residual_12
            ),
            "cloud_increase": mean_adjust(train_df["cloud_change_09_12"] >= 0.25, residual_12),
            "cloud_decrease": mean_adjust(train_df["cloud_change_09_12"] <= -0.25, residual_12),
            "haze": mean_adjust(train_df["morning_haze_flag"], residual_12),
            "warm_sector": mean_adjust(train_df["h12_wind_sector"].isin(["S", "SW", "W"]), residual_12),
            "cool_sector": mean_adjust(train_df["h12_wind_sector"].isin(["N", "NE", "E"]), residual_12),
        },
        "thresholds": {k: round(v, 3) for k, v in thresholds.items()},
    }
    return adjustments


def apply_rule_model(df: pd.DataFrame, rules: Dict[str, object], update_hour: int) -> pd.Series:
    month_key = "base_delta_h09_by_month" if update_hour == 9 else "base_delta_h12_by_month"
    adj_key = "adjustments_h09" if update_hour == 9 else "adjustments_h12"
    temp_col = "h09_temp_c" if update_hour == 9 else "h12_temp_c"
    wind_col = "h09_wind_sector" if update_hour == 9 else "h12_wind_sector"
    thresholds = rules["thresholds"]
    base = df[temp_col] + df["month"].map(rules[month_key]).astype(float)
    adjust = pd.Series(0.0, index=df.index)

    adjustments = rules[adj_key]
    adjust += np.where(df["clear_sky_morning_flag"], adjustments["clear_sky"], 0.0)
    adjust += np.where(df["cloudy_morning_flag"], adjustments["cloudy"], 0.0)
    adjust += np.where(df["morning_haze_flag"], adjustments["haze"], 0.0)
    adjust += np.where(df[wind_col].isin(["S", "SW", "W"]), adjustments["warm_sector"], 0.0)
    adjust += np.where(df[wind_col].isin(["N", "NE", "E"]), adjustments["cool_sector"], 0.0)

    if update_hour == 9:
        adjust += np.where(
            df["h09_dew_point_depression_c"] >= thresholds["dew_point_dep_09_high"],
            adjustments["high_dpd"],
            0.0,
        )
        adjust += np.where(
            df["h09_dew_point_depression_c"] <= thresholds["dew_point_dep_09_low"],
            adjustments["low_dpd"],
            0.0,
        )
        adjust += np.where(
            df["temp_rise_06_09_c"] >= thresholds["temp_rise_06_09_high"],
            adjustments["fast_warm"],
            0.0,
        )
        adjust += np.where(
            df["temp_rise_06_09_c"] <= thresholds["temp_rise_06_09_low"],
            adjustments["slow_warm"],
            0.0,
        )
    else:
        adjust += np.where(
            df["temp_rise_09_12_c"] >= thresholds["temp_rise_09_12_high"],
            adjustments["fast_warm"],
            0.0,
        )
        adjust += np.where(
            df["temp_rise_09_12_c"] <= thresholds["temp_rise_09_12_low"],
            adjustments["slow_warm"],
            0.0,
        )
        adjust += np.where(df["cloud_change_09_12"] >= 0.25, adjustments["cloud_increase"], 0.0)
        adjust += np.where(df["cloud_change_09_12"] <= -0.25, adjustments["cloud_decrease"], 0.0)

    return base + adjust


def evaluate_rule_model(daily: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, object]]:
    log("Evaluating simple rule-based nowcasting model...")
    model_df = daily[daily["valid_tmax_day"]].copy()
    model_df["date_local"] = pd.to_datetime(model_df["date_local"])
    train_df, test_df = split_train_test(model_df)
    rules = build_rule_adjustments(train_df)

    rows = []
    for hour in (9, 12):
        pred = apply_rule_model(test_df, rules, update_hour=hour)
        valid = pred.notna() & test_df["tmax_c"].notna()
        mae = mean_absolute_error(test_df.loc[valid, "tmax_c"], pred.loc[valid])
        rmse = float(mean_squared_error(test_df.loc[valid, "tmax_c"], pred.loc[valid])) ** 0.5
        rows.append(
            {
                "model": f"rule_based_h{hour:02d}",
                "train_days": len(train_df),
                "test_days": int(valid.sum()),
                "mae_c": round(float(mae), 3),
                "rmse_c": round(float(rmse), 3),
            }
        )
    return pd.DataFrame(rows), rules

