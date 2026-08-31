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

PROFIT_OPS_CSV = OUT / f"weather_profit_ops_board_{RUN_DATE}.csv"
REPORT_CSV = OUT / f"weather_execution_proof_todo_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_execution_proof_todo_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_execution_proof_todo_{RUN_DATE}.md"

FIELDS = [
    "rank",
    "priority",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "price_cents",
    "execution_proof",
    "must_capture",
    "why",
    "event_url",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def fnum(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace("c", "").replace(",", "."))
    except ValueError:
        return None


def priority_for(row: dict[str, str]) -> int:
    price = fnum(row.get("price"))
    if row.get("verdict") == "PAPER_MATH_ONLY" and price is not None and price <= 0.002:
        return 1
    if row.get("execution_proof") == "missing_fill_depth" and price is not None and price <= 0.01:
        return 2
    if row.get("execution_proof") == "missing_fill_depth":
        return 3
    return 4


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in read_csv(PROFIT_OPS_CSV):
        execution = row.get("execution_proof", "")
        if execution not in {"missing_fill_depth", "no_price"}:
            continue
        price = fnum(row.get("price"))
        must_capture = [
            "yes/no token id",
            "best ask",
            "available size/depth",
            "snapshot time",
            "whether $1 could fill",
        ]
        if execution == "no_price":
            must_capture.insert(0, "live price")
        out.append(
            {
                "rank": row.get("rank", ""),
                "priority": priority_for(row),
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": row.get("side", ""),
                "bucket": row.get("bucket", ""),
                "price_cents": row.get("price_cents", ""),
                "execution_proof": execution,
                "must_capture": "; ".join(must_capture),
                "why": "без этого цена остаётся картинкой, а не проверяемой сделкой",
                "event_url": row.get("event_url", ""),
            }
        )
    out.sort(key=lambda row: (int(row["priority"]), int(row["rank"] or 999)))
    counts = Counter(str(row["execution_proof"]) for row in out)
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "todo_rows": len(out),
        "priority_1": sum(1 for row in out if row["priority"] == 1),
        "by_execution_proof": dict(counts),
        "main_rule": "no fill/depth proof means no visible profit and no money",
    }
    return out, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Execution Proof TODO - {RUN_DATE}",
        "",
        "Это список кейсов, где нужна проверка стакана. Без неё сигнал остаётся математикой, не сделкой.",
        "",
        "## Коротко",
        "",
        f"- всего задач: `{summary['todo_rows']}`",
        f"- срочных: `{summary['priority_1']}`",
        "- правило: `нет стакана/fill -> нет прибыли и нет денег`",
        "",
        "## Что Проверить",
        "",
        "| Priority | City | Bucket | Price | Missing | What to capture |",
        "|---:|---|---:|---:|---|---|",
    ]
    for row in rows[:30]:
        lines.append(
            "| {priority} | {city} | {bucket} | {price} | `{missing}` | {capture} |".format(
                priority=row["priority"],
                city=row["city"],
                bucket=row["bucket"],
                price=row["price_cents"],
                missing=row["execution_proof"],
                capture=row["must_capture"],
            )
        )
    lines.extend(
        [
            "",
            "## Как читать",
            "",
            "`PAPER_MATH_ONLY` может быть хорошей идеей, но пока мы не знаем, можно ли было купить. Нам нужен снимок стакана в момент сигнала.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_md(rows, summary)
    print(REPORT_MD)


if __name__ == "__main__":
    main()
