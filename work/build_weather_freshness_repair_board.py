#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
DAY_STATE = Path("/Users/mac/Projects/polymeteo/data/day_state.json")
DAY_STATE_SHADOW = OUT / "weather_day_state_full_shadow.json"
RUN_DATE = datetime.now().astimezone().date().isoformat()

REPORT_CSV = OUT / f"weather_freshness_repair_board_{RUN_DATE}.csv"
REPORT_MD = OUT / f"weather_freshness_repair_board_{RUN_DATE}.md"
REPORT_JSON = OUT / f"weather_freshness_repair_board_{RUN_DATE}.json"


FIELDNAMES = [
    "priority",
    "repair_bucket",
    "station",
    "city",
    "date",
    "freshness",
    "observed_age_minutes",
    "pult_status",
    "market_timing_status",
    "weather_core_direction",
    "trust_tier",
    "audit_status",
    "audit_issue",
    "day_state_date",
    "last_good_metar_at",
    "last_good_metar_source",
    "metar_obs_dt",
    "metar_obs_age_min",
    "last_good_metar_raw",
    "repair_action",
    "why_it_matters",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def latest_file(pattern: str) -> Path:
    paths = sorted(OUT.glob(pattern), key=lambda p: p.stat().st_mtime)
    if not paths:
        raise FileNotFoundError(f"no files match {pattern}")
    return paths[-1]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDNAMES})


