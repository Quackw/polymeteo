from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim
from scripts.weather_brain_paper_trade_summary import summarize as summarize_paper_rows

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
    decision_row,
    preflip_row,
)


def test_summary_surfaces_refined_current_repair_focus_class_for_quote_missing_entry_window(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "diagnostic_blocker_subclass": "brain_strategy_contradicts_weather_brain",
                "preflip_bucket_link_status": "strategy_above_candidate",
                "paper_timing_label": "entry_window",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_repair_focus_details"] == [
        {
            "icao": "SAEZ",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "strategy_above_candidate_quote_missing_current",
        }
    ]


def test_simulator_row_merges_current_repair_focus_class_for_quote_missing_entry_window(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KSEA",
                city="Seattle / Sea-Tac",
                local_date="2026-06-16",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=68,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                source_trust="clean_source",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="watch_only_brain_uncertain:runner_visible_but_brain_uncertain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KSEA",
                local_date="2026-06-16",
                primary_bucket=63,
                candidate_next_bucket=64,
                strategy_alignment_bucket=68,
                candidate_bucket_link_status="strategy_above_candidate",
                entry_timing_state="entry_window",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                model_quality_only=False,
                market_comparison={
                    "market_compare_status": "market_not_pricing_candidate_yet",
                    "candidate_market_yes_price": 0.36,
                    "candidate_market_no_price": 0.64,
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "market_not_pricing_candidate_yet",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="KSEA",
                city="Seattle / Sea-Tac",
                local_date="2026-06-16",
                brain_verdict="brain_uncertain",
                source_trust="clean_source",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["current_repair_allowed"] is True
    assert row["current_repair_focus_class"] == "strategy_above_candidate_quote_missing_current"


def test_simulator_row_falls_back_to_control_primary_blocker_for_current_repair_focus(
    tmp_path: Path,
) -> None:
    rows = [
        {
            "icao": "KSEA",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
            "paper_timing_label": "entry_window",
            "current_repair_allowed": True,
            "control_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
        }
    ]

    sim.merge_summary_repair_focus(
        rows,
        {"paper_money_lane_current_repair_focus_details": []},
    )

    assert rows[0]["current_repair_focus_class"] == "strategy_above_candidate_quote_missing_current"


def test_simulator_row_prefers_explicit_current_price_context_focus_over_generic_control_primary(
    tmp_path: Path,
) -> None:
    rows = [
        {
            "icao": "KSEA",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "bucket_alignment",
            "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
            "paper_timing_label": "entry_window",
            "current_repair_allowed": True,
            "price_context_repair_class": "candidate_bucket_mismatch_current",
            "control_primary_blocker_class": "core_probability_low",
        }
    ]

    sim.merge_summary_repair_focus(
        rows,
        {"paper_money_lane_current_repair_focus_details": []},
    )

    assert rows[0]["current_repair_focus_class"] == "candidate_bucket_mismatch_current"


def test_simulator_row_falls_back_to_explicit_post_timing_repair_class_for_post_window_focus(
    tmp_path: Path,
) -> None:
    rows = [
        {
            "icao": "HKO",
            "local_date": "2026-06-17",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_timing_repair_candidate": True,
            "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
        }
    ]

    sim.merge_summary_repair_focus(
        rows,
        {
            "paper_money_lane_current_repair_focus_details": [],
            "paper_money_lane_post_window_repair_focus_details": [],
        },
    )

    assert rows[0]["post_window_repair_class"] == "strategy_above_candidate_quote_missing_after_window"


def test_simulator_row_preserves_quote_gap_post_window_focus_for_watch_only_missing_candidate_context(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="NZWN",
                city="Wellington",
                local_date="2026-06-17",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=17,
                strategy_price=None,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
                strategy_decision="lesson_only",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="NZWN",
                local_date="2026-06-17",
                primary_bucket=14,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="missing_strategy_bucket",
                strategy_alignment_bucket=17,
                entry_timing_state="watch_only",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["not_in_entry_window"]},
                strategy_alignment_market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="NZWN",
                city="Wellington",
                local_date="2026-06-17",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "NZWN",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "repair source/runtime context before Telegram candidate selection",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "NZWN",
                "current_flow_block_type": "bootstrap_or_watch",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "active_lane_exposure": False,
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "recommended_action": "operator_review_source_preference_keep_tg_suppressed",
                "next_action": "operator_review_source_preference_keep_tg_suppressed",
            }
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "local_time": "2026-06-17T07:00:00",
                "timing_status": "preheat_wait",
            }
        ],
    )

    row = next(item for item in payload["rows"] if item["icao"] == "NZWN")
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate_quote_missing"
    assert row["price_context_candidate_bucket_source"] == "missing_candidate"
    assert row["price_context_market_status"] == "no_candidate_bucket"
    assert row["post_timing_primary_blocker_class"] == "strategy_above_candidate_quote_missing_after_window"
    assert row["post_timing_repair_candidate"] is True
    assert row["post_window_repair_class"] == "strategy_above_candidate_quote_missing_after_window"


