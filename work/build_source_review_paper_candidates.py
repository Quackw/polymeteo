#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from weather_csv_io import read_csv_snapshot, write_csv_atomic


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
BOARD_CSV = OUT / "weather_source_review_paper_candidates.csv"
BOARD_MD = OUT / f"weather_source_review_paper_candidates_{RUN_DATE}.md"
BOARD_JSON = OUT / f"weather_source_review_paper_candidates_{RUN_DATE}.json"


FIELDS = [
    "candidate_key",
    "first_seen_utc",
    "last_seen_utc",
    "station",
    "city",
    "date",
    "review_status",
    "paper_decision",
    "what_disagrees",
    "who_seems_right",
    "current_bucket",
    "next_bucket",
    "next_yes_price",
    "next_yes_cents",
    "current_no_price",
    "current_no_cents",
    "paired_cost",
    "paired_cost_cents",
    "weather_alignment",
    "audit_status",
    "weather_blockers",
    "observed_freshness_corrected",
    "source_lag_override_status",
    "source_lag_official_max_c",
    "source_lag_official_bucket",
    "quote_age_minutes",
    "reason",
    "event_url",
    "outcome_status",
    "outcome_note",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    return read_csv_snapshot(path)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    write_csv_atomic(path, rows, fieldnames=FIELDS, extrasaction="ignore")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing"):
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


def candidate_key(row: dict[str, str]) -> str:
    return "|".join(
        [
            row.get("station", ""),
            row.get("date", ""),
            row.get("preprint_status", ""),
            row.get("current_bucket", ""),
            row.get("next_bucket", ""),
        ]
    )


def is_source_review(row: dict[str, str]) -> bool:
    status = row.get("preprint_status", "")
    return status.startswith("source_review") or status == "source_lag_opportunity"


def what_disagrees(row: dict[str, str]) -> str:
    parts: list[str] = []
    if row.get("weather_alignment") == "conflict":
        parts.append("WU/live/forecast спорят")
    if row.get("audit_status") == "red":
        parts.append("красный погодный audit")
    if row.get("observed_freshness_corrected") not in {"", "fresh", "source_lag_override"}:
        parts.append("факт не свежий")
    if row.get("weather_blockers"):
        parts.append("погодные блокеры: " + row.get("weather_blockers", ""))
    if row.get("source_lag_override_status") == "source_lag_override":
        parts.append("есть source-lag override")
    return "; ".join(parts) or "source-review"


def who_seems_right(row: dict[str, str]) -> str:
    if row.get("source_lag_override_status") == "source_lag_override":
        return "официальный источник уже объясняет спор"
    if row.get("source_lag_official_bucket"):
        return "официальный bucket уже есть, нужна сверка цены"
    return "не выяснено"


def paper_decision(row: dict[str, str]) -> str:
    next_yes = fnum(row.get("next_yes_price"))
    quote_age = fnum(row.get("quote_age_minutes"))
    status = row.get("preprint_status", "")
    fresh_price = quote_age is None or quote_age <= 3
    if status == "source_lag_opportunity" and next_yes is not None and next_yes <= 0.45 and fresh_price:
        return "paper_trade_candidate_after_review"
    if next_yes is not None and next_yes <= 0.45 and fresh_price:
        return "review_then_possible_paper"
    return "lesson_or_wait"


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    seen_at = now_utc()
    pult_rows = read_csv(PULT_CSV)
    source_rows = [row for row in pult_rows if is_source_review(row)]
    current_source_keys = {candidate_key(row) for row in source_rows}
    existing = read_csv(BOARD_CSV)
    by_key = {row.get("candidate_key", ""): row for row in existing}

    for row in source_rows:
        key = candidate_key(row)
        current = by_key.get(key, {})
        merged = {
            **current,
            "candidate_key": key,
            "first_seen_utc": current.get("first_seen_utc") or seen_at,
            "last_seen_utc": seen_at,
            "station": row.get("station", ""),
            "city": row.get("city", ""),
            "date": row.get("date", ""),
            "review_status": row.get("preprint_status", ""),
            "paper_decision": paper_decision(row),
            "what_disagrees": what_disagrees(row),
            "who_seems_right": who_seems_right(row),
            "current_bucket": row.get("current_bucket", ""),
            "next_bucket": row.get("next_bucket", ""),
            "next_yes_price": row.get("next_yes_price", ""),
            "next_yes_cents": cents(row.get("next_yes_price", "")),
            "current_no_price": row.get("current_no_price", ""),
            "current_no_cents": cents(row.get("current_no_price", "")),
            "paired_cost": row.get("paired_cost", ""),
            "paired_cost_cents": cents(row.get("paired_cost", "")),
            "weather_alignment": row.get("weather_alignment", ""),
            "audit_status": row.get("audit_status", ""),
            "weather_blockers": row.get("weather_blockers", ""),
            "observed_freshness_corrected": row.get("observed_freshness_corrected", ""),
            "source_lag_override_status": row.get("source_lag_override_status", ""),
            "source_lag_official_max_c": row.get("source_lag_official_max_c", ""),
            "source_lag_official_bucket": row.get("source_lag_official_bucket", ""),
            "quote_age_minutes": row.get("quote_age_minutes", ""),
            "reason": row.get("reason", ""),
            "event_url": row.get("event_url", ""),
            "outcome_status": current.get("outcome_status") or "open_source_review",
            "outcome_note": current.get("outcome_note") or "",
        }
        by_key[key] = merged

    rows = list(by_key.values())
    for row in rows:
        if row.get("outcome_status") == "open_source_review" and row.get("candidate_key", "") not in current_source_keys:
            row["outcome_status"] = "inactive_source_review"
            row["outcome_note"] = "not present in current pult source-review; kept as history"

    latest_open_by_market: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.get("outcome_status") != "open_source_review":
            continue
        market_key = "|".join([row.get("station", ""), row.get("date", "")])
        current = latest_open_by_market.get(market_key)
        if current is None or (row.get("last_seen_utc") or "") >= (current.get("last_seen_utc") or ""):
            latest_open_by_market[market_key] = row

    for row in rows:
        if row.get("outcome_status") != "open_source_review":
            continue
        market_key = "|".join([row.get("station", ""), row.get("date", "")])
        if latest_open_by_market.get(market_key) is not row:
            row["outcome_status"] = "superseded_source_review"
            row["outcome_note"] = "replaced by newer source-review state for same city/date"

    rows.sort(
        key=lambda item: (item.get("outcome_status") or "", item.get("last_seen_utc") or ""),
        reverse=True,
    )
    open_rows = [row for row in rows if row.get("outcome_status") == "open_source_review"]
    meta = {
        "generated_at_utc": seen_at,
        "pult": str(PULT_CSV),
        "current_source_review_count": len(source_rows),
        "open_source_review_count": len(open_rows),
        "ledger_total": len(rows),
        "paper_trade_candidate_count": sum(
            1 for row in rows if row.get("paper_decision") == "paper_trade_candidate_after_review"
            and row.get("outcome_status") == "open_source_review"
        ),
    }
    return rows, meta


def write_md(rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    open_rows = [row for row in rows if row.get("outcome_status") == "open_source_review"]
    paper_candidates = [
        row
        for row in rows
        if row.get("paper_decision") == "paper_trade_candidate_after_review"
        and row.get("outcome_status") == "open_source_review"
    ]
    lines = [
        f"# Source Review Paper Candidates - {RUN_DATE}",
        "",
        "Доска для кейсов, где источник спорит, но спор может быть edge через задержку.",
        "",
        f"- generated UTC: `{meta.get('generated_at_utc')}`",
        f"- source-review сейчас: `{meta.get('current_source_review_count')}`",
        f"- открытых без дублей: `{meta.get('open_source_review_count')}`",
        f"- всего в журнале: `{meta.get('ledger_total')}`",
        f"- paper candidates after review: `{meta.get('paper_trade_candidate_count')}`",
        "",
        "## Открытые Source Review",
        "",
    ]
    if not open_rows:
        lines.append("Сейчас открытых source-review кандидатов нет.")
    else:
        lines.append("| Город | Статус | Спор | Кто прав | YES | NO | Решение |")
        lines.append("|---|---|---|---|---:|---:|---|")
        for row in open_rows[:30]:
            lines.append(
                "| {city} | `{status}` | {dispute} | {right} | {yes} | {no} | `{decision}` |".format(
                    city=row.get("city", ""),
                    status=row.get("review_status", ""),
                    dispute=row.get("what_disagrees", ""),
                    right=row.get("who_seems_right", ""),
                    yes=row.get("next_yes_cents", ""),
                    no=row.get("current_no_cents", ""),
                    decision=row.get("paper_decision", ""),
                )
            )

    lines.extend(["", "## Бумажная Сделка После Review", ""])
    if not paper_candidates:
        lines.append("Пока нет подтверждённых paper-кандидатов после source-review.")
    else:
        lines.append("| Город | Bucket | YES | Пара | Почему |")
        lines.append("|---|---:|---:|---:|---|")
        for row in paper_candidates[:20]:
            lines.append(
                "| {city} | {bucket} | {yes} | {pair} | {reason} |".format(
                    city=row.get("city", ""),
                    bucket=row.get("next_bucket", ""),
                    yes=row.get("next_yes_cents", ""),
                    pair=row.get("paired_cost_cents", ""),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- Source Review сам по себе не сделка.",
            "- Если официальный источник объяснил конфликт и цена ещё есть, это становится paper-кандидатом.",
            "- Если конфликт не объяснился, это lesson/reject.",
            "- Реальные деньги выключены.",
            "",
            "Файлы:",
            "",
            f"- `{BOARD_CSV}`",
            f"- `{BOARD_JSON}`",
        ]
    )
    BOARD_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, meta = build_rows()
    write_csv(BOARD_CSV, rows)
    write_json(BOARD_JSON, {"meta": meta, "rows": rows})
    write_md(rows, meta)
    print(BOARD_CSV)
    print(BOARD_MD)
    print(BOARD_JSON)


if __name__ == "__main__":
    main()
