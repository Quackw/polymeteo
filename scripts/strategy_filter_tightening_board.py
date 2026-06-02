#!/usr/bin/env python3
"""Read-only filter-tightening board for strategy lessons.

This turns forward-monitor and noise-filter outcomes into concrete tightening
tasks: late-price filters, no-lift/dead buckets, blocked pre-signals, and
source/quote blockers. It recommends changes but does not edit live gates,
limits, or orders.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
V2_NOISE_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_noise_filter_board.json"
TASK_JSON = ANALYSIS_DIR / "strategy_task_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "strategy_filter_tightening_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_filter_tightening_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_filter_tightening_board.csv"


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


def strategy_name(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy") or "").strip()


def bucket_label(row: Mapping[str, Any]) -> str:
    bucket = safe_float(row.get("bucket") or row.get("bucket_c"))
    return "unknown" if bucket is None else str(round(bucket, 3))


def lesson_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        strategy_name(row),
        str(row.get("icao") or "").upper(),
        str(row.get("side") or "").upper(),
        bucket_label(row),
        "",
    )


def action_for_forward(row: Mapping[str, Any]) -> tuple[str, str, str]:
    status = str(row.get("monitor_status") or "")
    blockers = listify(row.get("blockers"))
    current_price = safe_float(row.get("current_price"))
    move = safe_float(row.get("move_from_entry_to_max"), 0.0) or 0.0
    outcome = str(row.get("journal_outcome") or "")

    if status == "too_late_after_fact":
        return "tighten_late_price", "P0", "block/ignore current-entry promotion once price is already after-fact"
    if status == "died_or_blocked":
        if any("after_fact_price" in blocker for blocker in blockers):
            return "tighten_late_price", "P0", "blocked signal was already after-fact"
        if outcome == "pending_quote_path":
            return "tighten_blocked_pre_signal", "P1", "quote path is not mature enough for no-lift judgment"
        if outcome == "died" or move < 0.03:
            return "tighten_no_lift", "P0", "urgent/watch signal did not lift; tighten city/bucket/lift confirmation"
        return "tighten_blocked_pre_signal", "P1", "blocked pre-signal should stay out of money review"
    if status == "forward_clean_evidence_review":
        return "keep_forward_evidence_review", "P2", "good forward evidence, but current price is no-entry after-fact"
    if status == "partial_lift_watch":
        return "monitor_partial_lift", "P1", "partial lift exists; keep watching until clean or death"
    if status == "still_watching":
        return "monitor_until_closeout", "P0", "active pre-signal; wait for lift/death"
    if current_price is not None and current_price >= 0.80:
        return "tighten_late_price", "P0", "current price above after-fact threshold"
    return "keep_watch_only", "P2", "not enough evidence for a filter change"


def action_for_noise(row: Mapping[str, Any]) -> tuple[str, str, str] | None:
    status = str(row.get("noise_filter_status") or "")
    blockers = set(listify(row.get("noise_filter_blockers")))
    if status == "tighten_or_deprioritize" or "too_many_dead_signals" in blockers:
        return "tighten_dead_segment", "P1", "resolved sample dies too often"
    if "no_ladder_money_readiness" in blockers:
        return "require_ladder_money_readiness", "P1", "do not promote without ladder money readiness"
    if "missing_current_or_proven_forward_signal" in blockers:
        return "require_forward_signal", "P1", "do not promote without current/proven forward signal"
    return None


def task_count_by_strategy(task_payload: Mapping[str, Any]) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for row in rows(task_payload):
        strategy = strategy_name(row)
        if strategy:
            out[strategy][str(row.get("task") or "unknown")] += 1
    return out


def build_payload(
    *,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    v2_noise_json: Path = V2_NOISE_JSON,
    task_json: Path = TASK_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    task_counts = task_count_by_strategy(read_json(task_json))
    grouped: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}

    def add(row: Mapping[str, Any], action: str, priority: str, reason: str, source: str) -> None:
        key = (*lesson_key(row)[:4], action)
        item = grouped.setdefault(
            key,
            {
                "strategy": strategy_name(row),
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "side": row.get("side"),
                "bucket": bucket_label(row),
                "tightening_action": action,
                "priority": priority,
                "reason": reason,
                "sources": Counter(),
                "examples": [],
                "blockers": Counter(),
                "money_allowed_by_this_report": False,
            },
        )
        item["sources"][source] += 1
        for blocker in listify(row.get("blockers")) or listify(row.get("noise_filter_blockers")):
            item["blockers"][blocker] += 1
        if len(item["examples"]) < 5:
            item["examples"].append(
                {
                    "status": row.get("monitor_status") or row.get("noise_filter_status"),
                    "price": row.get("current_price") or row.get("best_entry"),
                    "score": row.get("score") or row.get("noise_filter_score"),
                    "move": row.get("move_from_entry_to_max"),
                    "outcome": row.get("journal_outcome"),
                }
            )

    for row in rows(read_json(forward_monitor_json)):
        action, priority, reason = action_for_forward(row)
        if action != "keep_watch_only":
            add(row, action, priority, reason, "strategy_forward_monitor")

    for row in rows(read_json(v2_noise_json)):
        result = action_for_noise(row)
        if result is None:
            continue
        action, priority, reason = result
        add(row, action, priority, reason, "printed_bucket_market_lag_v2_noise_filter_board")

    out_rows = []
    priority_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    for item in grouped.values():
        strategy = str(item.get("strategy") or "")
        sources: Counter[str] = item["sources"]
        blockers: Counter[str] = item["blockers"]
        task_counter = task_counts.get(strategy, Counter())
        severity = 100
        severity += 30 if item.get("priority") == "P0" else 0
        severity += 10 * sum(sources.values())
        severity += 8 * task_counter.get("tighten_dead_segments", 0)
        severity += 5 * task_counter.get("repair_quote_exit_or_source", 0)
        item["sources"] = dict(sources)
        item["top_blockers"] = dict(blockers.most_common(6))
        item["strategy_task_counts"] = dict(task_counter)
        item["severity_score"] = severity
        if item["tightening_action"] == "tighten_late_price":
            item["recommended_rule"] = "require current_price < 0.80 and reject after-fact repricing"
        elif item["tightening_action"] in {"tighten_no_lift", "tighten_dead_segment"}:
            item["recommended_rule"] = "require local ladder/lift confirmation before rehearsal or money review"
        elif item["tightening_action"] == "require_forward_signal":
            item["recommended_rule"] = "require current or proven forward signal before manual package work"
        elif item["tightening_action"] == "require_ladder_money_readiness":
            item["recommended_rule"] = "require ladder manual/paper readiness before money path"
        else:
            item["recommended_rule"] = "keep as review/learning only"
        out_rows.append(item)

    out_rows.sort(
        key=lambda row: (
            priority_order.get(str(row.get("priority")), 9),
            -safe_int(row.get("severity_score")),
            str(row.get("strategy")),
            str(row.get("icao")),
        )
    )
    by_action = Counter(str(row.get("tightening_action")) for row in out_rows)
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_filter_tightening_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": {
            "rows": len(out_rows),
            "by_tightening_action": dict(by_action),
            "by_priority": dict(by_priority),
            "p0_actions": [
                {
                    "action": row.get("tightening_action"),
                    "strategy": row.get("strategy"),
                    "icao": row.get("icao"),
                    "bucket": row.get("bucket"),
                    "rule": row.get("recommended_rule"),
                }
                for row in out_rows
                if row.get("priority") == "P0"
            ][:12],
            "top_tightening": [
                {
                    "priority": row.get("priority"),
                    "action": row.get("tightening_action"),
                    "strategy": row.get("strategy"),
                    "icao": row.get("icao"),
                    "bucket": row.get("bucket"),
                    "score": row.get("severity_score"),
                    "rule": row.get("recommended_rule"),
                }
                for row in out_rows[:10]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "forward_monitor_json": str(forward_monitor_json),
            "v2_noise_json": str(v2_noise_json),
            "task_json": str(task_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Strategy Filter Tightening Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only tightening recommendations**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Actions: `{summary.get('by_tightening_action')}`",
        f"- Priority: `{summary.get('by_priority')}`",
        "",
        "| Priority | Action | Strategy | ICAO | Side | Bucket | Score | Rule |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | {action} | `{strategy}` | `{icao}` | {side} | {bucket} | {score} | {rule} |".format(
                priority=row.get("priority"),
                action=row.get("tightening_action"),
                strategy=row.get("strategy"),
                icao=row.get("icao"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                score=row.get("severity_score"),
                rule=row.get("recommended_rule"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "priority",
    "tightening_action",
    "strategy",
    "icao",
    "city",
    "side",
    "bucket",
    "severity_score",
    "reason",
    "recommended_rule",
    "sources",
    "top_blockers",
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
            flat["sources"] = json.dumps(row.get("sources") or {}, ensure_ascii=False, sort_keys=True)
            flat["top_blockers"] = json.dumps(row.get("top_blockers") or {}, ensure_ascii=False, sort_keys=True)
            writer.writerow(flat)


def run_strategy_filter_tightening_board(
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
    payload = run_strategy_filter_tightening_board()
    summary = payload["summary"]
    print(
        "strategy_filter_tightening_board "
        f"rows={summary['rows']} "
        f"actions={summary['by_tightening_action']} "
        f"p0={len(summary['p0_actions'])}"
    )


if __name__ == "__main__":
    main()
