from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd


REQUIRED_GROUPS = {"temperature", "dew_point", "pressure", "wind", "visibility"}
OPTIONAL_GROUPS = {"cloud_ceiling", "gust"}


def coverage_for_dates(series: pd.Series) -> Tuple[Optional[str], Optional[str]]:
    nonnull = series.dropna()
    if nonnull.empty:
        return None, None
    values = pd.to_datetime(nonnull)
    return str(values.min().date()), str(values.max().date())


def obs_group_masks(obs: pd.DataFrame) -> Dict[str, pd.Series]:
    return {
        "temperature": obs["air_temperature_c"].between(-35, 50, inclusive="both"),
        "dew_point": obs["dew_point_c"].between(-50, 35, inclusive="both"),
        "pressure": obs["pressure_reference_hpa"].between(850, 1100, inclusive="both"),
        "wind": obs["wind_speed_kt"].between(0, 80, inclusive="both"),
        "cloud_ceiling": (
            obs["cloud_fraction"].between(0, 1, inclusive="both")
            | obs["ceiling_ft"].between(0, 25000, inclusive="both")
        ),
        "visibility": obs["visibility_km"].between(0, 40, inclusive="both"),
        "gust": obs["gust_kt"].between(0, 80, inclusive="both"),
    }


def checkpoint_group_masks(hist: pd.DataFrame, hour: int) -> Dict[str, pd.Series]:
    prefix = f"h{hour:02d}"
    cloud = hist[f"{prefix}_cloud_fraction"].copy()
    ceiling = hist[f"{prefix}_ceiling_ft"].copy()
    visibility = hist[f"{prefix}_visibility_km"].copy()
    wind = hist[f"{prefix}_wind_speed_kt"].copy()
    for base_name, series in [
        ("cloud_fraction_snap", cloud),
        ("ceiling_ft_snap", ceiling),
        ("visibility_km_snap", visibility),
        ("wind_speed_kt_snap", wind),
    ]:
        snap_col = f"{prefix}_{base_name}"
        if snap_col in hist.columns:
            if base_name.startswith("cloud"):
                cloud = cloud.combine_first(hist[snap_col])
            elif base_name.startswith("ceiling"):
                ceiling = ceiling.combine_first(hist[snap_col])
            elif base_name.startswith("visibility"):
                visibility = visibility.combine_first(hist[snap_col])
            elif base_name.startswith("wind_speed"):
                wind = wind.combine_first(hist[snap_col])

    masks = {
        "temperature": hist[f"{prefix}_temp_c"].between(-35, 50, inclusive="both"),
        "dew_point": hist[f"{prefix}_dew_point_c"].between(-50, 35, inclusive="both"),
        "pressure": hist[f"{prefix}_slp_hpa"].between(850, 1100, inclusive="both"),
        "wind": wind.between(0, 80, inclusive="both"),
        "cloud_ceiling": (
            cloud.between(0, 1, inclusive="both")
            | ceiling.between(0, 25000, inclusive="both")
        ),
        "visibility": visibility.between(0, 40, inclusive="both"),
    }
    masks["gust"] = pd.Series(False, index=hist.index)
    return masks


def classify_coverage(group_name: str, completeness: float) -> str:
    if group_name in REQUIRED_GROUPS:
        if completeness >= 0.95:
            return "valid"
        if completeness >= 0.80:
            return "marginal"
        return "invalid"
    if completeness >= 0.60:
        return "valid"
    if completeness >= 0.30:
        return "marginal"
    return "invalid"


def periodize_dates(series: pd.Series, freq: str) -> pd.Series:
    dt = pd.to_datetime(series)
    if freq == "year":
        return dt.dt.year.astype(str)
    if freq == "month":
        return dt.dt.strftime("%Y-%m")
    raise ValueError(f"Unsupported freq: {freq}")


def coverage_table_from_obs(obs: pd.DataFrame, freq: str) -> pd.DataFrame:
    df = obs.copy()
    df["period_key"] = periodize_dates(df["timestamp_local"], freq)
    rows = []
    masks = obs_group_masks(df)
    for period_key, group in df.groupby("period_key", sort=True):
        idx = group.index
        n = len(group)
        for group_name, mask in masks.items():
            completeness = float(mask.loc[idx].fillna(False).mean()) if n else np.nan
            rows.append(
                {
                    "scope": f"obs_{freq}",
                    "period_key": period_key,
                    "checkpoint_local": "ALL",
                    "group_name": group_name,
                    "rows": n,
                    "completeness": round(completeness, 4),
                    "status": classify_coverage(group_name, completeness),
                }
            )
    return pd.DataFrame(rows)


def coverage_table_from_hist(hist: pd.DataFrame, freq: Optional[str]) -> pd.DataFrame:
    df = hist.copy()
    if freq:
        df["period_key"] = periodize_dates(pd.to_datetime(df["date_local"]), freq)
    else:
        df["period_key"] = "ALL"
    rows = []
    for hour in (6, 9, 12):
        masks = checkpoint_group_masks(df, hour)
        for period_key, group in df.groupby("period_key", sort=True):
            idx = group.index
            n = len(group)
            for group_name, mask in masks.items():
                completeness = float(mask.loc[idx].fillna(False).mean()) if n else np.nan
                rows.append(
                    {
                        "scope": f"checkpoint_{freq or 'overall'}",
                        "period_key": period_key,
                        "checkpoint_local": f"{hour:02d}:00",
                        "group_name": group_name,
                        "rows": n,
                        "completeness": round(completeness, 4),
                        "status": classify_coverage(group_name, completeness),
                    }
                )
    return pd.DataFrame(rows)


def build_coverage_audit(obs: pd.DataFrame, hist: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    return {
        "obs_yearly": coverage_table_from_obs(obs, "year"),
        "obs_monthly": coverage_table_from_obs(obs, "month"),
        "checkpoint_overall": coverage_table_from_hist(hist, None),
        "checkpoint_yearly": coverage_table_from_hist(hist, "year"),
        "checkpoint_monthly": coverage_table_from_hist(hist, "month"),
    }
