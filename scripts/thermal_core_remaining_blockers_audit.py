#!/usr/bin/env python3
"""Summarize the remaining thermal-core blockers after daily stabilization.

Read-only. This report turns the current "what is still wrong?" state into a
small operator backlog: hard source blockers, strategy proof gaps, and live
readiness blockers. It never places orders and never changes live flags.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR  # noqa: E402

REPORT_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_CONFLICT_JSON = REPORT_DIR / "source_conflict_sensitivity_audit.json"
SOURCE_GRADE_JSON = REPORT_DIR / "source_grade_sensitivity_audit.json"
HARD_SOURCE_DRILLDOWN_JSON = REPORT_DIR / "thermal_core_hard_source_drilldown.json"
STRATEGY_PROMOTION_JSON = REPORT_DIR / "thermal_core_strategy_promotion_audit.json"
LIVE_CORRIDOR_JSON = REPORT_DIR / "thermal_core_live_corridor.json"
PAPER_SIM_JSON = REPORT_DIR / "thermal_core_paper_order_simulator.json"

OUTPUT_JSON = REPORT_DIR / "thermal_core_remaining_blockers_audit.json"
OUTPUT_CSV = REPORT_DIR / "thermal_core_remaining_blockers_audit.csv"
OUTPUT_MD = REPORT_DIR / "thermal_core_remaining_blockers_audit.md"

MIN_PRE_PEAK_ROWS_FOR_REVIEW = 8
MIN_PRE_PEAK_CITIES_FOR_REVIEW = 3


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def report_rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def report_summary(payload: Any) -> Mapping[str, Any]:
    if isinstance(payload, Mapping) and isinstance(payload.get("summary"), Mapping):
        return payload["summary"]
    return {}


def safe_int(value: Any) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def build_payload(
    *,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    source_grade_json: Path = SOURCE_GRADE_JSON,
    hard_source_drilldown_json: Path = HARD_SOURCE_DRILLDOWN_JSON,
    strategy_promotion_json: Path = STRATEGY_PROMOTION_JSON,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    paper_sim_json: Path = PAPER_SIM_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_conflict = read_json(source_conflict_json, {})
    source_grade = read_json(source_grade_json, {})
    hard_source_drilldown = read_json(hard_source_drilldown_json, {})
    strategy = read_json(strategy_promotion_json, {})
    live_corridor = read_json(live_corridor_json, {})
    paper_sim = read_json(paper_sim_json, {})

    rows: list[dict[str, Any]] = []
    hard_conflicts = [
        row for row in report_rows(source_conflict) if row.get("classification") == "hard_source_conflict"
    ]
    hard_grades = [row for row in report_rows(source_grade) if str(row.get("classification") or "").startswith("hard_")]
    hard_conflict_icaos = {str(row.get("icao") or "").upper() for row in hard_conflicts}
    drilldown_by_icao = {str(row.get("icao") or "").upper(): row for row in report_rows(hard_source_drilldown)}

    for row in hard_conflicts:
        icao = str(row.get("icao") or "").upper()
        drilldown = drilldown_by_icao.get(icao, {})
        rows.append(
            {
                "blocker_type": "hard_source_conflict",
                "icao": row.get("icao"),
                "city": row.get("city"),
                "class_or_strategy": "",
                "severity": "live_block",
                "evidence": row.get("blockers") or row.get("source_flags") or "",
                "repair_lane": drilldown.get("repair_lane") or "manual_source_review",
                "repair_priority": drilldown.get("repair_priority") or "P2",
                "status": "city_blocked_only",
                "operator_action": drilldown.get("operator_action")
                or "keep this city out of live; repair/confirm TAF/source divergence before promotion",
            }
        )

    for row in hard_grades:
        icao = str(row.get("icao") or "").upper()
        if icao in hard_conflict_icaos:
            continue
        rows.append(
            {
                "blocker_type": "hard_source_grade",
                "icao": row.get("icao"),
                "city": row.get("city"),
                "class_or_strategy": "",
                "severity": "live_block",
                "evidence": row.get("blockers") or row.get("source_flags") or "",
                "repair_lane": "grade_recovery_watch",
                "repair_priority": "P2",
                "status": "blocked",
                "operator_action": "keep out of live; improve grade or collect clean repeated cycles",
            }
        )

    strategy_rows = report_rows(strategy)
    for row in strategy_rows:
        class_name = str(row.get("class") or row.get("strategy") or "")
        verdict = str(row.get("promotion_verdict") or "")
        if verdict == "eligible_for_operator_live_review":
            continue
        rows.append(
            {
                "blocker_type": "strategy_promotion_gap",
                "icao": "",
                "city": "",
                "class_or_strategy": class_name,
                "severity": "shadow_only",
                "evidence": row.get("promotion_reason") or "",
                "repair_lane": "",
                "repair_priority": "",
                "status": verdict or "collect_more",
                "operator_action": row.get("operator_action") or "collect more proof before live",
            }
        )

    paper_summary = report_summary(paper_sim)
    pre_peak_rows = safe_int((paper_summary.get("simulated_orders_by_label") or {}).get("pre_peak_stall_upper_NO"))
    if pre_peak_rows <= 0:
        pre_peak_rows = safe_int((paper_summary.get("by_label") or {}).get("pre_peak_stall_upper_NO"))
    pre_peak_cities = safe_int(paper_summary.get("cities_with_new_simulated_orders"))
    if pre_peak_rows < MIN_PRE_PEAK_ROWS_FOR_REVIEW or pre_peak_cities < MIN_PRE_PEAK_CITIES_FOR_REVIEW:
        rows.append(
            {
                "blocker_type": "pre_peak_stall_evidence_gap",
                "icao": "",
                "city": "",
                "class_or_strategy": "pre_peak_stall_upper_NO",
                "severity": "shadow_collect",
                "evidence": f"rows={pre_peak_rows}; cities={pre_peak_cities}; need rows>={MIN_PRE_PEAK_ROWS_FOR_REVIEW} and cities>={MIN_PRE_PEAK_CITIES_FOR_REVIEW}",
                "repair_lane": "collect_pre_peak_evidence",
                "repair_priority": "P1",
                "status": "collect_more",
                "operator_action": "keep collecting early paper snapshots; do not live-promote yet",
            }
        )

    live_summary = report_summary(live_corridor)
    if safe_int(live_summary.get("pass_live_corridor")) == 0:
        rows.append(
            {
                "blocker_type": "no_live_pass",
                "icao": "",
                "city": "",
                "class_or_strategy": "post_peak_upper_NO",
                "severity": "no_trade_now",
                "evidence": f"too_expensive={live_summary.get('too_expensive_now')}; missed={live_summary.get('missed_repricing_too_late')}; tradable_now={live_summary.get('tradable_now')}",
                "repair_lane": "wait_for_clean_live_candidate",
                "repair_priority": "P2",
                "status": "no_clean_candidate",
                "operator_action": "do not loosen live blindly; improve earlier pre-peak detection and wait for clean cheap post-peak NO",
            }
        )

    counts = Counter(row["blocker_type"] for row in rows)
    severities = Counter(row["severity"] for row in rows)
    hard_source_cities = sorted({str(row.get("icao") or "").upper() for row in rows if row["severity"] == "live_block" and row.get("icao")})
    repair_lanes = Counter(str(row.get("repair_lane") or "none") for row in rows if row.get("repair_lane"))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_remaining_blockers_audit",
        "read_only": True,
        "source_paths": {
            "source_conflict_sensitivity_audit": str(source_conflict_json),
            "source_grade_sensitivity_audit": str(source_grade_json),
            "thermal_core_hard_source_drilldown": str(hard_source_drilldown_json),
            "thermal_core_strategy_promotion_audit": str(strategy_promotion_json),
            "thermal_core_live_corridor": str(live_corridor_json),
            "thermal_core_paper_order_simulator": str(paper_sim_json),
        },
        "summary": {
            "rows": len(rows),
            "by_blocker_type": dict(counts),
            "by_severity": dict(severities),
            "hard_source_city_count": len(hard_source_cities),
            "hard_source_icaos": hard_source_cities,
            "hard_source_scope": "city_scoped_only",
            "repair_lane_counts": dict(repair_lanes),
            "live_pass": safe_int(live_summary.get("pass_live_corridor")),
            "pre_peak_rows": pre_peak_rows,
            "pre_peak_cities": pre_peak_cities,
            "next_actions": next_actions(rows),
        },
        "rows": rows,
    }


def next_actions(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    actions: list[str] = []
    if any(row.get("blocker_type") == "hard_source_conflict" for row in rows):
        actions.append("repair only hard-source city lanes; do not freeze advisory cities")
    if any(row.get("blocker_type") == "pre_peak_stall_evidence_gap" for row in rows):
        actions.append("collect more pre_peak_stall_upper_NO paper snapshots across cities")
    if any(row.get("class_or_strategy") == "yes_ladder_hot" and row.get("status") == "keep_shadow" for row in rows):
        actions.append("keep YES-LP ladder in shadow until win-rate improves")
    if any(row.get("blocker_type") == "no_live_pass" for row in rows):
        actions.append("wait for clean live-pass instead of loosening live after repricing")
    return actions[:5] or ["no remaining blockers detected"]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "blocker_type",
        "icao",
        "city",
        "class_or_strategy",
        "severity",
        "evidence",
        "repair_lane",
        "repair_priority",
        "status",
        "operator_action",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = report_summary(payload)
    lines = [
        "# Thermal Core Remaining Blockers Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only operator backlog. No orders and no live flags.",
        "",
        "## Summary",
        "",
        f"- By blocker: `{summary.get('by_blocker_type')}`",
        f"- By severity: `{summary.get('by_severity')}`",
        f"- Hard source cities: `{summary.get('hard_source_icaos')}`",
        f"- Hard source scope: `{summary.get('hard_source_scope')}`",
        f"- Repair lanes: `{summary.get('repair_lane_counts')}`",
        f"- Live pass: **{summary.get('live_pass')}**",
        f"- Pre-peak rows/cities: **{summary.get('pre_peak_rows')} / {summary.get('pre_peak_cities')}**",
        f"- Next actions: `{summary.get('next_actions')}`",
        "",
        "| Type | Severity | City/Class | Evidence | Lane | Status | Action |",
        "|---|---|---|---|---|---|---|",
    ]
    rank = {"live_block": 0, "shadow_only": 1, "shadow_collect": 2, "no_trade_now": 3}
    for row in sorted(payload.get("rows") or [], key=lambda item: (rank.get(str(item.get("severity")), 9), str(item.get("blocker_type")))):
        label = row.get("city") or row.get("class_or_strategy") or row.get("icao")
        if row.get("icao"):
            label = f"{label} `{row.get('icao')}`"
        lines.append(
            f"| `{row.get('blocker_type')}` | `{row.get('severity')}` | {label} | "
            f"{row.get('evidence') or ''} | `{row.get('repair_priority') or ''} {row.get('repair_lane') or ''}` | "
            f"`{row.get('status')}` | {row.get('operator_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_remaining_blockers_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_thermal_core_remaining_blockers_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_remaining_blockers_audit "
        f"rows={summary.get('rows')} "
        f"hard_source={summary.get('hard_source_city_count')} "
        f"live_pass={summary.get('live_pass')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
