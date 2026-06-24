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


def test_simulator_preserves_nocturnal_daymax_replay_after_window_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="ZGSZ",
                city="Shenzhen",
                local_date="2026-06-16",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=29,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="ZGSZ",
                local_date="2026-06-16",
                primary_bucket=28,
                candidate_next_bucket=29,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
            )
        ],
        decision_rows=[
            decision_row(
                icao="ZGSZ",
                city="Shenzhen",
                local_date="2026-06-16",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "ZGSZ",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "replay daytime heating versus overnight daymax",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "ZGSZ",
                "current_flow_block_type": "regime_replay_with_timing_context",
                "resolution_class": "nocturnal_daymax_replay_required",
                "recommended_action": "replay daytime heating versus overnight daymax",
            }
        ],
        city_timing_rows=[
            {
                "icao": "ZGSZ",
                "local_time": "2026-06-16T08:00:00+08:00",
                "timing_status": "preheat_wait",
                "recommended_action": "wait for local entry window",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["post_timing_primary_blocker_class"] == "nocturnal_daymax_replay_after_window"
    assert row["post_timing_primary_next_action"] == "replay daytime heating versus overnight daymax"


def test_simulator_preserves_closeout_replay_after_window_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                local_date="2026-06-16",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=24,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_late_hold:cancelled",
                diagnostic_blocker_reason_group="after_fact_market_already_moved",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                local_date="2026-06-16",
                primary_bucket=24,
                candidate_next_bucket=24,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
            )
        ],
        decision_rows=[
            decision_row(
                icao="LTFM",
                city="Istanbul",
                local_date="2026-06-16",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "LTFM",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "replay post-peak forecast against official observed bucket",
                "blockers": [
                    {"blocker": "market_already_moved"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "LTFM",
                "current_flow_block_type": "closeout_replay",
                "resolution_class": "post_peak_closeout_replay_required",
                "recommended_action": "replay post-peak forecast against official observed bucket",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["post_timing_primary_blocker_class"] == "post_peak_closeout_replay_after_window"
    assert row["post_timing_primary_next_action"] == "replay post-peak forecast against official observed bucket"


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


def test_source_clearance_removes_stale_source_repair_display_without_supporting_row(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-24",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=85,
                strategy_price=0.42,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_uncertain",
                alignment_reason="source_repair_required",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-24",
                primary_bucket=85,
                candidate_next_bucket=85,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["source_repair_required"]},
                strategy_core_blockers=["strategy_core_not_ready"],
            )
        ],
        decision_rows=[
            decision_row(
                icao="KBKF",
                local_date="2026-06-24",
                brain_verdict="brain_uncertain",
                source_trust="source_repair_required",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "KBKF",
                "local_date": "2026-06-24",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "strategy_core_not_ready"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "KBKF",
                "resolution_class": "nocturnal_daymax_replay_required",
                "runtime_repair_next_action": "keep collecting clean samples until required threshold",
                "source_hard_repair_required": True,
            }
        ],
        source_clearance_rows=[
            {
                "icao": "KBKF",
                "repair_lane": "advisory_conflict_validation",
                "repair_status": "cleared_persisted",
                "clearance_verdict": "clear_to_watch",
                "next_action": "move from repair queue to normal watch/shadow review",
            }
        ],
    )

    row = payload["rows"][0]

    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["current_source_trust"] == "source_repair_cleared_to_watch"
    assert row["source_runtime_resolution_class"] == "clear_to_watch"
    assert row["source_hard_repair_required"] is False
    assert row["source_runtime_repair_next_action"] == "move from repair queue to normal watch/shadow review"
    assert row["source_runtime_clearance_verdict"] == "clear_to_watch"
    assert row["source_runtime_repair_status"] == "cleared_persisted"
    assert row["telegram_blockers"] == ["not_active_pre_flip_shape", "strategy_core_not_ready"]
    assert payload["summary"]["paper_supported_rows"] == 0


def test_summary_prefers_quote_gap_over_shadow_source_repair_without_runtime_evidence(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-16",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                alignment_reason="bucket is runner-up but brain is uncertain/context-only",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-16",
                primary_bucket=78,
                candidate_next_bucket=79,
                strategy_alignment_bucket=72,
                candidate_bucket_link_status="strategy_above_candidate",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                model_quality_only=True,
                signal_state={"status": "cancelled", "reasons": ["source_repair_required"]},
                strategy_core_blockers=["strategy_core_not_ready", "core_probability_too_low"],
                market_comparison={
                    "market_compare_status": "market_not_pricing_candidate_yet",
                    "candidate_market_yes_price": 0.28,
                    "candidate_market_no_price": 0.72,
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
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-16",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "KLAX",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "repair price/quote context first; do not promote until the selected strategy bucket is quoted",
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["post_timing_primary_blocker_class"] == "strategy_above_candidate_quote_missing_after_window"
    assert row["post_timing_primary_next_action"] == (
        "wait for a fresh entry window, then restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review"
    )
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "KLAX",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_too_early_preheat:cancelled",
            "paper_timing_label": "too_early_preheat",
            "post_window_repair_class": "strategy_above_candidate_quote_missing_after_window",
        }
    ]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "strategy_above_candidate_quote_missing_after_window": 1
    }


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
