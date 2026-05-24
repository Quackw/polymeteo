#!/usr/bin/env python3
from __future__ import annotations

"""Build city-by-city warming-speed research artifacts.

This script is deliberately read-only for trading behavior. It studies archived
METAR/hourly observations and writes analysis reports that help explain when a
city warms quickly, stalls, peaks early, or turns into a next-bucket/NO trap.
"""

import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional


REPO_ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = REPO_ROOT / "reports" / "analysis"
DRY_RUN_FEATURE_LOG = REPO_ROOT / "data" / "dry_run_feature_log.jsonl"
DAILY_CSV = ANALYSIS_DIR / "polymeteo_2_0_warming_speed_daily.csv"
CITY_CSV = ANALYSIS_DIR / "polymeteo_2_0_warming_speed_city_matrix.csv"
OUTPUT_JSON = ANALYSIS_DIR / "polymeteo_2_0_warming_speed_research.json"
OUTPUT_MD = ANALYSIS_DIR / "polymeteo_2_0_warming_speed_research.md"

TRACKED_ICAOS = {
    "UUWW",
    "LLBG",
    "LTFM",
    "EGLC",
    "ZSPD",
    "RJTT",
    "RKSI",
    "RKPK",
    "HKO",
    "KLGA",
    "KLAX",
    "KSEA",
    "KAUS",
    "KDAL",
    "KATL",
    "KHOU",
    "KORD",
    "KMIA",
    "LIMC",
    "ZUUU",
    "EDDM",
    "LFPB",
    "EPWA",
    "EHAM",
    "LEMD",
    "LTAC",
    "EFHK",
    "NZWN",
}

STEM_TO_ICAO = {
    "istanbul": "LTFM",
    "llbg": "LLBG",
    "london": "EGLC",
    "moscow": "UUWW",
    "paris_lfpg": "LFPB",
    "paris_lfpb": "LFPB",
    "hko": "HKO",
    "vhhh": "HKO",
}

CLOUD_SCORE = {
    "SKC": 0.0,
    "CLR": 0.0,
    "CAVOK": 0.0,
    "NSC": 1.0,
    "FEW": 2.0,
    "SCT": 4.0,
    "BKN": 7.0,
    "OVC": 8.0,
}

DAILY_FIELDS = [
    "icao",
    "city",
    "local_date",
    "obs_count",
    "first_temp_c",
    "morning_temp_c",
    "noon_temp_c",
    "daily_max_c",
    "peak_local_time",
    "peak_hour_local",
    "last_temp_c",
    "daily_range_c",
    "max_warm_rate_30m_c_per_h",
    "max_warm_rate_60m_c_per_h",
    "max_warm_rate_120m_c_per_h",
    "morning_slope_c_per_h",
    "longest_stall_min",
    "post_peak_drop_c",
    "avg_wind_kt",
    "dominant_cloud",
    "rain_or_weather_flag",
    "regime",
]

CITY_FIELDS = [
    "icao",
    "city",
    "days",
    "obs_count",
    "recent_days",
    "avg_daily_range_c",
    "avg_max_warm_rate_60m_c_per_h",
    "p75_max_warm_rate_60m_c_per_h",
    "avg_morning_slope_c_per_h",
    "median_peak_hour_local",
    "early_peak_rate",
    "late_peak_rate",
    "stall_day_rate",
    "sea_lock_rate",
    "fast_warm_rate",
    "post_peak_drop_avg_c",
    "dominant_regime",
    "data_quality",
    "operator_lesson",
]


@dataclass(frozen=True)
class Obs:
    icao: str
    city: str
    timestamp_utc: datetime
    timestamp_local_raw: str
    local_date: str
    local_hour: Optional[float]
    temp_c: float
    wind_kt: Optional[float]
    cloud: str
    weather_raw: str


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "M", "NA", "nan", "None"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def median(values: Iterable[float]) -> Optional[float]:
    vals = [v for v in values if v is not None and math.isfinite(v)]
    return round(statistics.median(vals), 3) if vals else None


def mean(values: Iterable[float]) -> Optional[float]:
    vals = [v for v in values if v is not None and math.isfinite(v)]
    return round(sum(vals) / len(vals), 3) if vals else None