def test_summary_keeps_non_actionable_defaulted_quote_gap_in_review_only_bridge_current(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "diagnostic_blocker_subclass": "brain_strategy_contradicts_weather_brain",
                "preflip_bucket_link_status": "strategy_above_candidate",
                "paper_timing_label": "entry_window",
                "price_diagnostic_class": "defaulted_price",
                "price_relevance_class": "non_actionable:defaulted_price",
                "price_required_for_strict_watch": False,
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
                "price_context_market_status": "candidate_not_quoted",
                "telegram_blockers": ["review_only_low_core_bridge", "core_probability_too_low"],
                "preflip_model_quality_only": True,
                "telegram_preflip_model_quality_only": True,
                "telegram_model_quality_only_upstream": True,
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_repair_focus_details"] == [
        {
            "icao": "SAEZ",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "review_only_low_core_bridge_current",
        }
    ]
    assert summary["paper_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "SAEZ",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "brain",
            "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "review_only_low_core_bridge_current",
        }
    ]


def test_summary_surfaces_refined_current_repair_focus_class_for_core_market_bucket_mismatch(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "paper_timing_label": "entry_window",
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_repair_focus_details"] == [
        {
            "icao": "OPKC",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "candidate_bucket_mismatch_current",
        }
    ]


def test_summary_surfaces_source_context_replay_for_core_market_when_runtime_blocker_is_present(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "paper_timing_label": "entry_window",
                "preflip_bucket_link_status": "strategy_above_candidate",
                "telegram_blockers": ["source_context_replay", "core_probability_too_low", "fragile_weather_context"],
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_repair_focus_details"] == [
        {
            "icao": "OPKC",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "source_context_replay",
        }
    ]


def test_summary_keeps_bucket_alignment_current_focus_when_reason_group_is_not_selected_but_bucket_repair_is_explicit(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "KSEA",
                "city": "Seattle / Sea-Tac",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "clean_source",
                "diagnostic_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "diagnostic_blocker_subclass": "bucket_alignment:cancelled",
                "paper_timing_label": "entry_window",
                "price_context_diagnostic_class": "candidate_bucket_mismatch",
                "price_context_repair_class": "candidate_bucket_mismatch_current",
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_repair_focus_details"] == [
        {
            "icao": "KSEA",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "bucket_alignment",
            "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "candidate_bucket_mismatch_current",
        }
    ]


def test_summary_keeps_quote_gap_current_focus_when_reason_group_is_not_selected_but_quote_gap_is_explicit(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "KSFO",
                "city": "San Francisco",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "clean_source",
                "diagnostic_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "diagnostic_blocker_subclass": "bucket_alignment:cancelled",
                "paper_timing_label": "entry_window",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
                "price_context_market_status": "candidate_not_quoted",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_live_repair_focus_rows"] == 1
    assert summary["paper_money_lane_current_repair_focus_details"] == [
        {
            "icao": "KSFO",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "bucket_alignment",
            "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "strategy_above_candidate_quote_missing_current",
        }
    ]


def test_summary_refines_source_context_replay_to_source_preference_review_ready(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "UUWW",
                "city": "Moscow",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "paper_timing_label": "entry_window",
                "telegram_blockers": ["source_context_replay", "core_probability_too_low"],
                "source_runtime_flow_block_type": "source_context_replay",
                "source_runtime_resolution_class": "source_preference_review_ready",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "UUWW",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "source_preference_review_ready_current",
        }
    ]


