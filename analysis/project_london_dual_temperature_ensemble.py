from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: London EGLC dual Tmax/Tmin archive and ensemble shadow pack.

London-only report layer. It builds settlement-aware Tmax/Tmin evidence and
free-ensemble shadow signals without changing live truth, thresholds, alerts,
Telegram routing, settlement contracts, or auto-trading.
"""

import argparse
import csv
import io
import json
import math
import os
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from project_paths import BASE_DIR


RUN_DATE = "2026-04-27"
STATION = "EGLC"
CITY_NAME = "London"
LONDON_LAT = 51.5053
LONDON_LON = 0.0553
LONDON_TZ = ZoneInfo("Europe/London")
OPENMETEO_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
GRIBSTREAM_AIFS_URL = "https://gribstream.com/api/v2/aifsenfo/timeseries"
HTTP_USER_AGENT = "Polymeteo-LondonDualTemperature/1.0"

REPO_ROOT = BASE_DIR
ARCHIVE_PATH = REPO_ROOT / "reports/analysis/london_hourly_archive.csv"
TMAX_CROSSCHECK_PATH = REPO_ROOT / "reports/analysis/london_settlement_crosscheck.csv"
OUT_ANALYSIS = REPO_ROOT / "reports/analysis"
OUT_ENSEMBLE = REPO_ROOT / "reports/ensemble/london"

DUAL_ARCHIVE_PATH = OUT_ANALYSIS / "london_dual_temperature_archive.csv"
TMIN_DAILY_PATH = OUT_ANALYSIS / "london_tmin_daily_series.csv"
QUALITY_PATH = OUT_ANALYSIS / "london_dual_temperature_quality.md"
SETTLEMENT_STATUS_PATH = OUT_ANALYSIS / "london_dual_temperature_settlement_status.md"
GUARDRAILS_PATH = OUT_ANALYSIS / "london_tmax_tmin_logic_guardrails.md"
DECISION_JSON_PATH = OUT_ANALYSIS / "london_dual_temperature_decision.json"
OPERATOR_PLAN_PATH = OUT_ANALYSIS / "london_dual_temperature_operator_plan.md"

OPENMETEO_RAW_PATH = OUT_ENSEMBLE / f"openmeteo_london_dual_{RUN_DATE}.json"
GRIBSTREAM_RAW_PATH = OUT_ENSEMBLE / f"gribstream_london_aifs_dual_{RUN_DATE}.json"
SHADOW_CSV_PATH = OUT_ENSEMBLE / f"london_dual_temperature_shadow_{RUN_DATE}.csv"
SOURCE_STATUS_PATH = OUT_ENSEMBLE / "london_dual_temperature_source_status.md"
VERDICT_PATH = OUT_ENSEMBLE / "london_dual_temperature_shadow_verdict.md"
TEST_RESULTS_PATH = OUT_ENSEMBLE / f"london_dual_temperature_tests_{RUN_DATE}.md"

OPENMETEO_MODELS = {
    "openmeteo_gfs_seamless": "gfs_seamless",
    "openmeteo_ecmwf_ifs025_ensemble": "ecmwf_ifs025_ensemble",
    "openmeteo_ecmwf_aifs025_ensemble": "ecmwf_aifs025_ensemble",
}

READINESS_LADDER = ("no-use", "archive-ready", "support-ready", "paper-trading-ready", "trading-pilot", "trading-ready")


def load_local_env_file(base: Path = REPO_ROOT) -> None:
    path = base / ".env"
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = value.strip().strip('"').strip("'")


def main() -> None:
    load_local_env_file()
    parser = argparse.ArgumentParser(description="Build London dual Tmax/Tmin archive and ensemble shadow evidence.")
    parser.add_argument("--skip-fetch", action="store_true", help="Only build archive/status from local files.")
    args = parser.parse_args()

    OUT_ANALYSIS.mkdir(parents=True, exist_ok=True)
    OUT_ENSEMBLE.mkdir(parents=True, exist_ok=True)

    hourly = load_london_hourly_archive(ARCHIVE_PATH)
    daily = build_dual_daily_archive(hourly)
    write_csv(DUAL_ARCHIVE_PATH, daily, dual_archive_fields())
    write_csv(TMIN_DAILY_PATH, tmin_rows_from_dual(daily), tmin_fields())

    tmax_settlement = summarize_tmax_settlement(TMAX_CROSSCHECK_PATH)
    quality = archive_quality(daily, hourly)
    write_text(QUALITY_PATH, render_quality(quality))
    write_text(SETTLEMENT_STATUS_PATH, render_settlement_status(tmax_settlement))
    write_text(GUARDRAILS_PATH, render_guardrails())

    source_status: List[Dict[str, Any]] = []
    ensemble_rows: List[Dict[str, Any]] = []

    if args.skip_fetch:
        source_status.append({"source": "all_external", "status": "SKIPPED", "rows": 0, "message": "Skipped by operator flag."})
    else:
        openmeteo_rows, openmeteo_status = collect_openmeteo_dual()
        ensemble_rows.extend(openmeteo_rows)
        source_status.extend(openmeteo_status)

        gribstream_rows, gribstream_status = collect_gribstream_aifs_dual()
        ensemble_rows.extend(gribstream_rows)
        source_status.append(gribstream_status)

    write_csv(SHADOW_CSV_PATH, ensemble_rows, ensemble_fields())
    write_text(SOURCE_STATUS_PATH, render_source_status(source_status))
    decision = build_decision(quality, tmax_settlement, ensemble_rows, source_status)
    write_json(DECISION_JSON_PATH, decision)
    write_text(VERDICT_PATH, render_shadow_verdict(decision, ensemble_rows, source_status))
    write_text(OPERATOR_PLAN_PATH, render_operator_plan(decision))


def load_london_hourly_archive(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw in read_csv(path):
        timestamp_utc = parse_dt(raw.get("timestamp_utc"))
        timestamp_local = parse_dt(raw.get("timestamp_local"))
        temp = safe_float(raw.get("temperature_c"))
        if timestamp_utc is None or timestamp_local is None or temp is None:
            continue
        local = timestamp_utc.astimezone(LONDON_TZ)
        rows.append(
            {
                "timestamp_utc": timestamp_utc.astimezone(timezone.utc),
                "timestamp_local": local,
                "local_date": local.date().isoformat(),
                "temperature_c": temp,
                "dew_point_c": safe_float(raw.get("dew_point_c")),
                "pressure_hpa": safe_float(raw.get("pressure_hpa")),
                "wind_speed": safe_float(raw.get("wind_speed")),
                "wind_direction": safe_float(raw.get("wind_direction")),
                "clouds": clean(raw.get("clouds")),
                "visibility_m": safe_float(raw.get("visibility_m")),
                "source_name": clean(raw.get("source_name")),
                "source_quality": clean(raw.get("source_quality")),
                "source_conflict": clean(raw.get("source_conflict")),
                "raw_observation": clean(raw.get("raw_observation")),
            }
        )
    rows.sort(key=lambda row: row["timestamp_utc"])
    return rows


def build_dual_daily_archive(hourly_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in hourly_rows:
        grouped[str(row["local_date"])].append(row)

    out: List[Dict[str, Any]] = []
    for local_date in sorted(grouped):
        rows = sorted(grouped[local_date], key=lambda item: item["timestamp_utc"])
        temps = [float(row["temperature_c"]) for row in rows if row.get("temperature_c") is not None]
        if not temps:
            continue
        tmax_row = max(rows, key=lambda item: (float(item["temperature_c"]), item["timestamp_utc"]))
        tmin_row = min(rows, key=lambda item: (float(item["temperature_c"]), item["timestamp_utc"]))
        covered_hours = len({row["timestamp_local"].replace(minute=0, second=0, microsecond=0).isoformat() for row in rows})
        coverage = min(1.0, covered_hours / 24.0)
        day_rows = [row for row in rows if 10 <= row["timestamp_local"].hour <= 18]
        cold_rows = [row for row in rows if row["timestamp_local"].hour <= 9 or row["timestamp_local"].hour >= 20]
        out.append(
            {
                "date": local_date,
                "station": STATION,
                "tmax_c": fmt(tmax_row["temperature_c"], 2),
                "tmax_bucket": rounded_bucket(tmax_row["temperature_c"]),
                "tmax_time_local": tmax_row["timestamp_local"].isoformat(timespec="seconds"),
                "tmax_time_utc": tmax_row["timestamp_utc"].isoformat(timespec="seconds").replace("+00:00", "Z"),
                "tmin_c": fmt(tmin_row["temperature_c"], 2),
                "tmin_bucket": rounded_bucket(tmin_row["temperature_c"]),
                "tmin_time_local": tmin_row["timestamp_local"].isoformat(timespec="seconds"),
                "tmin_time_utc": tmin_row["timestamp_utc"].isoformat(timespec="seconds").replace("+00:00", "Z"),
                "daily_amplitude_c": fmt(float(tmax_row["temperature_c"]) - float(tmin_row["temperature_c"]), 2),
                "observations": len(rows),
                "covered_hours": covered_hours,
                "coverage_ratio": fmt(coverage, 3),
                "day_window_obs": len(day_rows),
                "cold_window_obs": len(cold_rows),
                "quality_flag": "ok" if coverage >= 0.95 and len(rows) >= 20 else "low_coverage",
                "tmax_source_names": ";".join(sorted({str(row.get("source_name") or "") for row in rows if row.get("source_name")})),
                "source_conflict_count": sum(1 for row in rows if row.get("source_conflict")),
                "tmin_segment": london_tmin_segment(tmin_row["timestamp_local"]),
                "tmax_segment": london_tmax_segment(tmax_row["timestamp_local"]),
            }
        )
    return out


def tmin_rows_from_dual(daily_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "date": row["date"],
            "station": row["station"],
            "tmin_eglc": row["tmin_c"],
            "tmin_bucket": row["tmin_bucket"],
            "hour_of_min_local": row["tmin_time_local"],
            "n_obs": row["observations"],
            "coverage_pct": row["coverage_ratio"],
            "night_type": infer_night_type_from_archive(row),
            "quality_flag": row["quality_flag"],
            "layer": "archive_only_settlement_candidate",
        }
        for row in daily_rows
    ]


def london_tmin_segment(local_dt: datetime) -> str:
    hour = local_dt.hour
    if 0 <= hour <= 8:
        return "morning_cold"
    if 20 <= hour <= 23:
        return "evening_cold"
    if 9 <= hour <= 19:
        return "daytime_low_unusual"
    return "unknown"


def london_tmax_segment(local_dt: datetime) -> str:
    hour = local_dt.hour
    if 11 <= hour <= 17:
        return "normal_day_peak"
    if 18 <= hour <= 23:
        return "late_or_evening_peak"
    if 0 <= hour <= 10:
        return "morning_or_boundary_peak"
    return "unknown"


def infer_night_type_from_archive(row: Dict[str, Any]) -> str:
    segment = str(row.get("tmin_segment") or "")
    if segment == "morning_cold":
        return "standard_morning_min"
    if segment == "evening_cold":
        return "evening_drop_min"
    return "boundary_or_daytime_min"


def archive_quality(daily_rows: Sequence[Dict[str, Any]], hourly_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not daily_rows:
        return {"status": "NO_ARCHIVE", "days": 0}
    good_days = [row for row in daily_rows if row.get("quality_flag") == "ok"]
    conflict_days = [row for row in daily_rows if safe_float(row.get("source_conflict_count")) and safe_float(row.get("source_conflict_count")) > 0]
    unusual_tmin = [row for row in daily_rows if row.get("tmin_segment") == "daytime_low_unusual"]
    late_tmax = [row for row in daily_rows if row.get("tmax_segment") != "normal_day_peak"]
    return {
        "status": "READY" if len(good_days) / len(daily_rows) >= 0.95 else "PARTIAL",
        "date_start": daily_rows[0]["date"],
        "date_end": daily_rows[-1]["date"],
        "days": len(daily_rows),
        "good_days": len(good_days),
        "good_day_rate": len(good_days) / len(daily_rows),
        "hourly_rows": len(hourly_rows),
        "source_conflict_days": len(conflict_days),
        "daytime_low_unusual_days": len(unusual_tmin),
        "non_standard_tmax_segment_days": len(late_tmax),
    }


def summarize_tmax_settlement(path: Path) -> Dict[str, Any]:
    rows = read_csv(path)
    if not rows:
        return {"tmax_status": "PENDING", "sample_size": 0, "best_candidate": "UNKNOWN"}
    candidate_stats = {
        "EGLC_archive": {"matches": 0, "n": 0, "deltas": []},
        "WU_city": {"matches": 0, "n": 0, "deltas": []},
    }
    for row in rows:
        winning = safe_float(row.get("wu_bucket") or row.get("winning_bucket"))
        eglc = safe_float(row.get("archive_raw_bucket"))
        wu = safe_float(row.get("wu_bucket"))
        for key, value in (("EGLC_archive", eglc), ("WU_city", wu)):
            if winning is None or value is None:
                continue
            candidate_stats[key]["n"] += 1
            delta = value - winning
            candidate_stats[key]["deltas"].append(delta)
            if abs(delta) < 0.01:
                candidate_stats[key]["matches"] += 1
    summary = {}
    for key, item in candidate_stats.items():
        n = int(item["n"])
        matches = int(item["matches"])
        deltas = item["deltas"]
        summary[key] = {
            "n": n,
            "matches": matches,
            "match_rate": matches / n if n else None,
            "avg_delta": mean(deltas) if deltas else None,
        }
    best = max(summary, key=lambda key: summary[key]["match_rate"] or -1)
    return {
        "tmax_status": "WATCH_NOT_TRADING",
        "sample_size": max(item["n"] for item in summary.values()),
        "best_candidate": best,
        "candidates": summary,
        "root_cause": "Tmax settlement aligns better with WU city bucket than raw EGLC archive in local crosscheck.",
    }


def collect_openmeteo_dual() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    raw_payload: Dict[str, Any] = {
        "source": "Open-Meteo Ensemble",
        "station": STATION,
        "coordinates": {"lat": LONDON_LAT, "lon": LONDON_LON},
        "timezone": "Europe/London",
        "sources": {},
    }
    rows: List[Dict[str, Any]] = []
    statuses: List[Dict[str, Any]] = []
    for source_label, model in OPENMETEO_MODELS.items():
        params = {
            "latitude": str(LONDON_LAT),
            "longitude": str(LONDON_LON),
            "hourly": "temperature_2m,temperature_2m_spread",
            "models": model,
            "forecast_days": "10",
            "timezone": "Europe/London",
        }
        url = OPENMETEO_URL + "?" + urllib.parse.urlencode(params)
        try:
            payload = read_json_url(url)
            raw_payload["sources"][source_label] = payload
            source_rows = daily_stats_from_openmeteo_payload(source_label, model, payload)
            rows.extend(source_rows)
            statuses.append({"source": source_label, "status": "OK", "rows": len(source_rows), "message": "Open-Meteo ensemble members parsed."})
        except Exception as exc:
            raw_payload["sources"][source_label] = {"error": str(exc), "url": url}
            statuses.append({"source": source_label, "status": "ERROR", "rows": 0, "message": str(exc)[:180]})
    write_json(OPENMETEO_RAW_PATH, raw_payload)
    return rows, statuses


def daily_stats_from_openmeteo_payload(source: str, model: str, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    member_keys = sorted(
        key
        for key in hourly
        if key.startswith(f"temperature_2m_{model}_member") or key.startswith("temperature_2m_member")
    )
    per_member_day: Dict[Tuple[str, str], List[Tuple[datetime, float]]] = defaultdict(list)
    for idx, time_text in enumerate(times):
        local_dt = parse_local_naive(time_text)
        if local_dt is None:
            continue
        for key in member_keys:
            values = hourly.get(key)
            if not isinstance(values, list) or idx >= len(values):
                continue
            temp = safe_float(values[idx])
            if temp is None:
                continue
            per_member_day[(key, local_dt.date().isoformat())].append((local_dt, temp))
    return daily_stats_from_member_day(source, per_member_day, "openmeteo")


def collect_gribstream_aifs_dual() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    token = os.environ.get("GRIBSTREAM_API_TOKEN")
    if not token:
        write_json(
            GRIBSTREAM_RAW_PATH,
            {
                "source": "GribStream AIFS ENS",
                "station": STATION,
                "status": "TOKEN_REQUIRED",
                "reason": "Set GRIBSTREAM_API_TOKEN in environment. Token is not stored in repo.",
            },
        )
        return [], {"source": "gribstream_aifs_ens", "status": "TOKEN_REQUIRED", "rows": 0, "message": "GRIBSTREAM_API_TOKEN missing."}
    times = [
        datetime.combine(date.fromisoformat(RUN_DATE) + timedelta(days=day), datetime.min.time(), tzinfo=timezone.utc)
        + timedelta(hours=hour)
        for day in range(10)
        for hour in range(24)
    ]
    payload = {
        "timesList": [stamp.isoformat().replace("+00:00", "Z") for stamp in times],
        "coordinates": [{"lat": LONDON_LAT, "lon": LONDON_LON, "name": "eglc"}],
        "variables": [{"name": "2t", "level": "sfc", "info": "", "alias": "temp_2m"}],
        "members": list(range(51)),
    }
    try:
        csv_text = post_csv(GRIBSTREAM_AIFS_URL, payload, token)
        parsed = parse_gribstream_csv(csv_text)
        rows = daily_stats_from_gribstream(parsed)
        write_json(
            GRIBSTREAM_RAW_PATH,
            {
                "source": "GribStream AIFS ENS",
                "station": STATION,
                "status": "OK",
                "request": {**payload, "members": "0..50"},
                "raw_row_count": len(parsed),
                "sample_rows": parsed[:25],
            },
        )
        return rows, {"source": "gribstream_aifs_ens", "status": "OK", "rows": len(parsed), "message": f"Parsed {len(parsed)} hourly member rows."}
    except Exception as exc:
        write_json(GRIBSTREAM_RAW_PATH, {"source": "GribStream AIFS ENS", "station": STATION, "status": "ERROR", "reason": str(exc)})
        return [], {"source": "gribstream_aifs_ens", "status": "ERROR", "rows": 0, "message": str(exc)[:180]}


def parse_gribstream_csv(csv_text: str) -> List[Dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(csv_text))
    out: List[Dict[str, Any]] = []
    for row in reader:
        kelvin = safe_float(row.get("temp_2m"))
        temp_c = kelvin - 273.15 if kelvin is not None and kelvin > 150 else kelvin
        out.append(
            {
                "forecasted_at": clean(row.get("forecasted_at")),
                "forecasted_time": clean(row.get("forecasted_time")),
                "member": clean(row.get("member")),
                "temp_c": temp_c,
            }
        )
    return out


def daily_stats_from_gribstream(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    per_member_day: Dict[Tuple[str, str], List[Tuple[datetime, float]]] = defaultdict(list)
    for row in rows:
        valid = parse_dt(row.get("forecasted_time"))
        temp = safe_float(row.get("temp_c"))
        member = clean(row.get("member"))
        if valid is None or temp is None or not member:
            continue
        local = valid.astimezone(LONDON_TZ)
        per_member_day[(member, local.date().isoformat())].append((local.replace(tzinfo=None), temp))
    return daily_stats_from_member_day("gribstream_aifs_ens", per_member_day, "gribstream")


def daily_stats_from_member_day(
    source: str,
    per_member_day: Dict[Tuple[str, str], List[Tuple[datetime, float]]],
    raw_source: str,
) -> List[Dict[str, Any]]:
    grouped_metric: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    grouped_times: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for (_member, day), points in per_member_day.items():
        if not points:
            continue
        tmax_dt, tmax = max(points, key=lambda item: (item[1], item[0]))
        tmin_dt, tmin = min(points, key=lambda item: (item[1], item[0]))
        grouped_metric[(day, "tmax")].append(tmax)
        grouped_metric[(day, "tmin")].append(tmin)
        grouped_times[(day, "tmax")].append(tmax_dt.strftime("%H:%M"))
        grouped_times[(day, "tmin")].append(tmin_dt.strftime("%H:%M"))
    rows: List[Dict[str, Any]] = []
    for (day, metric), values in sorted(grouped_metric.items()):
        rows.append(ensemble_stat_row(source, raw_source, day, metric, values, grouped_times[(day, metric)]))
    return rows


def ensemble_stat_row(source: str, raw_source: str, day: str, metric: str, values: Sequence[float], times: Sequence[str]) -> Dict[str, Any]:
    p05 = percentile(values, 5)
    p95 = percentile(values, 95)
    mode_time = most_common(times)
    return {
        "date": day,
        "city": CITY_NAME,
        "station": STATION,
        "source": source,
        "raw_source": raw_source,
        "metric": metric,
        "member_count": len(values),
        "mean_c": fmt(mean(values), 2),
        "spread_c": fmt(pstdev(values) if len(values) > 1 else 0.0, 2),
        "min_member_c": fmt(min(values), 2),
        "max_member_c": fmt(max(values), 2),
        "p05_c": fmt(p05, 2),
        "p95_c": fmt(p95, 2),
        "tail_range_c": fmt((p95 - p05) if p05 is not None and p95 is not None else None, 2),
        "typical_time_local": mode_time,
        "edge_note": edge_note(metric, values),
    }


def edge_note(metric: str, values: Sequence[float]) -> str:
    spread = pstdev(values) if len(values) > 1 else 0.0
    if spread >= 1.5:
        return f"{metric}_wide_distribution_watch"
    if spread >= 1.0:
        return f"{metric}_moderate_uncertainty"
    return f"{metric}_tight_distribution"


def build_decision(
    quality: Dict[str, Any],
    tmax_settlement: Dict[str, Any],
    ensemble_rows: Sequence[Dict[str, Any]],
    source_status: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    tmin_rows = [row for row in ensemble_rows if row.get("metric") == "tmin"]
    tmax_rows = [row for row in ensemble_rows if row.get("metric") == "tmax"]
    max_tmin_spread = max([safe_float(row.get("spread_c")) or 0.0 for row in tmin_rows], default=0.0)
    max_tmax_spread = max([safe_float(row.get("spread_c")) or 0.0 for row in tmax_rows], default=0.0)
    gribstream_ok = any(row.get("source") == "gribstream_aifs_ens" and row.get("status") == "OK" for row in source_status)
    openmeteo_ok = any(str(row.get("source", "")).startswith("openmeteo") and row.get("status") == "OK" for row in source_status)
    return {
        "city": CITY_NAME,
        "station": STATION,
        "run_date": RUN_DATE,
        "archive_status": quality.get("status"),
        "tmax_settlement_status": tmax_settlement.get("tmax_status"),
        "tmax_best_candidate": tmax_settlement.get("best_candidate"),
        "tmin_settlement_status": "PENDING_NEEDS_LOW_TEMP_CLOSEOUT_SAMPLE",
        "tmax_readiness": "WATCH",
        "tmin_readiness": "PAPER_SHADOW",
        "ensemble_status": "OK" if openmeteo_ok or gribstream_ok else "BLOCKED",
        "max_tmax_spread_c": round(max_tmax_spread, 2),
        "max_tmin_spread_c": round(max_tmin_spread, 2),
        "allowed_now": [
            "build London Tmax/Tmin operator shadow cards",
            "collect settlement evidence for lowest-temperature London markets",
            "use ensembles for paper-edge ranking only",
        ],
        "blocked": [
            "auto-trading",
            "market-confirmed alerts",
            "using EGLC archive as final settlement truth without WU closeout verification",
            "promoting London Tmax above WATCH until root-cause evidence clears",
        ],
        "next_step": "Collect 7-10 closed London Tmin markets with WU/EGLC final and compare against archive Tmin buckets.",
    }


def render_quality(quality: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# London Dual Temperature Archive Quality",
            "",
            f"- Status: `{quality.get('status')}`.",
            f"- Date range: `{quality.get('date_start')}` to `{quality.get('date_end')}`.",
            f"- Daily rows: `{quality.get('days')}`.",
            f"- Good day rate: `{fmt(quality.get('good_day_rate'), 3)}`.",
            f"- Hourly rows: `{quality.get('hourly_rows')}`.",
            f"- Source-conflict days: `{quality.get('source_conflict_days')}`.",
            f"- Tmin daytime-unusual days: `{quality.get('daytime_low_unusual_days')}`.",
            f"- Tmax non-standard segment days: `{quality.get('non_standard_tmax_segment_days')}`.",
            "",
            "## Interpretation",
            "",
            "Archive quality is strong enough for shadow Tmax/Tmin analysis, but it is not final market truth by itself.",
        ]
    )


def render_settlement_status(tmax: Dict[str, Any]) -> str:
    candidates = tmax.get("candidates") if isinstance(tmax.get("candidates"), dict) else {}
    lines = [
        "# London Dual Temperature Settlement Status",
        "",
        "## Tmax",
        "",
        f"- Status: `{tmax.get('tmax_status')}`.",
        f"- Best local candidate from existing cross-check: `{tmax.get('best_candidate')}`.",
        f"- Sample size: `{tmax.get('sample_size')}`.",
        f"- Root cause note: {tmax.get('root_cause') or 'n/a'}",
        "",
        "| Candidate | Matches | Sample | Match Rate | Avg Delta |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for key, item in candidates.items():
        lines.append(
            f"| {key} | {item.get('matches')} | {item.get('n')} | {fmt(item.get('match_rate'), 3)} | {fmt(item.get('avg_delta'), 2)} |"
        )
    lines.extend(
        [
            "",
            "## Tmin",
            "",
            "- Status: `PENDING_NEEDS_LOW_TEMP_CLOSEOUT_SAMPLE`.",
            "- Hypothesis: WU/EGLC or WU London market page must be verified on closed Lowest Temperature markets.",
            "- Guard: Tmin cannot move beyond `paper/shadow` until settlement sample exists.",
        ]
    )
    return "\n".join(lines)


def render_guardrails() -> str:
    return "\n".join(
        [
            "# London Tmax/Tmin Logic Guardrails",
            "",
            "- Use Europe/London local calendar dates; DST must be preserved.",
            "- For Tmax, preserve max monotonically within local day; never let a later cooler update lower day_max.",
            "- For Tmin, preserve min monotonically within local day; never let a later warmer update raise day_min.",
            "- Lowest-temperature market can resolve from morning or late evening; do not assume night-only window.",
            "- Archive EGLC is evidence, not final settlement, until WU closeout match is verified.",
            "- Ensemble data is shadow only: no auto-alerts, no auto-trade, no live truth override.",
            "- If WU city bucket and EGLC archive differ by 1°C, market-facing confidence must be downgraded.",
        ]
    )


def render_source_status(status_rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# London Dual Temperature Ensemble Source Status",
        "",
        "| Source | Status | Rows | Message |",
        "| --- | --- | ---: | --- |",
    ]
    for row in status_rows:
        lines.append(f"| {row.get('source')} | `{row.get('status')}` | {row.get('rows')} | {row.get('message')} |")
    return "\n".join(lines)


def render_shadow_verdict(decision: Dict[str, Any], ensemble_rows: Sequence[Dict[str, Any]], source_status: Sequence[Dict[str, Any]]) -> str:
    top_tmax = top_spread_rows(ensemble_rows, "tmax", limit=5)
    top_tmin = top_spread_rows(ensemble_rows, "tmin", limit=5)
    lines = [
        "# London Dual Temperature Shadow Verdict",
        "",
        f"- Archive status: `{decision['archive_status']}`.",
        f"- Tmax readiness: `{decision['tmax_readiness']}`.",
        f"- Tmin readiness: `{decision['tmin_readiness']}`.",
        f"- Ensemble status: `{decision['ensemble_status']}`.",
        f"- Max Tmax spread: `{decision['max_tmax_spread_c']}°C`.",
        f"- Max Tmin spread: `{decision['max_tmin_spread_c']}°C`.",
        "",
        "## Top Tmax Uncertainty",
        "",
        render_compact_rows(top_tmax),
        "",
        "## Top Tmin Uncertainty",
        "",
        render_compact_rows(top_tmin),
        "",
        "## Decision",
        "",
        "- Do not promote London to automated trading.",
        "- Use this pack to collect paper decisions and closeout evidence.",
        "- First monetization gate is London Tmin settlement verification, not model tuning.",
    ]
    return "\n".join(lines)


def render_operator_plan(decision: Dict[str, Any]) -> str:
    lines = [
        "# London Dual Temperature Operator Plan",
        "",
        "## Safe Now",
        "",
    ]
    lines.extend(f"- {item}" for item in decision["allowed_now"])
    lines.extend(["", "## Blocked", ""])
    lines.extend(f"- {item}" for item in decision["blocked"])
    lines.extend(
        [
            "",
            "## Next Concrete Step",
            "",
            f"- {decision['next_step']}",
        ]
    )
    return "\n".join(lines)


def top_spread_rows(rows: Sequence[Dict[str, Any]], metric: str, limit: int = 5) -> List[Dict[str, Any]]:
    filtered = [row for row in rows if row.get("metric") == metric]
    filtered.sort(key=lambda row: safe_float(row.get("spread_c")) or -1.0, reverse=True)
    return filtered[:limit]


def render_compact_rows(rows: Sequence[Dict[str, Any]]) -> str:
    if not rows:
        return "_No rows._"
    lines = ["| Date | Source | Mean | Spread | p05 | p95 | Time |", "| --- | --- | ---: | ---: | ---: | ---: | --- |"]
    for row in rows:
        lines.append(
            f"| {row.get('date')} | {row.get('source')} | {row.get('mean_c')} | {row.get('spread_c')} | {row.get('p05_c')} | {row.get('p95_c')} | {row.get('typical_time_local')} |"
        )
    return "\n".join(lines)


def post_csv(url: str, payload: Dict[str, Any], token: str) -> str:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "text/csv",
            "User-Agent": HTTP_USER_AGENT,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read().decode("utf-8", errors="replace")


def read_json_url(url: str) -> Dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": HTTP_USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if not isinstance(payload, dict):
        raise ValueError("JSON response is not an object")
    return payload


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def parse_dt(value: Any) -> Optional[datetime]:
    text = clean(value)
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_local_naive(value: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "n/a"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def fmt(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


def rounded_bucket(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return str(int(math.floor(number + 0.5)))


def percentile(values: Sequence[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * pct / 100.0
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] * (upper - pos) + ordered[upper] * (pos - lower)


def most_common(values: Sequence[str]) -> str:
    counts: Dict[str, int] = defaultdict(int)
    for value in values:
        counts[value] += 1
    if not counts:
        return ""
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def dual_archive_fields() -> List[str]:
    return [
        "date",
        "station",
        "tmax_c",
        "tmax_bucket",
        "tmax_time_local",
        "tmax_time_utc",
        "tmin_c",
        "tmin_bucket",
        "tmin_time_local",
        "tmin_time_utc",
        "daily_amplitude_c",
        "observations",
        "covered_hours",
        "coverage_ratio",
        "day_window_obs",
        "cold_window_obs",
        "quality_flag",
        "tmax_source_names",
        "source_conflict_count",
        "tmin_segment",
        "tmax_segment",
    ]


def tmin_fields() -> List[str]:
    return ["date", "station", "tmin_eglc", "tmin_bucket", "hour_of_min_local", "n_obs", "coverage_pct", "night_type", "quality_flag", "layer"]


def ensemble_fields() -> List[str]:
    return [
        "date",
        "city",
        "station",
        "source",
        "raw_source",
        "metric",
        "member_count",
        "mean_c",
        "spread_c",
        "min_member_c",
        "max_member_c",
        "p05_c",
        "p95_c",
        "tail_range_c",
        "typical_time_local",
        "edge_note",
    ]


if __name__ == "__main__":
    main()
