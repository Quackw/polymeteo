from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim
from scripts.weather_brain_paper_trade_summary import summarize as summarize_paper_rows

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
    decision_row,
    preflip_row,
    truth_row,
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
    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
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
    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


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
            "current_repair_focus_class": (
                "core_market_probability_surface_core_probability_fragile_current"
            ),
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


def test_core_market_not_confirming_strategy_can_enter_soft_paper_for_early_no(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.03,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.03,
                    "candidate_core_probability": 0.21,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="accelerating",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["base_paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_soft_reason"] == "core_market_not_confirming_strategy_paper_soft"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["diagnostic_blocker_class"] == "passed"
    assert payload["summary"]["paper_soft_supported_rows"] == 1


def test_cheap_early_no_can_enter_soft_paper_without_core_market_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.03,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["too_early_preheat"]},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_market_yes_price": 0.02,
                    "candidate_core_probability": 0.14,
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="building",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_soft_reason"] == "cheap_early_no_paper_soft_bridge"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert payload["summary"]["paper_soft_supported_rows"] == 1


def test_missing_strategy_price_can_use_preflip_market_no_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.03,
                    "candidate_market_no_price": 0.97,
                    "candidate_core_probability": 0.21,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="accelerating",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.97
    assert row["entry_price_defaulted"] is False
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"


def test_missing_strategy_price_can_derive_no_price_from_preflip_yes_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.03,
                    "candidate_core_probability": 0.21,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="accelerating",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.97
    assert row["entry_price_defaulted"] is False
    assert row["entry_price_source"] == "preflip_market_no_from_yes_complement"
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"


def test_city_preflip_context_sets_timing_without_using_mismatched_bucket_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="ZHHH",
                city="Wuhan",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=30,
                strategy_price=None,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="ZHHH",
                local_date="2026-06-09",
                primary_bucket=28,
                candidate_next_bucket=28,
                entry_timing_state="late_hold",
                market_comparison={
                    "candidate_market_yes_price": 0.12,
                    "candidate_market_no_price": 0.88,
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["paper_timing_label"] == "late_hold"
    assert row["entry_price_raw"] is None
    assert row["entry_price_defaulted"] is True
    assert row["entry_price_source"] == "default_entry_price"


def test_city_preflip_cancelled_no_candidate_bucket_blocks_supported_gate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="FACT",
                city="Cape Town",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=18,
                strategy_price=None,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="FACT",
                local_date="2026-06-09",
                primary_bucket=18,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "cancelled"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_too_early_preheat:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment"
    assert row["preflip_bucket_used_for_link"] == 18
    assert row["preflip_bucket_used_source"] == "primary_fallback"
    assert row["preflip_bucket_link_status"] == "primary_fallback_aligned"
    assert row["entry_price_raw"] is None
    assert row["entry_price_source"] == "default_entry_price"


def test_candidate_bucket_market_context_can_supply_price_for_aligned_strategy_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-13",
                primary_bucket=21,
                candidate_next_bucket=22,
                strategy_alignment_bucket=22,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_late_context", "core_not_bucket_hold_ready:core_blocked_late"]},
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "candidate_core_probability": None,
                },
                candidate_bucket_market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.415,
                    "candidate_market_no_price": 0.585,
                    "candidate_core_probability": 0.195256,
                    "candidate_market_verdict": "core_context_only",
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.415,
                    "candidate_market_no_price": 0.585,
                    "candidate_core_probability": 0.195256,
                    "candidate_market_verdict": "core_context_only",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_bucket_link_status"] == "candidate_aligned"
    assert row["entry_price_raw"] == 0.585
    assert row["entry_price_defaulted"] is False
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_soft_reason"] == "watch_only_uncertain_gate:runner_visible_but_brain_uncertain"


def test_primary_fallback_mismatch_with_strategy_price_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLGA",
                city="New York",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.012,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLGA",
                local_date="2026-06-13",
                primary_bucket=69,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "candidate_core_probability": None,
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.012
    assert row["entry_price_source"] == "strategy_price"
    assert row["preflip_bucket_link_status"] == "primary_fallback_mismatch"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"


def test_extreme_no_price_blocks_late_context_soft_no_as_after_fact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=20,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-13",
                primary_bucket=19,
                candidate_next_bucket=20,
                strategy_alignment_bucket=20,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_late_context", "core_not_bucket_hold_ready:core_blocked_late"]},
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215653,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215653,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.9995
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_blocked_after_fact_market_moved"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_after_fact_market_moved"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"


