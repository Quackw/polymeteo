#!/usr/bin/env python3
"""Timing-open strict diagnostic helpers.

These helpers explain why a timing-allowed row is not a strict paper signal.
They do not decide Telegram eligibility or strict candidate status.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from scripts.weather_brain_strict_signal_io import safe_float, safe_int


def fragile_low_core_review_only(
    row: Mapping[str, Any],
    *,
    core_low: bool,
) -> bool:
    return core_low and bool(row.get("telegram_fragile_weather_context"))


def quote_gap_also_needs_core_confirmation(
    row: Mapping[str, Any],
    *,
    price_repair: str,
    market_verdict: str,
    core_low: bool,
    diagnostic_class: str,
    diagnostic_subclass: str,
    blockers: set[str],
) -> bool:
    if price_repair != "strategy_above_candidate_quote_missing_current":
        return False
    reason_group = str(row.get("diagnostic_blocker_reason_group") or "")
    effective_flow = str(row.get("effective_flow_blocker_class") or "")
    return (
        market_verdict == "core_probability_too_low"
        or core_low
        or diagnostic_class == "core_market"
        or diagnostic_subclass == "core_market_not_confirming_strategy"
        or reason_group == "core_market_not_confirming_strategy"
        or effective_flow == "core_market"
        or "core_market_not_confirming_strategy" in blockers
    )


def timing_allowed_non_candidate_details(rows_: list[Mapping[str, Any]], *, limit: int = 20) -> list[dict[str, Any]]:
    items = [
        row
        for row in rows_
        if row.get("city_timing_tg_allowed") is True and not row.get("strict_paper_signal_candidate")
    ]
    items.sort(
        key=lambda row: (
            str(row.get("icao") or ""),
            str(row.get("strict_review_backlog_candidate") is not True),
            str(row.get("diagnostic_blocker_class") or ""),
            str(row.get("strategy") or ""),
        )
    )
    out: list[dict[str, Any]] = []
    for row in items[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "entry_price_raw": row.get("entry_price_raw"),
                "paper_permission": row.get("paper_permission"),
                "paper_timing_label": row.get("paper_timing_label"),
                "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
                "diagnostic_blocker_subclass": row.get("diagnostic_blocker_subclass"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "brain_verdict": row.get("brain_verdict"),
                "current_brain_verdict": row.get("current_brain_verdict"),
                "current_source_trust": row.get("current_source_trust"),
                "source_diagnostic_class": row.get("source_diagnostic_class"),
                "source_repair_class": row.get("source_repair_class"),
                "preflip_candidate_next_bucket": row.get("preflip_candidate_next_bucket"),
                "preflip_primary_bucket": row.get("preflip_primary_bucket"),
                "price_context_repair_class": row.get("price_context_repair_class"),
                "price_context_bucket_delta": row.get("price_context_bucket_delta"),
                "price_context_primary_bucket_delta": row.get("price_context_primary_bucket_delta"),
                "preflip_candidate_core_probability": row.get("preflip_candidate_core_probability"),
                "preflip_candidate_market_verdict": row.get("preflip_candidate_market_verdict"),
                "preflip_candidate_market_yes_price": row.get("preflip_candidate_market_yes_price"),
                "preflip_candidate_market_no_price": row.get("preflip_candidate_market_no_price"),
                "timing_allowed_failure_class": row.get("timing_allowed_failure_class"),
                "timing_allowed_failure_factors": row.get("timing_allowed_failure_factors"),
                "timing_allowed_next_repair": row.get("timing_allowed_next_repair"),
                "timing_allowed_core_repair_class": row.get("timing_allowed_core_repair_class"),
                "timing_allowed_core_confirmation_gap": row.get("timing_allowed_core_confirmation_gap"),
                "timing_allowed_core_repair_next_action": row.get("timing_allowed_core_repair_next_action"),
                "underlying_repair_class": row.get("underlying_repair_class"),
                "strict_review_backlog_candidate": row.get("strict_review_backlog_candidate"),
                "promotion_next_action": row.get("promotion_next_action"),
                "blockers": row.get("blockers"),
            }
        )
    return out


def timing_allowed_failure_detail(
    row: Mapping[str, Any],
    *,
    allowed_gates: Sequence[str],
    ready_brain_verdicts: Sequence[str],
) -> dict[str, Any]:
    if row.get("strict_paper_signal_candidate"):
        return {
            "timing_allowed_failure_class": "strict_candidate",
            "timing_allowed_failure_factors": [],
            "timing_allowed_next_repair": "none",
        }
    if row.get("city_timing_tg_allowed") is not True:
        return {
            "timing_allowed_failure_class": None,
            "timing_allowed_failure_factors": [],
            "timing_allowed_next_repair": None,
        }

    allowed_gate_set = set(allowed_gates)
    ready_brain_set = set(ready_brain_verdicts)
    factors: list[str] = []
    blockers = {str(blocker) for blocker in row.get("blockers") or []}
    source_class = str(row.get("source_diagnostic_class") or "")
    source_repair = str(row.get("source_repair_class") or "")
    gate = str(row.get("weather_brain_gate") or "")
    brain = str(row.get("current_brain_verdict") or row.get("brain_verdict") or "")
    diagnostic_class = str(row.get("diagnostic_blocker_class") or "")
    diagnostic_subclass = str(row.get("diagnostic_blocker_subclass") or "")
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    paper_permission = str(row.get("paper_permission") or "")
    raw_price = safe_float(row.get("entry_price_raw"))
    candidate_bucket = row.get("preflip_candidate_next_bucket")
    strategy_bucket = row.get("strategy_bucket")
    price_repair = str(row.get("price_context_repair_class") or "")
    market_verdict = str(row.get("preflip_candidate_market_verdict") or "")
    core_probability = safe_float(row.get("preflip_candidate_core_probability"))
    no_price = safe_float(row.get("preflip_candidate_market_no_price"))
    core_low = market_verdict == "core_probability_too_low" or (
        core_probability is not None and core_probability < 0.3
    )
    quote_gap_with_core_confirmation_gap = quote_gap_also_needs_core_confirmation(
        row,
        price_repair=price_repair,
        market_verdict=market_verdict,
        core_low=core_low,
        diagnostic_class=diagnostic_class,
        diagnostic_subclass=diagnostic_subclass,
        blockers=blockers,
    )
    fragile_review_only = fragile_low_core_review_only(row, core_low=core_low)
    after_fact_market_moved = (
        paper_permission == "paper_blocked_after_fact_market_moved"
        or diagnostic_subclass == "timing_after_fact_market_moved"
        or str(row.get("diagnostic_blocker_reason_group") or "") == "after_fact_market_already_moved"
    )
    source_actionable = (
        source_class
        and source_class not in {"clean_source", "source_check_unavailable"}
        and source_repair not in {"source_advisory_shadow", "source_repair_required_shadow"}
    )

    if source_actionable:
        factors.append(f"source:{source_class}")
    elif source_repair in {"source_advisory_shadow", "source_repair_required_shadow"}:
        factors.append(f"source_shadow:{source_class}")
    if brain and brain not in ready_brain_set:
        factors.append(f"brain:{brain}")
    if gate not in allowed_gate_set:
        factors.append(f"gate:{gate or 'missing'}")
    if market_verdict:
        factors.append(f"market:{market_verdict}")
    if core_low:
        factors.append("core_probability_low")
    if after_fact_market_moved:
        factors.append("after_fact_market_moved")
    if fragile_review_only:
        factors.append("fragile_weather_context")
    directional_alignment_context = price_repair in {
        "strategy_above_candidate_current",
        "strategy_above_candidate_late_or_historical",
        "strategy_above_candidate_quote_missing_current",
        "strategy_above_candidate_quote_missing_late_or_historical",
        "strategy_not_selected_by_preflip_alignment",
    }
    bucket_mismatch = (
        candidate_bucket not in (None, "")
        and strategy_bucket not in (None, "")
        and str(candidate_bucket) != str(strategy_bucket)
        and not directional_alignment_context
    )
    if bucket_mismatch:
        factors.append("candidate_bucket_mismatch")
    if diagnostic_class and diagnostic_class != "passed":
        factors.append(f"diagnostic:{diagnostic_class}")
    if "not_strict_paper" in blockers:
        factors.append("permission_not_strict")
    if raw_price is None:
        factors.append("missing_raw_price")
    if strategy == "pre_peak_stall_upper_NO" and side == "NO" and no_price is not None and no_price >= 0.5:
        factors.append("no_price_not_cheap")

    unique_factors = sorted(dict.fromkeys(factors))
    if row.get("strict_review_backlog_candidate") is True:
        failure_class = "soft_money_lane_wait_closeout"
        next_repair = "keep paper-only until 10/25/40 closed rows; inspect listed factors before strict-review promotion"
    elif source_actionable:
        failure_class = "source_not_clean_for_strict"
        next_repair = "repair or review source advisory before strict/TG promotion"
    elif price_repair == "strategy_above_candidate_quote_missing_current":
        failure_class = "strategy_above_candidate_quote_missing"
        if quote_gap_with_core_confirmation_gap:
            next_repair = (
                "restore quote coverage for the selected strategy bucket above the quoted runner candidate, "
                "then improve core/market confirmation before strict review"
            )
        else:
            next_repair = (
                "restore quote coverage for the selected strategy bucket above the quoted runner candidate "
                "before strict review"
            )
    elif price_repair == "strategy_not_selected_by_preflip_alignment":
        failure_class = "strategy_not_selected_by_preflip_alignment"
        next_repair = "do not repair this paper row first; preflip selected a different strategy bucket"
    elif "candidate_bucket_mismatch" in unique_factors or diagnostic_class == "bucket_alignment":
        failure_class = "candidate_bucket_mismatch"
        next_repair = "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
    elif after_fact_market_moved:
        failure_class = "after_fact_market_moved"
        next_repair = "keep after-fact row blocked; require a fresher/cheaper candidate before strict review"
    elif fragile_review_only:
        failure_class = "fragile_weather_context_review_only"
        next_repair = "keep fragile low-core row review-only until weather/core confirmation strengthens; do not weaken TG gate"
    elif market_verdict == "core_probability_too_low" or "core_probability_low" in unique_factors:
        failure_class = "core_probability_too_low"
        next_repair = "improve core/market confirmation before strict review; do not weaken TG gate"
    elif diagnostic_class == "price":
        failure_class = "price_missing_for_timing_allowed_row"
        next_repair = "repair candidate quote linkage only for this timing-allowed row"
    elif gate not in allowed_gate_set:
        failure_class = "brain_gate_not_allowed"
        next_repair = "repair weather-brain gate alignment before strict review"
    elif "not_strict_paper" in blockers:
        failure_class = "paper_permission_not_strict"
        next_repair = "collect paper closeout evidence before promotion; no TG/live promotion"
    else:
        failure_class = "other_strict_gate_block"
        next_repair = "inspect blockers before changing any gate"

    return {
        "timing_allowed_failure_class": failure_class,
        "timing_allowed_failure_factors": unique_factors,
        "timing_allowed_next_repair": next_repair,
    }


def timing_allowed_core_repair_detail(
    row: Mapping[str, Any],
    *,
    allowed_gates: Sequence[str],
    ready_brain_verdicts: Sequence[str],
) -> dict[str, Any]:
    if row.get("strict_paper_signal_candidate"):
        return {
            "timing_allowed_core_repair_class": "strict_candidate",
            "timing_allowed_core_confirmation_gap": "none",
            "timing_allowed_core_repair_next_action": "none",
        }
    if row.get("city_timing_tg_allowed") is not True:
        return {
            "timing_allowed_core_repair_class": None,
            "timing_allowed_core_confirmation_gap": None,
            "timing_allowed_core_repair_next_action": None,
        }

    allowed_gate_set = set(allowed_gates)
    ready_brain_set = set(ready_brain_verdicts)
    source_class = str(row.get("source_diagnostic_class") or "")
    source_repair = str(row.get("source_repair_class") or "")
    gate = str(row.get("weather_brain_gate") or "")
    brain = str(row.get("current_brain_verdict") or row.get("brain_verdict") or "")
    diagnostic_class = str(row.get("diagnostic_blocker_class") or "")
    diagnostic_subclass = str(row.get("diagnostic_blocker_subclass") or "")
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    paper_permission = str(row.get("paper_permission") or "")
    candidate_bucket = row.get("preflip_candidate_next_bucket")
    strategy_bucket = row.get("strategy_bucket")
    price_repair = str(row.get("price_context_repair_class") or "")
    market_verdict = str(row.get("preflip_candidate_market_verdict") or "")
    core_probability = safe_float(row.get("preflip_candidate_core_probability"))
    no_price = safe_float(row.get("preflip_candidate_market_no_price"))
    blockers = {str(blocker) for blocker in row.get("blockers") or []}

    bucket_mismatch = (
        candidate_bucket not in (None, "")
        and strategy_bucket not in (None, "")
        and str(candidate_bucket) != str(strategy_bucket)
        and price_repair
        not in {
            "strategy_above_candidate_current",
            "strategy_above_candidate_late_or_historical",
            "strategy_above_candidate_quote_missing_current",
            "strategy_above_candidate_quote_missing_late_or_historical",
            "strategy_not_selected_by_preflip_alignment",
        }
    )
    core_low = market_verdict == "core_probability_too_low" or (
        core_probability is not None and core_probability < 0.3
    )
    quote_gap_with_core_confirmation_gap = quote_gap_also_needs_core_confirmation(
        row,
        price_repair=price_repair,
        market_verdict=market_verdict,
        core_low=core_low,
        diagnostic_class=diagnostic_class,
        diagnostic_subclass=diagnostic_subclass,
        blockers=blockers,
    )
    fragile_review_only = fragile_low_core_review_only(row, core_low=core_low)
    after_fact_market_moved = (
        paper_permission == "paper_blocked_after_fact_market_moved"
        or diagnostic_subclass == "timing_after_fact_market_moved"
        or str(row.get("diagnostic_blocker_reason_group") or "") == "after_fact_market_already_moved"
    )
    source_not_clean = (
        source_class
        and source_class not in {"clean_source", "source_check_unavailable"}
        and source_repair not in {"source_advisory_shadow", "source_repair_required_shadow"}
    )
    brain_not_ready = brain and brain not in ready_brain_set
    no_price_not_cheap = strategy == "pre_peak_stall_upper_NO" and side == "NO" and no_price is not None and no_price >= 0.5

    if source_not_clean:
        klass = "repair_source_before_core_promotion"
        gap = f"source:{source_class}"
        action = "resolve source advisory/conflict before treating core probability as promotion evidence"
    elif price_repair == "strategy_above_candidate_quote_missing_current":
        klass = "repair_strategy_bucket_quote_before_core_confirmation"
        gap = "strategy_above_candidate_quote_missing"
        if quote_gap_with_core_confirmation_gap:
            action = (
                "restore quote coverage for the selected strategy bucket above the quoted runner candidate, "
                "then refresh core/market confirmation before judging strict promotion"
            )
        else:
            action = (
                "restore quote coverage for the selected strategy bucket above the quoted runner candidate "
                "before judging core/market confirmation"
            )
    elif bucket_mismatch or diagnostic_class == "bucket_alignment":
        klass = "repair_bucket_alignment_before_core_confirmation"
        gap = f"bucket_mismatch:paper={strategy_bucket}:preflip={candidate_bucket}"
        action = "keep review-only until the paper strategy bucket matches the current preflip candidate before reading core confirmation"
    elif after_fact_market_moved:
        klass = "after_fact_market_moved_review_only"
        gap = "after_fact_market_moved"
        action = "do not promote after-fact row; wait for fresher/cheaper price context before core confirmation matters"
    elif fragile_review_only:
        klass = "fragile_weather_context_review_only"
        gap = "fragile_weather_context_low_core_bridge"
        action = "keep row review-only until fragile weather/core context strengthens; do not weaken TG strictness"
    elif core_low:
        klass = "core_probability_repair_needed"
        gap = f"core_probability_low:{core_probability}"
        action = "inspect core_vs_market probability surface and threshold fit; keep TG strict"
    elif market_verdict == "core_market_edge_unconfirmed":
        klass = "core_market_confirmation_watch"
        gap = "core_market_edge_unconfirmed"
        action = "collect market/core confirmation evidence before strict review"
    elif no_price_not_cheap:
        klass = "not_cheap_early_no_no_promotion"
        gap = f"no_price_not_cheap:{no_price}"
        action = "do not promote early NO when NO price is already rich; keep paper/review only"
    elif row.get("strict_review_backlog_candidate") is True:
        klass = "wait_soft_closeout_before_core_promotion"
        gap = "soft_supported_pending_closeout"
        action = "wait for 10/25/40 closed soft rows before any strict-review promotion"
    elif brain_not_ready or gate not in allowed_gate_set:
        klass = "brain_gate_repair_needed"
        gap = f"brain={brain or 'unknown'};gate={gate or 'missing'}"
        action = "repair weather-brain gate/runner confidence before core confirmation can matter"
    elif diagnostic_class == "price" or "price_defaulted_or_missing" in blockers:
        klass = "repair_price_link_for_timing_row"
        gap = "missing_or_defaulted_price"
        action = "repair quote linkage for timing-open row before promotion review"
    elif "not_strict_paper" in blockers:
        klass = "collect_paper_evidence_before_promotion"
        gap = "permission_not_strict"
        action = "keep paper-only until closed evidence supports strict-review promotion"
    else:
        klass = "inspect_other_core_gate_block"
        gap = "other"
        action = "inspect blockers before changing core/TG policy"

    return {
        "timing_allowed_core_repair_class": klass,
        "timing_allowed_core_confirmation_gap": gap,
        "timing_allowed_core_repair_next_action": action,
    }


def bucket_delta(left: Any, right: Any) -> int | None:
    left_int = safe_int(left)
    right_int = safe_int(right)
    if left_int is None or right_int is None:
        return None
    return left_int - right_int
