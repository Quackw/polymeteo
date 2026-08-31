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

TRIAGE_CSV = OUT / f"weather_watch_triage_board_{RUN_DATE}.csv"
PROFIT_CSV = OUT / f"weather_profit_ops_board_{RUN_DATE}.csv"
CAPTURE_CSV = OUT / f"weather_execution_proof_capture_{RUN_DATE}.csv"

REPORT_CSV = OUT / f"weather_missed_edge_board_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_missed_edge_board_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_missed_edge_board_{RUN_DATE}.md"

FIELDS = [
    "priority",
    "miss_type",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "signal_price_cents",
    "latest_best_ask_cents",
    "lane",
    "execution_proof",
    "why_missed",
    "fix",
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
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace("c", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number * 100:.3f}".rstrip("0").rstrip(".") + "c"


def key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def latest_capture_index() -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for row in read_csv(CAPTURE_CSV):
        row_key = key(row)
        if row_key != ("", "", "", ""):
            out[row_key] = row
    return out


def classify(row: dict[str, str]) -> tuple[int, str, str]:
    proof = row.get("execution_proof", "")
    why = row.get("reason", "") or row.get("why", "")
    lane = row.get("lane", "") or row.get("source", "")
    if proof == "ask_moved" or "best ask уже не совпадает" in why:
        return (
            1 if "source_lag" in lane else 2,
            "price_moved",
            "снимать стакан в том же цикле, где появился source-lag/NO сигнал",
        )
    if proof == "stale_orderbook_proof" or "стакан устарел" in why:
        return (
            1,
            "stale_orderbook",
            "переснимать стакан каждые 20-30 секунд, пока сигнал живой",
        )
    if "OVERSHOT_GUARD" in why or proof == "blocked_by_overshot_guard":
        return (
            2,
            "overshot_guard",
            "после перескока старый YES не брать; переводить в NO/следующий bucket review",
        )
    return (
        3,
        "review_miss",
        "разобрать вручную и решить: paper, reject или новый паттерн",
    )


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    capture_by_key = latest_capture_index()
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()

    for source_row in read_csv(PROFIT_CSV):
        proof = source_row.get("execution_proof", "")
        why = source_row.get("reason", "")
        if proof not in {"ask_moved", "stale_orderbook_proof", "blocked_by_overshot_guard"} and "best ask уже не совпадает" not in why:
            continue
        row_key = key(source_row)
        if row_key in seen:
            continue
        seen.add(row_key)
        capture = capture_by_key.get(row_key, {})
        priority, miss_type, fix = classify(source_row)
        rows.append(
            {
                "priority": priority,
                "miss_type": miss_type,
                "city": source_row.get("city", ""),
                "station": source_row.get("station", ""),
                "date": source_row.get("date", ""),
                "side": source_row.get("side", ""),
                "bucket": source_row.get("bucket", ""),
                "signal_price_cents": source_row.get("price_cents", ""),
                "latest_best_ask_cents": cents(capture.get("best_ask", "")),
                "lane": source_row.get("lane", ""),
                "execution_proof": proof,
                "why_missed": why,
                "fix": fix,
                "event_url": source_row.get("event_url", ""),
            }
        )

    for triage_row in read_csv(TRIAGE_CSV):
        if triage_row.get("triage_status") not in {"REJECT_PRICE_MOVED", "RECAPTURE_ORDERBOOK", "WATCH_NO_MONEY"}:
            continue
        row_key = key(triage_row)
        if row_key in seen:
            continue
        seen.add(row_key)
        capture = capture_by_key.get(row_key, {})
        priority, miss_type, fix = classify(
            {
                "execution_proof": triage_row.get("execution_proof", ""),
                "reason": triage_row.get("why", ""),
                "lane": triage_row.get("source", ""),
            }
        )
        rows.append(
            {
                "priority": priority,
                "miss_type": miss_type,
                "city": triage_row.get("city", ""),
                "station": triage_row.get("station", ""),
                "date": triage_row.get("date", ""),
                "side": triage_row.get("side", ""),
                "bucket": triage_row.get("bucket", ""),
                "signal_price_cents": triage_row.get("price_cents", ""),
                "latest_best_ask_cents": cents(capture.get("best_ask", "")),
                "lane": triage_row.get("source", ""),
                "execution_proof": triage_row.get("execution_proof", ""),
                "why_missed": triage_row.get("why", ""),
                "fix": fix,
                "event_url": triage_row.get("event_url", ""),
            }
        )

    rows.sort(key=lambda row: (int(row.get("priority") or 9), row.get("miss_type", ""), row.get("city", "")))
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "rows": len(rows),
        "by_miss_type": dict(Counter(str(row.get("miss_type", "")) for row in rows)),
        "source_lag_misses": sum(1 for row in rows if "source_lag" in str(row.get("lane", ""))),
        "rule": "missed edge is not PnL; it is proof that speed/orderbook timing needs improvement",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Missed Edge Board - {RUN_DATE}",
        "",
        "Это не прибыль и не убыток. Это список мест, где идея была, но вход уже нельзя честно засчитать.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- missed rows: `{summary['rows']}`",
        f"- by type: `{summary['by_miss_type']}`",
        f"- source-lag misses: `{summary['source_lag_misses']}`",
        "",
        "## Главное",
        "",
        "| P | Type | City | Side | Bucket | Signal | Latest ask | Lane | Fix |",
        "|---:|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in rows[:30]:
        lines.append(
            "| {p} | {t} | {city} | {side} | {bucket} | {signal} | {ask} | {lane} | {fix} |".format(
                p=row.get("priority", ""),
                t=row.get("miss_type", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                signal=row.get("signal_price_cents", ""),
                ask=row.get("latest_best_ask_cents", ""),
                lane=row.get("lane", ""),
                fix=row.get("fix", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- `price_moved`: цена уже ушла от цены сигнала.",
            "- `stale_orderbook`: стакан был, но устарел.",
            "- `overshot_guard`: старый YES уже поздно брать, надо смотреть NO или следующий bucket.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({**summary, "rows_detail": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
