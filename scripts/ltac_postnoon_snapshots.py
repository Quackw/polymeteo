from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Sequence

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OBS_HISTORY_PATH = ROOT / "data" / "ltac" / "processed" / "ltac_observations_clean.csv"


def weather_contains(code_string: object, patterns: Sequence[str]) -> bool:
    if pd.isna(code_string):
        return False
    text = str(code_string).upper()
    return any(pattern in text for pattern in patterns)


def circular_diff_deg(a: object, b: object) -> float:
    if pd.isna(a) or pd.isna(b):
        return np.nan
    return ((float(a) - float(b) + 180.0) % 360.0) - 180.0


def load_observation_history() -> pd.DataFrame:
    obs = pd.read_csv(
        OBS_HISTORY_PATH,
        parse_dates=["timestamp_utc", "timestamp_local"],
    )
    obs["date_local"] = pd.to_datetime(obs["date_local"]).dt.date
    obs = obs.sort_values("timestamp_local").reset_index(drop=True)
    return obs


def latest_before_timestamp(
    day_df: pd.DataFrame,
    target_ts: pd.Timestamp,
    tolerance_minutes: int = 45,
) -> Optional[pd.Series]:
    subset = day_df[day_df["timestamp_local"] <= target_ts].copy()
    if subset.empty:
        return None
    subset["delta"] = target_ts - subset["timestamp_local"]
    subset = subset[subset["delta"] <= pd.Timedelta(minutes=tolerance_minutes)]
    if subset.empty:
        return None
    return subset.sort_values("timestamp_local").iloc[-1]


def _empty_snapshot(prefix: str) -> Dict[str, object]:
    payload: Dict[str, object] = {
        f"{prefix}_matched_local_ts": pd.NaT,
        f"{prefix}_temp_c": np.nan,
        f"{prefix}_dew_point_c": np.nan,
        f"{prefix}_dew_point_depression_c": np.nan,
        f"{prefix}_slp_hpa": np.nan,
        f"{prefix}_wind_speed_kt": np.nan,
        f"{prefix}_wind_direction_deg": np.nan,
        f"{prefix}_wind_sector": np.nan,
        f"{prefix}_visibility_km": np.nan,
        f"{prefix}_cloud_fraction": np.nan,
        f"{prefix}_ceiling_ft": np.nan,
        f"{prefix}_temp_trend_30m_c": np.nan,
        f"{prefix}_temp_trend_60m_c": np.nan,
        f"{prefix}_temp_trend_120m_c": np.nan,
        f"{prefix}_pressure_trend_30m_hpa": np.nan,
        f"{prefix}_pressure_trend_60m_hpa": np.nan,
        f"{prefix}_pressure_trend_120m_hpa": np.nan,
        f"{prefix}_precip_flag": False,
        f"{prefix}_haze_flag": False,
        f"{prefix}_clear_flag": False,
        f"{prefix}_cloudy_flag": False,
    }
    return payload


def snapshot_payload(prefix: str, snap: Optional[pd.Series]) -> Dict[str, object]:
    if snap is None:
        return _empty_snapshot(prefix)

    precip_flag = weather_contains(snap["present_weather_codes"], ["RA", "SN", "DZ", "SH", "TS", "FZ"])
    haze_flag = weather_contains(snap["present_weather_codes"], ["BR", "FG", "HZ", "FU", "DU", "SA"]) or (
        pd.notna(snap["visibility_km"]) and snap["visibility_km"] < 6.0
    )
    clear_flag = (
        pd.notna(snap["cloud_fraction"])
        and snap["cloud_fraction"] <= 0.20
        and (pd.isna(snap["ceiling_ft"]) or snap["ceiling_ft"] >= 8000.0)
        and not precip_flag
    )
    cloudy_flag = (
        (pd.notna(snap["cloud_fraction"]) and snap["cloud_fraction"] >= 0.75)
        or (pd.notna(snap["ceiling_ft"]) and snap["ceiling_ft"] < 2500.0)
    )

    return {
        f"{prefix}_matched_local_ts": snap["timestamp_local"],
        f"{prefix}_temp_c": snap["air_temperature_c"],
        f"{prefix}_dew_point_c": snap["dew_point_c"],
        f"{prefix}_dew_point_depression_c": snap["dew_point_depression_c"],
        f"{prefix}_slp_hpa": snap["pressure_reference_hpa"],
        f"{prefix}_wind_speed_kt": snap["wind_speed_kt"],
        f"{prefix}_wind_direction_deg": snap["wind_direction_deg"],
        f"{prefix}_wind_sector": snap["wind_sector"],
        f"{prefix}_visibility_km": snap["visibility_km"],
        f"{prefix}_cloud_fraction": snap["cloud_fraction"],
        f"{prefix}_ceiling_ft": snap["ceiling_ft"],
        f"{prefix}_temp_trend_30m_c": snap["temp_trend_30m_c"],
        f"{prefix}_temp_trend_60m_c": snap["temp_trend_60m_c"],
        f"{prefix}_temp_trend_120m_c": snap["temp_trend_120m_c"],
        f"{prefix}_pressure_trend_30m_hpa": snap["pressure_trend_30m_hpa"],
        f"{prefix}_pressure_trend_60m_hpa": snap["pressure_trend_60m_hpa"],
        f"{prefix}_pressure_trend_120m_hpa": snap["pressure_trend_120m_hpa"],
        f"{prefix}_precip_flag": precip_flag,
        f"{prefix}_haze_flag": haze_flag,
        f"{prefix}_clear_flag": clear_flag,
        f"{prefix}_cloudy_flag": cloudy_flag,
    }