def test_summary_refines_source_context_replay_to_observed_support_refresh(tmp_path: Path) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "paper_timing_label": "entry_window",
                "telegram_blockers": ["source_context_replay", "strategy_core_not_ready", "core_probability_too_low"],
                "source_runtime_flow_block_type": "source_context_replay",
                "source_runtime_resolution_class": "observed_support_refresh_required",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "EHAM",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "observed_support_refresh_current",
        }
    ]


def test_summary_refines_source_context_replay_to_observed_source_split_replay(tmp_path: Path) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "CYYZ",
                "city": "Toronto",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "paper_timing_label": "entry_window",
                "telegram_blockers": ["source_context_replay", "strategy_core_not_ready", "core_probability_too_low"],
                "source_runtime_flow_block_type": "source_context_replay",
                "source_runtime_resolution_class": "observed_source_split_replay_required",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "CYYZ",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "observed_source_split_replay_current",
        }
    ]


def test_summary_advisory_source_preference_shadow_does_not_mask_core_market_focus() -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "paper_timing_label": "entry_window",
                "telegram_blockers": [
                    "source_preference_review_ready",
                    "strategy_core_not_ready",
                    "core_probability_too_low",
                ],
                "source_runtime_flow_block_type": "source_context_replay",
                "source_runtime_resolution_class": "source_preference_review_ready",
                "source_runtime_alert_scope": "watch_or_advisory_no_hard_source",
                "source_runtime_replay_priority": "watch",
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "active_lane_exposure": False,
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "EHAM",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "core_market_core_probability_current",
        }
    ]


def test_summary_does_not_let_stale_source_context_replay_mask_core_quality_focus() -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "UUWW",
                "city": "Moscow",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "paper_timing_label": "entry_window",
                "telegram_blockers": [
                    "source_context_replay",
                    "fallback_probability_surface",
                    "core_probability_too_low",
                    "fragile_weather_context",
                ],
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "preflip_strategy_core_blockers": ["core_probability_too_low"],
                "current_flow_block_type": "timing_or_truth_wait",
                "source_runtime_flow_block_type": "timing_or_truth_wait",
                "source_runtime_resolution_class": "timing_wait",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_current_live_repair_focus_details"] == [
        {
            "icao": "UUWW",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "core_market",
            "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
            "paper_timing_label": "entry_window",
            "current_repair_focus_class": "core_market_probability_surface_core_probability_fragile_current",
        }
    ]


def test_stale_alignment_source_repair_uses_current_decision_as_timing_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="ZBAA",
                city="Beijing",
                local_date="2026-06-09",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=28,
                strategy_price=0.34,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
                alignment_reason="source_repair_required",
                gap_priority="P1",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="ZBAA",
                local_date="2026-06-09",
                primary_bucket=28,
                candidate_next_bucket=28,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["late_context"]},
            )
        ],
        decision_rows=[
            decision_row(
                icao="ZBAA",
                city="Beijing",
                local_date="2026-06-09",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["current_brain_verdict"] == "brain_late_context"
    assert row["current_source_trust"] == "late_context_only"
    assert row["decision_snapshot_mismatch"] is True
    assert row["current_decision_repair_cleared"] is True
    assert row["historical_repair_snapshot_cleared"] is True
    assert row["effective_gap_priority"] is None
    assert row["effective_alignment_reason"] == "historical_repair_snapshot_cleared_by_current_decision"
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_late_hold:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "late_context_core_blocked"
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["historical_repair_snapshot_cleared_rows"] == 1
