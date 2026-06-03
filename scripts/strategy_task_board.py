#!/usr/bin/env python3
"""Concrete task board for strategy work.

This board turns strategy readiness into operational tasks: what to watch,
what to tighten, what to keep in paper rehearsal, and what to leave in
research. It is read-only and never changes live/risk/order state.
"""

from __future__ import annotations

import csv
import json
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
READINESS_JSON = ANALYSIS_DIR / "strategy_money_readiness_board.json"
MARKET_BUCKET_COVERAGE_JSON = ANALYSIS_DIR / "market_bucket_coverage_audit.json"
BUCKET_LADDER_HEALTH_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "strategy_task_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_task_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_task_board.csv"


TASK_PRIORITY = {
    "review_stake_ready": 0,
    "watch_forward_clean": 1,
    "build_manual_package": 2,
    "tighten_dead_segments": 3,
    "repair_quote_exit_or_source": 4,
    "repair_market_bucket_coverage": 4,
    "paper_rehearsal_closeout": 5,
    "research_hold": 6,
}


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


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def candidate_labels(candidates: Sequence[Mapping[str, Any]], limit: int = 5) -> list[str]:
    labels = []
    for row in candidates[:limit]:
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        side = str(row.get("side") or "")
        bucket = row.get("bucket")
        status = row.get("status")
        if bucket not in (None, ""):
            labels.append(f"{icao}:{side}:{bucket}:{status}")
        else:
            labels.append(f"{icao}:{side}:{status}")
    return labels


def base_task(row: Mapping[str, Any], task: str, priority: str, reason: str, next_action: str) -> dict[str, Any]:
    candidates = row.get("top_candidates")
    candidate_rows = [item for item in candidates if isinstance(item, Mapping)] if isinstance(candidates, list) else []
    return {
        "task": task,
        "priority": priority,
        "strategy": row.get("strategy"),
        "strategy_money_status": row.get("strategy_money_status"),
        "strategy_money_score": row.get("strategy_money_score"),
        "reason": reason,
        "next_action": next_action,
        "top_candidates": candidate_labels(candidate_rows),
        "candidate_count": len(candidate_rows),
        "helicopters": row.get("helicopters"),
        "forward_clean": row.get("proven_pre_helicopter"),
        "manual_micro_ready": row.get("manual_micro_ready"),
        "review_only": row.get("review_only"),
        "allowlist_segments": row.get("allowlist_segments"),
        "tighten_segments": row.get("tighten_segments"),
        "blockers": listify(row.get("strategy_money_blockers")) or listify(row.get("blockers")),
        "money_allowed_by_this_report": False,
    }


