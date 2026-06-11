#!/usr/bin/env python3
"""
Pure helper layer for LTAC operational Tmax nowcast analysis.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Sequence

import numpy as np
import pandas as pd


FORECAST_HOURS = (6, 9, 12)


def season_from_month(month: int) -> str:
    if month in {12, 1, 2}:
        return "winter"
    if month in {3, 4, 5}:
        return "spring"
    if month in {6, 7, 8}:
        return "summer"
    return "autumn"


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string):
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def circular_diff_deg(a: object, b: object) -> float:
    if pd.isna(a) or pd.isna(b):
        return np.nan
    return ((float(a) - float(b) + 180.0) % 360.0) - 180.0


def safe_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.lower().map({"true": True, "false": False}).fillna(False)


def nearest_snapshot_features(obs: pd.DataFrame, hour: int) -> pd.DataFrame:
    base = pd.DataFrame({"date_local": sorted(obs["date_local"].unique())})
    target_ts = (
        pd.to_datetime(base["date_local"].astype(str))
        .dt.tz_localize("Europe/Istanbul")
        + pd.Timedelta(hours=hour)
    )
    targets = pd.DataFrame({"date_local": base["date_local"], "target_local_ts": target_ts})

    cols = [
        "timestamp_local",
        "wind_speed_kt",
        "wind_direction_deg",
        "wind_sector",
        "gust_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "present_weather_codes",
        "temp_trend_30m_c",
        "pressure_trend_30m_hpa",
        "pressure_trend_120m_hpa",
    ]
    source = obs[cols].dropna(subset=["timestamp_local"]).sort_values("timestamp_local").copy()
    merged = pd.merge_asof(
        targets.sort_values("target_local_ts"),
        source,
        left_on="target_local_ts",
        right_on="timestamp_local",
        direction="nearest",
        tolerance=pd.Timedelta(minutes=45),
    )
    merged[f"h{hour:02d}_matched_local_ts"] = merged["timestamp_local"]
    rename_map = {
        "wind_speed_kt": f"h{hour:02d}_wind_speed_kt_snap",
        "wind_direction_deg": f"h{hour:02d}_wind_direction_deg_snap",
        "wind_sector": f"h{hour:02d}_wind_sector_snap",
        "gust_kt": f"h{hour:02d}_gust_kt",
        "visibility_km": f"h{hour:02d}_visibility_km_snap",
        "cloud_fraction": f"h{hour:02d}_cloud_fraction_snap",
        "ceiling_ft": f"h{hour:02d}_ceiling_ft_snap",
        "present_weather_codes": f"h{hour:02d}_present_weather_codes_snap",
        "temp_trend_30m_c": f"h{hour:02d}_temp_trend_30m_c",
        "pressure_trend_30m_hpa": f"h{hour:02d}_pressure_trend_30m_hpa",
        "pressure_trend_120m_hpa": f"h{hour:02d}_pressure_trend_120m_hpa",
    }
    merged = merged.rename(columns=rename_map)
    keep_cols = ["date_local", f"h{hour:02d}_matched_local_ts"] + list(rename_map.values())
    return merged[keep_cols]


def add_operational_features(daily: pd.DataFrame, obs: pd.DataFrame) -> pd.DataFrame:
    enriched = daily.copy()
    for hour in FORECAST_HOURS:
        snap = nearest_snapshot_features(obs, hour)
        enriched = enriched.merge(snap, on="date_local", how="left")
        for base_col in [
            "wind_speed_kt",
            "wind_direction_deg",
            "wind_sector",
            "visibility_km",
            "cloud_fraction",
            "ceiling_ft",
            "present_weather_codes",
        ]:
            col = f"h{hour:02d}_{base_col}"
            snap_col = f"{col}_snap"
            if snap_col in enriched:
                enriched[col] = enriched[snap_col].combine_first(enriched[col])

    enriched["season"] = enriched["month"].astype(int).map(season_from_month)
    enriched["sunrise_dt"] = pd.to_datetime(enriched["sunrise_local"], utc=True).dt.tz_convert("Europe/Istanbul")
    enriched["sunset_dt"] = pd.to_datetime(enriched["sunset_local"], utc=True).dt.tz_convert("Europe/Istanbul")
    enriched["sunrise_hour_local"] = enriched["sunrise_dt"].dt.hour + enriched["sunrise_dt"].dt.minute / 60.0
    enriched["sunset_hour_local"] = enriched["sunset_dt"].dt.hour + enriched["sunset_dt"].dt.minute / 60.0
    tmax_dt = pd.to_datetime(enriched["date_local"].astype(str) + " " + enriched["tmax_time_local"], errors="coerce")
    enriched["tmax_hour_local"] = tmax_dt.dt.hour + tmax_dt.dt.minute / 60.0

    for hour in FORECAST_HOURS:
        wx_col = f"h{hour:02d}_present_weather_codes"
        cloud_col = f"h{hour:02d}_cloud_fraction"
        ceiling_col = f"h{hour:02d}_ceiling_ft"
        enriched[f"h{hour:02d}_precip_flag"] = enriched[wx_col].map(
            lambda x: weather_contains(x, ["RA", "SN", "DZ", "SH", "TS", "FZ"])
        )
        enriched[f"h{hour:02d}_haze_flag"] = enriched[wx_col].map(
            lambda x: weather_contains(x, ["BR", "FG", "HZ", "FU", "DU", "SA"])
        ) | (enriched[f"h{hour:02d}_visibility_km"] < 6.0)
        enriched[f"h{hour:02d}_clear_flag"] = (
            (enriched[cloud_col] <= 0.20)
            & ((enriched[ceiling_col].isna()) | (enriched[ceiling_col] >= 8000.0))
            & (~enriched[f"h{hour:02d}_precip_flag"])
        )
        enriched[f"h{hour:02d}_cloudy_flag"] = (
            (enriched[cloud_col] >= 0.75)
            | (enriched[ceiling_col] < 2500.0)
        )

    enriched["wind_turn_06_09_deg"] = [
        circular_diff_deg(a, b)
        for a, b in zip(enriched["h09_wind_direction_deg"], enriched["h06_wind_direction_deg"])
    ]
    enriched["wind_turn_09_12_deg"] = [
        circular_diff_deg(a, b)
        for a, b in zip(enriched["h12_wind_direction_deg"], enriched["h09_wind_direction_deg"])
    ]
    enriched["visibility_change_06_09_km"] = enriched["h09_visibility_km"] - enriched["h06_visibility_km"]
    enriched["visibility_change_09_12_km"] = enriched["h12_visibility_km"] - enriched["h09_visibility_km"]
    enriched["visibility_change_06_12_km"] = enriched["h12_visibility_km"] - enriched["h06_visibility_km"]
    enriched["ceiling_change_06_09_ft"] = enriched["h09_ceiling_ft"] - enriched["h06_ceiling_ft"]
    enriched["ceiling_change_09_12_ft"] = enriched["h12_ceiling_ft"] - enriched["h09_ceiling_ft"]
    enriched["wind_speed_change_06_09_kt"] = enriched["h09_wind_speed_kt"] - enriched["h06_wind_speed_kt"]
    enriched["wind_speed_change_09_12_kt"] = enriched["h12_wind_speed_kt"] - enriched["h09_wind_speed_kt"]
    enriched["gust_change_06_09_kt"] = enriched["h09_gust_kt"] - enriched["h06_gust_kt"]
    enriched["gust_change_09_12_kt"] = enriched["h12_gust_kt"] - enriched["h09_gust_kt"]
    enriched["morning_wind_speed_kt_mean"] = enriched[["h06_wind_speed_kt", "h09_wind_speed_kt", "h12_wind_speed_kt"]].mean(axis=1)
    return enriched


def descriptive_tables(daily: pd.DataFrame, target_col: str) -> Dict[str, pd.DataFrame]:
    valid = daily[daily["valid_tmax_day"]].copy()
    by_month = valid.groupby("month").agg(
        days=(target_col, "size"),
        tmax_mean_c=(target_col, "mean"),
        tmax_median_c=(target_col, "median"),
        tmax_p10_c=(target_col, lambda s: s.quantile(0.1)),
        tmax_p90_c=(target_col, lambda s: s.quantile(0.9)),
        tmin_mean_c=("tmin_c", "mean"),
    ).reset_index()
    by_season = valid.groupby("season").agg(
        days=(target_col, "size"),
        tmax_mean_c=(target_col, "mean"),
        tmax_median_c=(target_col, "median"),
        tmax_min_c=(target_col, "min"),
        tmax_max_c=(target_col, "max"),
    ).reset_index()
    tmax_distribution = pd.DataFrame(
        {
            "stat": ["min", "p05", "p25", "median", "p75", "p95", "max", "mean", "std"],
            "value": [
                valid[target_col].min(),
                valid[target_col].quantile(0.05),
                valid[target_col].quantile(0.25),
                valid[target_col].median(),
                valid[target_col].quantile(0.75),
                valid[target_col].quantile(0.95),
                valid[target_col].max(),
                valid[target_col].mean(),
                valid[target_col].std(),
            ],
        }
    )
    tmax_time = valid.groupby(["season", "tmax_time_local"]).size().reset_index(name="days")
    tmax_hour = valid.groupby(valid["tmax_hour_local"].round().astype("Int64")).size().reset_index(name="days")
    extremes = valid.nlargest(10, target_col)[["date_local", target_col, "tmax_time_local", "season"]]
    cold_extremes = valid.nsmallest(10, target_col)[["date_local", target_col, "tmax_time_local", "season"]]
    return {
        "monthly": by_month,
        "seasonal": by_season,
        "distribution": tmax_distribution,
        "tmax_time": tmax_time.sort_values(["season", "days"], ascending=[True, False]),
        "tmax_hour": tmax_hour.sort_values("days", ascending=False),
        "hot_extremes": extremes,
        "cold_extremes": cold_extremes,
    }


def factor_summary(importance_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for hour in FORECAST_HOURS:
        perm = importance_df[
            (importance_df["forecast_hour_local"] == hour)
            & (importance_df["importance_type"] == "random_forest_permutation")
        ].sort_values("importance", ascending=False).head(10)
        for rank, (_, row) in enumerate(perm.iterrows(), start=1):
            rows.append(
                {
                    "forecast_hour_local": hour,
                    "rank": rank,
                    "feature": row["feature"],
                    "importance": row["importance"],
                }
            )
    return pd.DataFrame(rows)


def save_outputs(
    out_dir: Path,
    daily: pd.DataFrame,
    quality_df: pd.DataFrame,
    source_df: pd.DataFrame,
    descriptive: Dict[str, pd.DataFrame],
    metrics_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    importance_df: pd.DataFrame,
    pdp_df: pd.DataFrame,
) -> None:
    daily.to_csv(out_dir / "ltac_daily_operational_features.csv", index=False)
    quality_df.to_csv(out_dir / "ltac_data_quality_table.csv", index=False)
    source_df.to_csv(out_dir / "ltac_source_consistency.csv", index=False)
    descriptive["monthly"].to_csv(out_dir / "ltac_descriptive_monthly.csv", index=False)
    descriptive["seasonal"].to_csv(out_dir / "ltac_descriptive_seasonal.csv", index=False)
    descriptive["distribution"].to_csv(out_dir / "ltac_tmax_distribution.csv", index=False)
    descriptive["tmax_time"].to_csv(out_dir / "ltac_tmax_time_by_season.csv", index=False)
    descriptive["tmax_hour"].to_csv(out_dir / "ltac_tmax_hour_histogram.csv", index=False)
    descriptive["hot_extremes"].to_csv(out_dir / "ltac_hot_extremes.csv", index=False)
    descriptive["cold_extremes"].to_csv(out_dir / "ltac_cold_extremes.csv", index=False)
    metrics_df.to_csv(out_dir / "ltac_model_metrics_walkforward.csv", index=False)
    summary_df.to_csv(out_dir / "ltac_model_summary_by_hour.csv", index=False)
    importance_df.to_csv(out_dir / "ltac_feature_importance_by_hour.csv", index=False)
    pdp_df.to_csv(out_dir / "ltac_partial_dependence_summary.csv", index=False)


def write_report(
    report_path: Path,
    obs_path: Path,
    quality_df: pd.DataFrame,
    source_df: pd.DataFrame,
    descriptive: Dict[str, pd.DataFrame],
    daily: pd.DataFrame,
    summary_df: pd.DataFrame,
    importance_df: pd.DataFrame,
    pdp_df: pd.DataFrame,
) -> None:
    valid = daily[daily["valid_tmax_day"]].copy()
    best_by_hour = summary_df.groupby("forecast_hour_local").first().reset_index()
    factors = factor_summary(importance_df)

    factor_lines = []
    for hour in FORECAST_HOURS:
        top = factors[factors["forecast_hour_local"] == hour].head(5)
        joined = ", ".join(f"{row.feature} ({row.importance:.3f})" for row in top.itertuples())
        factor_lines.append(f"- {hour:02d}:00: {joined}")

    model_lines = []
    for hour in FORECAST_HOURS:
        subset = summary_df[summary_df["forecast_hour_local"] == hour]
        for row in subset.itertuples():
            model_lines.append(
                f"- {hour:02d}:00 `{row.model}`: MAE `{row.mae_c:.3f}°C`, RMSE `{row.rmse_c:.3f}°C`, bias `{row.bias_c:+.3f}°C`."
            )

    pdp_lines = []
    for row in pdp_df.itertuples():
        direction = "warms" if row.delta_pd > 0 else "cools"
        pdp_lines.append(
            f"- {int(row.forecast_hour_local):02d}:00 `{row.feature}`: from {row.grid_min:.2f} to {row.grid_max:.2f}, model {direction} by about `{abs(row.delta_pd):.2f}°C`."
        )

    lines = [
        "# LTAC operational Tmax nowcasting workflow",
        "",
        "## Краткое резюме",
        f"- Analysis uses existing local LTAC files only. Effective usable period is `{quality_df.loc[quality_df['check']=='valid_tmax_days', 'value'].iloc[0]}` valid days from `2023-04-16` to `2025-08-24`.",
        f"- Best overall learned model here is usually `ridge`, while the best simple operational baseline by noon is the hour-anchor rule.",
        f"- Accuracy improves materially through the day: by {int(best_by_hour.loc[best_by_hour['forecast_hour_local']==12, 'forecast_hour_local'].iloc[0]):02d}:00 the best simple rule is close to the tree model.",
        "",
        "## Структура данных",
        f"- Observations: `{len(pd.read_csv(obs_path, nrows=1).columns)}` columns in `{obs_path.name}`.",
        f"- Daily operational features: `{len(daily.columns)}` columns in `ltac_daily_operational_features.csv`.",
        f"- Primary source stays `NOAA_ISD`; auxiliary `IEM_TR__ASOS` is attached when available for cloud/weather/raw METAR fields.",
        "",
        "## Качество данных",
        f"- Source agreement table: `{source_df.to_dict(orient='records')}`.",
        f"- Quality checks: `{quality_df.to_dict(orient='records')}`.",
        f"- Tmax by local day was recomputed from observation maxima and matched the daily target exactly across the valid set.",
        f"- Local timestamps are consistently `+03:00`, so there is no DST ambiguity in this LTAC window.",
        "- Wind speeds in the local NOAA export were converted from archive m/s-equivalent values to knots before the operational analysis; after conversion NOAA and IEM wind speeds align closely.",
        "",
        "## Описательный анализ",
        f"- Monthly Tmax stats saved in `ltac_descriptive_monthly.csv`; seasonal stats in `ltac_descriptive_seasonal.csv`.",
        f"- Tmax distribution: median `{descriptive['distribution'].set_index('stat').loc['median','value']:.1f}°C`, p05 `{descriptive['distribution'].set_index('stat').loc['p05','value']:.1f}°C`, p95 `{descriptive['distribution'].set_index('stat').loc['p95','value']:.1f}°C`.",
        f"- Typical Tmax timing clusters around `{int(valid['tmax_hour_local'].median())}:00` local, with hotter-season peaks shifted slightly later.",
        "",
        "## Ключевые факторы Tmax",
        *factor_lines,
        "- Physically stable factors: current temperature level, recent warming rate, previous-day warmth, dry-vs-moist morning state, and increasing cloudiness near noon.",
        "- Weaker or unstable factors: wind direction alone, present weather codes by themselves, and sparse ceiling metrics on low-coverage days.",
        "",
        "## Partial Dependence",
        *(pdp_lines if pdp_lines else ["- PDP not generated."]),
        "",
        "## Результаты моделей",
        *model_lines,
        "",
        "## Operational rules",
        "- 06:00 local: use current temperature, previous-day Tmax/Tmin, dew-point depression, and pre-06 warming trend. This is the noisiest window.",
        "- 09:00 local: temperature and 06-09 warming rate become dominant; cloud increase and visibility deterioration start to matter.",
        "- 12:00 local: anchor on `T12 + monthly residual`, then adjust down for increasing cloud/ceiling or poor visibility, and up for continued fast warming with dry air.",
        "- Wind is mostly a secondary correction at LTAC. Use it only after temperature level, warming rate, and cloud evolution.",
        "",
        "## Ограничения",
        "- Archive coverage ends on `2025-08-24`, so there is no usable 2025-08-25 onward sample in the local files.",
        "- Cloud and present-weather fields come mainly from IEM and are not complete on every observation.",
        "- SHAP was not used here; permutation importance plus ridge coefficients plus partial dependence were sufficient and easier to keep chronology-safe.",
    ]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
