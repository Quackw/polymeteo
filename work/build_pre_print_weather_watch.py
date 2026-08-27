#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys

WORK_DIR = Path(__file__).resolve().parent
if str(WORK_DIR) not in sys.path:
    sys.path.insert(0, str(WORK_DIR))

from weather_market_bucket import resolution_bucket
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")
OUT = ROOT / "outputs"
DATE = datetime.now().astimezone().date().isoformat()

CITY_CSV = OUT / f"weather_city_passports_{DATE}.csv"
AUDIT_CSV = OUT / f"weather_all_cities_conditions_audit_{DATE}.csv"
QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"

OUT_CSV = OUT / f"weather_pre_print_watch_{DATE}.csv"
OUT_MD = OUT / f"weather_pre_print_watch_{DATE}.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing", "missing_for_current_day", "official_wu_historical"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def whole(value: Any) -> int | None:
    number = fnum(value)
    if number is None:
        return None
    return int(round(number))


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
        date = str(row.get("local_date") or "")
        if station and date:
            groups[(station, date)].append(row)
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


def classify(row: dict[str, Any]) -> tuple[str, str, str, str]:
    trust = str(row.get("trust_tier", ""))
    audit_status = str(row.get("audit_status", ""))
    timing = str(row.get("market_timing_status", ""))
    official = str(row.get("official_source_status", ""))
    freshness = str(row.get("observed_freshness", ""))
    core = str(row.get("weather_core_direction", ""))
    alignment = str(row.get("weather_alignment", ""))
    remaining = fnum(row.get("remaining_gain_market"))
    distance = fnum(row.get("distance_to_next_bucket"))
    forecast_gap = fnum(row.get("forecast_above_current"))
    next_yes = fnum(row.get("next_yes_price"))
    current_no = fnum(row.get("current_no_price"))
    pair_cost = fnum(row.get("paired_cost"))
    market_bucket = row.get("market_receiver_bucket")
    current_bucket = row.get("current_bucket")
    next_bucket = row.get("next_bucket")

    if timing != "open_window":
        return ("closed_or_not_live", "ignore", "окно рынка не live", "none")
    if trust == "T4_QUARANTINE":
        return ("blocked_quarantine", "repair", "город в карантине", "none")
    if official != "confirmed" or freshness != "fresh":
        return ("blocked_source", "repair", "нет свежей официальной погодной базы", "none")
    if audit_status == "red" or alignment == "conflict":
        return ("blocked_weather_conflict", "repair", "погода и прогноз спорят", "none")
    if current_bucket in ("", None) or next_bucket in ("", None):
        return ("blocked_no_bucket", "watch", "нет честного текущего/следующего bucket", "none")
    if next_yes is None:
        return ("blocked_no_next_price", "watch", "нет цены следующего bucket", "none")

    if remaining is not None and remaining >= 1.8:
        return (
            "skip_risk_watch",
            "watch",
            "прогрев может перескочить не на один bucket, а выше",
            "watch_only",
        )
    if core not in {"heating_active", "stalling_watch", "stalling_avoid_upper"}:
        return ("no_pre_print", "watch", "ядро дня не говорит о ранней печати вверх", "none")
    if forecast_gap is None or forecast_gap < 0.45:
        return ("no_pre_print", "watch", "прогноз ещё не давит на следующий bucket", "none")
    if distance is not None and distance > 1.15:
        return ("too_far_from_print", "watch", "до следующего bucket ещё далеко", "none")
    if str(market_bucket) == str(next_bucket) and next_yes >= 0.75:
        return ("market_already_leaning_next", "watch", "рынок уже ждёт следующий bucket", "none")

    if pair_cost is not None and current_no is not None:
        if next_yes <= 0.20 and current_no <= 0.20 and pair_cost <= 0.35:
            return (
                "pre_print_pair_strong",
                "paper",
                "до печати: следующий YES и NO текущего bucket дешёвые",
                "YES next + NO current",
            )
        if next_yes <= 0.45 and current_no <= 0.45 and pair_cost <= 0.80:
            return (
                "pre_print_pair_watch",
                "paper/watch",
                "до печати: пара видна, но цена уже средняя",
                "YES next + NO current",
            )
    if next_yes <= 0.20:
        return ("pre_print_yes_strong", "paper", "до печати: следующий YES дешёвый", "YES next")
    if next_yes <= 0.45:
        return ("pre_print_yes_watch", "paper/watch", "до печати: следующий YES ещё не закрыт рынком", "YES next")
    return ("price_too_late", "watch", "погода давит вверх, но цена уже не ранняя", "none")


