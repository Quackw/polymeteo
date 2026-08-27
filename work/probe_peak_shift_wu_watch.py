#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zoneinfo import ZoneInfo


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")
sys.path.insert(0, str(PM))

from project_config import WU_HISTORY_API_KEY  # noqa: E402
from project_runtime import fetch_text  # noqa: E402
from wu_registry import WU_META, observation_url  # noqa: E402


DATE = datetime.now().astimezone().date().isoformat()
OUT = ROOT / "outputs"
RADAR_CSV = OUT / f"weather_all_city_source_lag_radar_{DATE}.csv"
OFFICIAL_CSV = OUT / f"polymarket_official_source_check_{DATE}.csv"
QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"

OUT_CSV = OUT / f"weather_peak_shift_wu_watch_{DATE}.csv"
OUT_MD = OUT / f"weather_peak_shift_wu_watch_{DATE}.md"
OUT_JSON = OUT / f"weather_peak_shift_wu_watch_{DATE}.json"
RAW_DIR = OUT / f"peak_shift_wu_raw_{DATE}"

def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def official_wu_dates_by_station() -> dict[str, set[str]]:
    dates_by_station: dict[str, set[str]] = defaultdict(set)
    for row in read_csv(OFFICIAL_CSV):
        station = row.get("station", "")
        local_date = row.get("date", "")
        if row.get("official_provider") == "Wunderground" and station and local_date:
            dates_by_station[station].add(local_date)
    return dates_by_station


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def fnum(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def whole(value: Any) -> int | None:
    number = fnum(value)
    return None if number is None else int(round(number))


def price_text(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def cents_text(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    cents = number * 100
    return f"{cents:.2f}".rstrip("0").rstrip(".") + "c"


def exact_bucket(label: Any) -> int | None:
    text = str(label or "")
    lower = text.lower()
    if "≤" in text or "≥" in text or "below" in lower or "higher" in lower:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    return int(round(float(match.group(0))))


def wu_url(station: str, local_date: str, *, redacted: bool = False) -> str:
    meta = WU_META[station]
    compact = local_date.replace("-", "")
    api_key = "<redacted>" if redacted else WU_HISTORY_API_KEY
    return (
        observation_url(meta, "historical") + "?"
        f"apiKey={api_key}&units={meta['units']}&startDate={compact}&endDate={compact}"
    )


def fetch_payload(station: str, local_date: str, *, refresh: bool) -> dict[str, Any]:
    raw_path = RAW_DIR / f"{station}_{local_date}.json"
    if raw_path.exists() and not refresh:
        try:
            payload = json.loads(raw_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            pass
    if not WU_HISTORY_API_KEY:
        return {"error": "WU_HISTORY_API_KEY missing", "observations": []}
    raw = fetch_text(
        wu_url(station, local_date),
        timeout=20,
        user_agent="PolymeteoPeakShiftWUWatch/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="PeakShiftWUWatch",
        log_failures=False,
    )
    if not raw:
        return {"error": "empty response", "observations": []}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        payload = {"error": f"JSONDecodeError: {exc}", "observations": []}
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def observation_local_date(station: str, observation: dict[str, Any]) -> str:
    valid_time = fnum(observation.get("valid_time_gmt"))
    if valid_time is None:
        return ""
    tz = ZoneInfo(WU_META[station]["timezone"])
    return datetime.fromtimestamp(valid_time, timezone.utc).astimezone(tz).date().isoformat()


def summarize_wu(station: str, local_date: str, payload: dict[str, Any]) -> dict[str, Any]:
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    scoped = [item for item in observations if observation_local_date(station, item) in {"", local_date}]
    temps = [fnum(item.get("temp")) for item in scoped]
    temps = [temp for temp in temps if temp is not None]
    max_temp = max(temps) if temps else None
    first_max = ""
    if max_temp is not None:
        for item in scoped:
            if fnum(item.get("temp")) == max_temp:
                valid_time = fnum(item.get("valid_time_gmt"))
                if valid_time is not None:
                    first_max = datetime.fromtimestamp(valid_time, timezone.utc).isoformat(timespec="minutes")
                break
    return {
        "wu_max": max_temp,
        "wu_bucket": whole(max_temp),
        "wu_observation_count": len(scoped),
        "wu_status": "OK" if max_temp is not None else str(payload.get("error") or "NO_DATA"),
        "wu_obs_name": next((str(item.get("obs_name") or "") for item in scoped if item.get("obs_name")), ""),
        "wu_first_max_utc": first_max,
    }


def quote_groups() -> dict[tuple[str, str], list[dict[str, Any]]]:
    payload = read_json(QUOTE_CACHE)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in payload.get("rows", []):
        if isinstance(row, dict):
            groups[(str(row.get("icao") or ""), str(row.get("local_date") or ""))].append(row)
    return groups


def exact_quote_map(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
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


def classify(row: dict[str, Any]) -> tuple[str, str, str]:
    live_bucket = whole(row.get("live_bucket"))
    market_bucket = whole(row.get("market_receiver_bucket"))
    market_yes = fnum(row.get("market_receiver_yes"))
    wu_bucket = whole(row.get("wu_bucket"))
    receiver_yes = fnum(row.get("wu_receiver_yes_price"))
    lower_yes = fnum(row.get("wu_lower_yes_price"))
    lower_no = fnum(row.get("wu_lower_no_price"))

    if wu_bucket is None:
        return ("wu_missing", "не трогать", "WU не дал максимум")
    if live_bucket is None:
        return ("live_missing", "чинить базу", "нет live bucket")
    if row.get("official_date_match") == "no":
        return ("official_date_mismatch_watch", "обновить source-check", "официальная дата и живая дата расходятся")
    if wu_bucket == live_bucket:
        return ("official_aligned", "наблюдать", "WU и live совпадают")
    if receiver_yes is None or lower_no is None:
        return ("official_shift_no_price_pair", "не трогать", "WU сдвинул bucket, но нет полной пары цен")
    if market_bucket == wu_bucket and market_yes is not None and market_yes >= 0.90:
        return ("official_shift_missed_locked", "урок", "WU уже впереди live, но рынок уже догнал")
    if receiver_yes < 0.90 or (lower_yes is not None and lower_yes > 0.03):
        return ("official_shift_early_gap", "paper watch", "WU уже сдвинул bucket, рынок ещё не полностью догнал")
    return ("official_shift_watch", "наблюдать", "WU сдвинул bucket, но цена уже почти закрыта")


def build_rows(*, refresh: bool) -> list[dict[str, Any]]:
    quote_by_key = quote_groups()
    official_dates_by_station = official_wu_dates_by_station()
    official_stations = set(official_dates_by_station)
    radar_by_station: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in read_csv(RADAR_CSV):
        station = row.get("station", "")
        if station in WU_META and station in official_stations:
            radar_by_station[station].append(row)
    radar_rows: list[dict[str, str]] = []
    for station, station_rows in radar_by_station.items():
        official_dates = official_dates_by_station.get(station, set())
        exact_rows = [row for row in station_rows if row.get("date", "") in official_dates]
        if exact_rows:
            radar_rows.extend(exact_rows)
        else:
            radar_rows.append(max(station_rows, key=lambda row: row.get("date", "")))
    built_at = now_utc()
    rows: list[dict[str, Any]] = []
    for radar in sorted(radar_rows, key=lambda item: (item.get("city", ""), item.get("station", ""))):
        station = radar.get("station", "")
        local_date = radar.get("date", DATE)
        official_dates = sorted(official_dates_by_station.get(station, set()))
        wu = summarize_wu(station, local_date, fetch_payload(station, local_date, refresh=refresh))
        quotes = exact_quote_map(quote_by_key.get((station, local_date), []))
        wu_bucket = whole(wu.get("wu_bucket"))
        lower_bucket = wu_bucket - 1 if wu_bucket is not None else None
        receiver_quote = quotes.get(wu_bucket, {}) if wu_bucket is not None else {}
        lower_quote = quotes.get(lower_bucket, {}) if lower_bucket is not None else {}
        row: dict[str, Any] = {
            "schema_version": "1",
            "generated_at_utc": built_at,
            "station": station,
            "city": radar.get("city", ""),
            "date": local_date,
            "official_source_dates": ",".join(official_dates),
            "official_date_match": "yes" if local_date in official_dates else "no",
            "live_bucket": radar.get("live_bucket", ""),
            "live_max_c": radar.get("live_max_c", ""),
            "live_freshness": radar.get("live_freshness", ""),
            "live_age_minutes": radar.get("live_age_minutes", ""),
            "source_quality_grade": radar.get("source_quality_grade", ""),
            "market_receiver_bucket": radar.get("market_receiver_bucket", ""),
            "market_receiver_yes": radar.get("market_receiver_yes", ""),
            **wu,
            "wu_receiver_yes_price": price_text(receiver_quote.get("yes_price")),
            "wu_receiver_no_price": price_text(receiver_quote.get("no_price")),
            "wu_lower_bucket": lower_bucket if lower_bucket is not None else "",
            "wu_lower_yes_price": price_text(lower_quote.get("yes_price")),
            "wu_lower_no_price": price_text(lower_quote.get("no_price")),
            "quote_timestamp_utc": receiver_quote.get("timestamp_utc") or lower_quote.get("timestamp_utc") or "",
            "wu_url_redacted": wu_url(station, local_date, redacted=True),
            "event_url": receiver_quote.get("event_url") or lower_quote.get("event_url") or radar.get("event_url", ""),
        }
        status, action, reason = classify(row)
        row["wu_watch_status"] = status
        row["action"] = action
        row["reason"] = reason
        rows.append(row)
    priority = {
        "official_shift_early_gap": 0,
        "official_shift_missed_locked": 1,
        "official_shift_watch": 2,
        "official_shift_no_price_pair": 3,
        "official_date_mismatch_watch": 4,
        "live_missing": 5,
        "wu_missing": 6,
        "official_aligned": 7,
    }
    rows.sort(key=lambda item: (priority.get(str(item.get("wu_watch_status")), 9), str(item.get("city"))))
    return rows


def write_md(rows: list[dict[str, Any]], *, refresh: bool) -> None:
    counts = Counter(str(row.get("wu_watch_status", "")) for row in rows)
    early = [row for row in rows if row.get("wu_watch_status") == "official_shift_early_gap"]
    missed = [row for row in rows if row.get("wu_watch_status") == "official_shift_missed_locked"]
    lines = [
        f"# Peak Shift WU Watch - {DATE}",
        "",
        "Смысл: ранняя проверка WU historical против live bucket и цен рынка.",
        "",
        f"- generated UTC: `{now_utc()}`",
        f"- refresh WU: `{str(refresh).lower()}`",
        f"- checked cities: `{len(rows)}`",
        f"- ранний gap: `{len(early)}`",
        f"- уже опоздали: `{len(missed)}`",
        "",
        "## Статусы",
        "",
    ]
    for status, count in counts.most_common():
        lines.append(f"- `{status}`: `{count}`")
    lines.extend(["", "## Ранние Gap", ""])
    if not early:
        lines.append("Сейчас раннего paper-gap нет.")
    else:
        lines.append("| Город | Live | WU | YES WU | NO ниже | Причина |")
        lines.append("|---|---:|---:|---:|---:|---|")
        for row in early:
            lines.append(
                "| {city} | {live} | {wu} | {yes} | {no} | {reason} |".format(
                    city=row.get("city", ""),
                    live=row.get("live_bucket", ""),
                    wu=row.get("wu_bucket", ""),
                    yes=cents_text(row.get("wu_receiver_yes_price", "")),
                    no=cents_text(row.get("wu_lower_no_price", "")),
                    reason=row.get("reason", ""),
                )
            )
    lines.extend(["", "## Уже Опоздали", ""])
    if not missed:
        lines.append("Опозданий по WU-watch сейчас нет.")
    else:
        lines.append("| Город | Live | WU | Первый максимум UTC | YES WU | NO ниже |")
        lines.append("|---|---:|---:|---|---:|---:|")
        for row in missed[:20]:
            lines.append(
                "| {city} | {live} | {wu} | {first} | {yes} | {no} |".format(
                    city=row.get("city", ""),
                    live=row.get("live_bucket", ""),
                    wu=row.get("wu_bucket", ""),
                    first=row.get("wu_first_max_utc", ""),
                    yes=cents_text(row.get("wu_receiver_yes_price", "")),
                    no=cents_text(row.get("wu_lower_no_price", "")),
                )
            )
    lines.extend(["", "Файлы:", "", f"- `{OUT_CSV}`", f"- `{OUT_JSON}`"])
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run early WU peak-shift watch.")
    parser.add_argument("--refresh", action="store_true", help="Fetch fresh WU payloads instead of using cached raw files.")
    args = parser.parse_args()
    rows = build_rows(refresh=bool(args.refresh))
    fields = [
        "schema_version",
        "generated_at_utc",
        "station",
        "city",
        "date",
        "official_source_dates",
        "official_date_match",
        "live_bucket",
        "live_max_c",
        "live_freshness",
        "live_age_minutes",
        "source_quality_grade",
        "market_receiver_bucket",
        "market_receiver_yes",
        "wu_bucket",
        "wu_max",
        "wu_observation_count",
        "wu_status",
        "wu_obs_name",
        "wu_first_max_utc",
        "wu_receiver_yes_price",
        "wu_receiver_no_price",
        "wu_lower_bucket",
        "wu_lower_yes_price",
        "wu_lower_no_price",
        "quote_timestamp_utc",
        "wu_watch_status",
        "action",
        "reason",
        "wu_url_redacted",
        "event_url",
    ]
    write_csv(OUT_CSV, rows, fields)
    write_json(
        OUT_JSON,
        {
            "schema_version": 1,
            "generated_at_utc": now_utc(),
            "refresh_wu": bool(args.refresh),
            "counts": dict(Counter(str(row.get("wu_watch_status", "")) for row in rows)),
            "rows": rows,
        },
    )
    write_md(rows, refresh=bool(args.refresh))
    print(OUT_CSV)
    print(OUT_MD)
    print(OUT_JSON)


if __name__ == "__main__":
    main()
