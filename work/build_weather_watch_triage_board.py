#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

MONEY_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
PROFIT_CSV = OUT / f"weather_profit_ops_board_{RUN_DATE}.csv"
HARVEST_CSV = OUT / f"weather_paper_harvest_board_{RUN_DATE}.csv"
REPAIR_CSV = OUT / f"weather_freshness_repair_board_{RUN_DATE}.csv"
SOURCE_REVIEW_CSV = OUT / "weather_source_review_paper_candidates.csv"

REPORT_CSV = OUT / f"weather_watch_triage_board_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_watch_triage_board_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_watch_triage_board_{RUN_DATE}.md"

FIELDS = [
    "priority",
    "triage_status",
    "source",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "price_cents",
    "execution_proof",
    "weather_status",
    "market_status",
    "why",
    "next_action",
    "event_url",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing"):
        return None
    try:
        return float(str(value).replace("c", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.3f}".rstrip("0").rstrip(".") + "c"


def impossible_dying_level_fact(row: dict[str, str]) -> str:
    reason = row.get("reason", "")
    if "Dying-Level NO" not in reason or "факт " not in reason:
        return ""
    try:
        fact_text = reason.split("факт ", 1)[1].split(" ", 1)[0].replace(",", ".")
        fact = float(fact_text)
    except (IndexError, ValueError):
        return ""
    station = row.get("station", "").upper()
    city = row.get("city", "")
    is_us_f = station.startswith("K") or "🇺🇸" in city
    if is_us_f and (fact < -40 or fact > 130):
        return f"невозможный погодный факт {fact:g}F"
    if not is_us_f and (fact < -40 or fact > 60):
        return f"невозможный погодный факт {fact:g}C"
    return ""


def key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def add(out: list[dict[str, Any]], seen: set[tuple[str, str, str, str]], row: dict[str, Any]) -> None:
    row_key = key(row)
    if row_key == ("", "", "", "") or row_key in seen:
        return
    seen.add(row_key)
    out.append(row)


def status_from_proof(proof: str, reason: str, outcome: str = "") -> tuple[int, str, str]:
    text = f"{proof} {reason} {outcome}".lower()
    if proof == "fill_depth_ok":
        if "рынок не live" in text or "нет сильного pre-print" in text:
            return (
                2,
                "EXECUTION_PROOF_WATCH",
                "стакан доказан, но edge ещё нет; вести наблюдение, не считать прибылью",
            )
        if "open" in outcome:
            return (1, "PAPER_WITH_PROOF_OPEN", "вести до исхода; денег без ручного go/no-go нет")
        return (1, "PAPER_WITH_PROOF", "вести как доказанный paper")
    if "ask_moved" in text:
        return (5, "REJECT_PRICE_MOVED", "закрыть как урок: цена убежала")
    if "stale_orderbook" in text or "missing_fill_depth" in text or "missing_depth" in text:
        return (2, "RECAPTURE_ORDERBOOK", "срочно переснять стакан или отбраковать")
    if "blocked_by" in text or "watch_no_money" in text:
        return (5, "REJECT_GUARD", "не считать сделкой")
    if "noncanonical" in text:
        return (4, "LESSON_ONLY", "оставить как урок, не сделка")
    return (3, "REVIEW_NEEDED", "разобрать вручную/источниками")


def from_profit(row: dict[str, str]) -> dict[str, Any]:
    proof = row.get("execution_proof", "")
    reason = row.get("reason", "")
    priority, triage, action = status_from_proof(proof, reason)
    bad_fact = impossible_dying_level_fact(row)
    if bad_fact:
        priority, triage, action = (5, "REJECT_BAD_WEATHER_VALUE", "убрать из paper: " + bad_fact)
    if row.get("verdict") == "WATCH_NO_MONEY":
        priority, triage, action = (5, "WATCH_NO_MONEY", "наблюдать, но не считать сделкой")
    return {
        "priority": priority,
        "triage_status": triage,
        "source": f"profit:{row.get('lane', '')}",
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": row.get("side", ""),
        "bucket": row.get("bucket", ""),
        "price_cents": row.get("price_cents", ""),
        "execution_proof": proof,
        "weather_status": row.get("weather", ""),
        "market_status": row.get("market", ""),
        "why": reason,
        "next_action": action,
        "event_url": row.get("event_url", ""),
    }


def from_harvest(row: dict[str, str]) -> dict[str, Any]:
    proof = row.get("execution_proof", "")
    reason = row.get("reason", "")
    priority, triage, action = status_from_proof(proof, reason, row.get("outcome_status", ""))
    bad_fact = impossible_dying_level_fact(row)
    if bad_fact:
        priority, triage, action = (5, "REJECT_BAD_WEATHER_VALUE", "убрать из paper: " + bad_fact)
    return {
        "priority": priority,
        "triage_status": triage,
        "source": f"harvest:{row.get('source_board', '')}",
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": row.get("side", ""),
        "bucket": row.get("bucket", ""),
        "price_cents": row.get("price_cents", ""),
        "execution_proof": proof,
        "weather_status": row.get("outcome_status", ""),
        "market_status": row.get("paper_status", ""),
        "why": reason,
        "next_action": action,
        "event_url": row.get("event_url", ""),
    }


def from_money(row: dict[str, str]) -> dict[str, Any]:
    quote_age = fnum(row.get("quote_age_min"))
    price = fnum(row.get("price"))
    reason = row.get("reason", "")
    if row.get("hunt_status") == "MANUAL_$1_REVIEW":
        priority, triage, action = (1, "MANUAL_REVIEW_NOW", "показать Тони; снять стакан; без автоордера")
    elif quote_age is not None and quote_age > 3:
        priority, triage, action = (2, "REFRESH_PRICE", "обновить цену и стакан")
    elif price is not None and price <= 0.02:
        priority, triage, action = (2, "WATCH_CHEAP", "держать в hot и переснимать стакан")
    elif "рынок не live" in reason:
        priority, triage, action = (4, "WAIT_NOT_LIVE", "не брать; ждать live/закрытие исхода")
    else:
        priority, triage, action = (3, "WATCH_REVIEW", "держать в наблюдении")
    return {
        "priority": priority,
        "triage_status": triage,
        "source": f"money:{row.get('hunt_type', '')}",
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": row.get("side", ""),
        "bucket": row.get("bucket", ""),
        "price_cents": row.get("price_cents", "") or cents(row.get("price")),
        "execution_proof": "",
        "weather_status": f"{row.get('weather_core', '')}; {row.get('weather_alignment', '')}",
        "market_status": f"{row.get('hunt_status', '')}; quote age {row.get('quote_age_min', '')}m",
        "why": reason,
        "next_action": action,
        "event_url": row.get("event_url", ""),
    }


def source_review_status(row: dict[str, str]) -> tuple[int, str, str]:
    status = row.get("outcome_status", "")
    next_yes = fnum(row.get("next_yes_price"))
    quote_age = fnum(row.get("quote_age_minutes"))
    decision = row.get("paper_decision", "")
    if status != "open_source_review":
        return (6, "SOURCE_REVIEW_HISTORY", "оставить как историю")
    if next_yes is None:
        return (3, "SOURCE_REVIEW_REPAIR_WEATHER", "нет живой цены; сначала сверить WU/live/forecast")
    if quote_age is not None and quote_age > 2:
        return (2, "SOURCE_REVIEW_RECAPTURE_PRICE", "срочно обновить цену/стакан; старая цена не считается paper")
    if next_yes <= 0.45 and decision in {"paper_trade_candidate_after_review", "review_then_possible_paper"}:
        return (2, "SOURCE_REVIEW_PRICE_CHECK", "цена живая: проверить WU/live/forecast и решить paper или reject")
    if next_yes <= 0.45:
        return (3, "SOURCE_REVIEW_WEATHER_ONLY", "цена есть, но сначала нужен погодный source-check")
    return (5, "SOURCE_REVIEW_REJECT_PRICE", "цена уже не даёт edge; оставить как урок")


def from_repair(row: dict[str, str], source_match: dict[str, str] | None = None) -> dict[str, Any]:
    priority = 3
    triage = "REPAIR_SOURCE_REVIEW"
    action = row.get("repair_action", "")
    price_cents = ""
    side = ""
    bucket = ""
    event_url = ""
    why = row.get("why_it_matters", "")

    trust = row.get("trust_tier", "")
    repair_bucket = row.get("repair_bucket", "")
    audit_issue = row.get("audit_issue", "")
    if trust == "T4_QUARANTINE":
        priority, triage, action = (
            5,
            "SOURCE_REVIEW_REJECT_WEATHER",
            "город в карантине источника; не считать paper до ремонта станции",
        )
    elif repair_bucket == "borderline_stale":
        priority, triage, action = (2, "SOURCE_REVIEW_RECAPTURE_WEATHER", "срочно обновить погодный факт")
    elif source_match:
        priority, triage, action = source_review_status(source_match)
        side = "BUY YES"
        bucket = source_match.get("next_bucket", "")
        price_cents = source_match.get("next_yes_cents", "")
        event_url = source_match.get("event_url", "")
        why = source_match.get("reason", "") or why
        if triage == "SOURCE_REVIEW_WEATHER_ONLY" and ("TSRA" in audit_issue or "SHRA" in audit_issue):
            priority, triage, action = (
                5,
                "SOURCE_REVIEW_REJECT_WEATHER",
                "погодные явления ломают чистый сигнал; оставить как урок",
            )
    else:
        priority, triage, action = (
            3,
            "SOURCE_REVIEW_REPAIR_WEATHER",
            "нет живой цены/кандидата; чинить погодный источник, не считать paper",
        )

    return {
        "priority": priority,
        "triage_status": triage,
        "source": f"repair:{row.get('repair_bucket', '')}",
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": side,
        "bucket": bucket,
        "price_cents": price_cents,
        "execution_proof": "",
        "weather_status": f"{row.get('freshness', '')}; {row.get('audit_status', '')}",
        "market_status": row.get("market_timing_status", ""),
        "why": why,
        "next_action": action,
        "event_url": event_url,
    }


def from_source_review(row: dict[str, str]) -> dict[str, Any]:
    priority, triage, action = source_review_status(row)
    return {
        "priority": priority,
        "triage_status": triage,
        "source": "source_review",
        "city": row.get("city", ""),
        "station": row.get("station", ""),
        "date": row.get("date", ""),
        "side": "BUY YES",
        "bucket": row.get("next_bucket", ""),
        "price_cents": row.get("next_yes_cents", ""),
        "execution_proof": "",
        "weather_status": f"{row.get('weather_alignment', '')}; {row.get('audit_status', '')}",
        "market_status": f"quote age {row.get('quote_age_minutes', '')}m",
        "why": row.get("reason", ""),
        "next_action": action,
        "event_url": row.get("event_url", ""),
    }


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    source_review_rows = read_csv(SOURCE_REVIEW_CSV)
    source_by_market: dict[tuple[str, str], dict[str, str]] = {}
    for row in source_review_rows:
        if row.get("outcome_status") != "open_source_review":
            continue
        market_key = (row.get("station", "").strip().upper(), row.get("date", "").strip())
        current = source_by_market.get(market_key)
        if current is None or row.get("last_seen_utc", "") >= current.get("last_seen_utc", ""):
            source_by_market[market_key] = row

    for row in read_csv(HARVEST_CSV):
        add(rows, seen, from_harvest(row))
    for row in read_csv(PROFIT_CSV):
        add(rows, seen, from_profit(row))
    for row in read_csv(MONEY_CSV):
        if row.get("hunt_status") in {"MANUAL_$1_REVIEW", "WATCH_FAST"}:
            add(rows, seen, from_money(row))
    for row in source_review_rows:
        if row.get("outcome_status") == "open_source_review":
            add(rows, seen, from_source_review(row))
    for row in read_csv(REPAIR_CSV):
        if row.get("priority") in {"1", "2"}:
            market_key = (row.get("station", "").strip().upper(), row.get("date", "").strip())
            add(rows, seen, from_repair(row, source_by_market.get(market_key)))

    rows.sort(key=lambda item: (int(item.get("priority") or 9), str(item.get("triage_status", "")), str(item.get("city", ""))))
    counts = Counter(row["triage_status"] for row in rows)
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "rows": len(rows),
        "counts": dict(counts),
        "urgent_count": sum(1 for row in rows if int(row.get("priority") or 9) <= 2),
        "policy": "triage only; no orders",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Watch Triage Board - {RUN_DATE}",
        "",
        "Задача этой доски: быстро решить судьбу WATCH/source-review строк.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- rows: `{summary['rows']}`",
        f"- urgent: `{summary['urgent_count']}`",
        f"- counts: `{summary['counts']}`",
        "",
        "## Очередь",
        "",
        "| P | Статус | Город | Side | Bucket | Цена | Исполнение | Что делать |",
        "|---:|---|---|---|---:|---:|---|---|",
    ]
    for row in rows[:35]:
        lines.append(
            "| {p} | `{status}` | {city} | {side} | {bucket} | {price} | {proof} | {action} |".format(
                p=row.get("priority", ""),
                status=row.get("triage_status", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                price=row.get("price_cents", ""),
                proof=row.get("execution_proof", ""),
                action=row.get("next_action", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- `PAPER_WITH_PROOF_OPEN`: вести до исхода.",
            "- `EXECUTION_PROOF_WATCH`: стакан есть, но edge ещё не доказан.",
            "- `RECAPTURE_ORDERBOOK`: срочно переснять стакан.",
            "- `REJECT_PRICE_MOVED`: цена ушла, не считать сделкой.",
            "- `REPAIR_SOURCE_REVIEW`: чинить/сверять погодный источник.",
            "- `SOURCE_REVIEW_PRICE_CHECK`: конфликт может быть edge, но нужен свежий стакан.",
            "- `SOURCE_REVIEW_RECAPTURE_PRICE`: конфликт интересный, но цена устарела.",
            "- `SOURCE_REVIEW_REJECT_PRICE`: source-review есть, но цена уже плохая.",
            "- `SOURCE_REVIEW_REJECT_WEATHER`: погода слишком грязная для paper.",
            "- `SOURCE_REVIEW_RECAPTURE_WEATHER`: нужно срочно обновить погодный факт.",
            "- `SOURCE_REVIEW_REPAIR_WEATHER`: нет живой цены, сначала ремонт источника.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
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
