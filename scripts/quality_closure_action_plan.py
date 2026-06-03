#!/usr/bin/env python3
"""Action plan to close the remaining Polymeteo quality gates.

Read-only. This report does not relax filters, enable live trading, change
limits, or send orders. It converts the command-center gates into a small
operator queue:

- source runtime tails that must be repaired or sampled;
- forward-clean candidates that must prove a pre-move signal.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUALITY_CENTER_JSON = ANALYSIS_DIR / "polymeteo_quality_command_center.json"
SOURCE_BOARD_JSON = ANALYSIS_DIR / "source_quality_execution_board.json"
SOURCE_TAIL_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"
SOURCE_RECONCILIATION_JSON = ANALYSIS_DIR / "source_core_blocker_reconciliation_board.json"
SIGNAL_BOARD_JSON = ANALYSIS_DIR / "signal_quality_execution_board.json"
BUCKET_LADDER_HEALTH_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "quality_closure_action_plan.json"
OUTPUT_MD = ANALYSIS_DIR / "quality_closure_action_plan.md"
OUTPUT_CSV = ANALYSIS_DIR / "quality_closure_action_plan.csv"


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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def source_action(row: Mapping[str, Any], tail: Mapping[str, Any] | None) -> tuple[str, str, int]:
    action = str(row.get("action") or "")
    blockers = [str(item) for item in row.get("sample_blockers") or []]
    icao = str(row.get("icao") or "")
    if action == "monitor_clean_samples":
        remaining = max(0, safe_int(row.get("required_clean_samples")) - safe_int(row.get("consecutive_pass")))
        return "collect_clean_samples", f"{icao}: keep sampling; needs {remaining} clean cycles", remaining
    if "runtime_grade_not_AB" in blockers:
        flags = str((tail or {}).get("source_flags") or "")
        if "source_conflict" in (tail or {}).get("issues", []):
            return "repair_source_grade_conflict", f"{icao}: runtime grade D with source conflict; compare settlement actual vs runtime actual and lift only after QC grade A/B", 1
        if flags:
            return "repair_weak_runtime_flags", f"{icao}: runtime grade D from flags `{flags}`; refresh source QC/support and require A/B", 1
        return "repair_runtime_grade", f"{icao}: runtime grade must become A/B", 1
    if "hard_conflict_not_advisory" in blockers:
        return "resolve_hard_conflict", f"{icao}: source conflict must become advisory or disappear", 1
    if "missing_closeout_evidence_mode" in blockers:
        remaining = max(1, safe_int(row.get("required_clean_samples")) - safe_int(row.get("consecutive_pass")))
        return "collect_closeout_evidence", f"{icao}: collect closeout evidence/source-C proof; needs evidence cycles", remaining
    return "review_source_tail", f"{icao}: review source tail blockers {blockers}", 1


def reconciliation_source_action(row: Mapping[str, Any]) -> tuple[str, str, int, str]:
    icao = str(row.get("icao") or "")
    category = str(row.get("category") or "")
    if category == "runtime_repair_active":
        return (
            "repair_runtime_source",
            f"{icao}: active runtime/source repair; fix `{row.get('repair_lane')}` then require clean samples",
            1,
            "P0",
        )
    if category == "clean_sample_collection":
        remaining = max(1, safe_int(row.get("required_clean_samples")) - safe_int(row.get("consecutive_pass")))
        return (
            "collect_clean_samples",
            f"{icao}: source has moved past active repair; needs {remaining} more clean cycles",
            remaining,
            "P1",
        )
    if category == "source_evidence_watch":
        return (
            "collect_source_evidence",
            f"{icao}: core blocks money on source grade/evidence, but no runtime repair is active",
            1,
            "P1",
        )
    if category == "clearance_ready":
        return (
            "run_clearance_review",
            f"{icao}: sample threshold passed; run/persist clear-to-watch review",
            1,
            "P1",
        )
    if category == "board_state_mismatch":
        return (
            "refresh_board_state",
            f"{icao}: clearance and city-money/source boards disagree",
            1,
            "P0",
        )
    if category in {"cleared_normal_watch", "late_closeout_context", "late_not_source_repair", "warning_not_money_source_block"}:
        return (
            "normal_watch_or_lesson",
            f"{icao}: not a source repair blocker; keep watch/lesson until timing and signal align",
            0,
            "P2",
        )
    return (
        "review_source_reconciliation",
        f"{icao}: review reconciliation category `{category}`",
        1,
        "P1",
    )


def signal_action(row: Mapping[str, Any]) -> tuple[str, str, int]:
    icao = str(row.get("icao") or "")
    action = str(row.get("action") or "")
    blockers = [str(item) for item in row.get("blockers") or []]
    if action == "ladder_shape_review":
        return "wait_ladder_shape", f"{icao}: pre-signal exists; wait for local neighbor ladder and lift confirmation", 1
    if action == "repair_source_before_signal":
        return "repair_source_before_forward", f"{icao}: signal cannot count until source layer clears", 1
    if action == "price_too_high":
        return "too_expensive_for_forward", f"{icao}: price already above forward entry band; training only", 1
    if action == "too_late_after_fact":
        return "after_fact_training_only", f"{icao}: move already happened; keep as learning evidence", 1
    return "monitor_signal", f"{icao}: monitor signal blockers {blockers}", 1


def bucket_ladder_action(row: Mapping[str, Any]) -> tuple[str, str, int, str]:
    icao = str(row.get("icao") or "")
    action = str(row.get("action") or "")
    detail = str(row.get("detail") or "")
    priority = str(row.get("priority") or "P1")
    if action == "repair_market_bucket_coverage":
        return action, f"{icao}: {detail}", max(1, safe_int(row.get("market_gap_rows"))), "P0"
    if action in {"repair_quote_coverage", "repair_partial_quote_coverage"}:
        missing = row.get("missing_quote_buckets")
        remaining = len(missing) if isinstance(missing, list) else 1
        return action, f"{icao}: {detail}", max(1, remaining), "P0" if action == "repair_quote_coverage" else "P1"
    if action == "verify_quote_coverage":
        return action, f"{icao}: {detail}", 1, "P1"
    if action in {"repair_probability_surface", "collect_source_evidence", "run_clearance_review", "refresh_board_state"}:
        return action, f"{icao}: {detail}", 1, "P1" if priority not in {"P0", "P1"} else priority
    return action, f"{icao}: {detail}", 0, "P2"


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    quality = read_json(QUALITY_CENTER_JSON)
    source_rows = rows(read_json(SOURCE_BOARD_JSON))
    tail_map = by_icao(read_json(SOURCE_TAIL_JSON))
    reconciliation_rows = rows(read_json(SOURCE_RECONCILIATION_JSON))
    signal_rows = rows(read_json(SIGNAL_BOARD_JSON))
    bucket_ladder_rows = rows(read_json(BUCKET_LADDER_HEALTH_JSON))

    plan_rows: list[dict[str, Any]] = []
    actionable_reconciliation = [
        row
        for row in reconciliation_rows
        if str(row.get("category") or "")
        in {
            "runtime_repair_active",
            "clean_sample_collection",
            "source_evidence_watch",
            "clearance_ready",
            "board_state_mismatch",
        }
    ]
    if actionable_reconciliation:
        for row in actionable_reconciliation:
            action, detail, remaining, priority = reconciliation_source_action(row)
            plan_rows.append(
                {
                    "priority": priority,
                    "layer": "source",
                    "icao": row.get("icao"),
                    "city": row.get("city"),
                    "action": action,
                    "remaining_units": remaining,
                    "detail": detail,
                    "source_category": row.get("category"),
                    "money_allowed_by_this_report": False,
                }
            )
    else:
        for row in source_rows:
            action, detail, remaining = source_action(row, tail_map.get(str(row.get("icao") or "").upper()))
            plan_rows.append(
                {
                    "priority": "P0" if action.startswith("repair") or action == "resolve_hard_conflict" else "P1",
                    "layer": "source",
                    "icao": row.get("icao"),
                    "city": row.get("city"),
                    "action": action,
                    "remaining_units": remaining,
                    "detail": detail,
                    "money_allowed_by_this_report": False,
                }
            )
    for row in signal_rows[:6]:
        action, detail, remaining = signal_action(row)
        if action in {"after_fact_training_only", "too_expensive_for_forward"}:
            priority = "P2"
        elif action == "repair_source_before_forward":
            priority = "P0"
        else:
            priority = "P1"
        plan_rows.append(
            {
                "priority": priority,
                "layer": "signal",
                "icao": row.get("icao"),
                "city": row.get("city"),
                "action": action,
                "remaining_units": remaining,
                "detail": detail,
                "score": row.get("score"),
                "price": row.get("current_price"),
                "money_allowed_by_this_report": False,
            }
        )
    for row in bucket_ladder_rows:
        raw_action = str(row.get("action") or "")
        if raw_action not in {
            "repair_market_bucket_coverage",
            "repair_quote_coverage",
            "repair_partial_quote_coverage",
            "verify_quote_coverage",
            "repair_probability_surface",
        }:
            continue
        action, detail, remaining, priority = bucket_ladder_action(row)
        plan_rows.append(
            {
                "priority": priority,
                "layer": "bucket_ladder",
                "icao": row.get("icao"),
                "city": row.get("city"),
                "action": action,
                "remaining_units": remaining,
                "detail": detail,
                "surface_status": row.get("surface_status"),
                "quote_status": row.get("quote_status"),
                "evidence_status": row.get("evidence_status"),
                "source_status": row.get("source_status"),
                "money_allowed_by_this_report": False,
            }
        )
    order = {"P0": 0, "P1": 1, "P2": 2}
    plan_rows.sort(key=lambda row: (order.get(str(row.get("priority")), 9), str(row.get("layer")), str(row.get("icao"))))
    by_action = Counter(str(row.get("action")) for row in plan_rows)
    qc_summary = quality.get("summary") if isinstance(quality.get("summary"), Mapping) else {}
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "quality_closure_action_plan",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "quality_close_percent": qc_summary.get("quality_close_percent"),
            "open_required_gates": qc_summary.get("quality_open_required_gates"),
            "rows": len(plan_rows),
            "p0_rows": sum(1 for row in plan_rows if row.get("priority") == "P0"),
            "p1_rows": sum(1 for row in plan_rows if row.get("priority") == "P1"),
            "by_action": dict(by_action),
            "source_reconciliation_used": bool(actionable_reconciliation),
            "source_runtime_repair_icaos": [
                row.get("icao")
                for row in plan_rows
                if row.get("layer") == "source" and row.get("action") == "repair_runtime_source"
            ],
            "source_clean_sample_icaos": [
                row.get("icao")
                for row in plan_rows
                if row.get("layer") == "source" and row.get("action") == "collect_clean_samples"
            ],
            "source_evidence_watch_icaos": [
                row.get("icao")
                for row in plan_rows
                if row.get("layer") == "source" and row.get("action") == "collect_source_evidence"
            ],
            "bucket_ladder_health_icaos": sorted(
                {
                    row.get("icao")
                    for row in plan_rows
                    if row.get("layer") == "bucket_ladder" and row.get("icao")
                }
            ),
            "quote_coverage_repair_icaos": sorted(
                {
                    row.get("icao")
                    for row in plan_rows
                    if row.get("layer") == "bucket_ladder"
                    and row.get("action") in {"repair_quote_coverage", "repair_partial_quote_coverage", "verify_quote_coverage"}
                    and row.get("icao")
                }
            ),
            "market_gap_repair_icaos": sorted(
                {
                    row.get("icao")
                    for row in plan_rows
                    if row.get("layer") == "bucket_ladder" and row.get("action") == "repair_market_bucket_coverage" and row.get("icao")
                }
            ),
            "next_three": [
                {
                    "priority": row.get("priority"),
                    "layer": row.get("layer"),
                    "icao": row.get("icao"),
                    "action": row.get("action"),
                    "detail": row.get("detail"),
                }
                for row in plan_rows[:3]
            ],
        },
        "rows": plan_rows,
        "source_paths": {
            "quality_center": str(QUALITY_CENTER_JSON),
            "source_board": str(SOURCE_BOARD_JSON),
            "source_tail": str(SOURCE_TAIL_JSON),
            "source_reconciliation": str(SOURCE_RECONCILIATION_JSON),
            "signal_board": str(SIGNAL_BOARD_JSON),
            "bucket_ladder_health": str(BUCKET_LADDER_HEALTH_JSON),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Quality Closure Action Plan",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Quality close: **{s.get('quality_close_percent')}%**",
        f"- Open required gates: **{s.get('open_required_gates')}**",
        f"- P0/P1 rows: **{s.get('p0_rows')} / {s.get('p1_rows')}**",
        f"- Source reconciliation used: **{s.get('source_reconciliation_used')}**",
        f"- Runtime repair: `{s.get('source_runtime_repair_icaos')}`",
        f"- Clean samples: `{s.get('source_clean_sample_icaos')}`",
        f"- Source evidence watch: `{s.get('source_evidence_watch_icaos')}`",
        f"- Bucket/ladder queue: `{s.get('bucket_ladder_health_icaos')}`",
        f"- Quote coverage repair: `{s.get('quote_coverage_repair_icaos')}`",
        f"- Market gap repair: `{s.get('market_gap_repair_icaos')}`",
        "",
        "| Priority | Layer | ICAO | City | Action | Remaining | Detail |",
        "|---|---|---:|---|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| {priority} | {layer} | `{icao}` | {city} | {action} | {remaining} | {detail} |".format(
                    priority=row.get("priority"),
                    layer=row.get("layer"),
                    icao=row.get("icao"),
                    city=row.get("city"),
                    action=row.get("action"),
                    remaining=row.get("remaining_units"),
                    detail=row.get("detail"),
                )
            )
    return "\n".join(lines) + "\n"


CSV_FIELDS = ["priority", "layer", "icao", "city", "action", "remaining_units", "score", "price", "detail"]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_quality_closure_action_plan() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_quality_closure_action_plan()
    s = payload["summary"]
    print(
        "quality_closure_action_plan "
        f"close={s.get('quality_close_percent')} p0={s.get('p0_rows')} p1={s.get('p1_rows')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
