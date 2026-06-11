"""Canonical merge/window helpers for LTAC live ingest.

These helpers operate only on in-memory canonical observation frames. They do
not fetch providers, publish files, or write runtime health artifacts.
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


def filter_window(obs: pd.DataFrame, start_local: datetime, end_local: datetime) -> pd.DataFrame:
    filtered = obs[
        (obs["timestamp_local"] >= pd.Timestamp(start_local))
        & (obs["timestamp_local"] <= pd.Timestamp(end_local))
    ].copy()
    return filtered.sort_values("timestamp_local").reset_index(drop=True)


def merge_canonical_pair(primary: pd.DataFrame, secondary: pd.DataFrame) -> pd.DataFrame:
    merged = primary.copy().sort_values("timestamp_utc").reset_index(drop=True)
    merged["aux_source"] = merged["aux_source"].fillna("")

    secondary_prefixed = secondary.sort_values("timestamp_utc").reset_index(drop=True).add_prefix("secondary__")
    merged = pd.merge_asof(
        merged,
        secondary_prefixed,
        left_on="timestamp_utc",
        right_on="secondary__timestamp_utc",
        direction="nearest",
        tolerance=pd.Timedelta(minutes=5),
    )

    fill_cols = [
        "air_temperature_c",
        "dew_point_c",
        "dew_point_depression_c",
        "pressure_reference_hpa",
        "wind_direction_deg",
        "wind_sector",
        "wind_speed_kt",
        "gust_kt",
        "visibility_km",
        "cloud_fraction",
        "ceiling_ft",
        "present_weather_codes",
        "raw_metar",
        "temp_trend_30m_c",
        "temp_trend_60m_c",
        "temp_trend_120m_c",
        "pressure_trend_30m_hpa",
        "pressure_trend_60m_hpa",
        "pressure_trend_120m_hpa",
    ]
    for col in fill_cols:
        sec_col = f"secondary__{col}"
        if sec_col in merged.columns:
            merged[col] = merged[col].combine_first(merged[sec_col])

    match_mask = merged["secondary__timestamp_utc"].notna()
    merged.loc[match_mask, "aux_source"] = np.where(
        merged.loc[match_mask, "aux_source"].astype(str).str.len() > 0,
        merged.loc[match_mask, "aux_source"].astype(str) + "; " + merged.loc[match_mask, "secondary__source"].astype(str),
        merged.loc[match_mask, "secondary__source"].astype(str),
    )

    secondary_only = secondary[
        ~secondary["timestamp_utc"].isin(
            merged.loc[match_mask, "secondary__timestamp_utc"].dropna().tolist()
        )
    ].copy()
    combined = pd.concat(
        [merged[[col for col in merged.columns if not col.startswith("secondary__")]], secondary_only],
        ignore_index=True,
        sort=False,
    )
    return combined.sort_values(["timestamp_utc", "source"]).drop_duplicates(subset=["timestamp_utc"], keep="first").reset_index(drop=True)


def canonical_union(
    iem_obs: Optional[pd.DataFrame],
    noaa_obs: Optional[pd.DataFrame],
    metar_obs: Optional[pd.DataFrame],
    madis_obs: Optional[pd.DataFrame],
    prefer_noaa_primary: bool,
) -> Tuple[pd.DataFrame, str]:
    available: List[pd.DataFrame] = []
    if prefer_noaa_primary:
        candidates = [noaa_obs, iem_obs, metar_obs, madis_obs]
    else:
        candidates = [iem_obs, metar_obs, noaa_obs, madis_obs]
    for item in candidates:
        if item is not None and not item.empty:
            available.append(item)
    if not available:
        raise RuntimeError("No live sources available to build canonical LTAC observations.")
    if len(available) == 1:
        source_name = str(available[0]["source"].iloc[0]).lower()
        return available[0].copy(), f"{source_name}_only"

    combined = available[0].copy()
    for secondary in available[1:]:
        combined = merge_canonical_pair(combined, secondary)
    return combined.reset_index(drop=True), "multi_source_union"


def compute_delay_and_gaps(obs: pd.DataFrame, as_of_local: datetime) -> Dict[str, object]:
    if obs.empty:
        return {
            "latest_obs_local": None,
            "delay_minutes": None,
            "max_gap_minutes": None,
            "gap_count_over_90m": 0,
        }
    ordered = obs.sort_values("timestamp_local").copy()
    latest_obs_local = pd.Timestamp(ordered["timestamp_local"].max()).to_pydatetime()
    delay_minutes = float((as_of_local - latest_obs_local).total_seconds() / 60.0)
    gap_minutes = ordered["timestamp_local"].diff().dropna().dt.total_seconds().div(60.0)
    return {
        "latest_obs_local": latest_obs_local.isoformat(),
        "delay_minutes": round(delay_minutes, 1),
        "max_gap_minutes": round(float(gap_minutes.max()), 1) if not gap_minutes.empty else None,
        "gap_count_over_90m": int((gap_minutes > 90).sum()) if not gap_minutes.empty else 0,
    }
