#!/usr/bin/env python3
"""Monitor active strategy pre-signals until they prove forward-clean or die.

This is the practical "do not watch by hand" layer. It joins the current
pre-helicopter detector with the persisted pre-signal evidence journal and
reports whether each signal is still watching, already proven, dead, or too
late/noisy. Read-only: no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
PRE_SIGNAL_JOURNAL_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"
FORWARD_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
STRATEGY_TASK_JSON = ANALYSIS_DIR / "strategy_task_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_forward_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_forward_monitor.csv"

PROVEN_PRICE = 0.80
PROVEN_MOVE = 0.35
PARTIAL_MOVE = 0.12


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    bucket = safe_float(row.get("bucket_c") or row.get("bucket"))
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
        round(bucket, 6) if bucket is not None else None,
    )


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def by_signal_key(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        item_key = key(row)
        if not item_key[0] or not item_key[1] or not item_key[2]:
            continue
        current = out.get(item_key)
        current_move = safe_float((current or {}).get("move_from_entry_to_max"), -1.0) or -1.0
        row_move = safe_float(row.get("move_from_entry_to_max"), -1.0) or -1.0
        if current is None or row_move >= current_move:
            out[item_key] = row
    return out


def by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out = {}
    for row in rows(payload):
        item_key = pair_key(row)
        if item_key[0] and item_key[1] and item_key[2]:
            out[item_key] = row
    return out


def task_by_strategy(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        strategy = str(row.get("strategy") or "")
        if strategy:
            out.setdefault(strategy, []).append(row)
    return out


def classify(row: Mapping[str, Any], journal: Mapping[str, Any] | None, closeout: Mapping[str, Any] | None) -> tuple[str, str, list[str]]:
    blockers = listify(row.get("blockers"))
    verdict = str(row.get("verdict") or "")
    priority = str(row.get("priority") or "")
    current_price = safe_float(row.get("current_price"), safe_float(row.get("price")))
    outcome = str((journal or {}).get("outcome") or "")
    future_points = safe_int((journal or {}).get("future_quote_points"))
    max_future = safe_float((journal or {}).get("max_future_price"))
    move = safe_float((journal or {}).get("move_from_entry_to_max"))
    closeout_status = str((closeout or {}).get("status") or "")

    if outcome == "proven_pre_helicopter" and current_price is not None and current_price >= PROVEN_PRICE:
        return "forward_clean_evidence_review", "signal was proven before repricing, but current price is already after-fact; review only", blockers
    if closeout_status == "forward_clean" or outcome == "proven_pre_helicopter":
        return "forward_clean_candidate", "signal is proven before repricing; prepare review package, still no auto-live", blockers
    if current_price is not None and current_price >= PROVEN_PRICE:
        return "too_late_after_fact", "current price is already near/at resolved move; learning only", blockers
    if outcome == "died":
        return "died_or_blocked", "future quote path did not lift; feed dead lesson into filters", blockers
    if verdict == "blocked_pre_helicopter":
        return "died_or_blocked", "detector blocked this shape; keep as filter lesson", blockers
    if blockers:
        return "died_or_blocked", "pre-signal has blockers; do not promote", blockers
    if move is not None and move >= PARTIAL_MOVE and max_future is not None:
        return "partial_lift_watch", "price started lifting but has not proven forward-clean yet", blockers
    if verdict == "pre_helicopter_rehearsal_candidate" and priority == "urgent":
        return "still_watching", "urgent current pre-signal; wait for quote lift, death, or forward-clean", blockers
    if verdict == "pre_helicopter_watch":
        return "watch_only", "watch signal exists but not urgent enough for package work", blockers
    if future_points == 0 and not journal:
        return "pending_quote_path", "signal is new; quote path not scored yet", blockers
    return "watch_only", "signal exists but is not a practical forward-clean path yet", blockers


def build_row(
    row: Mapping[str, Any],
    *,
    journal: Mapping[str, Any] | None,
    closeout: Mapping[str, Any] | None,
    strategy_tasks: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    status, reason, blockers = classify(row, journal, closeout)
    return {
        "monitor_status": status,
        "monitor_reason": reason,
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket": row.get("bucket_c") or row.get("bucket"),
        "verdict": row.get("verdict"),
        "priority": row.get("priority"),
        "score": row.get("score"),
        "current_price": row.get("current_price") or row.get("price"),
        "recent_move": row.get("recent_move"),
        "quote_age_minutes": row.get("quote_age_minutes"),
        "journal_outcome": (journal or {}).get("outcome"),
        "future_quote_points": (journal or {}).get("future_quote_points"),
        "entry_price_used": (journal or {}).get("entry_price_used") or row.get("current_price"),
        "max_future_price": (journal or {}).get("max_future_price"),
        "last_future_price": (journal or {}).get("last_future_price"),
        "move_from_entry_to_max": (journal or {}).get("move_from_entry_to_max"),
        "closeout_status": (closeout or {}).get("status"),
        "strategy_tasks": [str(item.get("task")) for item in strategy_tasks[:5]],
        "blockers": blockers,
        "next_action": next_action_for(status),
        "money_allowed_by_this_report": False,
    }


def next_action_for(status: str) -> str:
    if status == "forward_clean_candidate":
        return "build manual review package; no automatic order"
    if status == "partial_lift_watch":
        return "continue quote-path monitoring until forward_clean or death"
    if status == "still_watching":
        return "watch live quote path; wait for lift/death"
    if status == "too_late_after_fact":
        return "record after-fact lesson; do not use as entry"
    if status == "died_or_blocked":
        return "record dead/blocker lesson and tighten filters"
    if status == "pending_quote_path":
        return "wait for future quote points"
    if status == "forward_clean_evidence_review":
        return "record forward-clean evidence; current price is after-fact, no entry"
    return "keep watch-only"


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("monitor_status")) for row in out_rows)
    by_strategy = Counter(str(row.get("strategy")) for row in out_rows)
    active = [
        row
        for row in out_rows
        if row.get("monitor_status") in {"forward_clean_candidate", "partial_lift_watch", "still_watching", "pending_quote_path"}
    ]
    return {
        "rows": len(out_rows),
        "by_monitor_status": dict(by_status),
        "by_strategy": dict(by_strategy),
        "forward_clean_candidates": by_status.get("forward_clean_candidate", 0),
        "forward_clean_evidence_review": by_status.get("forward_clean_evidence_review", 0),
        "partial_lift_watch": by_status.get("partial_lift_watch", 0),
        "still_watching": by_status.get("still_watching", 0),
        "died_or_blocked": by_status.get("died_or_blocked", 0),
        "top_active": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "status": row.get("monitor_status"),
                "price": row.get("current_price"),
                "score": row.get("score"),
                "move": row.get("move_from_entry_to_max"),
            }
            for row in sorted(active, key=lambda item: (-safe_int(item.get("score")), str(item.get("icao") or "")))[:10]
        ],
        "money_allowed_by_this_report": False,
    }


def build_payload(
    *,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    pre_signal_journal_json: Path = PRE_SIGNAL_JOURNAL_JSON,
    forward_closeout_json: Path = FORWARD_CLOSEOUT_JSON,
    strategy_task_json: Path = STRATEGY_TASK_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    detector = read_json(pre_helicopter_json)
    journal_by_key = by_signal_key(read_json(pre_signal_journal_json))
    closeout_by_pair = by_pair(read_json(forward_closeout_json))
    tasks = task_by_strategy(read_json(strategy_task_json))
    out_rows = []
    for row in rows(detector):
        item_key = key(row)
        if not item_key[0] or not item_key[1] or not item_key[2]:
            continue
        out_rows.append(
            build_row(
                row,
                journal=journal_by_key.get(item_key),
                closeout=closeout_by_pair.get(pair_key(row)),
                strategy_tasks=tasks.get(str(row.get("strategy") or ""), []),
            )
        )
    order = {
        "forward_clean_candidate": 0,
        "partial_lift_watch": 1,
        "still_watching": 2,
        "pending_quote_path": 3,
        "forward_clean_evidence_review": 4,
        "watch_only": 5,
        "died_or_blocked": 6,
        "too_late_after_fact": 7,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("monitor_status")), 99), -safe_int(row.get("score")), str(row.get("icao"))))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_forward_monitor",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "thresholds": {
            "proven_price": PROVEN_PRICE,
            "proven_move": PROVEN_MOVE,
            "partial_move": PARTIAL_MOVE,
        },
        "source_paths": {
            "pre_helicopter_json": str(pre_helicopter_json),
            "pre_signal_journal_json": str(pre_signal_journal_json),
            "forward_closeout_json": str(forward_closeout_json),
            "strategy_task_json": str(strategy_task_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Strategy Forward Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only forward signal monitor**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Statuses: `{summary.get('by_monitor_status')}`",
        f"- Forward-clean candidates: **{summary.get('forward_clean_candidates')}**",
        f"- Partial lift watch: **{summary.get('partial_lift_watch')}**",
        f"- Still watching: **{summary.get('still_watching')}**",
        "",
        "| Status | ICAO | Strategy | Side | Bucket | Price | Score | Outcome | Move | Next action |",
        "|---|---:|---|---:|---:|---:|---:|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {status} | `{icao}` | {strategy} | {side} | {bucket} | {price} | {score} | {outcome} | {move} | {next_action} |".format(
                status=row.get("monitor_status"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                price=row.get("current_price"),
                score=row.get("score"),
                outcome=row.get("journal_outcome") or "—",
                move=row.get("move_from_entry_to_max"),
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "monitor_status",
    "icao",
    "city",
    "strategy",
    "side",
    "bucket",
    "verdict",
    "priority",
    "score",
    "current_price",
    "journal_outcome",
    "future_quote_points",
    "entry_price_used",
    "max_future_price",
    "last_future_price",
    "move_from_entry_to_max",
    "closeout_status",
    "next_action",
    "blockers",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(flat)


def run_strategy_forward_monitor(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_strategy_forward_monitor()
    summary = payload["summary"]
    print(
        "strategy_forward_monitor "
        f"rows={summary['rows']} "
        f"statuses={summary['by_monitor_status']} "
        f"active={summary['top_active'][:3]}"
    )


if __name__ == "__main__":
    main()
