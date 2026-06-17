from __future__ import annotations

from scripts.weather_brain_strict_timing_diagnostics import (
    timing_allowed_core_repair_detail,
    timing_allowed_failure_detail,
)


def test_quote_gap_with_core_market_confirmation_gap_mentions_both_repairs() -> None:
    row = {
        "icao": "SAEZ",
        "city_timing_tg_allowed": True,
        "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
        "preflip_candidate_market_verdict": "core_probability_too_low",
        "preflip_candidate_core_probability": 0.208917,
        "diagnostic_blocker_class": "core_market",
        "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
        "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
        "effective_flow_blocker_class": "core_market",
        "current_brain_verdict": "brain_uncertain",
        "weather_brain_gate": "strategy_contradicts_weather_brain",
        "blockers": [
            "not_strict_paper",
            "core_market_not_confirming_strategy",
            "core_probability_too_low",
        ],
    }

    failure = timing_allowed_failure_detail(
        row,
        allowed_gates=["weather_window_open"],
        ready_brain_verdicts=["brain_ready"],
    )
    assert failure["timing_allowed_failure_class"] == "strategy_above_candidate_quote_missing"
    assert failure["timing_allowed_next_repair"] == (
        "restore quote coverage for the selected strategy bucket above the quoted runner candidate, "
        "then improve core/market confirmation before strict review"
    )

    core_repair = timing_allowed_core_repair_detail(
        row,
        allowed_gates=["weather_window_open"],
        ready_brain_verdicts=["brain_ready"],
    )
    assert core_repair["timing_allowed_core_repair_class"] == (
        "repair_strategy_bucket_quote_before_core_confirmation"
    )
    assert core_repair["timing_allowed_core_repair_next_action"] == (
        "restore quote coverage for the selected strategy bucket above the quoted runner candidate, "
        "then refresh core/market confirmation before judging strict promotion"
    )


def test_plain_quote_gap_without_core_market_confirmation_gap_keeps_old_repair_text() -> None:
    row = {
        "icao": "KSEA",
        "city_timing_tg_allowed": True,
        "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
        "diagnostic_blocker_class": "bucket_alignment",
        "diagnostic_blocker_subclass": "bucket_alignment:cancelled",
        "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment",
        "effective_flow_blocker_class": "bucket_alignment",
        "weather_brain_gate": "weather_window_open",
        "current_brain_verdict": "brain_ready",
        "blockers": [],
    }

    failure = timing_allowed_failure_detail(
        row,
        allowed_gates=["weather_window_open"],
        ready_brain_verdicts=["brain_ready"],
    )
    assert failure["timing_allowed_next_repair"] == (
        "restore quote coverage for the selected strategy bucket above the quoted runner candidate "
        "before strict review"
    )

    core_repair = timing_allowed_core_repair_detail(
        row,
        allowed_gates=["weather_window_open"],
        ready_brain_verdicts=["brain_ready"],
    )
    assert core_repair["timing_allowed_core_repair_next_action"] == (
        "restore quote coverage for the selected strategy bucket above the quoted runner candidate "
        "before judging core/market confirmation"
    )
