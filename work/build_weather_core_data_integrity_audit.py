#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
PM_CANDIDATES = [
    Path("/Users/mac/Projects/polymeteo"),
    Path("/opt/polymeteo"),
    ROOT.parent / "polymeteo",
]
PM = next((path for path in PM_CANDIDATES if path.exists()), PM_CANDIDATES[0])
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
LIVE_LOOP_INTERVAL_SEC = int(os.environ.get("WEATHER_HUNT_LIVE_INTERVAL_SEC", "600"))
LIVE_LOOP_STALE_LIMIT_MINUTES = max(5.0, LIVE_LOOP_INTERVAL_SEC / 60.0 + 5.0)
HOT_LOOP_INTERVAL_SEC = int(os.environ.get("WEATHER_HUNT_HOT_INTERVAL_SEC", "600"))
HOT_LOOP_STALE_LIMIT_MINUTES = max(5.0, HOT_LOOP_INTERVAL_SEC / 60.0 + 5.0)
HOT_LOOP_COVERAGE_MODES = {
    "hot",
    "hot_deferred_recent_main_cycle",
    "hot_deferred_server_load",
}

PULT = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
JOURNAL = OUT / "weather_live_preprint_paper_journal.csv"
SOURCE_REVIEW = OUT / "weather_source_review_paper_candidates.csv"
HOT_JSON = OUT / f"weather_hot_city_watchlist_{RUN_DATE}.json"
LOOP_JSON = OUT / f"weather_live_preprint_loop_{RUN_DATE}.json"
HOT_LOOP_JSON = OUT / f"weather_hot_city_watch_loop_{RUN_DATE}.json"
CONTROL_JSON = OUT / f"weather_system_control_board_{RUN_DATE}.json"
QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"

OUT_MD = OUT / f"weather_core_data_integrity_audit_{RUN_DATE}.md"
OUT_JSON = OUT / f"weather_core_data_integrity_audit_{RUN_DATE}.json"

SPECIAL_STATION_TIMEZONES = {
    # HKO is intentionally outside the Wunderground station registry because
    # Hong Kong uses its own official live and settlement products.
    "HKO": "Asia/Hong_Kong",
    # Moscow is sourced outside the WU registry, but quote coverage must still
    # be evaluated against the market's local calendar date.
    "UUWW": "Europe/Moscow",
}

# Paper journals can legitimately contain serialized weather and order-book
# passports larger than Python's conservative 128 KiB CSV default.
_csv_field_limit = sys.maxsize
while True:
    try:
        csv.field_size_limit(_csv_field_limit)
        break
    except OverflowError:
        _csv_field_limit //= 10


def latest_file(pattern: str) -> Path | None:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def priority_board_identity_blockers(
    pult: list[dict[str, str]], station_count: int
) -> list[str]:
    """Validate a variable-size priority board without assuming global scope."""
    if not pult:
        return ["pult empty"]
    if station_count == 0:
        return ["pult has no station identities"]
    return []


def loop_integrity_warning_only(loop: dict[str, Any]) -> bool:
    """Return true only for the bounded integrity audit's non-fatal warning."""
    return bool(
        loop.get("status") == "warning_integrity_incomplete"
        and not (loop.get("failed_steps") or [])
        and set(loop.get("warning_steps") or [])
        <= {"build_project_integrity_audit"}
    )


def hot_loop_covers_hotlist(loop: dict[str, Any]) -> bool:
    """Accept only active work or an explicit load/ownership deferral.

    Source and book collectors run independently.  The two deferred modes
    therefore preserve observations while avoiding a duplicate broad derived
    chain.  Unknown or idle modes must not silently pass when a hotlist exists.
    """

    return bool(
        loop.get("status") in {"ok", "running"}
        and loop.get("mode") in HOT_LOOP_COVERAGE_MODES
    )


def age_minutes(value: Any, *, now: datetime) -> float | None:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return round((now - parsed).total_seconds() / 60.0, 1)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def station_timezones() -> dict[str, str]:
    try:
        import sys

        work_dir = ROOT / "work"
        if str(work_dir) not in sys.path:
            sys.path.insert(0, str(work_dir))
        from wu_registry import WU_META  # type: ignore
    except Exception:
        return {}
    timezones = {
        str(station).strip().upper(): str(meta.get("timezone", "UTC"))
        for station, meta in WU_META.items()
        if isinstance(meta, dict)
    }
    timezones.update(SPECIAL_STATION_TIMEZONES)
    return timezones


