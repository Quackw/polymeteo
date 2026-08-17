#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

CASE_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
PROOF_CSV = OUT / f"weather_execution_proof_scorecard_{RUN_DATE}.csv"
REALISM_CSV = OUT / f"weather_paper_realism_audit_{RUN_DATE}.csv"

REPORT_CSV = OUT / f"weather_outcome_safety_audit_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_outcome_safety_audit_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_outcome_safety_audit_{RUN_DATE}.md"

FIELDS = [
    "severity",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "outcome_status",
    "status_group",
    "market_timing_status",
    "minutes_to_local_day_end",
    "latest_bucket",
    "issue",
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


def pult_index() -> dict[tuple[str, str], dict[str, str]]:
    rows: dict[tuple[str, str], dict[str, str]] = {}
    for row in read_csv(PULT_CSV):
        station = row.get("station", "").strip()
        date = row.get("date", "").strip()
        if station and date:
            rows[(station, date)] = row
    return rows


def bucket_kind(raw: Any) -> str:
    text = str(raw or "").strip().replace(" ", "")
    if not text:
        return "unknown"
    low = text.lower()
    if text.startswith(("≤", "<=")) or "orbelow" in low:
        return "lte"
    if text.startswith(("≥", ">=")) or "orhigher" in low:
        return "gte"
    nums = re.findall(r"-?\d+(?:\.\d+)?", text)
    if "-" in text and len(nums) >= 2:
        return "range"
    return "exact"


def market_is_live(pult: dict[str, str]) -> bool:
    timing = pult.get("market_timing_status", "")
    if timing in {"after_market_end", "after_local_day_end", "closed", "historical_or_closed"}:
        return False
    minutes_left = fnum(pult.get("minutes_to_local_day_end"))
    if minutes_left is not None and minutes_left <= 0:
        return False
    return timing == "open_window"


def unsafe_win_reason(row: dict[str, str], pult: dict[str, str]) -> str:
    if not market_is_live(pult):
        return ""
    side = str(row.get("side", "")).upper()
    outcome = row.get("outcome_status", "")
    kind = bucket_kind(row.get("bucket", ""))

    if outcome != "provisional_win":
        return ""
    if "BUY YES" in side and kind in {"lte", "exact", "range"}:
        return "YES bucket cannot be final win while local day is still open"
    if "BUY NO" in side and kind == "gte":
        return "NO against upper bucket cannot be final win while day is still open"
    return ""


def is_open_outcome(status: str) -> bool:
    return status.startswith("open") or status == "target_printed_day_still_alive"


def add_issue(
    rows: list[dict[str, Any]],
    *,
    row: dict[str, str],
    pult: dict[str, str],
    issue: str,
    fix: str,
    severity: str = "critical",
) -> None:
    rows.append(
        {
            "severity": severity,
            "city": row.get("city", ""),
            "station": row.get("station", ""),
            "date": row.get("date", ""),
            "side": row.get("side", ""),
            "bucket": row.get("bucket", ""),
            "outcome_status": row.get("outcome_status", ""),
            "status_group": row.get("status_group", ""),
            "market_timing_status": pult.get("market_timing_status", ""),
            "minutes_to_local_day_end": pult.get("minutes_to_local_day_end", ""),
            "latest_bucket": row.get("latest_bucket", ""),
            "issue": issue,
            "fix": fix,
            "event_url": row.get("event_url", ""),
        }
    )


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pults = pult_index()
    rows: list[dict[str, Any]] = []

    for row in read_csv(CASE_CSV):
        pult = pults.get((row.get("station", "").strip(), row.get("date", "").strip()), {})
        reason = unsafe_win_reason(row, pult)
        if reason:
            add_issue(
                rows,
                row=row,
                pult=pult,
                issue=reason,
                fix="keep outcome open until local day ends or official/manual settlement exists",
            )
        if is_open_outcome(row.get("outcome_status", "")) and fnum(row.get("paper_pnl_per_1usd")) is not None:
            add_issue(
                rows,
                row=row,
                pult=pult,
                issue="open outcome has paper PnL",
                fix="blank PnL until outcome is closed",
            )
        if "WATCH" in str(row.get("side", "")).upper() and row.get("verdict") != "WATCH_NO_MONEY":
            add_issue(
                rows,
                row=row,
                pult=pult,
                issue="WATCH row is treated as paper/review trade",
                fix="WATCH rows must stay watch_only_no_trade",
            )

    for row in read_csv(PROOF_CSV):
        pult = pults.get((row.get("station", "").strip(), row.get("date", "").strip()), {})
        if "WATCH" in str(row.get("side", "")).upper():
            add_issue(
                rows,
                row=row,
                pult=pult,
                issue="WATCH row reached execution-proof scorecard",
                fix="do not promote WATCH rows to execution-proof",
            )
        if row.get("realistic_pnl_per_1usd") not in {"", None} and row.get("status_group") not in {
            "proof_win",
            "proof_loss",
        }:
            add_issue(
                rows,
                row=row,
                pult=pult,
                issue="open/review proof row has realistic PnL",
                fix="realistic PnL must stay blank until proof_win/proof_loss",
            )
        if row.get("status_group") != "proof_win":
            continue
        case_like = {
            "side": row.get("side", ""),
            "bucket": row.get("bucket", ""),
            "outcome_status": row.get("outcome_status", ""),
        }
        reason = unsafe_win_reason(case_like, pult)
        if reason:
            add_issue(
                rows,
                row=row,
                pult=pult,
                issue=reason,
                fix="proof PnL must stay blank until outcome is truly closed",
            )

    for row in read_csv(REALISM_CSV):
        pult = pults.get((row.get("station", "").strip(), row.get("date", "").strip()), {})
        realism_status = row.get("realism_status", "")
        if row.get("realistic_pnl_per_1usd") not in {"", None} and realism_status not in {
            "realistic_win_evidence",
            "realistic_loss_evidence",
        }:
            add_issue(
                rows,
                row=row,
                pult=pult,
                issue="realism audit shows PnL without realistic closed evidence",
                fix="realistic PnL only for realistic_win_evidence/realistic_loss_evidence",
            )

    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "status": "pass" if not rows else "fail",
        "critical_count": sum(1 for row in rows if row.get("severity") == "critical"),
        "checked_case_rows": len(read_csv(CASE_CSV)),
        "checked_proof_rows": len(read_csv(PROOF_CSV)),
        "checked_realism_rows": len(read_csv(REALISM_CSV)),
        "rule": "peak_locked is not final settlement; open outcomes/watch rows cannot produce PnL or proof trades",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Outcome Safety Audit - {RUN_DATE}",
        "",
        "Предохранитель против преждевременной прибыли.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- status: `{summary['status']}`",
        f"- critical: `{summary['critical_count']}`",
        f"- checked cases/proof/realism: `{summary['checked_case_rows']}/{summary['checked_proof_rows']}/{summary['checked_realism_rows']}`",
        "- rule: `peak_locked != final result`",
        "",
    ]
    if not rows:
        lines.append("Ошибок преждевременного win/PnL не найдено.")
    else:
        lines.extend(
            [
                "| Severity | City | Side | Bucket | Outcome | Timing | Minutes Left | Issue |",
                "|---|---|---|---:|---|---|---:|---|",
            ]
        )
        for row in rows:
            lines.append(
                "| {severity} | {city} | {side} | {bucket} | `{outcome}` | {timing} | {minutes} | {issue} |".format(
                    severity=row.get("severity", ""),
                    city=row.get("city", ""),
                    side=row.get("side", ""),
                    bucket=row.get("bucket", ""),
                    outcome=row.get("outcome_status", ""),
                    timing=row.get("market_timing_status", ""),
                    minutes=row.get("minutes_to_local_day_end", ""),
                    issue=row.get("issue", ""),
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