def tasks_for_strategy(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    status = str(row.get("strategy_money_status") or "")
    blockers = set(listify(row.get("strategy_money_blockers")) or listify(row.get("blockers")))
    tasks: list[dict[str, Any]] = []

    if status == "stake_ready_review":
        tasks.append(
            base_task(
                row,
                "review_stake_ready",
                "P0",
                "current forward-clean stake review exists",
                "operator review only; do not enable auto-live from this board",
            )
        )
    if status == "near_stake_watch":
        tasks.append(
            base_task(
                row,
                "watch_forward_clean",
                "P0",
                "current pre-signal exists but forward/lift confirmation is not clean yet",
                "watch until forward_clean or death; then update package verdict",
            )
        )
    if status in {"manual_review_candidate", "manual_review_with_blockers", "wait_forward_signal"}:
        tasks.append(
            base_task(
                row,
                "watch_forward_clean",
                "P0",
                "manual/review evidence exists but current forward_clean is missing",
                "wait for a current clean signal before any manual micro package",
            )
        )
        if safe_int(row.get("manual_micro_ready")) > 0 or safe_int(row.get("review_only")) > 0:
            tasks.append(
                base_task(
                    row,
                    "build_manual_package",
                    "P1",
                    "historical/manual evidence exists",
                    "prepare city+bucket+entry+exit+blockers package once forward_clean appears",
                )
            )
    if safe_int(row.get("tighten_segments")) > 0 or "too_many_dead_signals" in blockers:
        tasks.append(
            base_task(
                row,
                "tighten_dead_segments",
                "P1",
                "dead/noisy segments are still polluting the strategy",
                "tighten city/hour/bucket/weather filters and keep noisy rows out of money review",
            )
        )
    if any(
        blocker.startswith("city_money_status:")
        or blocker.startswith("city_repair_lane:")
        or blocker in {"repair_live_quote_capture", "quarantine_legacy_or_backfill", "legacy_quote_backfill_or_quarantine"}
        for blocker in blockers
    ):
        tasks.append(
            base_task(
                row,
                "repair_quote_exit_or_source",
                "P1",
                "source/city/quote-exit blocker is attached to the strategy path",
                "repair source or quote/exit coverage before promotion",
            )
        )
    if status == "paper_rehearsal":
        tasks.append(
            base_task(
                row,
                "paper_rehearsal_closeout",
                "P2",
                "strategy has useful paper evidence but not a current money path",
                "keep paper rehearsal and closeout tracking",
            )
        )
    if not tasks and status == "research_or_learning":
        tasks.append(
            base_task(
                row,
                "research_hold",
                "P3",
                "not enough practical money-path evidence",
                "keep in research/support until watch or forward evidence appears",
            )
        )
    return tasks


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed


def market_bucket_repair_priority(row: Mapping[str, Any], *, current_date: str | None = None) -> str:
    local_date = str(row.get("local_date") or "")
    if current_date and local_date and local_date < current_date:
        return "P2"
    side = str(row.get("side") or "").upper()
    min_price = safe_float(row.get("min_price"), 1.0)
    max_price = safe_float(row.get("max_price"), 0.0)
    move = safe_float(row.get("move"), 0.0)
    if side == "YES" and min_price is not None and max_price is not None and move is not None:
        if min_price <= 0.25 and max_price >= 0.80 and move >= 0.50:
            return "P0"
        if min_price <= 0.40 and max_price >= 0.80 and move >= 0.35:
            return "P1"
    if max_price is not None and move is not None and max_price >= 0.80 and move >= 0.50:
        return "P2"
    return "P3"


def market_bucket_key(row: Mapping[str, Any]) -> tuple[str, str, int] | None:
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    bucket = safe_float(row.get("bucket_c") if row.get("bucket_c") is not None else row.get("bucket"))
    if not icao or not local_date or bucket is None:
        return None
    return icao, local_date, int(round(bucket))


def current_market_gap_keys(bucket_ladder_health: Mapping[str, Any]) -> set[tuple[str, str, int]]:
    keys: set[tuple[str, str, int]] = set()
    for row in rows(bucket_ladder_health):
        if row.get("action") != "repair_market_bucket_coverage":
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date:
            continue
        for bucket in row.get("market_gap_buckets") or []:
            parsed = safe_float(bucket)
            if parsed is not None:
                keys.add((icao, local_date, int(round(parsed))))
    return keys


def market_bucket_task(row: Mapping[str, Any]) -> dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    side = str(row.get("side") or "").upper()
    bucket = row.get("bucket_c")
    local_date = row.get("local_date")
    min_price = row.get("min_price")
    max_price = row.get("max_price")
    move = row.get("move")
    priority = market_bucket_repair_priority(row)
    return {
        "task": "repair_market_bucket_coverage",
        "priority": priority,
        "strategy": "market_bucket_coverage",
        "strategy_money_status": "repair_learning",
        "strategy_money_score": None,
        "reason": "market quote history shows a bucket move that evidence/forward boards did not track",
        "next_action": (
            "add this missing bucket to lesson/repair review; teach core+strategy to inspect market-driven "
            "winner buckets, not only model-selected candidates"
        ),
        "top_candidates": [f"{icao}:{side}:{bucket}:{local_date}:{min_price}->{max_price}"],
        "candidate_count": 1,
        "helicopters": None,
        "forward_clean": None,
        "manual_micro_ready": 0,
        "review_only": 1,
        "allowlist_segments": None,
        "tighten_segments": None,
        "blockers": [
            "missing_exact_bucket_evidence",
            f"quote_move:{move}",
            f"min_price:{min_price}",
            f"max_price:{max_price}",
        ],
        "money_allowed_by_this_report": False,
        "icao": icao,
        "bucket": bucket,
        "side": side,
        "local_date": local_date,
        "min_price": min_price,
        "max_price": max_price,
        "move": move,
    }


def market_bucket_tasks(
    coverage: Mapping[str, Any],
    *,
    limit: int = 25,
    current_date: str | None = None,
    current_gap_keys: set[tuple[str, str, int]] | None = None,
) -> list[dict[str, Any]]:
    candidates: list[Mapping[str, Any]] = []
    for row in rows(coverage):
        if row.get("coverage_status") != "missing_quote_helicopter":
            continue
        if current_gap_keys is not None and market_bucket_key(row) not in current_gap_keys:
            continue
        priority = market_bucket_repair_priority(row, current_date=current_date)
        if priority not in {"P0", "P1"}:
            continue
        candidates.append(row)
    candidates.sort(
        key=lambda row: (
            market_bucket_repair_priority(row, current_date=current_date),
            -(safe_float(row.get("move"), 0.0) or 0.0),
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
        )
    )
    tasks = [market_bucket_task(row) for row in candidates[:limit]]
    for task in tasks:
        task["priority"] = market_bucket_repair_priority(task, current_date=current_date)
    return tasks


def build_payload(
    *,
    readiness_json: Path = READINESS_JSON,
    market_bucket_coverage_json: Path = MARKET_BUCKET_COVERAGE_JSON,
    bucket_ladder_health_json: Path = BUCKET_LADDER_HEALTH_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    readiness = read_json(readiness_json)
    coverage = read_json(market_bucket_coverage_json)
    bucket_ladder_health = read_json(bucket_ladder_health_json)
    current_gap_keys = current_market_gap_keys(bucket_ladder_health) if bucket_ladder_health else None
    current_date = str((generated_at_utc or now_utc())[:10])
    task_rows: list[dict[str, Any]] = []
    for row in rows(readiness):
        task_rows.extend(tasks_for_strategy(row))
    task_rows.extend(market_bucket_tasks(coverage, current_date=current_date, current_gap_keys=current_gap_keys))

    task_rows.sort(
        key=lambda row: (
            TASK_PRIORITY.get(str(row.get("task")), 99),
            str(row.get("priority") or "P9"),
            -safe_int(row.get("strategy_money_score")),
            str(row.get("strategy") or ""),
        )
    )
    by_task = Counter(str(row.get("task")) for row in task_rows)
    by_priority = Counter(str(row.get("priority")) for row in task_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_task_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": {
            "tasks": len(task_rows),
            "by_task": dict(by_task),
            "by_priority": dict(by_priority),
            "p0_tasks": [
                {
                    "task": row.get("task"),
                    "strategy": row.get("strategy"),
                    "next_action": row.get("next_action"),
                    "candidates": row.get("top_candidates"),
                }
                for row in task_rows
                if row.get("priority") == "P0"
            ],
            "top_tasks": [
                {
                    "priority": row.get("priority"),
                    "task": row.get("task"),
                    "strategy": row.get("strategy"),
                    "score": row.get("strategy_money_score"),
                    "next_action": row.get("next_action"),
                }
                for row in task_rows[:10]
            ],
        },
        "rows": task_rows,
        "source_paths": {
            "readiness_json": str(readiness_json),
            "market_bucket_coverage_json": str(market_bucket_coverage_json),
            "bucket_ladder_health_json": str(bucket_ladder_health_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Strategy Task Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only strategy task queue**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Tasks: **{summary.get('tasks')}**",
        f"- By task: `{summary.get('by_task')}`",
        f"- By priority: `{summary.get('by_priority')}`",
        "",
        "| Priority | Task | Strategy | Score | Candidates | Next action |",
        "|---|---|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | {task} | `{strategy}` | {score} | {candidates} | {next_action} |".format(
                priority=row.get("priority"),
                task=row.get("task"),
                strategy=row.get("strategy"),
                score=row.get("strategy_money_score"),
                candidates=", ".join(row.get("top_candidates") or []),
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "priority",
    "task",
    "strategy",
    "strategy_money_status",
    "strategy_money_score",
    "reason",
    "next_action",
    "top_candidates",
    "helicopters",
    "forward_clean",
    "manual_micro_ready",
    "review_only",
    "allowlist_segments",
    "tighten_segments",
    "blockers",
    "icao",
    "bucket",
    "side",
    "local_date",
    "min_price",
    "max_price",
    "move",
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
            flat["top_candidates"] = ";".join(str(item) for item in row.get("top_candidates") or [])
            flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(flat)


def run_strategy_task_board(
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
    payload = run_strategy_task_board()
    summary = payload["summary"]
    print(
        "strategy_task_board "
        f"tasks={summary['tasks']} "
        f"by_task={summary['by_task']} "
        f"p0={len(summary['p0_tasks'])}"
    )


if __name__ == "__main__":
    main()