def build_rows() -> list[dict[str, Any]]:
    audits = audit_index(read_csv(AUDIT_CSV))
    quotes_by_key = quote_groups()
    generated = now_utc()
    rows: list[dict[str, Any]] = []

    for city in read_csv(CITY_CSV):
        key = (city.get("station", ""), city.get("date", ""))
        quote_rows = quotes_by_key.get(key, [])
        quotes = quote_map(quote_rows)
        unit = market_unit(quote_rows)
        audit = audits.get(key, {})
        observed_market = c_to_market(city.get("observed_max_c"), unit)
        forecast_market = c_to_market(city.get("forecast_c"), unit)
        if observed_market is None:
            current_bucket = None
        else:
            current_bucket = resolution_bucket(
                observed_market,
                station=city.get("station", ""),
                resolution_rule=city.get("official_resolution_rule", ""),
            )
        if forecast_market is None:
            forecast_bucket = None
        else:
            forecast_bucket = int(round(forecast_market))
        next_bucket = current_bucket + 1 if current_bucket is not None else None
        next_quote = quotes.get(next_bucket, {}) if next_bucket is not None else {}
        current_quote = quotes.get(current_bucket, {}) if current_bucket is not None else {}
        receiver_bucket, receiver_yes = market_receiver(quotes)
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

        row: dict[str, Any] = {
            "schema_version": "1",
            "generated_at_utc": generated,
            "station": city.get("station", ""),
            "city": city.get("city", ""),
            "date": city.get("date", ""),
            "trust_tier": city.get("trust_tier", ""),
            "permission": city.get("permission", ""),
            "audit_status": audit.get("audit_status", ""),
            "market_timing_status": city.get("market_timing_status", "") or audit.get("market_timing_status", ""),
            "official_source_status": city.get("official_source_status", ""),
            "observed_freshness": city.get("observed_freshness", ""),
            "observed_age_minutes": city.get("observed_age_minutes", ""),
            "weather_alignment": city.get("weather_alignment", ""),
            "weather_core_direction": city.get("weather_core_direction", ""),
            "remaining_gain_c": city.get("remaining_gain_c", ""),
            "remaining_gain_market": price_text(remaining_market),
            "market_unit": unit,
            "observed_max_c": city.get("observed_max_c", ""),
            "forecast_c": city.get("forecast_c", ""),
            "observed_market": price_text(observed_market),
            "forecast_market": price_text(forecast_market),
            "current_bucket": current_bucket if current_bucket is not None else "",
            "next_bucket": next_bucket if next_bucket is not None else "",
            "forecast_bucket": forecast_bucket if forecast_bucket is not None else "",
            "distance_to_next_bucket": price_text(distance),
            "forecast_above_current": price_text(forecast_gap),
            "market_receiver_bucket": receiver_bucket if receiver_bucket is not None else "",
            "market_receiver_yes": price_text(receiver_yes),
            "next_yes_price": price_text(next_yes),
            "next_no_price": price_text(next_quote.get("no_price")),
            "current_yes_price": price_text(current_quote.get("yes_price")),
            "current_no_price": price_text(current_no),
            "paired_cost": price_text(pair_cost),
            "quote_timestamp_utc": next_quote.get("timestamp_utc") or current_quote.get("timestamp_utc") or "",
            "event_url": next_quote.get("event_url") or current_quote.get("event_url") or city.get("official_source_url", ""),
        }
        status, action, reason, pair_type = classify(row)
        row["pre_print_status"] = status
        row["action"] = action
        row["reason"] = reason
        row["pair_type"] = pair_type
        rows.append(row)

    priority = {
        "pre_print_pair_strong": 0,
        "pre_print_yes_strong": 1,
        "pre_print_pair_watch": 2,
        "pre_print_yes_watch": 3,
        "skip_risk_watch": 4,
        "price_too_late": 5,
        "market_already_leaning_next": 6,
        "too_far_from_print": 7,
        "no_pre_print": 8,
    }
    rows.sort(key=lambda row: (priority.get(str(row.get("pre_print_status")), 99), str(row.get("city", ""))))
    return rows


