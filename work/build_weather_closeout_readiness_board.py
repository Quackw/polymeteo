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
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
REPORT_CSV = OUT / f"weather_closeout_readiness_board_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_closeout_readiness_board_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_closeout_readiness_board_{RUN_DATE}.md"

FIELDS = [
    "rank",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "latest_bucket",
    "outcome_status",
    "market_timing",
    "minutes_to_local_day_end",
    "freshness",
    "source_lag",
    "closeout_status",
    "closeout_action",
    "reason",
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
    if value in (None, "", "None", "missing", "not_live_day"):
        return None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def pult_index() -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in read_csv(PULT_CSV):
        station = row.get("station", "").strip()
        date = row.get("date", "").strip()
        if station and date:
            out[(station, date)] = row
    return out


def classify(row: dict[str, str], pult: dict[str, str]) -> tuple[str, str, str]:
    side = str(row.get("side", "")).upper()
    bucket = str(row.get("bucket", "")).strip()
    outcome = row.get("outcome_status", "")
    timing = row.get("market_timing") or pult.get("market_timing_status", "")
    minutes = fnum(pult.get("minutes_to_local_day_end"))
    freshness = row.get("freshness", "")
    source_lag = row.get("source_lag", "")

    if ("BUY YES" not in side and "BUY NO" not in side) or not bucket:
        return ("watch_only", "не закрывать как сделку", "это repair/watch строка, не paper-вход")
    if outcome == "watch_only_no_trade":
        return ("watch_only", "не закрывать как сделку", "это наблюдение, не paper-вход")
    if outcome == "needs_target_parse":
        return ("manual_repair", "починить bucket", "система не поняла контракт")
    if outcome == "needs_weather_fact":
        return ("weather_fact_needed", "обновить погодный факт", "без факта нельзя закрыть исход")
    if outcome == "provisional_win" or outcome.startswith("provisional_loss"):
        return ("ready_closed", "оставить закрытым", "исход уже закрыт правилами системы")
    if timing in {"closed", "historical_or_closed", "after_local_day_end", "after_market_end"} or (
        minutes is not None and minutes <= 0
    ):
        if freshness in {"fresh", "source_lag_override"}:
            return ("ready_to_close", "запустить closeout и пересчёт исхода", "локальный день закрыт и факт есть")
        return ("needs_final_source", "проверить официальный/WU финал", "день закрыт, но факт не свежий")
    if outcome in {"open_inside_range", "open_not_printed", "target_printed_day_still_alive"}:
        reason = "локальный день ещё живой"
        if source_lag not in {"", "none"}:
            reason += "; есть source-review"
        return ("wait_local_close", "ждать закрытия локального дня", reason)
    return ("review", "разобрать вручную", "неизвестный статус исхода")


def build() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pults = pult_index()
    rows: list[dict[str, Any]] = []
    for case in read_csv(CASE_CSV):
        pult = pults.get((case.get("station", "").strip(), case.get("date", "").strip()), {})
        status, action, reason = classify(case, pult)
        if status == "watch_only":
            continue
        rows.append(
            {
                "rank": case.get("rank", ""),
                "city": case.get("city", ""),
                "station": case.get("station", ""),
                "date": case.get("date", ""),
                "side": case.get("side", ""),
                "bucket": case.get("bucket", ""),
                "latest_bucket": case.get("latest_bucket", ""),
                "outcome_status": case.get("outcome_status", ""),
                "market_timing": case.get("market_timing") or pult.get("market_timing_status", ""),
                "minutes_to_local_day_end": pult.get("minutes_to_local_day_end", ""),
                "freshness": case.get("freshness", ""),
                "source_lag": case.get("source_lag", ""),
                "closeout_status": status,
                "closeout_action": action,
                "reason": reason,
            }
        )
    order = {
        "ready_to_close": 0,
        "ready_closed": 1,
        "needs_final_source": 2,
        "manual_repair": 3,
        "weather_fact_needed": 4,
        "wait_local_close": 5,
        "review": 6,
    }
    rows.sort(key=lambda row: (order.get(str(row.get("closeout_status")), 9), str(row.get("city"))))
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "source": str(CASE_CSV),
        "rows": len(rows),
        "counts": dict(Counter(row.get("closeout_status", "") for row in rows)),
        "ready_to_close": sum(1 for row in rows if row.get("closeout_status") == "ready_to_close"),
        "wait_local_close": sum(1 for row in rows if row.get("closeout_status") == "wait_local_close"),
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Closeout Readiness Board - {RUN_DATE}",
        "",
        "Эта доска отвечает только на один вопрос: какие paper-исходы можно закрывать сейчас.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- всего важных кейсов: `{summary['rows']}`",
        f"- ready to close: `{summary['ready_to_close']}`",
        f"- ждать закрытия дня: `{summary['wait_local_close']}`",
        f"- counts: `{summary['counts']}`",
        "",
        "| # | Город | Side | Bucket | Latest | Outcome | Closeout | Action |",
        "|---:|---|---|---:|---:|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {rank} | {city} | {side} | {bucket} | {latest} | `{outcome}` | `{status}` | {action} |".format(
                rank=row.get("rank", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                latest=row.get("latest_bucket", ""),
                outcome=row.get("outcome_status", ""),
                status=row.get("closeout_status", ""),
                action=row.get("closeout_action", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- `wait_local_close` нельзя считать прибылью.",
            "- `ready_to_close` появляется только после закрытия локального дня или финального источника.",
            "- source-review закрывается отдельно, чтобы не смешивать конфликт источников с чистыми входами.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build()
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
