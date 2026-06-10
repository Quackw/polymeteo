"""Tmin archive, bucket, and night classification helpers for Paris Tmin market."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

from legacy.paris_tmin_market.io_format import _mean_present
from legacy.paris_tmin_market.paths import (
    EXPECTED_NIGHT_OBS_COUNT_30MIN,
    MARKET_NIGHT_END_HOUR_UTC,
    MARKET_NIGHT_START_HOUR_UTC,
    MARKET_STATION,
    SUPPORT_STATION,
)


class TminObservation(Protocol):
    station: str
    timestamp_utc: datetime
    timestamp_local: datetime
    temperature_c: Optional[float]
    dew_point_c: Optional[float]
    humidity_pct: Optional[float]
    wind_speed_mps: Optional[float]
    cloud_code: str
    cloud_cover_pct: Optional[float]


def market_date_for_night_window(timestamp_utc: datetime) -> str:
    """Map UTC observation to market date using local-day settlement start.

    For the April 26 event Polymarket reports gameStartTime 22:00 UTC, which is
    00:00 Paris local during CEST.  The cold-settlement window therefore starts
    at 22:00 UTC on the previous date.  Earlier 20:00-22:00 UTC observations are
    useful lead-context for cooling, but not settlement Tmin truth.
    """
    if timestamp_utc.hour >= MARKET_NIGHT_START_HOUR_UTC:
        market_date = timestamp_utc.date() + timedelta(days=1)
    elif timestamp_utc.hour < MARKET_NIGHT_END_HOUR_UTC or (
        timestamp_utc.hour == MARKET_NIGHT_END_HOUR_UTC and timestamp_utc.minute == 0
    ):
        market_date = timestamp_utc.date()
    else:
        market_date = timestamp_utc.date()
    return market_date.isoformat()


def in_market_night_window(timestamp_utc: datetime) -> bool:
    return timestamp_utc.hour >= MARKET_NIGHT_START_HOUR_UTC or timestamp_utc.hour < MARKET_NIGHT_END_HOUR_UTC or (
        timestamp_utc.hour == MARKET_NIGHT_END_HOUR_UTC and timestamp_utc.minute == 0
    )


def build_tmin_archive(
    market_observations: Sequence[TminObservation],
    support_observations: Sequence[TminObservation] = (),
) -> List[Dict[str, Any]]:
    support_by_date = _support_tmin_by_market_date(support_observations)
    grouped: Dict[str, List[TminObservation]] = defaultdict(list)
    for obs in market_observations:
        if obs.temperature_c is None or not in_market_night_window(obs.timestamp_utc):
            continue
        grouped[market_date_for_night_window(obs.timestamp_utc)].append(obs)

    rows: List[Dict[str, Any]] = []
    for market_date in sorted(grouped):
        observations = sorted(grouped[market_date], key=lambda item: item.timestamp_utc)
        temps = [obs.temperature_c for obs in observations if obs.temperature_c is not None]
        if not temps:
            continue
        min_obs = min(observations, key=lambda item: item.temperature_c if item.temperature_c is not None else 999.0)
        start_obs = _closest_observation(observations, target_hour_utc=MARKET_NIGHT_START_HOUR_UTC)
        morning_obs = _closest_observation(observations, target_hour_utc=6)
        avg_cloud = _mean_present(obs.cloud_cover_pct for obs in observations)
        avg_wind = _mean_present(obs.wind_speed_mps for obs in observations)
        avg_humidity = _mean_present(obs.humidity_pct for obs in observations)
        avg_dew_deficit = _mean_present(
            (obs.temperature_c - obs.dew_point_c)
            for obs in observations
            if obs.temperature_c is not None and obs.dew_point_c is not None
        )
        rcp = None
        if start_obs and start_obs.temperature_c is not None:
            rcp = round(start_obs.temperature_c - min_obs.temperature_c, 2)

        night_type = classify_night_type(
            avg_cloud_cover_pct=avg_cloud,
            avg_wind_mps=avg_wind,
            avg_humidity_pct=avg_humidity,
            avg_dewpoint_deficit_c=avg_dew_deficit,
        )
        support = support_by_date.get(market_date, {})
        support_tmin = support.get("support_tmin_c")
        uhi_delta = None
        if support_tmin is not None:
            uhi_delta = round(min_obs.temperature_c - float(support_tmin), 2)

        rows.append(
            {
                "market_date": market_date,
                "station": MARKET_STATION,
                "night_window_utc": f"{_window_start_utc(market_date)}->{market_date}T06:00Z",
                "observation_count": len(observations),
                "expected_min_obs_count": EXPECTED_NIGHT_OBS_COUNT_30MIN,
                "coverage_rate": round(min(1.0, len(observations) / EXPECTED_NIGHT_OBS_COUNT_30MIN), 4),
                "tmin_c": round(min_obs.temperature_c, 2),
                "tmin_time_utc": min_obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
                "tmin_time_local": min_obs.timestamp_local.strftime("%Y-%m-%d %H:%M"),
                "temp_start_utc_c": None if not start_obs else start_obs.temperature_c,
                "start_hour_utc": MARKET_NIGHT_START_HOUR_UTC,
                "temp_06utc_c": None if not morning_obs else morning_obs.temperature_c,
                "rcp_c": rcp,
                "avg_cloud_cover_pct": None if avg_cloud is None else round(avg_cloud, 1),
                "avg_wind_mps": None if avg_wind is None else round(avg_wind, 2),
                "avg_humidity_pct": None if avg_humidity is None else round(avg_humidity, 1),
                "avg_dewpoint_deficit_c": None if avg_dew_deficit is None else round(avg_dew_deficit, 2),
                "cloud_code_at_tmin": min_obs.cloud_code,
                "wind_mps_at_tmin": min_obs.wind_speed_mps,
                "humidity_pct_at_tmin": min_obs.humidity_pct,
                "dew_point_c_at_tmin": min_obs.dew_point_c,
                "night_type": night_type,
                "tmin_bucket": tmin_bucket(min_obs.temperature_c),
                "support_station": SUPPORT_STATION if support else "",
                "support_tmin_c": support_tmin,
                "support_tmin_time_utc": support.get("support_tmin_time_utc", ""),
                "market_minus_support_delta_c": uhi_delta,
            }
        )
    return rows


def classify_night_type(
    *,
    avg_cloud_cover_pct: Optional[float],
    avg_wind_mps: Optional[float],
    avg_humidity_pct: Optional[float],
    avg_dewpoint_deficit_c: Optional[float],
) -> str:
    cloud_missing = avg_cloud_cover_pct is None
    cloud = avg_cloud_cover_pct if avg_cloud_cover_pct is not None else 50.0
    wind = avg_wind_mps if avg_wind_mps is not None else 3.0
    humidity = avg_humidity_pct if avg_humidity_pct is not None else 70.0
    deficit = avg_dewpoint_deficit_c if avg_dewpoint_deficit_c is not None else 4.0

    if wind > 4.0:
        return "Breezy Mixed Night"
    if humidity >= 82.0 or deficit <= 2.0:
        return "Humid Heavy Night"
    if cloud_missing:
        if wind <= 3.5 and deficit >= 3.0:
            return "Cloud-Unknown Radiative-Leaning Night"
        return "Cloud-Unknown Mixed Night"
    if cloud <= 25.0 and wind <= 2.6 and deficit >= 3.0:
        return "Clear Radiative Night"
    if cloud >= 60.0:
        return "Cloud-Capped Night"
    if cloud <= 35.0 and wind <= 3.5:
        return "Clear Radiative Night"
    return "Breezy Mixed Night"


def tmin_bucket(value_c: float) -> str:
    value = int(round(value_c))
    if value <= 2:
        return "≤2"
    if value >= 12:
        return "≥12"
    return str(value)


def tmin_bucket_sort_key(bucket: str) -> Tuple[int, int]:
    text = str(bucket or "")
    if text.startswith("≤"):
        return (0, int(text[1:] or 0))
    if text.startswith("≥"):
        return (2, int(text[1:] or 999))
    try:
        return (1, int(text))
    except ValueError:
        return (9, 999)


def _support_tmin_by_market_date(observations: Sequence[TminObservation]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[TminObservation]] = defaultdict(list)
    for obs in observations:
        if obs.temperature_c is None or not in_market_night_window(obs.timestamp_utc):
            continue
        grouped[market_date_for_night_window(obs.timestamp_utc)].append(obs)
    output: Dict[str, Dict[str, Any]] = {}
    for market_date, obs_rows in grouped.items():
        min_obs = min(obs_rows, key=lambda item: item.temperature_c if item.temperature_c is not None else 999.0)
        output[market_date] = {
            "support_tmin_c": round(min_obs.temperature_c, 2),
            "support_tmin_time_utc": min_obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
        }
    return output


def _closest_observation(observations: Sequence[TminObservation], target_hour_utc: int) -> Optional[TminObservation]:
    candidates = [obs for obs in observations if obs.timestamp_utc.hour == target_hour_utc]
    if not candidates:
        return None
    return min(candidates, key=lambda item: abs(item.timestamp_utc.minute))


def _window_start_utc(market_date: str) -> str:
    try:
        date = datetime.fromisoformat(market_date).date()
    except ValueError:
        return ""
    return f"{(date - timedelta(days=1)).isoformat()}T{MARKET_NIGHT_START_HOUR_UTC:02d}:00Z"
