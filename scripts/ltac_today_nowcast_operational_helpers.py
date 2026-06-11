"""Operational helper layer for LTAC current-day nowcast assembly.

These helpers build live observation views, checkpoint feature rows, and
explainability labels from already-available LTAC inputs. They do not fit
models or write published artifacts.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from astral import LocationInfo
from astral.sun import sun

from scripts.ltac_live_ingest import validate_today_observations
from scripts.ltac_quality_layers import DAY_TYPE_ORDER, augment_checkpoint_history
from scripts.ltac_runtime_paths import LIVE_INGEST_STATUS_PATH, resolve_latest_ltac_recent_iem_path
from scripts.ltac_tmax_analysis import add_lag_difference, parse_iem_csv, wind_sector
from scripts.ltac_today_nowcast_models import (
    circular_diff_deg,
    season_from_month,
    weather_contains,
)


def recent_iem_to_obs(
    *,
    live_canonical_obs_path: Path,
    local_tz,
    now_local_dt,
) -> pd.DataFrame:
    canonical_required = {
        "timestamp_utc",
        "timestamp_local",
        "date_local",
        "hour_local",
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
    }
    canonical_obs: Optional[pd.DataFrame] = None
    if live_canonical_obs_path.exists():
        live = pd.read_csv(live_canonical_obs_path)
        if canonical_required.issubset(set(live.columns)):
            obs = live.copy()
            obs["timestamp_utc"] = pd.to_datetime(obs["timestamp_utc"], utc=True, errors="coerce")
            obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], errors="coerce")
            if obs["timestamp_local"].dt.tz is None:
                obs["timestamp_local"] = obs["timestamp_local"].dt.tz_localize(
                    local_tz, nonexistent="NaT", ambiguous="NaT"
                )
            else:
                obs["timestamp_local"] = obs["timestamp_local"].dt.tz_convert(local_tz)
            obs["date_local"] = pd.to_datetime(obs["date_local"], errors="coerce").dt.date
            obs["month"] = obs["timestamp_local"].dt.month
            obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
            obs["hour_local"] = obs["timestamp_local"].dt.hour
            numeric_cols = [
                "air_temperature_c",
                "dew_point_c",
                "dew_point_depression_c",
                "pressure_reference_hpa",
                "wind_direction_deg",
                "wind_speed_kt",
                "gust_kt",
                "visibility_km",
                "cloud_fraction",
                "ceiling_ft",
                "temp_trend_30m_c",
                "temp_trend_60m_c",
                "temp_trend_120m_c",
                "pressure_trend_30m_hpa",
                "pressure_trend_60m_hpa",
                "pressure_trend_120m_hpa",
            ]
            for col in numeric_cols:
                obs[col] = pd.to_numeric(obs[col], errors="coerce")
            obs["visibility_m"] = obs["visibility_km"] * 1000.0
            obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector).combine_first(obs["wind_sector"])
            if obs["date_local"].nunique() >= 2:
                canonical_obs = obs.sort_values("timestamp_local").reset_index(drop=True)
                canonical_validation = validate_today_observations(
                    canonical_obs,
                    now_local_dt().date(),
                )
                if canonical_validation["status"] == "fresh_today_data":
                    return canonical_obs

    recent_iem_path = resolve_latest_ltac_recent_iem_path()
    if recent_iem_path is not None:
        iem = parse_iem_csv(recent_iem_path)
        obs = pd.DataFrame(
            {
                "timestamp_utc": pd.to_datetime(iem["timestamp_utc"], utc=True),
                "air_temperature_c": iem["air_temperature_iem_c"],
                "dew_point_c": iem["dew_point_iem_c"],
                "sea_level_pressure_hpa": iem["sea_level_pressure_iem_hpa"],
                "altimeter_hpa": iem["altimeter_iem_hpa"],
                "wind_direction_deg": iem["wind_direction_iem_deg"],
                "wind_speed_kt": iem["wind_speed_iem_kt"],
                "gust_kt": iem["gust_iem_kt"],
                "visibility_m": iem["visibility_iem_m"],
                "cloud_fraction": iem["cloud_fraction_iem"],
                "ceiling_ft": iem["ceiling_iem_ft"],
                "present_weather_codes": iem["present_weather_codes_iem"],
                "raw_metar": iem["raw_metar_iem"],
            }
        ).sort_values("timestamp_utc").reset_index(drop=True)
        obs["timestamp_local"] = obs["timestamp_utc"].dt.tz_convert(local_tz)
        obs["date_local"] = obs["timestamp_local"].dt.date
        obs["hour_local"] = obs["timestamp_local"].dt.hour
        obs["month"] = obs["timestamp_local"].dt.month
        obs["day_of_year"] = obs["timestamp_local"].dt.dayofyear
        obs["dew_point_depression_c"] = obs["air_temperature_c"] - obs["dew_point_c"]
        obs["pressure_reference_hpa"] = obs["sea_level_pressure_hpa"].combine_first(obs["altimeter_hpa"])
        obs["visibility_km"] = obs["visibility_m"] / 1000.0
        obs["wind_sector"] = obs["wind_direction_deg"].map(wind_sector)
        for minutes in (30, 60, 120):
            obs[f"temp_trend_{minutes}m_c"] = add_lag_difference(obs, "air_temperature_c", minutes)
            obs[f"pressure_trend_{minutes}m_hpa"] = add_lag_difference(obs, "pressure_reference_hpa", minutes)
        if canonical_obs is None:
            return obs
        canonical_latest = pd.to_datetime(canonical_obs["timestamp_local"], errors="coerce").max()
        raw_latest = pd.to_datetime(obs["timestamp_local"], errors="coerce").max()
        if pd.notna(raw_latest) and (pd.isna(canonical_latest) or raw_latest >= canonical_latest):
            return obs

    if canonical_obs is not None:
        return canonical_obs

    raise FileNotFoundError("No LTAC recent observation source is available.")


def sunrise_sunset_for(local_date: date, *, local_tz, station_lat: float, station_lon: float) -> Tuple[pd.Timestamp, pd.Timestamp]:
    location = LocationInfo(
        name="LTAC",
        region="Turkey",
        timezone=local_tz.key,
        latitude=station_lat,
        longitude=station_lon,
    )
    solar = sun(location.observer, date=local_date, tzinfo=local_tz)
    return pd.Timestamp(solar["sunrise"]), pd.Timestamp(solar["sunset"])


def latest_before(day_df: pd.DataFrame, local_date: date, hour: int, *, local_tz, tolerance_minutes: int = 45) -> Optional[pd.Series]:
    target = pd.Timestamp(datetime.combine(local_date, time(hour=hour), tzinfo=local_tz))
    subset = day_df[day_df["timestamp_local"] <= target].copy()
    if subset.empty:
        return None
    subset["delta"] = target - subset["timestamp_local"]
    subset = subset[subset["delta"] <= pd.Timedelta(minutes=tolerance_minutes)]
    if subset.empty:
        return None
    return subset.sort_values("timestamp_local").iloc[-1]


def build_current_row(
    obs: pd.DataFrame,
    current_local_dt: datetime,
    checkpoint_hour: int,
    *,
    local_tz,
    station_lat: float,
    station_lon: float,
    inference_checkpoint_hours,
    reference_df: Optional[pd.DataFrame] = None,
) -> Tuple[pd.DataFrame, Dict[str, object]]:
    local_date = current_local_dt.date()
    cutoff = pd.Timestamp(datetime.combine(local_date, time(hour=checkpoint_hour), tzinfo=local_tz))
    today = obs[obs["date_local"] == local_date].copy().sort_values("timestamp_local")
    prev_day = obs[obs["date_local"] == (local_date - timedelta(days=1))].copy().sort_values("timestamp_local")
    available = today[today["timestamp_local"] <= cutoff].copy()

    sunrise_dt, sunset_dt = sunrise_sunset_for(
        local_date,
        local_tz=local_tz,
        station_lat=station_lat,
        station_lon=station_lon,
    )
    row: Dict[str, object] = {
        "date_local": local_date,
        "month": local_date.month,
        "day_of_year": local_date.timetuple().tm_yday,
        "season": season_from_month(local_date.month),
        "sunrise_hour_local": sunrise_dt.hour + sunrise_dt.minute / 60.0,
        "sunset_hour_local": sunset_dt.hour + sunset_dt.minute / 60.0,
        "daylength_hours": (sunset_dt - sunrise_dt).total_seconds() / 3600.0,
        "prev_day_tmax_c": prev_day["air_temperature_c"].max(),
        "prev_day_tmin_c": prev_day["air_temperature_c"].min(),
    }
    row["prev_day_range_c"] = row["prev_day_tmax_c"] - row["prev_day_tmin_c"]

    for hour in inference_checkpoint_hours:
        prefix = f"h{hour:02d}"
        snap = latest_before(available, local_date, hour, local_tz=local_tz) if hour <= checkpoint_hour else None
        if snap is None:
            for suffix in [
                "temp_c",
                "dew_point_c",
                "dew_point_depression_c",
                "slp_hpa",
                "wind_speed_kt",
                "wind_direction_deg",
                "wind_sector",
                "visibility_km",
                "cloud_fraction",
                "ceiling_ft",
                "temp_trend_30m_c",
                "temp_trend_60m_c",
                "temp_trend_120m_c",
                "pressure_trend_30m_hpa",
                "pressure_trend_60m_hpa",
                "pressure_trend_120m_hpa",
            ]:
                row[f"{prefix}_{suffix}"] = np.nan
            row[f"{prefix}_precip_flag"] = False
            row[f"{prefix}_haze_flag"] = False
            row[f"{prefix}_clear_flag"] = False
            row[f"{prefix}_cloudy_flag"] = False
        else:
            row[f"{prefix}_temp_c"] = snap["air_temperature_c"]
            row[f"{prefix}_dew_point_c"] = snap["dew_point_c"]
            row[f"{prefix}_dew_point_depression_c"] = snap["dew_point_depression_c"]
            row[f"{prefix}_slp_hpa"] = snap["pressure_reference_hpa"]
            row[f"{prefix}_wind_speed_kt"] = snap["wind_speed_kt"]
            row[f"{prefix}_wind_direction_deg"] = snap["wind_direction_deg"]
            row[f"{prefix}_wind_sector"] = snap["wind_sector"]
            row[f"{prefix}_visibility_km"] = snap["visibility_km"]
            row[f"{prefix}_cloud_fraction"] = snap["cloud_fraction"]
            row[f"{prefix}_ceiling_ft"] = snap["ceiling_ft"]
            row[f"{prefix}_temp_trend_30m_c"] = snap["temp_trend_30m_c"]
            row[f"{prefix}_temp_trend_60m_c"] = snap["temp_trend_60m_c"]
            row[f"{prefix}_temp_trend_120m_c"] = snap["temp_trend_120m_c"]
            row[f"{prefix}_pressure_trend_30m_hpa"] = snap["pressure_trend_30m_hpa"]
            row[f"{prefix}_pressure_trend_60m_hpa"] = snap["pressure_trend_60m_hpa"]
            row[f"{prefix}_pressure_trend_120m_hpa"] = snap["pressure_trend_120m_hpa"]
            row[f"{prefix}_precip_flag"] = weather_contains(snap["present_weather_codes"], ["RA", "SN", "DZ", "SH", "TS", "FZ"])
            row[f"{prefix}_haze_flag"] = weather_contains(snap["present_weather_codes"], ["BR", "FG", "HZ", "FU", "DU", "SA"]) or (
                pd.notna(snap["visibility_km"]) and snap["visibility_km"] < 6.0
            )
            row[f"{prefix}_clear_flag"] = (
                pd.notna(snap["cloud_fraction"])
                and snap["cloud_fraction"] <= 0.20
                and (pd.isna(snap["ceiling_ft"]) or snap["ceiling_ft"] >= 8000.0)
                and not row[f"{prefix}_precip_flag"]
            )
            row[f"{prefix}_cloudy_flag"] = (
                (pd.notna(snap["cloud_fraction"]) and snap["cloud_fraction"] >= 0.75)
                or (pd.notna(snap["ceiling_ft"]) and snap["ceiling_ft"] < 2500.0)
            )

    row["temp_rise_06_09_c"] = row["h09_temp_c"] - row["h06_temp_c"]
    row["temp_rise_09_12_c"] = row["h12_temp_c"] - row["h09_temp_c"]
    row["temp_rise_06_12_c"] = row["h12_temp_c"] - row["h06_temp_c"]
    row["temp_rise_12_14_c"] = row["h14_temp_c"] - row["h12_temp_c"]
    row["temp_rise_09_14_c"] = row["h14_temp_c"] - row["h09_temp_c"]
    row["temp_rise_06_14_c"] = row["h14_temp_c"] - row["h06_temp_c"]
    row["pressure_change_06_09_hpa"] = row["h09_slp_hpa"] - row["h06_slp_hpa"]
    row["pressure_change_09_12_hpa"] = row["h12_slp_hpa"] - row["h09_slp_hpa"]
    row["pressure_change_12_14_hpa"] = row["h14_slp_hpa"] - row["h12_slp_hpa"]
    row["cloud_change_06_09"] = row["h09_cloud_fraction"] - row["h06_cloud_fraction"]
    row["cloud_change_09_12"] = row["h12_cloud_fraction"] - row["h09_cloud_fraction"]
    row["cloud_change_12_14"] = row["h14_cloud_fraction"] - row["h12_cloud_fraction"]
    row["wind_turn_06_09_deg"] = circular_diff_deg(row["h09_wind_direction_deg"], row["h06_wind_direction_deg"])
    row["wind_turn_09_12_deg"] = circular_diff_deg(row["h12_wind_direction_deg"], row["h09_wind_direction_deg"])
    row["wind_turn_12_14_deg"] = circular_diff_deg(row["h14_wind_direction_deg"], row["h12_wind_direction_deg"])
    row["visibility_change_06_09_km"] = row["h09_visibility_km"] - row["h06_visibility_km"]
    row["visibility_change_09_12_km"] = row["h12_visibility_km"] - row["h09_visibility_km"]
    row["visibility_change_06_12_km"] = row["h12_visibility_km"] - row["h06_visibility_km"]
    row["visibility_change_12_14_km"] = row["h14_visibility_km"] - row["h12_visibility_km"]
    row["ceiling_change_06_09_ft"] = row["h09_ceiling_ft"] - row["h06_ceiling_ft"]
    row["ceiling_change_09_12_ft"] = row["h12_ceiling_ft"] - row["h09_ceiling_ft"]
    row["ceiling_change_12_14_ft"] = row["h14_ceiling_ft"] - row["h12_ceiling_ft"]
    row["wind_speed_change_06_09_kt"] = row["h09_wind_speed_kt"] - row["h06_wind_speed_kt"]
    row["wind_speed_change_09_12_kt"] = row["h12_wind_speed_kt"] - row["h09_wind_speed_kt"]
    row["wind_speed_change_12_14_kt"] = row["h14_wind_speed_kt"] - row["h12_wind_speed_kt"]
    if checkpoint_hour >= 14:
        upto_14 = today[today["timestamp_local"] <= pd.Timestamp(datetime.combine(local_date, time(14, 0), tzinfo=local_tz))].copy()
        row["max_temp_so_far_14_c"] = upto_14["air_temperature_c"].max() if not upto_14.empty else np.nan
        row["obs_count_to_14"] = int(len(upto_14))
    else:
        row["max_temp_so_far_14_c"] = np.nan
        row["obs_count_to_14"] = np.nan

    morning = available[
        (available["timestamp_local"] >= pd.Timestamp(datetime.combine(local_date, time(6, 0), tzinfo=local_tz)))
        & (available["timestamp_local"] <= cutoff)
    ].copy()
    row["morning_cloud_fraction_mean"] = morning["cloud_fraction"].mean()
    row["morning_cloud_fraction_max"] = morning["cloud_fraction"].max()
    row["morning_ceiling_ft_min"] = morning["ceiling_ft"].min()
    row["morning_visibility_km_mean"] = morning["visibility_km"].mean()
    row["morning_visibility_km_min"] = morning["visibility_km"].min()
    row["morning_wind_speed_kt_mean"] = morning["wind_speed_kt"].mean()
    row["morning_dew_point_depression_mean_c"] = morning["dew_point_depression_c"].mean()
    row["morning_temp_trend_60m_mean_c"] = morning["temp_trend_60m_c"].mean()
    row["morning_pressure_trend_60m_mean_hpa"] = morning["pressure_trend_60m_hpa"].mean()
    row["morning_precip_flag"] = bool(morning["present_weather_codes"].dropna().map(lambda x: weather_contains(x, ["RA", "SN", "DZ", "SH", "TS", "FZ"])).any())
    row["morning_haze_flag"] = bool(
        morning["present_weather_codes"].dropna().map(lambda x: weather_contains(x, ["BR", "FG", "HZ", "FU", "DU", "SA"])).any()
        or (pd.notna(row["morning_visibility_km_min"]) and row["morning_visibility_km_min"] < 6.0)
    )
    row["clear_sky_morning_flag"] = bool(
        pd.notna(row["morning_cloud_fraction_mean"])
        and row["morning_cloud_fraction_mean"] <= 0.20
        and (pd.isna(row["morning_ceiling_ft_min"]) or row["morning_ceiling_ft_min"] >= 8000.0)
        and not row["morning_precip_flag"]
    )
    row["cloudy_morning_flag"] = bool(
        (pd.notna(row["morning_cloud_fraction_mean"]) and row["morning_cloud_fraction_mean"] >= 0.75)
        or (pd.notna(row["morning_ceiling_ft_min"]) and row["morning_ceiling_ft_min"] < 2500.0)
    )

    latest_obs = today.sort_values("timestamp_local").iloc[-1] if not today.empty else None
    after_checkpoint = today[today["timestamp_local"] > cutoff].copy()
    live_context = {
        "obs_count_today": int(len(today)),
        "obs_count_prev_day": int(len(prev_day)),
        "input_observation_cutoff_local": cutoff.isoformat(),
        "feature_latest_obs_used_local": available["timestamp_local"].max().isoformat() if not available.empty else None,
        "latest_obs_local": latest_obs["timestamp_local"].isoformat() if latest_obs is not None else None,
        "latest_obs_temp_c": float(latest_obs["air_temperature_c"]) if latest_obs is not None and pd.notna(latest_obs["air_temperature_c"]) else None,
        "latest_obs_cloud_fraction": float(latest_obs["cloud_fraction"]) if latest_obs is not None and pd.notna(latest_obs["cloud_fraction"]) else None,
        "latest_obs_visibility_km": float(latest_obs["visibility_km"]) if latest_obs is not None and pd.notna(latest_obs["visibility_km"]) else None,
        "max_obs_since_checkpoint_c": float(after_checkpoint["air_temperature_c"].max()) if not after_checkpoint.empty else None,
        "latest_post_checkpoint_temp_trend_60m_c": float(after_checkpoint["temp_trend_60m_c"].dropna().iloc[-1]) if after_checkpoint["temp_trend_60m_c"].dropna().any() else None,
        "latest_raw_metar": latest_obs["raw_metar"] if latest_obs is not None else None,
    }
    row_df = pd.DataFrame([row])
    for hour in inference_checkpoint_hours:
        row_df = augment_checkpoint_history(row_df, hour, reference_df=reference_df)
    return row_df, live_context


def scenario_label(current_row: pd.Series, live_context: Dict[str, object]) -> str:
    labels = [
        current_row.get("h12_day_type_label"),
        current_row.get("h09_day_type_label"),
        current_row.get("h06_day_type_label"),
    ]
    base = next((str(item) for item in labels if pd.notna(item) and str(item) in DAY_TYPE_ORDER), "humid/limited heating")
    latest_cloud = live_context.get("latest_obs_cloud_fraction")
    if current_row.get("h12_precip_flag") or current_row.get("morning_precip_flag"):
        return "unstable transition day"
    if (
        latest_cloud is not None
        and pd.notna(current_row.get("h12_cloud_fraction"))
        and latest_cloud >= float(current_row["h12_cloud_fraction"]) + 0.25
        and base == "clear dry heating"
    ):
        return "cloudy suppression"
    return base


def confidence_label(interval_width: float, scenario: str) -> str:
    if scenario in {"unstable transition day", "advection day"} or interval_width > 4.5:
        return "low"
    if interval_width > 3.2:
        return "medium"
    return "high"


def live_adjustment(
    base_forecast: float,
    interval: Tuple[float, float],
    current_row: pd.Series,
    live_context: Dict[str, object],
    current_local_dt: datetime,
) -> Tuple[float, Tuple[float, float], List[str]]:
    forecast = float(base_forecast)
    lower, upper = interval
    adjustments: List[str] = []
    latest_temp = live_context.get("latest_obs_temp_c")
    latest_trend = live_context.get("latest_post_checkpoint_temp_trend_60m_c")
    latest_cloud = live_context.get("latest_obs_cloud_fraction")
    max_since_checkpoint = live_context.get("max_obs_since_checkpoint_c")

    if max_since_checkpoint is not None:
        forecast = max(forecast, float(max_since_checkpoint))
        lower = max(lower, float(max_since_checkpoint) - 0.2)

    if latest_temp is not None and current_local_dt.hour >= 15:
        if latest_trend is not None and latest_trend <= 0.4:
            forecast = min(forecast, float(latest_temp) + 0.8)
            upper = min(upper, float(latest_temp) + 1.2)
            adjustments.append("warming stalled after noon; trimmed the upper tail")
        if latest_cloud is not None and latest_cloud >= 0.375 and pd.notna(current_row.get("h12_cloud_fraction")) and latest_cloud > float(current_row["h12_cloud_fraction"]):
            forecast -= 0.3
            lower -= 0.1
            upper -= 0.3
            adjustments.append("cloud cover increased after the noon checkpoint; nudged Tmax down")

    if max_since_checkpoint is not None:
        forecast = max(forecast, float(max_since_checkpoint))
        lower = max(lower, float(max_since_checkpoint) - 0.2)
        upper = max(upper, forecast)

    forecast = round(forecast, 1)
    lower = round(min(lower, forecast), 1)
    upper = round(max(upper, forecast), 1)
    return forecast, (lower, upper), adjustments


def driver_list(
    current_row: pd.Series,
    scenario: str,
    live_context: Dict[str, object],
    current_local_dt: datetime,
    *,
    local_tz,
) -> List[str]:
    drivers: List[str] = []
    if pd.notna(current_row.get("h12_temp_c")):
        drivers.append(f"`T12` near {current_row['h12_temp_c']:.1f}°C anchors the forecast")
    if pd.notna(current_row.get("temp_rise_06_12_c")):
        drivers.append(f"06-12 warming reached {current_row['temp_rise_06_12_c']:.1f}°C")
    if pd.notna(current_row.get("h12_dew_point_depression_c")):
        drivers.append(f"dryness at noon (`T-Td` {current_row['h12_dew_point_depression_c']:.1f}°C) favors daytime heating")
    if pd.notna(current_row.get("h12_heating_rate_since_sunrise_c_per_hr")):
        drivers.append(f"heating since sunrise ran near {current_row['h12_heating_rate_since_sunrise_c_per_hr']:.2f}°C/h")
    if pd.notna(current_row.get("h12_temperature_flattening_score")) and current_row["h12_temperature_flattening_score"] >= 0.35:
        drivers.append("warming already showed some flattening by noon")
    if current_row.get("h12_clear_flag"):
        drivers.append("morning and noon cloud cover stayed mostly light")
    elif current_row.get("h12_cloudy_flag"):
        drivers.append("cloud cover was already material by noon")
    if pd.notna(current_row.get("analog_top3_mean_tmax_c")) and pd.notna(current_row.get("analog_similarity_best")):
        drivers.append(
            f"closest historical analogs cluster near {current_row['analog_top3_mean_tmax_c']:.1f}°C "
            f"(best similarity {current_row['analog_similarity_best']:.2f})"
        )
    if live_context.get("latest_obs_temp_c") is not None and current_local_dt.hour >= 15:
        drivers.append(
            f"latest observed temperature is {float(live_context['latest_obs_temp_c']):.1f}°C at "
            f"{pd.Timestamp(live_context['latest_obs_local']).tz_convert(local_tz).strftime('%H:%M')} local"
        )
    if scenario == "cloudy suppression":
        drivers.append("cloud growth is suppressing the remaining upside")
    return drivers[:5]


def summarize_live_obs_status(
    obs: pd.DataFrame,
    *,
    target_local_date: Optional[date],
    now_local_dt,
) -> Dict[str, object]:
    target = target_local_date or now_local_dt().date()
    validation = validate_today_observations(obs, target)
    validation["target_local_date"] = validation.pop("target_local_day")
    if LIVE_INGEST_STATUS_PATH.exists():
        try:
            ingest_payload = json.loads(LIVE_INGEST_STATUS_PATH.read_text(encoding="utf-8"))
        except Exception:
            ingest_payload = {}
        if (
            str(ingest_payload.get("today_data_status")) == "dns_unavailable"
            and str(target) == str(ingest_payload.get("live_data_target_date", target))
        ) or (
            str(ingest_payload.get("today_data_status")) == "dns_unavailable"
            and str(target) == str(ingest_payload.get("as_of_local", ""))[:10]
        ):
            validation["status"] = "dns_unavailable"
            validation["reasons"] = ingest_payload.get("today_validation_reasons", validation.get("reasons", []))
            validation["validation_checks"] = ingest_payload.get("today_validation_checks", validation.get("validation_checks", {}))
            validation["quarantine_mode"] = ingest_payload.get("quarantine_mode", True)
            validation["quarantine_staging_path"] = ingest_payload.get("today_quarantine_staging_path")
    return validation
