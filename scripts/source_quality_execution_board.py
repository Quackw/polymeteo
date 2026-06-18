#!/usr/bin/env python3
"""Concrete execution board for source-quality repairs.

Read-only. Turns runtime repair progress into exact repair actions for the
remaining source tails so the operator sees what to do next per city.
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
from scripts.source_runtime_repair_clearance_review import (  # noqa: E402
    run_source_runtime_repair_clearance_review,
)
from scripts.source_runtime_repair_progress import (  # noqa: E402
    run_source_runtime_repair_progress,
)
from scripts.source_runtime_repair_worklist import (  # noqa: E402
    run_source_runtime_repair_worklist,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
TAIL_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_quality_execution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "source_quality_execution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_quality_execution_board.csv"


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


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def artifact_is_fresh(path: Path, *, generated_at_utc: str | None, max_age_sec: int = 60) -> bool:
    payload = read_json(path)
    artifact_time = parse_dt(payload.get("generated_at_utc"))
    current_time = parse_dt(generated_at_utc) if generated_at_utc else datetime.now(timezone.utc)
    if current_time is None:
        return False
    sample_windows = [
        next_sample_at
        for row in rows(payload)
        for next_sample_at in [parse_dt(row.get("next_sample_eligible_at_utc"))]
        if next_sample_at is not None
    ]
    if sample_windows and all(current_time < next_sample_at for next_sample_at in sample_windows):
        return True
    if artifact_time is None or current_time is None:
        return False
    return 0 <= (current_time - artifact_time).total_seconds() <= max_age_sec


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


def active_cleared_icaos(payload: Mapping[str, Any]) -> set[str]:
    out: set[str] = set()
    for row in rows(payload):
        verdict = str(row.get("clearance_verdict") or "")
        scope = str(row.get("row_scope") or "")
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        if verdict not in {"clear_to_watch", "clear_to_watch_with_evidence_note"}:
            continue
        if scope and scope != "active_repair_review":
            continue
        out.add(icao)
    return out


def refresh_runtime_repair_chain_if_canonical(
    *,
    progress_json: Path,
    worklist_json: Path,
    clearance_json: Path,
    generated_at_utc: str | None = None,
) -> None:
    if (
        progress_json != PROGRESS_JSON
        or worklist_json != WORKLIST_JSON
        or clearance_json != CLEARANCE_JSON
    ):
        return
    if artifact_is_fresh(progress_json, generated_at_utc=generated_at_utc):
        run_source_runtime_repair_clearance_review()
        return
    run_source_runtime_repair_worklist()
    run_source_runtime_repair_progress()
    run_source_runtime_repair_clearance_review()


def issue_list(row: Mapping[str, Any] | None) -> list[str]:
    if not row:
        return []
    issues = row.get("issues")
    if isinstance(issues, list):
        return [str(item) for item in issues if str(item)]
    return [item for item in str(issues or "").replace(";", "|").split("|") if item]


def preferred_weather_brain_action(worklist: Mapping[str, Any] | None) -> str:
    if not worklist:
        return ""
    return str(
        worklist.get("weather_brain_next_action")
        or worklist.get("weather_brain_recommended_action")
        or worklist.get("next_action")
        or ""
    ).strip()


def action_for(progress: Mapping[str, Any], worklist: Mapping[str, Any] | None, tail: Mapping[str, Any] | None) -> tuple[str, str]:
    blockers = [str(item) for item in progress.get("sample_blockers") or []]
    issues = set(issue_list(worklist) + issue_list(tail))
    repair_lane = str(progress.get("repair_lane") or "")
    weather_brain_action = preferred_weather_brain_action(worklist)
    if progress.get("repair_status") == "repair_ready_to_clear_to_watch":
        return "clear_to_watch_review", "remove from repair queue after one more board refresh; keep watch/shadow only"
    if repair_lane == "source_c_evidence_upgrade":
        return (
            "source_c_evidence_upgrade",
            str(weather_brain_action or "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"),
        )
    if (
        repair_lane == "weak_runtime_source_repair"
        and weather_brain_action
        and ("source_conflict" in issues or "taf" in weather_brain_action.lower() or "observed-source" in weather_brain_action.lower())
    ):
        return "repair_source_context_then_grade", weather_brain_action
    if "runtime_grade_not_AB" in blockers and "stale_or_weak_issue_still_present" in blockers:
        if "source_conflict" in issues:
            return "resolve_source_conflict_then_grade", "compare settlement actual vs runtime actual and pin preferred source before grade lift"
        return "repair_runtime_grade", "refresh runtime actual path so grade becomes A/B and stale/weak flags disappear"
    if "runtime_grade_not_AB" in blockers:
        return "repair_runtime_grade", "promote only after runtime source grade is A/B for required clean samples"
    if "stale_or_weak_issue_still_present" in blockers:
        return "remove_stale_weak_flag", "fix stale METAR/nearby support flag or mark it advisory-only if settlement fact is clean"
    if blockers:
        return "clear_sample_blockers", "; ".join(blockers)
    return "monitor_clean_samples", "collect required clean samples before money review"


def execution_priority(progress: Mapping[str, Any], action: str) -> str:
    if action == "clear_to_watch_review":
        return "P2"
    if action in {"monitor_clean_samples", "source_c_evidence_upgrade"}:
        return "P2"
    if str(progress.get("repair_status") or "") == "still_blocked":
        return "P1"
    explicit = str(progress.get("priority") or "").strip().upper()
    return explicit if explicit in {"P0", "P1", "P2"} else "P2"


def immediate_operator_state_for_execution(progress: Mapping[str, Any], action: str) -> str:
    explicit = str(progress.get("immediate_operator_state") or "").strip()
    if explicit:
        return explicit
    if action == "monitor_clean_samples":
        return "collecting_clean_samples"
    if action == "clear_to_watch_review":
        return "ready_to_clear_review"
    if str(progress.get("repair_status") or "") == "still_blocked":
        return "repair_blocked"
    return "repair_review_ready"


def closure_criterion_for_execution(
    progress: Mapping[str, Any],
    *,
    action: str,
    action_detail: str,
    immediate_operator_state: str,
) -> str:
    required = progress.get("required_clean_samples")
    passed = progress.get("consecutive_pass")
    blockers = [str(item) for item in progress.get("sample_blockers") or [] if str(item)]
    repair_status = str(progress.get("repair_status") or "")
    if action == "monitor_clean_samples":
        if required is not None and passed is not None:
            return f"collect {required} clean samples for this lane; current clean streak is {passed}"
        return "keep collecting clean samples until required threshold is met"
    if action == "clear_to_watch_review":
        return "one more board refresh confirms clearance, then remove from active repair queue and keep watch/shadow only"
    if action == "source_c_evidence_upgrade":
        return "source-C evidence remains support-only and strict-clean evidence is documented before promotion review"
    if repair_status == "still_blocked" or immediate_operator_state == "repair_blocked":
        return "sample blockers clear: " + ", ".join(blockers) if blockers else "repair blocker clears on the next progress board"
    return action_detail or "operator action no longer appears in source quality execution board"


def operator_decision_basis_for_execution(
    progress: Mapping[str, Any],
    *,
    worklist: Mapping[str, Any] | None,
    action: str,
    immediate_operator_state: str,
) -> str:
    parts = [
        f"repair_status={progress.get('repair_status')}",
        f"repair_lane={progress.get('repair_lane')}",
        f"action={action}",
        f"immediate_operator_state={immediate_operator_state}",
    ]
    if progress.get("consecutive_pass") is not None or progress.get("required_clean_samples") is not None:
        parts.append(f"clean_samples={progress.get('consecutive_pass')}/{progress.get('required_clean_samples')}")
    blockers = [str(item) for item in progress.get("sample_blockers") or [] if str(item)]
    if blockers:
        parts.append("sample_blockers=" + ",".join(blockers))
    issues = issue_list(worklist)
    if issues:
        parts.append("issues=" + ",".join(issues[:6]))
    return "; ".join(parts)


def sample_window_state_for_execution(progress: Mapping[str, Any], *, generated_at_utc: str | None) -> str | None:
    explicit = str(progress.get("sample_window_state") or "").strip()
    next_eligible = parse_dt(progress.get("next_sample_eligible_at_utc"))
    current = parse_dt(generated_at_utc) if generated_at_utc else datetime.now(timezone.utc)
    if explicit in {
        "waiting_next_sample_window",
        "counted_current_sample",
        "duplicate_or_unchanged_sample",
    } and next_eligible is not None and current is not None and current >= next_eligible:
        return "sample_window_due"
    if explicit:
        return explicit
    if (
        bool(progress.get("sample_counted")) is True
        and next_eligible is not None
        and current is not None
        and current < next_eligible
    ):
        return "waiting_next_sample_window"
    return None


def sample_window_next_action(progress: Mapping[str, Any], fallback: str, *, sample_window_state: str | None) -> str:
    next_eligible = str(progress.get("next_sample_eligible_at_utc") or "").strip()
    if sample_window_state == "sample_window_due":
        return "refresh source runtime progress now; next clean-sample window is due"
    wait_states = {
        "waiting_next_sample_window",
        "counted_current_sample",
        "duplicate_or_unchanged_sample",
    }
    if sample_window_state in wait_states and next_eligible:
        return f"wait for next clean-sample window at {next_eligible}; then refresh source runtime progress"
    return fallback


def clean_samples_remaining(progress: Mapping[str, Any]) -> int | None:
    try:
        required = int(progress.get("required_clean_samples"))
        passed = int(progress.get("consecutive_pass"))
    except (TypeError, ValueError):
        return None
    return max(0, required - passed)


def drilldown_queue_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    summary = payload.get("summary")
    if not isinstance(summary, Mapping):
        return []
    queue = summary.get("source_repair_priority_queue")
    return [row for row in queue if isinstance(row, Mapping)] if isinstance(queue, list) else []


def fallback_action_for_drilldown(row: Mapping[str, Any]) -> str:
    repair_queue = str(row.get("repair_queue") or "")
    if repair_queue == "observed_source_split_replay":
        return "replay_observed_source_split"
    if repair_queue == "post_peak_closeout_replay":
        return "replay_post_peak_closeout"
    if repair_queue == "nocturnal_daymax_replay":
        return "replay_nocturnal_daymax_context"
    if repair_queue == "source_preference_review":
        return "review_source_preference"
    if repair_queue == "taf_context_or_bypass":
        return "restore_taf_context_or_bypass"
    return "monitor_source_replay_queue"


def drilldown_detail_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return by_icao(payload)


def drilldown_immediate_operator_state(row: Mapping[str, Any]) -> str:
    replay_state = str(row.get("replay_evidence_state") or "")
    replay_status = str(row.get("replay_current_status") or "")
    operator_state = str(row.get("replay_operator_state") or "")
    timing_status = str(row.get("city_timing_status") or "")
    if (
        replay_state == "current_truth_pending"
        or replay_status == "pending_truth_replay"
        or operator_state.startswith("wait_")
    ):
        return "wait_current_truth_and_timing"
    if timing_status in {"preheat_wait", "post_window_wait", "outside_entry_window"}:
        return "wait_for_timing_window"
    return "repair_review_ready"


def drilldown_action_detail(row: Mapping[str, Any], action: str) -> str:
    immediate_state = drilldown_immediate_operator_state(row)
    if immediate_state.startswith("wait_"):
        return str(
            row.get("replay_operator_action")
            or row.get("city_timing_recommended_action")
            or row.get("next_action")
            or row.get("suggested_source_repair_step")
            or action
        )
    if action == "review_source_preference":
        return "operator_review_source_preference_keep_tg_suppressed"
    return str(row.get("next_action") or row.get("suggested_source_repair_step") or action)


def build_fallback_rows_from_drilldown(
    source_drilldown_payload: Mapping[str, Any],
    *,
    exclude_icaos: set[str] | None = None,
) -> list[dict[str, Any]]:
    out_rows: list[dict[str, Any]] = []
    excluded = exclude_icaos or set()
    detail_by_icao = drilldown_detail_by_icao(source_drilldown_payload)
    for row in drilldown_queue_rows(source_drilldown_payload):
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        if icao in excluded:
            continue
        detail = detail_by_icao.get(icao, {})
        merged_row = {**dict(detail), **dict(row)}
        priority = str(row.get("priority") or row.get("replay_priority") or "P2").strip().upper()
        if priority not in {"P0", "P1", "P2"}:
            priority = "P2"
        action = fallback_action_for_drilldown(merged_row)
        immediate_state = drilldown_immediate_operator_state(merged_row)
        action_detail = drilldown_action_detail(merged_row, action)
        blocker_tokens = [
            token
            for token in (
                str(merged_row.get("root_cause") or "").strip(),
                str(merged_row.get("current_flow_block_type") or "").strip(),
                str(merged_row.get("repair_queue") or "").strip(),
            )
            if token
        ]
        out_rows.append(
            {
                "icao": icao,
                "city": merged_row.get("city"),
                "repair_status": "watch_only_followup",
                "repair_lane": "source_drilldown_watch_queue",
                "row_scope": "source_drilldown_watch_followup",
                "immediate_operator_state": immediate_state,
                "replay_evidence_state": merged_row.get("replay_evidence_state"),
                "replay_current_status": merged_row.get("replay_current_status"),
                "replay_operator_state": merged_row.get("replay_operator_state"),
                "replay_operator_action": merged_row.get("replay_operator_action"),
                "city_timing_status": merged_row.get("city_timing_status"),
                "priority": priority,
                "action": action,
                "action_detail": action_detail,
                "next_action": action_detail,
                "closure_criterion": (
                    "fresh truth/timing context arrives and source drilldown no longer lists this follow-up"
                    if immediate_state.startswith("wait_")
                    else "source drilldown follow-up no longer appears in the priority queue"
                ),
                "operator_decision_basis": "; ".join(
                    token
                    for token in [
                        f"repair_queue={merged_row.get('repair_queue')}",
                        f"immediate_operator_state={immediate_state}",
                        f"root_cause={merged_row.get('root_cause')}",
                    ]
                    if token and not token.endswith("=None")
                ),
                "runtime_source_grade": None,
                "passport_source_grade": None,
                "fastest_obs_age_min": None,
                "city_qc_age_min": None,
                "consecutive_pass": None,
                "required_clean_samples": None,
                "sample_blockers": blocker_tokens,
                "source_flags": merged_row.get("root_cause"),
                "issues": [str(merged_row.get("data_gap_type") or "")] if str(merged_row.get("data_gap_type") or "").strip() else [],
                "money_allowed_by_this_report": False,
                "read_only": True,
                "orders_sent": 0,
                "telegram_sent": 0,
                "risk_limits_changed": False,
                "live_flags_changed": False,
                "trading_logic_changed": False,
                "source_drilldown_fallback": True,
            }
        )
    return out_rows


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    refresh_runtime_repair_chain_if_canonical(
        progress_json=PROGRESS_JSON,
        worklist_json=WORKLIST_JSON,
        clearance_json=CLEARANCE_JSON,
        generated_at_utc=generated_at_utc,
    )
    progress_rows = rows(read_json(PROGRESS_JSON))
    work_map = by_icao(read_json(WORKLIST_JSON))
    tail_map = by_icao(read_json(TAIL_JSON))
    source_drilldown_payload = read_json(SOURCE_DRILLDOWN_JSON)
    active_cleared = active_cleared_icaos(read_json(CLEARANCE_JSON))
    out_rows = []
    for progress in progress_rows:
        icao = str(progress.get("icao") or "").upper()
        if not icao:
            continue
        if (
            str(progress.get("repair_lane") or "") == "monitor_ok"
            and str(progress.get("repair_status") or "") == "repair_ready_to_clear_to_watch"
        ):
            continue
        if (
            icao in active_cleared
            and str(progress.get("repair_status") or "") in {"repair_ready_to_clear_to_watch", "evidence_ready_for_review"}
        ):
            continue
        work = work_map.get(icao)
        tail = tail_map.get(icao)
        action, action_detail = action_for(progress, work, tail)
        immediate_operator_state = immediate_operator_state_for_execution(progress, action)
        sample_window_state = sample_window_state_for_execution(progress, generated_at_utc=generated_at_utc)
        next_action = sample_window_next_action(
            progress,
            action_detail,
            sample_window_state=sample_window_state,
        )
        closure_criterion = closure_criterion_for_execution(
            progress,
            action=action,
            action_detail=action_detail,
            immediate_operator_state=immediate_operator_state,
        )
        operator_decision_basis = operator_decision_basis_for_execution(
            progress,
            worklist=work,
            action=action,
            immediate_operator_state=immediate_operator_state,
        )
        out_rows.append(
            {
                "icao": icao,
                "city": progress.get("city"),
                "repair_status": progress.get("repair_status"),
                "repair_lane": progress.get("repair_lane"),
                "row_scope": "runtime_repair_execution",
                "immediate_operator_state": immediate_operator_state,
                "priority": execution_priority(progress, action),
                "action": action,
                "action_detail": action_detail,
                "next_action": next_action,
                "closure_criterion": closure_criterion,
                "operator_decision_basis": operator_decision_basis,
                "runtime_source_grade": progress.get("runtime_source_grade"),
                "passport_source_grade": progress.get("passport_source_grade"),
                "fastest_obs_age_min": progress.get("fastest_obs_age_min"),
                "city_qc_age_min": progress.get("city_qc_age_min"),
                "consecutive_pass": progress.get("consecutive_pass"),
                "required_clean_samples": progress.get("required_clean_samples"),
                "clean_samples_remaining": clean_samples_remaining(progress),
                "sample_counted": progress.get("sample_counted"),
                "duplicate_sample_suppressed": progress.get("duplicate_sample_suppressed"),
                "sample_window_state": sample_window_state,
                "last_counted_at_utc": progress.get("last_counted_at_utc"),
                "next_sample_eligible_at_utc": progress.get("next_sample_eligible_at_utc"),
                "sample_blockers": progress.get("sample_blockers") or [],
                "source_flags": (tail or {}).get("source_flags"),
                "issues": issue_list(work),
                "money_allowed_by_this_report": False,
                "read_only": True,
                "orders_sent": 0,
                "telegram_sent": 0,
                "risk_limits_changed": False,
                "live_flags_changed": False,
                "trading_logic_changed": False,
            }
        )
    if not out_rows:
        out_rows = build_fallback_rows_from_drilldown(
            source_drilldown_payload,
            exclude_icaos=active_cleared,
        )
    order = {
        "repair_source_context_then_grade": 0,
        "resolve_source_conflict_then_grade": 1,
        "source_c_evidence_upgrade": 2,
        "repair_runtime_grade": 3,
        "remove_stale_weak_flag": 4,
        "clear_sample_blockers": 5,
        "monitor_clean_samples": 6,
        "clear_to_watch_review": 7,
        "replay_observed_source_split": 8,
        "replay_post_peak_closeout": 9,
        "replay_nocturnal_daymax_context": 10,
        "review_source_preference": 11,
        "restore_taf_context_or_bypass": 12,
        "monitor_source_replay_queue": 13,
    }
    state_order = {
        "repair_blocked": 0,
        "repair_review_ready": 1,
        "ready_to_clear_review": 2,
        "collecting_clean_samples": 3,
        "wait_for_timing_window": 4,
        "wait_current_truth_and_timing": 5,
    }
    out_rows.sort(
        key=lambda row: (
            state_order.get(str(row.get("immediate_operator_state") or ""), 3),
            order.get(str(row.get("action")), 9),
            str(row.get("priority") or "P9"),
            str(row.get("icao")),
        )
    )
    by_action = Counter(str(row.get("action")) for row in out_rows)
    by_scope = Counter(str(row.get("row_scope") or "unknown") for row in out_rows)
    by_immediate_state = Counter(str(row.get("immediate_operator_state") or "unknown") for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_quality_execution_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_action": dict(by_action),
            "still_blocked": sum(1 for row in out_rows if row.get("repair_status") == "still_blocked"),
            "ready_to_clear": sum(1 for row in out_rows if row.get("repair_status") == "repair_ready_to_clear_to_watch"),
            "cleared_from_execution_queue_icaos": sorted(active_cleared),
            "source_drilldown_fallback_rows": sum(1 for row in out_rows if row.get("source_drilldown_fallback")),
            "runtime_repair_execution_rows": by_scope.get("runtime_repair_execution", 0),
            "source_drilldown_watch_followup_rows": by_scope.get("source_drilldown_watch_followup", 0),
            "by_row_scope": dict(by_scope),
            "by_immediate_operator_state": dict(by_immediate_state),
            "wait_current_truth_and_timing_rows": by_immediate_state.get("wait_current_truth_and_timing", 0),
            "repair_review_ready_rows": by_immediate_state.get("repair_review_ready", 0),
            "top_repairs": [
                {
                    "icao": row.get("icao"),
                    "action": row.get("action"),
                    "immediate_operator_state": row.get("immediate_operator_state"),
                    "grade": row.get("runtime_source_grade"),
                    "blockers": row.get("sample_blockers"),
                    "consecutive_pass": row.get("consecutive_pass"),
                    "required_clean_samples": row.get("required_clean_samples"),
                    "clean_samples_remaining": row.get("clean_samples_remaining"),
                }
                for row in out_rows[:6]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "progress_json": str(PROGRESS_JSON),
            "worklist_json": str(WORKLIST_JSON),
            "tail_json": str(TAIL_JSON),
            "source_drilldown_json": str(SOURCE_DRILLDOWN_JSON),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Quality Execution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By action: `{s.get('by_action')}`",
        f"- Still blocked: **{s.get('still_blocked')}**; ready to clear: **{s.get('ready_to_clear')}**",
        f"- Runtime repair execution rows: **{s.get('runtime_repair_execution_rows')}**",
        f"- Source watch follow-up rows: **{s.get('source_drilldown_watch_followup_rows')}**",
        f"- By row scope: `{s.get('by_row_scope')}`",
        f"- By immediate operator state: `{s.get('by_immediate_operator_state')}`",
        "",
        "| Action | ICAO | City | Status | Immediate state | Grade | Samples | Blockers | Next action | Closure |",
        "|---|---:|---|---|---|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            blockers = ", ".join(str(item) for item in row.get("sample_blockers") or []) or "—"
            lines.append(
                "| {action} | `{icao}` | {city} | {status} | {immediate_state} | {grade} | {passed}/{required} | {blockers} | {next_action} | {closure} |".format(
                    action=row.get("action"),
                    icao=row.get("icao"),
                    city=row.get("city"),
                    status=row.get("repair_status"),
                    immediate_state=row.get("immediate_operator_state") or "",
                    grade=row.get("runtime_source_grade"),
                    passed=row.get("consecutive_pass"),
                    required=row.get("required_clean_samples"),
                    blockers=blockers,
                    next_action=row.get("next_action") or row.get("action_detail"),
                    closure=row.get("closure_criterion") or "",
                )
            )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "action",
    "icao",
    "city",
    "repair_status",
    "repair_lane",
    "row_scope",
    "immediate_operator_state",
    "replay_evidence_state",
    "replay_current_status",
    "replay_operator_state",
    "priority",
    "runtime_source_grade",
    "fastest_obs_age_min",
    "city_qc_age_min",
    "consecutive_pass",
    "required_clean_samples",
    "clean_samples_remaining",
    "sample_counted",
    "duplicate_sample_suppressed",
    "sample_window_state",
    "last_counted_at_utc",
    "next_sample_eligible_at_utc",
    "sample_blockers",
    "source_flags",
    "read_only",
    "orders_sent",
    "telegram_sent",
    "risk_limits_changed",
    "live_flags_changed",
    "trading_logic_changed",
    "action_detail",
    "next_action",
    "closure_criterion",
    "operator_decision_basis",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["sample_blockers"] = ";".join(str(item) for item in row.get("sample_blockers") or [])
                writer.writerow(flat)


def run_source_quality_execution_board(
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
    payload = run_source_quality_execution_board()
    s = payload["summary"]
    print(
        "source_quality_execution_board "
        f"rows={s['rows']} still_blocked={s['still_blocked']} ready={s['ready_to_clear']}"
    )


if __name__ == "__main__":
    main()
