"""
Shadow helpers for overnight low-temperature analysis.

This module is intentionally side-effect free.  It does not change live truth,
settlement logic, alerts, or Telegram routing.  The first target city is LFPG /
Paris, but the functions are generic enough for future city-level shadow audits.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import sqrt
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence
from zoneinfo import ZoneInfo


PARIS_ICAO = "LFPG"
PARIS_TZ = "Europe/Paris"

COLD_MARKET_SEGMENTS = {"evening", "night", "morning"}
_LOW_MIN_PRESERVE_SUFFIXES = ("min_c", "min_time_local", "count")


@dataclass(frozen=True)
class NightLowObservation:
    icao: str
    local_date: str
    local_time: str
    timestamp_utc: Optional[str]
    temperature_c: float
    segment: str
    dew_point_c: Optional[float] = None
    humidity_pct: Optional[float] = None
    wind_kt: Optional[float] = None
    cloud_cover_pct: Optional[float] = None
    precipitation_mm: Optional[float] = None
    pressure_hpa: Optional[float] = None
    source_name: str = "unknown"


def classify_night_low_segment(local_time: str) -> str:
    """Classify a local HH:MM timestamp into the low-temp analysis segment."""
    hour = int(str(local_time).split(":", 1)[0])
    if 0 <= hour <= 5:
        return "night"
    if 6 <= hour <= 10:
        return "morning"
    if 11 <= hour <= 17:
        return "day"
    if 18 <= hour <= 23:
        return "evening"
    return "unknown"


def parse_snapshot_observation(row: Dict[str, Any], tz_name: str = PARIS_TZ) -> Optional[NightLowObservation]:
    """Extract a normalized observation from a backtest/runtime snapshot row."""
    temp = _first_float(
        _dig(row, "metar", "temp"),
        _dig(row, "observed", "current_temp"),
        row.get("temperature_c"),
    )
    if temp is None:
        return None

    timestamp_utc = row.get("timestamp_utc")
    local_date = row.get("local_date")
    local_time = row.get("local_time")
    if (not local_date or not local_time) and timestamp_utc:
        local_date, local_time = _local_date_time_from_utc(timestamp_utc, tz_name)
    if not local_date or not local_time:
        return None

    metar = row.get("metar") if isinstance(row.get("metar"), dict) else {}
    forecast = row.get("forecast") if isinstance(row.get("forecast"), dict) else {}
    source_qc = row.get("source_qc") if isinstance(row.get("source_qc"), dict) else {}

    return NightLowObservation(
        icao=str(row.get("icao") or ""),
        local_date=str(local_date),
        local_time=str(local_time)[:5],
        timestamp_utc=timestamp_utc,
        temperature_c=temp,
        segment=classify_night_low_segment(str(local_time)[:5]),
        dew_point_c=_first_float(metar.get("dewpoint"), row.get("dew_point_c")),
        humidity_pct=_first_float(forecast.get("humidity"), row.get("humidity_pct")),
        wind_kt=_first_float(metar.get("wind_kt"), row.get("wind_kt")),
        cloud_cover_pct=_first_float(forecast.get("cloud_cover"), row.get("cloud_cover_pct")),
        precipitation_mm=_first_float(forecast.get("precip"), row.get("precipitation_mm")),
        pressure_hpa=_first_float(forecast.get("pressure"), row.get("pressure_hpa")),
        source_name=str(metar.get("source") or source_qc.get("metar_source") or row.get("source_name") or "unknown"),
    )


def filter_observations(
    rows: Iterable[Dict[str, Any]],
    *,
    icao: str = PARIS_ICAO,
    tz_name: str = PARIS_TZ,
) -> List[NightLowObservation]:
    observations: List[NightLowObservation] = []
    for row in rows:
        if icao and str(row.get("icao") or "") != icao:
            continue
        obs = parse_snapshot_observation(row, tz_name=tz_name)
        if obs is not None:
            observations.append(obs)
    observations.sort(key=lambda item: (item.local_date, item.local_time, item.timestamp_utc or ""))
    return observations


def build_daily_low_profiles(observations: Sequence[NightLowObservation]) -> List[Dict[str, Any]]:
    """Build per-local-day minima for night, morning, evening, full day, and cold window."""
    grouped: Dict[str, List[NightLowObservation]] = {}
    for obs in observations:
        grouped.setdefault(obs.local_date, []).append(obs)

    profiles: List[Dict[str, Any]] = []
    for local_date in sorted(grouped):
        day_obs = sorted(grouped[local_date], key=lambda item: item.local_time)
        profile: Dict[str, Any] = {
            "local_date": local_date,
            "observation_count": len(day_obs),
            "segments_present": sorted({obs.segment for obs in day_obs}),
        }

        for segment in ("night", "morning", "day", "evening"):
            segment_obs = [obs for obs in day_obs if obs.segment == segment]
            _attach_min(profile, segment, segment_obs)

        cold_obs = [obs for obs in day_obs if obs.segment in COLD_MARKET_SEGMENTS]
        _attach_min(profile, "cold_window", cold_obs)
        _attach_min(profile, "full_day", day_obs)

        day_max_obs = max(day_obs, key=lambda item: item.temperature_c)
        profile["day_max_c"] = day_max_obs.temperature_c
        profile["day_max_time_local"] = day_max_obs.local_time
        cold_min = profile.get("cold_window_min_c")
        profile["daily_amplitude_c"] = (
            round(day_max_obs.temperature_c - cold_min, 2) if cold_min is not None else None
        )
        profile["coverage_status"] = _coverage_status(profile)
        profiles.append(profile)

    return profiles


def summarize_low_max_correlation(profiles: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Correlate cold-window minima with same-day maximum temperature."""
    pairs = [
        (float(profile["cold_window_min_c"]), float(profile["day_max_c"]))
        for profile in profiles
        if profile.get("cold_window_min_c") is not None and profile.get("day_max_c") is not None
    ]
    amplitudes = [
        float(profile["daily_amplitude_c"])
        for profile in profiles
        if profile.get("daily_amplitude_c") is not None
    ]
    if not pairs:
        return {
            "sample_days": 0,
            "correlation": None,
            "average_cold_window_min_c": None,
            "average_day_max_c": None,
            "average_amplitude_c": None,
            "interpretation": "нет достаточных пар минимум/максимум",
        }

    lows = [low for low, _ in pairs]
    highs = [high for _, high in pairs]
    corr = _pearson(lows, highs) if len(pairs) >= 3 else None
    return {
        "sample_days": len(pairs),
        "correlation": None if corr is None else round(corr, 3),
        "average_cold_window_min_c": round(mean(lows), 2),
        "average_day_max_c": round(mean(highs), 2),
        "average_amplitude_c": round(mean(amplitudes), 2) if amplitudes else None,
        "interpretation": interpret_low_max_correlation(corr, len(pairs)),
    }


