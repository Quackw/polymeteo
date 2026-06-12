"""Repair class helpers for strict paper signal diagnostics.

Pure helpers extracted from the strict paper signal board. They classify
already-built row dictionaries for diagnostics and summary buckets only; they
do not change paper permissions, Telegram readiness, live gates, or source
policy.
"""

from __future__ import annotations

from typing import Any, Mapping


CANONICAL_TIMING_BLOCK_STATUSES = {
    "late_watch_only",
    "post_close_block",
    "preheat_wait",
    "preheat_watch_only",
}
NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET = "non_actionable_strategy_without_bucket"
NON_ACTIONABLE_RESEARCH_STRATEGY = "non_actionable_research_strategy"


def effective_flow_blocker_class(row: Mapping[str, Any]) -> str:
    if row.get("strict_paper_signal_candidate"):
        return "passed"
    local_date = str(row.get("local_date") or "").strip()
    city_timing_local_date = str(row.get("city_timing_local_date") or "").strip()
    if local_date and city_timing_local_date and local_date != city_timing_local_date:
        return "historical_local_date"
    city_timing_status = str(row.get("city_timing_status") or "")
    if row.get("city_timing_tg_allowed") is False and city_timing_status in CANONICAL_TIMING_BLOCK_STATUSES:
        return "timing"
    paper_timing = str(row.get("paper_timing_label") or "")
    if paper_timing in {
        "late_hold",
        "too_early_preheat",
        "too_late_entry",
        "waiting_near_peak_confirmation",
    }:
        return "timing"
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    gate = str(row.get("weather_brain_gate") or "")
    if (
        row.get("strategy_bucket") in (None, "")
        and gate == "strategy_without_bucket"
        and (
            strategy in {"thermal_missing_identity", "thermal_observation", "source_conflict_block"}
            or side in {"WAIT", "DO_NOT_TOUCH"}
        )
    ):
        return NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET
    blockers = {str(blocker) for blocker in row.get("blockers") or []}
    if (
        "not_money_lane_strategy" in blockers
        and row.get("strict_review_backlog_candidate") is False
        and str(row.get("promotion_target") or "") == "none"
    ):
        return NON_ACTIONABLE_RESEARCH_STRATEGY
    return str(row.get("diagnostic_blocker_class") or "unknown")


def price_context_repair_class(row: Mapping[str, Any]) -> str:
    diagnostic = str(row.get("price_context_diagnostic_class") or "unknown")
    timing_masked = (
        str(row.get("effective_flow_blocker_class") or "") in {"timing", "historical_local_date"}
        or str(row.get("paper_timing_label") or "") in {"late_hold", "too_late_entry"}
        or str(row.get("city_timing_status") or "") in {"late_watch_only", "post_close_block"}
    )
    if diagnostic == "strategy_above_candidate":
        return "strategy_above_candidate_late_or_historical" if timing_masked else "strategy_above_candidate_current"
    if diagnostic == "strategy_above_candidate_quote_missing":
        return (
            "strategy_above_candidate_quote_missing_late_or_historical"
            if timing_masked
            else "strategy_above_candidate_quote_missing_current"
        )
    if diagnostic == "strategy_not_selected_by_preflip_alignment":
        return "strategy_not_selected_by_preflip_alignment"
    if diagnostic == "directional_strategy_bucket_expected":
        market_status = str(row.get("price_context_market_status") or "")
        quote_missing = market_status in {"", "no_candidate_bucket", "candidate_not_quoted", "candidate_quote_missing_price"}
        if quote_missing:
            return (
                "directional_strategy_bucket_quote_missing_late_or_preheat"
                if timing_masked
                else "directional_strategy_bucket_quote_missing_current"
            )
        return (
            "directional_strategy_bucket_quote_confirmed_late_or_preheat"
            if timing_masked
            else "directional_strategy_bucket_quote_confirmed_current"
        )
    if diagnostic == "primary_fallback_mismatch":
        return "primary_fallback_mismatch_late_or_historical" if timing_masked else "primary_fallback_mismatch_current"
    if diagnostic == "missing_preflip_city_snapshot":
        if (
            row.get("strategy_bucket") in (None, "")
            and str(row.get("weather_brain_gate") or "") == "strategy_without_bucket"
        ):
            return "missing_preflip_snapshot_non_actionable"
        return "missing_preflip_snapshot_late_or_historical" if timing_masked else "missing_preflip_snapshot_current"
    if diagnostic == "missing_strategy_bucket":
        strategy = str(row.get("strategy") or "")
        side = str(row.get("side") or "").upper()
        gate = str(row.get("weather_brain_gate") or "")
        if (
            row.get("strategy_bucket") in (None, "")
            and (
                strategy in {"thermal_observation", "source_conflict_block"}
                or side in {"WAIT", "DO_NOT_TOUCH"}
                or gate == "strategy_without_bucket"
            )
        ):
            return "strategy_bucket_absent_non_actionable"
        return "missing_strategy_bucket_late_or_historical" if timing_masked else "missing_strategy_bucket_current"
    if diagnostic in {"candidate_quote_missing_price", "missing_candidate_market_price", "unlinked_market_price"}:
        if (
            str(row.get("paper_outcome") or "") == "paper_not_simulated_no_bucket"
            and str(row.get("weather_brain_gate") or "") == "strategy_without_bucket"
        ):
            return "strategy_bucket_absent_non_actionable"
    if diagnostic != "candidate_bucket_mismatch":
        return diagnostic
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    gate = str(row.get("weather_brain_gate") or "")
    if (
        row.get("strategy_bucket") in (None, "")
        and (
            strategy in {"thermal_observation", "source_conflict_block"}
            or side in {"WAIT", "DO_NOT_TOUCH"}
            or gate == "strategy_without_bucket"
        )
    ):
        return "strategy_bucket_absent_non_actionable"
    if timing_masked:
        return "candidate_bucket_mismatch_late_or_historical"
    return "candidate_bucket_mismatch_current"


def source_repair_class(row: Mapping[str, Any]) -> str:
    source_class = str(row.get("source_diagnostic_class") or "unknown")
    if source_class in {"clean_source", "source_check_unavailable"}:
        return source_class

    blockers = [str(blocker) for blocker in row.get("blockers") or []]
    source_blocks_strict = any(blocker.startswith("source_not_clean_for_strict_signal:") for blocker in blockers)
    effective = str(row.get("effective_flow_blocker_class") or "")
    non_source_blockers = [
        blocker
        for blocker in blockers
        if not blocker.startswith("source_not_clean_for_strict_signal:")
        and blocker != "current_decision_source_repair_required"
    ]

    if source_class == "source_advisory_conflict":
        if source_blocks_strict and effective not in {"timing", "historical_local_date"} and not non_source_blockers:
            return "source_gate_relevant_conflict"
        return "source_advisory_shadow"

    if source_class == "source_repair_required":
        if source_blocks_strict and effective not in {"timing", "historical_local_date"}:
            return "source_gate_relevant_repair_required"
        return "source_repair_required_shadow"

    if source_blocks_strict and effective not in {"timing", "historical_local_date"}:
        return f"{source_class}_gate_relevant"
    return f"{source_class}_shadow"


def underlying_repair_class(row: Mapping[str, Any]) -> str:
    diagnostic = str(row.get("diagnostic_blocker_class") or "unknown")
    if diagnostic != "brain":
        return diagnostic
    effective = str(row.get("effective_flow_blocker_class") or "")
    if effective == "brain":
        return "brain_active_current_confirmation"
    return "brain_shadow_historical_or_timing"
