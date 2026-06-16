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
        "strategy_above_candidate_quote_missing_current": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "KSEA",
            "local_date": "2026-06-15",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_too_early_preheat:cancelled",
            "paper_timing_label": "too_early_preheat",
            "post_window_repair_class": "strategy_above_candidate_quote_missing_current",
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


def test_simulator_merges_go_no_go_focus_fields_for_sbgr_source_preference_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                strategy_price=0.56,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="late_context_core_blocked",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-15",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
            )
        ],
        decision_rows=[
            decision_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep TG suppressed while source preference remains review-only",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "SBGR",
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "root_cause": "taf_conflict",
                "components": ["taf_vs_observed_conflict"],
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "source_preference_review_ready_after_window"
    assert row["post_timing_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert "source_preference_review_ready" in row["post_timing_secondary_blockers"]


def test_preheat_source_repair_is_timing_primary_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=74,
                strategy_price=None,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
                strategy_blockers=["source_repair_required"],
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-09",
                primary_bucket=74,
                candidate_next_bucket=None,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["source_repair_required"]},
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["historical_repair_snapshot_cleared"] is False
    assert row["effective_gap_priority"] == "P2"
    assert row["effective_alignment_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_too_early_preheat:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "timing_too_early_preheat:cancelled"


def test_simulator_uses_city_timing_context_for_watch_only_sbgr_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=20,
                strategy_price=0.998,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-15",
                primary_bucket=19,
                candidate_next_bucket=20,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={
                    "status": "cancelled",
                    "reasons": ["brain_context:brain_uncertain"],
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep TG suppressed while source preference remains review-only",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "SBGR",
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "root_cause": "taf_conflict",
                "components": ["taf_vs_observed_conflict"],
            }
        ],
        city_timing_rows=[
            {
                "icao": "SBGR",
                "local_time": "2026-06-15T11:00:00-03:00",
                "timing_status": "preheat_wait",
                "recommended_action": "wait for local entry window",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["paper_timing_label"] == "watch_only"
    assert row["city_timing_status"] == "preheat_wait"
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["control_primary_next_action"] == (
        "wait for local entry window before treating probability/weather repairs as current blockers"
    )
    assert row["post_timing_primary_blocker_class"] == "source_preference_review_ready_after_window"
    assert row["post_timing_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"


def test_summary_excludes_watch_only_rows_from_source_shadowed_quality_focus(tmp_path: Path) -> None:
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
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
                alignment_reason="source_repair_required",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-14",
                primary_bucket=19,
                candidate_next_bucket=None,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={"status": "cancelled", "reasons": ["source_repair_required"]},
                strategy_core_blockers=["strategy_core_not_ready"],
            )
        ],
        decision_rows=[
            decision_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-14",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["current_source_trust"] == "source_repair_required"
    assert row["paper_timing_label"] == "watch_only"
    assert row["telegram_fragile_weather_context"] is True
    assert row["telegram_model_quality_only_upstream"] is True
    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["SBGR"]
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "SBGR",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "source_runtime_repair_after_window",
        }
    ]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "source_runtime_repair_after_window": 1
    }
    assert summary["paper_money_lane_source_shadowed_quality_focus_rows"] == 0
    assert summary["paper_money_lane_source_shadowed_quality_focus_icaos"] == []
    assert summary["by_money_lane_source_shadowed_quality_focus_class"] == {}
    assert summary["paper_money_lane_source_shadowed_quality_focus_details"] == []


