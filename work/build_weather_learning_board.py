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

CASE_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
PROOF_CSV = OUT / f"weather_execution_proof_scorecard_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_learning_board_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_learning_board_{RUN_DATE}.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def is_win(row: dict[str, str]) -> bool:
    return row.get("outcome_status") == "provisional_win"


def is_loss(row: dict[str, str]) -> bool:
    return row.get("outcome_status") == "provisional_loss_overshot"


def pick(rows: list[dict[str, str]], *, status: str, limit: int = 8) -> list[dict[str, str]]:
    return [row for row in rows if row.get("outcome_status") == status][:limit]


def main() -> None:
    case_rows = read_csv(CASE_CSV)
    proof_rows = read_csv(PROOF_CSV)
    proof_counts = Counter(row.get("status_group", "") for row in proof_rows)
    case_counts = Counter(row.get("outcome_status", "") for row in case_rows)

    proof_wins = [row for row in proof_rows if row.get("status_group") == "proof_win"]
    proof_losses = [row for row in proof_rows if row.get("status_group") == "proof_loss"]
    source_lag_losses = [
        row
        for row in case_rows
        if row.get("lane") == "source_lag_wu_shift" and is_loss(row)
    ]
    range_wins = [
        row
        for row in case_rows
        if is_win(row) and str(row.get("bucket", "")).startswith("≤")
    ]
    exact_losses = [
        row
        for row in case_rows
        if is_loss(row) and not str(row.get("bucket", "")).startswith("≤")
    ]

    payload: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "case_counts": dict(case_counts),
        "proof_counts": dict(proof_counts),
        "proof_wins": len(proof_wins),
        "proof_losses": len(proof_losses),
        "source_lag_losses": len(source_lag_losses),
        "range_wins": len(range_wins),
        "exact_losses": len(exact_losses),
    }
    REPORT_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    lines = [
        f"# Weather Learning Board - {RUN_DATE}",
        "",
        "Учебная доска: что система поняла из сегодняшних win/loss.",
        "",
        f"- generated UTC: `{payload['generated_at_utc']}`",
        f"- proof win/loss: `{len(proof_wins)}/{len(proof_losses)}`",
        f"- все исходы: `{dict(case_counts)}`",
        f"- source-lag overshot losses: `{len(source_lag_losses)}`",
        f"- range/under wins: `{len(range_wins)}`",
        f"- exact overshot losses: `{len(exact_losses)}`",
        "",
        "## Что Сработало",
        "",
        "| City | Bucket | Entry | Exec | Latest | Lesson |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for row in proof_wins:
        lines.append(
            f"| {row.get('city')} | {row.get('bucket')} | {row.get('entry_price_cents')} | "
            f"{row.get('execution_price_cents')} | {row.get('latest_bucket')} | {row.get('lesson')} |"
        )

    lines.extend(
        [
            "",
            "## Что Резать",
            "",
            "| City | Lane | Bucket | Price | Latest | Lesson |",
            "|---|---|---:|---:|---:|---|",
        ]
    )
    for row in exact_losses[:10]:
        lines.append(
            f"| {row.get('city')} | {row.get('lane')} | {row.get('bucket')} | "
            f"{row.get('entry_price_cents')} | {row.get('latest_bucket')} | {row.get('lesson')} |"
        )

    lines.extend(
        [
            "",
            "## Правила После Урока",
            "",
            "1. Оставляем в сильной зоне дешёвые `≤` после peak-lock/закрытия прогрева.",
            "2. Режем BUY YES exact, если live/официальный слой уже показывает риск перескока выше bucket.",
            "3. Source-lag не равен входу. Это сначала review: кто прав, куда уже ушла температура, есть ли стакан.",
            "4. Если цена красивая, но стакана/fill нет, это урок, а не прибыль.",
            "5. Для городов с частым overshot нужна отдельная логика: YES только на следующий живой bucket или NO против умершего bucket.",
            "",
            "## Следующий Ход",
            "",
            "- В охоту добавить приоритет `peak_locked cheap range`.",
            "- Source-lag exact YES держать paper-only, если live уже выше target.",
            "- Отдельно считать города-перескоки: Karachi, Jeddah, Chongqing, Manila, Qingdao, Shenzhen, Wuhan.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(REPORT_MD)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
