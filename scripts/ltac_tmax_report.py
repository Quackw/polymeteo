"""Markdown report helpers for LTAC Tmax analysis.

These helpers render in-memory analysis outputs into markdown. They do not
download data, train models, or write files.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping

import pandas as pd


def top_corr_lines(corr_df: pd.DataFrame, limit: int = 8) -> List[str]:
    lines = []
    for _, row in corr_df.head(limit).iterrows():
        lines.append(f"- `{row['feature']}`: r={row['pearson_r']:.3f}, n={int(row['non_null_count'])}")
    return lines


def top_feature_lines(df: pd.DataFrame, column: str, limit: int = 8) -> List[str]:
    lines = []
    for _, row in df.head(limit).iterrows():
        lines.append(f"- `{row['feature']}`: {row[column]:.3f}")
    return lines


def build_ltac_tmax_report(
    *,
    observations: pd.DataFrame,
    daily: pd.DataFrame,
    quality: Dict[str, object],
    corr_df: pd.DataFrame,
    metrics_df: pd.DataFrame,
    linear_importance_df: pd.DataFrame,
    forest_importance_df: pd.DataFrame,
    rule_metrics_df: pd.DataFrame,
    rules: Dict[str, object],
    ctx: Any,
    seasonality: pd.DataFrame,
    station_icao: str,
    noaa_station_id: str,
    noaa_global_hourly_url: str,
    noaa_history_url: str,
    iem_asos_url: str,
    iem_site_url: str,
) -> str:
    spring = seasonality[seasonality["month"].isin([3, 4, 5])]
    summer = seasonality[seasonality["month"].isin([6, 7, 8])]
    autumn = seasonality[seasonality["month"].isin([9, 10, 11])]
    winter = seasonality[seasonality["month"].isin([12, 1, 2])]

    best_ml = metrics_df.sort_values("mae_c").iloc[0]
    best_rule = rule_metrics_df.sort_values("mae_c").iloc[0]
    top_rf = forest_importance_df.head(8)
    top_linear = linear_importance_df.head(8)
    noaa_metadata: Mapping[str, object] = ctx.noaa_metadata
    iem_metadata: Mapping[str, object] = ctx.iem_metadata

    lines = [
        f"# LTAC Tmax historical analysis ({ctx.start_date.isoformat()} to {ctx.end_date.isoformat()})",
        "",
        "## Источники и доступность",
        f"- Основной источник: NOAA NCEI Global Hourly / ISD для станции `{noaa_station_id}` ({station_icao}).",
        f"- Дополнительный источник: IEM ASOS/AWOS/METAR archive для `{station_icao}` в сети `TR__ASOS`.",
        f"- NOAA metadata: begin `{noaa_metadata.get('BEGIN', '')}`, end `{noaa_metadata.get('END', '')}`, lat `{noaa_metadata.get('LAT', ctx.station_lat)}`, lon `{noaa_metadata.get('LON', ctx.station_lon)}`, elev `{noaa_metadata.get('ELEV(M)', ctx.station_elevation_m)}` m.",
        f"- IEM metadata: archive begin `{iem_metadata.get('archive_begin', '')}`, timezone `{iem_metadata.get('time_zone', '')}`, elev `{iem_metadata.get('elevation_m', '')}` m.",
        f"- NOAA raw rows after dedupe: `{len(observations)}`; valid daily Tmax days: `{int(daily['valid_tmax_day'].sum())}`.",
        f"- Effective usable coverage in the downloaded archive: observations `{quality['first_observation_utc']}` to `{quality['last_observation_utc']}`, valid local days `{quality['first_valid_day']}` to `{quality['last_valid_day']}`.",
        "",
        "## Структура датасетов",
        "- Observation-level CSV: `data/ltac/processed/ltac_observations_clean.csv` with one LTAC observation timestamp per row in local time (`Europe/Istanbul`) and UTC.",
        "- Daily CSV: `data/ltac/processed/ltac_daily_tmax_features.csv` with local-day `Tmax`, morning/intraday predictors, previous-day lags, cloud/visibility/wind indicators.",
        "- Key observation fields: timestamp, air temperature, dew point, SLP, altimeter, wind dir/speed/gust, visibility, cloudiness, ceiling, present weather, raw METAR, sunrise/sunset, 30/60/120 min trends.",
        "",
        "## Качество данных и ограничения",
        f"- Missing-share by main field: `{quality['missing_share']}`.",
        f"- IEM raw METAR coverage joined to NOAA primary rows: `{quality['iem_metar_coverage']:.1%}`.",
        f"- Valid Tmax days by year: `{quality['valid_days_per_year']}`.",
        "- Missing markers like `M` and NOAA sentinel codes (`9999`, `99999`, `999999`) were converted to nulls.",
        "- Duplicate timestamps were removed by retaining the most complete observation at a given UTC timestamp.",
        "- Local-day target uses LTAC local time (`Europe/Istanbul`, UTC+03 year-round).",
        "- Raw NOAA compound fields and sparse precipitation remark groups were dropped from the clean CSV because they are redundant or outside the Tmax scope.",
        "- Cloud layers, ceiling, present weather, and raw METAR are harmonized from IEM where that archive is more interpretable than NOAA compound codes.",
        "",
        "## EDA и сезонность Tmax",
        f"- Winter mean Tmax (Dec-Feb): `{winter['tmax_mean_c'].mean():.1f}°C`.",
        f"- Spring mean Tmax (Mar-May): `{spring['tmax_mean_c'].mean():.1f}°C`.",
        f"- Summer mean Tmax (Jun-Aug): `{summer['tmax_mean_c'].mean():.1f}°C`.",
        f"- Autumn mean Tmax (Sep-Nov): `{autumn['tmax_mean_c'].mean():.1f}°C`.",
        f"- Highest valid observed Tmax in window: `{daily['tmax_c'].max():.1f}°C`; lowest valid Tmax: `{daily['tmax_c'].min():.1f}°C`.",
        "",
        "### Top correlations with Tmax",
        *top_corr_lines(corr_df),
        "",
        "## Explainable baseline models",
        "- Train/test split is chronological: first 80% of valid days for training, last 20% for test.",
        *(f"- `{row['model']}`: MAE `{row['mae_c']:.3f}°C`, RMSE `{row['rmse_c']:.3f}°C`." for _, row in metrics_df.iterrows()),
        f"- Best ML baseline: `{best_ml['model']}` with MAE `{best_ml['mae_c']:.3f}°C` and RMSE `{best_ml['rmse_c']:.3f}°C`.",
        "",
        "### Random forest feature importance",
        *top_feature_lines(top_rf, "importance_mae_drop"),
        "",
        "### Linear regression strongest coefficients",
        *top_feature_lines(top_linear, "abs_coefficient"),
        "",
        "## Rule-based nowcasting",
        *(f"- `{row['model']}`: MAE `{row['mae_c']:.3f}°C`, RMSE `{row['rmse_c']:.3f}°C`." for _, row in rule_metrics_df.iterrows()),
        f"- Best operational rule set here is `{best_rule['model']}` with MAE `{best_rule['mae_c']:.3f}°C`.",
        "- The operational rule set works best from 12:00 local onward and is anchored on current temperature plus a month-specific remaining warming term.",
        "",
        "### Practical LTAC Tmax rules",
        f"1. At 09:00 local, start with `Tmax ≈ T09 + median(monthly Tmax-T09)` using `{rules['base_delta_h09_by_month']}`.",
        "2. Add about `+0.5` to `+1.5°C` if 06-09 warming is fast, morning cloud fraction stays low, and dew-point depression is high.",
        "3. Subtract about `1` to `3°C` if BKN/OVC cloud increases through the morning, visibility drops below roughly `6 km`, or a low ceiling forms.",
        "4. Use wind mainly as a secondary correction at LTAC; temperature level and warming rate matter much more than wind direction in the ML baselines.",
        f"5. At 12:00 local, re-anchor to `T12 + median(monthly Tmax-T12)` using `{rules['base_delta_h12_by_month']}`. This noon update is the strongest simple operational nowcast.",
        "",
        "## Источники",
        f"- NOAA Access Data Service: {noaa_global_hourly_url}",
        f"- NOAA ISD station history: {noaa_history_url}",
        f"- IEM ASOS/AWOS/METAR API docs: {iem_asos_url}?help=",
        f"- IEM LTAC station page: {iem_site_url}",
    ]
    return "\n".join(lines) + "\n"