def test_late_hold_runner_visible_no_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="OEJN",
                city="Jeddah",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=38,
                strategy_price=0.03,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="OEJN",
                city="Jeddah",
                local_date="2026-06-13",
                primary_bucket=36,
                candidate_next_bucket=38,
                strategy_alignment_bucket=38,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.28,
                    "candidate_market_no_price": 0.72,
                    "candidate_core_probability": 0.081431,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="OEJN",
                city="Jeddah",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_timing_label"] == "late_hold"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_late_hold:cancelled"


def test_late_hold_primary_visible_no_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="RJTT",
                city="Tokyo",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                strategy_price=0.01,
                weather_brain_gate="primary_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="RJTT",
                city="Tokyo",
                local_date="2026-06-13",
                primary_bucket=27,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_aligned",
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                market_comparison={
                    "candidate_market_yes_price": 0.998,
                    "candidate_market_no_price": 0.002,
                    "candidate_core_probability": 0.496988,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="RJTT",
                city="Tokyo",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_timing_label"] == "late_hold"
    assert row["paper_permission"] == "paper_blocked_after_fact_market_moved"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_after_fact_market_moved"


def test_lesson_only_strategy_decision_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=90,
                strategy_price=None,
                weather_brain_gate="profile_supports_upper_no_caution",
                brain_verdict="brain_late_context",
                strategy_decision="lesson_only",
                strategy_reason="local timing/heating path is late or spent; keep closeout evidence only",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-13",
                primary_bucket=81,
                candidate_next_bucket=90,
                strategy_alignment_bucket=90,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_late_context", "core_not_bucket_hold_ready:core_blocked_late"]},
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.505,
                    "candidate_market_no_price": 0.495,
                    "candidate_core_probability": 0.000019,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.505,
                    "candidate_market_no_price": 0.495,
                    "candidate_core_probability": 0.000019,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_too_early_preheat:cancelled"


def test_cancelled_no_strategy_and_core_market_reason_group_is_explicit(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LLBG",
                city="Tel Aviv",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=32,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LLBG",
                local_date="2026-06-09",
                primary_bucket=30,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={
                    "status": "cancelled",
                    "reasons": ["no_strategy_bucket_alignment", "core_market_not_confirming_strategy"],
                },
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_late_hold:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment_and_core_market_not_confirming"
    assert row["preflip_bucket_used_source"] == "primary_fallback"
    assert row["preflip_bucket_link_status"] == "primary_fallback_mismatch"


def test_entry_window_bucket_mismatch_is_bucket_alignment_not_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-09",
                primary_bucket=76,
                candidate_next_bucket=77,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                alert_status="observe_only",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
                market_comparison={
                    "candidate_market_yes_price": 0.0065,
                    "candidate_market_no_price": 0.9935,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_defaulted"] is True
    assert row["entry_price_source"] == "default_entry_price"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_class"] == "bucket_alignment"
    assert row["diagnostic_blocker_subclass"] == "bucket_alignment:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment"
    assert row["preflip_bucket_used_for_link"] == 77
    assert row["preflip_bucket_used_source"] == "runner_next"
    assert row["preflip_bucket_link_status"] == "strategy_above_candidate"


def test_directional_strategy_bucket_preserves_paper_diagnostic_without_strict_promotion(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KORD",
                city="Chicago",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=86,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KORD",
                local_date="2026-06-09",
                primary_bucket=81,
                candidate_next_bucket=86,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=86,
                alert_status="pre_flip_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["entry_window_strategy:pre_peak_stall_upper_NO"]},
                market_comparison={
                    "candidate_market_yes_price": 0.24,
                    "candidate_market_no_price": 0.76,
                    "candidate_core_probability": 0.24,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_bucket_used_for_link"] == 86
    assert row["preflip_bucket_used_source"] == "directional_strategy_bucket"
    assert row["preflip_bucket_link_status"] == "candidate_aligned"
    assert row["entry_price_raw"] == 0.76
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_aligned_strategy_bucket_keeps_linked_candidate_probability_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=24,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-14",
                primary_bucket=23,
                candidate_next_bucket=24,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=24,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                signal_state={"status": "cancelled", "reasons": ["strategy_core_not_ready"]},
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215686,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_verdict": "core_context_only",
                },
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215686,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_verdict": "core_context_only",
                },
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "primary_market_yes_price": 0.0025,
                },
                model_quality_only=False,
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                "model_quality_only": False,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_bucket_link_status"] == "candidate_aligned"
    assert row["preflip_candidate_core_probability"] == 0.215686
    assert row["preflip_candidate_probability_method"] == "herbie_probability_surface"
    assert row["preflip_candidate_core_confidence"] == "core_blocked_late"
    assert row["preflip_candidate_market_verdict"] == "core_context_only"
    assert row["preflip_candidate_market_yes_price"] == 0.0005
    assert row["preflip_candidate_market_no_price"] == 0.9995
    assert row["telegram_fragile_weather_context"] is True


def test_weather_brain_block_without_trade_price_is_brain_not_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LFPG",
                city="Paris",
                local_date="2026-06-09",
                strategy="thermal_missing_identity",
                side="WAIT",
                strategy_bucket=None,
                strategy_price=None,
                weather_brain_gate="blocked_by_city_profile_upper_chase_caution",
                brain_verdict="brain_profile_caution",
            )
        ],
        truth_rows=[],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["entry_price_defaulted"] is True
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["diagnostic_blocker_subclass"] == "brain_gate:blocked_by_city_profile_upper_chase_caution"
    assert row["diagnostic_blocker_reason_group"] == "brain_gate:blocked_by_city_profile_upper_chase_caution"


