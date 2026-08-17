#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
MONEY_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
HOT_CSV = OUT / f"weather_hot_city_watchlist_{RUN_DATE}.csv"
HOT_MD = OUT / f"weather_hot_city_watchlist_{RUN_DATE}.md"
HOT_JSON = OUT / f"weather_hot_city_watchlist_{RUN_DATE}.json"

MAX_HOT = 24
HOT_TTL_MINUTES = 20


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_dt().isoformat()


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing", "missing_for_current_day", "not_live_day"):
        return None
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number * 100:.2f}".rstrip("0").rstrip(".") + "c"


def overshoot_reason(row: dict[str, str]) -> str:
    forecast_gap = fnum(row.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market"))
    receiver = fnum(row.get("market_receiver_bucket"))
    next_bucket = fnum(row.get("next_bucket"))
    if receiver is not None and next_bucket is not None and receiver - next_bucket >= 2:
        return "рынок уже смотрит намного выше этого bucket"
    if remaining is not None and remaining >= 1.8:
        return "прогрев может перескочить выше ближайшего bucket"
    if forecast_gap is not None and forecast_gap >= 2.0:
        return "прогноз ведёт выше ближайшего bucket"
    return ""


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def hot_score(row: dict[str, str]) -> tuple[int, str]:
    timing = row.get("market_timing_status", "")
    official = row.get("official_source_status", "")
    freshness = row.get("observed_freshness_corrected", "")
    trust = row.get("trust_tier", "")
    audit_status = row.get("audit_status", "")
    alignment = row.get("weather_alignment", "")
    core = row.get("weather_core_direction", "")
    status = row.get("preprint_status", "")
    blockers = row.get("weather_blockers", "")
    distance = fnum(row.get("distance_to_next_bucket"))
    forecast_gap = fnum(row.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market"))
    next_yes = fnum(row.get("next_yes_price"))
    current_no = fnum(row.get("current_no_price"))
    pair = fnum(row.get("paired_cost"))
    quote_age = fnum(row.get("quote_age_minutes"))
    market_receiver = row.get("market_receiver_bucket", "")
    next_bucket = row.get("next_bucket", "")
    dirty_preprint_scout = status == "preprint_dirty_next_scout"
    source_review = status.startswith("source_review") or status == "source_lag_opportunity" or dirty_preprint_scout

    if timing != "open_window":
        return (0, "рынок не live")
    if audit_status == "red" or alignment == "conflict":
        if not source_review:
            return (0, "погодный конфликт требует source-review")
    if official != "confirmed" or (freshness != "fresh" and not source_review):
        return (0, "нет свежего официального факта")
    if trust == "T4_QUARANTINE":
        return (0, "город в карантине")
    if quote_age is not None and quote_age > 3:
        return (0, "цена старше 3 минут")
    if distance is None or next_yes is None:
        return (0, "нет расстояния или цены следующего bucket")
    if distance > 1.15:
        return (0, "далеко до следующего bucket")
    jump_reason = overshoot_reason(row)
    if jump_reason:
        return (0, jump_reason)
    if core not in {"heating_active", "stalling_watch", "stalling_avoid_upper"} and not dirty_preprint_scout:
        return (0, "ядро дня не горячее")

    score = 10
    reasons: list[str] = []

    if status.startswith("preprint_"):
        score += 100
        reasons.append("уже есть pre-print сигнал")
    if dirty_preprint_scout:
        score += 40
        reasons.append("грязный pre-print scout: держим быстро, но без READY")
    if source_review:
        score += 45
        reasons.append("source-review: конфликт не гасим, но деньги запрещены")
    if next_yes <= 0.20:
        score += 55
        reasons.append("YES next дешёвый")
    elif next_yes <= 0.45:
        score += 35
        reasons.append("YES next ещё не догнал")
    elif next_yes <= 0.65:
        score += 15
        reasons.append("YES next средний, но ещё живой")

    if distance <= 0.45:
        score += 35
        reasons.append("очень близко к bucket")
    elif distance <= 0.75:
        score += 25
        reasons.append("близко к bucket")
    else:
        score += 10
        reasons.append("рядом с bucket")

    if forecast_gap is not None and forecast_gap >= 0.45:
        score += 20
        reasons.append("прогноз давит вверх")
    if remaining is not None and 0 <= remaining <= 1.2:
        score += 10
        reasons.append("остаток прогрева в рабочей зоне")
    if core == "heating_active":
        score += 15
        reasons.append("прогрев активный")
    if current_no is not None and current_no <= 0.45:
        score += 15
        reasons.append("NO current может страховать")
    if pair is not None and pair <= 0.80:
        score += 15
        reasons.append("пара YES+NO не слишком дорогая")
    if market_receiver and next_bucket and market_receiver != next_bucket:
        score += 10
        reasons.append("рынок ещё не receiver next")
    if blockers:
        score -= 20
        reasons.append("есть погодные оговорки")
    if audit_status == "red" or alignment == "conflict":
        score -= 25
        reasons.append("источники спорят")

    if score < 45:
        return (0, "слишком слабый hot-score: " + ", ".join(reasons))
    return (score, ", ".join(reasons))


FIELDS = [
    "generated_at_utc",
    "hot_until_utc",
    "hot_rank",
    "hot_score",
    "hot_source",
    "station",
    "city",
    "date",
    "market_timing_status",
    "preprint_status",
    "current_bucket",
    "next_bucket",
    "distance_to_next_bucket",
    "forecast_above_current",
    "remaining_gain_market",
    "next_yes_price",
    "next_yes_cents",
    "current_no_price",
    "current_no_cents",
    "paired_cost",
    "paired_cost_cents",
    "weather_alignment",
    "audit_status",
    "weather_blockers",
    "weather_core_direction",
    "observed_age_minutes_corrected",
    "quote_age_minutes",
    "hot_reason",
    "event_url",
]


def build_hotlist() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    generated = now_dt()
    hot_until = (generated + timedelta(minutes=HOT_TTL_MINUTES)).isoformat()
    pult_rows = read_csv(PULT_CSV)
    money_rows = read_csv(MONEY_CSV)
    candidates: list[dict[str, Any]] = []
    rejected = Counter()
    seen_keys: set[tuple[str, str, str]] = set()

    def add_candidate(row: dict[str, Any]) -> None:
        key = (
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("next_bucket", "")).strip(),
        )
        if not key[0] or not key[1] or key in seen_keys:
            return
        seen_keys.add(key)
        candidates.append(row)

    for row in pult_rows:
        score, reason = hot_score(row)
        if score <= 0:
            rejected[reason] += 1
            continue
        add_candidate(
            {
                "generated_at_utc": generated.isoformat(),
                "hot_until_utc": hot_until,
                "hot_score": score,
                "hot_source": "preprint_pult",
                "station": row.get("station", ""),
                "city": row.get("city", ""),
                "date": row.get("date", ""),
                "market_timing_status": row.get("market_timing_status", ""),
                "preprint_status": row.get("preprint_status", ""),
                "current_bucket": row.get("current_bucket", ""),
                "next_bucket": row.get("next_bucket", ""),
                "distance_to_next_bucket": row.get("distance_to_next_bucket", ""),
                "forecast_above_current": row.get("forecast_above_current", ""),
                "remaining_gain_market": row.get("remaining_gain_market", ""),
                "next_yes_price": row.get("next_yes_price", ""),
                "next_yes_cents": cents(row.get("next_yes_price", "")),
                "current_no_price": row.get("current_no_price", ""),
                "current_no_cents": cents(row.get("current_no_price", "")),
                "paired_cost": row.get("paired_cost", ""),
                "paired_cost_cents": cents(row.get("paired_cost", "")),
                "weather_alignment": row.get("weather_alignment", ""),
                "audit_status": row.get("audit_status", ""),
                "weather_blockers": row.get("weather_blockers", ""),
                "weather_core_direction": row.get("weather_core_direction", ""),
                "observed_age_minutes_corrected": row.get("observed_age_minutes_corrected", ""),
                "quote_age_minutes": row.get("quote_age_minutes", ""),
                "hot_reason": reason,
                "event_url": row.get("event_url", ""),
            }
        )

    money_hot_count = 0
    for row in money_rows:
        status = str(row.get("hunt_status", "")).strip()
        if status not in {"MANUAL_$1_REVIEW", "WATCH_FAST"}:
            continue
        station = str(row.get("station", "")).strip().upper()
        date = str(row.get("date", "")).strip()
        if not station or not date:
            rejected["money-board row без station/date"] += 1
            continue
        price = fnum(row.get("price"))
        quote_age = fnum(row.get("quote_age_min"))
        stale_money_quote = quote_age is not None and quote_age > 5

        score = 260 if status == "MANUAL_$1_REVIEW" else 190
        if stale_money_quote:
            score -= 70
        if price is not None:
            if price <= 0.01:
                score += 45
            elif price <= 0.05:
                score += 30
            elif price <= 0.20:
                score += 15
        if status == "WATCH_FAST":
            score += 20

        money_hot_count += 1
        add_candidate(
            {
                "generated_at_utc": generated.isoformat(),
                "hot_until_utc": hot_until,
                "hot_score": score,
                "hot_source": "money_hunt_board",
                "station": station,
                "city": row.get("city", ""),
                "date": date,
                "market_timing_status": "money_hunt_watch",
                "preprint_status": status,
                "current_bucket": row.get("current_bucket", ""),
                "next_bucket": row.get("bucket", ""),
                "distance_to_next_bucket": "",
                "forecast_above_current": "",
                "remaining_gain_market": "",
                "next_yes_price": row.get("price", ""),
                "next_yes_cents": row.get("price_cents", "") or cents(row.get("price", "")),
                "current_no_price": "",
                "current_no_cents": "",
                "paired_cost": "",
                "paired_cost_cents": "",
                "weather_alignment": row.get("weather_alignment", ""),
                "audit_status": "",
                "weather_blockers": row.get("blockers", ""),
                "weather_core_direction": row.get("weather_core", ""),
                "observed_age_minutes_corrected": row.get("fact_age_min", ""),
                "quote_age_minutes": row.get("quote_age_min", ""),
                "hot_reason": (
                    f"{status}: {row.get('reason', '')}"
                    + ("; цена старая, задача hotlist — переснять стакан" if stale_money_quote else "")
                ),
                "event_url": row.get("event_url", ""),
            }
        )

    candidates.sort(key=lambda row: (-int(row["hot_score"]), str(row.get("city", ""))))
    hot = candidates[:MAX_HOT]
    for index, row in enumerate(hot, start=1):
        row["hot_rank"] = index

    meta = {
        "generated_at_utc": generated.isoformat(),
        "pult": str(PULT_CSV),
        "money_board": str(MONEY_CSV),
        "hot_count": len(hot),
        "candidate_count": len(candidates),
        "money_hot_count": money_hot_count,
        "max_hot": MAX_HOT,
        "hot_ttl_minutes": HOT_TTL_MINUTES,
        "rejected_top": dict(rejected.most_common(10)),
    }
    return hot, meta


def write_md(rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    lines = [
        f"# Hot City Watchlist - {RUN_DATE}",
        "",
        "Смысл: выбрать только горячие города для частой проверки. Реальных сделок нет.",
        "",
        f"- generated UTC: `{meta.get('generated_at_utc')}`",
        f"- hot cities: `{meta.get('hot_count')}` / max `{meta.get('max_hot')}`",
        f"- candidates before cap: `{meta.get('candidate_count')}`",
        f"- money-board hot candidates: `{meta.get('money_hot_count')}`",
        f"- hot TTL minutes: `{meta.get('hot_ttl_minutes')}`",
        "",
        "## Hotlist",
        "",
    ]
    if not rows:
        lines.append("Сейчас горячих городов нет. Частый режим должен быть idle.")
    else:
        lines.append("| # | Город | Сейчас | Next | YES | NO | Пара | Score | Почему |")
        lines.append("|---:|---|---:|---:|---:|---:|---:|---:|---|")
        for row in rows:
            lines.append(
                "| {rank} | {city} | {current} | {next_bucket} | {yes} | {no} | {pair} | {score} | {reason} |".format(
                    rank=row.get("hot_rank", ""),
                    city=row.get("city", ""),
                    current=row.get("current_bucket", ""),
                    next_bucket=row.get("next_bucket", ""),
                    yes=row.get("next_yes_cents", ""),
                    no=row.get("current_no_cents", ""),
                    pair=row.get("paired_cost_cents", ""),
                    score=row.get("hot_score", ""),
                    reason=row.get("hot_reason", ""),
                )
            )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- Если hotlist пустой, 20-секундный сторож почти не нагружает систему.",
            "- Если hotlist не пустой, частый режим обновляет рынок/пульт/closeout.",
            "- Конфликт не исчезает: он допускается только как source-review, без денег.",
            f"- Максимум {meta.get('max_hot')} городов одновременно.",
            "- Деньги выключены: только paper/watch.",
        ]
    )
    HOT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, meta = build_hotlist()
    write_csv(HOT_CSV, rows, FIELDS)
    write_json(HOT_JSON, {"meta": meta, "rows": rows})
    write_md(rows, meta)
    print(HOT_CSV)
    print(HOT_MD)
    print(HOT_JSON)


if __name__ == "__main__":
    main()
