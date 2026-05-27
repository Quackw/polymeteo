from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: London EGLC archive, WU settlement reconciliation, and readiness passport.

This is a London-only analysis layer. It creates report artifacts from existing
local evidence and never changes live truth, thresholds, alerts, Telegram
routing, settlement contracts, or auto-trading.
"""

import csv
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from project_paths import BASE_DIR


RUN_DATE = "2026-04-27"
CITY = "London"
STATION = "EGLC"
LAT = 51.5050
LON = 0.0553
TZ = ZoneInfo("Europe/London")

REPO_ROOT = BASE_DIR
INPUT_HOURLY = REPO_ROOT / "reports/analysis/london_hourly_archive.csv"
INPUT_DUAL = REPO_ROOT / "reports/analysis/london_dual_temperature_archive.csv"
INPUT_CROSSCHECK = REPO_ROOT / "reports/analysis/london_settlement_crosscheck.csv"
INPUT_STATION_COMPARISON = REPO_ROOT / "reports/analysis/london_station_candidate_comparison.csv"
INPUT_SHADOW = REPO_ROOT / "reports/ensemble/london/london_dual_temperature_shadow_2026-04-27.csv"

OUT_ARCHIVE = REPO_ROOT / "reports/archive/london"
OUT_SETTLEMENT = REPO_ROOT / "reports/settlement/london"
OUT_MARKET = REPO_ROOT / "reports/market/london"
OUT_CALIBRATION = REPO_ROOT / "reports/calibration/london"
OUT_ANALYSIS = REPO_ROOT / "reports/analysis/london"

METAR_ARCHIVE_PATH = OUT_ARCHIVE / "eglc_metar_archive_2023_2026.csv"
WU_DAILY_PATH = OUT_ARCHIVE / "wu_eglc_daily_2023_2026.csv"
QUALITY_PATH = OUT_ARCHIVE / "eglc_archive_quality_summary.md"
CANONICAL_DAILY_PATH = OUT_ARCHIVE / "eglc_daily_max_canonical_2023_2026.csv"
SEASONAL_STATS_PATH = OUT_ARCHIVE / "london_seasonal_stats.md"
BUCKET_HISTOGRAM_PATH = OUT_MARKET / "london_bucket_histogram.md"

WU_METAR_COMPARISON_PATH = OUT_SETTLEMENT / "wu_vs_metar_daily_comparison.csv"
ROOT_CAUSE_PATH = OUT_SETTLEMENT / "eglc_root_cause_analysis.md"
SETTLEMENT_SOURCE_PATH = OUT_SETTLEMENT / "london_settlement_source_verification.md"

MODEL_VERIFICATION_PATH = OUT_CALIBRATION / "model_verification_gfs_ecmwf.csv"
MODEL_BIAS_PATH = OUT_CALIBRATION / "model_bias_summary.md"
ENSEMBLE_VS_DETERMINISTIC_PATH = OUT_CALIBRATION / "ensemble_vs_deterministic.md"

CLOB_HISTORY_PATH = OUT_MARKET / "london_clob_history.csv"
MARKET_BIAS_PATH = OUT_MARKET / "london_market_bias_profile.md"
TRADING_RULES_PATH = OUT_MARKET / "london_trading_rules_v1.md"

READINESS_ASSESSMENT_PATH = OUT_ANALYSIS / "london_readiness_assessment.md"
READINESS_PASSPORT_PATH = OUT_ANALYSIS / "london_readiness_passport.md"
SUMMARY_JSON_PATH = OUT_ANALYSIS / "london_readiness_blueprint_summary.json"


def main() -> None:
    for directory in (OUT_ARCHIVE, OUT_SETTLEMENT, OUT_MARKET, OUT_CALIBRATION, OUT_ANALYSIS):
        directory.mkdir(parents=True, exist_ok=True)

    hourly = load_hourly(INPUT_HOURLY)
    daily = build_daily_from_hourly(hourly)
    crosscheck = load_crosscheck(INPUT_CROSSCHECK)
    station_comparison = load_station_comparison(INPUT_STATION_COMPARISON)
    shadow_rows = read_csv(INPUT_SHADOW)

    write_csv(METAR_ARCHIVE_PATH, metar_archive_rows(hourly), metar_archive_fields())
    write_csv(WU_DAILY_PATH, wu_daily_rows(crosscheck), wu_daily_fields())

    quality = quality_summary(daily, crosscheck)
    write_text(QUALITY_PATH, render_quality(quality))

    comparison_rows = wu_vs_metar_rows(daily, crosscheck)
    write_csv(WU_METAR_COMPARISON_PATH, comparison_rows, wu_metar_fields())

    root_cause = root_cause_summary(comparison_rows, daily, station_comparison)
    write_text(ROOT_CAUSE_PATH, render_root_cause(root_cause))
    write_text(SETTLEMENT_SOURCE_PATH, render_settlement_source(root_cause, station_comparison))

    canonical = canonical_daily_rows(daily, crosscheck)
    write_csv(CANONICAL_DAILY_PATH, canonical, canonical_fields())
    write_text(SEASONAL_STATS_PATH, render_seasonal_stats(canonical))
    write_text(BUCKET_HISTOGRAM_PATH, render_bucket_histogram(canonical))

    write_csv(MODEL_VERIFICATION_PATH, [], model_verification_fields())
    write_text(MODEL_BIAS_PATH, render_model_bias_status(shadow_rows))
    write_text(ENSEMBLE_VS_DETERMINISTIC_PATH, render_ensemble_status(shadow_rows))

    write_csv(CLOB_HISTORY_PATH, clob_placeholder_rows(crosscheck), clob_fields())
    write_text(MARKET_BIAS_PATH, render_market_bias_status(crosscheck))
    write_text(TRADING_RULES_PATH, render_trading_rules())

    readiness = readiness_decision(quality, root_cause, shadow_rows)
    write_text(READINESS_ASSESSMENT_PATH, render_readiness_assessment(readiness, quality, root_cause))
    write_text(READINESS_PASSPORT_PATH, render_readiness_passport(readiness, quality, root_cause))
    write_json(SUMMARY_JSON_PATH, {"quality": quality, "root_cause": root_cause, "readiness": readiness})


def load_hourly(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw in read_csv(path):
        utc = parse_dt(raw.get("timestamp_utc"))
        temp = safe_float(raw.get("temperature_c"))
        if utc is None or temp is None:
            continue
        local = utc.astimezone(TZ)
        raw_observation = clean(raw.get("raw_observation"))
        rows.append(
            {
                "timestamp_utc": utc.astimezone(timezone.utc),
                "timestamp_local": local,
                "date": local.date().isoformat(),
                "temperature_c": temp,
                "dew_point_c": safe_float(raw.get("dew_point_c")),
                "pressure_hpa": safe_float(raw.get("pressure_hpa")),
                "wind_speed": safe_float(raw.get("wind_speed")),
                "wind_direction": clean(raw.get("wind_direction")),
                "clouds": clean(raw.get("clouds")),
                "visibility_m": safe_float(raw.get("visibility_m")),
                "source_name": clean(raw.get("source_name")),
                "source_quality": clean(raw.get("source_quality")),
                "raw_observation": raw_observation,
                "is_auto": " AUTO " in f" {raw_observation} ",
                "is_speci": raw_observation.startswith("SPECI ") or " SPECI " in f" {raw_observation} ",
            }
        )
    rows.sort(key=lambda row: row["timestamp_utc"])
    return rows


def build_daily_from_hourly(hourly: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in hourly:
        grouped[row["date"]].append(row)
    rows: List[Dict[str, Any]] = []
    for day in sorted(grouped):
        points = grouped[day]
        tmax = max(points, key=lambda row: (row["temperature_c"], row["timestamp_utc"]))
        tmin = min(points, key=lambda row: (row["temperature_c"], row["timestamp_utc"]))
        hours = {row["timestamp_local"].replace(minute=0, second=0, microsecond=0).isoformat() for row in points}
        rows.append(
            {
                "date": day,
                "metar_max_c": tmax["temperature_c"],
                "metar_max_bucket": bucket(tmax["temperature_c"]),
                "metar_max_time_local": tmax["timestamp_local"].isoformat(timespec="seconds"),
                "metar_min_c": tmin["temperature_c"],
                "metar_min_bucket": bucket(tmin["temperature_c"]),
                "metar_min_time_local": tmin["timestamp_local"].isoformat(timespec="seconds"),
                "observations": len(points),
                "covered_hours": len(hours),
                "coverage_ratio": min(1.0, len(hours) / 24.0),
                "auto_obs": sum(1 for row in points if row["is_auto"]),
                "speci_obs": sum(1 for row in points if row["is_speci"]),
                "manual_or_unknown_obs": sum(1 for row in points if not row["is_auto"]),
                "tmax_raw_observation": tmax["raw_observation"],
                "source_names": ";".join(sorted({row["source_name"] for row in points if row["source_name"]})),
            }
        )
    return rows


def load_crosscheck(path: Path) -> List[Dict[str, Any]]:
    rows = read_csv(path)
    rows.sort(key=lambda row: row.get("local_date", ""))
    return rows


def load_station_comparison(path: Path) -> List[Dict[str, Any]]:
    return read_csv(path)


def metar_archive_rows(hourly: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in hourly:
        out.append(
            {
                "timestamp_utc": row["timestamp_utc"].isoformat(timespec="seconds").replace("+00:00", "Z"),
                "timestamp_local": row["timestamp_local"].isoformat(timespec="seconds"),
                "temp_c": fmt(row["temperature_c"]),
                "dewpoint_c": fmt(row["dew_point_c"]),
                "pressure_hpa": fmt(row["pressure_hpa"]),
                "wind_speed": fmt(row["wind_speed"]),
                "wind_dir_deg": row["wind_direction"],
                "clouds": row["clouds"],
                "visibility_m": fmt(row["visibility_m"], 0),
                "is_auto": bool_text(row["is_auto"]),
                "is_speci": bool_text(row["is_speci"]),
                "raw_metar": row["raw_observation"],
                "source": row["source_name"],
            }
        )
    return out


def wu_daily_rows(crosscheck: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in crosscheck:
        out.append(
            {
                "date": row.get("local_date", ""),
                "max_temp_c": row.get("wu_summary_max_c", ""),
                "max_bucket": row.get("wu_bucket", ""),
                "min_temp_c": "",
                "avg_temp_c": "",
                "status": row.get("wu_status", ""),
                "finalized": row.get("wu_finalized", ""),
                "fetch_status": row.get("wu_fetch_status", ""),
                "source": "Wunderground EGLC daily summary",
                "note": "Local available WU cross-check sample only; full 2023-2026 WU daily history still needs collection.",
            }
        )
    return out


def quality_summary(daily: Sequence[Dict[str, Any]], crosscheck: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not daily:
        return {"metar_status": "NO_ARCHIVE"}
    start = date.fromisoformat(daily[0]["date"])
    end = date.fromisoformat(daily[-1]["date"])
    expected_days = (end - start).days + 1
    present_dates = {row["date"] for row in daily}
    missing_dates = [d.isoformat() for d in date_range(start, end) if d.isoformat() not in present_dates]
    good_days = [row for row in daily if row["coverage_ratio"] >= 0.95]
    wu_dates = {row.get("local_date", "") for row in crosscheck if safe_float(row.get("wu_summary_max_c")) is not None}
    return {
        "metar_status": "READY" if len(good_days) / expected_days >= 0.95 and not long_gap(missing_dates) else "PARTIAL",
        "metar_start": daily[0]["date"],
        "metar_end": daily[-1]["date"],
        "metar_days": len(daily),
        "metar_expected_days": expected_days,
        "metar_day_coverage": len(daily) / expected_days,
        "metar_good_day_rate": len(good_days) / expected_days,
        "metar_missing_days": missing_dates,
        "metar_long_gap_days": max_gap_days(missing_dates),
        "wu_sample_start": min(wu_dates) if wu_dates else "",
        "wu_sample_end": max(wu_dates) if wu_dates else "",
        "wu_sample_days": len(wu_dates),
        "wu_full_history_status": "PARTIAL_NEEDS_FETCH",
        "wu_full_history_coverage": len(wu_dates) / expected_days,
    }


def wu_vs_metar_rows(daily: Sequence[Dict[str, Any]], crosscheck: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_day = {row["date"]: row for row in daily}
    rows: List[Dict[str, Any]] = []
    for wu in crosscheck:
        day = wu.get("local_date", "")
        metar = by_day.get(day)
        if not metar:
            continue
        metar_max = safe_float(metar.get("metar_max_c"))
        wu_max = safe_float(wu.get("wu_summary_max_c"))
        diff = None if metar_max is None or wu_max is None else wu_max - metar_max
        rows.append(
            {
                "date": day,
                "metar_max_c": fmt(metar_max),
                "metar_bucket": metar.get("metar_max_bucket", ""),
                "wu_max_c": fmt(wu_max),
                "wu_bucket": wu.get("wu_bucket", ""),
                "wu_minus_metar_c": fmt(diff),
                "abs_diff_ge_1c": bool_text(diff is not None and abs(diff) >= 1.0),
                "metar_report_mode": report_mode(metar),
                "auto_obs": metar.get("auto_obs", ""),
                "speci_obs": metar.get("speci_obs", ""),
                "metar_tmax_time_local": metar.get("metar_max_time_local", ""),
                "raw_tmax_observation": metar.get("tmax_raw_observation", ""),
                "wu_status": wu.get("wu_status", ""),
                "verdict": wu.get("verdict", ""),
                "root_cause_hint": root_hint(diff, metar, wu),
            }
        )
    return rows


def root_cause_summary(
    comparison_rows: Sequence[Dict[str, Any]],
    daily: Sequence[Dict[str, Any]],
    station_comparison: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    diffs = [value for row in comparison_rows for value in [safe_float(row.get("wu_minus_metar_c"))] if value is not None]
    divergent = [value for value in diffs if abs(value) >= 1.0]
    wu_warmer = [value for value in diffs if value > 0]
    auto_share = mean([row["auto_obs"] / row["observations"] for row in daily if row.get("observations")]) if daily else 0.0
    best_station = best_station_candidate(station_comparison)
    return {
        "sample_days": len(comparison_rows),
        "diff_avg_c": mean(diffs) if diffs else None,
        "diff_std_c": pstdev(diffs) if len(diffs) > 1 else 0.0,
        "diff_abs_ge_1c_count": len(divergent),
        "diff_abs_ge_1c_rate": len(divergent) / len(diffs) if diffs else 0.0,
        "wu_warmer_count": len(wu_warmer),
        "wu_warmer_rate": len(wu_warmer) / len(diffs) if diffs else 0.0,
        "metar_auto_share": auto_share,
        "best_station_candidate": best_station.get("station", "UNKNOWN"),
        "best_station_match_rate": safe_float(best_station.get("match_rate")),
        "best_station_sample_size": safe_int(best_station.get("sample_size")),
        "settlement_source": "Wunderground EGLC daily history",
        "root_cause": "settlement_source_alignment_and_runtime_reset",
        "root_cause_confidence": "MEDIUM",
        "forensic_note": (
            "Polymarket rules point to Wunderground EGLC finalized daily history. "
            "Local WU closeout rows align with the market-style bucket better than raw METAR archive. "
            "The evidence does not prove a pure AUTO/MANUAL cause; WU daily aggregation/finalization and "
            "runtime reset/floor loss remain the actionable failure modes."
        ),
    }


def canonical_daily_rows(daily: Sequence[Dict[str, Any]], crosscheck: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    wu_by_day = {row.get("local_date", ""): row for row in crosscheck}
    rows: List[Dict[str, Any]] = []
    for row in daily:
        wu = wu_by_day.get(row["date"], {})
        wu_max = safe_float(wu.get("wu_summary_max_c"))
        canonical_max = wu_max if wu_max is not None else safe_float(row.get("metar_max_c"))
        canonical_source = "WU_EGLC_finalized_sample" if wu_max is not None else "METAR_EGLC_proxy_unverified"
        confidence = "settlement_aligned_sample" if wu_max is not None else "archive_proxy"
        rows.append(
            {
                "date": row["date"],
                "station": STATION,
                "canonical_max_c": fmt(canonical_max),
                "canonical_max_bucket": bucket(canonical_max),
                "canonical_source": canonical_source,
                "canonical_confidence": confidence,
                "metar_max_c": fmt(row.get("metar_max_c")),
                "wu_max_c": fmt(wu_max),
                "metar_min_c": fmt(row.get("metar_min_c")),
                "metar_min_bucket": row.get("metar_min_bucket", ""),
                "tmax_time_local": row.get("metar_max_time_local", ""),
                "tmin_time_local": row.get("metar_min_time_local", ""),
                "coverage_ratio": fmt(row.get("coverage_ratio"), 3),
                "notes": "Do not use proxy rows as final settlement truth." if wu_max is None else "",
            }
        )
    return rows


def render_quality(quality: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# EGLC Archive Quality Summary",
            "",
            "## METAR / IEM / NOAA Archive",
            "",
            f"- Status: `{quality['metar_status']}`.",
            f"- Range: `{quality['metar_start']}` to `{quality['metar_end']}`.",
            f"- Days present: `{quality['metar_days']}` / `{quality['metar_expected_days']}`.",
            f"- Daily coverage: `{fmt(quality['metar_day_coverage'], 3)}`.",
            f"- Good-day rate: `{fmt(quality['metar_good_day_rate'], 3)}`.",
            f"- Longest missing-day gap: `{quality['metar_long_gap_days']}` days.",
            "",
            "## Wunderground Daily History",
            "",
            f"- Status: `{quality['wu_full_history_status']}`.",
            f"- Local sample range: `{quality['wu_sample_start']}` to `{quality['wu_sample_end']}`.",
            f"- Sample days: `{quality['wu_sample_days']}`.",
            f"- Full-period coverage from local artifacts: `{fmt(quality['wu_full_history_coverage'], 3)}`.",
            "",
            "## Interpretation",
            "",
            "- METAR archive is strong enough for forensic reconstruction and model calibration support.",
            "- WU full-history scraping is not complete in local artifacts; WU is the settlement source, so this remains the main data gap.",
            "- No missing day is filled by guesses or synthetic values.",
        ]
    )


def render_root_cause(summary: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# EGLC WU vs METAR Root Cause Analysis",
            "",
            f"- Sample days compared: `{summary['sample_days']}`.",
            f"- Average WU - METAR Tmax delta: `{fmt(summary['diff_avg_c'])}°C`.",
            f"- Delta std dev: `{fmt(summary['diff_std_c'])}°C`.",
            f"- Days with `|diff| >= 1°C`: `{summary['diff_abs_ge_1c_count']}` (`{fmt(summary['diff_abs_ge_1c_rate'], 3)}`).",
            f"- WU warmer than METAR: `{summary['wu_warmer_count']}` (`{fmt(summary['wu_warmer_rate'], 3)}`).",
            f"- METAR AUTO share across archive: `{fmt(summary['metar_auto_share'], 3)}`.",
            f"- Selected root cause: `{summary['root_cause']}`.",
            f"- Confidence: `{summary['root_cause_confidence']}`.",
            "",
            "## Finding",
            "",
            summary["forensic_note"],
            "",
            "## Operational Fix",
            "",
            "- Market-facing London Tmax/Tmin must read WU/EGLC finalized daily history as settlement truth.",
            "- Raw METAR/EGLC can support timing, model calibration, and anomaly forensics, but cannot override WU final.",
            "- Runtime max/min must be monotonic inside the local London date and must not reset below an already observed WU/METAR-supported extreme.",
        ]
    )


def render_settlement_source(summary: Dict[str, Any], station_rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# London Settlement Source Verification",
        "",
        "- Market rules source: Wunderground daily history for London City Airport Station, EGLC.",
        "- Polymarket rules example: `https://polymarket.com/event/highest-temperature-in-london-on-january-9`.",
        "- Resolution URL pattern: `https://www.wunderground.com/history/daily/gb/london/EGLC`.",
        "- Whole-degree Celsius buckets are used by the market rules.",
        "",
        "## Local Candidate Comparison",
        "",
        "| Candidate | Match Rate | Avg Delta | Sample |",
        "| --- | ---: | ---: | ---: |",
    ]
    for row in station_rows:
        lines.append(
            f"| {row.get('station')} | {row.get('match_rate')} | {row.get('avg_delta')} | {row.get('sample_size')} |"
        )
    lines.extend(
        [
            "",
            "## Verdict",
            "",
            f"- Best local candidate: `{summary['best_station_candidate']}` with match rate `{fmt(summary['best_station_match_rate'], 3)}` on sample `{summary['best_station_sample_size']}`.",
            "- Settlement source is treated as `WU_EGLC`, not Heathrow, Gatwick, or raw METAR.",
            "- Trading remains blocked until WU daily collection and CLOB history are complete enough for repeatable paper decisions.",
        ]
    )
    return "\n".join(lines)


def render_seasonal_stats(canonical: Sequence[Dict[str, Any]]) -> str:
    by_month: Dict[int, List[float]] = defaultdict(list)
    by_month_min: Dict[int, List[float]] = defaultdict(list)
    proxy_counts: Counter[int] = Counter()
    for row in canonical:
        month = date.fromisoformat(row["date"]).month
        max_value = safe_float(row.get("canonical_max_c"))
        min_value = safe_float(row.get("metar_min_c"))
        if max_value is not None:
            by_month[month].append(max_value)
        if min_value is not None:
            by_month_min[month].append(min_value)
        if row.get("canonical_confidence") == "archive_proxy":
            proxy_counts[month] += 1
    lines = [
        "# London Seasonal Stats",
        "",
        "| Month | Tmax n | Mean Tmax | Std | P10 | P50 | P90 | Mean Tmin | Proxy Rows |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for month in range(1, 13):
        values = by_month.get(month, [])
        mins = by_month_min.get(month, [])
        lines.append(
            f"| {month} | {len(values)} | {fmt(mean(values) if values else None)} | {fmt(pstdev(values) if len(values) > 1 else 0)} | "
            f"{fmt(percentile(values, 10))} | {fmt(percentile(values, 50))} | {fmt(percentile(values, 90))} | "
            f"{fmt(mean(mins) if mins else None)} | {proxy_counts[month]} |"
        )
    april = [row for row in canonical if date.fromisoformat(row["date"]).month == 4]
    april_values = [safe_float(row.get("canonical_max_c")) for row in april if safe_float(row.get("canonical_max_c")) is not None]
    lines.extend(
        [
            "",
            "## April Context",
            "",
            f"- April rows: `{len(april_values)}`.",
            f"- April mean Tmax: `{fmt(mean(april_values) if april_values else None)}°C`.",
            f"- April range: `{fmt(min(april_values) if april_values else None)}°C` to `{fmt(max(april_values) if april_values else None)}°C`.",
            "- Rows without WU sample are METAR proxy rows and must not be treated as final settlement truth.",
        ]
    )
    return "\n".join(lines)


def render_bucket_histogram(canonical: Sequence[Dict[str, Any]]) -> str:
    april = [row for row in canonical if date.fromisoformat(row["date"]).month == 4]
    tmax_counts = Counter(row["canonical_max_bucket"] for row in april if row.get("canonical_max_bucket"))
    tmin_counts = Counter(row["metar_min_bucket"] for row in april if row.get("metar_min_bucket"))
    lines = [
        "# London Bucket Histogram",
        "",
        "## April Tmax Buckets",
        "",
        "| Bucket | Count |",
        "| ---: | ---: |",
    ]
    for value, count in sorted_bucket_counts(tmax_counts):
        lines.append(f"| {value} | {count} |")
    lines.extend(["", "## April Tmin Buckets", "", "| Bucket | Count |", "| ---: | ---: |"])
    for value, count in sorted_bucket_counts(tmin_counts):
        lines.append(f"| {value} | {count} |")
    lines.extend(
        [
            "",
            "## Guard",
            "",
            "- Histogram is archive/settlement-aligned where WU rows exist and METAR proxy elsewhere.",
            "- It is useful for priors, not final trade sizing.",
        ]
    )
    return "\n".join(lines)


def render_model_bias_status(shadow_rows: Sequence[Dict[str, Any]]) -> str:
    return "\n".join(
        [
            "# London Model Bias Summary",
            "",
            "- Status: `PENDING_HISTORICAL_FORECAST_SNAPSHOTS`.",
            "- Historical GFS/ECMWF T+24 forecast snapshots are not present in local artifacts.",
            "- Current Open-Meteo and GribStream ensemble rows exist, but they are forward-looking shadow evidence, not calibration.",
            f"- Current shadow rows available: `{len(shadow_rows)}`.",
            "",
            "## Required Next Step",
            "",
            "- Collect archived forecast snapshots and compare them against WU/EGLC settlement-aligned daily max/min.",
            "- Until this exists, London cannot be promoted to paper-trading-ready on model evidence.",
        ]
    )


def render_ensemble_status(shadow_rows: Sequence[Dict[str, Any]]) -> str:
    tmax = [row for row in shadow_rows if row.get("metric") == "tmax"]
    tmin = [row for row in shadow_rows if row.get("metric") == "tmin"]
    max_tmax_spread = max([safe_float(row.get("spread_c")) or 0 for row in tmax], default=0)
    max_tmin_spread = max([safe_float(row.get("spread_c")) or 0 for row in tmin], default=0)
    sources = sorted({row.get("source", "") for row in shadow_rows if row.get("source")})
    return "\n".join(
        [
            "# London Ensemble vs Deterministic",
            "",
            "- Status: `SHADOW_ONLY`.",
            f"- Sources available: `{', '.join(sources)}`.",
            f"- Max Tmax ensemble spread: `{fmt(max_tmax_spread)}°C`.",
            f"- Max Tmin ensemble spread: `{fmt(max_tmin_spread)}°C`.",
            "",
            "## Interpretation",
            "",
            "- Ensemble spread is useful for uncertainty and tail-risk ranking.",
            "- It is not a substitute for historical model calibration or WU settlement verification.",
        ]
    )


def clob_placeholder_rows(crosscheck: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "date": row.get("local_date", ""),
            "market_type": "highest_temperature_london",
            "winning_bucket": row.get("wu_bucket", ""),
            "clob_snapshot_time": "",
            "bucket": "",
            "implied_probability": "",
            "source_status": "missing_clob_snapshot",
            "note": "Settlement/WU closeout row exists locally; CLOB at day start has not been collected.",
        }
        for row in crosscheck
    ]


def render_market_bias_status(crosscheck: Sequence[Dict[str, Any]]) -> str:
    return "\n".join(
        [
            "# London Market Bias Profile",
            "",
            "- Status: `PENDING_CLOB_HISTORY`.",
            f"- WU/closeout-style rows available: `{len(crosscheck)}`.",
            "- Start-of-day CLOB snapshots available locally: `0`.",
            "- Bias cannot be quantified from post-factum winning buckets alone.",
            "",
            "## Required Next Step",
            "",
            "- Store CLOB snapshots near market start and before solar peak for at least 20 closed London markets.",
            "- Only then calculate implied probability vs realized bucket frequency.",
        ]
    )


def render_trading_rules() -> str:
    return "\n".join(
        [
            "# London Trading Rules v1",
            "",
            "Status: `GUARDRAIL_RULES_ONLY`.",
            "",
            "1. Do not trade London automatically while WU full-history and CLOB history are incomplete.",
            "2. Do not use raw METAR/EGLC as final settlement truth; market settlement is WU/EGLC daily history.",
            "3. If WU bucket and METAR bucket differ, downgrade confidence and do not size up.",
            "4. Treat ensemble spread above 1.5°C as a paper-watch signal, not an entry signal by itself.",
            "5. For Tmax, reject any strategy that can lose the already observed daily max after a runtime restart.",
            "6. For Tmin, use the full local-day minimum path, not only an overnight window.",
            "7. Pass every market where no start-of-day CLOB snapshot was captured.",
        ]
    )


def readiness_decision(quality: Dict[str, Any], root: Dict[str, Any], shadow_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    archive_ready = quality.get("metar_status") == "READY"
    settlement_known = root.get("settlement_source") == "Wunderground EGLC daily history"
    has_shadow_ensemble = bool(shadow_rows)
    model_calibrated = False
    clob_ready = False
    if archive_ready and settlement_known:
        level = "support-ready"
    elif archive_ready:
        level = "archive-ready"
    else:
        level = "no-use"
    return {
        "level": level,
        "trading_status": "NOT_TRADING",
        "archive_ready": archive_ready,
        "settlement_known": settlement_known,
        "model_calibrated": model_calibrated,
        "clob_ready": clob_ready,
        "shadow_ensemble_available": has_shadow_ensemble,
        "blocked_by": [
            "WU full-history daily collection incomplete",
            "historical GFS/ECMWF forecast snapshot calibration missing",
            "start-of-day CLOB history missing",
            "runtime reset/floor-loss failure mode must remain guarded",
        ],
        "next_step": "Collect WU/EGLC daily history plus start-of-day CLOB snapshots for closed London Tmax/Tmin markets.",
    }


def render_readiness_assessment(readiness: Dict[str, Any], quality: Dict[str, Any], root: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# London Readiness Assessment",
            "",
            "| Layer | Status | Evidence |",
            "| --- | --- | --- |",
            f"| Archive | `{quality['metar_status']}` | {quality['metar_days']} days, good-day rate {fmt(quality['metar_good_day_rate'], 3)} |",
            f"| Settlement Source | `KNOWN_SUPPORT` | WU/EGLC rules source; local best candidate {root['best_station_candidate']} |",
            "| Model Calibration | `PENDING` | Historical forecast snapshots missing |",
            "| Market Bias | `PENDING` | Start-of-day CLOB snapshots missing |",
            "| Trading Rules | `GUARDRAIL_ONLY` | Rules block automation and sizing |",
            "",
            f"Final readiness level: `{readiness['level']}`.",
            "",
            "## Blockers",
            "",
            *[f"- {item}" for item in readiness["blocked_by"]],
            "",
            "## Next Step",
            "",
            f"- {readiness['next_step']}",
        ]
    )


def render_readiness_passport(readiness: Dict[str, Any], quality: Dict[str, Any], root: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# London EGLC Readiness Passport",
            "",
            "```text",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "LONDON EGLC READINESS PASSPORT",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"Date:         {RUN_DATE}",
            f"Airport:      {STATION} (London City Airport)",
            f"Coordinates:  {LAT:.4f}N, {LON:.4f}E",
            "Settlement:   WU / EGLC daily history",
            "Market:       Highest / Lowest Temperature in London",
            "────────────────────────────────────────",
            f"Archive:      {quality['metar_days']} days, coverage {fmt(quality['metar_good_day_rate'], 3)}",
            f"WU sample:    {quality['wu_sample_days']} days ({quality['wu_full_history_status']})",
            f"Settlement:   KNOWN SOURCE, verification support {root['best_station_candidate']}",
            "Model GFS:    PENDING historical forecast calibration",
            "Model ECMWF:  PENDING historical forecast calibration",
            "Market Bias:  PENDING start-of-day CLOB history",
            f"Status:       {readiness['level'].upper()} / NOT TRADING",
            "────────────────────────────────────────",
            f"Root Cause:   {root['root_cause']} ({root['root_cause_confidence']})",
            "Edge:         not quantified yet; ensemble spread is shadow only",
            f"Next Step:    {readiness['next_step']}",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "```",
        ]
    )


def report_mode(day: Dict[str, Any]) -> str:
    auto = safe_int(day.get("auto_obs")) or 0
    total = safe_int(day.get("observations")) or 0
    if total <= 0:
        return "UNKNOWN"
    if auto == total:
        return "AUTO"
    if auto == 0:
        return "MANUAL_OR_UNKNOWN"
    return "MIXED_AUTO_MANUAL_OR_UNKNOWN"


def root_hint(diff: Optional[float], metar: Dict[str, Any], wu: Dict[str, Any]) -> str:
    if diff is None:
        return "missing_wu_or_metar"
    if abs(diff) < 1.0:
        return "bucket_aligned_or_sub_degree_delta"
    if diff > 0:
        return "wu_warmer_than_raw_metar_check_wu_daily_rounding_finalization_or_missing_peak"
    return "wu_cooler_than_raw_metar_check_floor_rounding_or_outlier_rejection"


def best_station_candidate(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {}
    return max(rows, key=lambda row: safe_float(row.get("match_rate")) or -1)


def sorted_bucket_counts(counts: Counter[str]) -> List[Tuple[str, int]]:
    return sorted(counts.items(), key=lambda item: safe_float(item[0]) if safe_float(item[0]) is not None else 9999)


def long_gap(missing_dates: Sequence[str]) -> bool:
    return max_gap_days(missing_dates) >= 7


def max_gap_days(missing_dates: Sequence[str]) -> int:
    if not missing_dates:
        return 0
    ordered = sorted(date.fromisoformat(day) for day in missing_dates)
    longest = current = 1
    for prev, cur in zip(ordered, ordered[1:]):
        if cur == prev + timedelta(days=1):
            current += 1
        else:
            longest = max(longest, current)
            current = 1
    return max(longest, current)


def date_range(start: date, end: date) -> List[date]:
    return [start + timedelta(days=idx) for idx in range((end - start).days + 1)]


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


def bucket(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return str(int(math.floor(number + 0.5)))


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


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "n/a", "None"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def safe_int(value: Any) -> Optional[int]:
    number = safe_float(value)
    return int(number) if number is not None else None


def fmt(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


def clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def bool_text(value: bool) -> str:
    return "true" if value else "false"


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


def metar_archive_fields() -> List[str]:
    return [
        "timestamp_utc",
        "timestamp_local",
        "temp_c",
        "dewpoint_c",
        "pressure_hpa",
        "wind_speed",
        "wind_dir_deg",
        "clouds",
        "visibility_m",
        "is_auto",
        "is_speci",
        "raw_metar",
        "source",
    ]


def wu_daily_fields() -> List[str]:
    return ["date", "max_temp_c", "max_bucket", "min_temp_c", "avg_temp_c", "status", "finalized", "fetch_status", "source", "note"]


def wu_metar_fields() -> List[str]:
    return [
        "date",
        "metar_max_c",
        "metar_bucket",
        "wu_max_c",
        "wu_bucket",
        "wu_minus_metar_c",
        "abs_diff_ge_1c",
        "metar_report_mode",
        "auto_obs",
        "speci_obs",
        "metar_tmax_time_local",
        "raw_tmax_observation",
        "wu_status",
        "verdict",
        "root_cause_hint",
    ]


def canonical_fields() -> List[str]:
    return [
        "date",
        "station",
        "canonical_max_c",
        "canonical_max_bucket",
        "canonical_source",
        "canonical_confidence",
        "metar_max_c",
        "wu_max_c",
        "metar_min_c",
        "metar_min_bucket",
        "tmax_time_local",
        "tmin_time_local",
        "coverage_ratio",
        "notes",
    ]


def model_verification_fields() -> List[str]:
    return ["date", "forecast_max_gfs", "forecast_max_ecmwf", "actual_settlement_max", "error_gfs", "error_ecmwf", "status"]


def clob_fields() -> List[str]:
    return ["date", "market_type", "winning_bucket", "clob_snapshot_time", "bucket", "implied_probability", "source_status", "note"]


if __name__ == "__main__":
    main()