def write_md(rows: list[dict[str, Any]]) -> None:
    counts = Counter(str(row.get("pre_print_status", "")) for row in rows)
    paper = [row for row in rows if str(row.get("pre_print_status", "")).startswith("pre_print_")]
    watch = [row for row in rows if row.get("pre_print_status") in {"skip_risk_watch", "price_too_late", "market_already_leaning_next", "too_far_from_print"}]
    lines = [
        f"# Pre-Print Weather Watch - {DATE}",
        "",
        "Смысл: входить до задержки рынка. Не ждать, пока WU уже напечатал новый bucket, а ловить момент, когда погода почти обязана его напечатать.",
        "",
        f"- generated UTC: `{now_utc()}`",
        f"- pre-print paper/watch: `{len(paper)}`",
        "",
        "## Статусы",
        "",
    ]
    for status, count in counts.most_common():
        lines.append(f"- `{status}`: `{count}`")

    lines.extend(["", "## До Печати Смотреть", ""])
    if not paper:
        lines.append("Сейчас чистого pre-print paper-сигнала нет.")
    else:
        lines.append("| Город | Статус | Сейчас | Следующий | Прогрев | YES next | NO current | Пара | Почему |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---|")
        for row in paper[:20]:
            lines.append(
                "| {city} | {status} | {current} | {next} | {gain} | {yes} | {no} | {pair} | {reason} |".format(
                    city=row.get("city", ""),
                    status=row.get("pre_print_status", ""),
                    current=row.get("current_bucket", ""),
                    next=row.get("next_bucket", ""),
                    gain=row.get("remaining_gain_market", ""),
                    yes=cents_text(row.get("next_yes_price", "")),
                    no=cents_text(row.get("current_no_price", "")),
                    pair=cents_text(row.get("paired_cost", "")),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(["", "## Наблюдать Без Входа", ""])
    if not watch:
        lines.append("Нет важных pre-print watch-предупреждений.")
    else:
        lines.append("| Город | Статус | Сейчас | Следующий | YES next | Причина |")
        lines.append("|---|---|---:|---:|---:|---|")
        for row in watch[:20]:
            lines.append(
                "| {city} | {status} | {current} | {next} | {yes} | {reason} |".format(
                    city=row.get("city", ""),
                    status=row.get("pre_print_status", ""),
                    current=row.get("current_bucket", ""),
                    next=row.get("next_bucket", ""),
                    yes=cents_text(row.get("next_yes_price", "")),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(
        [
            "",
            "## Правило",
            "",
            "1. Сначала свежая погода и официальный источник.",
            "2. Потом ядро дня: прогрев ещё живой или пик уже выбран.",
            "3. Потом расстояние до следующего bucket.",
            "4. Потом цена: YES следующего bucket и NO текущего bucket.",
            "5. Сильный paper: YES next до 20c, NO current до 20c, пара до 35c.",
            "6. Если остаток прогрева слишком большой, не берём ближайший bucket: есть риск перелёта выше.",
            "7. Это всё ещё paper/watch. Live-деньги выключены.",
            "",
            "Файлы:",
            "",
            f"- `{OUT_CSV}`",
            f"- `{OUT_MD}`",
        ]
    )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows = build_rows()
    fields = [
        "schema_version",
        "generated_at_utc",
        "station",
        "city",
        "date",
        "trust_tier",
        "permission",
        "audit_status",
        "market_timing_status",
        "official_source_status",
        "observed_freshness",
        "observed_age_minutes",
        "weather_alignment",
        "weather_core_direction",
        "remaining_gain_c",
        "remaining_gain_market",
        "market_unit",
        "observed_max_c",
        "forecast_c",
        "observed_market",
        "forecast_market",
        "current_bucket",
        "next_bucket",
        "forecast_bucket",
        "distance_to_next_bucket",
        "forecast_above_current",
        "market_receiver_bucket",
        "market_receiver_yes",
        "next_yes_price",
        "next_no_price",
        "current_yes_price",
        "current_no_price",
        "paired_cost",
        "pre_print_status",
        "action",
        "reason",
        "pair_type",
        "quote_timestamp_utc",
        "event_url",
    ]
    write_csv(OUT_CSV, rows, fields)
    write_md(rows)
    print(OUT_CSV)
    print(OUT_MD)


if __name__ == "__main__":
    main()
