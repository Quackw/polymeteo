#!/usr/bin/env python3
"""Helper layer for weather-brain quality repair action board.

This module keeps the active board entrypoint path stable while moving
read-only action shaping, focus compaction, and markdown rendering out of the
main script.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence

from scripts.weather_brain_quality_repair_helpers import (
    add_action,
    blocker_codes,
    candidate_value,
    current_live_repair_focus_by_icao,
    first_row_by_icao,
    now_utc,
    probability_bin_for,
    probability_repair_by_bin,
    rows,
    rows_by_icao,
    safe_float,
    set_action_text,
    source_drilldown_context_by_icao,
    source_drilldown_is_review_ready,
    source_drilldown_is_timing_wait,
    summary,
)


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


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
        source_queue_action = str(row.get("action") or "")
        add_action(
            out,
            priority=source_quality_execution_priority(row),
            domain="source_quality_execution",
            icao=icao,
            issue=(
                f"action={row.get('action')};status={row.get('repair_status')};"
                f"lane={row.get('repair_lane')}"
            ),
            action=str(row.get("action_detail") or row.get("next_action") or source_queue_action or ""),
            evidence=(
                f"runtime_grade={row.get('runtime_source_grade')}; "
                f"passport_grade={row.get('passport_source_grade')}; "
                f"blockers={row.get('sample_blockers') or []}; "
                f"flags={row.get('source_flags')}; "
                f"issues={row.get('issues')}"
            ),
            safety="execution queue only; read-only runtime/source repair guidance; no forecast/gate/live/risk/trading change",
        )
        out[-1]["source_quality_execution_action"] = source_queue_action
        out[-1]["source_quality_row_scope"] = str(row.get("row_scope") or "")
        out[-1]["source_quality_immediate_operator_state"] = str(row.get("immediate_operator_state") or "")
        out[-1]["source_quality_replay_current_status"] = str(row.get("replay_current_status") or "")
        out[-1]["source_quality_replay_operator_state"] = str(row.get("replay_operator_state") or "")
        consecutive_pass = _safe_int(row.get("consecutive_pass"))
        required_clean_samples = _safe_int(row.get("required_clean_samples"))
        out[-1]["source_quality_consecutive_pass"] = consecutive_pass
        out[-1]["source_quality_required_clean_samples"] = required_clean_samples
        out[-1]["source_quality_clean_samples_remaining"] = (
            max(required_clean_samples - consecutive_pass, 0)
            if consecutive_pass is not None and required_clean_samples is not None
            else None
        )
        out[-1]["source_quality_sample_counted"] = row.get("sample_counted")
        out[-1]["source_quality_duplicate_sample_suppressed"] = row.get("duplicate_sample_suppressed")
        out[-1]["source_quality_last_counted_at_utc"] = str(row.get("last_counted_at_utc") or "")
        out[-1]["source_quality_next_sample_eligible_at_utc"] = str(row.get("next_sample_eligible_at_utc") or "")
        if source_queue_action == "monitor_clean_samples":
            remaining = out[-1].get("source_quality_clean_samples_remaining")
            consecutive = out[-1].get("source_quality_consecutive_pass")
            required = out[-1].get("source_quality_required_clean_samples")
            out[-1]["operator_decision_basis"] = (
                f"monitor_clean_samples; clean_samples={consecutive}/{required}; "
                f"remaining={remaining}; keep source repair in sampling mode until required clean threshold is met"
            )


def active_source_quality_execution_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [row for row in rows(payload) if str(row.get("action") or "") != "clear_to_watch_review"]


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


def build_go_no_go_watch_actions(
    go_no_go_payload: Mapping[str, Any],
    out: list[dict[str, Any]],
) -> None:
    watchlist = summary(go_no_go_payload).get("current_money_lane_watchlist")
    if not isinstance(watchlist, list):
        return

    timing_only_control_classes = {"timing_preheat_wait", "timing_watch_only_wait"}
    for row in watchlist:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue

        control_class = str(row.get("control_primary_blocker_class") or "").strip()
        control_action = str(row.get("control_primary_next_action") or "").strip()
        post_class = str(row.get("post_timing_primary_blocker_class") or "").strip()
        post_action = str(row.get("post_timing_primary_next_action") or "").strip()

        if control_class in timing_only_control_classes and post_class:
            blocker_scope = "post_timing"
            blocker_class = post_class
            next_action = post_action or control_action
            secondary = row.get("post_timing_secondary_blockers") or []
        else:
            blocker_scope = "current"
            blocker_class = control_class or post_class
            next_action = control_action or post_action
            secondary = row.get("control_secondary_blockers") or row.get("post_timing_secondary_blockers") or []

        timing_failure_class = str(row.get("timing_allowed_failure_class") or "").strip()
        diagnostic_subclass = str(row.get("diagnostic_blocker_subclass") or "").strip()
        diagnostic_reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
        timing_core_repair_class = str(row.get("timing_allowed_core_repair_class") or "").strip()
        timing_next_repair = str(row.get("timing_allowed_next_repair") or "").strip()
        effective_flow_blocker_class = str(row.get("effective_flow_blocker_class") or "").strip()
        if (
            blocker_scope == "current"
            and blocker_class == "strict_review_gate_block"
            and (
                timing_failure_class == "after_fact_market_moved"
                or diagnostic_subclass == "timing_after_fact_market_moved"
                or diagnostic_reason_group == "after_fact_market_already_moved"
            )
        ):
            blocker_class = "after_fact_market_moved"
            next_action = timing_next_repair or next_action

        if not blocker_class or not next_action:
            continue

        priority = "P1" if blocker_scope == "current" and blocker_class == "candidate_bucket_mismatch_current" else "P2"
        add_action(
            out,
            priority=priority,
            domain="go_no_go_watch",
            icao=icao,
            issue=f"{blocker_scope}:{blocker_class}",
            action=next_action,
            evidence=(
                f"telegram_row_state={row.get('telegram_row_state')}; "
                f"telegram_next_action={row.get('telegram_primary_next_action')}; "
                f"strategy={row.get('strategy')}; "
                f"paper_timing_label={row.get('paper_timing_label')}; "
                f"secondary_blockers={secondary}; "
                f"deferred_repair_class={row.get('post_timing_deferred_repair_class')}; "
                f"diagnostic_blocker_subclass={diagnostic_subclass}; "
                f"diagnostic_blocker_reason_group={diagnostic_reason_group}; "
                f"timing_allowed_failure_class={timing_failure_class}; "
                f"timing_allowed_core_repair_class={timing_core_repair_class}; "
                f"effective_flow_blocker_class={effective_flow_blocker_class}"
            ),
            safety="go/no-go watch focus only; read-only operator prioritization; no TG/live/risk/trading change",
        )
        out[-1]["go_no_go_watch_focus"] = True
        out[-1]["go_no_go_blocker_scope"] = blocker_scope
        out[-1]["go_no_go_blocker_class"] = blocker_class
        for field, value in (
            ("diagnostic_blocker_subclass", diagnostic_subclass),
            ("diagnostic_blocker_reason_group", diagnostic_reason_group),
            ("timing_allowed_failure_class", timing_failure_class),
            ("timing_allowed_core_repair_class", timing_core_repair_class),
            ("timing_allowed_next_repair", timing_next_repair),
            ("effective_flow_blocker_class", effective_flow_blocker_class),
        ):
            if value:
                out[-1][field] = value
        for field in (
            "strategy_bucket",
            "price_context_candidate_bucket",
            "price_context_primary_bucket",
            "price_context_strategy_alignment_bucket",
            "price_context_candidate_bucket_source",
            "price_context_candidate_bucket_link_status",
            "price_context_market_status",
            "price_context_candidate_market_status",
            "price_context_strategy_market_status",
            "price_context_quote_gap_type",
            "price_context_missing_quote_bucket",
            "price_context_quoted_candidate_bucket",
            "price_context_candidate_quote_available",
            "price_context_strategy_quote_missing",
            "price_context_bucket_delta",
            "price_context_primary_bucket_delta",
            "preflip_candidate_core_confidence",
            "preflip_candidate_probability_method",
            "source_diagnostic_class",
            "source_repair_class",
            "current_lane_exposure_state",
        ):
            if field in row:
                out[-1][field] = row.get(field)
        bucket_context_parts = [
            f"strategy_bucket={row.get('strategy_bucket')}",
            f"candidate_bucket={row.get('price_context_candidate_bucket')}",
            f"primary_bucket={row.get('price_context_primary_bucket')}",
            f"alignment_bucket={row.get('price_context_strategy_alignment_bucket')}",
            f"candidate_source={row.get('price_context_candidate_bucket_source')}",
            f"link_status={row.get('price_context_candidate_bucket_link_status')}",
            f"market_status={row.get('price_context_market_status')}",
            f"quote_gap_type={row.get('price_context_quote_gap_type')}",
            f"missing_quote_bucket={row.get('price_context_missing_quote_bucket')}",
            f"quoted_candidate_bucket={row.get('price_context_quoted_candidate_bucket')}",
            f"bucket_delta={row.get('price_context_bucket_delta')}",
        ]
        if any(part.split("=", 1)[1] not in {"None", ""} for part in bucket_context_parts):
            out[-1]["evidence"] = f"{out[-1].get('evidence')}; " + "; ".join(bucket_context_parts)
        strategy_bucket = _safe_int(row.get("strategy_bucket"))
        candidate_bucket = _safe_int(row.get("price_context_candidate_bucket"))
        primary_bucket = _safe_int(row.get("price_context_primary_bucket"))
        market_status = str(row.get("price_context_market_status") or "").strip()
        preflip_core_confidence = str(row.get("preflip_candidate_core_confidence") or "").strip()
        preflip_probability_method = str(row.get("preflip_candidate_probability_method") or "").strip()
        source_diagnostic_class = str(row.get("source_diagnostic_class") or "").strip()
        source_repair_class = str(row.get("source_repair_class") or "").strip()
        current_lane_exposure_state = str(row.get("current_lane_exposure_state") or "").strip()
        if strategy_bucket is not None and candidate_bucket is not None:
            if strategy_bucket == candidate_bucket:
                bucket_alignment_state = "strategy_matches_candidate"
            elif primary_bucket is not None and strategy_bucket == primary_bucket:
                bucket_alignment_state = "strategy_matches_primary_but_not_candidate"
            else:
                bucket_alignment_state = "strategy_not_selected_by_current_candidate"
            out[-1]["bucket_alignment_state"] = bucket_alignment_state
            out[-1]["candidate_bucket_gap"] = candidate_bucket - strategy_bucket
            if blocker_class == "candidate_bucket_mismatch_current":
                if bucket_alignment_state == "strategy_matches_primary_but_not_candidate":
                    action = (
                        "resolve primary-vs-runner candidate selection before strict review; "
                        "strategy already matches primary bucket, but current runner candidate differs"
                    )
                    out[-1]["recommended_action"] = action
                    out[-1]["next_action"] = action
                    out[-1]["candidate_selection_repair_class"] = "primary_vs_runner_candidate_mismatch"
                    out[-1]["candidate_selection_repair_action"] = (
                        "tighten_primary_vs_runner_weather_separation"
                    )
                    out[-1]["candidate_selection_closure_criterion"] = (
                        "primary vs runner separation is wide enough for bucket-specific confidence "
                        f"(strategy_bucket={strategy_bucket}; primary_bucket={primary_bucket}; "
                        f"candidate_bucket={candidate_bucket}; candidate_bucket_gap={candidate_bucket - strategy_bucket}), "
                        "then core/market confirmation is rechecked; otherwise the row remains review-only"
                    )
                elif bucket_alignment_state == "strategy_not_selected_by_current_candidate":
                    action = (
                        row.get("control_primary_next_action")
                        or row.get("post_timing_primary_next_action")
                        or row.get("timing_allowed_next_repair")
                        or "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    )
                    out[-1]["recommended_action"] = action
                    out[-1]["next_action"] = action
                    out[-1]["candidate_selection_repair_class"] = "candidate_bucket_mismatch_current"
                    out[-1]["candidate_selection_repair_action"] = action
                    out[-1]["candidate_selection_closure_criterion"] = (
                        "paper strategy bucket aligns with the current preflip candidate bucket before strict review "
                        f"(strategy_bucket={strategy_bucket}; candidate_bucket={candidate_bucket}; "
                        f"primary_bucket={primary_bucket}; candidate_bucket_gap={candidate_bucket - strategy_bucket}), "
                        "then core/market confirmation is rechecked; otherwise the row remains review-only"
                    )
                mismatch_basis = (
                    "strict review waits until primary-vs-runner candidate selection is resolved"
                    if bucket_alignment_state == "strategy_matches_primary_but_not_candidate"
                    else "strict review waits until strategy bucket and current runner candidate bucket align"
                )
                decision_basis = f"{bucket_alignment_state}; market_status={market_status}; {mismatch_basis}"
                core_secondary = [
                    str(item)
                    for item in secondary
                    if str(item)
                    in {
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    }
                ]
                if core_secondary:
                    decision_basis = (
                        f"{decision_basis}; after bucket alignment, require core/market confirmation "
                        f"({','.join(core_secondary)})"
                    )
            elif blocker_class == "after_fact_market_moved":
                decision_basis = (
                    f"after_fact_market_moved; market_status={market_status}; "
                    "keep strict review blocked until a fresher/cheaper candidate appears"
                )
            elif blocker_class == "model_quality_core_probability_market_confirmation_after_window":
                if bucket_alignment_state != "strategy_matches_candidate":
                    out[-1]["parallel_repair_class"] = "bucket_alignment_gap_present"
                    out[-1]["parallel_repair_next_action"] = (
                        "after model/core confirmation improves, re-check strategy bucket alignment "
                        "against the current runner candidate before promotion review"
                    )
                decision_basis = (
                    f"model/core confirmation first; core_confidence={preflip_core_confidence or 'unknown'}; "
                    f"probability_method={preflip_probability_method or 'unknown'}; market_status={market_status}; "
                    f"{bucket_alignment_state} remains secondary but must be rechecked before promotion review"
                )
            elif blocker_class == "core_probability_fragile_review_after_window":
                fragile_secondary = [
                    str(item)
                    for item in secondary
                    if str(item)
                    in {
                        "strategy_core_not_ready",
                        "fragile_weather_context",
                        "missing_candidate_bucket",
                        "core_probability_too_low",
                    }
                ]
                decision_basis = (
                    f"core_probability_fragile_review_after_window; core_confidence={preflip_core_confidence or 'unknown'}; "
                    f"probability_method={preflip_probability_method or 'unknown'}; market_status={market_status}; "
                    f"source_diagnostic={source_diagnostic_class or 'unknown'}; keep review-only until core probability "
                    f"and weather trust strengthen ({','.join(fragile_secondary) or 'no_secondary_blockers'})"
                )
            elif blocker_class == "strict_review_gate_block" and any(
                blocker
                in {
                    "strategy_core_not_ready",
                    "core_market_not_confirming_strategy",
                    "core_probability_too_low",
                }
                for blocker in secondary
            ):
                core_secondary = [
                    str(item)
                    for item in secondary
                    if str(item)
                    in {
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    }
                ]
                decision_basis = (
                    f"strict_review_gate_block; {bucket_alignment_state}; market_status={market_status}; "
                    f"core_confidence={preflip_core_confidence or 'unknown'}; "
                    f"probability_method={preflip_probability_method or 'unknown'}; "
                    f"source_diagnostic={source_diagnostic_class or 'unknown'}; "
                    f"require upstream strategy/core confirmation ({','.join(core_secondary)}) before Telegram"
                )
            elif blocker_class == "strategy_above_candidate_quote_missing_current":
                quote_gap_type = str(row.get("price_context_quote_gap_type") or "").strip()
                missing_quote_bucket = row.get("price_context_missing_quote_bucket")
                quoted_candidate_bucket = row.get("price_context_quoted_candidate_bucket")
                strategy_quote_missing = row.get("price_context_strategy_quote_missing")
                candidate_quote_available = row.get("price_context_candidate_quote_available")
                decision_basis = (
                    "strategy_above_candidate_quote_missing_current; "
                    f"quote_gap_type={quote_gap_type or 'unknown'}; "
                    f"missing_strategy_bucket={missing_quote_bucket}; "
                    f"quoted_candidate_bucket={quoted_candidate_bucket}; "
                    f"strategy_quote_missing={strategy_quote_missing}; "
                    f"candidate_quote_available={candidate_quote_available}; "
                    "strict review waits for selected strategy-bucket quote coverage before core/market confirmation"
                )
            else:
                decision_basis = (
                    f"{bucket_alignment_state}; market_status={market_status}; "
                    f"primary_blocker={blocker_class}; bucket context remains secondary until primary blocker clears"
                )
            out[-1]["operator_decision_basis"] = decision_basis
            out[-1]["evidence"] = (
                f"{out[-1].get('evidence')}; "
                f"bucket_alignment_state={bucket_alignment_state}; "
                f"candidate_bucket_gap={candidate_bucket - strategy_bucket}"
            )
        if (
            "operator_decision_basis" not in out[-1]
            and blocker_class == "core_probability_fragile_review_after_window"
        ):
            fragile_secondary = [
                str(item)
                for item in secondary
                if str(item)
                in {
                    "strategy_core_not_ready",
                    "fragile_weather_context",
                    "missing_candidate_bucket",
                    "core_probability_too_low",
                }
            ]
            out[-1]["operator_decision_basis"] = (
                f"core_probability_fragile_review_after_window; core_confidence={preflip_core_confidence or 'unknown'}; "
                f"probability_method={preflip_probability_method or 'unknown'}; market_status={market_status}; "
                f"source_diagnostic={source_diagnostic_class or 'unknown'}; candidate_bucket=missing; "
                f"keep review-only until core probability and weather trust strengthen "
                f"({','.join(fragile_secondary) or 'no_secondary_blockers'})"
            )
        if (
            "operator_decision_basis" not in out[-1]
            and blocker_class == "source_policy_shadow_wait_after_window"
        ):
            source_secondary = [
                str(item)
                for item in secondary
                if str(item)
                in {
                    "source_preference_review_ready",
                    "taf_conflict",
                    "taf_vs_observed_conflict",
                    "missing_candidate_bucket",
                    "strategy_core_not_ready",
                    "core_probability_too_low",
                }
            ]
            out[-1]["operator_decision_basis"] = (
                f"source_policy_shadow_wait_after_window; source_diagnostic={source_diagnostic_class or 'unknown'}; "
                f"source_repair={source_repair_class or 'unknown'}; lane_exposure={current_lane_exposure_state or 'unknown'}; "
                f"core_confidence={preflip_core_confidence or 'unknown'}; market_status={market_status}; "
                f"keep suppressed while collecting clean source samples ({','.join(source_secondary) or 'no_secondary_blockers'})"
            )
        if (
            "operator_decision_basis" not in out[-1]
            and blocker_class
            in {
                "strategy_above_candidate_quote_missing_after_window",
                "candidate_quote_missing_price_after_window",
                "candidate_bucket_not_formed_after_window",
            }
        ):
            out[-1]["operator_decision_basis"] = (
                f"{blocker_class}; market_status={market_status or 'unknown'}; "
                f"source_diagnostic={source_diagnostic_class or 'unknown'}; "
                "wait for a fresh entry window and restore candidate quote/bucket coverage before strict review"
            )
        if (
            "operator_decision_basis" not in out[-1]
            and blocker_class == "strategy_not_selected_by_preflip_alignment"
        ):
            out[-1]["operator_decision_basis"] = (
                f"strategy_not_selected_by_preflip_alignment; market_status={market_status or 'unknown'}; "
                "do not repair this paper row first because preflip selected a different strategy bucket"
            )
        if (
            "operator_decision_basis" not in out[-1]
            and blocker_class == "timing_after_fact_or_late_context"
        ):
            out[-1]["operator_decision_basis"] = (
                f"timing_after_fact_or_late_context; market_status={market_status or 'unknown'}; "
                f"source_diagnostic={source_diagnostic_class or 'unknown'}; "
                "not a current repair target; wait for a fresh in-window row"
            )
        out[-1].setdefault("closure_criterion", go_no_go_watch_closure_criterion(out[-1]))


def go_no_go_watch_closure_criterion(action: Mapping[str, Any]) -> str:
    blocker_class = str(action.get("go_no_go_blocker_class") or "")
    market_status = str(action.get("price_context_market_status") or "unknown")
    core_confidence = str(action.get("preflip_candidate_core_confidence") or "unknown")
    probability_method = str(action.get("preflip_candidate_probability_method") or "unknown")
    bucket_alignment_state = str(action.get("bucket_alignment_state") or "unknown")
    candidate_bucket_gap = action.get("candidate_bucket_gap")
    source_diagnostic = str(action.get("source_diagnostic_class") or "unknown")
    base_suffix = "otherwise keep the row review-only; no TG/live/risk promotion from this closure alone"
    bucket_context = (
        f"bucket_alignment_state={bucket_alignment_state}; candidate_bucket_gap={candidate_bucket_gap}; "
        f"market_status={market_status}"
    )
    if blocker_class == "candidate_bucket_mismatch_current":
        candidate_closure = str(action.get("candidate_selection_closure_criterion") or "").strip()
        if candidate_closure:
            return candidate_closure
        return (
            "current candidate bucket mismatch is cleared and strategy/candidate buckets align before strict review; "
            f"{bucket_context}; then core/market confirmation is rechecked; {base_suffix}"
        )
    if blocker_class == "model_quality_core_probability_market_confirmation_after_window":
        return (
            "core probability quality is refreshed and core-vs-market confirmation supports the strategy after the window; "
            f"core_confidence={core_confidence}; probability_method={probability_method}; {bucket_context}; "
            f"bucket alignment is rechecked before promotion review; {base_suffix}"
        )
    if blocker_class == "core_probability_fragile_review_after_window":
        return (
            "core probability and weather trust both strengthen in a valid entry window before strict review; "
            f"core_confidence={core_confidence}; probability_method={probability_method}; "
            f"source_diagnostic={source_diagnostic}; {base_suffix}"
        )
    if blocker_class in {
        "candidate_bucket_mismatch_late_or_historical",
        "strategy_not_selected_by_preflip_alignment",
    }:
        return (
            "a fresh in-window row selects the same strategy/candidate bucket before treating this as promotion-ready; "
            f"{bucket_context}; {base_suffix}"
        )
    if blocker_class in {
        "strategy_above_candidate_quote_missing_after_window",
        "candidate_quote_missing_price_after_window",
        "candidate_bucket_not_formed_after_window",
        "strategy_above_candidate_quote_missing_current",
    }:
        return (
            "selected strategy/candidate bucket quote coverage exists in a fresh valid entry window before strict review; "
            f"{bucket_context}; {base_suffix}"
        )
    if blocker_class == "source_policy_shadow_wait_after_window":
        return (
            "source shadow/advisory evidence is cleared by clean source samples before strict review; "
            f"source_diagnostic={source_diagnostic}; {base_suffix}"
        )
    if blocker_class == "after_fact_market_moved":
        return f"a fresher and cheaper in-window candidate appears before strict review; {bucket_context}; {base_suffix}"
    if blocker_class == "timing_after_fact_or_late_context":
        return f"a fresh valid local entry-window row replaces this late-context row; {bucket_context}; {base_suffix}"
    return f"go/no-go blocker no longer appears in the current money-lane watchlist; {base_suffix}"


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
        if "operator_decision_basis" not in action:
            action["operator_decision_basis"] = (
                f"current_probability_context; market_verdict={action.get('current_probability_market_verdict') or 'unknown'}; "
                f"weather_trust={action.get('current_probability_weather_trust') or 'unknown'}; "
                f"surface_status={action.get('herbie_surface_status') or 'unknown'}; "
                f"core_confidence={action.get('bucket_core_confidence') or 'unknown'}; "
                f"core_errors={','.join(action.get('core_error_types') or []) or 'none'}; "
                "keep TG/live strict until core-vs-market and weather trust confirm promotion"
            )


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
        action["operator_decision_basis"] = (
            f"source_drilldown_timing_wait; city_timing_status={source_row.get('city_timing_status')}; "
            f"current_lane_exposure_state={source_row.get('current_lane_exposure_state')}; "
            "probability context remains review-only until a fresh local entry window makes source replay actionable"
        )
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
        "go_no_go_watch": 1,
        "brain_gap_repair": 2,
        "current_probability_context": 3,
        "source_reliability_drilldown": 4,
        "source_reliability": 5,
        "probability_overconfidence": 6,
        "probability_calibration": 7,
        "forecast_calibration": 8,
        "calibration_hardening": 9,
        "settlement_verification": 10,
        "consensus_shadow": 11,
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


def _go_no_go_watch_action_rank(row: Mapping[str, Any]) -> int:
    if str(row.get("domain") or "") != "go_no_go_watch":
        return 99

    next_action = str(row.get("next_action") or row.get("recommended_action") or "").strip().lower()
    blocker_class = str(row.get("go_no_go_blocker_class") or "")
    issue = str(row.get("issue") or "")
    effective_flow_blocker_class = str(row.get("effective_flow_blocker_class") or "")
    blocker_text = f"{blocker_class};{issue}"

    if effective_flow_blocker_class.startswith("non_actionable_"):
        return 80
    if next_action.startswith("keep as observe/bucket-hold learning"):
        return 80
    if next_action.startswith("do not repair this paper row first"):
        return 80
    if "do not repair this paper row first" in next_action:
        return 80
    if "wait for a fresh in-window row" in next_action:
        return 75

    if "candidate_bucket_mismatch" in blocker_text:
        if str(row.get("go_no_go_blocker_scope") or "") == "current":
            return 0
        if "late_or_historical" in blocker_text:
            return 4
        return 1
    if "strategy_above_candidate_quote_missing" in blocker_text:
        return 2
    if "model_quality_core_probability_market_confirmation" in blocker_text:
        return 3
    if "nocturnal_daymax_replay" in blocker_text:
        return 4
    if "core_probability_fragile_review" in blocker_text:
        return 5
    if "fragile_weather_review" in blocker_text:
        return 6
    return 20


def operator_focus_sort_key(row: Mapping[str, Any]) -> tuple:
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    domain = str(row.get("domain") or "")
    source_quality_action = str(row.get("source_quality_execution_action") or "")
    issue = str(row.get("issue") or "")
    next_action = str(row.get("next_action") or row.get("recommended_action") or "")
    next_action_normalized = next_action.strip().lower()
    wait_only_action = next_action_normalized.startswith("wait ")
    go_no_go_scope = str(row.get("go_no_go_blocker_scope") or "")
    go_no_go_class = str(row.get("go_no_go_blocker_class") or "")
    go_no_go_late_context_wait = (
        domain == "go_no_go_watch"
        and go_no_go_scope == "current"
        and go_no_go_class == "timing_after_fact_or_late_context"
    )
    go_no_go_action_rank = _go_no_go_watch_action_rank(row)
    go_no_go_non_actionable = domain == "go_no_go_watch" and go_no_go_action_rank >= 75
    source_quality_wait_state = (
        domain == "source_quality_execution"
        and str(row.get("source_quality_immediate_operator_state") or "").startswith("wait_")
    )
    source_quality_monitor_state = (
        domain == "source_quality_execution"
        and source_quality_action in {"monitor_clean_samples", "clear_to_watch_review"}
    )
    source_runtime_focus = any(
        (
            domain == "source_quality_execution",
            row.get("source_drilldown_hard_context"),
            row.get("source_drilldown_review_ready"),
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
    if (
        domain == "source_quality_execution"
        and not source_quality_wait_state
        and not source_quality_monitor_state
        and not wait_only_action
    ):
        focus_rank = 0
    elif (
        domain == "go_no_go_watch"
        and not go_no_go_late_context_wait
        and not wait_only_action
        and not go_no_go_non_actionable
    ):
        focus_rank = 1
    elif domain == "source_quality_execution":
        focus_rank = 5
    elif domain == "go_no_go_watch":
        focus_rank = 6
    elif source_runtime_focus and domain in {
        "source_quality_execution",
        "source_reliability_drilldown",
        "brain_gap_repair",
        "source_reliability",
    }:
        focus_rank = 2
    elif current_probability_source_focus:
        focus_rank = 3
    elif domain == "current_probability_context" and row.get("current_live_repair_focus"):
        focus_rank = 4
    elif domain == "current_probability_context":
        focus_rank = 5
    elif domain == "probability_overconfidence":
        focus_rank = 6
    elif domain == "forecast_calibration":
        focus_rank = 7
    elif domain == "calibration_hardening":
        focus_rank = 8
    else:
        focus_rank = 9
    domain_order = {
        "source_quality_execution": 0,
        "go_no_go_watch": 1,
        "source_reliability_drilldown": 2,
        "brain_gap_repair": 2,
        "source_reliability": 3,
        "current_probability_context": 4,
        "probability_overconfidence": 5,
        "forecast_calibration": 6,
        "calibration_hardening": 7,
        "probability_calibration": 8,
        "settlement_verification": 9,
        "consensus_shadow": 10,
    }
    source_quality_action_order = {
        "repair_source_context_then_grade": 0,
        "resolve_source_conflict_then_grade": 1,
        "source_c_evidence_upgrade": 2,
        "repair_runtime_grade": 3,
        "remove_stale_weak_flag": 4,
        "clear_sample_blockers": 5,
        "replay_observed_source_split": 6,
        "replay_post_peak_closeout": 7,
        "replay_nocturnal_daymax_context": 8,
        "review_source_preference": 9,
        "monitor_source_replay_queue": 10,
        "monitor_clean_samples": 11,
        "clear_to_watch_review": 12,
    }
    return (
        focus_rank,
        priority_order.get(str(row.get("priority")), 9),
        1 if source_quality_wait_state else 0,
        1 if go_no_go_late_context_wait else 0,
        go_no_go_action_rank if domain == "go_no_go_watch" else 99,
        domain_order.get(domain, 99),
        source_quality_action_order.get(source_quality_action, 99) if domain == "source_quality_execution" else 99,
        str(row.get("icao") or ""),
        issue,
    )


def operator_focus_rows(actions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [dict(row) for row in sorted(actions, key=operator_focus_sort_key)]


def limit_operator_queue_noise(
    rows_in: Sequence[Mapping[str, Any]],
    *,
    calibration_hardening_limit: int = 24,
    forecast_calibration_limit: int = 24,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    out: list[dict[str, Any]] = []
    kept_by_domain: Counter[str] = Counter()
    suppressed_by_domain: Counter[str] = Counter()
    domain_limits = {
        "calibration_hardening": calibration_hardening_limit,
        "forecast_calibration": forecast_calibration_limit,
    }
    for row in rows_in:
        domain = str(row.get("domain") or "")
        limit = domain_limits.get(domain)
        if limit is not None:
            if kept_by_domain[domain] >= limit:
                suppressed_by_domain[domain] += 1
                continue
            kept_by_domain[domain] += 1
        out.append(dict(row))
    return out, dict(suppressed_by_domain)


def rows_fn(payload: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping):
        return []
    return rows(payload)


def compact_operator_focus(
    rows_in: Sequence[Mapping[str, Any]],
    *,
    source_runtime_tail_payload: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    source_quality_covered_icaos: set[str] = set()
    source_review_handoff_icaos: set[str] = set()
    go_no_go_covered_icaos: set[str] = set()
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
    source_quality_execution_icaos = {
        str(row.get("icao") or "").strip().upper()
        for row in rows_in
        if str(row.get("domain") or "") == "source_quality_execution"
        and str(row.get("icao") or "").strip()
    }
    for row in rows_in:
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
        if domain == "go_no_go_watch" and icao:
            if icao in source_quality_covered_icaos:
                continue
            go_no_go_covered_icaos.add(icao)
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
                or (domain == "brain_gap_repair" and icao in source_review_handoff_icaos)
                or (domain == "source_reliability" and icao in source_review_handoff_icaos)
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
        if (
            icao
            and icao in go_no_go_covered_icaos
            and domain in {"source_reliability_drilldown", "source_reliability", "current_probability_context", "brain_gap_repair"}
        ):
            continue
        if (
            icao
            and (icao in source_quality_covered_icaos or icao in source_quality_execution_icaos)
            and domain in duplicate_source_domains
        ):
            continue
        out.append(action)
    return out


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
        f"- Source runtime sampling: **{len(summary_payload.get('source_runtime_sampling_icaos') or [])}** "
        f"`{summary_payload.get('source_runtime_sampling_icaos')}`",
        f"- Source runtime ready-to-clear: **{len(summary_payload.get('source_runtime_ready_to_clear_icaos') or [])}** "
        f"`{summary_payload.get('source_runtime_ready_to_clear_icaos')}`",
        f"- Source runtime repair execution: **{summary_payload.get('source_runtime_repair_execution_rows')}** "
        f"`{summary_payload.get('source_runtime_repair_execution_icaos')}`",
        f"- Source watch follow-up: **{summary_payload.get('source_drilldown_watch_followup_rows')}** "
        f"`{summary_payload.get('source_drilldown_watch_followup_icaos')}`",
        f"- Source watch wait-state: **{summary_payload.get('source_watch_followup_wait_rows')}** "
        f"`{summary_payload.get('source_watch_followup_wait_icaos')}`",
        f"- Source watch repair-ready: **{summary_payload.get('source_watch_followup_repair_review_ready_rows')}** "
        f"`{summary_payload.get('source_watch_followup_repair_review_ready_icaos')}`",
        f"- Source watch/background focus: **{len(summary_payload.get('source_watch_icaos') or [])}** "
        f"`{summary_payload.get('source_watch_icaos')}`",
        f"- Candidate selection repairs: **{summary_payload.get('candidate_selection_repair_rows')}** "
        f"`{summary_payload.get('candidate_selection_repair_icaos')}` "
        f"`{summary_payload.get('candidate_selection_repair_actions')}`",
        f"- Active focus ICAOs: `{summary_payload.get('active_focus_icaos')}`",
        f"- Operator queue rows: **{summary_payload.get('operator_queue_rows')}**",
        "",
        "## Next Focus",
        "",
        "| Priority | Domain | ICAO | Issue | Samples | Action |",
        "|---|---|---|---|---:|---|",
    ]
    queue = payload.get("operator_queue") or summary_payload.get("next_focus") or payload.get("rows") or []
    for row in queue[:40]:
        passed = row.get("source_quality_consecutive_pass")
        required = row.get("source_quality_required_clean_samples")
        remaining = row.get("source_quality_clean_samples_remaining")
        sample_text = ""
        if passed is not None and required is not None:
            sample_text = f"{passed}/{required}"
            if remaining is not None:
                sample_text = f"{sample_text} ({remaining} left)"
        lines.append(
            f"| {row.get('priority')} | {row.get('domain')} | {row.get('icao')} | "
            f"{row.get('issue')} | {sample_text} | {row.get('recommended_action')} |"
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
    "source_quality_consecutive_pass",
    "source_quality_required_clean_samples",
    "source_quality_clean_samples_remaining",
    "candidate_selection_repair_class",
    "candidate_selection_repair_action",
    "candidate_selection_closure_criterion",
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
