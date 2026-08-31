#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

WORK_DIR = Path(__file__).resolve().parent
if str(WORK_DIR) not in sys.path:
    sys.path.insert(0, str(WORK_DIR))

from weather_market_bucket import resolution_bucket
from temperature_units import canonical_temperature
from typing import Any
from zoneinfo import ZoneInfo


def configure_csv_field_limit() -> int:
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return limit
        except OverflowError:
            limit //= 10


CSV_FIELD_LIMIT = configure_csv_field_limit()


ROOT = Path(__file__).resolve().parents[1]
PM_CANDIDATES = [
    Path("/Users/mac/Projects/polymeteo"),
    Path("/opt/polymeteo_executor"),
    ROOT.parent / "polymeteo",
]
PM = next((path for path in PM_CANDIDATES if path.exists()), PM_CANDIDATES[0])
OUT = ROOT / "outputs"
RUN_DATE = os.environ.get("WEATHER_RUN_DATE") or datetime.now().astimezone().date().isoformat()

QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
PULT_MD = OUT / f"weather_live_preprint_pult_{RUN_DATE}.md"
PULT_JSON = OUT / f"weather_live_preprint_pult_{RUN_DATE}.json"
JOURNAL_CSV = OUT / "weather_live_preprint_paper_journal.csv"
WU_WATCH_CSV = OUT / f"weather_peak_shift_wu_watch_{RUN_DATE}.csv"

STATION_TIMEZONES = {
    "CYYZ": "America/Toronto",
    "EDDM": "Europe/Berlin",
    "EFHK": "Europe/Helsinki",
    "EGLC": "Europe/London",
    "EHAM": "Europe/Amsterdam",
    "EPWA": "Europe/Warsaw",
    "FACT": "Africa/Johannesburg",
    "HKO": "Asia/Hong_Kong",
    "KATL": "America/New_York",
    "KAUS": "America/Chicago",
    "KBKF": "America/Denver",
    "KDAL": "America/Chicago",
    "KHOU": "America/Chicago",
    "KLAX": "America/Los_Angeles",
    "KLGA": "America/New_York",
    "KMIA": "America/New_York",
    "KORD": "America/Chicago",
    "KSEA": "America/Los_Angeles",
    "KSFO": "America/Los_Angeles",
    "LEMD": "Europe/Madrid",
    "LFPB": "Europe/Paris",
    "LIMC": "Europe/Rome",
    "LLBG": "Asia/Jerusalem",
    "LTAC": "Europe/Istanbul",
    "LTFM": "Europe/Istanbul",
    "MMMX": "America/Mexico_City",
    "NZWN": "Pacific/Auckland",
    "OEJN": "Asia/Riyadh",
    "OPKC": "Asia/Karachi",
    "RCSS": "Asia/Taipei",
    "RJTT": "Asia/Tokyo",
    "RKPK": "Asia/Seoul",
    "RKSI": "Asia/Seoul",
    "RPLL": "Asia/Manila",
    "SAEZ": "America/Argentina/Buenos_Aires",
    "SBGR": "America/Sao_Paulo",
    "UUWW": "Europe/Moscow",
    "VILK": "Asia/Kolkata",
    "WMKK": "Asia/Kuala_Lumpur",
    "WSSS": "Asia/Singapore",
    "ZBAA": "Asia/Shanghai",
    "ZGSZ": "Asia/Shanghai",
    "ZHHH": "Asia/Shanghai",
    "ZSPD": "Asia/Shanghai",
    "ZSQD": "Asia/Shanghai",
    "ZUCK": "Asia/Shanghai",
    "ZUUU": "Asia/Shanghai",
}


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_dt().isoformat()