def test_summary_excludes_late_hold_and_watch_only_rows_from_source_shadowed_quality_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="HKO",
                city="Hong Kong",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                strategy_price=0.91,
                weather_brain_gate="weather_brain_runner_supported",
                brain_verdict="brain_bucket_hold_market_catchup",
                alignment_reason="strategy bucket is only a weather-brain runner-up",
            ),
            alignment_row(
                icao="KORD",
                city="Chicago",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=71,
                strategy_price=0.385,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_uncertain",
                alignment_reason="source_repair_required",
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="HKO",
                local_date="2026-06-14",
                primary_bucket=21,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={"status": "not_active", "reasons": ["source_repair_required"]},
                strategy_core_blockers=["strategy_not_money_lane"],
                market_comparison={
                    "candidate_market_yes_price": 0.0125,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_bucket_hold_watch",
                },
            ),
            preflip_row(
                icao="KORD",
                local_date="2026-06-14",
                primary_bucket=70,
                candidate_next_bucket=71,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={"status": "cancelled", "reasons": ["source_repair_required"]},
                strategy_core_blockers=["core_probability_too_low"],
                market_comparison={
                    "candidate_market_yes_price": 0.385,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_core_confidence": "core_confidence_low",
                },
            ),
        ],
        decision_rows=[
            decision_row(
                icao="HKO",
                city="Hong Kong",
                local_date="2026-06-14",
                brain_verdict="brain_bucket_hold_market_catchup",
                source_trust="source_repair_required",
            ),
            decision_row(
                icao="KORD",
                city="Chicago",
                local_date="2026-06-14",
                brain_verdict="brain_uncertain",
                source_trust="source_repair_required",
            ),
        ],
        telegram_blocker_rows=[
            {
                "icao": "KORD",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    summary = payload["summary"]
    assert summary["paper_money_lane_source_shadowed_quality_focus_rows"] == 0
    assert summary["paper_money_lane_source_shadowed_quality_focus_icaos"] == []
    assert summary["paper_money_lane_source_shadowed_quality_focus_details"] == []


def test_summary_excludes_medium_trust_rows_from_source_shadowed_quality_focus_when_only_raw_blocker_survives(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KORD",
                city="Chicago",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=71,
                strategy_price=0.625,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                alignment_reason="bucket is runner-up but brain is uncertain/context-only",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KORD",
                local_date="2026-06-14",
                primary_bucket=70,
                candidate_next_bucket=71,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={"status": "cancelled", "reasons": ["bucket_hold_too_early_before_peak"]},
                strategy_core_blockers=["candidate_core_not_ready", "core_probability_too_low"],
                market_comparison={
                    "candidate_market_no_price": 0.625,
                    "candidate_market_yes_price": 0.375,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_verdict": "core_context_only",
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="KORD",
                city="Chicago",
                local_date="2026-06-14",
                brain_verdict="brain_uncertain",
                source_trust="medium_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "KORD",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["current_source_trust"] == "medium_weather_trust"
    assert "source_repair_required" in row["telegram_blockers"]
    assert summary["paper_money_lane_source_shadowed_quality_focus_rows"] == 0
    assert summary["paper_money_lane_source_shadowed_quality_focus_icaos"] == []
    assert summary["paper_money_lane_source_shadowed_quality_focus_details"] == []


def test_summary_excludes_historical_repair_snapshot_cleared_rows_from_current_live_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                alignment_reason="source_repair_required",
                gap_priority="P1",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-14",
                primary_bucket=78,
                candidate_next_bucket=79,
                strategy_alignment_bucket=72,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                model_quality_only=True,
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
            )
        ],
        decision_rows=[
            decision_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-14",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["current_decision_repair_cleared"] is True
    assert row["historical_repair_snapshot_cleared"] is True
    assert row["effective_alignment_reason"] == "historical_repair_snapshot_cleared_by_current_decision"
    assert summary["historical_repair_snapshot_cleared_rows"] == 1
    assert summary["paper_money_lane_current_repair_focus_rows"] == 0
    assert summary["paper_money_lane_current_repair_focus_icaos"] == []
    assert summary["paper_money_lane_current_live_repair_focus_rows"] == 0
    assert summary["paper_money_lane_current_live_repair_focus_icaos"] == []


def test_summary_excludes_historical_preflip_not_selected_rows_from_post_window_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLGA",
                city="New York",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.012,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                alignment_reason="source_repair_required",
                strategy_blockers=["source_repair_required"],
                gap_priority="P2",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLGA",
                local_date="2026-06-14",
                primary_bucket=88,
                candidate_next_bucket=89,
                strategy_alignment_bucket=68,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="pre_flip_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                model_quality_only=False,
                signal_state={"status": "weakened", "reasons": ["water_cloud_brake", "market_price_already_high"]},
                strategy_core_gate="strategy_entry_window_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.66,
                    "candidate_market_no_price": 0.34,
                    "candidate_core_probability": 0.27552,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_verdict": "market_richer_than_core",
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="KLGA",
                city="New York",
                local_date="2026-06-14",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "KLGA",
                "local_date": "2026-06-14",
                "strategy": "printed_bucket_market_lag_v2",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["historical_repair_snapshot_cleared"] is True
    assert row["effective_alignment_reason"] == "historical_repair_snapshot_cleared_by_current_decision"
    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["KLGA"]
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "KLGA",
            "local_date": "2026-06-14",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
            "paper_timing_label": "entry_window",
            "post_window_repair_class": "strict_review_gate_block",
        }
    ]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "strict_review_gate_block": 1
    }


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
