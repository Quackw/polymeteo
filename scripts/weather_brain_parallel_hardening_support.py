#!/usr/bin/env python3
"""Pure row-building helpers for weather_brain_parallel_hardening_board.

Read-only helpers only. This module does not send Telegram messages, enable
live trading, change risk limits, or place orders.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

STRICT_LANE = "strict_supported"
SOFT_LANE = "soft_supported"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
FALLBACK_MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
HARD_NO_PROMOTE_REASONS = {
    "shadow_only_strategy",
    "city_quarantine",
    "source_blocker",
    "active_p0",
    "active_p1",
    "missing_local_date",
    "date_mismatch",
    "missing_closeout",
    "missing_truth_bucket",
}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def source_runtime_row_blocks_phase(row: Mapping[str, Any]) -> bool:
    """Return whether a source runtime row should block downstream quality repair."""

    decision = str(row.get("decision") or "")
    repair_status = str(row.get("repair_status") or "")
    action = str(row.get("action") or "")
    blockers = [item for item in row.get("source_quality_sample_blockers") or [] if str(item)]
    if blockers:
        return True
    if decision == "ready_for_operator_clear_to_watch":
        return True
    if repair_status in {"still_blocked", "repair_blocked", "repair_ready_to_clear_to_watch"}:
        return True
    return action not in {"monitor_clean_samples"}


def source_watch_followup_row_blocks_phase(row: Mapping[str, Any]) -> bool:
    """Return whether a source watch follow-up should block downstream quality repair."""

    decision = str(row.get("decision") or "")
    if decision == "review_source_replay_tail_before_paper_quality":
        return True
    next_action = str(row.get("next_action") or "").strip().lower()
    if "no replay action required" in next_action:
        return False
    state = str(row.get("source_quality_immediate_operator_state") or "")
    if state in {"wait_current_truth_and_timing", "wait_current_truth", "wait_timing_window"}:
        return True
    if state.startswith("wait_") and next_action:
        return True
    return False


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def money_lane_strategies(payload: Mapping[str, Any]) -> set[str]:
    strategies = {
        str(item).strip()
        for item in (summary(payload).get("money_candidate_strategies") or [])
        if str(item).strip()
    }
    return strategies or set(FALLBACK_MONEY_LANE_STRATEGIES)


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def text_has_any(text: str, needles: Iterable[str]) -> bool:
    lowered = text.lower()
    return any(needle.lower() in lowered for needle in needles)


def hard_reason(row: Mapping[str, Any]) -> str:
    reason = str(row.get("pending_reason") or "")
    detail = str(row.get("pending_detail") or row.get("operational_policy_reason") or "")
    if reason in HARD_NO_PROMOTE_REASONS:
        return reason
    if text_has_any(detail, HARD_NO_PROMOTE_REASONS):
        return detail
    return ""


def closed_stats(closed_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    wins = sum(1 for row in closed_rows if str(row.get("paper_outcome") or "") == "paper_win")
    losses = sum(1 for row in closed_rows if str(row.get("paper_outcome") or "") == "paper_loss")
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed_rows), 4)
    return {
        "closed_rows": len(closed_rows),
        "wins": wins,
        "losses": losses,
        "win_rate": ratio(wins, len(closed_rows)),
        "pnl_usd": pnl,
    }


def similar_rows(target: Mapping[str, Any], history: list[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    target_icao = str(target.get("icao") or "").strip().upper()
    target_strategy = str(target.get("strategy") or "").strip()
    target_side = str(target.get("side") or "").strip()
    target_bucket = bucket_int(target.get("strategy_bucket"))
    exact: list[Mapping[str, Any]] = []
    family: list[Mapping[str, Any]] = []
    for row in history:
        if str(row.get("paper_outcome") or "") not in CLOSED_OUTCOMES:
            continue
        strategy = str(row.get("strategy") or "").strip()
        side = str(row.get("side") or "").strip()
        bucket = bucket_int(row.get("strategy_bucket"))
        if strategy != target_strategy or side != target_side:
            continue
        bucket_close = target_bucket is not None and bucket is not None and abs(bucket - target_bucket) <= 1
        if not bucket_close:
            continue
        family.append(row)
        if str(row.get("icao") or "").strip().upper() == target_icao:
            exact.append(row)
    return exact, family


def prior_verdict(stats: Mapping[str, Any], *, min_rows: int) -> str:
    closed = int(stats.get("closed_rows") or 0)
    win_rate = safe_float(stats.get("win_rate"), 0.0) or 0.0
    pnl = safe_float(stats.get("pnl_usd"), 0.0) or 0.0
    if closed <= 0:
        return "no_similar_closed_prior"
    if closed < min_rows:
        return "thin_prior_watch_only"
    if pnl > 0 and win_rate >= 0.55:
        return "historical_prior_supports_review"
    return "historical_prior_warns_or_neutral"


def build_replay_rows(
    diagnostic_rows: list[Mapping[str, Any]],
    paper_rows: list[Mapping[str, Any]],
    historical_prior_by_icao: Mapping[str, Mapping[str, Any]],
    historical_coverage_by_icao: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    current = [row for row in diagnostic_rows if row.get("lane") in {STRICT_LANE, SOFT_LANE}]
    out: list[dict[str, Any]] = []
    for row in current:
        icao = str(row.get("icao") or "").strip().upper()
        prior = historical_prior_by_icao.get(icao, {})
        coverage = historical_coverage_by_icao.get(icao, {})
        exact, family = similar_rows(row, paper_rows)
        exact_stats = closed_stats(exact)
        family_stats = closed_stats(family)
        verdict = prior_verdict(exact_stats, min_rows=3)
        if verdict in {"no_similar_closed_prior", "thin_prior_watch_only"}:
            verdict = prior_verdict(family_stats, min_rows=8)
        station_prior_verdict = str(prior.get("prior_verdict") or "missing_station_prior")
        station_coverage_status = str(coverage.get("coverage_status") or prior.get("source_scope") or "unknown")
        station_prior_context = (
            "station_prior_available"
            if station_prior_verdict != "missing_station_prior" and station_coverage_status != "unknown"
            else "station_prior_missing_or_unknown"
        )
        out.append(
            {
                "workstream": "historical_replay_prior",
                "icao": row.get("icao"),
                "lane": row.get("lane"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "pending_reason": row.get("pending_reason"),
                "exact_icao_strategy_bucket": exact_stats,
                "family_strategy_bucket": family_stats,
                "prior_verdict": verdict,
                "station_prior_context": station_prior_context,
                "station_prior_verdict": station_prior_verdict,
                "station_source_scope": prior.get("source_scope"),
                "station_sample_n": prior.get("sample_n"),
                "station_primary_bucket_rate": prior.get("primary_bucket_rate"),
                "station_neighbor_bucket_rate": prior.get("neighbor_bucket_rate"),
                "station_directional_bias": prior.get("directional_bias"),
                "station_coverage_status": station_coverage_status,
                "decision": "use_as_context_only",
                "next_action": "wait for current closeout; use prior only to prepare post-closeout review",
                "read_only": True,
            }
        )
    return out


def soft_rule(row: Mapping[str, Any], money_strategies: set[str], replay_by_key: Mapping[tuple[str, str, str, str], Mapping[str, Any]]) -> dict[str, Any]:
    strategy = str(row.get("strategy") or "").strip()
    reason = str(row.get("pending_reason") or "")
    hard = hard_reason(row)
    key = (
        str(row.get("icao") or ""),
        str(row.get("strategy") or ""),
        str(row.get("side") or ""),
        str(row.get("strategy_bucket") or ""),
    )
    replay = replay_by_key.get(key, {})
    prior = str(replay.get("prior_verdict") or "no_similar_closed_prior")
    outcome = str(row.get("paper_outcome") or "")
    pnl = safe_float(row.get("paper_pnl_usd"), 0.0)

    if hard:
        decision = "keep_soft_or_blocked_shadow"
        next_action = f"do not promote until hard reason is gone: {hard}"
    elif strategy not in money_strategies:
        decision = "keep_soft_research_only"
        next_action = "strategy is not in strict money-lane policy"
    elif reason != "closed_scored":
        decision = "wait_for_closeout_before_promotion_review"
        next_action = "keep policy steady; evaluate only after settled truth"
    elif outcome == "paper_win" and (pnl or 0.0) > 0 and prior == "historical_prior_supports_review":
        decision = "strict_review_candidate_after_closeout"
        next_action = "review this soft class for strict-review, not direct strict promotion"
    elif outcome == "paper_win" and (pnl or 0.0) > 0:
        decision = "soft_positive_needs_more_prior"
        next_action = "collect more similar closes before strict-review"
    else:
        decision = "do_not_promote_after_closeout"
        next_action = "settled truth or historical prior is not strong enough"

    return {
        "workstream": "soft_to_strict_review_rule",
        "icao": row.get("icao"),
        "lane": row.get("lane"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": row.get("strategy_bucket"),
        "pending_reason": reason,
        "paper_outcome": row.get("paper_outcome"),
        "historical_prior": prior,
        "decision": decision,
        "next_action": next_action,
        "promotion_target": "strict_review_only",
        "read_only": True,
    }


def replay_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("icao") or ""),
        str(row.get("strategy") or ""),
        str(row.get("side") or ""),
        str(row.get("strategy_bucket") or ""),
    )


def p2_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        out.append(
            {
                "workstream": "p2_money_repair",
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "lead_gap": row.get("lead_gap"),
                "gaps": row.get("gaps"),
                "operator_repair_track": row.get("operator_repair_track"),
                "gap_board_next_action": row.get("gap_board_next_action"),
                "decision": "repair_before_promotion",
                "next_action": row.get("next_action"),
                "closure_criterion": row.get("closure_criterion"),
                "what_it_means_for_head": row.get("what_it_means_for_head"),
                "candidate_selection_repair_class": row.get("candidate_selection_repair_class"),
                "candidate_selection_repair_action": row.get("candidate_selection_repair_action"),
                "candidate_selection_closure_criterion": row.get("candidate_selection_closure_criterion"),
                "candidate_selection_decision_basis": row.get("candidate_selection_decision_basis"),
                "station_prior_verdict": row.get("station_prior_verdict"),
                "station_source_scope": row.get("station_source_scope"),
                "station_sample_n": row.get("station_sample_n"),
                "station_primary_bucket_rate": row.get("station_primary_bucket_rate"),
                "station_neighbor_bucket_rate": row.get("station_neighbor_bucket_rate"),
                "read_only": True,
            }
        )
    return out


def tg_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        if str(row.get("row_state") or "") == "telegram_ready":
            decision = "tg_ready_by_current_gate"
            next_action = "do not override; let strict Telegram watcher handle freshness"
        else:
            decision = "keep_review_or_blocked"
            next_action = row.get("primary_next_action")
        out.append(
            {
                "workstream": "telegram_review_blocker",
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "row_state": row.get("row_state"),
                "strategy": row.get("strategy"),
                "strategy_core_gate": row.get("strategy_core_gate"),
                "decision": decision,
                "next_action": next_action,
                "unblock_criterion": row.get("telegram_unblock_criterion"),
                "read_only": True,
            }
        )
    return out


def freshness_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    s = summary(payload)
    status = str(s.get("status") or "unknown")
    severity = str(s.get("severity") or "unknown")
    if status == "fresh" and severity == "OK":
        decision = "freshness_ok"
        next_action = "keep watchdog active"
    else:
        decision = "repair_freshness_before_closeout_judgment"
        next_action = str(s.get("next_action") or "rerun freshness/queue before trusting closeout boards")
    return [
        {
            "workstream": "evidence_freshness",
            "component": "weather_core_watch_evidence_queue",
            "status": status,
            "severity": severity,
            "queue_age_sec": s.get("queue_age_sec"),
            "decision": decision,
            "next_action": next_action,
            "read_only": True,
        }
    ]


def quality_focus_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    concrete_rows: list[dict[str, Any]] = []
    global_rows: list[dict[str, Any]] = []
    priority_rank = {"P0": 0, "P1": 1}
    domain_rank = {
        "go_no_go_watch": 0,
        "brain_gap_repair": 1,
        "current_probability_context": 2,
        "source_quality_execution": 3,
        "forecast_calibration": 4,
        "calibration_hardening": 5,
    }
    for row in rows(payload):
        priority = str(row.get("priority") or "").strip().upper()
        if priority not in {"P0", "P1"}:
            continue
        next_action = str(row.get("next_action") or "")
        operator_basis = str(row.get("operator_decision_basis") or "")
        quality_wait = bool(row.get("truth_wait")) or next_action.startswith("wait ") or "truth_wait=" in operator_basis
        domain = str(row.get("domain") or "")
        issue = str(row.get("issue") or "")
        candidate_selection_class = str(row.get("candidate_selection_repair_class") or "").strip()
        effective_flow_blocker_class = str(row.get("effective_flow_blocker_class") or "").strip()
        underlying_repair_class = str(row.get("underlying_repair_class") or "").strip()
        non_actionable_quality_focus = (
            effective_flow_blocker_class.startswith("non_actionable_")
            or underlying_repair_class == "city_quarantine_shadow"
        )
        late_context_quality_focus = (
            domain == "brain_gap_repair"
            and "late_weather_context_only" in operator_basis
        )
        quality_wait = quality_wait or late_context_quality_focus
        quality_shadow = (
            domain in {"forecast_calibration", "calibration_hardening"}
            or non_actionable_quality_focus
            or "shadow" in next_action.lower()
        )
        quality_review = (
            domain == "current_probability_context"
            and (
                "core_market_not_confirming_strategy" in issue
                or "keep TG strict" in next_action
                or "keep TG/live strict" in operator_basis
            )
        ) or late_context_quality_focus or "not a promotion gate" in operator_basis
        current_go_no_go = domain == "go_no_go_watch" and (
            issue.startswith("current:") or str(row.get("go_no_go_blocker_scope") or "") == "current"
        )
        actionability_rank = (
            8
            if non_actionable_quality_focus
            else 7
            if late_context_quality_focus
            else 0
            if candidate_selection_class or current_go_no_go
            else domain_rank.get(domain, 9)
        )
        candidate_selection_action = (
            row.get("candidate_selection_repair_action") or next_action
            if candidate_selection_class
            else None
        )
        focus_row = {
            "workstream": "quality_operator_focus",
            "icao": row.get("icao"),
            "priority": priority,
            "domain": row.get("domain"),
            "issue": row.get("issue"),
            "decision": (
                "wait_for_quality_evidence_before_repair"
                if quality_wait
                else "review_quality_focus_before_promotion"
                if quality_review
                else "repair_quality_focus_before_promotion"
            ),
            "next_action": next_action,
            "closure_criterion": row.get("closure_criterion"),
            "operator_decision_basis": operator_basis or None,
            "candidate_selection_repair_class": candidate_selection_class or None,
            "candidate_selection_repair_action": candidate_selection_action,
            "effective_flow_blocker_class": effective_flow_blocker_class or None,
            "underlying_repair_class": underlying_repair_class or None,
            "actionability_rank": actionability_rank,
            "quality_wait": quality_wait,
            "quality_review": quality_review,
            "quality_shadow": quality_shadow,
            "read_only": True,
        }
        icao = str(row.get("icao") or "").strip().upper()
        if icao == "ALL":
            global_rows.append(focus_row)
        else:
            concrete_rows.append(focus_row)

    def focus_sort_key(row: Mapping[str, Any]) -> tuple[bool, int, int, str]:
        actionability = row.get("actionability_rank")
        return (
            bool(row.get("quality_wait")),
            int(actionability) if actionability is not None else 9,
            priority_rank.get(str(row.get("priority") or ""), 9),
            str(row.get("icao") or ""),
        )

    concrete_rows.sort(key=focus_sort_key)
    global_rows.sort(key=focus_sort_key)
    return (concrete_rows + global_rows)[:limit]


def source_runtime_sampling_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        action = str(row.get("action") or "")
        repair_status = str(row.get("repair_status") or "")
        row_scope = str(row.get("row_scope") or "")
        if row_scope != "runtime_repair_execution":
            continue
        if action not in {"monitor_clean_samples", "source_c_evidence_upgrade", "clear_to_watch_review"} and repair_status not in {
            "collecting_clean_samples",
            "repair_ready_to_clear_to_watch",
        }:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        consecutive = row.get("consecutive_pass")
        required = row.get("required_clean_samples")
        if action == "clear_to_watch_review" or repair_status == "repair_ready_to_clear_to_watch":
            decision = "ready_for_operator_clear_to_watch"
            next_action = str(row.get("next_action") or row.get("action_detail") or "move from repair queue to watch review")
        else:
            decision = "collect_source_clean_samples"
            next_action = str(row.get("next_action") or row.get("action_detail") or "collect required clean samples before money review")
        out.append(
            {
                "workstream": "source_runtime_sampling",
                "icao": icao,
                "priority": row.get("priority"),
                "repair_status": repair_status,
                "repair_lane": row.get("repair_lane"),
                "action": action,
                "decision": decision,
                "next_action": next_action,
                "closure_criterion": row.get("closure_criterion"),
                "operator_decision_basis": row.get("operator_decision_basis"),
                "source_quality_consecutive_pass": consecutive,
                "source_quality_required_clean_samples": required,
                "source_quality_clean_samples_remaining": row.get("clean_samples_remaining"),
                "source_quality_sample_counted": row.get("sample_counted"),
                "source_quality_duplicate_sample_suppressed": row.get("duplicate_sample_suppressed"),
                "source_quality_sample_window_state": row.get("sample_window_state"),
                "source_quality_sample_blockers": row.get("sample_blockers"),
                "source_quality_last_counted_at_utc": row.get("last_counted_at_utc"),
                "source_quality_next_sample_eligible_at_utc": row.get("next_sample_eligible_at_utc"),
                "read_only": True,
            }
        )
        if len(out) >= limit:
            break
    return out


def source_watch_followup_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        row_scope = str(row.get("row_scope") or "")
        if row_scope != "source_drilldown_watch_followup":
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        immediate_state = str(row.get("immediate_operator_state") or "")
        action = str(row.get("action") or "")
        if immediate_state == "repair_review_ready":
            decision = "review_source_replay_tail_before_paper_quality"
        else:
            decision = "wait_source_tail_truth_or_timing"
        out.append(
            {
                "workstream": "source_watch_followup_tail",
                "icao": icao,
                "priority": row.get("priority"),
                "repair_status": row.get("repair_status"),
                "repair_lane": row.get("repair_lane"),
                "action": action,
                "decision": decision,
                "next_action": row.get("next_action") or row.get("action_detail"),
                "closure_criterion": row.get("closure_criterion"),
                "operator_decision_basis": row.get("operator_decision_basis"),
                "source_quality_immediate_operator_state": immediate_state,
                "source_quality_replay_current_status": row.get("replay_current_status"),
                "source_quality_replay_operator_state": row.get("replay_operator_state"),
                "source_quality_replay_evidence_state": row.get("replay_evidence_state"),
                "source_quality_sample_blockers": row.get("sample_blockers"),
                "source_quality_source_flags": row.get("source_flags"),
                "read_only": True,
            }
        )
        if len(out) >= limit:
            break
    return out


def strict_flow_frontier_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in summary(payload).get("strict_flow_repair_worklist") or []:
        if not isinstance(item, Mapping):
            continue
        repair_class = str(item.get("repair_class") or "").strip()
        if not repair_class:
            continue
        affected = [str(icao) for icao in (item.get("affected_icaos") or []) if str(icao)]
        timing_masked = repair_class.startswith("timing_masked_watch:")
        gap = str(item.get("gap") or "")
        closeout_wait = gap == "soft_money_lane_wait_closeout" or repair_class.endswith(
            ":soft_money_lane_wait_closeout"
        )
        if closeout_wait:
            decision = "wait_for_soft_money_lane_closeout"
        elif timing_masked:
            decision = "wait_for_entry_window_before_strict_repair"
        else:
            decision = "repair_strict_effective_flow_before_promotion"
        bucket_contexts = [
            context
            for context in (item.get("bucket_contexts") or [])
            if isinstance(context, Mapping)
        ]
        if not bucket_contexts:
            bucket_contexts = bucket_contexts_from_strict_rows(
                payload,
                repair_class=repair_class,
                affected_icaos=affected,
            )
        first_bucket = bucket_contexts[0] if bucket_contexts else {}
        bucket_summary = None
        bucket_delta = first_bucket.get("bucket_delta")
        show_bucket_summary = bool(first_bucket.get("bucket_path")) and not (
            closeout_wait and bucket_delta in (0, 0.0, "0", "0.0")
        )
        if show_bucket_summary:
            bucket_summary = (
                f"bucket {first_bucket.get('bucket_path')}, delta {bucket_delta}"
                if bucket_delta not in (None, "")
                else f"bucket {first_bucket.get('bucket_path')}"
            )
        out.append(
            {
                "workstream": "strict_effective_flow_frontier",
                "icao": affected[0] if affected else None,
                "affected_icaos": affected,
                "priority": item.get("priority"),
                "repair_class": repair_class,
                "gap": item.get("gap"),
                "decision": decision,
                "next_action": item.get("next_action"),
                "what_it_means_for_head": item.get("meaning"),
                "rows_count": item.get("rows"),
                "bucket_contexts": bucket_contexts,
                "bucket_summary": bucket_summary,
                "timing_masked": timing_masked,
                "read_only": True,
            }
        )
        if len(out) >= limit:
            break
    return out


def bucket_contexts_from_strict_rows(
    payload: Mapping[str, Any],
    *,
    repair_class: str,
    affected_icaos: list[str],
) -> list[Mapping[str, Any]]:
    affected = {icao.strip().upper() for icao in affected_icaos if icao.strip()}
    contexts: list[Mapping[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for row in rows(payload):
        row_repair_class = str(row.get("timing_masked_repair_class") or "").strip()
        if row_repair_class != repair_class:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if affected and icao not in affected:
            continue
        strategy_bucket = bucket_int(row.get("strategy_bucket"))
        candidate_bucket = bucket_int(row.get("price_context_candidate_bucket"))
        primary_bucket = bucket_int(row.get("price_context_primary_bucket"))
        if strategy_bucket is None and candidate_bucket is None and primary_bucket is None:
            continue
        key = (
            icao,
            row.get("strategy"),
            row.get("side"),
            strategy_bucket,
            candidate_bucket,
            primary_bucket,
        )
        if key in seen:
            continue
        seen.add(key)
        bucket_path = (
            f"{strategy_bucket}->{candidate_bucket}"
            if strategy_bucket is not None and candidate_bucket is not None
            else None
        )
        contexts.append(
            {
                "icao": icao,
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": strategy_bucket,
                "candidate_bucket": candidate_bucket,
                "primary_bucket": primary_bucket,
                "bucket_path": bucket_path,
                "bucket_delta": (
                    candidate_bucket - strategy_bucket
                    if strategy_bucket is not None and candidate_bucket is not None
                    else None
                ),
                "primary_bucket_delta": (
                    primary_bucket - strategy_bucket
                    if strategy_bucket is not None and primary_bucket is not None
                    else None
                ),
                "candidate_bucket_link_status": row.get("price_context_candidate_bucket_link_status"),
                "candidate_bucket_source": row.get("price_context_candidate_bucket_source"),
                "market_status": row.get("price_context_market_status"),
                "missing_quote_bucket": row.get("price_context_missing_quote_bucket"),
                "quoted_candidate_bucket": row.get("price_context_quoted_candidate_bucket"),
                "quote_gap_type": row.get("price_context_quote_gap_type"),
                "timing_masked_repair_class": row_repair_class,
            }
        )
    return contexts