def as_float(value: Any) -> float | None:
    if value in (None, "", "not_live_day"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def station_key(row: dict[str, Any]) -> str:
    return str(row.get("station") or "").strip()


def load_day_state() -> dict[str, Any]:
    try:
        current = json.loads(DAY_STATE.read_text(encoding="utf-8")) if DAY_STATE.exists() else {}
    except json.JSONDecodeError:
        current = {}
    try:
        shadow = json.loads(DAY_STATE_SHADOW.read_text(encoding="utf-8")) if DAY_STATE_SHADOW.exists() else {}
    except json.JSONDecodeError:
        shadow = {}
    if isinstance(shadow, dict) and len(shadow) >= 40 and isinstance(current, dict) and len(current) < len(shadow):
        merged = dict(shadow)
        merged.update({str(station).upper(): row for station, row in current.items() if isinstance(row, dict)})
        return merged
    return current if isinstance(current, dict) else {}


def classify_repair(
    *,
    freshness: str,
    age: float | None,
    pult_status: str,
    audit_status: str,
    market_timing_status: str,
    day_info: dict[str, Any],
) -> tuple[str, int, str, str]:
    last_good_metar = day_info.get("last_good_metar")
    has_metar = isinstance(last_good_metar, dict) and bool(last_good_metar)
    metar_age = as_float(last_good_metar.get("obs_age_min") if has_metar else None)
    closeout = market_timing_status in {"after_market_end", "near_market_end"}

    if freshness in {"fresh", "source_lag_override"} and (age is None or age <= 35):
        if "source_review" in pult_status or audit_status == "red":
            return (
                "source_review_not_freshness",
                2,
                "не выкидывать; сверить WU/live/forecast и записать как source-review paper",
                "конфликт может быть edge, но не money-сигнал без проверки",
            )
        if freshness == "source_lag_override":
            return (
                "wu_official_fallback_ok",
                4,
                "не срочно; официальный WU уже дал факт, держать как watch",
                "WU fallback закрывает дыру live-факта, но это не money-сигнал",
            )
        return (
            "healthy_or_not_freshness_issue",
            5,
            "не чинить в этом списке",
            "город уже имеет свежий погодный факт",
        )

    if not has_metar or freshness in {"missing", ""}:
        priority = 1 if not closeout else 3
        return (
            "missing_live_fact",
            priority,
            "починить источник или маппинг станции; проверить WU/METAR fallback",
            "без live-факта система не видит реальную погоду",
        )

    if freshness == "historical_or_closed":
        if market_timing_status == "open_window":
            return (
                "wrongly_historical_on_open_market",
                1,
                "разобрать слой времени и источник: рынок live, а факт помечен как historical",
                "это может скрывать живой вход",
            )
        return (
            "closed_or_historical_ok",
            4,
            "не срочно; держать как закрытый день, но не пускать в деньги",
            "это не авария, если рынок уже после дедлайна",
        )

    if age is not None and age >= 60:
        priority = 1 if market_timing_status == "open_window" else 3
        return (
            "stale_station_feed",
            priority,
            "усилить источник: WU historical/official check, обновить collector, проверить station feed",
            "старый факт может дать ложный bucket",
        )

    if age is not None and age >= 35:
        priority = 2 if market_timing_status == "open_window" else 3
        return (
            "borderline_stale",
            priority,
            "держать на быстрых проверках; если не обновится, переводить в stale_station_feed",
            "на границе прогрева 35-45 минут уже опасно",
        )

    if "source_review" in pult_status or audit_status == "red":
        return (
            "source_review_not_freshness",
            2,
            "не выкидывать; сверить WU/live/forecast и записать как source-review paper",
            "конфликт может быть edge, но не money-сигнал без проверки",
        )

    return (
        "healthy_or_not_freshness_issue",
        5,
        "не чинить в этом списке",
        "город не похож на проблему свежести",
    )


def make_board() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    city_file = latest_file("weather_city_passports_*.csv")
    pult_file = latest_file("weather_live_preprint_pult_*.csv")
    audit_file = latest_file("weather_all_cities_conditions_audit_*.csv")
    day_state = load_day_state()

    pult_by_station = {station_key(row): row for row in read_csv(pult_file)}
    audit_by_station = {station_key(row): row for row in read_csv(audit_file)}

    rows: list[dict[str, Any]] = []
    for passport in read_csv(city_file):
        station = station_key(passport)
        if not station:
            continue

        pult = pult_by_station.get(station, {})
        audit = audit_by_station.get(station, {})
        day_info = day_state.get(station, {}) if isinstance(day_state, dict) else {}
        last_good_metar = day_info.get("last_good_metar") if isinstance(day_info, dict) else None
        last_good_metar = last_good_metar if isinstance(last_good_metar, dict) else {}

        freshness = (
            pult.get("observed_freshness_corrected")
            or passport.get("observed_freshness")
            or audit.get("observed_freshness")
            or ""
        )
        age = as_float(
            pult.get("observed_age_minutes_corrected")
            or passport.get("observed_age_minutes")
            or audit.get("observed_age_minutes")
        )
        pult_status = pult.get("preprint_status") or passport.get("decision") or ""
        audit_status = audit.get("audit_status") or passport.get("audit_status") or ""
        market_timing_status = (
            pult.get("market_timing_status")
            or audit.get("market_timing_status")
            or passport.get("market_price_status")
            or ""
        )

        repair_bucket, priority, repair_action, why = classify_repair(
            freshness=freshness,
            age=age,
            pult_status=pult_status,
            audit_status=audit_status,
            market_timing_status=market_timing_status,
            day_info=day_info if isinstance(day_info, dict) else {},
        )
        if station == "HKO" and repair_bucket == "missing_live_fact":
            repair_bucket = "hko_official_pending"
            priority = 2
            repair_action = "держать watch/source-review; HKO Daily Extract истина, аэропорт только support"
            why = "это не поломка маппинга: официальный HKO intraday не заменяется аэропортом"

        if repair_bucket == "healthy_or_not_freshness_issue":
            continue

        rows.append(
            {
                "priority": priority,
                "repair_bucket": repair_bucket,
                "station": station,
                "city": passport.get("city") or pult.get("city") or audit.get("city") or "",
                "date": passport.get("date") or pult.get("date") or audit.get("date") or RUN_DATE,
                "freshness": freshness,
                "observed_age_minutes": "" if age is None else round(age, 1),
                "pult_status": pult_status,
                "market_timing_status": market_timing_status,
                "weather_core_direction": (
                    pult.get("weather_core_direction")
                    or passport.get("weather_core_direction")
                    or audit.get("weather_core_direction")
                    or ""
                ),
                "trust_tier": passport.get("trust_tier") or pult.get("trust_tier") or "",
                "audit_status": audit_status,
                "audit_issue": audit.get("main_issue") or passport.get("audit_issue") or "",
                "day_state_date": day_info.get("date", "") if isinstance(day_info, dict) else "",
                "last_good_metar_at": day_info.get("last_good_metar_at", "") if isinstance(day_info, dict) else "",
                "last_good_metar_source": day_info.get("last_good_metar_source", "") if isinstance(day_info, dict) else "",
                "metar_obs_dt": last_good_metar.get("obs_dt", ""),
                "metar_obs_age_min": last_good_metar.get("obs_age_min", ""),
                "last_good_metar_raw": day_info.get("last_good_metar_raw", "") if isinstance(day_info, dict) else "",
                "repair_action": repair_action,
                "why_it_matters": why,
            }
        )

    rows.sort(
        key=lambda row: (
            int(row.get("priority") or 9),
            0 if row.get("market_timing_status") == "open_window" else 1,
            str(row.get("city") or ""),
        )
    )

    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "input_city_file": str(city_file),
        "input_pult_file": str(pult_file),
        "input_audit_file": str(audit_file),
        "input_day_state_file": str(DAY_STATE),
        "rows": len(rows),
        "priority_counts": dict(Counter(str(row["priority"]) for row in rows)),
        "repair_bucket_counts": dict(Counter(str(row["repair_bucket"]) for row in rows)),
        "market_timing_counts": dict(Counter(str(row["market_timing_status"]) for row in rows)),
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    priority_1 = [row for row in rows if int(row["priority"]) == 1]
    lines = [
        f"# Weather Freshness Repair Board - {RUN_DATE}",
        "",
        "Это список городов, где свежесть погоды может портить картину.",
        "Деньги здесь запрещены: это ремонтный список, не торговый сигнал.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- всего проблемных строк: `{summary['rows']}`",
        f"- срочный ремонт priority 1: `{len(priority_1)}`",
        f"- input city file: `{summary['input_city_file']}`",
        f"- input pult file: `{summary['input_pult_file']}`",
        "",
        "## Counts",
        "",
        f"- buckets: `{summary['repair_bucket_counts']}`",
        f"- timing: `{summary['market_timing_counts']}`",
        "",
        "## Сначала чинить",
        "",
        "| Priority | City | Station | Bucket | Freshness | Age | Timing | Action |",
        "|---:|---|---|---|---|---:|---|---|",
    ]
    for row in rows[:25]:
        lines.append(
            "| {priority} | {city} | `{station}` | {repair_bucket} | {freshness} | {age} | {timing} | {action} |".format(
                priority=row.get("priority", ""),
                city=row.get("city", ""),
                station=row.get("station", ""),
                repair_bucket=row.get("repair_bucket", ""),
                freshness=row.get("freshness", ""),
                age=row.get("observed_age_minutes", ""),
                timing=row.get("market_timing_status", ""),
                action=row.get("repair_action", ""),
            )
        )

    lines.extend(
        [
            "",
            "## Как читать",
            "",
            "- `missing_live_fact`: у города нет нормального live-факта.",
            "- `stale_station_feed`: факт есть, но он слишком старый.",
            "- `wrongly_historical_on_open_market`: рынок ещё живой, а погодный слой считает факт историческим.",
            "- `borderline_stale`: ещё не авария, но в окне прогрева уже опасно.",
            "- `source_review_not_freshness`: это не обязательно спор источников; это ручная сверка качества/WU/live/границы дня.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = make_board()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({**summary, "items": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
