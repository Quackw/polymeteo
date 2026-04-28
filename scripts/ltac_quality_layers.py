#!/usr/bin/env python3
"""
Shared LTAC quality layers for feature enrichment, analog search, calibration,
and peak-state interpretation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


DAY_TYPE_ORDER = [
    "clear dry heating",
    "humid/limited heating",
    "cloudy suppression",
    "windy mixing",
    "advection day",
    "unstable transition day",
]

CHECKPOINT_INTERVAL_SCALE = {
    6: 1.0,
    9: 1.0,
    12: 1.0,
    14: 1.0,
}
ROLLING_INTERVAL_SCALE = 1.0


@dataclass
class AnalogResult:
    summary: pd.DataFrame
    topn: Dict[int, List[Dict[str, object]]]


SCENARIO_CLASS_MAP = {
    "clear dry heating": "clear",
    "humid/limited heating": "humid",
    "cloudy suppression": "cloudy",
    "windy mixing": "windy",
    "advection day": "advection",
    "unstable transition day": "unstable",
}


def _safe_num(value: object) -> float:
    if pd.isna(value):
        return np.nan
    return float(value)


def _mode_or_default(values: Sequence[object], default: str = "unknown") -> str:
    series = pd.Series(list(values)).dropna()
    if series.empty:
        return default
    return str(series.mode().iloc[0])


def scenario_class_from_label(label: object) -> str:
    if pd.isna(label):
        return "unknown"
    return SCENARIO_CLASS_MAP.get(str(label), str(label))


def pressure_tendency_class(trend_hpa: object) -> str:
    value = _safe_num(trend_hpa)
    if np.isnan(value):
        return "unknown"
    if value <= -1.2:
        return "falling_fast"
    if value <= -0.35:
        return "falling"
    if value < 0.35:
        return "steady"
    if value < 1.2:
        return "rising"
    return "rising_fast"


def wind_regime_class(speed_kt: object, sector: object, direction_deg: object = np.nan) -> str:
    speed = _safe_num(speed_kt)
    if np.isnan(speed):
        return "unknown"
    if speed <= 3.0:
        return "calm"

    if pd.notna(sector):
        sector_text = str(sector).upper()
        cardinal = sector_text[:1]
    else:
        deg = _safe_num(direction_deg)
        if np.isnan(deg):
            cardinal = "V"
        elif 45 <= deg < 135:
            cardinal = "E"
        elif 135 <= deg < 225:
            cardinal = "S"
        elif 225 <= deg < 315:
            cardinal = "W"
        else:
            cardinal = "N"

    if speed >= 16.0:
        speed_bucket = "windy"
    elif speed >= 9.0:
        speed_bucket = "breezy"
    else:
        speed_bucket = "light"
    return f"{cardinal}_{speed_bucket}"


def classify_day_type(
    row: pd.Series,
    *,
    precip_flag: str,
    clear_flag: str,
    cloudy_flag: str,
    dew_dep: str,
    wind_speed: str,
    wind_turn: Optional[str] = None,
    wind_change: Optional[str] = None,
    cloud_change: Optional[str] = None,
    visibility: Optional[str] = None,
    haze_flag: Optional[str] = None,
) -> str:
    if bool(row.get(precip_flag, False)):
        return "unstable transition day"

    dew = _safe_num(row.get(dew_dep))
    speed = _safe_num(row.get(wind_speed))
    turn = _safe_num(row.get(wind_turn)) if wind_turn else np.nan
    speed_change = _safe_num(row.get(wind_change)) if wind_change else np.nan
    cloud_delta = _safe_num(row.get(cloud_change)) if cloud_change else np.nan
    vis = _safe_num(row.get(visibility)) if visibility else np.nan
    hazy = bool(row.get(haze_flag, False)) if haze_flag else False

    if pd.notna(turn) and abs(turn) >= 65 and pd.notna(speed_change) and speed_change >= 2.5:
        return "advection day"
    if bool(row.get(cloudy_flag, False)) or (pd.notna(cloud_delta) and cloud_delta >= 0.25):
        return "cloudy suppression"
    if pd.notna(speed) and speed >= 12:
        return "windy mixing"
    if bool(row.get(clear_flag, False)) and pd.notna(dew) and dew >= 9.0 and not hazy:
        return "clear dry heating"
    if hazy or (pd.notna(vis) and vis < 7.0) or (pd.notna(dew) and dew <= 5.0):
        return "humid/limited heating"
    return "humid/limited heating"


def add_reference_features(
    df: pd.DataFrame,
    *,
    reference_df: pd.DataFrame,
    month_col: str,
    temp_col: str,
    hour_value: float,
    deviation_col: str,
    distance_col: str,
) -> pd.DataFrame:
    out = df.copy()
    month_temp = reference_df.groupby(month_col)[temp_col].median()
    month_peak = reference_df.groupby(month_col)["tmax_hour_local"].median()
    out[deviation_col] = out[temp_col] - out[month_col].map(month_temp)
    out[distance_col] = out[month_col].map(month_peak) - float(hour_value)
    return out


def augment_checkpoint_history(df: pd.DataFrame, hour: int, reference_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    prefix = f"h{hour:02d}"
    out = df.copy()

    sunrise = pd.to_numeric(out.get("sunrise_hour_local"), errors="coerce")
    temp_col = f"{prefix}_temp_c"
    trend60_col = f"{prefix}_temp_trend_60m_c"
    pressure_trend_col = f"{prefix}_pressure_trend_60m_hpa"
    wind_speed_col = f"{prefix}_wind_speed_kt"
    wind_sector_col = f"{prefix}_wind_sector"
    wind_dir_col = f"{prefix}_wind_direction_deg"
    cloud_change_map = {
        6: np.nan,
        9: "cloud_change_06_09",
        12: "cloud_change_09_12",
        14: "cloud_change_12_14",
    }
    vis_change_map = {
        6: np.nan,
        9: "visibility_change_06_09_km",
        12: "visibility_change_09_12_km",
        14: "visibility_change_12_14_km",
    }
    ceil_change_map = {
        6: np.nan,
        9: "ceiling_change_06_09_ft",
        12: "ceiling_change_09_12_ft",
        14: "ceiling_change_12_14_ft",
    }
    wind_turn_map = {
        6: np.nan,
        9: "wind_turn_06_09_deg",
        12: "wind_turn_09_12_deg",
        14: "wind_turn_12_14_deg",
    }
    wind_change_map = {
        6: np.nan,
        9: "wind_speed_change_06_09_kt",
        12: "wind_speed_change_09_12_kt",
        14: "wind_speed_change_12_14_kt",
    }
    rise_prev_map = {
        6: np.nan,
        9: "temp_rise_06_09_c",
        12: "temp_rise_09_12_c",
        14: "temp_rise_12_14_c",
    }
    rise_prior_map = {
        6: np.nan,
        9: np.nan,
        12: "temp_rise_06_09_c",
        14: "temp_rise_09_12_c",
    }

    if hour == 6:
        out[f"{prefix}_heating_rate_since_sunrise_c_per_hr"] = pd.to_numeric(out.get(trend60_col), errors="coerce")
    else:
        hours_since_sunrise = np.maximum(float(hour) - sunrise, 1.0)
        baseline_temp = pd.to_numeric(out.get("h06_temp_c"), errors="coerce").combine_first(
            pd.to_numeric(out.get("prev_day_tmin_c"), errors="coerce")
        )
        out[f"{prefix}_heating_rate_since_sunrise_c_per_hr"] = (
            pd.to_numeric(out.get(temp_col), errors="coerce") - baseline_temp
        ) / hours_since_sunrise

    rise_prev_col = rise_prev_map[hour]
    rise_prior_col = rise_prior_map[hour]
    if isinstance(rise_prev_col, str) and isinstance(rise_prior_col, str):
        prev_rise = pd.to_numeric(out.get(rise_prev_col), errors="coerce")
        prior_rise = pd.to_numeric(out.get(rise_prior_col), errors="coerce")
        out[f"{prefix}_temperature_flattening_score"] = (
            (prior_rise - prev_rise) / prior_rise.abs().clip(lower=0.8)
        ).clip(lower=-2.0, upper=2.0)
    elif isinstance(rise_prev_col, str):
        prev_rise = pd.to_numeric(out.get(rise_prev_col), errors="coerce")
        trend60 = pd.to_numeric(out.get(trend60_col), errors="coerce")
        out[f"{prefix}_temperature_flattening_score"] = (
            (prev_rise - trend60) / prev_rise.abs().clip(lower=0.8)
        ).clip(lower=-2.0, upper=2.0)
    else:
        out[f"{prefix}_temperature_flattening_score"] = np.nan

    cloud_delta_col = cloud_change_map[hour]
    vis_delta_col = vis_change_map[hour]
    ceil_delta_col = ceil_change_map[hour]
    cloud_delta = pd.to_numeric(out.get(cloud_delta_col), errors="coerce") if isinstance(cloud_delta_col, str) else np.nan
    vis_delta = pd.to_numeric(out.get(vis_delta_col), errors="coerce") if isinstance(vis_delta_col, str) else np.nan
    ceil_delta = pd.to_numeric(out.get(ceil_delta_col), errors="coerce") if isinstance(ceil_delta_col, str) else np.nan
    out[f"{prefix}_cloud_trend_strength"] = (
        pd.Series(cloud_delta, index=out.index).fillna(0.0).clip(lower=0.0)
        + (-pd.Series(vis_delta, index=out.index).fillna(0.0) / 10.0).clip(lower=0.0)
        + (-pd.Series(ceil_delta, index=out.index).fillna(0.0) / 4000.0).clip(lower=0.0)
    )

    out[f"{prefix}_wind_regime_class"] = [
        wind_regime_class(speed, sector, direction)
        for speed, sector, direction in zip(
            out.get(wind_speed_col, pd.Series(np.nan, index=out.index)),
            out.get(wind_sector_col, pd.Series(np.nan, index=out.index)),
            out.get(wind_dir_col, pd.Series(np.nan, index=out.index)),
        )
    ]
    out[f"{prefix}_pressure_tendency_class"] = [
        pressure_tendency_class(value)
        for value in out.get(pressure_trend_col, pd.Series(np.nan, index=out.index))
    ]

    out[f"{prefix}_day_type_label"] = out.apply(
        lambda row: classify_day_type(
            row,
            precip_flag=f"{prefix}_precip_flag",
            clear_flag=f"{prefix}_clear_flag",
            cloudy_flag=f"{prefix}_cloudy_flag",
            dew_dep=f"{prefix}_dew_point_depression_c",
            wind_speed=wind_speed_col,
            wind_turn=wind_turn_map[hour] if isinstance(wind_turn_map[hour], str) else None,
            wind_change=wind_change_map[hour] if isinstance(wind_change_map[hour], str) else None,
            cloud_change=cloud_delta_col if isinstance(cloud_delta_col, str) else None,
            visibility=f"{prefix}_visibility_km",
            haze_flag=f"{prefix}_haze_flag",
        ),
        axis=1,
    )

    if reference_df is not None and temp_col in reference_df.columns and "tmax_hour_local" in reference_df.columns:
        out = add_reference_features(
            out,
            reference_df=reference_df,
            month_col="month",
            temp_col=temp_col,
            hour_value=hour,
            deviation_col=f"{prefix}_deviation_from_typical_curve_c",
            distance_col=f"{prefix}_distance_to_expected_peak_time_h",
        )
        month_temp = reference_df.groupby("month")[temp_col].median()
        month_tmax = reference_df.groupby("month")["tmax_c"].median()
        month_remaining = (reference_df["tmax_c"] - reference_df[temp_col]).groupby(reference_df["month"]).median()
        month_peak = reference_df.groupby("month")["tmax_hour_local"].median()
        month_daylength = reference_df.groupby("month")["daylength_hours"].median()
        out[f"{prefix}_temp_clim_month_c"] = out["month"].map(month_temp)
        out[f"{prefix}_tmax_clim_month_c"] = out["month"].map(month_tmax)
        out[f"{prefix}_expected_remaining_clim_c"] = out["month"].map(month_remaining)
        out[f"{prefix}_prev_day_tmax_anomaly_c"] = out["prev_day_tmax_c"] - out[f"{prefix}_tmax_clim_month_c"]
        out[f"{prefix}_daylength_anomaly_h"] = out["daylength_hours"] - out["month"].map(month_daylength)
        hours_since_sunrise = float(hour) - pd.to_numeric(out["sunrise_hour_local"], errors="coerce")
        out[f"{prefix}_hours_since_sunrise"] = hours_since_sunrise
        phase_denom = out["month"].map(month_peak) - pd.to_numeric(out["sunrise_hour_local"], errors="coerce")
        out[f"{prefix}_phase_progress_to_peak"] = (
            hours_since_sunrise / phase_denom.clip(lower=1.0)
        ).clip(lower=-1.0, upper=2.0)
        out[f"{prefix}_normalized_diurnal_deviation"] = pd.to_numeric(
            out[f"{prefix}_deviation_from_typical_curve_c"], errors="coerce"
        ) / pd.to_numeric(out[f"{prefix}_expected_remaining_clim_c"], errors="coerce").abs().clip(lower=1.0)

    return out


def augment_rolling_frame(df: pd.DataFrame, reference_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    out = df.copy()
    if "h06_temp_c" in out.columns:
        baseline_temp = pd.to_numeric(out["h06_temp_c"], errors="coerce").combine_first(
            pd.to_numeric(out.get("prev_day_tmin_c"), errors="coerce")
        )
    else:
        baseline_temp = pd.to_numeric(out.get("prev_day_tmin_c"), errors="coerce")

    out["heating_rate_since_sunrise_c_per_hr"] = (
        pd.to_numeric(out["current_temp_c"], errors="coerce") - baseline_temp
    ) / pd.to_numeric(out["time_since_sunrise_hours"], errors="coerce").clip(lower=1.0)
    rate_now = pd.to_numeric(out["temp_rise_since_12_rate_c_per_hr"], errors="coerce")
    trend30 = pd.to_numeric(out["current_temp_trend_30m_c"], errors="coerce")
    out["temperature_flattening_score"] = (
        1.0 - trend30 / rate_now.abs().clip(lower=0.4)
    ).clip(lower=-2.0, upper=3.0)
    out["cloud_trend_strength"] = (
        pd.to_numeric(out.get("cloud_change_12_now"), errors="coerce").fillna(0.0).clip(lower=0.0)
        + (-pd.to_numeric(out.get("visibility_change_12_now_km"), errors="coerce").fillna(0.0) / 10.0).clip(lower=0.0)
        + (-pd.to_numeric(out.get("ceiling_change_12_now_ft"), errors="coerce").fillna(0.0) / 4000.0).clip(lower=0.0)
    )
    out["wind_regime_class"] = [
        wind_regime_class(speed, sector, direction)
        for speed, sector, direction in zip(
            out.get("current_wind_speed_kt", pd.Series(np.nan, index=out.index)),
            out.get("current_wind_sector", pd.Series(np.nan, index=out.index)),
            out.get("current_wind_direction_deg", pd.Series(np.nan, index=out.index)),
        )
    ]
    out["pressure_tendency_class"] = [
        pressure_tendency_class(value)
        for value in out.get("current_pressure_trend_60m_hpa", pd.Series(np.nan, index=out.index))
    ]
    out["day_type_label"] = out.apply(
        lambda row: classify_day_type(
            row,
            precip_flag="current_precip_flag",
            clear_flag="current_clear_flag",
            cloudy_flag="current_cloudy_flag",
            dew_dep="current_dew_point_depression_c",
            wind_speed="current_wind_speed_kt",
            wind_turn="wind_turn_12_now_deg",
            wind_change="wind_speed_change_12_now_kt",
            cloud_change="cloud_change_12_now",
            visibility="current_visibility_km",
            haze_flag="current_haze_flag",
        ),
        axis=1,
    )

    if reference_df is not None and "tmax_hour_local" in reference_df.columns:
        month_peak = reference_df.groupby("month")["tmax_hour_local"].median()
        median_by_hour_month = reference_df.groupby(["update_hour_local", "month"])["current_temp_c"].median()
        out["deviation_from_typical_curve_c"] = [
            row.current_temp_c - median_by_hour_month.get((row.update_hour_local, row.month), np.nan)
            for row in out.itertuples()
        ]
        out["distance_to_expected_peak_time_h"] = out["month"].map(month_peak) - out["update_hour_local"]

    return out


def analog_feature_config(mode: str, hour: Optional[int] = None) -> Tuple[List[str], List[str]]:
    if mode == "rolling":
        numeric = [
            "current_temp_c",
            "current_dew_point_depression_c",
            "current_wind_speed_kt",
            "current_visibility_km",
            "current_slp_hpa",
            "current_temp_trend_60m_c",
            "current_pressure_trend_60m_hpa",
            "max_temp_so_far_c",
            "temp_rise_since_12_rate_c_per_hr",
            "heating_rate_since_sunrise_c_per_hr",
            "temperature_flattening_score",
            "cloud_trend_strength",
            "hours_to_sunset",
            "deviation_from_typical_curve_c",
            "distance_to_expected_peak_time_h",
        ]
        categorical = ["season", "day_type_label", "wind_regime_class", "pressure_tendency_class", "update_hour_local"]
        return numeric, categorical

    prefix = f"h{hour:02d}"
    numeric_common = [
        f"{prefix}_temp_c",
        f"{prefix}_dew_point_depression_c",
        f"{prefix}_wind_speed_kt",
        f"{prefix}_visibility_km",
        f"{prefix}_slp_hpa",
        f"{prefix}_temp_trend_60m_c",
        f"{prefix}_pressure_trend_60m_hpa",
        f"{prefix}_heating_rate_since_sunrise_c_per_hr",
        f"{prefix}_temperature_flattening_score",
        f"{prefix}_cloud_trend_strength",
        f"{prefix}_deviation_from_typical_curve_c",
        f"{prefix}_distance_to_expected_peak_time_h",
        "prev_day_tmax_c",
        "daylength_hours",
    ]
    if hour >= 9:
        numeric_common.append("temp_rise_06_09_c")
    if hour >= 12:
        numeric_common.extend(["temp_rise_09_12_c", "temp_rise_06_12_c", "morning_temp_trend_60m_mean_c"])
    if hour >= 14:
        numeric_common.extend(["temp_rise_12_14_c", "max_temp_so_far_14_c"])
    categorical = ["season", f"{prefix}_day_type_label", f"{prefix}_wind_regime_class", f"{prefix}_pressure_tendency_class"]
    return numeric_common, categorical


def _analog_distances(
    frame: pd.DataFrame,
    reference_df: pd.DataFrame,
    numeric_cols: Sequence[str],
    categorical_cols: Sequence[str],
) -> List[Tuple[np.ndarray, np.ndarray]]:
    scales: Dict[str, float] = {}
    ref_num = reference_df.copy()
    for col in numeric_cols:
        series = pd.to_numeric(ref_num.get(col), errors="coerce")
        iqr = float(series.quantile(0.75) - series.quantile(0.25)) if series.notna().any() else np.nan
        std = float(series.std()) if series.notna().any() else np.nan
        scales[col] = iqr if pd.notna(iqr) and iqr > 0 else (std if pd.notna(std) and std > 0 else 1.0)

    results: List[Tuple[np.ndarray, np.ndarray]] = []
    ref_idx = reference_df.index.to_numpy()
    for row in frame.itertuples():
        dist = np.zeros(len(reference_df), dtype=float)
        weight = np.zeros(len(reference_df), dtype=float)

        for col in numeric_cols:
            row_val = _safe_num(getattr(row, col, np.nan))
            ref_vals = pd.to_numeric(reference_df.get(col), errors="coerce").to_numpy(dtype=float)
            valid = np.isfinite(ref_vals) & np.isfinite(row_val)
            if not valid.any():
                continue
            dist[valid] += np.abs(ref_vals[valid] - row_val) / scales[col]
            weight[valid] += 1.0

        for col in categorical_cols:
            row_val = getattr(row, col, None)
            ref_vals = reference_df.get(col, pd.Series(index=reference_df.index, dtype=object)).astype(str).to_numpy()
            valid = pd.notna(row_val)
            if not valid:
                continue
            penalty = np.where(ref_vals == str(row_val), 0.0, 0.35)
            dist += penalty
            weight += 1.0

        with np.errstate(invalid="ignore", divide="ignore"):
            score = np.where(weight > 0, dist / weight, np.inf)
        results.append((ref_idx.copy(), score))
    return results


def analog_summary(
    frame: pd.DataFrame,
    reference_df: pd.DataFrame,
    *,
    mode: str,
    hour: Optional[int] = None,
    top_n: int = 5,
    exclude_same_date: bool = True,
) -> AnalogResult:
    numeric_cols, categorical_cols = analog_feature_config(mode, hour)
    numeric_cols = [col for col in numeric_cols if col in frame.columns and col in reference_df.columns]
    categorical_cols = [col for col in categorical_cols if col in frame.columns and col in reference_df.columns]
    analog_dists = _analog_distances(frame, reference_df, numeric_cols, categorical_cols)

    summary_rows: List[Dict[str, object]] = []
    topn_rows: Dict[int, List[Dict[str, object]]] = {}
    target_col = "tmax_c"
    peak_col = "tmax_hour_local" if "tmax_hour_local" in reference_df.columns else None

    for row_idx, row in enumerate(frame.itertuples()):
        idxs, scores = analog_dists[row_idx]
        candidates = reference_df.copy()
        candidates["_analog_score"] = scores
        if exclude_same_date and "date_local" in frame.columns and "date_local" in candidates.columns:
            candidates = candidates[candidates["date_local"] != getattr(row, "date_local", None)]
        candidates = candidates[np.isfinite(candidates["_analog_score"])]
        candidates = candidates.sort_values("_analog_score").head(top_n)
        if candidates.empty:
            summary_rows.append(
                {
                    "analog_top1_tmax_c": np.nan,
                    "analog_top3_mean_tmax_c": np.nan,
                    "analog_top5_mean_tmax_c": np.nan,
                    "analog_top5_std_tmax_c": np.nan,
                    "analog_top5_peak_hour_mean": np.nan,
                    "analog_similarity_best": np.nan,
                    "analog_similarity_top5_mean": np.nan,
                    "analog_day_type_mode": "unknown",
                    "analog_count": 0,
                }
            )
            topn_rows[row_idx] = []
            continue

        similarity = np.exp(-candidates["_analog_score"].to_numpy(dtype=float))
        payload_rows: List[Dict[str, object]] = []
        for _, rec in candidates.iterrows():
            if mode == "rolling":
                day_type_value = rec.get("day_type_label", "unknown")
            else:
                day_type_value = rec.get("day_type_label", rec.get(f"h{hour:02d}_day_type_label", "unknown"))
            payload_rows.append(
                {
                    "date_local": str(rec.get("date_local")),
                    "tmax_c": float(rec.get(target_col)),
                    "tmax_time_local": str(rec.get("tmax_time_local", "")),
                    "day_type_label": str(day_type_value),
                    "similarity": round(float(np.exp(-float(rec["_analog_score"]))), 4),
                }
            )
        topn_rows[row_idx] = payload_rows
        summary_rows.append(
            {
                "analog_top1_tmax_c": float(candidates.iloc[0][target_col]),
                "analog_top3_mean_tmax_c": float(candidates.head(3)[target_col].mean()),
                "analog_top5_mean_tmax_c": float(candidates[target_col].mean()),
                "analog_top5_std_tmax_c": float(candidates[target_col].std(ddof=0)) if len(candidates) > 1 else 0.0,
                "analog_top5_peak_hour_mean": float(candidates[peak_col].mean()) if peak_col and peak_col in candidates.columns else np.nan,
                "analog_similarity_best": float(similarity[0]),
                "analog_similarity_top5_mean": float(similarity.mean()),
                "analog_day_type_mode": _mode_or_default(
                    candidates["day_type_label"].tolist()
                    if "day_type_label" in candidates.columns
                    else (
                        candidates[f"h{hour:02d}_day_type_label"].tolist()
                        if hour is not None and f"h{hour:02d}_day_type_label" in candidates.columns
                        else []
                    )
                ),
                "analog_count": int(len(candidates)),
            }
        )

    return AnalogResult(summary=pd.DataFrame(summary_rows, index=frame.index), topn=topn_rows)


def analog_blend_forecast(
    base_forecast: float,
    analog_mean: object,
    analog_similarity: object,
    analog_spread: object,
    *,
    similarity_threshold: float = 0.65,
    similarity_span: float = 0.20,
    max_weight: float = 0.30,
    spread_cap: float = 1.8,
) -> Tuple[float, float]:
    analog_mean_f = _safe_num(analog_mean)
    analog_similarity_f = _safe_num(analog_similarity)
    analog_spread_f = _safe_num(analog_spread)
    if np.isnan(analog_mean_f) or np.isnan(analog_similarity_f):
        return float(base_forecast), 0.0

    if analog_similarity_f < similarity_threshold:
        return float(base_forecast), 0.0
    if pd.notna(analog_spread_f) and analog_spread_f > spread_cap:
        return float(base_forecast), 0.0

    weight = np.clip((analog_similarity_f - similarity_threshold) / similarity_span, 0.0, 1.0) * max_weight
    blended = (1.0 - weight) * float(base_forecast) + weight * analog_mean_f
    return float(blended), float(weight)


def actual_peak_stage(row: pd.Series) -> str:
    remaining_max = _safe_num(row.get("remaining_to_tmax_from_max_so_far_c"))
    remaining_cur = _safe_num(row.get("remaining_to_tmax_from_current_c"))
    if pd.notna(remaining_max) and remaining_max <= 0.2:
        return "peak_reached"
    if pd.notna(remaining_cur) and remaining_cur <= 0.8:
        return "peak_near"
    trend60 = _safe_num(row.get("current_temp_trend_60m_c"))
    hours_to_sunset = _safe_num(row.get("hours_to_sunset"))
    if pd.notna(trend60) and trend60 >= 0.6 and pd.notna(hours_to_sunset) and hours_to_sunset >= 1.5:
        return "rising"
    return "uncertain"


def predicted_peak_stage(row: pd.Series, forecast_c: float) -> Tuple[str, List[str]]:
    reasons: List[str] = []
    current_temp = _safe_num(row.get("current_temp_c"))
    max_so_far = _safe_num(row.get("max_temp_so_far_c"))
    trend60 = _safe_num(row.get("current_temp_trend_60m_c"))
    trend30 = _safe_num(row.get("current_temp_trend_30m_c"))
    flatten = _safe_num(row.get("temperature_flattening_score"))
    cloud_strength = _safe_num(row.get("cloud_trend_strength"))
    update_hour = _safe_num(row.get("update_hour_local"))
    gap_current = forecast_c - current_temp if pd.notna(current_temp) else np.nan
    gap_max = forecast_c - max_so_far if pd.notna(max_so_far) else np.nan
    gap_candidates = [value for value in [gap_current, gap_max] if pd.notna(value)]
    gap_to_forecast = float(np.nanmax(gap_candidates)) if gap_candidates else np.nan
    close_to_forecast = bool(pd.notna(gap_max) and gap_max <= 0.6) or bool(pd.notna(gap_current) and gap_current <= 0.6)
    late_window = bool(pd.notna(update_hour) and update_hour >= 15)

    if pd.notna(gap_max) and gap_max <= 0.15 and pd.notna(trend60) and trend60 <= 0.15:
        reasons.extend(["forecast is already met", "temperature trend is flat"])
        return "peak_reached", reasons

    if close_to_forecast:
        reasons.append("forecast Tmax is close to the observed high")
    if pd.notna(flatten) and flatten >= 0.45:
        reasons.append("warming rate is flattening versus the earlier day")
    if pd.notna(trend60) and trend60 <= 0.35:
        reasons.append("60-minute trend slowed materially")
    if pd.notna(trend30) and trend30 <= 0.15:
        reasons.append("30-minute trend is near a plateau")
    if pd.notna(cloud_strength) and cloud_strength >= 0.20:
        reasons.append("post-noon cloud suppression strengthened")

    if late_window and len(reasons) >= 2:
        return "peak_near", reasons
    if close_to_forecast and len(reasons) >= 3:
        return "peak_near", reasons

    if pd.notna(trend60) and trend60 >= 0.75 and pd.notna(gap_to_forecast) and gap_to_forecast > 0.55:
        reasons.append("warming is still active")
        return "rising", reasons
    return "uncertain", reasons


def scaled_interval_from_residuals(
    point_forecast_c: float,
    residuals: Sequence[float],
    *,
    scale: float = 1.0,
    lower_q: float = 0.10,
    upper_q: float = 0.90,
    center_q: float = 0.50,
) -> Tuple[float, float]:
    residual_arr = np.asarray(list(residuals), dtype=float)
    residual_arr = residual_arr[np.isfinite(residual_arr)]
    if residual_arr.size == 0:
        return round(float(point_forecast_c), 1), round(float(point_forecast_c), 1)

    center = float(np.quantile(residual_arr, center_q))
    low = float(np.quantile(residual_arr, lower_q))
    high = float(np.quantile(residual_arr, upper_q))
    scaled_low = center + (low - center) * scale
    scaled_high = center + (high - center) * scale
    interval_low = round(float(point_forecast_c) + scaled_low, 1)
    interval_high = round(float(point_forecast_c) + scaled_high, 1)
    if interval_low > interval_high:
        interval_low, interval_high = interval_high, interval_low
    return interval_low, interval_high


def bias_correction_hierarchy(scheme: str) -> List[List[str]]:
    if scheme == "none":
        return []
    if scheme == "month":
        return [["month"]]
    if scheme == "scenario":
        return [["scenario_class"]]
    if scheme == "month_scenario":
        return [["month", "scenario_class"], ["scenario_class"], ["month"]]
    if scheme == "day_type":
        return [["day_type_label"]]
    if scheme == "month_day_type":
        return [["month", "day_type_label"], ["day_type_label"], ["month"]]
    raise ValueError(f"Unsupported bias-correction scheme: {scheme}")


def build_bias_correction_tables(
    frame: pd.DataFrame,
    *,
    pred_col: str,
    actual_col: str,
    scheme: str,
) -> Dict[str, object]:
    hierarchy = bias_correction_hierarchy(scheme)
    if not hierarchy:
        return {"scheme": scheme, "hierarchy": [], "tables": {}, "global_bias": 0.0}

    train = frame.copy()
    train["bias_error_c"] = pd.to_numeric(train[pred_col], errors="coerce") - pd.to_numeric(train[actual_col], errors="coerce")
    tables: Dict[Tuple[str, ...], pd.DataFrame] = {}
    for cols in hierarchy:
        grouped = (
            train.groupby(cols, dropna=False)["bias_error_c"]
            .agg(["size", "mean"])
            .reset_index()
            .rename(columns={"size": "n", "mean": "bias_c"})
        )
        tables[tuple(cols)] = grouped
    return {
        "scheme": scheme,
        "hierarchy": hierarchy,
        "tables": tables,
        "global_bias": float(train["bias_error_c"].mean()) if not train.empty else 0.0,
    }


def lookup_bias_correction(
    row: Mapping[str, object],
    correction_tables: Dict[str, object],
    *,
    min_count: int = 15,
    min_abs_bias_c: float = 0.25,
) -> float:
    hierarchy = correction_tables.get("hierarchy", [])
    tables = correction_tables.get("tables", {})
    for cols in hierarchy:
        table = tables.get(tuple(cols))
        if table is None or table.empty:
            continue
        mask = np.ones(len(table), dtype=bool)
        for col in cols:
            value = row.get(col) if hasattr(row, "get") else None
            if pd.isna(value):
                mask &= table[col].isna().to_numpy()
            else:
                mask &= table[col].astype(object).eq(value).to_numpy()
        hit = table.loc[mask]
        if hit.empty:
            continue
        n = int(hit.iloc[0]["n"])
        bias = float(hit.iloc[0]["bias_c"])
        if n >= min_count and abs(bias) >= min_abs_bias_c:
            return bias
    global_bias = float(correction_tables.get("global_bias", 0.0))
    if abs(global_bias) >= min_abs_bias_c:
        return global_bias
    return 0.0


def interval_lookup(
    residual_frame: pd.DataFrame,
    *,
    group_cols: Sequence[str],
    lower_q: float = 0.10,
    upper_q: float = 0.90,
) -> Dict[Tuple[object, ...], Tuple[float, float]]:
    lookup: Dict[Tuple[object, ...], Tuple[float, float]] = {}
    if residual_frame.empty:
        return lookup
    grouped = residual_frame.groupby(list(group_cols))
    for key, group in grouped:
        key_tuple = key if isinstance(key, tuple) else (key,)
        lookup[key_tuple] = (
            float(group["residual_c"].quantile(lower_q)),
            float(group["residual_c"].quantile(upper_q)),
        )
    return lookup


def interval_from_lookup(
    point_forecast_c: float,
    *,
    lookup: Dict[Tuple[object, ...], Tuple[float, float]],
    key: Sequence[object],
    fallback_residuals: Sequence[float],
) -> Tuple[float, float]:
    key_tuple = tuple(key)
    low_high = lookup.get(key_tuple)
    if low_high is None:
        residuals = np.asarray(list(fallback_residuals), dtype=float)
        low_high = (float(np.quantile(residuals, 0.10)), float(np.quantile(residuals, 0.90)))
    low = round(float(point_forecast_c) + low_high[0], 1)
    high = round(float(point_forecast_c) + low_high[1], 1)
    if low > high:
        low, high = high, low
    return low, high