def test_strategy_alignment_market_snapshot_drives_core_probability_watch_focus(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=82,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-15",
                primary_bucket=72,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_mismatch",
                strategy_alignment_bucket=82,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_uncertain"]},
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "candidate_core_probability": None,
                    "candidate_market_verdict": None,
                    "candidate_probability_method": None,
                },
                strategy_alignment_market_comparison={
                    "candidate_core_bucket_posture": "broad_or_uncertain",
                    "candidate_core_confidence": "core_watch_only",
                    "candidate_core_probability": 0.000348,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.365,
                    "candidate_market_no_price": 0.635,
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="weather_warns_against_bucket_chase",
                heating_path="building",
            )
        ],
        decision_rows=[
            decision_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-15",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        source_drilldown_rows=[
            {
                "icao": "KATL",
                "current_flow_block_type": "bootstrap_or_watch",
                "resolution_class": "source_preference_review_ready",
                "runtime_repair_next_action": "keep conditional until source truth sample grows",
            }
        ],
        city_timing_rows=[
            {
                "icao": "KATL",
                "local_time": "2026-06-15T06:30:00-04:00",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KATL",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep conditional until source truth sample grows",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_candidate_core_probability"] == 0.000348
    assert row["preflip_candidate_probability_method"] == "herbie_probability_surface"
    assert row["preflip_candidate_market_verdict"] == "core_probability_too_low"
    assert row["preflip_candidate_market_yes_price"] == 0.365
    assert row["preflip_candidate_market_no_price"] == 0.635
    assert row["post_timing_primary_blocker_class"] == "core_probability_fragile_review_after_window"
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "fragile_weather_context",
        "missing_candidate_bucket",
        "core_probability_too_low",
    ]


def test_strategy_above_candidate_uses_candidate_market_signal_when_alignment_quote_is_empty(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=16,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-15",
                primary_bucket=13,
                candidate_next_bucket=14,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=16,
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
                candidate_bucket_market_comparison={
                    "candidate_core_bucket_posture": "broad_or_uncertain",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_core_probability": 0.208917,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.43,
                    "candidate_market_no_price": 0.57,
                    "market_compare_status": "market_watching_candidate",
                },
                strategy_alignment_market_comparison={
                    "candidate_core_bucket_posture": None,
                    "candidate_core_confidence": None,
                    "candidate_core_probability": None,
                    "candidate_probability_method": None,
                    "candidate_market_verdict": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-15",
                brain_verdict="brain_uncertain",
                source_trust="medium_weather_trust",
            )
        ],
        source_drilldown_rows=[
            {
                "icao": "SAEZ",
                "current_flow_block_type": "bootstrap_or_watch",
                "resolution_class": "source_preference_review_ready",
                "runtime_repair_next_action": "keep conditional until source truth sample grows",
            }
        ],
        city_timing_rows=[
            {
                "icao": "SAEZ",
                "local_time": "2026-06-15T12:30:00-03:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "repair upstream strategy/core confirmation before Telegram",
                "blockers": [
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_candidate_core_probability"] == 0.208917
    assert row["preflip_candidate_probability_method"] == "herbie_probability_surface"
    assert row["preflip_candidate_market_verdict"] == "core_probability_too_low"
    assert row["preflip_candidate_market_yes_price"] == 0.43
    assert row["preflip_candidate_market_no_price"] == 0.57
    assert row["telegram_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
    ]


def test_strategy_without_bucket_is_brain_not_price_even_in_entry_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-09",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=None,
                strategy_price=None,
                weather_brain_gate="strategy_without_bucket",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-09",
                primary_bucket=88,
                candidate_next_bucket=89,
                entry_timing_state="entry_window",
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
                market_comparison={
                    "candidate_market_yes_price": 0.225,
                    "candidate_market_no_price": 0.775,
                    "candidate_core_probability": 0.243735,
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_defaulted"] is True
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["diagnostic_blocker_class"] == "bucket_alignment"
    assert row["diagnostic_blocker_subclass"] == "strategy_without_bucket"
    assert row["diagnostic_blocker_reason_group"] == "strategy_without_bucket"
    assert payload["summary"]["paper_rows_missing_strategy_bucket"] == 1
    assert payload["summary"]["paper_blocked_strategy_without_bucket_rows"] == 1
    assert payload["summary"]["paper_actionable_blocked_rows"] == 0
    assert payload["summary"]["by_actionable_blocker_class"] == {}


def test_summary_separates_strategy_without_bucket_from_actionable_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-09",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=None,
                strategy_price=None,
                weather_brain_gate="strategy_without_bucket",
                brain_verdict="brain_uncertain",
            ),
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
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-09",
                primary_bucket=88,
                candidate_next_bucket=89,
                entry_timing_state="entry_window",
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
                market_comparison={
                    "candidate_market_yes_price": 0.225,
                    "candidate_market_no_price": 0.775,
                    "candidate_core_probability": 0.243735,
                },
            ),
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
            ),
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

    summary = payload["summary"]
    assert summary["rows"] == 2
    assert summary["paper_rows_with_strategy_bucket"] == 1
    assert summary["paper_rows_missing_strategy_bucket"] == 1
    assert summary["paper_blocked_rows"] == 2
    assert summary["paper_blocked_strategy_without_bucket_rows"] == 1
    assert summary["paper_actionable_blocked_rows"] == 1
    assert summary["by_actionable_blocker_class"] == {"timing": 1}


def test_summary_separates_money_lane_actionable_blockers_from_research_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-04",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.25,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_late_context",
            ),
            alignment_row(
                icao="KAUS",
                city="Austin",
                local_date="2026-06-04",
                strategy="post_peak_upper_NO",
                side="NO",
                strategy_bucket=86,
                strategy_price=0.10,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_bucket_vision_repair",
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                local_date="2026-06-04",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["late_context"]},
            ),
            preflip_row(
                icao="KAUS",
                local_date="2026-06-04",
                primary_bucket=77,
                candidate_next_bucket=78,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["weather_not_supportive:insufficient_weather_variables"]},
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["money_lane_strategies"] == ["confirmed_bucket_lag", "pre_peak_stall_upper_NO"]
    assert summary["paper_actionable_blocked_rows"] == 2
    assert summary["paper_money_lane_rows"] == 1
    assert summary["paper_money_lane_blocked_rows"] == 1
    assert summary["paper_money_lane_actionable_blocked_rows"] == 1
    assert summary["paper_research_rows"] == 1
    assert summary["paper_research_actionable_blocked_rows"] == 1


def test_summary_explains_when_alignment_has_no_money_lane_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-04",
                strategy="post_peak_upper_NO",
                side="NO",
                strategy_bucket=88,
                strategy_price=0.16,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_bucket_vision_repair",
            ),
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-04",
                primary_bucket=82,
                candidate_next_bucket=83,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["weather_not_supportive:fragile_weather_context"]},
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["rows"] == 1
    assert summary["paper_money_lane_rows"] == 0
    assert summary["paper_money_lane_blocked_rows"] == 0
    assert summary["paper_money_lane_actionable_blocked_rows"] == 0
    assert summary["paper_money_lane_zero_reason"] == "no_money_lane_strategy_rows_in_alignment_output"
    assert summary["by_strategy_all_rows"] == {"post_peak_upper_NO": 1}
    assert summary["by_money_lane_strategy"] == {}

    markdown = sim.render_markdown(payload)
    assert "Money-lane zero reason: `no_money_lane_strategy_rows_in_alignment_output`" in markdown
    assert "All strategy rows: `{'post_peak_upper_NO': 1}`" in markdown
    assert "Money-lane strategy rows: `{}`" in markdown
