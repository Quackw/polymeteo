from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: Paris LFPB-first dual Tmax/Tmin archive and readiness passport.

This module is a shadow/operator layer. It builds derived archives, settlement
checks, and readiness documents for Paris markets without touching live runtime,
Telegram handlers, alerts, or the temperature truth contract.
"""

import csv
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paris_tmin_market import (
    LFPB_LIVE_PATH,
    LFPB_RAW_PATH,
    LFPG_LIVE_PATH,
    LFPG_RAW_PATH,
    PARIS_TZ,
    AsosObservation,
    build_tmin_archive,
    load_iem_asos_csv,
    tmin_bucket_sort_key,
)


RAW_TMAX_EVENTS_DIR = Path("data/night_markets/paris/raw/tmax_events")
FORECAST_RAW_PATH = Path("data/night_markets/paris/raw/open_meteo_previous_runs_lfpb_day1_2026-01-24_2026-04-26.json")

PARIS_LFPB_HOURLY_ARCHIVE_FULL_PATH = Path("reports/analysis/paris_lfpb_hourly_archive_full.csv")
PARIS_LFPB_ARCHIVE_BUILD_NOTES_PATH = Path("reports/analysis/paris_lfpb_archive_build_notes.md")
PARIS_LFPB_ARCHIVE_QUALITY_PATH = Path("reports/analysis/paris_lfpb_archive_quality.md")
PARIS_LFPG_HOURLY_ARCHIVE_PATH = Path("reports/analysis/paris_lfpg_hourly_archive.csv")
PARIS_STATION_DELTA_PATH = Path("reports/analysis/paris_station_delta_lfpg_vs_lfpb.md")

PARIS_TMAX_DAILY_SERIES_PATH = Path("reports/analysis/paris_tmax_daily_series.csv")
PARIS_TMAX_SETTLEMENT_VERIFICATION_PATH = Path("reports/analysis/paris_tmax_settlement_verification.csv")
PARIS_TMAX_SETTLEMENT_CONTRACT_PATH = Path("reports/analysis/paris_tmax_settlement_contract.md")
PARIS_TMAX_SETTLEMENT_ROUTER_PATH = Path("reports/analysis/paris_tmax_settlement_router.csv")
PARIS_TMAX_SETTLEMENT_ROUTER_SPEC_PATH = Path("reports/analysis/paris_tmax_settlement_router.md")
PARIS_TMAX_SOURCE_ALIGNED_DAILY_SERIES_PATH = Path("reports/analysis/paris_tmax_source_aligned_daily_series.csv")
PARIS_TMAX_DAY_REGIME_CLASSIFICATION_PATH = Path("reports/analysis/paris_tmax_day_regime_classification.csv")
PARIS_TMAX_REGIME_STATS_PATH = Path("reports/analysis/paris_tmax_regime_stats.md")
PARIS_TMAX_SEASONAL_STATS_PATH = Path("reports/analysis/paris_tmax_seasonal_stats.md")

PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")
PARIS_TMIN_ARCHIVE_EXTENDED_PATH = Path("reports/analysis/paris_tmin_archive_extended.csv")
PARIS_TMIN_NIGHT_TYPE_MONTHLY_STATS_PATH = Path("reports/analysis/paris_tmin_night_type_monthly_stats.csv")
PARIS_TMIN_RCP_SEASONAL_STATS_PATH = Path("reports/analysis/paris_tmin_rcp_seasonal_stats.md")
PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH = Path("reports/analysis/paris_tmin_model_calibration_matrix.csv")
PARIS_TMIN_MODEL_CALIBRATION_EXTENDED_PATH = Path("reports/analysis/paris_tmin_model_calibration_extended.md")

PARIS_TMAX_MODEL_CALIBRATION_PATH = Path("reports/analysis/paris_tmax_model_calibration.csv")
PARIS_TMAX_MODEL_CALIBRATION_SUMMARY_PATH = Path("reports/analysis/paris_tmax_model_calibration_summary.md")
PARIS_TMAX_SOURCE_AWARE_MODEL_CALIBRATION_PATH = Path("reports/analysis/paris_tmax_source_aware_model_calibration.csv")
PARIS_TMAX_SOURCE_AWARE_MODEL_CALIBRATION_SUMMARY_PATH = Path("reports/analysis/paris_tmax_source_aware_model_calibration.md")
PARIS_MODEL_CALIBRATION_COMPARISON_PATH = Path("reports/analysis/paris_model_calibration_comparison.md")

PARIS_TMIN_BUCKET_ANALYSIS_PATH = Path("reports/analysis/paris_tmin_bucket_analysis.md")
PARIS_TMAX_BUCKET_MAPPING_PATH = Path("reports/analysis/paris_tmax_bucket_mapping.md")
PARIS_DUAL_READINESS_PASSPORT_PATH = Path("reports/analysis/paris_dual_readiness_passport.md")
PARIS_DUAL_READINESS_MATRIX_PATH = Path("reports/analysis/paris_dual_readiness_matrix.csv")

DAY_START_HOUR_UTC = 6
DAY_END_HOUR_UTC = 20
EXPECTED_DAY_OBS_COUNT_30MIN = 29
MIN_TMAX_OBS_IN_WINDOW = 8

MODEL_FIELDS = {
    "gfs": "temperature_2m_previous_day1_gfs_seamless",
    "ecmwf": "temperature_2m_previous_day1_ecmwf_ifs025",
}


def write_paris_dual_readiness_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = repo_root or Path(".")
    lfpb_obs = _load_station_observations(root, LFPB_RAW_PATH, LFPB_LIVE_PATH)
    lfpg_obs = _load_station_observations(root, LFPG_RAW_PATH, LFPG_LIVE_PATH)
    hourly_lfpb = build_hourly_archive_rows(lfpb_obs)
    hourly_lfpg = build_hourly_archive_rows(lfpg_obs)
    quality = build_hourly_quality(lfpb_obs)
    station_delta = build_station_delta_rows(lfpb_obs, lfpg_obs)

    tmax_daily = build_tmax_daily_series(lfpb_obs, lfpg_obs)
    tmax_events = load_tmax_events(root / RAW_TMAX_EVENTS_DIR)
    tmax_settlement = build_tmax_settlement_verification(tmax_daily, tmax_events)
    tmax_router = build_tmax_settlement_router(tmax_events)
    tmax_source_aligned = build_tmax_source_aligned_daily_series(tmax_daily, tmax_router)
    tmax_regime_stats = build_tmax_regime_stats(tmax_daily)
    tmax_seasonal = build_tmax_seasonal_stats(tmax_daily)

    tmin_rows = load_csv_rows(root / PARIS_TMIN_ARCHIVE_PATH)
    if not tmin_rows:
        tmin_rows = build_tmin_archive(lfpb_obs, lfpg_obs)
    tmin_extended = build_tmin_archive_extended(tmin_rows, lfpg_obs)
    tmin_monthly = build_tmin_monthly_stats(tmin_extended)
    tmin_rcp = build_tmin_rcp_seasonal_stats(tmin_extended)

    tmax_model = build_tmax_model_calibration(tmax_daily, load_previous_runs_payload(root / FORECAST_RAW_PATH))
    tmax_source_aware_model = build_tmax_source_aware_model_calibration(tmax_source_aligned, load_previous_runs_payload(root / FORECAST_RAW_PATH))
    tmin_model_rows = load_csv_rows(root / PARIS_TMIN_MODEL_CALIBRATION_MATRIX_PATH)
    tmin_bucket_report = render_tmin_bucket_analysis(tmin_extended)
    tmax_bucket_report = render_tmax_bucket_mapping(tmax_daily, tmax_events)
    readiness_rows = build_readiness_matrix(
        quality=quality,
        tmax_daily=tmax_daily,
        tmax_settlement=tmax_settlement,
        tmax_model=tmax_source_aware_model,
        tmin_rows=tmin_extended,
        tmin_model=tmin_model_rows,
    )

    outputs = {
        "lfpb_hourly_archive": root / PARIS_LFPB_HOURLY_ARCHIVE_FULL_PATH,
        "lfpb_build_notes": root / PARIS_LFPB_ARCHIVE_BUILD_NOTES_PATH,
        "lfpb_quality": root / PARIS_LFPB_ARCHIVE_QUALITY_PATH,
        "lfpg_hourly_archive": root / PARIS_LFPG_HOURLY_ARCHIVE_PATH,
        "station_delta": root / PARIS_STATION_DELTA_PATH,
        "tmax_daily": root / PARIS_TMAX_DAILY_SERIES_PATH,
        "tmax_settlement": root / PARIS_TMAX_SETTLEMENT_VERIFICATION_PATH,
        "tmax_settlement_contract": root / PARIS_TMAX_SETTLEMENT_CONTRACT_PATH,
        "tmax_settlement_router": root / PARIS_TMAX_SETTLEMENT_ROUTER_PATH,
        "tmax_settlement_router_spec": root / PARIS_TMAX_SETTLEMENT_ROUTER_SPEC_PATH,
        "tmax_source_aligned_daily": root / PARIS_TMAX_SOURCE_ALIGNED_DAILY_SERIES_PATH,
        "tmax_regime_classification": root / PARIS_TMAX_DAY_REGIME_CLASSIFICATION_PATH,
        "tmax_regime_stats": root / PARIS_TMAX_REGIME_STATS_PATH,
        "tmax_seasonal_stats": root / PARIS_TMAX_SEASONAL_STATS_PATH,
        "tmin_extended": root / PARIS_TMIN_ARCHIVE_EXTENDED_PATH,
        "tmin_monthly": root / PARIS_TMIN_NIGHT_TYPE_MONTHLY_STATS_PATH,
        "tmin_rcp": root / PARIS_TMIN_RCP_SEASONAL_STATS_PATH,
        "tmax_model": root / PARIS_TMAX_MODEL_CALIBRATION_PATH,
        "tmax_model_summary": root / PARIS_TMAX_MODEL_CALIBRATION_SUMMARY_PATH,
        "tmax_source_aware_model": root / PARIS_TMAX_SOURCE_AWARE_MODEL_CALIBRATION_PATH,
        "tmax_source_aware_model_summary": root / PARIS_TMAX_SOURCE_AWARE_MODEL_CALIBRATION_SUMMARY_PATH,
        "tmin_model_extended": root / PARIS_TMIN_MODEL_CALIBRATION_EXTENDED_PATH,
        "model_comparison": root / PARIS_MODEL_CALIBRATION_COMPARISON_PATH,
        "tmin_bucket_analysis": root / PARIS_TMIN_BUCKET_ANALYSIS_PATH,
        "tmax_bucket_mapping": root / PARIS_TMAX_BUCKET_MAPPING_PATH,
        "passport": root / PARIS_DUAL_READINESS_PASSPORT_PATH,
        "readiness_matrix": root / PARIS_DUAL_READINESS_MATRIX_PATH,
    }

    write_csv(outputs["lfpb_hourly_archive"], hourly_lfpb)
    write_csv(outputs["lfpg_hourly_archive"], hourly_lfpg)
    write_csv(outputs["tmax_daily"], tmax_daily)
    write_csv(outputs["tmax_settlement"], tmax_settlement)
    write_csv(outputs["tmax_settlement_router"], tmax_router)
    write_csv(outputs["tmax_source_aligned_daily"], tmax_source_aligned)
    write_csv(outputs["tmax_regime_classification"], tmax_daily)
    write_csv(outputs["tmin_extended"], tmin_extended)
    write_csv(outputs["tmin_monthly"], tmin_monthly)
    write_csv(outputs["tmax_model"], tmax_model)
    write_csv(outputs["tmax_source_aware_model"], tmax_source_aware_model)
    write_csv(outputs["readiness_matrix"], readiness_rows)

    write_text(outputs["lfpb_build_notes"], render_lfpb_build_notes(quality))
    write_text(outputs["lfpb_quality"], render_lfpb_archive_quality(quality))
    write_text(outputs["station_delta"], render_station_delta(station_delta))
    write_text(outputs["tmax_settlement_contract"], render_tmax_settlement_contract(tmax_settlement))
    write_text(outputs["tmax_settlement_router_spec"], render_tmax_settlement_router_spec(tmax_router))
    write_text(outputs["tmax_regime_stats"], render_tmax_regime_stats(tmax_regime_stats))
    write_text(outputs["tmax_seasonal_stats"], render_tmax_seasonal_stats(tmax_seasonal))
    write_text(outputs["tmin_rcp"], render_tmin_rcp_stats(tmin_rcp))
    write_text(outputs["tmax_model_summary"], render_tmax_model_summary(tmax_model))
    write_text(outputs["tmax_source_aware_model_summary"], render_tmax_source_aware_model_summary(tmax_source_aware_model))
    write_text(outputs["tmin_model_extended"], render_tmin_model_extended(tmin_model_rows))
    write_text(outputs["model_comparison"], render_model_comparison(tmax_model, tmin_model_rows))
    write_text(outputs["tmin_bucket_analysis"], tmin_bucket_report)
    write_text(outputs["tmax_bucket_mapping"], tmax_bucket_report)
    write_text(outputs["passport"], render_dual_readiness_passport(readiness_rows, quality, tmax_settlement))
    return outputs


def _load_station_observations(root: Path, raw_path: Path, live_path: Path) -> List[AsosObservation]:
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


def build_tmax_daily_series(
    lfpb_observations: Sequence[AsosObservation],
    lfpg_observations: Sequence[AsosObservation] = (),
) -> List[Dict[str, Any]]:
    lfpg_tmax = station_tmax_by_date(lfpg_observations)
    grouped: Dict[str, List[AsosObservation]] = defaultdict(list)
    for obs in lfpb_observations:
        if obs.temperature_c is None:
            continue
        if not in_day_window(obs.timestamp_utc):
            continue
        grouped[obs.timestamp_utc.date().isoformat()].append(obs)
    rows: List[Dict[str, Any]] = []
    previous_tmax: Optional[float] = None
    for day in sorted(grouped):
        day_obs = sorted(grouped[day], key=lambda item: item.timestamp_utc)
        max_obs = max(day_obs, key=lambda item: item.temperature_c if item.temperature_c is not None else -999)
        cloud = mean_present(item.cloud_cover_pct for item in day_obs)
        wind = mean_present(item.wind_speed_mps for item in day_obs)
        humidity = mean_present(item.humidity_pct for item in day_obs)
        dew_deficit = mean_present(
            item.temperature_c - item.dew_point_c
            for item in day_obs
            if item.temperature_c is not None and item.dew_point_c is not None
        )
        coverage_pct = min(1.0, len(day_obs) / EXPECTED_DAY_OBS_COUNT_30MIN)
        regime = classify_day_regime(
            avg_cloud_cover_pct=cloud,
            avg_wind_mps=wind,
            avg_humidity_pct=humidity,
            avg_dewpoint_deficit_c=dew_deficit,
            hour_of_max_local=max_obs.timestamp_local.hour + max_obs.timestamp_local.minute / 60,
            tmax=max_obs.temperature_c,
            previous_tmax=previous_tmax,
        )
        lfpg = lfpg_tmax.get(day, {})
        rows.append(
            {
                "date": day,
                "tmax_lfpb": fmt(max_obs.temperature_c, 2),
                "tmax_lfpg": lfpg.get("tmax_lfpg", ""),
                "lfpg_lfpb_delta": fmt((_safe_float(lfpg.get("tmax_lfpg")) or 0) - max_obs.temperature_c, 2)
                if lfpg.get("tmax_lfpg")
                else "",
                "hour_of_max_utc": max_obs.timestamp_utc.strftime("%H:%M"),
                "hour_of_max_local": max_obs.timestamp_local.strftime("%H:%M"),
                "n_obs_in_window": len(day_obs),
                "coverage_pct": fmt(coverage_pct, 4),
                "day_regime": regime,
                "low_coverage_flag": "true" if len(day_obs) < MIN_TMAX_OBS_IN_WINDOW else "false",
                "avg_cloud_cover_pct": fmt(cloud, 1),
                "avg_wind_mps": fmt(wind, 2),
                "avg_humidity_pct": fmt(humidity, 1),
                "avg_dewpoint_deficit_c": fmt(dew_deficit, 2),
                "season": season_for_month(int(day[5:7])),
                "month": day[5:7],
            }
        )
        previous_tmax = max_obs.temperature_c
    return rows


def in_day_window(timestamp_utc: datetime) -> bool:
    if timestamp_utc.hour < DAY_START_HOUR_UTC or timestamp_utc.hour > DAY_END_HOUR_UTC:
        return False
    return True


def classify_day_regime(
    *,
    avg_cloud_cover_pct: Optional[float],
    avg_wind_mps: Optional[float],
    avg_humidity_pct: Optional[float],
    avg_dewpoint_deficit_c: Optional[float],
    hour_of_max_local: Optional[float],
    tmax: Optional[float],
    previous_tmax: Optional[float],
) -> str:
    cloud = avg_cloud_cover_pct
    wind = avg_wind_mps
    if wind is not None and wind >= 6:
        return "Windy Mixed Day"
    if cloud is not None and cloud >= 60:
        return "Capped Day"
    if (
        avg_humidity_pct is not None
        and avg_humidity_pct >= 80
        and (avg_dewpoint_deficit_c is None or avg_dewpoint_deficit_c <= 3)
    ):
        return "Heavy Humid Day"
    if hour_of_max_local is not None and hour_of_max_local >= 16:
        return "Late Release Day"
    if tmax is not None and previous_tmax is not None and abs(tmax - previous_tmax) <= 0.7:
        return "Plateau Day"
    if (cloud is None or cloud < 30) and (wind is None or wind < 4):
        return "Clean Warming Day"
    return "Plateau Day"


def station_tmax_by_date(observations: Sequence[AsosObservation]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[AsosObservation]] = defaultdict(list)
    for obs in observations:
        if obs.temperature_c is not None and in_day_window(obs.timestamp_utc):
            grouped[obs.timestamp_utc.date().isoformat()].append(obs)
    output: Dict[str, Dict[str, Any]] = {}
    for day, rows in grouped.items():
        max_obs = max(rows, key=lambda item: item.temperature_c if item.temperature_c is not None else -999)
        output[day] = {
            "tmax_lfpg": fmt(max_obs.temperature_c, 2),
            "lfpg_tmax_time_utc": max_obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
        }
    return output


def load_tmax_events(directory: Path) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    if not directory.exists():
        return events
    for path in sorted(directory.glob("highest-temperature-in-paris-on-*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, list):
            events.extend(item for item in payload if isinstance(item, dict))
        elif isinstance(payload, dict):
            events.append(payload)
    return events


def build_tmax_settlement_verification(
    tmax_rows: Sequence[Dict[str, Any]],
    events: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    by_date = {str(row.get("date") or ""): row for row in tmax_rows}
    rows: List[Dict[str, Any]] = []
    for event in sorted(events, key=lambda item: str(item.get("eventDate") or "")):
        event_date = str(event.get("eventDate") or "")[:10]
        if not event_date:
            continue
        tmax_row = by_date.get(event_date, {})
        markets = [market for market in event.get("markets") or [] if isinstance(market, dict)]
        winning_bucket = winning_bucket_from_markets(markets)
        actual = _safe_float(tmax_row.get("tmax_lfpb"))
        support_actual = _safe_float(tmax_row.get("tmax_lfpg"))
        buckets = market_buckets_from_markets(markets)
        actual_bucket = tmax_bucket(actual, buckets) if actual is not None else ""
        support_bucket = tmax_bucket(support_actual, buckets) if support_actual is not None else ""
        closed = bool(event.get("closed"))
        lfpb_match = "yes" if closed and winning_bucket and actual_bucket == winning_bucket else ""
        if closed and winning_bucket and actual_bucket and actual_bucket != winning_bucket:
            lfpb_match = "no"
        lfpg_match = "yes" if closed and winning_bucket and support_bucket == winning_bucket else ""
        if closed and winning_bucket and support_bucket and support_bucket != winning_bucket:
            lfpg_match = "no"
        resolution_source = tmax_resolution_source(event, markets)
        station_from_notes = infer_station_from_resolution(resolution_source)
        source_bucket = support_bucket if station_from_notes == "LFPG" else actual_bucket if station_from_notes == "LFPB" else ""
        source_match = "yes" if closed and winning_bucket and source_bucket == winning_bucket else ""
        if closed and winning_bucket and source_bucket and source_bucket != winning_bucket:
            source_match = "no"
        rows.append(
            {
                "date": event_date,
                "event_slug": event.get("slug") or "",
                "event_closed": str(closed),
                "status": "closed_resolved_bucket" if closed and winning_bucket else ("closed_unresolved_or_no_winner" if closed else "open_or_pending"),
                "our_tmax_lfpb": tmax_row.get("tmax_lfpb", ""),
                "our_bucket_lfpb": actual_bucket,
                "our_tmax_lfpg": tmax_row.get("tmax_lfpg", ""),
                "our_bucket_lfpg": support_bucket,
                "market_bucket_won": winning_bucket,
                "match_lfpb": lfpb_match,
                "match_lfpg": lfpg_match,
                "match_settlement_source": source_match,
                "settlement_station_from_notes": station_from_notes,
                "resolution_note_status": f"confirmed_{station_from_notes.lower()}" if station_from_notes in {"LFPG", "LFPB"} else "needs_manual_resolution_note_audit",
                "resolution_source": resolution_source,
            }
        )
    return rows


def build_tmax_settlement_router(events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for event in sorted(events, key=lambda item: str(item.get("eventDate") or "")):
        event_date = str(event.get("eventDate") or "")[:10]
        if not event_date:
            continue
        markets = [market for market in event.get("markets") or [] if isinstance(market, dict)]
        resolution_source = tmax_resolution_source(event, markets)
        station = infer_station_from_resolution(resolution_source)
        buckets = market_buckets_from_markets(markets)
        rows.append(
            {
                "date": event_date,
                "event_slug": event.get("slug") or "",
                "closed": str(bool(event.get("closed"))),
                "settlement_station": station,
                "station_role": "primary_market_truth" if station in {"LFPG", "LFPB"} else "manual_review",
                "actual_source_field": "tmax_lfpg" if station == "LFPG" else "tmax_lfpb" if station == "LFPB" else "",
                "support_source_field": "tmax_lfpb" if station == "LFPG" else "tmax_lfpg" if station == "LFPB" else "",
                "market_buckets": ",".join(buckets),
                "router_status": "routable" if station in {"LFPG", "LFPB"} else "manual_review",
                "resolution_source_excerpt": resolution_source[:500],
            }
        )
    return rows


def build_tmax_source_aligned_daily_series(
    tmax_rows: Sequence[Dict[str, Any]],
    router_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    router_by_date = {str(row.get("date") or ""): row for row in router_rows}
    output: List[Dict[str, Any]] = []
    for row in tmax_rows:
        date_text = str(row.get("date") or "")
        route = router_by_date.get(date_text, {})
        station = str(route.get("settlement_station") or "NO_MARKET_NOTE")
        actual_field = str(route.get("actual_source_field") or "")
        support_field = str(route.get("support_source_field") or "")
        actual = row.get(actual_field, "") if actual_field else ""
        support = row.get(support_field, "") if support_field else ""
        market_buckets = [bucket for bucket in str(route.get("market_buckets") or "").split(",") if bucket]
        source_bucket = ""
        if actual:
            # Bucket mapping is event-specific. For non-market-note archive rows we keep
            # the source-aligned value but leave bucket resolution to the event router.
            source_bucket = tmax_bucket(_safe_float(actual), market_buckets) if market_buckets else ""
        item = dict(row)
        item.update(
            {
                "market_event_slug": route.get("event_slug", ""),
                "market_event_closed": route.get("closed", ""),
                "router_status": route.get("router_status", ""),
                "settlement_station": station,
                "source_aligned_tmax": actual,
                "support_tmax": support,
                "source_aligned_bucket": source_bucket,
                "source_aligned_status": "ready" if station in {"LFPG", "LFPB"} and actual else ("no_market_note" if station == "NO_MARKET_NOTE" else "manual_review"),
            }
        )
        output.append(item)
    return output


def tmax_resolution_source(event: Dict[str, Any], markets: Sequence[Dict[str, Any]]) -> str:
    candidates = [
        event.get("resolutionSource"),
        event.get("resolutionSourceUrl"),
        event.get("description"),
        event.get("rules"),
    ]
    for market in markets[:1]:
        candidates.extend([market.get("resolutionSource"), market.get("resolutionSourceUrl"), market.get("description"), market.get("rules")])
    seen = set()
    unique = []
    for item in candidates:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        unique.append(text)
    return " | ".join(unique)[:1200]


def infer_station_from_resolution(text: str) -> str:
    low = str(text or "").lower()
    if "lfpg" in low or "charles de gaulle" in low or "de gaulle airport" in low:
        return "LFPG"
    if "lfpb" in low or "le bourget" in low or "bonneuil" in low:
        return "LFPB"
    if "montsouris" in low:
        return "MONTSOURIS"
    return "UNKNOWN"


def market_buckets_from_markets(markets: Sequence[Dict[str, Any]]) -> List[str]:
    buckets = []
    for market in markets:
        label = normalize_temp_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if label:
            buckets.append(label)
    return sorted(set(buckets), key=temp_bucket_sort_key)


def winning_bucket_from_markets(markets: Sequence[Dict[str, Any]]) -> str:
    winners = []
    for market in markets:
        yes = yes_price_from_market(market)
        label = normalize_temp_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if yes is not None and yes >= 0.99 and label:
            winners.append(label)
    winners.sort(key=temp_bucket_sort_key)
    return winners[0] if len(winners) == 1 else ""


def normalize_temp_market_label(text: Any) -> str:
    raw = str(text or "").strip()
    low = raw.lower().replace("°c", "").replace("degrees celsius", "").strip()
    match = re.search(r"-?\d+", low)
    if ("or below" in low or "or lower" in low or "or less" in low) and match:
        return f"≤{match.group(0)}"
    if ("or higher" in low or "or above" in low or "or more" in low) and match:
        return f"≥{match.group(0)}"
    if match:
        return match.group(0)
    return ""


def tmax_bucket(value: Optional[float], buckets: Sequence[str]) -> str:
    if value is None:
        return ""
    rounded = round_half_up(value)
    exacts: List[int] = []
    lower: Optional[int] = None
    upper: Optional[int] = None
    for bucket in buckets:
        if bucket.startswith("≤"):
            lower = int(bucket[1:])
        elif bucket.startswith("≥"):
            upper = int(bucket[1:])
        else:
            try:
                exacts.append(int(bucket))
            except ValueError:
                pass
    if lower is not None and rounded <= lower:
        return f"≤{lower}"
    if upper is not None and rounded >= upper:
        return f"≥{upper}"
    if rounded in exacts:
        return str(rounded)
    return str(rounded)


def round_half_up(value: float) -> int:
    return int(math.floor(value + 0.5))


def build_tmax_regime_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if str(row.get("low_coverage_flag")) != "true":
            grouped[str(row.get("day_regime") or "unknown")].append(row)
    output = []
    for regime, subset in sorted(grouped.items()):
        tmax_values = present_floats(row.get("tmax_lfpb") for row in subset)
        peak_hours = present_local_hours(row.get("hour_of_max_local") for row in subset)
        output.append(
            {
                "day_regime": regime,
                "day_count": len(subset),
                "avg_tmax_lfpb": fmt(mean(tmax_values) if tmax_values else None, 2),
                "std_tmax_lfpb": fmt(pstdev(tmax_values) if len(tmax_values) > 1 else 0, 2),
                "typical_peak_hour_local": fmt(mean(peak_hours) if peak_hours else None, 2),
                "top_months": top_counter(row.get("month") for row in subset),
            }
        )
    return output


def build_tmax_seasonal_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if str(row.get("low_coverage_flag")) != "true":
            grouped[str(row.get("season") or "unknown")].append(row)
    output = []
    for season, subset in sorted(grouped.items()):
        values = present_floats(row.get("tmax_lfpb") for row in subset)
        peak_hours = present_local_hours(row.get("hour_of_max_local") for row in subset)
        regimes = Counter(str(row.get("day_regime") or "unknown") for row in subset)
        output.append(
            {
                "season": season,
                "day_count": len(subset),
                "avg_tmax": fmt(mean(values) if values else None, 2),
                "min_tmax": fmt(min(values) if values else None, 2),
                "max_tmax": fmt(max(values) if values else None, 2),
                "std_tmax": fmt(pstdev(values) if len(values) > 1 else 0, 2),
                "typical_peak_hour_local": fmt(mean(peak_hours) if peak_hours else None, 2),
                "dominant_regime": regimes.most_common(1)[0][0] if regimes else "",
            }
        )
    return output


def build_tmin_archive_extended(tmin_rows: Sequence[Dict[str, Any]], lfpg_observations: Sequence[AsosObservation]) -> List[Dict[str, Any]]:
    lfpg_archive = build_tmin_archive(lfpg_observations)
    lfpg_by_date = {str(row.get("market_date") or ""): row for row in lfpg_archive}
    output: List[Dict[str, Any]] = []
    for row in tmin_rows:
        item = dict(row)
        support = lfpg_by_date.get(str(row.get("market_date") or ""), {})
        tmin = _safe_float(item.get("tmin_c"))
        lfpg = _safe_float(support.get("tmin_c"))
        item["tmin_lfpg"] = fmt(lfpg, 2)
        item["lfpg_lfpb_delta"] = fmt(lfpg - tmin, 2) if lfpg is not None and tmin is not None else ""
        coverage = _safe_float(item.get("coverage_rate"))
        item["low_coverage_flag"] = "true" if coverage is not None and coverage < 0.75 else "false"
        item["calibration_use"] = "no_low_coverage" if item["low_coverage_flag"] == "true" else "yes"
        output.append(item)
    return output


def build_tmin_monthly_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        date_text = str(row.get("market_date") or "")
        if len(date_text) >= 7:
            grouped[(date_text[5:7], str(row.get("night_type") or "unknown"))].append(row)
    return [
        {
            "month": month,
            "night_type": night_type,
            "night_count": len(subset),
            "avg_tmin": fmt(mean(present_floats(row.get("tmin_c") for row in subset)), 2),
            "avg_rcp": fmt(mean(present_floats(row.get("rcp_c") for row in subset)), 2),
            "complex_or_unknown_flag": "yes" if "unknown" in night_type.lower() or "cloud-unknown" in night_type.lower() else "no",
        }
        for (month, night_type), subset in sorted(grouped.items())
    ]


def build_tmin_rcp_seasonal_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        date_text = str(row.get("market_date") or "")
        if len(date_text) >= 7:
            grouped[(season_for_month(int(date_text[5:7])), str(row.get("night_type") or "unknown"))].append(row)
    output = []
    for (season, night_type), subset in sorted(grouped.items()):
        values = present_floats(row.get("rcp_c") for row in subset)
        extreme = [row for row in subset if (_safe_float(row.get("rcp_c")) or -999) > 14]
        output.append(
            {
                "season": season,
                "night_type": night_type,
                "night_count": len(subset),
                "avg_rcp": fmt(mean(values) if values else None, 2),
                "std_rcp": fmt(pstdev(values) if len(values) > 1 else 0, 2),
                "extreme_rcp_gt14_count": len(extreme),
                "extreme_months": top_counter((row.get("market_date") or "")[5:7] for row in extreme),
            }
        )
    return output


def load_previous_runs_payload(path: Path) -> Dict[str, Any]:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def build_tmax_model_calibration(tmax_rows: Sequence[Dict[str, Any]], payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    forecasts = build_forecast_tmax_by_date(payload)
    rows: List[Dict[str, Any]] = []
    for actual in tmax_rows:
        if str(actual.get("low_coverage_flag")) == "true":
            continue
        day = str(actual.get("date") or "")
        forecast = forecasts.get(day, {})
        actual_tmax = _safe_float(actual.get("tmax_lfpb"))
        if actual_tmax is None or not forecast:
            continue
        row: Dict[str, Any] = {
            "date": day,
            "actual_tmax_lfpb": fmt(actual_tmax, 2),
            "day_regime": actual.get("day_regime", ""),
            "season": actual.get("season", ""),
            "month": actual.get("month", ""),
            "source": "open_meteo_previous_runs_day1",
        }
        for model in ("gfs", "ecmwf"):
            value = _safe_float(forecast.get(f"{model}_tmax_forecast"))
            row[f"{model}_tmax_forecast"] = fmt(value, 2)
            row[f"error_{model}"] = fmt(value - actual_tmax, 2) if value is not None else ""
            row[f"abs_error_{model}"] = fmt(abs(value - actual_tmax), 2) if value is not None else ""
            row[f"{model}_hour_count"] = forecast.get(f"{model}_forecast_hour_count", "")
        rows.append(row)
    return rows


def build_tmax_source_aware_model_calibration(
    source_aligned_rows: Sequence[Dict[str, Any]],
    payload: Dict[str, Any],
) -> List[Dict[str, Any]]:
    forecasts = build_forecast_tmax_by_date(payload)
    rows: List[Dict[str, Any]] = []
    for actual in source_aligned_rows:
        if str(actual.get("source_aligned_status")) != "ready":
            continue
        if str(actual.get("market_event_closed")) != "True":
            continue
        day = str(actual.get("date") or "")
        forecast = forecasts.get(day, {})
        actual_tmax = _safe_float(actual.get("source_aligned_tmax"))
        if actual_tmax is None or not forecast:
            continue
        row: Dict[str, Any] = {
            "date": day,
            "settlement_station": actual.get("settlement_station", ""),
            "actual_tmax_source_aligned": fmt(actual_tmax, 2),
            "support_tmax": actual.get("support_tmax", ""),
            "source_aligned_bucket": actual.get("source_aligned_bucket", ""),
            "day_regime": actual.get("day_regime", ""),
            "season": actual.get("season", ""),
            "month": actual.get("month", ""),
            "source": "open_meteo_previous_runs_day1;actual_station_from_market_note",
        }
        for model in ("gfs", "ecmwf"):
            value = _safe_float(forecast.get(f"{model}_tmax_forecast"))
            row[f"{model}_tmax_forecast"] = fmt(value, 2)
            row[f"error_{model}"] = fmt(value - actual_tmax, 2) if value is not None else ""
            row[f"abs_error_{model}"] = fmt(abs(value - actual_tmax), 2) if value is not None else ""
            row[f"{model}_hour_count"] = forecast.get(f"{model}_forecast_hour_count", "")
        rows.append(row)
    return rows


def build_forecast_tmax_by_date(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    parsed = []
    for text in times:
        try:
            parsed.append(datetime.fromisoformat(str(text)).replace(tzinfo=timezone.utc))
        except ValueError:
            parsed.append(None)
    output: Dict[str, Dict[str, Any]] = defaultdict(dict)
    for model, field in MODEL_FIELDS.items():
        values = hourly.get(field) if isinstance(hourly.get(field), list) else []
        grouped: Dict[str, List[float]] = defaultdict(list)
        for idx, ts in enumerate(parsed):
            if ts is None or idx >= len(values) or not in_day_window(ts):
                continue
            value = _safe_float(values[idx])
            if value is None:
                continue
            grouped[ts.date().isoformat()].append(value)
        for day, temps in grouped.items():
            output[day][f"{model}_tmax_forecast"] = round(max(temps), 2)
            output[day][f"{model}_forecast_hour_count"] = len(temps)
    return dict(output)


def build_readiness_matrix(
    *,
    quality: Dict[str, Any],
    tmax_daily: Sequence[Dict[str, Any]],
    tmax_settlement: Sequence[Dict[str, Any]],
    tmax_model: Sequence[Dict[str, Any]],
    tmin_rows: Sequence[Dict[str, Any]],
    tmin_model: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    tmax_closed = [row for row in tmax_settlement if row.get("status") == "closed_resolved_bucket"]
    tmax_lfpb_matches = [row for row in tmax_closed if row.get("match_lfpb") == "yes"]
    tmax_lfpg_matches = [row for row in tmax_closed if row.get("match_lfpg") == "yes"]
    tmax_source_matches = [row for row in tmax_closed if row.get("match_settlement_source") == "yes"]
    tmax_sources = sorted({str(row.get("settlement_station_from_notes") or "") for row in tmax_settlement if row.get("settlement_station_from_notes")})
    tmin_verified = settlement_verified_count(Path("reports/analysis/paris_tmin_settlement_verification.csv"))
    return [
        {
            "market": "Paris Tmin",
            "station": "LFPB",
            "archive_status": "READY",
            "archive_rows": len(tmin_rows),
            "settlement_status": "TRADING-PILOT",
            "settlement_evidence": f"{tmin_verified}/10 closed matches",
            "model_status": "PARTIAL" if tmin_model else "PENDING",
            "market_bias_status": "LOW_SAMPLE",
            "readiness": "TRADING-PILOT",
            "blocker": "Need 7-10 closed settlement matches and at least 10 closed odds events.",
        },
        {
            "market": "Paris Tmax",
            "station": "source-switched: LFPG then LFPB",
            "archive_status": "READY" if len(tmax_daily) > 1000 and float(quality.get("hourly_coverage_rate") or 0) > 0.95 else "PARTIAL",
            "archive_rows": len(tmax_daily),
            "settlement_status": "SOURCE_SWITCH_DETECTED_CONFIRMED_BY_NOTES" if tmax_sources else "PENDING_RESOLUTION_NOTE_AUDIT",
            "settlement_evidence": f"source-aligned {len(tmax_source_matches)}/{len(tmax_closed)}; LFPG {len(tmax_lfpg_matches)}/{len(tmax_closed)}; LFPB {len(tmax_lfpb_matches)}/{len(tmax_closed)}",
            "model_status": "PARTIAL" if tmax_model else "PENDING",
            "market_bias_status": "NOT_BUILT",
            "readiness": "SHADOW",
            "blocker": "Handle station-switch contract explicitly and collect CLOB odds history.",
        },
    ]


def render_lfpb_build_notes(quality: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Paris LFPB Full Hourly Archive Build Notes",
            "",
            "- Primary station: `LFPB` / Paris Le Bourget.",
            "- Primary source: IEM ASOS / METAR archive already stored locally.",
            "- Live supplement: latest LFPB live CSV is merged and deduplicated by timestamp.",
            "- `raw_metar` and `precip_mm` are blank because the current IEM export does not include those columns; do not infer them.",
            "- LFPG/CDG is kept as support only.",
            "",
            f"- Date range: `{quality.get('date_range')}`.",
            f"- Rows: `{quality.get('rows')}`.",
            f"- Unique covered hours: `{quality.get('unique_hours')}` / expected `{quality.get('expected_hours')}`.",
        ]
    ) + "\n"


def render_lfpb_archive_quality(quality: Dict[str, Any]) -> str:
    monthly = quality.get("monthly_coverage") or []
    lines = [
        "# Paris LFPB Archive Quality",
        "",
        f"- Date range: **{quality.get('date_range')}**.",
        f"- Rows: **{quality.get('rows')}**.",
        f"- Unique covered hours: **{quality.get('unique_hours')} / {quality.get('expected_hours')}**.",
        f"- Hourly coverage: **{quality.get('hourly_coverage_rate')}**.",
        f"- Blackout gaps >3h: **{quality.get('blackout_count')}**.",
        f"- Sensor freeze candidates >6h: **{quality.get('sensor_freeze_count')}**.",
        f"- >8°C/hour jump candidates: **{quality.get('temp_jump_count')}**.",
        f"- DST: {quality.get('dst_note')}",
        "",
        "Monthly coverage snapshot:",
        "",
        "| Month | Coverage |",
        "| --- | ---: |",
    ]
    for row in monthly[-18:]:
        lines.append(f"| {row.get('month')} | {row.get('coverage_rate')} |")
    return "\n".join(lines) + "\n"


def build_station_delta_rows(lfpb: Sequence[AsosObservation], lfpg: Sequence[AsosObservation]) -> List[Dict[str, Any]]:
    lfpg_by_ts = {obs.timestamp_utc: obs for obs in lfpg if obs.temperature_c is not None}
    rows: List[Dict[str, Any]] = []
    for obs in lfpb:
        support = lfpg_by_ts.get(obs.timestamp_utc)
        if not support or obs.temperature_c is None or support.temperature_c is None:
            continue
        rows.append(
            {
                "timestamp_utc": obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
                "month": f"{obs.timestamp_utc.month:02d}",
                "season": season_for_month(obs.timestamp_utc.month),
                "hour_utc": f"{obs.timestamp_utc.hour:02d}",
                "lfpb_temp_c": fmt(obs.temperature_c, 2),
                "lfpg_temp_c": fmt(support.temperature_c, 2),
                "lfpg_minus_lfpb_c": fmt(support.temperature_c - obs.temperature_c, 2),
            }
        )
    return rows


def render_station_delta(rows: Sequence[Dict[str, Any]]) -> str:
    deltas = present_floats(row.get("lfpg_minus_lfpb_c") for row in rows)
    by_season: Dict[str, List[float]] = defaultdict(list)
    by_hour: Dict[str, List[float]] = defaultdict(list)
    for row in rows:
        value = _safe_float(row.get("lfpg_minus_lfpb_c"))
        if value is None:
            continue
        by_season[str(row.get("season"))].append(value)
        by_hour[str(row.get("hour_utc"))].append(value)
    lines = [
        "# Paris Station Delta: LFPG vs LFPB",
        "",
        f"- Matched timestamps: **{len(rows)}**.",
        f"- Average LFPG-LFPB delta: **{fmt(mean(deltas) if deltas else None, 2)}°C**.",
        "",
        "By season:",
        "",
        "| Season | N | Avg delta |",
        "| --- | ---: | ---: |",
    ]
    for season, values in sorted(by_season.items()):
        lines.append(f"| {season} | {len(values)} | {fmt(mean(values), 2)} |")
    lines.extend(["", "By UTC hour:", "", "| Hour | N | Avg delta |", "| --- | ---: | ---: |"])
    for hour, values in sorted(by_hour.items()):
        lines.append(f"| {hour} | {len(values)} | {fmt(mean(values), 2)} |")
    return "\n".join(lines) + "\n"


def render_tmax_settlement_contract(rows: Sequence[Dict[str, Any]]) -> str:
    closed = [row for row in rows if row.get("status") == "closed_resolved_bucket"]
    lfpb_matches = [row for row in closed if row.get("match_lfpb") == "yes"]
    lfpg_matches = [row for row in closed if row.get("match_lfpg") == "yes"]
    source_matches = [row for row in closed if row.get("match_settlement_source") == "yes"]
    lfpg_notes = [row for row in rows if row.get("settlement_station_from_notes") == "LFPG"]
    lfpb_notes = [row for row in rows if row.get("settlement_station_from_notes") == "LFPB"]
    verdict = "SOURCE_SWITCH_DETECTED_LFPG_TO_LFPB" if lfpg_notes and lfpb_notes else "PENDING_RESOLUTION_NOTE_AUDIT"
    return "\n".join(
        [
            "# Paris Tmax Settlement Contract",
            "",
            f"Verdict: **{verdict}**.",
            "",
            f"- Closed resolved Gamma events checked: **{len(closed)}**.",
            f"- Source-aligned bucket matches: **{len(source_matches)}**.",
            f"- LFPG bucket matches: **{len(lfpg_matches)}**.",
            f"- LFPB bucket matches: **{len(lfpb_matches)}**.",
            f"- Resolution notes/source strings pointing to LFPG: **{len(lfpg_notes)}**.",
            f"- Resolution notes/source strings pointing to LFPB: **{len(lfpb_notes)}**.",
            "",
            "Finding:",
            "",
            "- Paris Tmax has a **station switch** in the fetched April markets.",
            "- Earlier fetched contracts point to Weather Underground `LFPG` / Charles de Gaulle Airport.",
            "- Later/current fetched contracts point to Weather Underground `LFPB` / Paris-Le Bourget.",
            "- Therefore the safe contract is not simply `Paris Tmax = LFPB always`; the market-facing station must be read from each event note.",
            "",
            "Rule: no Paris Tmax trading-ready status from a single hard-coded station. Build event-note station resolution first, then apply LFPG/LFPB truth per market.",
        ]
    ) + "\n"


def render_tmax_settlement_router_spec(rows: Sequence[Dict[str, Any]]) -> str:
    station_counts = Counter(str(row.get("settlement_station") or "UNKNOWN") for row in rows)
    routable = sum(1 for row in rows if row.get("router_status") == "routable")
    lines = [
        "# Paris Tmax Settlement Router",
        "",
        "Purpose: choose the market-facing station from each Polymarket resolution note before reading Tmax truth.",
        "",
        f"- Routed events: **{routable}/{len(rows)}**.",
        f"- Station counts: **{', '.join(f'{station}:{count}' for station, count in sorted(station_counts.items()))}**.",
        "",
        "Routing rules:",
        "",
        "- If the note/source contains `LFPG` or Charles de Gaulle, settlement station is `LFPG`.",
        "- If the note/source contains `LFPB`, Le Bourget, or Bonneuil-en-France, settlement station is `LFPB`.",
        "- Unknown station means `manual_review`; never fall back silently to LFPB or LFPG.",
        "- The non-note station is support only for that market.",
        "",
        "| Date | Event | Station | Status | Actual field | Support field |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('date')} | {row.get('event_slug')} | {row.get('settlement_station')} | "
            f"{row.get('router_status')} | {row.get('actual_source_field')} | {row.get('support_source_field')} |"
        )
    return "\n".join(lines) + "\n"


def render_tmax_regime_stats(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Paris Tmax Regime Stats",
        "",
        "| Regime | Days | Avg Tmax | Std | Typical peak local | Top months |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('day_regime')} | {row.get('day_count')} | {row.get('avg_tmax_lfpb')} | {row.get('std_tmax_lfpb')} | {row.get('typical_peak_hour_local')} | {row.get('top_months')} |"
        )
    return "\n".join(lines) + "\n"


def render_tmax_seasonal_stats(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Paris Tmax Seasonal Stats",
        "",
        "| Season | Days | Avg | Min | Max | Std | Peak local | Dominant regime |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('season')} | {row.get('day_count')} | {row.get('avg_tmax')} | {row.get('min_tmax')} | {row.get('max_tmax')} | {row.get('std_tmax')} | {row.get('typical_peak_hour_local')} | {row.get('dominant_regime')} |"
        )
    april_values = [row for row in load_csv_rows(PARIS_TMAX_DAILY_SERIES_PATH) if str(row.get("month")) == "04"]
    if april_values:
        values = present_floats(row.get("tmax_lfpb") for row in april_values)
        lines.extend(
            [
                "",
                "April focus:",
                "",
                f"- April days in archive: **{len(april_values)}**.",
                f"- April avg Tmax: **{fmt(mean(values) if values else None, 2)}°C**.",
                f"- April min/max Tmax: **{fmt(min(values) if values else None, 2)} / {fmt(max(values) if values else None, 2)}°C**.",
            ]
        )
    return "\n".join(lines) + "\n"


def render_tmin_rcp_stats(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Paris Tmin RCP Seasonal Stats",
        "",
        "| Season | Night type | Nights | Avg RCP | Std RCP | RCP >14 count | Extreme months |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('season')} | {row.get('night_type')} | {row.get('night_count')} | {row.get('avg_rcp')} | {row.get('std_rcp')} | {row.get('extreme_rcp_gt14_count')} | {row.get('extreme_months')} |"
        )
    april = [row for row in load_csv_rows(PARIS_TMIN_ARCHIVE_EXTENDED_PATH) if str(row.get("market_date", ""))[5:7] == "04"]
    values = present_floats(row.get("rcp_c") for row in april)
    lines.extend(["", "April focus:", "", f"- April nights: **{len(april)}**.", f"- April average RCP: **{fmt(mean(values) if values else None, 2)}°C**."])
    return "\n".join(lines) + "\n"


def render_tmax_model_summary(rows: Sequence[Dict[str, Any]]) -> str:
    gfs = model_metrics(rows, "gfs")
    ecmwf = model_metrics(rows, "ecmwf")
    decision = choose_best_model(gfs, ecmwf)
    return "\n".join(
        [
            "# Paris Tmax Model Calibration Summary",
            "",
            "Source: Open-Meteo Previous Runs day-ahead proxy, LFPB actual Tmax.",
            "",
            "Important: fetched Polymarket Tmax notes are station-switched (LFPG first, then LFPB). This LFPB calibration is market-aligned only for LFPB-note events and support-only for LFPG-note events.",
            "",
            "| Model | N | MAE | Bias forecast-actual | RMSE | Hit ±1C | Hit ±0.5C |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            metric_line("GFS", gfs),
            metric_line("ECMWF", ecmwf),
            "",
            f"Decision: **{decision}**.",
            "",
            "Limit: available forecast snapshot window is short relative to the full archive; keep this as shadow calibration.",
        ]
    ) + "\n"


def render_tmax_source_aware_model_summary(rows: Sequence[Dict[str, Any]]) -> str:
    gfs = model_metrics(rows, "gfs")
    ecmwf = model_metrics(rows, "ecmwf")
    by_station: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_station[str(row.get("settlement_station") or "UNKNOWN")].append(row)
    lines = [
        "# Paris Tmax Source-Aware Model Calibration",
        "",
        "This is the market-facing calibration subset: actual Tmax comes from the station named in each market note, not from a fixed Paris station.",
        "",
        "| Model | N | MAE | Bias forecast-actual | RMSE | Hit ±1C | Hit ±0.5C |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        metric_line("GFS source-aware", gfs),
        metric_line("ECMWF source-aware", ecmwf),
        "",
        f"Decision: **{choose_best_model(gfs, ecmwf)}**.",
        "",
        "By settlement station:",
        "",
        "| Station | N | GFS MAE | ECMWF MAE |",
        "| --- | ---: | ---: | ---: |",
    ]
    for station, subset in sorted(by_station.items()):
        station_gfs = model_metrics(subset, "gfs")
        station_ecmwf = model_metrics(subset, "ecmwf")
        lines.append(f"| {station} | {len(subset)} | {station_gfs.get('mae')} | {station_ecmwf.get('mae')} |")
    lines.extend(
        [
            "",
            "Gate:",
            "",
            "- This does not authorize live trading; sample size is still small.",
            "- It prevents the old error class: using LFPB when the market note says LFPG, or the reverse.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_tmin_model_extended(rows: Sequence[Dict[str, Any]]) -> str:
    gfs = tmin_model_metrics(rows, "gfs")
    ecmwf = tmin_model_metrics(rows, "ecmwf")
    april_rows = [row for row in rows if str(row.get("month")) == "04"]
    return "\n".join(
        [
            "# Paris Tmin Model Calibration Extended",
            "",
            "| Model | N | MAE | Bias forecast-actual | RMSE | Hit ±1C | Hit ±0.5C |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            metric_line("GFS", gfs),
            metric_line("ECMWF", ecmwf),
            "",
            "April focus:",
            "",
            metric_line("GFS April", tmin_model_metrics(april_rows, "gfs")),
            metric_line("ECMWF April", tmin_model_metrics(april_rows, "ecmwf")),
            "",
            "Operational decision remains shadow/manual until settlement and odds sample gates mature.",
        ]
    ) + "\n"


def render_model_comparison(tmax_rows: Sequence[Dict[str, Any]], tmin_rows: Sequence[Dict[str, Any]]) -> str:
    rows = [
        ("MAE", model_metrics(tmax_rows, "gfs").get("mae"), model_metrics(tmax_rows, "ecmwf").get("mae"), tmin_model_metrics(tmin_rows, "gfs").get("mae"), tmin_model_metrics(tmin_rows, "ecmwf").get("mae")),
        ("Bias", model_metrics(tmax_rows, "gfs").get("bias"), model_metrics(tmax_rows, "ecmwf").get("bias"), tmin_model_metrics(tmin_rows, "gfs").get("bias"), tmin_model_metrics(tmin_rows, "ecmwf").get("bias")),
        ("Hit-rate ±1°C", model_metrics(tmax_rows, "gfs").get("hit_rate_1c"), model_metrics(tmax_rows, "ecmwf").get("hit_rate_1c"), tmin_model_metrics(tmin_rows, "gfs").get("hit_rate_1c"), tmin_model_metrics(tmin_rows, "ecmwf").get("hit_rate_1c")),
        ("Hit-rate ±0.5°C", model_metrics(tmax_rows, "gfs").get("hit_rate_05c"), model_metrics(tmax_rows, "ecmwf").get("hit_rate_05c"), tmin_model_metrics(tmin_rows, "gfs").get("hit_rate_05c"), tmin_model_metrics(tmin_rows, "ecmwf").get("hit_rate_05c")),
    ]
    lines = [
        "# Paris Model Calibration Comparison",
        "",
        "| Metric | Tmax GFS | Tmax ECMWF | Tmin GFS | Tmin ECMWF |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name, tmax_gfs, tmax_ecmwf, tmin_gfs, tmin_ecmwf in rows:
        lines.append(f"| {name} | {tmax_gfs} | {tmax_ecmwf} | {tmin_gfs} | {tmin_ecmwf} |")
    return "\n".join(lines) + "\n"


def render_tmin_bucket_analysis(rows: Sequence[Dict[str, Any]]) -> str:
    by_bucket = Counter(str(row.get("tmin_bucket") or "") for row in rows if row.get("tmin_bucket"))
    april = [row for row in rows if str(row.get("market_date", ""))[5:7] == "04"]
    april_buckets = Counter(str(row.get("tmin_bucket") or "") for row in april if row.get("tmin_bucket"))
    lines = [
        "# Paris Tmin Bucket Analysis",
        "",
        "Current market mapping: `≤2, 3, 4, 5, 6, 7, 8, 9, 10, 11, ≥12`.",
        "",
        "| Bucket | All nights | April nights |",
        "| --- | ---: | ---: |",
    ]
    buckets = sorted(set(by_bucket) | set(april_buckets), key=tmin_bucket_sort_key)
    for bucket in buckets:
        lines.append(f"| {bucket} | {by_bucket.get(bucket, 0)} | {april_buckets.get(bucket, 0)} |")
    never_april = [bucket for bucket in buckets if april_buckets.get(bucket, 0) == 0]
    lines.extend(["", f"April never-won buckets in archive: **{', '.join(never_april) if never_april else 'none'}**."])
    return "\n".join(lines) + "\n"


def render_tmax_bucket_mapping(rows: Sequence[Dict[str, Any]], events: Sequence[Dict[str, Any]]) -> str:
    buckets = []
    for event in events:
        buckets.extend(market_buckets_from_markets([m for m in event.get("markets") or [] if isinstance(m, dict)]))
    buckets = sorted(set(buckets), key=temp_bucket_sort_key)
    by_bucket = Counter(tmax_bucket(_safe_float(row.get("tmax_lfpb")), buckets) for row in rows if _safe_float(row.get("tmax_lfpb")) is not None and buckets)
    april = [row for row in rows if str(row.get("month")) == "04"]
    april_buckets = Counter(tmax_bucket(_safe_float(row.get("tmax_lfpb")), buckets) for row in april if _safe_float(row.get("tmax_lfpb")) is not None and buckets)
    lines = [
        "# Paris Tmax Bucket Mapping",
        "",
        f"Observed bucket set from fetched Gamma events: **{', '.join(buckets) if buckets else 'not available'}**.",
        "",
        "| Bucket | Archive days | April days |",
        "| --- | ---: | ---: |",
    ]
    for bucket in buckets:
        lines.append(f"| {bucket} | {by_bucket.get(bucket, 0)} | {april_buckets.get(bucket, 0)} |")
    dead = [bucket for bucket in buckets if april_buckets.get(bucket, 0) == 0]
    lines.extend(["", f"April dead buckets in LFPB archive under current mapping: **{', '.join(dead) if dead else 'none'}**."])
    return "\n".join(lines) + "\n"


def render_dual_readiness_passport(
    readiness_rows: Sequence[Dict[str, Any]],
    quality: Dict[str, Any],
    tmax_settlement: Sequence[Dict[str, Any]],
) -> str:
    lines = [
        "# Paris Dual Readiness Passport",
        "",
        f"Date: {datetime.now(timezone.utc).date().isoformat()}",
        "",
        "Tmin settlement station: **LFPB / Paris Le Bourget**.",
        "Tmax settlement station from fetched Gamma notes: **station-switched LFPG → LFPB**.",
        "Support station role: for Tmax, the non-note station is support only; for Tmin, LFPG remains support.",
        "Climate reference: Paris-Montsouris, not automated backbone in this pass.",
        "",
        "Core archive state:",
        "",
        f"- LFPB hourly date range: **{quality.get('date_range')}**.",
        f"- LFPB hourly coverage: **{quality.get('hourly_coverage_rate')}**.",
        f"- Blackout gaps >3h: **{quality.get('blackout_count')}**.",
        "",
        "Market readiness:",
        "",
        "| Market | Station | Archive | Settlement | Model | Bias | Readiness | Blocker |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in readiness_rows:
        lines.append(
            f"| {row.get('market')} | {row.get('station')} | {row.get('archive_status')} | "
            f"{row.get('settlement_status')} ({row.get('settlement_evidence')}) | {row.get('model_status')} | "
            f"{row.get('market_bias_status')} | {row.get('readiness')} | {row.get('blocker')} |"
        )
    closed = [row for row in tmax_settlement if row.get("status") == "closed_resolved_bucket"]
    lfpg_notes = [row for row in tmax_settlement if row.get("settlement_station_from_notes") == "LFPG"]
    lfpb_notes = [row for row in tmax_settlement if row.get("settlement_station_from_notes") == "LFPB"]
    source_matches = [row for row in closed if row.get("match_settlement_source") == "yes"]
    lines.extend(
        [
            "",
            "Operational verdict:",
            "",
            "- **Tmin**: usable as TRADING-PILOT/night-card/operator layer; not yet TRADING-READY because evidence sample is small.",
            "- **Tmax**: LFPB/LFPG archive and regime layer are built, but fetched market notes show a **station switch**. Market use stays SHADOW until event-note station routing and CLOB odds history are built.",
            f"- Fetched Tmax Gamma closed/open events checked: **{len(tmax_settlement)}**, closed resolved: **{len(closed)}**.",
            f"- Tmax source-aligned matches: **{len(source_matches)}/{len(closed)}**.",
            f"- Tmax notes pointing to LFPG/LFPB: **{len(lfpg_notes)} / {len(lfpb_notes)}**.",
            "",
            "No live runtime, Telegram command, truth contract, or alert path was changed by this passport.",
        ]
    )
    return "\n".join(lines) + "\n"


def model_metrics(rows: Sequence[Dict[str, Any]], model: str) -> Dict[str, Any]:
    errors = present_floats(row.get(f"error_{model}") for row in rows)
    return error_metrics(errors)


def tmin_model_metrics(rows: Sequence[Dict[str, Any]], model: str) -> Dict[str, Any]:
    errors = present_floats(row.get(f"{model}_error_forecast_minus_actual") for row in rows)
    return error_metrics(errors)


def error_metrics(errors: Sequence[float]) -> Dict[str, Any]:
    if not errors:
        return {"n": 0, "mae": "", "bias": "", "rmse": "", "hit_rate_1c": "", "hit_rate_05c": ""}
    abs_errors = [abs(value) for value in errors]
    return {
        "n": len(errors),
        "mae": round(mean(abs_errors), 3),
        "bias": round(mean(errors), 3),
        "rmse": round(math.sqrt(mean(value * value for value in errors)), 3),
        "hit_rate_1c": round(sum(1 for value in errors if abs(value) <= 1) / len(errors), 4),
        "hit_rate_05c": round(sum(1 for value in errors if abs(value) <= 0.5) / len(errors), 4),
    }


def choose_best_model(gfs: Dict[str, Any], ecmwf: Dict[str, Any]) -> str:
    if not gfs.get("n") and not ecmwf.get("n"):
        return "NO_MODEL"
    if not ecmwf.get("n"):
        return "GFS_ONLY_SHADOW"
    if not gfs.get("n"):
        return "ECMWF_ONLY_SHADOW"
    gap = float(gfs.get("mae") or 0) - float(ecmwf.get("mae") or 0)
    if abs(gap) <= 0.15:
        return "WEIGHTED_CONSENSUS_SHADOW"
    return "ECMWF_PRIMARY_SHADOW" if gap > 0 else "GFS_PRIMARY_SHADOW"


def metric_line(label: str, metrics: Dict[str, Any]) -> str:
    return (
        f"| {label} | {metrics.get('n', 0)} | {metrics.get('mae', '')} | {metrics.get('bias', '')} | "
        f"{metrics.get('rmse', '')} | {metrics.get('hit_rate_1c', '')} | {metrics.get('hit_rate_05c', '')} |"
    )


def settlement_verified_count(path: Path) -> int:
    return sum(1 for row in load_csv_rows(path) if row.get("match") == "yes" and str(row.get("status", "")).startswith("closed"))


def monthly_coverage(hours: set[datetime]) -> List[Dict[str, Any]]:
    by_month: Dict[str, set[datetime]] = defaultdict(set)
    for hour in hours:
        by_month[hour.strftime("%Y-%m")].add(hour)
    output = []
    for month, month_hours in sorted(by_month.items()):
        start = min(month_hours)
        end = max(month_hours)
        expected = int((end - start).total_seconds() // 3600) + 1
        output.append({"month": month, "coverage_rate": round(len(month_hours) / expected, 4) if expected else 0})
    return output


def seasonal_coverage(hours: set[datetime]) -> List[Dict[str, Any]]:
    by_season: Dict[str, set[datetime]] = defaultdict(set)
    for hour in hours:
        by_season[season_for_month(hour.month)].add(hour)
    return [{"season": season, "covered_hours": len(values)} for season, values in sorted(by_season.items())]


def season_for_month(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF"
    if month in (3, 4, 5):
        return "MAM"
    if month in (6, 7, 8):
        return "JJA"
    return "SON"


def cloud_oktas(code: str) -> str:
    mapping = {"CLR": "0", "SKC": "0", "NSC": "0", "NCD": "0", "FEW": "1-2", "SCT": "3-4", "BKN": "5-7", "OVC": "8", "VV": "8"}
    return mapping.get(str(code or "").upper(), "")


def yes_price_from_market(market: Dict[str, Any]) -> Optional[float]:
    outcomes = json_list(market.get("outcomes"))
    prices = json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return _safe_float(prices[idx] if idx < len(prices) else None)
    if prices:
        return _safe_float(prices[0])
    return _safe_float(market.get("lastTradePrice"))


def json_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def temp_bucket_sort_key(bucket: str) -> Tuple[int, int]:
    text = str(bucket or "")
    if text.startswith("≤"):
        return (0, int(text[1:] or 0))
    if text.startswith("≥"):
        return (2, int(text[1:] or 999))
    try:
        return (1, int(text))
    except ValueError:
        return (9, 999)


def present_floats(values: Iterable[Any]) -> List[float]:
    output = []
    for value in values:
        number = _safe_float(value)
        if number is not None:
            output.append(number)
    return output


def present_local_hours(values: Iterable[Any]) -> List[float]:
    output = []
    for value in values:
        text = str(value or "")
        if ":" not in text:
            continue
        try:
            hour, minute = text.split(":", 1)
            output.append(int(hour) + int(minute[:2]) / 60)
        except ValueError:
            continue
    return output


def mean_present(values: Iterable[Any]) -> Optional[float]:
    numbers = present_floats(values)
    return mean(numbers) if numbers else None


def top_counter(values: Iterable[Any], limit: int = 3) -> str:
    counter = Counter(str(value) for value in values if value not in ("", None))
    return ", ".join(f"{key}:{count}" for key, count in counter.most_common(limit))


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text == "M":
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def fmt(value: Any, digits: int = 2) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


def _one_hour():
    from datetime import timedelta

    return timedelta(hours=1)


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    write_paris_dual_readiness_outputs()
