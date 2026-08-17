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
RUN_DATE = datetime.now().astimezone().date().isoformat()

LAUNCH_CSV = OUT / f"weather_live_launch_pack_{RUN_DATE}.csv"
CASE_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
CAPTURE_CSV = OUT / f"weather_execution_proof_capture_{RUN_DATE}.csv"

JOURNAL_CSV = OUT / "weather_scout_signal_journal.csv"
REPORT_CSV = OUT / f"weather_scout_scorecard_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_scout_scorecard_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_scout_scorecard_{RUN_DATE}.md"

MAX_SCOUT_PRICE = 0.35
MAX_SCOUT_FACT_AGE_MIN = 15.0
MAX_SCOUT_QUOTE_AGE_MIN = 5.0
MAX_SCOUT_BOOK_AGE_MIN = 4.0
MIN_BOOK_DEPTH_USD = 1.0

FIELDS = [
    "first_seen_utc",
    "last_seen_utc",
    "scout_key",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "entry_price",
    "entry_price_cents",
    "best_ask",
    "book_depth_usd",
    "fact_age_min",
    "quote_age_min",
    "book_age_min",
    "weather_core",
    "weather_alignment",
    "hunt_type",
    "launch_status",
    "scout_status",
    "outcome_status",
    "latest_bucket",
    "paper_pnl_per_1usd",
    "lesson",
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


def scout_key(row: dict[str, str]) -> str:
    return "|".join(
        [
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("side", "")).strip().upper(),
            str(row.get("bucket", "")).strip(),
        ]
    )


