from __future__ import annotations

"""Hourly archive and quality helpers for Paris dual readiness."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from legacy.project_paris_tmin_market import AsosObservation, load_iem_asos_csv

from legacy.paris_dual_readiness.calendar import season_for_month
from legacy.paris_dual_readiness.io_format import _one_hour, fmt


def _load_station_observations(root, raw_path, live_path) -> List[AsosObservation]:
    return dedupe_observations([*load_iem_asos_csv(root / raw_path), *load_iem_asos_csv(root / live_path)])


def dedupe_observations(observations: Sequence[AsosObservation]) -> List[AsosObservation]:
    by_key: Dict[Tuple[str, datetime], AsosObservation] = {}
    for obs in observations:
        by_key.setdefault((obs.station, obs.timestamp_utc), obs)
    return sorted(by_key.values(), key=lambda item: (item.station, item.timestamp_utc))


def build_hourly_archive_rows(observations: Sequence[AsosObservation]) -> List[Dict[str, Any]]:
    seen: set[datetime] = set()
    rows: List[Dict[str, Any]] = []
    for obs in sorted(observations, key=lambda item: item.timestamp_utc):
        duplicate = obs.timestamp_utc in seen
        seen.add(obs.timestamp_utc)
        rows.append(
            {
                "timestamp_utc": obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
                "timestamp_local": obs.timestamp_local.strftime("%Y-%m-%d %H:%M %Z"),
                "temp_c": fmt(obs.temperature_c, 2),
                "dewpoint_c": fmt(obs.dew_point_c, 2),
                "pressure_hpa": fmt(obs.pressure_hpa, 1),
                "wind_speed_ms": fmt(obs.wind_speed_mps, 3),
                "wind_dir_deg": fmt(obs.wind_dir_deg, 0),
                "cloud_oktas": cloud_oktas(obs.cloud_code),
                "visibility_m": fmt(None if obs.visibility_km is None else obs.visibility_km * 1000, 0),
                "precip_mm": "",
                "raw_metar": "",
                "source": "IEM_ASOS_METAR",
                "station": obs.station,
                "cloud_code": obs.cloud_code,
                "duplicate_conflict": "yes" if duplicate else "no",
            }
        )
    return rows


def build_hourly_quality(observations: Sequence[AsosObservation]) -> Dict[str, Any]:
    obs = sorted(observations, key=lambda item: item.timestamp_utc)
    if not obs:
        return {"rows": 0, "date_range": "", "hourly_coverage_rate": 0.0}
    unique_hours = {item.timestamp_utc.replace(minute=0, second=0, microsecond=0) for item in obs}
    start = min(unique_hours)
    end = max(unique_hours)
    expected_hours = int((end - start).total_seconds() // 3600) + 1
    gaps = blackout_gaps(unique_hours, start, end)
    return {
        "rows": len(obs),
        "unique_hours": len(unique_hours),
        "date_range": f"{start.date().isoformat()}->{end.date().isoformat()}",
        "start_utc": start.strftime("%Y-%m-%dT%H:%MZ"),
        "end_utc": end.strftime("%Y-%m-%dT%H:%MZ"),
        "expected_hours": expected_hours,
        "hourly_coverage_rate": round(len(unique_hours) / expected_hours, 4) if expected_hours else 0.0,
        "monthly_coverage": monthly_coverage(unique_hours),
        "seasonal_coverage": seasonal_coverage(unique_hours),
        "blackout_gaps": gaps,
        "blackout_count": len(gaps),
        "sensor_freeze_count": len(sensor_freezes(obs)),
        "temp_jump_count": len(temp_jumps(obs)),
        "dst_note": "Europe/Paris local timestamps are generated through zoneinfo; DST shift days keep UTC monotonicity.",
    }


def blackout_gaps(hours: set[datetime], start: datetime, end: datetime) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    cursor = start
    gap_start: Optional[datetime] = None
    while cursor <= end:
        if cursor not in hours and gap_start is None:
            gap_start = cursor
        if cursor in hours and gap_start is not None:
            gap_hours = int((cursor - gap_start).total_seconds() // 3600)
            if gap_hours > 3:
                output.append({"start_utc": gap_start.strftime("%Y-%m-%dT%H:%MZ"), "hours": gap_hours})
            gap_start = None
        cursor = cursor.replace() + _one_hour()
    if gap_start is not None:
        gap_hours = int((end - gap_start).total_seconds() // 3600) + 1
        if gap_hours > 3:
            output.append({"start_utc": gap_start.strftime("%Y-%m-%dT%H:%MZ"), "hours": gap_hours})
    return output


def sensor_freezes(observations: Sequence[AsosObservation]) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    run: List[AsosObservation] = []
    last_temp: Optional[float] = None
    for obs in observations:
        temp = obs.temperature_c
        if temp is not None and last_temp is not None and abs(temp - last_temp) < 0.01:
            run.append(obs)
        else:
            if len(run) >= 12:
                output.append({"start": run[0].timestamp_utc.isoformat(), "count": len(run)})
            run = [obs]
        last_temp = temp
    if len(run) >= 12:
        output.append({"start": run[0].timestamp_utc.isoformat(), "count": len(run)})
    return output


def temp_jumps(observations: Sequence[AsosObservation]) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    prev: Optional[AsosObservation] = None
    for obs in observations:
        if prev and obs.temperature_c is not None and prev.temperature_c is not None:
            delta_hours = (obs.timestamp_utc - prev.timestamp_utc).total_seconds() / 3600
            if 0 < delta_hours <= 1.01 and abs(obs.temperature_c - prev.temperature_c) > 8:
                output.append(
                    {
                        "timestamp_utc": obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
                        "delta_c": round(obs.temperature_c - prev.temperature_c, 2),
                    }
                )
        prev = obs
    return output


def monthly_coverage(hours: set[datetime]) -> List[Dict[str, Any]]:
    by_month: Dict[str, set[datetime]] = {}
    for hour in hours:
        by_month.setdefault(hour.strftime("%Y-%m"), set()).add(hour)
    output = []
    for month, month_hours in sorted(by_month.items()):
        start = min(month_hours)
        end = max(month_hours)
        expected = int((end - start).total_seconds() // 3600) + 1
        output.append({"month": month, "coverage_rate": round(len(month_hours) / expected, 4) if expected else 0})
    return output


def seasonal_coverage(hours: set[datetime]) -> List[Dict[str, Any]]:
    by_season: Dict[str, set[datetime]] = {}
    for hour in hours:
        by_season.setdefault(season_for_month(hour.month), set()).add(hour)
    return [{"season": season, "covered_hours": len(values)} for season, values in sorted(by_season.items())]


def cloud_oktas(code: str) -> str:
    mapping = {"CLR": "0", "SKC": "0", "NSC": "0", "NCD": "0", "FEW": "1-2", "SCT": "3-4", "BKN": "5-7", "OVC": "8", "VV": "8"}
    return mapping.get(str(code or "").upper(), "")
