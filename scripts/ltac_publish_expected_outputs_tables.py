"""Table-preparation helpers for LTAC expected-output publishing.

These helpers prepare in-memory dataframes for the publisher. They do not
write output files, publish live surfaces, or mutate runtime state.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Sequence

import pandas as pd

from scripts.ltac_postnoon_rolling import feature_set_14
from scripts.ltac_today_nowcast import feature_sets as checkpoint_feature_sets_12


def best_models_table(summary_df: pd.DataFrame, checkpoint_hours: Sequence[int]) -> pd.DataFrame:
    rows = []
    for hour in checkpoint_hours:
        subset = summary_df[summary_df["forecast_hour_local"] == hour].copy()
        if subset.empty:
            continue
        rows.append(subset.iloc[0].to_dict())
    return pd.DataFrame(rows)


def full_feature_list(hist: pd.DataFrame, hour: int) -> List[str]:
    if hour == 14:
        feature_candidates = feature_set_14(hist)
    else:
        feature_candidates = checkpoint_feature_sets_12()[hour]
    return [
        col
        for col in feature_candidates
        if col in hist.columns and hist[col].notna().any()
    ]


def build_daily_targets(daily: pd.DataFrame) -> pd.DataFrame:
    daily = daily.copy()
    daily["valid_tmax_day"] = (
        daily["valid_tmax_day"].astype(str).str.lower().map({"true": True, "false": False}).fillna(False)
    )
    target_cols = [
        "date_local",
        "tmax_c",
        "tmax_time_local",
        "tmin_c",
        "tmin_time_local",
        "sunrise_local",
        "sunset_local",
        "daylength_hours",
        "obs_count",
        "obs_count_morning",
        "obs_count_afternoon",
        "valid_tmax_day",
        "has_afternoon_observation",
    ]
    out = daily.loc[daily["valid_tmax_day"], target_cols].copy()
    out = out.rename(columns={"tmax_c": "daily_tmax", "tmin_c": "daily_tmin"})
    return out


def build_intraday_feature_table(hist: pd.DataFrame, checkpoint_hours: Sequence[int]) -> pd.DataFrame:
    frames = []
    for hour in checkpoint_hours:
        cols = ["date_local", "tmax_c", "tmin_c"] + full_feature_list(hist, hour)
        frame = hist[cols].copy()
        frame.insert(1, "checkpoint_local", f"{hour:02d}:00")
        frames.append(frame)
    return pd.concat(frames, ignore_index=True, sort=False)


def latest_available_local_datetime(recent_obs: pd.DataFrame) -> datetime:
    today_date = recent_obs["timestamp_local"].dt.date.max()
    today = recent_obs[recent_obs["timestamp_local"].dt.date == today_date].copy()
    return pd.Timestamp(today["timestamp_local"].max()).to_pydatetime()