def capture_key(row: dict[str, str]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def scout_blockers(row: dict[str, str]) -> list[str]:
    blockers: list[str] = []
    status = str(row.get("launch_status", "") or "")
    hunt_type = str(row.get("hunt_type", "") or "").strip()
    joined_text = " ".join(
        str(row.get(key, "") or "")
        for key in ("hunt_type", "hunt_status", "blockers", "launch_blockers", "suggested_action")
    ).lower()
    if status not in {"OPERATOR_REVIEW_ONLY", "REFRESH_NOW_CANDIDATE", "BLOCKED_FOR_LIVE"}:
        blockers.append("not scout status")
    if hunt_type.startswith("source_review"):
        blockers.append("source-review")
    if any(
        token in joined_text
        for token in [
            "конфликт источников",
            "source-review",
            "нужен review",
            "погодные оговорки",
            "рынок не live",
            "факт не fresh",
            "fetch_failed",
            "missing token",
            "not enough",
            "weather/source conflict",
        ]
    ):
        blockers.append("dirty")
    if "нет сильного pre-print" in joined_text and "edge_acceleration" not in joined_text:
        blockers.append("weak preprint")
    if row.get("weather_alignment") == "conflict":
        blockers.append("weather conflict")
    if not (row.get("token_id") or "").strip():
        blockers.append("missing token")

    best_ask = fnum(row.get("best_ask"))
    signal_price = fnum(row.get("signal_price"))
    effective_price = best_ask if best_ask is not None else signal_price
    if effective_price is None or effective_price > MAX_SCOUT_PRICE:
        blockers.append("price")

    depth = fnum(row.get("book_depth_usd"))
    if depth is None or depth < MIN_BOOK_DEPTH_USD:
        blockers.append("depth")

    fact_age = fnum(row.get("fact_age_min"))
    if fact_age is None or fact_age > MAX_SCOUT_FACT_AGE_MIN:
        blockers.append("fact age")

    quote_age = fnum(row.get("quote_age_min"))
    if quote_age is None or quote_age > MAX_SCOUT_QUOTE_AGE_MIN:
        blockers.append("quote age")

    book_age = fnum(row.get("book_age_min"))
    if book_age is None or book_age > MAX_SCOUT_BOOK_AGE_MIN:
        blockers.append("book age")

    return blockers


def case_index() -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for row in read_csv(CASE_CSV):
        out[capture_key(row)] = row
    return out


def capture_index() -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for row in read_csv(CAPTURE_CSV):
        out[capture_key(row)] = row
    return out


def normalize_outcome(case: dict[str, str] | None, capture: dict[str, str] | None) -> tuple[str, str, str, str]:
    if capture and capture.get("capture_status") in {"ask_moved", "no_fill_depth"}:
        return ("price_moved", "", "", capture.get("reason", "цена/стакан ушли"))
    if not case:
        return ("open", "", "", "ждём исход")
    outcome = case.get("outcome_status", "")
    latest = case.get("latest_bucket", "")
    pnl = case.get("paper_pnl_per_1usd", "")
    lesson = case.get("lesson", "")
    if "win" in outcome:
        return ("win", latest, pnl, lesson)
    if "loss" in outcome:
        return ("loss", latest, pnl, lesson)
    if "open" in outcome or "target_printed_day_still_alive" in outcome:
        return ("open", latest, pnl, lesson)
    if "needs" in outcome:
        return ("needs_fact", latest, pnl, lesson)
    return (outcome or "review", latest, pnl, lesson)


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    now = now_utc()
    journal = {row.get("scout_key", ""): row for row in read_csv(JOURNAL_CSV) if row.get("scout_key")}
    cases = case_index()
    captures = capture_index()

    for row in read_csv(LAUNCH_CSV):
        if scout_blockers(row):
            continue
        key = scout_key(row)
        previous = journal.get(key, {})
        entry_price = row.get("best_ask") or row.get("signal_price") or previous.get("entry_price", "")
        journal[key] = {
            **previous,
            "first_seen_utc": previous.get("first_seen_utc") or now,
            "last_seen_utc": now,
            "scout_key": key,
            "city": row.get("city", ""),
            "station": row.get("station", ""),
            "date": row.get("date", ""),
            "side": row.get("side", ""),
            "bucket": row.get("bucket", ""),
            "entry_price": entry_price,
            "entry_price_cents": cents(entry_price),
            "best_ask": row.get("best_ask", ""),
            "book_depth_usd": row.get("book_depth_usd", ""),
            "fact_age_min": row.get("fact_age_min", ""),
            "quote_age_min": row.get("quote_age_min", ""),
            "book_age_min": row.get("book_age_min", ""),
            "weather_core": row.get("weather_core", ""),
            "weather_alignment": row.get("weather_alignment", ""),
            "hunt_type": row.get("hunt_type", ""),
            "launch_status": row.get("launch_status", ""),
            "event_url": row.get("event_url", ""),
        }

    rows: list[dict[str, Any]] = []
    for row in journal.values():
        key_tuple = capture_key(row)
        status, latest, pnl, lesson = normalize_outcome(cases.get(key_tuple), captures.get(key_tuple))
        row["scout_status"] = status
        row["outcome_status"] = (cases.get(key_tuple) or {}).get("outcome_status", "")
        row["latest_bucket"] = latest
        row["paper_pnl_per_1usd"] = pnl
        row["lesson"] = lesson
        rows.append(row)

    status_order = {"win": 0, "loss": 1, "open": 2, "needs_fact": 3, "price_moved": 4}
    rows.sort(
        key=lambda row: (
            status_order.get(str(row.get("scout_status")), 9),
            str(row.get("date", "")),
            str(row.get("city", "")),
        )
    )
    counts = Counter(str(row.get("scout_status", "")) for row in rows)
    summary = {
        "schema_version": 1,
        "generated_at_utc": now,
        "run_date": RUN_DATE,
        "total_scout": len(rows),
        "counts": dict(counts),
        "open": counts.get("open", 0),
        "win": counts.get("win", 0),
        "loss": counts.get("loss", 0),
        "price_moved": counts.get("price_moved", 0),
        "lesson": "SCOUT is a watch lane, not a money lane. Promote only after repeated clean wins.",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather SCOUT Scorecard - {RUN_DATE}",
        "",
        "SCOUT - это разведка. Это не READY и не команда покупать.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- total scout: `{summary['total_scout']}`",
        f"- win: `{summary['win']}`",
        f"- loss: `{summary['loss']}`",
        f"- open: `{summary['open']}`",
        f"- price moved: `{summary['price_moved']}`",
        "",
        "| Status | City | Side | Bucket | Entry | Latest | PnL/$1 | Lesson |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in rows[:40]:
        lines.append(
            "| {status} | {city} | {side} | {bucket} | {entry} | {latest} | {pnl} | {lesson} |".format(
                status=row.get("scout_status", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                entry=row.get("entry_price_cents", ""),
                latest=row.get("latest_bucket", ""),
                pnl=row.get("paper_pnl_per_1usd", ""),
                lesson=str(row.get("lesson", ""))[:140],
            )
        )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(JOURNAL_CSV, rows)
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