def latest_file(pattern: str) -> Path | None:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def read_csv(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.exists():
        return []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def station_date_index(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in rows
        if row.get("station") and row.get("date")
    }


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_minutes(value: Any, *, now: datetime) -> float | None:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return round((now - parsed).total_seconds() / 60.0, 1)


def local_market_timing(station: str, market_date: str, *, now: datetime) -> dict[str, str]:
    tz_name = STATION_TIMEZONES.get(station, "UTC")
    try:
        tz = ZoneInfo(tz_name)
        target_date = datetime.fromisoformat(market_date).date()
    except (ValueError, TypeError):
        return {
            "market_timing_status": "unknown_timing",
            "market_timezone": tz_name,
            "market_local_time": "",
            "minutes_to_local_day_end": "",
        }

    local_now = now.astimezone(tz)
    local_day = local_now.date()
    next_midnight = datetime.combine(local_day + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    minutes_to_end = round((next_midnight - local_now).total_seconds() / 60.0, 1)

    if local_day < target_date:
        status = "before_market_day"
    elif local_day > target_date:
        status = "after_market_end"
    elif minutes_to_end <= 240:
        status = "near_market_end"
    else:
        status = "open_window"

    return {
        "market_timing_status": status,
        "market_timezone": tz_name,
        "market_local_time": local_now.isoformat(timespec="minutes"),
        "minutes_to_local_day_end": price_text(minutes_to_end),
    }


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing", "missing_for_current_day", "official_wu_historical"):
        return None
    try:
        parsed = float(str(value))
    except (TypeError, ValueError):
        return None
    return parsed


def price_text(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def cents_text(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number * 100:.2f}".rstrip("0").rstrip(".") + "c"


def c_to_market(value_c: Any, unit: str) -> float | None:
    number = fnum(value_c)
    if number is None:
        return None
    if unit.upper() == "F":
        return number * 9 / 5 + 32
    return number


def exact_bucket(label: Any) -> int | None:
    text = str(label or "")
    lower = text.lower()
    if "≤" in text or "≥" in text or "below" in lower or "higher" in lower:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    return int(round(float(match.group(0))))


def quote_groups() -> dict[tuple[str, str], list[dict[str, Any]]]:
    payload = read_json(QUOTE_CACHE)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in payload.get("rows", []):
        if not isinstance(row, dict):
            continue
        station = str(row.get("icao") or "")
        local_date = str(row.get("local_date") or "")
        if station and local_date:
            groups[(station, local_date)].append(row)
    return groups


def quote_map(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for row in rows:
        bucket = exact_bucket(row.get("bucket_label") or row.get("bucket_c"))
        if bucket is None:
            continue
        current = out.setdefault(
            bucket,
            {
                "bucket": bucket,
                "yes_price": None,
                "no_price": None,
                "market_unit": row.get("market_unit", "C"),
                "timestamp_utc": row.get("timestamp_utc", ""),
                "event_url": row.get("event_url", ""),
            },
        )
        yes = fnum(row.get("yes_price"))
        no = fnum(row.get("no_price"))
        if yes is not None:
            current["yes_price"] = yes
        if no is not None:
            current["no_price"] = no
        current["timestamp_utc"] = row.get("timestamp_utc") or current.get("timestamp_utc", "")
        current["event_url"] = row.get("event_url") or current.get("event_url", "")
    return out


def market_unit(rows: list[dict[str, Any]]) -> str:
    for row in rows:
        unit = str(row.get("market_unit") or "").upper()
        if unit in {"C", "F"}:
            return unit
    return "C"


def market_receiver(quotes: dict[int, dict[str, Any]]) -> tuple[int | None, float | None]:
    best_bucket: int | None = None
    best_yes: float | None = None
    for bucket, row in quotes.items():
        yes = fnum(row.get("yes_price"))
        if yes is None:
            continue
        if best_yes is None or yes > best_yes:
            best_bucket = bucket
            best_yes = yes
    return best_bucket, best_yes


def audit_index(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in rows
        if row.get("station") and row.get("date")
    }


def weather_blockers(audit: dict[str, str]) -> list[str]:
    blockers: list[str] = []
    phenomena = str(audit.get("phenomena", "")).upper()
    cloud = str(audit.get("cloud_cover", "")).upper()
    wind = fnum(audit.get("wind_kt"))
    dew = fnum(audit.get("dewpoint_c"))
    observed = fnum(audit.get("observed_max_c"))
    if any(code in phenomena for code in ("TS", "RA", "SHRA", "SN", "BR", "FG")):
        blockers.append("погодные явления")
    if cloud == "OVC":
        blockers.append("сплошная облачность")
    if wind is not None and wind >= 18:
        blockers.append("сильный ветер")
    if dew is not None and observed is not None and abs(observed - dew) <= 3:
        blockers.append("температура близко к точке росы")
    return blockers


def classify(row: dict[str, Any]) -> tuple[str, str, str, str]:
    timing = str(row.get("market_timing_status", ""))
    trust = str(row.get("trust_tier", ""))
    official = str(row.get("official_source_status", ""))
    freshness = str(row.get("observed_freshness_corrected", ""))
    audit_status = str(row.get("audit_status", ""))
    alignment = str(row.get("weather_alignment", ""))
    source_lag_status = str(row.get("source_lag_override_status", ""))
    source_lag_bucket = str(row.get("source_lag_official_bucket", ""))
    core = str(row.get("weather_core_direction", ""))
    blockers = [item for item in str(row.get("weather_blockers", "")).split("; ") if item]
    quote_age = fnum(row.get("quote_age_minutes"))
    passport_age = fnum(row.get("passport_age_minutes"))
    observed_age = fnum(row.get("observed_age_minutes_corrected"))
    distance = fnum(row.get("distance_to_next_bucket"))
    forecast_gap = fnum(row.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market"))
    next_yes = fnum(row.get("next_yes_price"))
    current_no = fnum(row.get("current_no_price"))
    pair_cost = fnum(row.get("paired_cost"))
    market_bucket = row.get("market_receiver_bucket")
    next_bucket = row.get("next_bucket")

    if timing != "open_window":
        return ("closed_or_not_live", "ignore", "рынок сейчас не live", "none")
    if passport_age is not None and passport_age > 45:
        return ("blocked_stale_weather_pult", "repair", "погодный паспорт старый, нужен свежий цикл", "none")
    if quote_age is not None and quote_age > 15:
        return ("blocked_stale_price", "repair", "цена старая, нужен свежий рынок", "none")
    if trust == "T4_QUARANTINE":
        return ("blocked_quarantine", "repair", "город в карантине", "none")
    if official != "confirmed":
        return ("blocked_source", "repair", "нет свежего официального факта", "none")
    weather_alignment_conflict = alignment == "conflict"
    source_review = audit_status == "red" or weather_alignment_conflict
    source_lag_explained = source_lag_status == "source_lag_override" or bool(source_lag_bucket)
    if freshness not in {"fresh", "source_lag_override"}:
        if source_review or source_lag_explained:
            return (
                "source_review_stale_fact",
                "source-review",
                "не стоп: источник спорит или отстаёт; нужна быстрая сверка WU/live/forecast",
                "none",
            )
        return ("blocked_source", "repair", "нет свежего официального факта", "none")

    dirty_next_scout = (
        next_yes is not None
        and next_yes <= 0.45
        and observed_age is not None
        and observed_age <= 15
        and (quote_age is None or quote_age <= 3)
        and (distance is None or distance <= 1.15)
        and (remaining is None or remaining < 1.8)
        and (
            core in {"heating_active", "stalling_watch", "stalling_avoid_upper", "peak_locked"}
            or (forecast_gap is not None and forecast_gap >= 0.15)
            or source_lag_explained
        )
    )
    if audit_status == "red" or weather_alignment_conflict:
        if dirty_next_scout:
            return (
                "preprint_dirty_next_scout",
                "paper/watch",
                "до печати: следующий bucket становится вероятным, но погода грязная; держать быстро, не READY",
                "YES next",
            )
        if source_lag_explained:
            return (
                "source_lag_opportunity",
                "source-review",
                "официальный источник объясняет спор; проверить задержку и цену",
                "none",
            )
        if weather_alignment_conflict:
            return (
                "source_review_weather_alignment",
                "source-review",
                "прогноз и факт расходятся; это не source_conflict, нужна сверка WU/live/forecast",
                "none",
            )
        if audit_status == "red":
            return (
                "source_review_quality",
                "source-review",
                "источники не спорят, но качество/повторы/граница дня требуют сверки",
                "none",
            )
    if observed_age is None or observed_age > 10:
        return (
            "blocked_entry_fact_age",
            "watch",
            "для входа факт должен быть свежее 10 минут",
            "none",
        )
    if len(blockers) >= 2:
        return ("blocked_conditions", "watch", "условия мешают чистому прогреву: " + ", ".join(blockers), "none")
    if next_yes is None:
        return ("blocked_no_next_price", "watch", "нет цены следующего bucket", "none")
    if remaining is not None and remaining >= 1.8:
        return ("skip_jump_risk", "watch", "прогрев может перескочить выше ближайшего bucket", "none")
    if core not in {"heating_active", "stalling_watch", "stalling_avoid_upper"}:
        return ("no_preprint_core", "watch", "ядро дня не даёт вход до печати", "none")
    if forecast_gap is None or forecast_gap < 0.45:
        return ("no_forecast_push", "watch", "прогноз не давит на следующий bucket", "none")
    if distance is not None and distance > 1.15:
        return ("too_far_from_print", "watch", "до следующего bucket ещё далеко", "none")
    if str(market_bucket) == str(next_bucket) and next_yes >= 0.75:
        return ("market_already_caught_up", "watch", "рынок уже догнал следующий bucket", "none")

    if pair_cost is not None and current_no is not None:
        if next_yes <= 0.20 and current_no <= 0.20 and pair_cost <= 0.35:
            return ("preprint_pair_strong", "paper", "до печати дешёвые YES next и NO current", "YES next + NO current")
        if next_yes <= 0.45 and current_no <= 0.45 and pair_cost <= 0.80:
            return ("preprint_pair_watch", "paper/watch", "пара видна, но цена уже средняя", "YES next + NO current")
    if next_yes <= 0.20:
        return ("preprint_yes_strong", "paper", "до печати следующий YES дешёвый", "YES next")
    if next_yes <= 0.45:
        return ("preprint_yes_watch", "paper/watch", "до печати следующий YES ещё не закрыт рынком", "YES next")
    return ("price_too_late", "watch", "погода давит, но цена уже не ранняя", "none")


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    now = now_dt()
    city_path = latest_file("weather_city_passports_*.csv")
    audit_path = latest_file("weather_all_cities_conditions_audit_*.csv")
    city_rows = read_csv(city_path)
    audits = audit_index(read_csv(audit_path))
    quotes_by_key = quote_groups()
    wu_watch = station_date_index(read_csv(WU_WATCH_CSV))

    rows: list[dict[str, Any]] = []
    for city in city_rows:
        key = (city.get("station", ""), city.get("date", ""))
        quote_rows = quotes_by_key.get(key, [])
        quotes = quote_map(quote_rows)
        unit = market_unit(quote_rows)
        audit = audits.get(key, {})
        timing = local_market_timing(city.get("station", ""), city.get("date", ""), now=now)
        observed_market = c_to_market(city.get("observed_max_c"), unit)
        forecast_market = c_to_market(city.get("forecast_c"), unit)
        current_bucket = resolution_bucket(
            observed_market,
            station=city.get("station", ""),
            resolution_rule=city.get("official_resolution_rule", ""),
        )
        next_bucket = current_bucket + 1 if current_bucket is not None else None
        next_quote = quotes.get(next_bucket, {}) if next_bucket is not None else {}
        current_quote = quotes.get(current_bucket, {}) if current_bucket is not None else {}
        receiver_bucket, receiver_yes = market_receiver(quotes)

        quote_time = next_quote.get("timestamp_utc") or current_quote.get("timestamp_utc") or ""
        quote_age = age_minutes(quote_time, now=now)
        passport_age = age_minutes(city.get("generated_at_utc"), now=now)
        base_age = fnum(city.get("observed_age_minutes"))
        corrected_age = None
        if base_age is not None:
            corrected_age = base_age + (passport_age or 0)
        corrected_freshness = city.get("observed_freshness", "")
        if corrected_age is not None and corrected_age > 35:
            corrected_freshness = "stale"
        wu_row = wu_watch.get(key, {})
        wu_fallback_ok = (
            corrected_freshness not in {"fresh", "source_lag_override"}
            and wu_row.get("official_date_match") == "yes"
            and wu_row.get("wu_status") == "OK"
            and wu_row.get("wu_bucket") not in {"", None}
            and wu_row.get("wu_watch_status") in {
                "official_aligned",
                "official_shift_early_gap",
                "official_shift_watch",
                "official_shift_missed_locked",
                "official_shift_no_price_pair",
            }
        )
        if wu_fallback_ok:
            corrected_freshness = "source_lag_override"
            corrected_age = 0
        wu_official_typed = canonical_temperature(
            wu_row.get("wu_max", ""),
            station=city.get("station", ""),
            source_unit=wu_row.get("wu_unit") or unit,
            market_unit=unit,
        ) if wu_fallback_ok else {}

        remaining_c = fnum(city.get("remaining_gain_c"))
        remaining_market = remaining_c * 9 / 5 if remaining_c is not None and unit == "F" else remaining_c
        distance = None
        if observed_market is not None and next_bucket is not None:
            distance = round(next_bucket - observed_market, 3)
        forecast_gap = None
        if forecast_market is not None and current_bucket is not None:
            forecast_gap = round(forecast_market - current_bucket, 3)
        next_yes = fnum(next_quote.get("yes_price"))
        current_no = fnum(current_quote.get("no_price"))
        pair_cost = next_yes + current_no if next_yes is not None and current_no is not None else None
        blockers = weather_blockers(audit)

        row: dict[str, Any] = {
            "schema_version": "1",
            "generated_at_utc": now.isoformat(),
            "station": city.get("station", ""),
            "city": city.get("city", ""),
            "date": city.get("date", ""),
            "trust_tier": city.get("trust_tier", ""),
            "permission": city.get("permission", ""),
            "audit_status": audit.get("audit_status", city.get("audit_status", "")),
            "market_timing_status": timing.get("market_timing_status", ""),
            "market_timezone": timing.get("market_timezone", ""),
            "market_local_time": timing.get("market_local_time", ""),
            "minutes_to_local_day_end": timing.get("minutes_to_local_day_end", ""),
            "official_source_status": city.get("official_source_status", ""),
            "observed_freshness_raw": city.get("observed_freshness", ""),
            "observed_freshness_corrected": corrected_freshness,
            "observed_age_minutes_raw": city.get("observed_age_minutes", ""),
            "observed_age_minutes_corrected": price_text(corrected_age),
            "passport_age_minutes": price_text(passport_age),
            "quote_age_minutes": price_text(quote_age),
            "weather_alignment": city.get("weather_alignment", ""),
            "weather_core_direction": city.get("weather_core_direction", ""),
            "weather_blockers": "; ".join(blockers),
            "source_lag_override_status": "wu_official_fallback" if wu_fallback_ok else city.get("source_lag_override_status", ""),
            "source_lag_official_max_c": wu_official_typed.get("value_c", "") if wu_fallback_ok else city.get("source_lag_official_max_c", ""),
            "source_lag_official_bucket": wu_row.get("wu_bucket", "") if wu_fallback_ok else city.get("source_lag_official_bucket", ""),
            "remaining_gain_c": city.get("remaining_gain_c", ""),
            "remaining_gain_market": price_text(remaining_market),
            "market_unit": unit,
            "observed_max_c": city.get("observed_max_c", ""),
            "forecast_c": city.get("forecast_c", ""),
            "observed_market": price_text(observed_market),
            "forecast_market": price_text(forecast_market),
            "current_bucket": current_bucket if current_bucket is not None else "",
            "next_bucket": next_bucket if next_bucket is not None else "",
            "distance_to_next_bucket": price_text(distance),
            "forecast_above_current": price_text(forecast_gap),
            "market_receiver_bucket": receiver_bucket if receiver_bucket is not None else "",
            "market_receiver_yes": price_text(receiver_yes),
            "next_yes_price": price_text(next_yes),
            "next_no_price": price_text(next_quote.get("no_price")),
            "current_yes_price": price_text(current_quote.get("yes_price")),
            "current_no_price": price_text(current_no),
            "paired_cost": price_text(pair_cost),
            "quote_timestamp_utc": quote_time,
            "event_url": next_quote.get("event_url") or current_quote.get("event_url") or city.get("official_source_url", ""),
            "input_city_file": str(city_path or ""),
            "input_audit_file": str(audit_path or ""),
        }
        status, action, reason, pair_type = classify(row)
        row["preprint_status"] = status
        row["action"] = action
        row["reason"] = reason
        row["pair_type"] = pair_type
        rows.append(row)

    priority = {
        "preprint_pair_strong": 0,
        "preprint_yes_strong": 1,
        "preprint_pair_watch": 2,
        "preprint_yes_watch": 3,
        "preprint_dirty_next_scout": 4,
        "source_lag_opportunity": 4,
        "source_review_weather_alignment": 5,
        "source_review_quality": 6,
        "source_review_stale_fact": 7,
        "blocked_entry_fact_age": 8,
        "skip_jump_risk": 7,
        "price_too_late": 8,
        "too_far_from_print": 9,
        "no_forecast_push": 10,
        "no_preprint_core": 11,
    }
    rows.sort(key=lambda row: (priority.get(str(row.get("preprint_status")), 99), str(row.get("date", "")), str(row.get("city", ""))))
    meta = {
        "generated_at_utc": now.isoformat(),
        "city_file": str(city_path or ""),
        "audit_file": str(audit_path or ""),
        "quote_cache": str(QUOTE_CACHE),
        "quote_cache_mtime_utc": datetime.fromtimestamp(QUOTE_CACHE.stat().st_mtime, timezone.utc).isoformat()
        if QUOTE_CACHE.exists()
        else "",
    }
    return rows, meta


FIELDS = [
    "schema_version",
    "generated_at_utc",
    "station",
    "city",
    "date",
    "trust_tier",
    "permission",
    "audit_status",
    "market_timing_status",
    "market_timezone",
    "market_local_time",
    "minutes_to_local_day_end",
    "official_source_status",
    "observed_freshness_raw",
    "observed_freshness_corrected",
    "observed_age_minutes_raw",
    "observed_age_minutes_corrected",
    "passport_age_minutes",
    "quote_age_minutes",
    "weather_alignment",
    "weather_core_direction",
    "weather_blockers",
    "source_lag_override_status",
    "source_lag_official_max_c",
    "source_lag_official_bucket",
    "remaining_gain_c",
    "remaining_gain_market",
    "market_unit",
    "observed_max_c",
    "forecast_c",
    "observed_market",
    "forecast_market",
    "current_bucket",
    "next_bucket",
    "distance_to_next_bucket",
    "forecast_above_current",
    "market_receiver_bucket",
    "market_receiver_yes",
    "next_yes_price",
    "next_no_price",
    "current_yes_price",
    "current_no_price",
    "paired_cost",
    "preprint_status",
    "action",
    "reason",
    "pair_type",
    "quote_timestamp_utc",
    "event_url",
    "input_city_file",
    "input_audit_file",
]


def write_md(rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    counts = Counter(str(row.get("preprint_status", "")) for row in rows)
    paper = [row for row in rows if str(row.get("preprint_status", "")).startswith("preprint_")]
    watch = [
        row
        for row in rows
        if row.get("preprint_status")
        in {"skip_jump_risk", "price_too_late", "too_far_from_print", "no_forecast_push", "no_preprint_core"}
    ]
    source_review_rows = [
        row for row in rows if str(row.get("preprint_status", "")).startswith("source_")
    ]
    blocked = [
        row
        for row in rows
        if str(row.get("preprint_status", "")).startswith("blocked_")
        or row.get("preprint_status") in {"blocked_conditions"}
    ]
    lines = [
        f"# Live Pre-Print Pult - {RUN_DATE}",
        "",
        "Смысл: ловить вход до WU-печати. Реальных сделок нет, только paper/watch.",
        "",
        f"- generated UTC: `{meta.get('generated_at_utc')}`",
        f"- рынков в пульте: `{len(rows)}`",
        f"- paper/watch сигналов: `{len(paper)}`",
        f"- input weather: `{Path(str(meta.get('city_file') or '')).name}`",
        f"- quote cache UTC: `{meta.get('quote_cache_mtime_utc')}`",
        "",
        "## Статусы",
        "",
    ]
    for status, count in counts.most_common():
        lines.append(f"- `{status}`: `{count}`")

    lines.extend(["", "## Можно Paper Смотреть", ""])
    if not paper:
        lines.append("Сейчас чистого pre-print paper-сигнала нет.")
    else:
        lines.append("| Город | Статус | Сейчас | Следующий | YES next | NO current | Пара | Погода | Почему |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---|---|")
        for row in paper[:20]:
            weather = f"{row.get('weather_core_direction', '')}, age {row.get('observed_age_minutes_corrected', '')}m"
            lines.append(
                "| {city} | {status} | {current} | {next} | {yes} | {no} | {pair} | {weather} | {reason} |".format(
                    city=row.get("city", ""),
                    status=row.get("preprint_status", ""),
                    current=row.get("current_bucket", ""),
                    next=row.get("next_bucket", ""),
                    yes=cents_text(row.get("next_yes_price", "")),
                    no=cents_text(row.get("current_no_price", "")),
                    pair=cents_text(row.get("paired_cost", "")),
                    weather=weather,
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(["", "## Рядом, Но Не Вход", ""])
    if not watch:
        lines.append("Нет важных watch-сигналов рядом с входом.")
    else:
        lines.append("| Город | Статус | Сейчас | Следующий | YES next | Причина |")
        lines.append("|---|---|---:|---:|---:|---|")
        for row in watch[:20]:
            lines.append(
                "| {city} | {status} | {current} | {next} | {yes} | {reason} |".format(
                    city=row.get("city", ""),
                    status=row.get("preprint_status", ""),
                    current=row.get("current_bucket", ""),
                    next=row.get("next_bucket", ""),
                    yes=cents_text(row.get("next_yes_price", "")),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(["", "## Source Review", ""])
    if not source_review_rows:
        lines.append("Сейчас source-review кейсов нет.")
    else:
        lines.append("| Город | Статус | Сейчас | Следующий | YES next | Причина |")
        lines.append("|---|---|---:|---:|---:|---|")
        for row in source_review_rows[:20]:
            lines.append(
                "| {city} | {status} | {current} | {next} | {yes} | {reason} |".format(
                    city=row.get("city", ""),
                    status=row.get("preprint_status", ""),
                    current=row.get("current_bucket", ""),
                    next=row.get("next_bucket", ""),
                    yes=cents_text(row.get("next_yes_price", "")),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(["", "## Что Блокирует", ""])
    if not blocked:
        lines.append("Критичных блокировок нет.")
    else:
        lines.append("| Город | Статус | Возраст погоды | Возраст цены | Причина |")
        lines.append("|---|---|---:|---:|---|")
        for row in blocked[:20]:
            lines.append(
                "| {city} | {status} | {weather_age} | {quote_age} | {reason} |".format(
                    city=row.get("city", ""),
                    status=row.get("preprint_status", ""),
                    weather_age=row.get("observed_age_minutes_corrected", ""),
                    quote_age=row.get("quote_age_minutes", ""),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(
        [
            "",
            "## Правило",
            "",
            "1. Сначала свежий погодный факт и официальный источник.",
            "2. Потом условия: дождь, облака, ветер, влажность.",
            "3. Потом ядро дня: есть ли ещё прогрев.",
            "4. Потом расстояние до следующего bucket.",
            "5. Потом цена YES next и NO current.",
            "6. Если погода или цена старые, вход запрещён.",
            "7. Если источники спорят, кейс уходит в source-review, а не пропадает.",
            "8. Деньги выключены: только paper/watch/source-review.",
            "",
            "Файлы:",
            "",
            f"- `{PULT_CSV}`",
            f"- `{PULT_JSON}`",
            f"- `{JOURNAL_CSV}`",
        ]
    )
    PULT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def journal_key(row: dict[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("station", "")),
            str(row.get("date", "")),
            str(row.get("next_bucket", "")),
            str(row.get("preprint_status", "")),
            str(row.get("pair_type", "")),
        ]
    )


def update_journal(rows: list[dict[str, Any]]) -> int:
    paper = [row for row in rows if str(row.get("preprint_status", "")).startswith("preprint_")]
    existing = read_csv(JOURNAL_CSV)
    seen = {row.get("signal_key", "") for row in existing}
    new_rows: list[dict[str, Any]] = []
    for row in paper:
        key = journal_key(row)
        if key in seen:
            continue
        new_rows.append(
            {
                "signal_key": key,
                "first_seen_utc": row.get("generated_at_utc", ""),
                "station": row.get("station", ""),
                "city": row.get("city", ""),
                "date": row.get("date", ""),
                "status": row.get("preprint_status", ""),
                "action": row.get("action", ""),
                "current_bucket": row.get("current_bucket", ""),
                "next_bucket": row.get("next_bucket", ""),
                "next_yes_price": row.get("next_yes_price", ""),
                "current_no_price": row.get("current_no_price", ""),
                "paired_cost": row.get("paired_cost", ""),
                "weather_core_direction": row.get("weather_core_direction", ""),
                "weather_alignment": row.get("weather_alignment", ""),
                "audit_status": row.get("audit_status", ""),
                "weather_blockers": row.get("weather_blockers", ""),
                "source_lag_override_status": row.get("source_lag_override_status", ""),
                "source_lag_official_max_c": row.get("source_lag_official_max_c", ""),
                "source_lag_official_bucket": row.get("source_lag_official_bucket", ""),
                "observed_freshness_corrected": row.get("observed_freshness_corrected", ""),
                "trust_tier": row.get("trust_tier", ""),
                "observed_age_minutes_corrected": row.get("observed_age_minutes_corrected", ""),
                "quote_age_minutes": row.get("quote_age_minutes", ""),
                "reason": row.get("reason", ""),
                "event_url": row.get("event_url", ""),
                "outcome_status": "open_pending_outcome",
            }
        )
        seen.add(key)
    fields = [
        "signal_key",
        "first_seen_utc",
        "station",
        "city",
        "date",
        "status",
        "action",
        "current_bucket",
        "next_bucket",
        "next_yes_price",
        "current_no_price",
        "paired_cost",
        "weather_core_direction",
        "weather_alignment",
        "audit_status",
        "weather_blockers",
        "source_lag_override_status",
        "source_lag_official_max_c",
        "source_lag_official_bucket",
        "observed_freshness_corrected",
        "trust_tier",
        "observed_age_minutes_corrected",
        "quote_age_minutes",
        "reason",
        "event_url",
        "outcome_status",
    ]
    if not new_rows and JOURNAL_CSV.exists():
        missing_fields = [field for field in fields if existing and field not in existing[0]]
        if missing_fields:
            write_csv(JOURNAL_CSV, existing, fields)
        return 0
    write_csv(JOURNAL_CSV, existing + new_rows, fields)
    return len(new_rows)


def main() -> None:
    rows, meta = build_rows()
    new_journal_rows = update_journal(rows)
    meta["new_journal_rows"] = new_journal_rows
    write_csv(PULT_CSV, rows, FIELDS)
    write_json(PULT_JSON, {"meta": meta, "rows": rows})
    write_md(rows, meta)
    print(PULT_CSV)
    print(PULT_MD)
    print(PULT_JSON)
    print(JOURNAL_CSV)


if __name__ == "__main__":
    main()
