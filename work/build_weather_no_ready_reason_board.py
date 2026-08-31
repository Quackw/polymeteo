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
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"

REPORT_CSV = OUT / f"weather_no_ready_reason_board_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_no_ready_reason_board_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_no_ready_reason_board_{RUN_DATE}.md"

FIELDS = [
    "priority",
    "first_failed_link",
    "hunt_status",
    "hunt_type",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "price_cents",
    "current_bucket",
    "fact_age_min",
    "quote_age_min",
    "weather_core",
    "weather_alignment",
    "pult_status",
    "market_timing_status",
    "reason",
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


def pult_index() -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in read_csv(PULT_CSV):
        key = (row.get("station", "").strip().upper(), row.get("date", "").strip())
        if key != ("", ""):
            out[key] = row
    return out


def classify(row: dict[str, str], pult: dict[str, str]) -> tuple[int, str, str]:
    reason = " ".join(
        [
            row.get("reason", ""),
            row.get("blockers", ""),
            pult.get("preprint_status", ""),
            pult.get("reason", ""),
        ]
    ).lower()
    timing = pult.get("market_timing_status", "")

    if row.get("hunt_status") in {"READY", "MANUAL_$1_REVIEW"}:
        return (0, "ready_or_manual", "уже кандидат, не причина невхода")
    if "overshot_guard" in reason or "выше цели" in reason or "перескочить выше" in reason:
        return (1, "overshot_or_jump_risk", "не брать нижний exact YES; смотреть следующий bucket/NO")
    if "рынок не live" in reason or timing in {"near_market_end", "after_market_end", "before_market_day"}:
        return (2, "not_live_window", "оставить paper/watch; деньги только в open live window")
    if "факт должен быть свежее" in reason or "факт старше" in reason or "fact_age" in reason:
        return (3, "stale_weather_fact", "ускорить weather/source refresh для hot rows")
    if "цена не свежая" in reason or "quote" in reason and "age" in reason:
        return (4, "stale_quote", "снимать стакан в момент появления watch")
    if "best ask уже не совпадает" in reason or "цена уже уехала" in reason:
        return (5, "price_moved_before_proof", "это missed edge, не сделка")
    if "source-lag" in reason or "source-review" in reason or "override" in reason:
        return (6, "source_review_needed", "быстро закрыть source-review в paper/reject")
    if "нет сильного pre-print" in reason or "no_preprint" in reason:
        return (7, "weak_preprint", "учить pre-print timing, не включать деньги")
    if "нет цены" in reason or "no_next_price" in reason:
        return (8, "missing_price", "обновить topology/quotes")
    if row.get("hunt_status") == "NO_TRADE":
        return (9, "weak_or_blocked_edge", "оставить вне денег")
    return (10, "watch_not_ready", "держать в стороже, но не считать READY")


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pult_by_key = pult_index()
    rows: list[dict[str, Any]] = []
    for money in read_csv(MONEY_CSV):
        pult = pult_by_key.get((money.get("station", "").strip().upper(), money.get("date", "").strip()), {})
        priority, failed_link, next_action = classify(money, pult)
        rows.append(
            {
                "priority": priority,
                "first_failed_link": failed_link,
                "hunt_status": money.get("hunt_status", ""),
                "hunt_type": money.get("hunt_type", ""),
                "city": money.get("city", ""),
                "station": money.get("station", ""),
                "date": money.get("date", ""),
                "side": money.get("side", ""),
                "bucket": money.get("bucket", ""),
                "price_cents": money.get("price_cents", ""),
                "current_bucket": money.get("current_bucket", ""),
                "fact_age_min": money.get("fact_age_min", ""),
                "quote_age_min": money.get("quote_age_min", ""),
                "weather_core": money.get("weather_core", ""),
                "weather_alignment": money.get("weather_alignment", ""),
                "pult_status": pult.get("preprint_status", ""),
                "market_timing_status": pult.get("market_timing_status", ""),
                "reason": money.get("reason", ""),
                "next_action": next_action,
                "event_url": money.get("event_url", ""),
            }
        )
    rows.sort(key=lambda item: (int(item.get("priority") or 99), item.get("city", "")))
    counts = Counter(str(row.get("first_failed_link", "")) for row in rows)
    status_counts = Counter(str(row.get("hunt_status", "")) for row in rows)
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "rows": len(rows),
        "first_failed_link_counts": dict(counts),
        "hunt_status_counts": dict(status_counts),
        "ready_or_manual": status_counts.get("READY", 0) + status_counts.get("MANUAL_$1_REVIEW", 0),
        "rule": "Diagnostic only. Explains why money_hunt rows are not READY; does not change filters or orders.",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather No-READY Reason Board - {RUN_DATE}",
        "",
        "Отвечает на вопрос: почему кандидат не стал READY. Это диагностика, не торговая логика.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- rows: `{summary['rows']}`",
        f"- READY/MANUAL: `{summary['ready_or_manual']}`",
        f"- first failed link: `{summary['first_failed_link_counts']}`",
        "",
        "| P | Failed link | Status | Type | City | Side | Bucket | Price | Fact age | Quote age | Timing | Why |",
        "|---:|---|---|---|---|---|---:|---:|---:|---:|---|---|",
    ]
    for row in rows[:40]:
        lines.append(
            "| {priority} | `{failed}` | `{status}` | `{typ}` | {city} | {side} | {bucket} | {price} | {fact} | {quote} | `{timing}` | {why} |".format(
                priority=row.get("priority", ""),
                failed=row.get("first_failed_link", ""),
                status=row.get("hunt_status", ""),
                typ=row.get("hunt_type", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                price=row.get("price_cents", ""),
                fact=row.get("fact_age_min", ""),
                quote=row.get("quote_age_min", ""),
                timing=row.get("market_timing_status", ""),
                why=row.get("reason", ""),
            )
        )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