def interpret_low_max_correlation(correlation: Optional[float], sample_days: int) -> str:
    if sample_days < 7 or correlation is None:
        return "выборка мала: использовать только как shadow-сигнал"
    if correlation >= 0.65:
        return "сильная связь: ночной минимум хорошо задаёт дневной тепловой фон"
    if correlation >= 0.35:
        return "умеренная связь: минимум помогает, но дневные факторы остаются важнее"
    if correlation >= -0.2:
        return "слабая связь: дневной максимум живёт отдельной динамикой"
    return "обратная/нестабильная связь: нужна ручная проверка источников и режимов"


def build_night_paris_status(profiles: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Compact status for the first Paris night-market shadow pass."""
    correlation = summarize_low_max_correlation(profiles)
    coverage_counts: Dict[str, int] = {}
    for profile in profiles:
        coverage_status = str(profile.get("coverage_status") or "unknown")
        coverage_counts[coverage_status] = coverage_counts.get(coverage_status, 0) + 1
    return {
        "city": "Paris",
        "icao": PARIS_ICAO,
        "sample_days": len(profiles),
        "coverage_counts": coverage_counts,
        "low_max_correlation": correlation,
        "decision": "shadow_only",
        "reason": "night-low market contour is new; settlement rule and longer closeout history are not proven yet",
    }


def merge_saved_night_min_floor(
    candidate: Dict[str, Any],
    saved: Dict[str, Any],
    *,
    prefix: str = "cold_window",
) -> tuple[Dict[str, Any], bool]:
    """Preserve a lower already-seen Tmin for the same local date.

    Tmax floors are monotonic upward: the daily max must not go down.
    Tmin floors are monotonic downward: the nightly min must not go up after
    a restart, sparse replay, or missing late-night observation.
    """
    merged = dict(candidate or {})
    if not isinstance(saved, dict):
        return merged, False

    candidate_date = merged.get("local_date")
    saved_date = saved.get("local_date")
    if candidate_date and saved_date and candidate_date != saved_date:
        return merged, False

    min_field = f"{prefix}_min_c"
    saved_min = _first_float(saved.get(min_field))
    candidate_min = _first_float(merged.get(min_field))
    if saved_min is None:
        return merged, False

    # Candidate is equal/colder: it is allowed to replace the previous floor.
    if candidate_min is not None and candidate_min <= saved_min:
        return merged, False

    for suffix in _LOW_MIN_PRESERVE_SUFFIXES:
        key = f"{prefix}_{suffix}"
        if key in saved:
            merged[key] = saved.get(key)
    if saved_date and not merged.get("local_date"):
        merged["local_date"] = saved_date
    merged["night_min_floor_status"] = "prevented_upward_regression"
    merged["night_min_floor_source"] = prefix
    return merged, True


def _attach_min(profile: Dict[str, Any], prefix: str, observations: Sequence[NightLowObservation]) -> None:
    if not observations:
        profile[f"{prefix}_min_c"] = None
        profile[f"{prefix}_min_time_local"] = None
        profile[f"{prefix}_count"] = 0
        return
    min_obs = min(observations, key=lambda item: item.temperature_c)
    profile[f"{prefix}_min_c"] = min_obs.temperature_c
    profile[f"{prefix}_min_time_local"] = min_obs.local_time
    profile[f"{prefix}_count"] = len(observations)


def _coverage_status(profile: Dict[str, Any]) -> str:
    has_night = bool(profile.get("night_count"))
    has_morning = bool(profile.get("morning_count"))
    has_evening = bool(profile.get("evening_count"))
    if has_night and has_morning and has_evening:
        return "good"
    if (has_night and has_morning) or (has_morning and has_evening):
        return "partial"
    return "thin"


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    mean_x = mean(xs)
    mean_y = mean(ys)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den_x = sqrt(sum((x - mean_x) ** 2 for x in xs))
    den_y = sqrt(sum((y - mean_y) ** 2 for y in ys))
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def _dig(row: Dict[str, Any], *path: str) -> Any:
    cur: Any = row
    for part in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _first_float(*values: Any) -> Optional[float]:
    for value in values:
        if value is None or value == "":
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _local_date_time_from_utc(timestamp_utc: str, tz_name: str) -> tuple[Optional[str], Optional[str]]:
    try:
        dt = datetime.fromisoformat(timestamp_utc.replace("Z", "+00:00"))
        local_dt = dt.astimezone(ZoneInfo(tz_name))
        return local_dt.strftime("%Y-%m-%d"), local_dt.strftime("%H:%M")
    except Exception:
        return None, None
