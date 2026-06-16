#!/usr/bin/env python3
"""Read-only action board for calibration/source/probability repairs.

This board does not alter forecast, Telegram, trading, live flags, or risk
limits. It only turns existing diagnostic boards into a prioritized repair list.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_brain_quality_repair_helpers import (  # noqa: E402
    add_action,
    apply_source_drilldown_context,
    blocker_codes,
    build_calibration_actions,
    build_gap_actions,
    build_probability_actions,
    build_probability_repair_actions,
    build_shadow_cap_actions,
    build_source_actions,
    build_source_drilldown_actions,
    calibration_city_rows,
    candidate_value,
    city_trust_rows,
    current_live_repair_focus_by_icao,
    executive_summary,
    first_row_by_icao,
    first_simulator_blocker_row_by_icao,
    first_strict_probability_row_by_icao,
    now_utc,
    probability_bin_for,
    probability_repair_by_bin,
    read_json,
    rows,
    rows_by_icao,
    safe_float,
    set_action_text,
    source_drilldown_context_by_icao,
    source_drilldown_is_review_ready,
    source_drilldown_is_timing_wait,
    source_drilldown_is_watch_or_timing,
    source_rows,
    summary,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CALIBRATION_JSON = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.json"
GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
PROBABILITY_JSON = ANALYSIS_DIR / "probability_calibration_board.json"
CALIBRATION_HARDENING_JSON = ANALYSIS_DIR / "weather_brain_calibration_hardening_board.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
PROBABILITY_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_probability_repair_board.json"
TELEGRAM_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
PAPER_SIMULATOR_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
SOFT_SUPPORT_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
CORE_ERROR_JSON = ANALYSIS_DIR / "core_error_board.json"
BUCKET_PROBABILITY_CORE_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
TOOLING_READINESS_JSON = ANALYSIS_DIR / "polymeteo_2_0_tooling_readiness.json"
SETTLEMENT_VERIFICATION_JSON = ANALYSIS_DIR / "weather_brain_settlement_city_verification_board.json"
CONSENSUS_SHADOW_JSON = ANALYSIS_DIR / "weather_brain_consensus_vs_primary_shadow_board.json"
SOURCE_QUALITY_EXECUTION_JSON = ANALYSIS_DIR / "source_quality_execution_board.json"
SOURCE_RUNTIME_TAIL_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.csv"


def source_quality_execution_priority(row: Mapping[str, Any]) -> str:
    action = str(row.get("action") or "")
    status = str(row.get("repair_status") or "")
    if action == "clear_to_watch_review":
        return "P2"
    if action in {"monitor_clean_samples", "source_c_evidence_upgrade"}:
        return "P2"
    if status == "still_blocked":
        return "P1"
    explicit = str(row.get("priority") or "").strip().upper()
    return explicit if explicit in {"P0", "P1", "P2"} else "P2"


def build_source_quality_execution_actions(
    source_quality_execution_payload: Mapping[str, Any],
    out: list[dict[str, Any]],
) -> None:
    for row in rows(source_quality_execution_payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        add_action(
            out,
            priority=source_quality_execution_priority(row),
            domain="source_quality_execution",
            icao=icao,
            issue=(
                f"action={row.get('action')};status={row.get('repair_status')};"
                f"lane={row.get('repair_lane')}"
            ),
            action=str(row.get("action_detail") or row.get("next_action") or row.get("action") or ""),
            evidence=(
                f"runtime_grade={row.get('runtime_source_grade')}; "
                f"passport_grade={row.get('passport_source_grade')}; "
                f"blockers={row.get('sample_blockers') or []}; "
                f"flags={row.get('source_flags')}; "
                f"issues={row.get('issues')}"
            ),
            safety="execution queue only; read-only runtime/source repair guidance; no forecast/gate/live/risk/trading change",
        )


def active_source_quality_execution_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [
        row
        for row in rows(payload)
        if str(row.get("action") or "") != "clear_to_watch_review"
    ]


def build_current_probability_context_actions(
    telegram_blocker_payload: Mapping[str, Any],
    probability_repair_payload: Mapping[str, Any],
    out: list[dict[str, Any]],
    *,
    strict_signal_payload: Mapping[str, Any] | None = None,
) -> None:
    repairs_by_bin = probability_repair_by_bin(probability_repair_payload)
    if not repairs_by_bin:
        return
    priority_by_action = {
        "strong_overconfidence_repair": "P1",
        "medium_overconfidence_repair": "P1",
        "light_overconfidence_watch": "P2",
        "brier_shape_repair": "P2",
    }
    probability_blockers = {
        "fallback_probability_surface",
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
        "review_only_low_core_bridge",
        "fragile_weather_context",
    }
    context_rows = list(rows(telegram_blocker_payload))
    context_rows.extend(rows(strict_signal_payload or {}))
    for row in context_rows:
        icao = str(row.get("icao") or "").strip().upper()
        core_probability = safe_float(candidate_value(row, "candidate_core_probability"))
        bin_value = probability_bin_for(core_probability)
        repair = repairs_by_bin.get(bin_value)
        if not icao or core_probability is None or not repair:
            continue
        blockers = blocker_codes(row)
        blocker_set = set(blockers)
        if not blocker_set.intersection(probability_blockers):
            continue
        repair_action = str(repair.get("repair_action") or "")
        priority = priority_by_action.get(repair_action)
        if not priority:
            continue
        source_first = bool(blocker_set.intersection({"source_repair_required", "source_context_replay"}))
        if source_first:
            priority = "P2"
        issue_parts = [
            f"probability_bin={bin_value}",
            repair_action,
            *[blocker for blocker in blockers if blocker in probability_blockers],
        ]
        if source_first:
            issue_parts.append("source_first")
        add_action(
            out,
            priority=priority,
            domain="current_probability_context",
            icao=icao,
            issue=";".join(issue_parts),
            action=(
                "keep TG/live suppressed; refresh model/Herbie probability surface and validate "
                f"probability bin {bin_value} before promotion"
            ),
            evidence=(
                f"core_probability={core_probability}; yes_price={candidate_value(row, 'candidate_market_yes_price')}; "
                f"method={candidate_value(row, 'candidate_probability_method')}; "
                f"market_verdict={candidate_value(row, 'candidate_market_verdict')}; "
                f"weather_trust={row.get('weather_trust_verdict')}; row_state={row.get('row_state')}; "
                f"expected={repair.get('expected_hit_rate')}; observed={repair.get('observed_hit_rate')}; "
                f"gap={repair.get('calibration_gap')}; shadow_probability_cap={repair.get('shadow_probability_cap')}"
            ),
            safety="diagnostic action only; no forecast/gate/TG/live/risk/trading change",
        )
        out[-1]["current_probability_row_state"] = str(row.get("row_state") or "")
        out[-1]["current_probability_market_verdict"] = str(candidate_value(row, "candidate_market_verdict") or "")
        out[-1]["current_probability_weather_trust"] = str(row.get("weather_trust_verdict") or "")
        out[-1]["current_probability_blockers"] = blockers


def build_settlement_actions(settlement_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    for row in rows(settlement_payload):
        status = str(row.get("settlement_verification_status") or "")
        if not (status.startswith("blocked") or status.startswith("missing")):
            continue
        priority = "P1" if status.startswith("blocked") else "P2"
        add_action(
            out,
            priority=priority,
            domain="settlement_verification",
            icao=str(row.get("icao") or "").upper(),
            issue=status,
            action=str(row.get("recommended_action") or "verify official settlement source before scoring/promotion"),
            evidence=f"source_match={row.get('source_match_status')}; issues={row.get('issues')}",
            safety="settlement audit only; no order/live behavior",
        )


def build_consensus_actions(consensus_payload: Mapping[str, Any], out: list[dict[str, Any]]) -> None:
    consensus_summary = summary(consensus_payload)
    verdict = str(consensus_summary.get("verdict") or "")
    if verdict == "missing_consensus_history":
        add_action(
            out,
            priority="P2",
            domain="consensus_shadow",
            icao="ALL",
            issue="missing_consensus_history",
            action="verify consensus bucket snapshots are being written before 30-day uplift evaluation",
            evidence=(
                f"truth_rows_30d={consensus_summary.get('truth_rows_30d')}; "
                f"journal_rows={consensus_summary.get('journal_rows')}; "
                f"new_snapshots_appended={consensus_summary.get('new_snapshots_appended')}"
            ),
            safety="shadow-only comparison; no decision influence",
        )


def apply_current_live_repair_focus(actions: list[dict[str, Any]], soft_support_payload: Mapping[str, Any]) -> None:
    focus_by_icao = current_live_repair_focus_by_icao(soft_support_payload)
    if not focus_by_icao:
        return
    for action in actions:
        icao = str(action.get("icao") or "").strip().upper()
        focus = focus_by_icao.get(icao)
        if not focus:
            continue
        domain = str(action.get("domain") or "")
        issue = str(action.get("issue") or "")
        if domain not in {"current_probability_context", "brain_gap_repair"}:
            continue
        if domain == "current_probability_context" and not any(
            token in issue
            for token in (
                "fallback_probability_surface",
                "core_market_not_confirming_strategy",
                "core_probability_too_low",
                "fragile_weather_context",
            )
        ):
            continue
        action["current_live_repair_focus"] = True
        action["issue"] = f"{action.get('issue')};current_live_repair_focus"
        action["evidence"] = (
            f"{action.get('evidence')}; current_repair_focus_class={focus.get('current_repair_focus_class')}; "
            f"focus_blocker_class={focus.get('diagnostic_blocker_class')}; "
            f"focus_reason_group={focus.get('diagnostic_blocker_reason_group')}; "
            f"focus_timing={focus.get('paper_timing_label')}"
        )
        action["safety"] = f"{action.get('safety')}; soft-support focus annotation only"


def apply_probability_surface_runtime_context(
    actions: list[dict[str, Any]],
    *,
    core_error_payload: Mapping[str, Any],
    bucket_probability_payload: Mapping[str, Any],
    tooling_readiness_payload: Mapping[str, Any],
) -> None:
    core_errors_by_icao = rows_by_icao(core_error_payload)
    bucket_by_icao = first_row_by_icao(bucket_probability_payload)
    tooling_summary = summary(tooling_readiness_payload)
    for action in actions:
        if str(action.get("domain") or "") != "current_probability_context":
            continue
        icao = str(action.get("icao") or "").strip().upper()
        core_errors = core_errors_by_icao.get(icao, [])
        bucket_row = bucket_by_icao.get(icao, {})
        error_types = [str(row.get("error_type") or "") for row in core_errors if row.get("error_type")]
        relevant_errors = [
            error
            for error in error_types
            if error
            in {
                "stale_herbie_probability_surface",
                "fallback_probability_surface",
                "low_core_confidence",
                "market_richer_than_core",
                "market_seen_but_core_probability_too_low",
                "forward_core_false_positive",
                "weather_contradicts_chase",
            }
        ]
        if not relevant_errors and not bucket_row:
            continue
        issue = str(action.get("issue") or "")
        unique_errors = list(dict.fromkeys(relevant_errors))
        current_surface_refreshed = (
            str(bucket_row.get("probability_method") or "") == "herbie_probability_surface"
            and str(bucket_row.get("herbie_surface_status") or "") == "matched_current_local_date"
            and "fallback_probability_surface" not in unique_errors
            and "stale_herbie_probability_surface" not in unique_errors
        )
        action["probability_surface_runtime_context"] = True
        action["bucket_probability_method"] = bucket_row.get("probability_method")
        action["herbie_surface_status"] = bucket_row.get("herbie_surface_status")
        action["herbie_surface_local_date"] = bucket_row.get("herbie_surface_local_date")
        action["bucket_core_confidence"] = bucket_row.get("core_confidence")
        action["bucket_core_confidence_score"] = bucket_row.get("core_confidence_score")
        action["core_error_types"] = unique_errors
        if current_surface_refreshed:
            action["current_probability_surface_refreshed"] = True
            action["issue"] = f"{action.get('issue')};current_probability_surface_refreshed"
        if unique_errors:
            action["issue"] = f"{action.get('issue')};core_errors={','.join(unique_errors[:4])}"
        action["evidence"] = (
            f"{action.get('evidence')}; bucket_probability_method={bucket_row.get('probability_method')}; "
            f"herbie_surface_status={bucket_row.get('herbie_surface_status')}; "
            f"herbie_surface_local_date={bucket_row.get('herbie_surface_local_date')}; "
            f"bucket_core_confidence={bucket_row.get('core_confidence')}; "
            f"bucket_core_confidence_score={bucket_row.get('core_confidence_score')}; "
            f"surface_width={bucket_row.get('surface_width')}; surface_entropy={bucket_row.get('surface_entropy')}; "
            f"core_error_types={','.join(unique_errors[:6])}; "
            f"tooling_verdict={tooling_summary.get('verdict')}; "
            f"tooling_critical_missing={tooling_summary.get('critical_missing')}"
        )
        if current_surface_refreshed and "market_richer_than_core" in unique_errors:
            set_action_text(
                action,
                "current-day Herbie/model probability surface is refreshed, but market already prices richer than core; "
                "keep TG strict and require stronger core-vs-market confirmation before any promotion"
            )
        elif current_surface_refreshed:
            set_action_text(
                action,
                "current-day Herbie/model probability surface is refreshed; now re-check core confidence, "
                "core-vs-market alignment, and fragile weather context before any promotion"
            )
        else:
            set_action_text(
                action,
                "refresh current-day Herbie/model probability surface, then re-check core confidence, "
                "core-vs-market alignment, and fragile weather context before any promotion"
            )
        late_context_review_only = (
            str(action.get("current_probability_row_state") or "") == "observe_blocked"
            and str(action.get("current_probability_market_verdict") or "") == "core_context_only"
            and str(action.get("current_probability_weather_trust") or "") == "late_weather_context_only"
            and "not_in_entry_window" in list(action.get("current_probability_blockers") or [])
            and (
                str(bucket_row.get("core_confidence") or "") == "core_blocked_late"
                or "late_core_context_only" in unique_errors
            )
        )
        if late_context_review_only:
            if str(action.get("priority") or "") in {"P0", "P1"}:
                action["priority"] = "P2"
            action["late_context_review_only"] = True
            action["issue"] = f"{action.get('issue')};late_context_review_only"
            set_action_text(
                action,
                "current-day probability surface is refreshed, but this row is late-context/core-context-only; "
                "wait for a real entry window and active pre-flip core before any promotion"
            )
            action["safety"] = (
                f"{action.get('safety')}; late-context review-only downgrade; no Telegram/live/risk/trading change"
            )
        action["safety"] = f"{action.get('safety')}; probability surface context annotation only"


def apply_current_probability_source_drilldown_context(
    actions: list[dict[str, Any]],
    source_payload: Mapping[str, Any],
) -> None:
    source_by_icao = source_drilldown_context_by_icao(source_payload)
    for action in actions:
        if str(action.get("domain") or "") != "current_probability_context":
            continue
        icao = str(action.get("icao") or "").strip().upper()
        source_row = source_by_icao.get(icao)
        if not source_row or not source_drilldown_is_timing_wait(source_row):
            continue
        if str(action.get("current_probability_row_state") or "") not in {"blocked_pre_flip", "observe_blocked", "review_only"}:
            continue
        if str(source_row.get("source_alert_scope") or "") != "watch_or_advisory_no_hard_source":
            continue
        if str(source_row.get("current_lane_exposure_state") or "") not in {
            "strict_blocked_by_timing",
            "strict_blocked_by_gate_or_policy",
        }:
            continue
        if str(action.get("priority") or "") in {"P0", "P1"}:
            action["priority"] = "P2"
        action["source_drilldown_downgrade"] = True
        action["source_drilldown_timing_wait"] = True
        action["issue"] = (
            f"{action.get('issue')};source_drilldown_timing_wait;"
            f"resolution={source_row.get('resolution_class')}"
        )
        set_action_text(
            action,
            source_row.get("next_evidence_gate")
            or source_row.get("next_action")
            or action.get("recommended_action")
        )
        action["evidence"] = (
            f"{action.get('evidence')}; source_resolution={source_row.get('resolution_class')}; "
            f"source_current_flow={source_row.get('current_flow_interpretation')}; "
            f"city_timing_blocks_active_exposure={source_row.get('city_timing_blocks_active_exposure')}; "
            f"current_lane_exposure_state={source_row.get('current_lane_exposure_state')}"
        )
        action["safety"] = (
            f"{action.get('safety')}; source timing-wait downgrade; "
            "keep as evidence-collection row only; Telegram/live/risk/trading unchanged"
        )
    for action in actions:
        if str(action.get("domain") or "") != "current_probability_context":
            continue
        icao = str(action.get("icao") or "").strip().upper()
        source_row = source_by_icao.get(icao)
        if not source_row or not source_drilldown_is_review_ready(source_row):
            continue
        if str(action.get("current_probability_row_state") or "") not in {"observe_blocked", "review_only"}:
            continue
        if str(source_row.get("source_alert_scope") or "") != "watch_or_advisory_no_hard_source":
            continue
        if str(source_row.get("current_lane_exposure_state") or "") != "strict_blocked_by_gate_or_policy":
            continue
        if str(action.get("priority") or "") in {"P0", "P1"}:
            action["priority"] = "P2"
        action["source_drilldown_downgrade"] = True
        action["source_drilldown_review_ready"] = True
        action["issue"] = (
            f"{action.get('issue')};source_drilldown_review_ready;"
            f"resolution={source_row.get('resolution_class')}"
        )
        set_action_text(
            action,
            source_row.get("next_evidence_gate")
            or source_row.get("next_action")
            or action.get("recommended_action")
        )
        action["evidence"] = (
            f"{action.get('evidence')}; source_resolution={source_row.get('resolution_class')}; "
            f"source_current_flow={source_row.get('current_flow_interpretation')}; "
            f"source_replay_queue={source_row.get('source_replay_queue')}; "
            f"current_lane_exposure_state={source_row.get('current_lane_exposure_state')}"
        )
        action["safety"] = (
            f"{action.get('safety')}; source review-ready downgrade; "
            "keep as operator-review/watch row only; Telegram/live/risk/trading unchanged"
        )


def apply_current_probability_timing_only_context(
    actions: list[dict[str, Any]],
    *,
    strict_signal_payload: Mapping[str, Any],
    paper_simulator_payload: Mapping[str, Any],
    source_payload: Mapping[str, Any],
) -> None:
    strict_by_icao = first_row_by_icao(strict_signal_payload)
    simulator_by_icao = first_row_by_icao(paper_simulator_payload)
    source_by_icao = source_drilldown_context_by_icao(source_payload)
    timing_labels = {"too_early_preheat", "watch_only"}

    for action in actions:
        if str(action.get("domain") or "") != "current_probability_context":
            continue
        if str(action.get("priority") or "") not in {"P0", "P1"}:
            continue

        icao = str(action.get("icao") or "").strip().upper()
        row_state = str(action.get("current_probability_row_state") or "")
        if row_state not in {"blocked_pre_flip", "observe_blocked", "review_only"}:
            continue

        source_row = source_by_icao.get(icao, {})
        if source_row and not source_drilldown_is_timing_wait(source_row):
            continue

        timing_row = simulator_by_icao.get(icao) or strict_by_icao.get(icao)
        if not timing_row:
            continue

        timing_label = str(timing_row.get("paper_timing_label") or "")
        blocker_class = str(timing_row.get("diagnostic_blocker_class") or "")
        if timing_label not in timing_labels and blocker_class != "timing":
            continue

        timing_blockers = list(timing_row.get("telegram_blockers") or timing_row.get("blockers") or [])
        timing_blockers = [str(item) for item in timing_blockers if item]
        if "not_in_entry_window" not in timing_blockers:
            continue

        if str(action.get("current_probability_market_verdict") or "") not in {"core_context_only", "core_probability_too_low"}:
            continue

        action["priority"] = "P2"
        action["timing_only_probability_context"] = True
        action["issue"] = f"{action.get('issue')};timing_only_probability_context"
        set_action_text(
            action,
            "wait for a real entry window and active pre-flip core before treating this probability context as a current repair"
        )
        action["evidence"] = (
            f"{action.get('evidence')}; timing_label={timing_label}; "
            f"timing_blocker_class={blocker_class}; timing_blockers={','.join(timing_blockers[:6])}; "
            f"source_resolution={source_row.get('resolution_class')}; "
            f"source_current_lane_exposure={source_row.get('current_lane_exposure_state')}"
        )
        action["safety"] = (
            f"{action.get('safety')}; timing-only probability-context downgrade; "
            "no forecast/gate/TG/live/risk/trading change"
        )


def normalize_action_aliases(actions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for action in actions:
        row = dict(action)
        recommended = str(row.get("recommended_action") or "").strip()
        next_action = str(row.get("next_action") or "").strip()
        if recommended and not next_action:
            row["next_action"] = recommended
        elif next_action and not recommended:
            row["recommended_action"] = next_action
        normalized.append(row)
    return normalized


def dedupe_actions(actions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for action in actions:
        key = (
            str(action.get("priority") or ""),
            str(action.get("domain") or ""),
            str(action.get("icao") or ""),
            str(action.get("issue") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(action))
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    domain_order = {
        "source_quality_execution": 0,
        "brain_gap_repair": 0,
        "current_probability_context": 1,
        "source_reliability_drilldown": 2,
        "source_reliability": 3,
        "probability_overconfidence": 4,
        "probability_calibration": 5,
        "forecast_calibration": 6,
        "calibration_hardening": 7,
        "settlement_verification": 8,
        "consensus_shadow": 9,
    }
    out.sort(
        key=lambda row: (
            priority_order.get(str(row.get("priority")), 9),
            0 if row.get("current_live_repair_focus") else 1,
            domain_order.get(str(row.get("domain")), 99),
            str(row.get("domain")),
            str(row.get("icao")),
        )
    )
    return out


def operator_focus_sort_key(row: Mapping[str, Any]) -> tuple[int, int, int, str, str]:
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    domain = str(row.get("domain") or "")
    issue = str(row.get("issue") or "")
    next_action = str(row.get("next_action") or row.get("recommended_action") or "")
    source_runtime_focus = any(
        (
            domain == "source_quality_execution",
            row.get("source_drilldown_hard_context"),
            row.get("source_drilldown_review_ready"),
            row.get("source_drilldown_timing_wait"),
            row.get("current_live_repair_focus"),
            "weak_runtime_source_repair" in next_action,
            "advisory_conflict_validation" in next_action,
        )
    )
    current_probability_source_focus = (
        domain == "current_probability_context"
        and (
            row.get("source_drilldown_review_ready")
            or row.get("source_drilldown_timing_wait")
            or "source_drilldown_" in issue
        )
    )
    if domain == "source_quality_execution":
        focus_rank = 0
    elif source_runtime_focus and domain in {
        "source_quality_execution",
        "source_reliability_drilldown",
        "brain_gap_repair",
        "source_reliability",
    }:
        focus_rank = 1
    elif current_probability_source_focus:
        focus_rank = 2
    elif domain == "current_probability_context" and row.get("current_live_repair_focus"):
        focus_rank = 3
    elif domain == "current_probability_context":
        focus_rank = 4
    elif domain == "probability_overconfidence":
        focus_rank = 5
    elif domain == "forecast_calibration":
        focus_rank = 6
    elif domain == "calibration_hardening":
        focus_rank = 7
    else:
        focus_rank = 8
    domain_order = {
        "source_quality_execution": 0,
        "source_reliability_drilldown": 1,
        "brain_gap_repair": 1,
        "source_reliability": 2,
        "current_probability_context": 3,
        "probability_overconfidence": 4,
        "forecast_calibration": 5,
        "calibration_hardening": 6,
        "probability_calibration": 7,
        "settlement_verification": 8,
        "consensus_shadow": 9,
    }
    return (
        focus_rank,
        priority_order.get(str(row.get("priority")), 9),
        domain_order.get(domain, 99),
        str(row.get("icao") or ""),
        issue,
    )


def operator_focus_rows(actions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [dict(row) for row in sorted(actions, key=operator_focus_sort_key)]


def compact_operator_focus(
    rows: Sequence[Mapping[str, Any]],
    *,
    source_runtime_tail_payload: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    source_quality_covered_icaos: set[str] = set()
    source_review_handoff_icaos: set[str] = set()
    tail_by_icao = {
        str(row.get("icao") or "").strip().upper(): row
        for row in rows_fn(source_runtime_tail_payload)
        if str(row.get("icao") or "").strip()
    }
    out: list[dict[str, Any]] = []
    duplicate_source_domains = {
        "brain_gap_repair",
        "source_reliability_drilldown",
        "source_reliability",
    }
    for row in rows:
        action = dict(row)
        icao = str(action.get("icao") or "").strip().upper()
        domain = str(action.get("domain") or "")
        handoff_text = " ".join(
            str(action.get(field) or "").lower()
            for field in ("action", "recommended_action", "next_action")
        )
        review_handoff = (
            domain == "source_reliability_drilldown"
            and action.get("source_drilldown_review_ready")
            and "normal watch/shadow review" in handoff_text
        )
        if review_handoff and icao:
            source_review_handoff_icaos.add(icao)
        tail_row = tail_by_icao.get(icao, {})
        issue = str(action.get("issue") or "")
        monitor_clear_handoff = (
            str(tail_row.get("root_cause") or "") == "monitor"
            and (
                str(tail_row.get("repair_status") or "") == "repair_ready_to_clear_to_watch"
                or str(tail_row.get("clearance_verdict") or "") == "clear_to_watch"
                or "remove from repair queue" in str(tail_row.get("next_action") or "").lower()
            )
        )
        if domain == "source_quality_execution" and icao:
            if monitor_clear_handoff and "action=clear_to_watch_review" in issue:
                continue
            source_quality_covered_icaos.add(icao)
            out.append(action)
            continue
        if (
            icao
            and domain in duplicate_source_domains
            and (
                icao in source_review_handoff_icaos
                or review_handoff
                or (
                    domain == "source_reliability_drilldown"
                    and action.get("source_drilldown_review_ready")
                    and "normal watch/shadow review" in handoff_text
                )
                or (
                    domain == "brain_gap_repair"
                    and icao in source_review_handoff_icaos
                )
                or (
                    domain == "source_reliability"
                    and icao in source_review_handoff_icaos
                )
                or (
                monitor_clear_handoff
                or (
                    str(tail_row.get("root_cause") or "") == "monitor"
                    and not str(tail_row.get("repair_lane") or "").strip()
                )
                )
            )
        ):
            continue
        if icao and icao in source_quality_covered_icaos and domain in duplicate_source_domains:
            continue
        out.append(action)
    return out


def rows_fn(payload: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping):
        return []
    return rows(payload)


def active_current_probability_context_rows(actions: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [
        row
        for row in actions
        if str(row.get("domain") or "") == "current_probability_context"
        and not any(
            (
                row.get("timing_only_probability_context"),
                row.get("source_drilldown_timing_wait"),
                row.get("source_drilldown_review_ready"),
                row.get("late_context_review_only"),
            )
        )
    ]


def build_payload(
    *,
    calibration_json: Path = CALIBRATION_JSON,
    gap_repair_json: Path = GAP_REPAIR_JSON,
    probability_json: Path = PROBABILITY_JSON,
    calibration_hardening_json: Path = CALIBRATION_HARDENING_JSON,
    source_drilldown_json: Path = SOURCE_DRILLDOWN_JSON,
    probability_repair_json: Path = PROBABILITY_REPAIR_JSON,
    telegram_blocker_json: Path = TELEGRAM_BLOCKER_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    paper_simulator_json: Path = PAPER_SIMULATOR_JSON,
    soft_support_json: Path = SOFT_SUPPORT_JSON,
    core_error_json: Path = CORE_ERROR_JSON,
    bucket_probability_core_json: Path = BUCKET_PROBABILITY_CORE_JSON,
    tooling_readiness_json: Path = TOOLING_READINESS_JSON,
    settlement_verification_json: Path = SETTLEMENT_VERIFICATION_JSON,
    consensus_shadow_json: Path = CONSENSUS_SHADOW_JSON,
    source_quality_execution_json: Path = SOURCE_QUALITY_EXECUTION_JSON,
    source_runtime_tail_json: Path = SOURCE_RUNTIME_TAIL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    calibration_payload = read_json(calibration_json)
    gap_payload = read_json(gap_repair_json)
    probability_payload = read_json(probability_json)
    calibration_hardening_payload = read_json(calibration_hardening_json)
    source_drilldown_payload = read_json(source_drilldown_json)
    probability_repair_payload = read_json(probability_repair_json)
    telegram_blocker_payload = read_json(telegram_blocker_json)
    strict_signal_payload = read_json(strict_signal_json)
    paper_simulator_payload = read_json(paper_simulator_json)
    soft_support_payload = read_json(soft_support_json)
    core_error_payload = read_json(core_error_json)
    bucket_probability_payload = read_json(bucket_probability_core_json)
    tooling_readiness_payload = read_json(tooling_readiness_json)
    settlement_payload = read_json(settlement_verification_json)
    consensus_payload = read_json(consensus_shadow_json)
    source_quality_execution_payload = read_json(source_quality_execution_json)
    source_runtime_tail_payload = read_json(source_runtime_tail_json)
    actions: list[dict[str, Any]] = []
    build_source_quality_execution_actions(source_quality_execution_payload, actions)
    build_source_actions(calibration_payload, actions)
    build_calibration_actions(calibration_payload, actions)
    build_gap_actions(gap_payload, actions)
    build_probability_actions(probability_payload, actions)
    build_shadow_cap_actions(calibration_hardening_payload, actions)
    build_source_drilldown_actions(
        source_drilldown_payload,
        actions,
        strict_signal_payload=strict_signal_payload,
        paper_simulator_payload=paper_simulator_payload,
    )
    apply_source_drilldown_context(actions, source_drilldown_payload)
    build_probability_repair_actions(probability_repair_payload, actions)
    build_current_probability_context_actions(
        telegram_blocker_payload,
        probability_repair_payload,
        actions,
        strict_signal_payload=strict_signal_payload,
    )
    build_settlement_actions(settlement_payload, actions)
    build_consensus_actions(consensus_payload, actions)
    apply_current_live_repair_focus(actions, soft_support_payload)
    apply_probability_surface_runtime_context(
        actions,
        core_error_payload=core_error_payload,
        bucket_probability_payload=bucket_probability_payload,
        tooling_readiness_payload=tooling_readiness_payload,
    )
    apply_current_probability_source_drilldown_context(actions, source_drilldown_payload)
    apply_current_probability_timing_only_context(
        actions,
        strict_signal_payload=strict_signal_payload,
        paper_simulator_payload=paper_simulator_payload,
        source_payload=source_drilldown_payload,
    )
    actions = dedupe_actions(actions)
    actions = normalize_action_aliases(actions)
    operator_focus = operator_focus_rows(actions)
    compact_focus = compact_operator_focus(
        operator_focus,
        source_runtime_tail_payload=source_runtime_tail_payload,
    )
    by_priority = Counter(str(row.get("priority")) for row in actions)
    by_domain = Counter(str(row.get("domain")) for row in actions)
    probability_surface_actions = [row for row in actions if row.get("probability_surface_runtime_context")]
    source_downgraded_actions = [row for row in actions if row.get("source_drilldown_downgrade")]
    source_downgraded_gap_actions = [
        row for row in source_downgraded_actions if str(row.get("domain") or "") == "brain_gap_repair"
    ]
    active_probability_context = active_current_probability_context_rows(actions)
    ex = executive_summary(calibration_payload)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_quality_repair_action_board",
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "actions": len(actions),
            "by_priority": dict(by_priority),
            "by_domain": dict(by_domain),
            "forecast_scored_rows": ex.get("forecast_scored_rows"),
            "overall_calibration_quality": ex.get("overall_calibration_quality"),
            "probability_scored_observations": summary(probability_payload).get("scored_observations"),
            "probability_repair_rows": len(rows(probability_repair_payload)),
            "current_probability_context_actions": by_domain.get("current_probability_context", 0),
            "active_current_probability_context_actions": len(active_probability_context),
            "downgraded_current_probability_context_actions": by_domain.get("current_probability_context", 0) - len(active_probability_context),
            "current_probability_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in actions
                    if str(row.get("domain") or "") == "current_probability_context" and row.get("icao")
                }
            ),
            "active_current_probability_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in active_probability_context
                    if row.get("icao")
                }
            ),
            "downgraded_current_probability_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in actions
                    if str(row.get("domain") or "") == "current_probability_context"
                    and row.get("icao")
                    and row not in active_probability_context
                }
            ),
            "current_live_repair_focus_actions": sum(1 for row in actions if row.get("current_live_repair_focus")),
            "current_live_repair_focus_icaos": sorted(
                {str(row.get("icao") or "") for row in actions if row.get("current_live_repair_focus") and row.get("icao")}
            ),
            "probability_surface_runtime_context_actions": sum(
                1 for row in actions if row.get("probability_surface_runtime_context")
            ),
            "probability_surface_runtime_context_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in actions
                    if row.get("probability_surface_runtime_context") and row.get("icao")
                }
            ),
            "probability_surface_status_by_icao": {
                str(row.get("icao") or ""): {
                    "bucket_probability_method": row.get("bucket_probability_method"),
                    "herbie_surface_status": row.get("herbie_surface_status"),
                    "herbie_surface_local_date": row.get("herbie_surface_local_date"),
                    "bucket_core_confidence": row.get("bucket_core_confidence"),
                    "core_error_types": row.get("core_error_types") or [],
                }
                for row in probability_surface_actions
                if row.get("icao")
            },
            "probability_surface_missing_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in probability_surface_actions
                    if str(row.get("herbie_surface_status") or "") == "missing_surface" and row.get("icao")
                }
            ),
            "probability_surface_stale_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in probability_surface_actions
                    if str(row.get("herbie_surface_status") or "").startswith("stale") and row.get("icao")
                }
            ),
            "probability_surface_current_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in probability_surface_actions
                    if str(row.get("herbie_surface_status") or "") == "matched_current_local_date" and row.get("icao")
                }
            ),
            "source_drilldown_rows": len(rows(source_drilldown_payload)),
            "source_downgraded_actions": len(source_downgraded_actions),
            "source_downgraded_action_icaos": sorted(
                {str(row.get("icao") or "") for row in source_downgraded_actions if row.get("icao")}
            ),
            "source_downgraded_gap_actions": len(source_downgraded_gap_actions),
            "source_downgraded_gap_action_icaos": sorted(
                {str(row.get("icao") or "") for row in source_downgraded_gap_actions if row.get("icao")}
            ),
            "shadow_cap_rows": len(rows(calibration_hardening_payload)),
            "consensus_shadow_verdict": summary(consensus_payload).get("verdict"),
            "source_quality_execution_rows": len(active_source_quality_execution_rows(source_quality_execution_payload)),
            "source_quality_execution_icaos": sorted(
                {
                    str(row.get("icao") or "")
                    for row in active_source_quality_execution_rows(source_quality_execution_payload)
                    if row.get("icao")
                }
            ),
            "next_action": (
                str(compact_focus[0].get("next_action") or compact_focus[0].get("recommended_action"))
                if compact_focus
                else "no quality repair action needed"
            ),
            "next_focus": [row for row in compact_focus[:8]],
        },
        "rows": actions,
        "source_paths": {
            "calibration_json": str(calibration_json),
            "gap_repair_json": str(gap_repair_json),
            "probability_json": str(probability_json),
            "calibration_hardening_json": str(calibration_hardening_json),
            "source_drilldown_json": str(source_drilldown_json),
            "probability_repair_json": str(probability_repair_json),
            "telegram_blocker_json": str(telegram_blocker_json),
            "strict_signal_json": str(strict_signal_json),
            "paper_simulator_json": str(paper_simulator_json),
            "soft_support_json": str(soft_support_json),
            "core_error_json": str(core_error_json),
            "bucket_probability_core_json": str(bucket_probability_core_json),
            "tooling_readiness_json": str(tooling_readiness_json),
            "settlement_verification_json": str(settlement_verification_json),
            "consensus_shadow_json": str(consensus_shadow_json),
            "source_quality_execution_json": str(source_quality_execution_json),
            "source_runtime_tail_json": str(source_runtime_tail_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary_payload = summary(payload)
    lines = [
        "# Weather Brain Quality Repair Action Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no core forecast changes, no trading logic changes, no Telegram sends, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Actions: **{summary_payload.get('actions')}**",
        f"- By priority: `{summary_payload.get('by_priority')}`",
        f"- By domain: `{summary_payload.get('by_domain')}`",
        f"- Forecast scored rows: **{summary_payload.get('forecast_scored_rows')}**",
        f"- Probability scored observations: **{summary_payload.get('probability_scored_observations')}**",
        f"- Probability surface missing: **{len(summary_payload.get('probability_surface_missing_icaos') or [])}** "
        f"`{summary_payload.get('probability_surface_missing_icaos')}`",
        f"- Probability surface current: **{len(summary_payload.get('probability_surface_current_icaos') or [])}** "
        f"`{summary_payload.get('probability_surface_current_icaos')}`",
        f"- Source-downgraded actions: **{summary_payload.get('source_downgraded_actions')}** "
        f"`{summary_payload.get('source_downgraded_action_icaos')}`",
        f"- Source-downgraded gap actions: **{summary_payload.get('source_downgraded_gap_actions')}** "
        f"`{summary_payload.get('source_downgraded_gap_action_icaos')}`",
        "",
        "## Next Focus",
        "",
        "| Priority | Domain | ICAO | Issue | Action |",
        "|---|---|---|---|---|",
    ]
    for row in (payload.get("rows") or [])[:40]:
        lines.append(
            f"| {row.get('priority')} | {row.get('domain')} | {row.get('icao')} | "
            f"{row.get('issue')} | {row.get('recommended_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "priority",
    "domain",
    "icao",
    "issue",
    "recommended_action",
    "evidence",
    "safety",
    "source_drilldown_downgrade",
    "current_live_repair_focus",
    "probability_surface_runtime_context",
    "bucket_probability_method",
    "herbie_surface_status",
    "herbie_surface_local_date",
    "bucket_core_confidence",
    "bucket_core_confidence_score",
    "current_probability_surface_refreshed",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_quality_repair_action_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_quality_repair_action_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
