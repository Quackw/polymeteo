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


def test_watch_only_brain_uncertain_is_brain_diagnostic_not_other(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EFHK",
                city="Helsinki",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=19,
                strategy_price=0.25,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["diagnostic_blocker_subclass"] == "watch_only_brain_uncertain:runner_visible_but_brain_uncertain"
    assert row["diagnostic_blocker_reason_group"] == "watch_only_brain_uncertain"


def test_summary_surfaces_post_window_quality_focus_for_sbgr_and_excludes_non_actionable_klga(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=20,
                strategy_price=0.998,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            ),
            alignment_row(
                icao="KLGA",
                city="New York",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=87,
                strategy_price=0.012,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                gap_priority="P1",
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-14",
                primary_bucket=19,
                candidate_next_bucket=20,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={
                    "status": "cancelled",
                    "reasons": ["brain_context:brain_uncertain", "bucket_hold_too_early_before_peak:4.38h"],
                },
                strategy_core_blockers=["strategy_core_not_ready", "candidate_core_not_ready"],
                market_comparison={
                    "candidate_market_yes_price": 0.002,
                    "candidate_market_no_price": 0.998,
                },
            ),
            preflip_row(
                icao="KLGA",
                local_date="2026-06-14",
                primary_bucket=86,
                candidate_next_bucket=87,
                alert_status="pre_flip_watch",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={
                    "status": "cancelled",
                    "reasons": ["no_strategy_bucket_alignment", "core_market_not_confirming_strategy"],
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.012,
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_confidence_low",
                },
            ),
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "review_only",
                "primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    by_icao = {str(row["icao"]): row for row in payload["rows"]}
    assert by_icao["SBGR"]["preflip_candidate_core_probability"] is None
    assert by_icao["SBGR"]["preflip_candidate_probability_method"] in (None, "")
    assert by_icao["SBGR"]["preflip_candidate_core_confidence"] in (None, "")
    assert by_icao["SBGR"]["preflip_model_quality_only"] is True
    assert by_icao["SBGR"]["telegram_blockers"] == [
        "not_active_pre_flip_shape",
        "core_probability_too_low",
        "fragile_weather_context",
    ]
    assert by_icao["SBGR"]["telegram_fragile_weather_context"] is True
    assert by_icao["SBGR"]["telegram_fallback_probability_surface"] is False
    assert by_icao["SBGR"]["telegram_model_quality_only_upstream"] is True
    assert by_icao["KLGA"]["preflip_candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert by_icao["KLGA"]["preflip_model_quality_only"] is True

    summary = payload["summary"]
    assert summary["paper_money_lane_current_repair_focus_rows"] == 0
    assert summary["paper_money_lane_current_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["SBGR"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "model_quality_core_probability_fragile_after_window": 1,
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "SBGR",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
            "paper_timing_label": "too_early_preheat",
            "post_window_repair_class": "model_quality_core_probability_fragile_after_window",
        },
    ]


def test_summary_surfaces_fragile_model_quality_probability_surface_post_window_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "MMMX",
                "city": "Mexico City",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_after_fact_market_moved",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "diagnostic_blocker_class": "timing",
                "paper_timing_label": "too_early_preheat",
                "telegram_model_quality_only_upstream": True,
                "telegram_blockers": ["fallback_probability_surface", "fragile_weather_context"],
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "model_quality_probability_surface_fragile_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "MMMX",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
            "paper_timing_label": "too_early_preheat",
            "post_window_repair_class": "model_quality_probability_surface_fragile_after_window",
        }
    ]


def test_summary_falls_back_to_explicit_post_timing_focus_when_heuristic_bucket_is_empty(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "KSEA",
                "city": "Seattle",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_too_early_preheat:cancelled",
                "paper_timing_label": "too_early_preheat",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["KSEA"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "strategy_above_candidate_quote_missing_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "KSEA",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_too_early_preheat:cancelled",
            "paper_timing_label": "too_early_preheat",
            "post_window_repair_class": "strategy_above_candidate_quote_missing_after_window",
        }
    ]


def test_summary_normalizes_explicit_source_context_replay_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "KBKF",
                "city": "Buckley",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "source_context_replay",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["KBKF"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "source_context_replay_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "KBKF",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "source_context_replay_after_window",
        }
    ]


def test_summary_excludes_source_policy_shadow_wait_from_post_window_repair_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "HKO",
                "city": "Hong Kong",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
                "source_runtime_flow_block_type": "bootstrap_or_watch",
                "source_runtime_resolution_class": "source_context_bypass_recorded",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


def test_summary_excludes_watch_only_source_preference_review_without_active_exposure_from_post_window_repair_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "source_runtime_flow_block_type": "source_context_replay",
                "source_runtime_resolution_class": "source_preference_review_ready",
                "source_runtime_alert_scope": "watch_or_advisory_no_hard_source",
                "source_runtime_replay_priority": "watch",
                "current_lane_exposure_state": "strict_blocked_by_timing",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []


