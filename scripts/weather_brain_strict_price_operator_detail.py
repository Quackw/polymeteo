"""Operator-facing price diagnostic detail for strict paper signals.

This helper is read-only and formatting/classification-only. It does not select
strict candidates, loosen gates, send Telegram messages, place orders, or change
runtime state.
"""

from __future__ import annotations

from typing import Any, Mapping


def price_default_operator_detail(
    *,
    price_default_bottleneck_status: str,
    defaulted_price_rows: int,
    gate_relevant_defaulted_price_rows: int,
    by_defaulted_price_context: Mapping[str, int],
    by_required_price_context_diagnostic_class: Mapping[str, int],
) -> dict[str, Any]:
    quote_contexts = {
        "candidate_quote_missing_price",
        "missing_candidate_market_price",
        "unlinked_market_price",
        "missing_raw_price",
        "invalid_raw_price",
    }
    if gate_relevant_defaulted_price_rows:
        status = "active_strict_price_bottleneck"
        interpretation = (
            "real strict-ready rows are blocked by missing/defaulted market price; repair quote linkage before TG"
        )
    elif defaulted_price_rows:
        status = "not_current_strict_bottleneck"
        interpretation = (
            "defaulted prices exist, but none are gate-relevant strict candidates; current blocker is bucket/timing/brain flow"
        )
    else:
        status = "clear"
        interpretation = "no defaulted price rows observed in strict paper surface"

    contexts = by_required_price_context_diagnostic_class if gate_relevant_defaulted_price_rows else by_defaulted_price_context
    actions: list[dict[str, Any]] = []
    for context, count in sorted(contexts.items()):
        if context in quote_contexts:
            action = "repair_market_quote_ingestion_or_candidate_price_link"
            severity = "P1" if gate_relevant_defaulted_price_rows else "P2"
        elif context == "no_candidate_bucket":
            action = "repair_candidate_bucket_generation_or_timing_before_price_ingest"
            severity = "P2"
        elif context == "primary_fallback_aligned":
            action = "candidate bucket missing; primary aligns but remains fallback-only for strict diagnostics"
            severity = "P2"
        elif context == "primary_fallback_aligned_current":
            action = "candidate bucket missing; primary aligns but remains fallback-only for strict diagnostics"
            severity = "P2"
        elif context == "primary_fallback_aligned_late_or_historical":
            action = "keep as stale/late primary-fallback alignment evidence; inspect only if it recurs in current entry window"
            severity = "P3"
        elif context == "primary_fallback_mismatch":
            action = "repair candidate_next_bucket generation and inspect primary-vs-strategy bucket drift"
            severity = "P2"
        elif context == "primary_fallback_mismatch_current":
            action = "repair current candidate_next_bucket generation or strategy bucket linkage before strict review"
            severity = "P2"
        elif context == "primary_fallback_mismatch_late_or_historical":
            action = "keep as stale/timing-masked linkage evidence; inspect only if it recurs in current entry window"
            severity = "P3"
        elif context == "directional_strategy_bucket_expected":
            action = "confirm directional strategy bucket has matching market quote/evidence before strict review"
            severity = "P2"
        elif context == "directional_strategy_bucket_quote_missing_current":
            action = "restore market quote linkage for the current directional strategy bucket before strict review"
            severity = "P2"
        elif context == "directional_strategy_bucket_quote_missing_late_or_preheat":
            action = "keep as timing-masked quote gap; recheck when local entry window opens"
            severity = "P3"
        elif context == "directional_strategy_bucket_quote_confirmed_current":
            action = "quote exists for directional bucket; next repair is weather/brain confirmation, not price linkage"
            severity = "P2"
        elif context == "directional_strategy_bucket_quote_confirmed_late_or_preheat":
            action = "quote exists, but row is late/preheat; keep suppressed and wait for next entry window"
            severity = "P3"
        elif context == "strategy_above_candidate_current":
            action = "inspect strategy-above-runner bucket linkage in current entry window"
            severity = "P2"
        elif context == "strategy_above_candidate_late_or_historical":
            action = "treat strategy-above-runner mismatch as stale/late unless it recurs in current entry window"
            severity = "P3"
        elif context == "strategy_above_candidate_quote_missing_current":
            action = (
                "restore quote coverage for the selected strategy bucket above the quoted runner candidate "
                "before strict review"
            )
            severity = "P2"
        elif context == "strategy_above_candidate_quote_missing_late_or_historical":
            action = "keep as stale/late strategy-bucket quote gap; inspect only if it recurs in current entry window"
            severity = "P3"
        elif context == "strategy_not_selected_by_preflip_alignment":
            action = "do not repair this paper row first; preflip selected a different strategy bucket"
            severity = "INFO"
        elif context == "true_missing_candidate":
            action = "repair candidate bucket generation; no candidate or primary fallback is available"
            severity = "P2"
        elif context == "missing_strategy_bucket_current":
            action = "repair current strategy alignment row so paper bucket can link to preflip diagnostics"
            severity = "P2"
        elif context == "missing_strategy_bucket_late_or_historical":
            action = "keep as late/history strategy-link context; inspect only if current entry-window rows repeat it"
            severity = "P3"
        elif context == "strategy_bucket_absent_non_actionable":
            action = "do not treat WAIT/source-conflict rows with no concrete strategy bucket as bucket-linkage repairs"
            severity = "INFO"
        elif context == "missing_preflip_snapshot_current":
            action = "restore current preflip snapshot coverage for this city/date"
            severity = "P2"
        elif context == "missing_preflip_snapshot_late_or_historical":
            action = "keep as late/history snapshot coverage context; inspect only if current rows repeat it"
            severity = "P3"
        elif context == "missing_preflip_snapshot_non_actionable":
            action = "do not repair as entry snapshot; row has no concrete strategy bucket and is diagnostic-only"
            severity = "INFO"
        elif context == "candidate_bucket_mismatch_current":
            action = "keep review-only until current preflip candidate bucket matches the paper strategy bucket"
            severity = "P2"
        elif context == "candidate_bucket_mismatch_late_or_historical":
            action = "treat as stale/late linkage context; inspect only if it recurs in current entry window"
            severity = "P3"
        elif context == "missing_preflip_city_snapshot":
            action = "restore_preflip_snapshot_coverage_for_city_date"
            severity = "P2"
        else:
            action = "inspect_price_context_before_promotion"
            severity = "P2"
        actions.append(
            {
                "context": context,
                "rows": count,
                "severity": severity,
                "next_action": action,
            }
        )

    return {
        "price_default_operator_status": status,
        "price_default_operator_interpretation": interpretation,
        "price_default_diagnostic_actions": actions,
        "price_default_bottleneck_status": price_default_bottleneck_status,
    }