def station_required_dates(station: str, *, now: datetime, timezones: dict[str, str]) -> tuple[str, str]:
    tz_name = timezones.get(station, "UTC")
    try:
        local_now = now.astimezone(ZoneInfo(tz_name))
    except Exception:
        local_now = now.astimezone(timezone.utc)
    current_date = local_now.date().isoformat()
    next_date = (local_now.date() + timedelta(days=1)).isoformat()
    return current_date, next_date


def quote_cache_date_gaps(quote_rows: list[dict[str, Any]], *, now: datetime) -> dict[str, Any]:
    timezones = station_timezones()
    station_dates: dict[str, set[str]] = {}
    stale_station_dates: dict[str, list[str]] = {}
    current_missing: dict[str, list[str]] = {}
    tomorrow_missing: dict[str, list[str]] = {}
    required_by_station: dict[str, list[str]] = {}
    for row in quote_rows:
        station = str(row.get("icao") or row.get("station") or "").strip().upper()
        local_date = str(row.get("local_date") or row.get("date") or "").strip()
        if not station or not local_date:
            continue
        station_dates.setdefault(station, set()).add(local_date)
    for station, dates in station_dates.items():
        current_date, next_date = station_required_dates(station, now=now, timezones=timezones)
        required_dates = {current_date, next_date}
        required_by_station[station] = sorted(required_dates)
        missing = sorted(required_dates - dates)
        if missing:
            stale_station_dates[station] = missing
        if current_date not in dates:
            current_missing[station] = [current_date]
        if next_date not in dates:
            tomorrow_missing[station] = [next_date]
    return {
        "required_dates": sorted({date for dates in required_by_station.values() for date in dates}),
        "required_by_station": required_by_station,
        "station_count": len(station_dates),
        "stale_station_count": len(stale_station_dates),
        "stale_station_dates": stale_station_dates,
        "current_missing_count": len(current_missing),
        "current_missing_station_dates": current_missing,
        "tomorrow_missing_count": len(tomorrow_missing),
        "tomorrow_missing_station_dates": tomorrow_missing,
    }


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    now = now_dt()
    pult = read_csv(PULT)
    city = read_csv(latest_file("weather_city_passports_*.csv") or OUT / "missing_city.csv")
    audit = read_csv(latest_file("weather_all_cities_conditions_audit_*.csv") or OUT / "missing_audit.csv")
    journal = read_csv(JOURNAL)
    source_review = read_csv(SOURCE_REVIEW)
    hot = read_json(HOT_JSON)
    loop = read_json(LOOP_JSON)
    hot_loop = read_json(HOT_LOOP_JSON)
    control = read_json(CONTROL_JSON)
    quote_payload = read_json(QUOTE_CACHE)
    quote_rows = quote_payload.get("rows", []) if isinstance(quote_payload.get("rows", []), list) else []

    blockers: list[str] = []
    warnings: list[str] = []

    required_counts = {
        "pult_rows": len(pult),
        "city_passport_rows": len(city),
        "audit_rows": len(audit),
        "paper_journal_rows": len(journal),
        "source_review_rows": len(source_review),
        "quote_rows": len(quote_rows),
    }
    station_counts = {
        "pult_stations": len({row.get("station", "") for row in pult if row.get("station")}),
        "city_passport_stations": len({row.get("station", "") for row in city if row.get("station")}),
        "audit_stations": len({row.get("station", "") for row in audit if row.get("station")}),
    }
    # The live pult is a priority board, not the complete 48-city registry.
    # Its size changes with market timing and candidate quality.  Integrity is
    # therefore defined by non-empty output and matching downstream passports,
    # not by an obsolete fixed minimum of 40 rows.
    blockers.extend(priority_board_identity_blockers(pult, station_counts["pult_stations"]))
    pult_keys = {(row.get("station", ""), row.get("date", "")) for row in pult if row.get("station") and row.get("date")}
    city_keys = {(row.get("station", ""), row.get("date", "")) for row in city if row.get("station") and row.get("date")}
    audit_keys = {(row.get("station", ""), row.get("date", "")) for row in audit if row.get("station") and row.get("date")}
    missing_city_keys = pult_keys - city_keys
    missing_audit_keys = pult_keys - audit_keys
    if missing_city_keys:
        blockers.append(f"pult rows without city passport: {len(missing_city_keys)}")
    if missing_audit_keys:
        blockers.append(f"pult rows without weather audit: {len(missing_audit_keys)}")
    if required_counts["quote_rows"] < 500:
        blockers.append(f"quote cache too small: {required_counts['quote_rows']}")

    quote_date_health = quote_cache_date_gaps(quote_rows, now=now)
    current_missing_stations = quote_date_health["current_missing_station_dates"]
    tomorrow_missing_stations = quote_date_health["tomorrow_missing_station_dates"]
    if current_missing_stations:
        sample = ", ".join(
            f"{station}:{'/'.join(missing)}"
            for station, missing in sorted(current_missing_stations.items())[:8]
        )
        blockers.append(
            "quote cache missing current markets for "
            f"{len(current_missing_stations)} stations: {sample}"
        )
    if tomorrow_missing_stations:
        sample = ", ".join(
            f"{station}:{'/'.join(missing)}"
            for station, missing in sorted(tomorrow_missing_stations.items())[:8]
        )
        warnings.append(
            "quote cache missing tomorrow markets for "
            f"{len(tomorrow_missing_stations)} stations: {sample}"
        )

    quote_mtime_age = None
    if QUOTE_CACHE.exists():
        quote_mtime_age = round((now.timestamp() - QUOTE_CACHE.stat().st_mtime) / 60.0, 1)
        if quote_mtime_age > 5:
            blockers.append(f"quote cache stale: {quote_mtime_age}m")
    else:
        blockers.append("quote cache missing")

    pult_timing = Counter(row.get("market_timing_status", "") for row in pult)
    pult_status = Counter(row.get("preprint_status", "") for row in pult)
    pult_freshness = Counter(row.get("observed_freshness_corrected", "") for row in pult)
    open_rows = [row for row in pult if row.get("market_timing_status") == "open_window"]
    unknown_timing_rows = [row for row in pult if row.get("market_timing_status") == "unknown_timing"]
    utc_timing_rows = [
        row
        for row in pult
        if row.get("market_timezone") in {"", "UTC"} and row.get("station", "") != "UTC"
    ]
    stale_quote_rows = [
        row for row in open_rows if (fnum(row.get("quote_age_minutes")) or 0) > 3
    ]
    missing_price_rows = [
        row
        for row in open_rows
        if row.get("preprint_status") == "blocked_no_next_price"
    ]
    if not open_rows:
        blockers.append("no open_window cities")
    if pult and pult_timing.get("near_market_end", 0) >= 35 and len(open_rows) < 10:
        blockers.append("time layer suspicious: too many global markets marked near_market_end")
    if unknown_timing_rows:
        blockers.append(f"unknown timing rows: {len(unknown_timing_rows)}")
    if len(utc_timing_rows) > 2:
        warnings.append(f"several rows use missing/UTC timezone: {len(utc_timing_rows)}")
    if stale_quote_rows:
        blockers.append(f"stale quotes in open window: {len(stale_quote_rows)}")
    if len(missing_price_rows) > 12:
        warnings.append(f"many missing next-bucket prices: {len(missing_price_rows)}")
    if pult_freshness.get("missing", 0) + pult_freshness.get("stale", 0) > 3:
        warnings.append("several weather facts are missing/stale")

    loop_age = age_minutes(loop.get("generated_at_utc"), now=now)
    hot_loop_age = age_minutes(hot_loop.get("generated_at_utc"), now=now)
    if loop.get("status") not in {"ok", "running"}:
        if loop_integrity_warning_only(loop):
            warnings.append("live loop completed with bounded integrity warning")
        else:
            blockers.append(f"live loop status={loop.get('status')}")
    if hot_loop.get("status") not in {"ok", "running"}:
        blockers.append(f"hot loop status={hot_loop.get('status')}")
    if loop_age is None or loop_age > LIVE_LOOP_STALE_LIMIT_MINUTES:
        blockers.append("live loop report stale")
    if hot_loop_age is None or hot_loop_age > HOT_LOOP_STALE_LIMIT_MINUTES:
        blockers.append("hot loop report stale")

    journal_fields = set(journal[0].keys()) if journal else set()
    needed_journal_fields = {
        "weather_alignment",
        "audit_status",
        "weather_blockers",
        "observed_freshness_corrected",
        "trust_tier",
    }
    if journal and not needed_journal_fields.issubset(journal_fields):
        blockers.append("paper journal missing source/conflict fields")

    hot_meta = hot.get("meta", {}) if isinstance(hot.get("meta", {}), dict) else {}
    control_decision = control.get("decision", "")
    if int(hot_meta.get("hot_count") or 0) and not hot_loop_covers_hotlist(hot_loop):
        warnings.append("hotlist exists but hot loop has no active or safe deferred coverage")

    payload = {
        "generated_at_utc": now.isoformat(),
        "status": "repair_first" if blockers else ("watch_warnings" if warnings else "ok"),
        "blockers": blockers,
        "warnings": warnings,
        "counts": required_counts,
        "station_counts": station_counts,
        "quote_cache_age_minutes": quote_mtime_age,
        "quote_cache_date_health": quote_date_health,
        "pult_timing": dict(pult_timing),
        "unknown_timing_count": len(unknown_timing_rows),
        "utc_or_missing_timezone_count": len(utc_timing_rows),
        "pult_status": dict(pult_status),
        "pult_freshness": dict(pult_freshness),
        "open_window_count": len(open_rows),
        "hot_count": hot_meta.get("hot_count", 0),
        "hot_loop_mode": hot_loop.get("mode", ""),
        "source_review_open": control.get("source_review_open", ""),
        "source_review_paper_candidates": control.get("source_review_paper_candidates", ""),
        "paper_journal_rows": len(journal),
        "control_decision": control_decision,
    }
    write_json(OUT_JSON, payload)

    lines = [
        f"# Weather Core Data Integrity Audit - {RUN_DATE}",
        "",
        "Проверка базовых данных, без которых система начинает ошибаться.",
        "",
        f"- generated UTC: `{payload['generated_at_utc']}`",
        f"- status: `{payload['status']}`",
        f"- control decision: `{control_decision}`",
        "",
        "## Счётчики",
        "",
    ]
    for key, value in required_counts.items():
        lines.append(f"- {key}: `{value}`")
    for key, value in station_counts.items():
        lines.append(f"- {key}: `{value}`")
    lines.extend(
        [
            f"- quote cache age: `{quote_mtime_age}` min",
            f"- quote cache date required: `{', '.join(quote_date_health['required_dates'])}`",
            f"- quote cache stale stations: `{quote_date_health['stale_station_count']}`",
            f"- quote cache current missing: `{quote_date_health['current_missing_count']}`",
            f"- quote cache tomorrow missing: `{quote_date_health['tomorrow_missing_count']}`",
            f"- open window cities: `{len(open_rows)}`",
            f"- hot cities: `{hot_meta.get('hot_count', 0)}`",
            f"- hot loop mode: `{hot_loop.get('mode', '')}`",
            f"- source-review open: `{control.get('source_review_open', '')}`",
            f"- source-review paper candidates: `{control.get('source_review_paper_candidates', '')}`",
            "",
            "## Timing",
            "",
        ]
    )
    for key, value in pult_timing.items():
        lines.append(f"- `{key}`: `{value}`")
    lines.append(f"- unknown timing rows: `{len(unknown_timing_rows)}`")
    lines.append(f"- missing/UTC timezone rows: `{len(utc_timing_rows)}`")
    lines.extend(["", "## Pult Status", ""])
    for key, value in pult_status.most_common():
        lines.append(f"- `{key}`: `{value}`")
    lines.extend(["", "## Blockers", ""])
    if blockers:
        for item in blockers:
            lines.append(f"- {item}")
    else:
        lines.append("Нет критичных блокеров.")
    lines.extend(["", "## Warnings", ""])
    if warnings:
        for item in warnings:
            lines.append(f"- {item}")
    else:
        lines.append("Нет важных предупреждений.")
    lines.extend(["", f"- json: `{OUT_JSON}`"])
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(OUT_MD)
    print(OUT_JSON)


if __name__ == "__main__":
    main()