def test_summary_excludes_watch_only_timing_wait_without_active_exposure_from_post_window_repair_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
                "source_runtime_flow_block_type": "timing_or_truth_wait",
                "source_runtime_resolution_class": "timing_wait",
                "source_runtime_alert_scope": "watch_or_advisory_no_hard_source",
                "source_runtime_replay_priority": "watch",
                "current_lane_exposure_state": "strict_blocked_by_timing",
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

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


def test_summary_excludes_review_only_low_core_bridge_from_post_window_repair_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "review_only_low_core_bridge_after_window",
                "telegram_blockers": ["review_only_low_core_bridge", "fallback_probability_surface"],
                "telegram_model_quality_only_upstream": True,
                "price_relevance_class": "non_actionable:defaulted_price",
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}
    assert summary["by_money_lane_post_window_repair_focus_reason_group"] == {}
    assert summary["by_money_lane_post_window_repair_focus_timing"] == {}


def test_summary_excludes_watch_only_review_only_quality_rows_from_post_window_repair_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_probability_fragile_review_after_window",
                "telegram_blockers": [
                    "strategy_core_not_ready",
                    "core_probability_too_low",
                    "fragile_weather_context",
                ],
            },
            {
                "icao": "KLGA",
                "city": "New York",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_or_strategy_repair_after_window",
                "telegram_blockers": ["strategy_core_not_ready", "core_probability_too_low"],
            },
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


def test_summary_excludes_normalized_watch_only_review_rows_from_post_window_repair_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_probability_fragile_review",
                "telegram_blockers": [
                    "strategy_core_not_ready",
                    "core_probability_too_low",
                    "fragile_weather_context",
                ],
            },
            {
                "icao": "KLGA",
                "city": "New York",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "fragile_weather_review",
                "telegram_blockers": ["fragile_weather_context"],
            },
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


def test_summary_excludes_entry_window_rows_from_post_window_repair_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "KAUS",
                "city": "Austin",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "bucket_alignment",
                "diagnostic_blocker_reason_group": "no_strategy_bucket_alignment_and_core_market_not_confirming",
                "paper_timing_label": "entry_window",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_probability_fragile_review",
                "telegram_blockers": [
                    "signal_state_not_active",
                    "strategy_core_not_ready",
                    "core_market_not_confirming_strategy",
                    "core_probability_too_low",
                    "fragile_weather_context",
                ],
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


def test_simulator_carries_strict_price_context_into_watch_focus_for_saez_lesson_only(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-16",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=68,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                strategy_decision="lesson_only",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SAEZ",
                local_date="2026-06-16",
                primary_bucket=67,
                candidate_next_bucket=None,
                strategy_alignment_bucket=68,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                model_quality_only=False,
                signal_state={"status": "cancelled", "reasons": []},
                market_comparison={},
            )
        ],
        decision_rows=[
            decision_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-16",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        city_timing_rows=[
            {
                "icao": "SAEZ",
                "local_time": "2026-06-16T11:00:00-03:00",
                "local_date": "2026-06-16",
                "timing_status": "preheat_watch_only",
                "recommended_action": "wait for local entry window",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate_quote_missing"
    assert row["price_context_repair_class"] == "strategy_above_candidate_quote_missing_late_or_historical"
    assert row["price_relevance_class"] == "non_actionable:defaulted_price"
    assert row["effective_flow_blocker_class"] == "timing"
    assert row["post_timing_primary_blocker_class"] == "timing_after_fact_or_late_context"
    assert row["post_timing_repair_candidate"] is False


def test_summary_falls_back_to_explicit_candidate_quote_missing_price_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "WMKK",
                "city": "Kuala Lumpur",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "candidate_quote_missing_price_after_window",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["WMKK"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "candidate_quote_missing_price_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "WMKK",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "candidate_quote_missing_price_after_window",
        }
    ]


def test_summary_excludes_explicit_post_window_lesson_only_rows(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "RKSI",
                "city": "Seoul",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "candidate_bucket_mismatch_late_or_historical",
                "strategy_decision": "lesson_only",
                "promotion_target": "none",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


def test_summary_falls_back_to_explicit_intraday_pending_bucket_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "intraday_bucket_pending_after_window",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["OPKC"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "intraday_bucket_pending_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "OPKC",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "intraday_bucket_pending_after_window",
        }
    ]


def test_summary_falls_back_to_explicit_core_probability_market_confirmation_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_probability_market_confirmation_after_window",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["RJTT"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "core_probability_market_confirmation_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "RJTT",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "core_probability_market_confirmation_after_window",
        }
    ]