def percentile(values: Iterable[float], q: float) -> Optional[float]:
    vals = sorted(v for v in values if v is not None and math.isfinite(v))
    if not vals:
        return None
    if len(vals) == 1:
        return round(vals[0], 3)
    pos = (len(vals) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return round(vals[lo], 3)
    return round(vals[lo] * (hi - pos) + vals[hi] * (pos - lo), 3)


def parse_utc(value: str) -> Optional[datetime]:
    if not value:
        return None
    value = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_local_date_and_hour(raw: str, fallback_utc: datetime) -> tuple[str, Optional[float]]:
    if raw and len(raw) >= 16:
        date_part = raw[:10]
        time_part = raw[11:16]
        try:
            hour, minute = time_part.split(":", 1)
            return date_part, int(hour) + int(minute) / 60.0
        except (ValueError, TypeError):
            pass
    return fallback_utc.date().isoformat(), None


def infer_icao(path: Path, row: dict[str, str]) -> str:
    raw = (row.get("icao") or row.get("station") or "").strip().upper()
    if raw:
        return "HKO" if raw == "VHHH" else raw
    stem = path.name.replace("_hourly_archive.csv", "").lower()
    mapped = STEM_TO_ICAO.get(stem)
    if mapped:
        return mapped
    token = stem.split("_")[0].upper()
    return token


def cloud_label(row: dict[str, str]) -> str:
    for key in ("cloud_cover_category", "cloud_code", "clouds"):
        raw = (row.get(key) or "").strip().upper()
        if raw:
            for token in CLOUD_SCORE:
                if token in raw:
                    return token
            return raw[:12]
    return ""


def wind_kt(row: dict[str, str]) -> Optional[float]:
    kt = safe_float(row.get("wind_speed_kt") or row.get("wind_speed"))
    if kt is not None:
        return kt
    ms = safe_float(row.get("wind_speed_ms"))
    if ms is not None:
        return round(ms * 1.94384, 3)
    return None


def weather_flag(row: dict[str, str]) -> str:
    raw = " ".join(
        str(row.get(key) or "")
        for key in ("weather_codes", "raw_metar", "raw_observation")
    ).upper()
    markers = ["RA", "SH", "TS", "SN", "DZ", "FG", "BR"]
    found = [marker for marker in markers if marker in raw]
    return ",".join(found[:4])


def read_hourly_archives() -> list[Obs]:
    rows: list[Obs] = []
    for path in sorted(ANALYSIS_DIR.glob("*hourly_archive.csv")):
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for raw in reader:
                timestamp_utc = parse_utc(raw.get("timestamp_utc") or "")
                temp = safe_float(raw.get("temp_c") or raw.get("temperature_c"))
                if timestamp_utc is None or temp is None:
                    continue
                icao = infer_icao(path, raw)
                if icao not in TRACKED_ICAOS:
                    continue
                timestamp_local_raw = raw.get("timestamp_local") or ""
                local_date, local_hour = parse_local_date_and_hour(timestamp_local_raw, timestamp_utc)
                city = (raw.get("city") or raw.get("source_name") or icao).strip() or icao
                rows.append(
                    Obs(
                        icao=icao,
                        city=city,
                        timestamp_utc=timestamp_utc,
                        timestamp_local_raw=timestamp_local_raw,
                        local_date=local_date,
                        local_hour=local_hour,
                        temp_c=temp,
                        wind_kt=wind_kt(raw),
                        cloud=cloud_label(raw),
                        weather_raw=weather_flag(raw),
                    )
                )
    return rows


def read_runtime_feature_log() -> list[Obs]:
    """Read recent runtime observations from dry-run feature history.

    Hourly archives are the historical backbone, but the current/previous live
    day often exists first in runtime feature logs. These rows usually do not
    preserve local hour, so they are useful for slopes and max/stall detection
    but not for local peak-hour statistics.
    """

    if not DRY_RUN_FEATURE_LOG.exists():
        return []
    rows: list[Obs] = []
    seen: set[tuple[str, str, str, float]] = set()
    with DRY_RUN_FEATURE_LOG.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(raw, dict):
                continue
            icao = str(raw.get("icao") or "").strip().upper()
            if icao not in TRACKED_ICAOS:
                continue
            timestamp_utc = parse_utc(str(raw.get("timestamp_utc") or raw.get("generated_at_utc") or ""))
            temp = safe_float(raw.get("current_temp_c"))
            local_date = str(raw.get("target_local_date") or raw.get("local_date") or "").strip()
            if timestamp_utc is None or temp is None or not local_date:
                continue
            key = (icao, local_date, timestamp_utc.isoformat(), round(temp, 3))
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                Obs(
                    icao=icao,
                    city=str(raw.get("city") or icao),
                    timestamp_utc=timestamp_utc,
                    timestamp_local_raw="",
                    local_date=local_date,
                    local_hour=None,
                    temp_c=temp,
                    wind_kt=None,
                    cloud="",
                    weather_raw="runtime",
                )
            )
    return rows


