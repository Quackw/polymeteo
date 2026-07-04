#!/usr/bin/env python3
"""Counter reconciliation helpers for weather-brain go/no-go board.

These helpers explain strict/review/research/soft counter relationships. They
do not compute the final go/no-go verdict or promotion thresholds.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Mapping, Sequence


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _safe_int(value: Any, default: int = 0) -> int:
    parsed = _safe_float(value)
    return int(parsed) if parsed is not None else default


def _maybe_int(value: Any) -> int | None:
    if value in (None, "", "—", "n/a"):
        return None
    return _safe_int(value)


def strict_lane_empty_reason(*, supported_count: int, strict_summary: Mapping[str, Any]) -> str:
    if supported_count > 0:
        return "strict_supported_rows_present"
    if _safe_int(strict_summary.get("strict_paper_signal_candidates")) > 0:
        return "strict_signal_candidates_present"
    if _safe_int(strict_summary.get("strict_review_backlog_rows")) > 0:
        return "waiting_strict_review_closeout_thresholds"
    if _safe_int(strict_summary.get("passed_non_strict_rows")) > 0:
        return "passed_rows_not_promotable_to_strict"
    return "no_strict_or_review_candidates"


def strict_review_next_unlocks(
    strict_summary: Mapping[str, Any],
    *,
    validation_min_closed: int,
    edge_min_closed: int,
    promotion_min_closed: int,
) -> list[dict[str, Any]]:
    decisions = strict_summary.get("strict_review_backlog_class_decisions")
    if not isinstance(decisions, Mapping):
        return []
    out: list[dict[str, Any]] = []
    for klass, decision in sorted(decisions.items()):
        if not isinstance(decision, Mapping):
            continue
        closed = _safe_int(decision.get("closed_rows"))
        out.append(
            {
                "class": str(klass),
                "decision": decision.get("decision"),
                "closed_rows": closed,
                "pending_rows": _safe_int(decision.get("pending_rows")),
                "wins": _safe_int(decision.get("wins")),
                "losses": _safe_int(decision.get("losses")),
                "pnl_usd": _safe_float(decision.get("pnl_usd"), 0.0),
                "win_rate": _safe_float(decision.get("win_rate")),
                "rows_to_10": max(0, validation_min_closed - closed),
                "rows_to_25": max(0, edge_min_closed - closed),
                "rows_to_40": max(0, promotion_min_closed - closed),
                "next_action": decision.get("next_action"),
                "icaos": decision.get("icaos") if isinstance(decision.get("icaos"), list) else [],
            }
        )
    return out


def strict_effective_flow_detail(
    strict_summary: Mapping[str, Any],
    strict_rows: Sequence[Mapping[str, Any]],
    *,
    benign_classes: Sequence[str],
    limit: int = 10,
) -> dict[str, Any]:
    raw_counts = strict_summary.get("by_effective_flow_blocker_class")
    if not isinstance(raw_counts, Mapping) or not raw_counts:
        return {
            "strict_effective_flow_status": "effective_flow_missing",
            "strict_effective_flow_blocker_classes": {},
            "strict_active_effective_flow_blocker_classes": {},
            "strict_active_effective_flow_repair_classes": {},
            "strict_active_effective_flow_icaos": [],
            "strict_active_effective_flow_details": [],
            "strict_effective_flow_next_action": "rebuild weather_brain_strict_paper_signal_board with effective_flow_blocker_class before judging active flow repairs",
        }

    by_effective = {
        str(klass): _safe_int(count)
        for klass, count in raw_counts.items()
        if _safe_int(count) > 0
    }
    benign_set = set(benign_classes)
    candidate_active_classes = {
        klass: count
        for klass, count in by_effective.items()
        if klass not in benign_set
    }
    candidate_active_rows = [
        row
        for row in strict_rows
        if str(row.get("effective_flow_blocker_class") or "") in candidate_active_classes
    ]

    def row_is_active_effective_flow(row: Mapping[str, Any]) -> bool:
        effective = str(row.get("effective_flow_blocker_class") or "").strip()
        if effective != "non_actionable_city_quarantine":
            return True
        return any(
            str(row.get(key) or "").strip()
            for key in (
                "timing_allowed_failure_class",
                "timing_allowed_core_repair_class",
                "timing_allowed_next_repair",
            )
        )

    active_rows = [row for row in candidate_active_rows if row_is_active_effective_flow(row)]
    active_class_names = {
        str(row.get("effective_flow_blocker_class") or "").strip()
        for row in active_rows
        if str(row.get("effective_flow_blocker_class") or "").strip()
    }
    active_classes = {
        klass: count
        for klass, count in candidate_active_classes.items()
        if klass in active_class_names
    }

    def refined_repair_class(row: Mapping[str, Any]) -> str:
        effective = str(row.get("effective_flow_blocker_class") or "").strip() or "unknown"
        timing_failure_class = str(row.get("timing_allowed_failure_class") or "").strip()
        timing_core_repair_class = str(row.get("timing_allowed_core_repair_class") or "").strip()
        if (
            timing_failure_class == "candidate_bucket_mismatch"
            and timing_core_repair_class == "repair_bucket_alignment_before_core_confirmation"
        ):
            return "candidate_bucket_mismatch_current"
        candidates: list[str] = []
        if effective == "bucket_alignment":
            candidates = [
                str(row.get("price_context_repair_class") or "").strip(),
                timing_failure_class,
                timing_core_repair_class,
                str(row.get("underlying_repair_class") or "").strip(),
                str(row.get("diagnostic_blocker_reason_group") or "").strip(),
            ]
        elif effective == "core_market":
            candidates = [
                timing_failure_class,
                timing_core_repair_class,
                str(row.get("price_context_repair_class") or "").strip(),
                str(row.get("diagnostic_blocker_reason_group") or "").strip(),
                str(row.get("underlying_repair_class") or "").strip(),
            ]
        elif effective == "source":
            candidates = [
                str(row.get("source_repair_class") or "").strip(),
                str(row.get("source_diagnostic_class") or "").strip(),
                str(row.get("diagnostic_blocker_reason_group") or "").strip(),
            ]
        elif effective == "brain":
            candidates = [
                str(row.get("diagnostic_blocker_reason_group") or "").strip(),
                str(row.get("current_brain_verdict") or "").strip(),
                str(row.get("brain_verdict") or "").strip(),
            ]
        elif effective == "price":
            candidates = [
                str(row.get("price_context_repair_class") or "").strip(),
                str(row.get("price_context_diagnostic_class") or "").strip(),
                str(row.get("diagnostic_blocker_reason_group") or "").strip(),
            ]
        else:
            candidates = [
                str(row.get("diagnostic_blocker_reason_group") or "").strip(),
                str(row.get("underlying_repair_class") or "").strip(),
            ]
        for candidate in candidates:
            if candidate and candidate != effective and candidate != "unknown":
                if candidate == "strategy_above_candidate_quote_missing_current":
                    return "strategy_above_candidate_quote_missing_current"
                if candidate == "candidate_bucket_mismatch":
                    return "candidate_bucket_mismatch_current"
                if (
                    candidate == "repair_bucket_alignment_before_core_confirmation"
                    and timing_failure_class == "candidate_bucket_mismatch"
                ):
                    return "candidate_bucket_mismatch_current"
                return candidate
        return effective

    active_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in active_rows
            if str(row.get("icao") or "").strip()
        }
    )
    active_refined_classes = dict(
        Counter(refined_repair_class(row) for row in active_rows if isinstance(row, Mapping))
    )
    details: list[dict[str, Any]] = []
    for row in active_rows[:limit]:
        detail = {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "paper_permission": row.get("paper_permission"),
                "city_timing_status": row.get("city_timing_status"),
                "city_timing_local_date": row.get("city_timing_local_date"),
                "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
                "effective_flow_blocker_class": row.get("effective_flow_blocker_class"),
                "refined_repair_class": refined_repair_class(row),
                "diagnostic_blocker_reason_group": row.get("diagnostic_blocker_reason_group"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "source_diagnostic_class": row.get("source_diagnostic_class"),
                "source_repair_class": row.get("source_repair_class"),
                "price_context_diagnostic_class": row.get("price_context_diagnostic_class"),
                "price_context_repair_class": row.get("price_context_repair_class"),
                "price_context_market_status": row.get("price_context_market_status"),
                "preflip_candidate_next_bucket": row.get("preflip_candidate_next_bucket"),
                "preflip_primary_bucket": row.get("preflip_primary_bucket"),
                "price_context_bucket_delta": row.get("price_context_bucket_delta"),
                "price_context_primary_bucket_delta": row.get("price_context_primary_bucket_delta"),
                "timing_allowed_failure_class": row.get("timing_allowed_failure_class"),
                "timing_allowed_core_repair_class": row.get("timing_allowed_core_repair_class"),
                "timing_allowed_next_repair": row.get("timing_allowed_next_repair"),
                "entry_price_source": row.get("entry_price_source"),
                "entry_price_raw": row.get("entry_price_raw"),
                "entry_price_defaulted": row.get("entry_price_defaulted"),
            }
        if row.get("strategy_decision") not in (None, ""):
            detail["strategy_decision"] = row.get("strategy_decision")
        details.append(detail)

    if _safe_int(strict_summary.get("strict_paper_signal_candidates")) > 0:
        status = "strict_candidate_available"
        next_action = "operator review strict paper candidates; TG/live still require strict watcher discipline"
    elif active_classes:
        status = "active_flow_repair_needed"
        next_action = "repair listed active effective flow blockers before treating timing/history rows as the bottleneck"
    else:
        status = "timing_or_historical_only"
        next_action = "wait for fresh local entry windows and supported closeout evidence; no active price/source/brain blocker is exposed now"

    return {
        "strict_effective_flow_status": status,
        "strict_effective_flow_blocker_classes": by_effective,
        "strict_active_effective_flow_blocker_classes": active_classes,
        "strict_active_effective_flow_repair_classes": active_refined_classes,
        "strict_active_effective_flow_icaos": active_icaos,
        "strict_active_effective_flow_details": details,
        "strict_effective_flow_next_action": next_action,
    }


def filter_rows_by_strategy(
    supported: Sequence[Mapping[str, Any]],
    strategies: set[str],
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    money_rows = [row for row in supported if str(row.get("strategy") or "").strip() in strategies]
    research_rows = [row for row in supported if row not in money_rows]
    return money_rows, research_rows


def strategy_counts(rows_: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return dict(
        Counter(
            str(row.get("strategy") or "unknown").strip() or "unknown"
            for row in rows_
        )
    )


def research_supported_details(rows_: Sequence[Mapping[str, Any]], *, limit: int = 10) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows_[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "paper_outcome": row.get("paper_outcome"),
                "paper_pnl_usd": row.get("paper_pnl_usd"),
                "paper_win": row.get("paper_win"),
                "truth_bucket": row.get("truth_bucket"),
                "scope_reason": "strategy_not_in_money_lane",
            }
        )
    return out


def counter_reconciliation_detail(
    *,
    money_supported_rows: int,
    money_closed_rows: int,
    all_supported_rows: int,
    all_closed_rows: int,
    research_supported_rows: int,
    research_closed_rows: int,
    strict_summary: Mapping[str, Any],
    soft_summary: Mapping[str, Any],
    closeout_summary: Mapping[str, Any],
) -> dict[str, Any]:
    closeout_supported_closed = _maybe_int(closeout_summary.get("supported_closed_rows"))
    closeout_strict_closed = _maybe_int(closeout_summary.get("strict_closed_rows"))
    closeout_soft_closed = _maybe_int(closeout_summary.get("soft_closed_rows"))
    strict_review_closed = _safe_int(strict_summary.get("strict_review_backlog_closed_rows"))
    strict_review_pending = _safe_int(strict_summary.get("strict_review_backlog_pending_rows"))
    soft_closed = _safe_int(soft_summary.get("soft_supported_closed_rows"))
    outside_lane_sources = {
        "research_supported_closed": research_closed_rows,
        "strict_review_backlog_closed": strict_review_closed,
        "soft_supported_closed": soft_closed,
        "closeout_diagnostic_supported_closed": closeout_supported_closed or 0,
        "closeout_diagnostic_strict_closed": closeout_strict_closed or 0,
        "closeout_diagnostic_soft_closed": closeout_soft_closed or 0,
    }
    primary_reason = "none"
    primary_count = 0
    for reason, count in outside_lane_sources.items():
        if count > primary_count:
            primary_reason = reason
            primary_count = count

    if money_closed_rows > 0:
        status = "money_lane_closed_rows_present"
        interpretation = "Go/no-go can start validating the money-lane supported sample, but 10/25/40 thresholds still apply."
        next_action = "continue collecting money-lane supported closeout"
    elif all_closed_rows > 0 or strict_review_closed > 0 or soft_closed > 0 or (closeout_supported_closed or 0) > 0:
        status = "closeout_exists_outside_money_lane_counter"
        interpretation = (
            "Closeout evidence exists, but the go/no-go money-lane counter is still zero because rows are research, "
            "strict-review backlog, or soft-supported evidence rather than accepted money-lane supported rows."
        )
        next_action = "inspect excluded/review/soft classes before promoting any class into the money-lane counter"
    elif money_supported_rows > 0:
        status = "money_lane_rows_pending_truth"
        interpretation = "Money-lane supported rows exist, but none are closed yet."
        next_action = "wait for official closeout/truth before judging edge"
    else:
        status = "no_money_lane_supported_rows_yet"
        interpretation = "No accepted money-lane supported rows are available for go/no-go validation."
        next_action = "repair timing/brain/bucket/source flow until strict money-lane rows reach paper simulation"

    return {
        "status": status,
        "interpretation": interpretation,
        "next_action": next_action,
        "money_lane_supported_rows": money_supported_rows,
        "money_lane_supported_closed_rows": money_closed_rows,
        "all_supported_rows": all_supported_rows,
        "all_supported_closed_rows": all_closed_rows,
        "research_supported_rows": research_supported_rows,
        "research_supported_closed_rows": research_closed_rows,
        "strict_review_backlog_closed_rows": strict_review_closed,
        "strict_review_backlog_pending_rows": strict_review_pending,
        "soft_supported_closed_rows": soft_closed,
        "closeout_diagnostic_supported_closed_rows": closeout_supported_closed,
        "closeout_diagnostic_strict_closed_rows": closeout_strict_closed,
        "closeout_diagnostic_soft_closed_rows": closeout_soft_closed,
        "outside_money_lane_closed_sources": outside_lane_sources,
        "primary_outside_money_lane_reason": primary_reason,
        "primary_outside_money_lane_count": primary_count,
    }
