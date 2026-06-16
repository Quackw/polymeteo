#!/usr/bin/env python3
"""Collect evidence snapshots for remaining source-runtime tails.

Read-only. This does not clear cities, relax gates, enable live trading, change
limits, or place orders. It records what evidence is still needed before weak
source/runtime cities can move from repair into normal watch/simulation.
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
PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
TAIL_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"
SOURCE_BOARD_JSON = ANALYSIS_DIR / "source_quality_execution_board.json"
QUALITY_PLAN_JSON = ANALYSIS_DIR / "quality_closure_action_plan.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_tail_evidence_board.json"
OUTPUT_MD = ANALYSIS_DIR / "source_tail_evidence_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_tail_evidence_board.csv"
JOURNAL_JSONL = ANALYSIS_DIR / "source_tail_evidence_journal.jsonl"

SOURCE_TAILS = {"KBKF", "KMIA", "RPLL", "SBGR", "FACT", "OEJN", "SAEZ"}
SAMPLE_BUILD_TARGETS = {"KMIA", "SBGR", "VILK"}
REPAIR_HOLD_TARGETS = {"OPKC", "FACT", "KBKF", "OEJN", "RPLL", "SAEZ"}
FOLLOWUP_TARGETS = SAMPLE_BUILD_TARGETS | REPAIR_HOLD_TARGETS
TRACKED_RUNTIME_TAILS = SOURCE_TAILS | FOLLOWUP_TARGETS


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value is None:
        return []
    return [item for item in str(value).replace(";", "|").split("|") if item]


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def first_value(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", []):
            return value
    return None


def evidence_lane(icao: str, progress: Mapping[str, Any], work: Mapping[str, Any], source: Mapping[str, Any]) -> tuple[str, str]:
    blockers = set(as_list(progress.get("sample_blockers")))
    if not progress:
        blockers.update(as_list(source.get("sample_blockers")))
    issues = set(as_list(work.get("issues")) + as_list(source.get("issues")))
    action = str(source.get("action") or "")
    repair_lane = str(first_value(progress.get("repair_lane"), work.get("repair_lane"), source.get("repair_lane")) or "")

    if "missing_closeout_evidence_mode" in blockers or repair_lane == "source_c_evidence_upgrade":
        return "collect_closeout_evidence", "need closeout/source-C proof before money review"
    if progress.get("repair_status") == "repair_ready_to_clear_to_watch":
        return "ready_for_clear_review", "one review cycle can move this into normal watch/simulation"
    if progress.get("sample_ok") is True and repair_lane == "advisory_conflict_validation" and not blockers:
        return "collect_clean_samples", "advisory/source conflict is classified as soft; keep clean-cycle evidence"
    if "hard_conflict_not_advisory" in blockers:
        return "resolve_hard_conflict", "settlement/runtime conflict must become advisory or disappear"
    if action == "resolve_source_conflict_then_grade" or "source_conflict" in issues:
        return "repair_source_grade_conflict", "compare settlement actual vs runtime actual; lift only after grade A/B"
    if "runtime_grade_not_AB" in blockers:
        return "repair_runtime_grade", "runtime source grade must become A/B"
    if "runtime_not_fresh_enough" in blockers or "stale_or_weak_issue_still_present" in blockers:
        return "repair_fresh_actual_stream", "fresh actual must stay below required age threshold"
    return "collect_clean_samples", "collect clean samples until repair exit criteria pass"


def sample_build_reason(row: Mapping[str, Any]) -> str:
    remaining = safe_int(row.get("remaining_clean_samples"))
    if row.get("sample_ok") is True:
        return f"clean sample active; needs {remaining} more clean cycles"
    blockers = ", ".join(as_list(row.get("sample_blockers"))) or "sample not clean yet"
    return f"targeted sample build, but blocked by {blockers}"


def repair_hold_reason(row: Mapping[str, Any]) -> str:
    blockers = ", ".join(as_list(row.get("sample_blockers")))
    issues = ", ".join(as_list(row.get("issues")))
    if blockers:
        return f"repair hold: {blockers}"
    if issues:
        return f"repair hold: {issues}"
    return str(row.get("evidence_needed") or "repair hold: awaiting clean evidence")


def followup_target_rows(out_rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    row_map = {str(row.get("icao") or "").upper(): row for row in out_rows}
    targets: list[dict[str, Any]] = []
    for icao in sorted(FOLLOWUP_TARGETS):
        row = row_map.get(icao)
        if not row:
            targets.append(
                {
                    "icao": icao,
                    "present_in_repair_board": False,
                    "status": "not_active_in_repair",
                    "lane": "none",
                    "clean_samples": "n/a",
                    "reason": "not in current repair board; monitor for regression, no action this cycle",
                }
            )
            continue
        if icao in SAMPLE_BUILD_TARGETS:
            reason = sample_build_reason(row)
        else:
            reason = repair_hold_reason(row)
        status = str(row.get("repair_status") or "unknown")
        if status == "unknown":
            targets.append(
                {
                    "icao": icao,
                    "city": row.get("city"),
                    "present_in_repair_board": False,
                    "status": "watch_only_followup",
                    "lane": row.get("evidence_lane"),
                    "clean_samples": f"{row.get('consecutive_pass')}/{row.get('required_clean_samples')}",
                    "remaining_clean_samples": row.get("remaining_clean_samples"),
                    "reason": f"{reason}; watch backlog only, not active runtime repair this cycle",
                }
            )
            continue
        targets.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "present_in_repair_board": True,
                "status": status,
                "lane": row.get("evidence_lane"),
                "clean_samples": f"{row.get('consecutive_pass')}/{row.get('required_clean_samples')}",
                "remaining_clean_samples": row.get("remaining_clean_samples"),
                "reason": reason,
            }
        )
    return targets


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    progress_map = by_icao(read_json(PROGRESS_JSON))
    work_map = by_icao(read_json(WORKLIST_JSON))
    tail_map = by_icao(read_json(TAIL_JSON))
    source_map = by_icao(read_json(SOURCE_BOARD_JSON))
    plan_rows = rows(read_json(QUALITY_PLAN_JSON))

    icaos = {
        icao
        for icao in TRACKED_RUNTIME_TAILS
        if icao in progress_map or icao in work_map or icao in tail_map or icao in source_map
    }
    icaos.update(icao for icao, row in progress_map.items() if row.get("repair_status") != "repair_ready_to_clear_to_watch")
    icaos.update(icao for icao, row in source_map.items() if row.get("repair_status") in {"still_blocked", "collecting_clean_samples"})

    out_rows: list[dict[str, Any]] = []
    for icao in sorted(icaos):
        progress = progress_map.get(icao, {})
        work = work_map.get(icao, {})
        tail = tail_map.get(icao, {})
        source = source_map.get(icao, {})
        lane, needed = evidence_lane(icao, progress, work, source)
        required = safe_int(first_value(progress.get("required_clean_samples"), source.get("required_clean_samples")), 3)
        passed = safe_int(first_value(progress.get("consecutive_pass"), source.get("consecutive_pass")), 0)
        remaining = max(0, required - passed)
        blockers = set(as_list(progress.get("sample_blockers")))
        if not progress:
            blockers.update(as_list(source.get("sample_blockers")))
        blocker_list = sorted(blockers)
        issues = sorted(set(as_list(work.get("issues")) + as_list(tail.get("issues")) + as_list(source.get("issues"))))
        plan_actions = [
            str(row.get("action"))
            for row in plan_rows
            if isinstance(row, Mapping) and str(row.get("icao") or "").upper() == icao and row.get("action")
        ]
        out_rows.append(
            {
                "icao": icao,
                "city": first_value(progress.get("city"), work.get("city"), source.get("city")),
                "evidence_lane": lane,
                "evidence_needed": needed,
                "repair_status": first_value(progress.get("repair_status"), source.get("repair_status"), "unknown"),
                "repair_lane": first_value(progress.get("repair_lane"), work.get("repair_lane"), source.get("repair_lane")),
                "priority": first_value(progress.get("priority"), work.get("priority"), source.get("priority"), "P1"),
                "runtime_source_grade": first_value(progress.get("runtime_source_grade"), work.get("runtime_source_grade"), source.get("runtime_source_grade")),
                "passport_source_grade": first_value(progress.get("passport_source_grade"), work.get("passport_source_grade"), source.get("passport_source_grade")),
                "fastest_obs_age_min": first_value(progress.get("fastest_obs_age_min"), work.get("fastest_obs_age_min"), source.get("fastest_obs_age_min")),
                "city_qc_age_min": first_value(progress.get("city_qc_age_min"), work.get("city_qc_age_min"), source.get("city_qc_age_min")),
                "consecutive_pass": passed,
                "required_clean_samples": required,
                "remaining_clean_samples": remaining,
                "sample_ok": progress.get("sample_ok"),
                "sample_blockers": blocker_list,
                "issues": issues,
                "plan_actions": sorted(set(plan_actions)),
                "money_allowed_by_this_report": False,
            }
        )

    order = {
        "resolve_hard_conflict": 0,
        "repair_source_grade_conflict": 1,
        "repair_runtime_grade": 2,
        "repair_fresh_actual_stream": 3,
        "collect_closeout_evidence": 4,
        "collect_clean_samples": 5,
        "ready_for_clear_review": 6,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("evidence_lane")), 9), str(row.get("priority") or "P9"), str(row.get("icao"))))
    by_lane = Counter(str(row.get("evidence_lane")) for row in out_rows)
    tracked_followup_rows = [
        row
        for row in out_rows
        if str(row.get("icao")) in TRACKED_RUNTIME_TAILS and str(row.get("repair_status") or "") != "unknown"
    ]
    active_runtime_rows = [row for row in out_rows if str(row.get("repair_status") or "") != "unknown"]
    sample_build_rows = [row for row in out_rows if str(row.get("icao")) in SAMPLE_BUILD_TARGETS]
    repair_hold_rows = [row for row in out_rows if str(row.get("icao")) in REPAIR_HOLD_TARGETS]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_tail_evidence_journal",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "source_tail_rows": len(active_runtime_rows),
            "tracked_followup_rows": len(tracked_followup_rows),
            "by_evidence_lane": dict(by_lane),
            "still_blocked": sum(1 for row in out_rows if row.get("repair_status") == "still_blocked"),
            "ready_for_clear_review": sum(1 for row in out_rows if row.get("evidence_lane") == "ready_for_clear_review"),
            "remaining_source_tails": [
                row.get("icao")
                for row in active_runtime_rows
                if row.get("evidence_lane") != "ready_for_clear_review"
            ],
            "sample_build_targets": [
                {
                    "icao": row.get("icao"),
                    "city": row.get("city"),
                    "status": row.get("repair_status"),
                    "lane": row.get("evidence_lane"),
                    "clean_samples": f"{row.get('consecutive_pass')}/{row.get('required_clean_samples')}",
                    "remaining_clean_samples": row.get("remaining_clean_samples"),
                    "reason": sample_build_reason(row),
                }
                for row in sample_build_rows
            ],
            "repair_hold_targets": [
                {
                    "icao": row.get("icao"),
                    "city": row.get("city"),
                    "status": row.get("repair_status"),
                    "lane": row.get("evidence_lane"),
                    "clean_samples": f"{row.get('consecutive_pass')}/{row.get('required_clean_samples')}",
                    "reason": repair_hold_reason(row),
                }
                for row in repair_hold_rows
            ],
            "followup_targets": followup_target_rows(out_rows),
            "top_collect_now": [
                {
                    "icao": row.get("icao"),
                    "lane": row.get("evidence_lane"),
                    "remaining_clean_samples": row.get("remaining_clean_samples"),
                    "blockers": row.get("sample_blockers"),
                }
                for row in out_rows[:7]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "progress_json": str(PROGRESS_JSON),
            "worklist_json": str(WORKLIST_JSON),
            "tail_json": str(TAIL_JSON),
            "source_board_json": str(SOURCE_BOARD_JSON),
            "quality_plan_json": str(QUALITY_PLAN_JSON),
            "journal_jsonl": str(JOURNAL_JSONL),
        },
    }


def journal_snapshot(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "timestamp_utc": payload.get("generated_at_utc"),
        "summary": payload.get("summary"),
        "rows": [
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "evidence_lane": row.get("evidence_lane"),
                "repair_status": row.get("repair_status"),
                "runtime_source_grade": row.get("runtime_source_grade"),
                "fastest_obs_age_min": row.get("fastest_obs_age_min"),
                "consecutive_pass": row.get("consecutive_pass"),
                "required_clean_samples": row.get("required_clean_samples"),
                "sample_blockers": row.get("sample_blockers"),
                "issues": row.get("issues"),
            }
            for row in payload.get("rows") or []
            if isinstance(row, Mapping)
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Tail Evidence Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Source tails: **{summary.get('source_tail_rows')}**",
        f"- By lane: `{summary.get('by_evidence_lane')}`",
        f"- Still blocked: **{summary.get('still_blocked')}**",
        f"- Sample build targets: `{summary.get('sample_build_targets')}`",
        f"- Repair hold targets: `{summary.get('repair_hold_targets')}`",
        f"- Follow-up targets: `{summary.get('followup_targets')}`",
        "",
        "| Lane | ICAO | City | Status | Grade | Samples | Blockers | Evidence needed |",
        "|---|---:|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("sample_blockers") or []) or "—"
        lines.append(
            "| {lane} | `{icao}` | {city} | {status} | {grade} | {passed}/{required} | {blockers} | {needed} |".format(
                lane=row.get("evidence_lane"),
                icao=row.get("icao"),
                city=row.get("city"),
                status=row.get("repair_status"),
                grade=row.get("runtime_source_grade"),
                passed=row.get("consecutive_pass"),
                required=row.get("required_clean_samples"),
                blockers=blockers,
                needed=row.get("evidence_needed"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "evidence_lane",
    "icao",
    "city",
    "repair_status",
    "repair_lane",
    "priority",
    "runtime_source_grade",
    "passport_source_grade",
    "fastest_obs_age_min",
    "city_qc_age_min",
    "consecutive_pass",
    "required_clean_samples",
    "remaining_clean_samples",
    "sample_blockers",
    "issues",
    "evidence_needed",
]


def write_outputs(payload: Mapping[str, Any], append_journal: bool = True) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))
    if append_journal:
        with JOURNAL_JSONL.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(journal_snapshot(payload), ensure_ascii=False, sort_keys=True) + "\n")


def run_source_tail_evidence_journal() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> None:
    payload = run_source_tail_evidence_journal()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