def window_rate(obs: list[Obs], minutes: int) -> Optional[float]:
    best: Optional[float] = None
    min_seconds = minutes * 60 * 0.75
    max_seconds = minutes * 60 * 1.35
    for i, left in enumerate(obs):
        for right in obs[i + 1 :]:
            seconds = (right.timestamp_utc - left.timestamp_utc).total_seconds()
            if seconds < min_seconds:
                continue
            if seconds > max_seconds:
                break
            rate = (right.temp_c - left.temp_c) / (seconds / 3600.0)
            if best is None or rate > best:
                best = rate
    return round(best, 3) if best is not None else None


def longest_stall_minutes(obs: list[Obs]) -> int:
    longest = 0
    current = 0
    previous: Optional[Obs] = None
    for item in obs:
        if previous is None:
            previous = item
            continue
        minutes = max(0, int((item.timestamp_utc - previous.timestamp_utc).total_seconds() // 60))
        if abs(item.temp_c - previous.temp_c) <= 0.2:
            current += minutes
        else:
            longest = max(longest, current)
            current = 0
        previous = item
    return max(longest, current)


def temp_near_hour(obs: list[Obs], start: float, end: float) -> Optional[float]:
    candidates = [o.temp_c for o in obs if o.local_hour is not None and start <= o.local_hour <= end]
    return candidates[0] if candidates else None


def slope_between(obs: list[Obs], left_start: float, left_end: float, right_start: float, right_end: float) -> Optional[float]:
    left = [o for o in obs if o.local_hour is not None and left_start <= o.local_hour <= left_end]
    right = [o for o in obs if o.local_hour is not None and right_start <= o.local_hour <= right_end]
    if not left or not right:
        return None
    a = left[0]
    b = right[-1]
    hours = (b.timestamp_utc - a.timestamp_utc).total_seconds() / 3600.0
    if hours <= 0:
        return None
    return round((b.temp_c - a.temp_c) / hours, 3)


def classify_regime(row: dict[str, Any]) -> str:
    max60 = safe_float(row.get("max_warm_rate_60m_c_per_h")) or 0.0
    stall = int(row.get("longest_stall_min") or 0)
    peak_hour = safe_float(row.get("peak_hour_local"))
    avg_wind = safe_float(row.get("avg_wind_kt")) or 0.0
    daily_range = safe_float(row.get("daily_range_c")) or 0.0
    post_drop = safe_float(row.get("post_peak_drop_c")) or 0.0
    rain = bool(row.get("rain_or_weather_flag"))

    if avg_wind >= 12 and daily_range <= 3.0:
        return "sea_wind_lock"
    if max60 >= 3.0:
        return "fast_breakout_warm"
    if stall >= 150 and max60 <= 1.2:
        return "slow_warm_stall"
    if peak_hour is not None and peak_hour < 12.0 and post_drop >= 2.0:
        return "early_peak_cooldown"
    if peak_hour is not None and peak_hour >= 15.0:
        return "late_peak_tail"
    if rain:
        return "weather_cap"
    if stall >= 90:
        return "boundary_stall"
    return "normal_build"


def build_daily_rows(obs_rows: list[Obs]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[Obs]] = defaultdict(list)
    for row in obs_rows:
        grouped[(row.icao, row.local_date)].append(row)

    daily: list[dict[str, Any]] = []
    for (icao, local_date), obs in sorted(grouped.items()):
        obs = sorted(obs, key=lambda item: item.timestamp_utc)
        if len(obs) < 3:
            continue
        temps = [o.temp_c for o in obs]
        peak = max(obs, key=lambda item: item.temp_c)
        peak_hour = peak.local_hour
        wind_values = [o.wind_kt for o in obs if o.wind_kt is not None]
        cloud_counts = Counter(o.cloud for o in obs if o.cloud)
        weather_flags = sorted({flag for o in obs for flag in o.weather_raw.split(",") if flag})
        row: dict[str, Any] = {
            "icao": icao,
            "city": next((o.city for o in obs if o.city), icao),
            "local_date": local_date,
            "obs_count": len(obs),
            "first_temp_c": round(obs[0].temp_c, 2),
            "morning_temp_c": temp_near_hour(obs, 6.0, 9.5),
            "noon_temp_c": temp_near_hour(obs, 11.5, 13.5),
            "daily_max_c": round(peak.temp_c, 2),
            "peak_local_time": peak.timestamp_local_raw,
            "peak_hour_local": round(peak_hour, 3) if peak_hour is not None else None,
            "last_temp_c": round(obs[-1].temp_c, 2),
            "daily_range_c": round(max(temps) - min(temps), 2),
            "max_warm_rate_30m_c_per_h": window_rate(obs, 30),
            "max_warm_rate_60m_c_per_h": window_rate(obs, 60),
            "max_warm_rate_120m_c_per_h": window_rate(obs, 120),
            "morning_slope_c_per_h": slope_between(obs, 6.0, 9.5, 11.5, 13.5),
            "longest_stall_min": longest_stall_minutes(obs),
            "post_peak_drop_c": round(peak.temp_c - obs[-1].temp_c, 2),
            "avg_wind_kt": mean(wind_values),
            "dominant_cloud": cloud_counts.most_common(1)[0][0] if cloud_counts else "",
            "rain_or_weather_flag": ",".join(weather_flags[:4]),
        }
        row["regime"] = classify_regime(row)
        daily.append(row)
    return daily


def quality_label(days: int, obs_count: int) -> str:
    if days >= 700 and obs_count >= 10000:
        return "deep"
    if days >= 250 and obs_count >= 3000:
        return "good"
    if days >= 30 and obs_count >= 300:
        return "thin_but_usable"
    return "thin"


def operator_lesson(row: dict[str, Any]) -> str:
    regime = row["dominant_regime"]
    if regime == "fast_breakout_warm":
        return "искать YES LR только когда рынок ещё не переоценил следующий бакет"
    if regime == "sea_wind_lock":
        return "морской/ветровой замок: не гнаться за верхом без физического принта"
    if regime == "slow_warm_stall":
        return "медленный прогрев и застой: верхний сосед чаще NO/avoid"
    if regime == "early_peak_cooldown":
        return "после раннего пика верхний бакет быстро становится ловушкой"
    if regime == "late_peak_tail":
        return "пик поздний: рынок может рано списать следующий бакет"
    if regime == "weather_cap":
        return "осадки/погода режут прогрев: нужен источник-свидетель"
    return "нормальный build: торговать только при явном market lag"


def build_city_rows(daily: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in daily:
        grouped[str(row["icao"])].append(row)

    rows: list[dict[str, Any]] = []
    for icao, items in sorted(grouped.items()):
        items = sorted(items, key=lambda row: str(row["local_date"]))
        regimes = Counter(str(row["regime"]) for row in items)
        days = len(items)
        recent_days = sum(1 for row in items if str(row["local_date"]) >= "2026-05-01")
        peak_hours = [safe_float(row.get("peak_hour_local")) for row in items]
        row = {
            "icao": icao,
            "city": next((str(row.get("city")) for row in items if row.get("city")), icao),
            "days": days,
            "obs_count": sum(int(row.get("obs_count") or 0) for row in items),
            "recent_days": recent_days,
            "avg_daily_range_c": mean(safe_float(row.get("daily_range_c")) for row in items),
            "avg_max_warm_rate_60m_c_per_h": mean(safe_float(row.get("max_warm_rate_60m_c_per_h")) for row in items),
            "p75_max_warm_rate_60m_c_per_h": percentile((safe_float(row.get("max_warm_rate_60m_c_per_h")) for row in items), 0.75),
            "avg_morning_slope_c_per_h": mean(safe_float(row.get("morning_slope_c_per_h")) for row in items),
            "median_peak_hour_local": median(v for v in peak_hours if v is not None),
            "early_peak_rate": round(sum(1 for v in peak_hours if v is not None and v < 12.0) / days, 3),
            "late_peak_rate": round(sum(1 for v in peak_hours if v is not None and v >= 15.0) / days, 3),
            "stall_day_rate": round(sum(1 for row in items if int(row.get("longest_stall_min") or 0) >= 120) / days, 3),
            "sea_lock_rate": round(sum(1 for row in items if row.get("regime") == "sea_wind_lock") / days, 3),
            "fast_warm_rate": round(sum(1 for row in items if row.get("regime") == "fast_breakout_warm") / days, 3),
            "post_peak_drop_avg_c": mean(safe_float(row.get("post_peak_drop_c")) for row in items),
            "dominant_regime": regimes.most_common(1)[0][0] if regimes else "unknown",
        }
        row["data_quality"] = quality_label(int(row["days"]), int(row["obs_count"]))
        row["operator_lesson"] = operator_lesson(row)
        rows.append(row)
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: "" if row.get(field) is None else row.get(field) for field in fields})


def render_markdown(city_rows: list[dict[str, Any]], daily_rows: list[dict[str, Any]], generated_at: str) -> str:
    recent_focus = [row for row in daily_rows if str(row["local_date"]) >= "2026-05-14"]
    fast_recent = sorted(
        recent_focus,
        key=lambda row: safe_float(row.get("max_warm_rate_60m_c_per_h")) or -999,
        reverse=True,
    )[:12]
    stall_recent = sorted(
        recent_focus,
        key=lambda row: int(row.get("longest_stall_min") or 0),
        reverse=True,
    )[:12]

    lines = [
        "# Polymeteo 2.0 Warming-Speed Research",
        "",
        f"Generated: `{generated_at}`",
        "",
        "Цель: понять, где город реально ускоряется к следующему бакету, где застревает, где пик уже прошёл, и где рынок может опоздать.",
        "",
        "## City Matrix",
        "",
        "| ICAO | Город | Дней | Качество | Avg max 60m °C/h | P75 60m | Peak hour | Fast | Stall | Sea lock | Урок |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in sorted(city_rows, key=lambda item: (str(item["data_quality"]), str(item["icao"]))):
        lines.append(
            "| {icao} | {city} | {days} | {quality} | {avg60} | {p7560} | {peak} | {fast} | {stall} | {sea} | {lesson} |".format(
                icao=row["icao"],
                city=str(row["city"]).replace("|", "/"),
                days=row["days"],
                quality=row["data_quality"],
                avg60=row["avg_max_warm_rate_60m_c_per_h"],
                p7560=row["p75_max_warm_rate_60m_c_per_h"],
                peak=row["median_peak_hour_local"],
                fast=row["fast_warm_rate"],
                stall=row["stall_day_rate"],
                sea=row["sea_lock_rate"],
                lesson=str(row["operator_lesson"]).replace("|", "/"),
            )
        )

    lines.extend(["", "## Recent Fast Warmups / YES LR Watch", "", "| Date | ICAO | City | Max 60m °C/h | Peak | Regime |", "|---|---|---|---:|---:|---|"])
    for row in fast_recent:
        lines.append(
            f"| {row['local_date']} | {row['icao']} | {str(row['city']).replace('|','/')} | {row['max_warm_rate_60m_c_per_h']} | {row['daily_max_c']} | {row['regime']} |"
        )

    lines.extend(["", "## Recent Stalls / NO Upper-Neighbor Watch", "", "| Date | ICAO | City | Stall min | Peak | Regime |", "|---|---|---|---:|---:|---|"])
    for row in stall_recent:
        lines.append(
            f"| {row['local_date']} | {row['icao']} | {str(row['city']).replace('|','/')} | {row['longest_stall_min']} | {row['daily_max_c']} | {row['regime']} |"
        )

    lines.extend(
        [
            "",
            "## Practical Rules Captured",
            "",
            "- Быстрый прогрев утром + ещё есть время + следующий градус физически близко = YES LR watch.",
            "- Медленный прогрев до обеда + 2-3 наблюдения без роста = верхний сосед опасен, смотреть NO/avoid.",
            "- После пика и охлаждения верхний сосед не покупать без нового официального принта.",
            "- Морской/ветровой город не брать по модели выше факта: ждать физический переход бакета.",
            "- Market lag важен только после погодного факта/темпа; цена рынка не должна попадать в погодное ядро.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    generated_at = now_utc()
    archive_rows = read_hourly_archives()
    runtime_rows = read_runtime_feature_log()
    obs_rows = archive_rows + runtime_rows
    daily_rows = build_daily_rows(obs_rows)
    city_rows = build_city_rows(daily_rows)

    write_csv(DAILY_CSV, daily_rows, DAILY_FIELDS)
    write_csv(CITY_CSV, city_rows, CITY_FIELDS)
    OUTPUT_JSON.write_text(
        json.dumps(
            {
                "generated_at_utc": generated_at,
                "hourly_observations": len(obs_rows),
                "archive_observations": len(archive_rows),
                "runtime_observations": len(runtime_rows),
                "daily_rows": len(daily_rows),
                "city_rows": len(city_rows),
                "city_matrix": city_rows,
                "recent_daily_rows": [row for row in daily_rows if str(row["local_date"]) >= "2026-05-14"],
                "outputs": {
                    "daily_csv": str(DAILY_CSV),
                    "city_csv": str(CITY_CSV),
                    "markdown": str(OUTPUT_MD),
                },
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    OUTPUT_MD.write_text(render_markdown(city_rows, daily_rows, generated_at), encoding="utf-8")
    print(
        "warming_speed "
        f"observations={len(obs_rows)} archive={len(archive_rows)} runtime={len(runtime_rows)} "
        f"daily={len(daily_rows)} cities={len(city_rows)} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
