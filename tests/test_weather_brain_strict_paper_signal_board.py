from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_strict_paper_signal_board as board

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import (
    build,
    paper_row,
    preflip_row,
    write_json,
)


def test_wellington_like_strict_paper_row_becomes_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row()])

    summary = payload["summary"]
    row = payload["rows"][0]
    assert payload["strict_paper_signal_candidates"] == summary["strict_paper_signal_candidates"] == 1
    assert payload["candidate_icaos"] == summary["candidate_icaos"] == ["NZWN"]
    assert payload["next_action"] == summary["next_action"]
    assert payload["generated_at"] == payload["generated_at_utc"]
    assert summary["strict_paper_signal_candidates"] == 1
    assert summary["telegram_auto_send_allowed_by_this_board"] is False
    assert row["strict_paper_signal_candidate"] is True
    assert row["telegram_policy"] == "operator_watch_only"
    assert row["blockers"] == []
    assert row["diagnostic_blocker_subclass"] == "passed"
    assert summary["by_diagnostic_blocker_class"] == {"passed": 1}
    assert summary["by_paper_permission"] == {"paper_sim_weather_supported": 1}
    assert summary["passed_rows"] == 1
    assert summary["passed_non_strict_rows"] == 0
    assert summary["by_diagnostic_blocker_subclass"] == {"passed": 1}
    assert summary["by_diagnostic_blocker_reason_group"] == {"passed": 1}


def test_soft_rows_do_not_become_strict_paper_tg_candidates(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(paper_permission="paper_sim_weather_supported_soft")])

    row = payload["rows"][0]
    assert payload["strict_paper_signal_candidates"] == payload["summary"]["strict_paper_signal_candidates"] == 0
    assert payload["candidate_icaos"] == payload["summary"]["candidate_icaos"] == []
    assert payload["next_action"] == payload["summary"]["next_action"]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert "not_strict_paper" in row["blockers"]
    assert payload["summary"]["passed_rows"] == 1
    assert payload["summary"]["passed_non_strict_rows"] == 1
    assert payload["summary"]["passed_non_strict_by_permission"] == {"paper_sim_weather_supported_soft": 1}
    assert payload["summary"]["passed_non_strict_by_blocker"] == {"not_strict_paper": 1}
    assert payload["summary"]["top_city_reason_groups"] == [
        {"key_1": "NZWN", "key_2": "passed", "rows": 1}
    ]
    assert row["strict_review_backlog_class"] == "soft_research_only"
    assert row["strict_review_backlog_candidate"] is False
    assert row["promotion_target"] == "none"
    assert payload["summary"]["strict_review_backlog_rows"] == 0
    assert payload["summary"]["promotion_target"] == "strict_review_only"


def test_paper_rehearsal_bucket_mismatch_is_non_actionable_flow_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                strategy_decision="paper_rehearsal",
                strategy_decision_reason="paper rehearsal path only",
                strategy_score=64,
                strategy_blockers=["strict_signal_wait"],
                side="NO",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                diagnostic_blocker_class="core_market",
                diagnostic_blocker_subclass="core_market_not_confirming_strategy",
                diagnostic_blocker_reason_group="no_strategy_bucket_alignment_and_core_market_not_confirming",
                paper_timing_label="entry_window",
                city_timing_status="entry_window",
                city_timing_tg_allowed=True,
                entry_price_raw=None,
                entry_price_defaulted=True,
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=18,
                primary_bucket=17,
                strategy_alignment_bucket=16,
                entry_timing_state="entry_window",
                market_comparison={
                    "candidate_core_probability": 0.25,
                    "candidate_market_verdict": "market_richer_than_core",
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_decision"] == "paper_rehearsal"
    assert row["strategy_decision_reason"] == "paper rehearsal path only"
    assert row["effective_flow_blocker_class"] == "non_actionable_paper_rehearsal_bucket_mismatch"
    assert row["underlying_repair_class"] == "paper_rehearsal_bucket_alignment_shadow"
    assert payload["summary"]["by_effective_flow_blocker_class"] == {
        "non_actionable_paper_rehearsal_bucket_mismatch": 1
    }
    assert "active_effective_flow:bucket_alignment" not in payload["summary"]["by_strict_flow_repair_class"]
    assert "price_context:candidate_bucket_mismatch_current" not in payload["summary"]["by_strict_flow_repair_class"]


def test_soft_money_lane_no_is_strict_review_backlog_only_not_tg(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                entry_price=0.04,
                entry_price_raw=0.04,
            )
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["strict_review_backlog_class"] == "soft_money_lane_evidence_wait_10_25_40"
    assert row["strict_review_backlog_candidate"] is True
    assert row["promotion_target"] == "strict_review_only"
    assert "never direct TG/live" in row["promotion_next_action"]
    assert payload["summary"]["strict_review_backlog_rows"] == 1
    assert payload["summary"]["strict_review_backlog_closed_rows"] == 0
    assert payload["summary"]["strict_review_backlog_pending_rows"] == 1
    assert payload["summary"]["strict_review_backlog_win_rate"] is None
    assert payload["summary"]["strict_review_backlog_pnl_usd"] == 0
    assert payload["summary"]["strict_review_backlog_icaos"] == ["NZWN"]
    assert payload["summary"]["strict_review_backlog_by_permission"] == {"paper_sim_weather_supported_soft": 1}


def test_trial_non_money_strategy_stays_research_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_trial_weather_supported",
                strategy="yes_ladder_hot",
                side="YES",
                entry_price=0.02,
                entry_price_raw=0.02,
            )
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_review_backlog_class"] == "trial_research_strategy_not_money_lane"
    assert row["strict_review_backlog_candidate"] is False
    assert row["promotion_target"] == "none"
    assert payload["summary"]["strict_review_backlog_rows"] == 0


def test_repair_class_helpers_preserve_timing_and_brain_shadow_splits() -> None:
    timing_row = {
        "strict_paper_signal_candidate": False,
        "local_date": "2026-06-09",
        "city_timing_local_date": "2026-06-09",
        "city_timing_tg_allowed": False,
        "city_timing_status": "post_close_block",
        "diagnostic_blocker_class": "brain",
        "price_context_diagnostic_class": "candidate_bucket_mismatch",
    }

    assert board.effective_flow_blocker_class(timing_row) == "timing"
    row = {**timing_row, "effective_flow_blocker_class": "timing"}
    assert board.price_context_repair_class(row) == "candidate_bucket_mismatch_late_or_historical"
    assert board.underlying_repair_class(row) == "brain_shadow_historical_or_timing"

    current_brain = {"diagnostic_blocker_class": "brain", "effective_flow_blocker_class": "brain"}
    assert board.underlying_repair_class(current_brain) == "brain_active_current_confirmation"


def test_non_money_lane_brain_row_is_not_active_strict_flow_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                paper_permission="paper_blocked_by_weather_brain",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=20,
                paper_timing_label="entry_window",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                city_timing_status="entry_window",
                city_timing_tg_allowed=True,
                brain_verdict="brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
                paper_soft_reason=None,
            )
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["effective_flow_blocker_class"] == "non_actionable_research_strategy"
    assert summary["by_effective_flow_blocker_class"] == {"non_actionable_research_strategy": 1}
    assert "active_effective_flow:brain" not in summary["by_strict_flow_repair_class"]
    assert "underlying_diagnostic:brain_active_current_confirmation" not in summary["by_strict_flow_repair_class"]


def test_strict_board_joins_telegram_fragile_weather_context_for_sbgr(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_timing_label="too_early_preheat",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="late_context_core_blocked",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_late_context",
                current_brain_verdict="brain_late_context",
                current_source_trust="late_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-08",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-08",
                candidate_next_bucket=22,
                market_comparison={
                    "candidate_core_probability": 0.195256,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_yes_price": 0.435,
                    "candidate_market_no_price": 0.565,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["telegram_row_state"] == "observe_blocked"
    assert row["telegram_primary_next_action"] == "keep fragile heating/weather rows in review until truth/evidence confirms them"
    assert row["telegram_blockers"] == ["fallback_probability_surface", "not_in_entry_window", "fragile_weather_context"]
    assert row["telegram_fragile_weather_context"] is True
    assert row["preflip_model_quality_only"] is None
    assert row["telegram_preflip_model_quality_only"] is None
    assert row["telegram_model_quality_only"] is None
    assert row["preflip_candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert row["preflip_candidate_core_confidence"] == "core_blocked_late"


def test_strict_board_merges_go_no_go_focus_fields_for_sbgr_source_preference_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                paper_timing_label="too_early_preheat",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="late_context_core_blocked",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_late_context",
                current_brain_verdict="brain_late_context",
                current_source_trust="late_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-08",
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
        source_reliability_rows=[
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
    assert row["control_primary_next_action"] == (
        "wait for local entry window before treating probability/weather repairs as current blockers"
    )
    assert row["post_timing_primary_blocker_class"] == "source_preference_review_ready_after_window"
    assert row["post_timing_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert "source_preference_review_ready" in row["post_timing_secondary_blockers"]
    assert "fragile_weather_context" in row["post_timing_secondary_blockers"]


def test_strict_board_inherits_single_same_day_city_blocker_when_candidate_missing_and_strategy_mismatched(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=19,
                paper_timing_label="watch_only",
                weather_brain_gate="strategy_without_bucket",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "printed_bucket_market_lag_v2",
                "row_state": "observe_blocked",
                "primary_next_action": "operator_review_source_preference_keep_tg_suppressed",
                "blockers": [
                    {"blocker": "source_preference_review_ready"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-15",
                primary_bucket=19,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                alert_status="observe_only",
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled", "reasons": ["no_next_threshold_runner"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["telegram_row_state"] == "observe_blocked"
    assert row["telegram_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["telegram_blockers"] == [
        "source_preference_review_ready",
        "not_active_pre_flip_shape",
        "signal_state_not_active",
        "not_in_entry_window",
        "strategy_core_not_ready",
        "fragile_weather_context",
    ]


def test_strict_board_matches_telegram_rows_by_icao_date_and_strategy(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="OPKC",
                city="Karachi",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=36,
                paper_permission="paper_blocked_by_signal_state",
            ),
            paper_row(
                icao="OPKC",
                city="Karachi",
                local_date="2026-06-14",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=37,
                paper_permission="paper_blocked_by_signal_state",
            ),
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "review_only_low_core_bridge"},
                ],
            }
        ],
    )

    rows = {(row["icao"], row["strategy"]): row for row in payload["rows"]}
    matched = rows[("OPKC", "pre_peak_stall_upper_NO")]
    unmatched = rows[("OPKC", "printed_bucket_market_lag_v2")]

    assert matched["telegram_primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )
    assert matched["telegram_blockers"] == [
        "fallback_probability_surface",
        "review_only_low_core_bridge",
    ]
    assert unmatched["telegram_primary_next_action"] is None
    assert unmatched["telegram_blockers"] == []


def test_strict_board_suppresses_model_quality_only_when_price_context_overrides_it(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLGA",
                city="NYC / LaGuardia",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                entry_price=0.012,
                entry_price_raw=0.012,
                entry_price_defaulted=False,
                entry_price_source="strategy_price",
                paper_permission="paper_blocked_by_signal_state",
                paper_timing_label="too_early_preheat",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="no_strategy_bucket_alignment_and_core_market_not_confirming",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "KLGA",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="KLGA",
                local_date="2026-06-14",
                candidate_next_bucket=87,
                primary_bucket=86,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_yes_price": 0.265,
                    "candidate_market_no_price": 0.735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLGA",
                "local_time": "2026-06-14T07:50:00-04:00",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["price_context_repair_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["telegram_fallback_probability_surface"] is True
    assert row["telegram_model_quality_only_upstream"] is True
    assert row["telegram_model_quality_only"] is False
    assert row["telegram_model_quality_only_override_reason"] == (
        "price_context_override:strategy_not_selected_by_preflip_alignment"
    )
    summary = payload["summary"]
    assert summary["telegram_model_quality_only_upstream_rows"] == 1
    assert summary["telegram_model_quality_only_rows"] == 0
    assert summary["telegram_model_quality_only_suppressed_icaos"] == ["KLGA"]
    assert summary["telegram_model_quality_only_override_reason_counts"] == {
        "price_context_override:strategy_not_selected_by_preflip_alignment": 1
    }
    assert summary["telegram_model_quality_only_suppressed_details"] == [
        {
            "icao": "KLGA",
            "local_date": "2026-06-14",
            "strategy": "pre_peak_stall_upper_NO",
            "paper_timing_label": "too_early_preheat",
            "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
            "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
            "telegram_model_quality_only_override_reason": (
                "price_context_override:strategy_not_selected_by_preflip_alignment"
            ),
        }
    ]


def test_preflip_non_selected_money_lane_brain_row_is_non_actionable_shadow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="UUWW",
                city="Moscow",
                paper_permission="paper_blocked_by_weather_brain",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=17,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_timing_label="entry_window",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                city_timing_status="entry_window",
                city_timing_tg_allowed=True,
                brain_verdict="brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="UUWW",
                local_date="2026-06-08",
                candidate_next_bucket=26,
                primary_bucket=25,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=26,
                market_comparison={
                    "candidate_market_yes_price": 0.205,
                    "candidate_market_no_price": 0.795,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.205,
                    "candidate_market_no_price": 0.795,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "UUWW",
                "local_time": "2026-06-08T12:00:00+03:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["effective_flow_blocker_class"] == "non_actionable_preflip_not_selected"
    assert row["underlying_repair_class"] == "brain_shadow_preflip_not_selected"
    assert summary["by_effective_flow_blocker_class"] == {"non_actionable_preflip_not_selected": 1}
    assert "active_effective_flow:brain" not in summary["by_strict_flow_repair_class"]
    assert "underlying_diagnostic:brain_active_current_confirmation" not in summary["by_strict_flow_repair_class"]


def test_current_strategy_above_candidate_quote_gap_is_bucket_alignment_not_brain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="EFHK",
                city="Helsinki",
                paper_permission="paper_blocked_by_weather_brain",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=20,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_timing_label="entry_window",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                city_timing_status="entry_window",
                city_timing_tg_allowed=True,
                brain_verdict="brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="EFHK",
                local_date="2026-06-08",
                candidate_next_bucket=15,
                primary_bucket=14,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=20,
                market_comparison={
                    "candidate_market_yes_price": 0.174,
                    "candidate_market_no_price": 0.826,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "EFHK",
                "local_time": "2026-06-08T12:00:00+03:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate_quote_missing"
    assert row["effective_flow_blocker_class"] == "bucket_alignment"
    assert row["underlying_repair_class"] == "bucket_alignment"
    assert summary["by_effective_flow_blocker_class"] == {"bucket_alignment": 1}
    assert any(
        item["repair_class"] == "active_effective_flow:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_current_candidate_bucket_mismatch_is_bucket_alignment_not_brain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_permission="paper_blocked_by_weather_brain",
                paper_timing_label="entry_window",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-14",
                candidate_next_bucket=23,
                primary_bucket=22,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="candidate_bucket_mismatch",
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLAX",
                "local_time": "2026-06-14T11:00:00-07:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["effective_flow_blocker_class"] == "bucket_alignment"
    assert row["underlying_repair_class"] == "bucket_alignment"
    assert row["timing_allowed_failure_class"] == "candidate_bucket_mismatch"
    assert row["timing_allowed_core_repair_class"] == "repair_bucket_alignment_before_core_confirmation"
    assert summary["by_effective_flow_blocker_class"] == {"bucket_alignment": 1}
    assert any(
        item["repair_class"] == "active_effective_flow:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_runner_visible_uncertain_current_bucket_mismatch_is_bucket_alignment_not_brain(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_permission="paper_watch_only_brain_uncertain",
                paper_timing_label="entry_window",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="watch_only_brain_uncertain:runner_visible_but_brain_uncertain",
                diagnostic_blocker_reason_group="watch_only_brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-14",
                candidate_next_bucket=75,
                primary_bucket=74,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="candidate_bucket_mismatch",
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLAX",
                "local_time": "2026-06-14T11:00:00-07:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["effective_flow_blocker_class"] == "bucket_alignment"
    assert row["underlying_repair_class"] == "bucket_alignment"
    assert row["timing_allowed_failure_class"] == "candidate_bucket_mismatch"
    assert row["timing_allowed_core_repair_class"] == "repair_bucket_alignment_before_core_confirmation"
    assert summary["by_effective_flow_blocker_class"] == {"bucket_alignment": 1}
    assert any(
        item["repair_class"] == "active_effective_flow:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_current_core_market_bucket_mismatch_stays_bucket_alignment_first(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KSFO",
                city="San Francisco",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=66,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_permission="paper_blocked_by_weather_brain",
                paper_timing_label="entry_window",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="core_market",
                diagnostic_blocker_subclass="core_market_not_confirming_strategy",
                diagnostic_blocker_reason_group="core_market_not_confirming_strategy",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="KSFO",
                local_date="2026-06-14",
                candidate_next_bucket=72,
                primary_bucket=71,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="primary_fallback_mismatch",
                strategy_alignment_bucket=66,
                candidate_bucket_market_comparison={
                    "candidate_core_probability": 0.229068,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.305,
                    "candidate_market_no_price": 0.695,
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "KSFO",
                "local_time": "2026-06-14T12:00:00-07:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["effective_flow_blocker_class"] == "bucket_alignment"
    assert row["underlying_repair_class"] == "core_market"
    assert row["timing_allowed_failure_class"] == "candidate_bucket_mismatch"
    assert row["timing_allowed_core_repair_class"] == "repair_bucket_alignment_before_core_confirmation"
    assert summary["by_effective_flow_blocker_class"] == {"bucket_alignment": 1}
    assert any(
        item["repair_class"] == "active_effective_flow:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "underlying_diagnostic:core_market"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_current_bucket_mismatch_falls_back_to_candidate_market_context_when_alignment_market_is_empty(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_permission="paper_blocked_by_weather_brain",
                paper_timing_label="entry_window",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-14",
                candidate_next_bucket=79,
                primary_bucket=78,
                strategy_alignment_bucket=72,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="primary_fallback_mismatch",
                candidate_bucket_market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.005,
                    "candidate_market_no_price": 0.995,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                strategy_alignment_market_comparison={
                    "candidate_core_probability": None,
                    "candidate_probability_method": None,
                    "candidate_core_confidence": None,
                    "candidate_market_verdict": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLAX",
                "local_time": "2026-06-14T11:00:00-07:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["preflip_candidate_core_probability"] == 0.243735
    assert row["preflip_candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert row["preflip_candidate_core_confidence"] == "core_confidence_low"
    assert row["preflip_candidate_market_verdict"] == "core_probability_too_low"
    assert row["preflip_candidate_market_yes_price"] == 0.005
    assert row["preflip_candidate_market_no_price"] == 0.995


def test_source_repair_class_distinguishes_gate_relevant_from_shadow_advisory() -> None:
    gate_row = {
        "source_diagnostic_class": "source_advisory_conflict",
        "blockers": ["source_not_clean_for_strict_signal:source_advisory_conflict"],
        "effective_flow_blocker_class": "source",
    }
    shadow_row = {
        "source_diagnostic_class": "source_advisory_conflict",
        "blockers": [
            "source_not_clean_for_strict_signal:source_advisory_conflict",
            "late_timing_window",
        ],
        "effective_flow_blocker_class": "timing",
    }

    assert board.source_repair_class(gate_row) == "source_gate_relevant_conflict"
    assert board.source_repair_class(shadow_row) == "source_advisory_shadow"
    assert board.underlying_repair_class({**gate_row, "diagnostic_blocker_class": "source"}) == "source"
    assert board.underlying_repair_class(
        {
            **shadow_row,
            "diagnostic_blocker_class": "source",
            "source_repair_class": "source_advisory_shadow",
        }
    ) == "source_shadow_historical_or_timing"


def test_strict_review_backlog_reports_closed_quality_without_tg_promotion(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                paper_outcome="paper_win",
                paper_win=True,
                paper_pnl_usd=3.5,
            ),
            paper_row(
                paper_permission="paper_trial_weather_supported",
                strategy="confirmed_bucket_lag",
                side="YES",
                paper_outcome="paper_loss",
                paper_win=False,
                paper_pnl_usd=-2.0,
                icao="UUWW",
            ),
            paper_row(
                paper_permission="paper_trial_weather_supported",
                strategy="yes_ladder_hot",
                side="YES",
                paper_outcome="paper_win",
                paper_win=True,
                paper_pnl_usd=9.0,
                icao="EDDM",
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["strict_paper_signal_candidates"] == 0
    assert summary["strict_review_backlog_rows"] == 2
    assert summary["strict_review_backlog_closed_rows"] == 2
    assert summary["strict_review_backlog_pending_rows"] == 0
    assert summary["strict_review_backlog_wins"] == 1
    assert summary["strict_review_backlog_losses"] == 1
    assert summary["strict_review_backlog_win_rate"] == 0.5
    assert summary["strict_review_backlog_pnl_usd"] == 1.5
    assert summary["strict_review_backlog_closed_by_class"] == {
        "soft_money_lane_evidence_wait_10_25_40": 1,
        "trial_money_lane_review_after_closeout": 1,
    }
    assert summary["strict_review_backlog_pnl_by_class"] == {
        "soft_money_lane_evidence_wait_10_25_40": 3.5,
        "trial_money_lane_review_after_closeout": -2.0,
    }
    assert summary["strict_review_backlog_class_decisions"] == {
        "soft_money_lane_evidence_wait_10_25_40": {
            "rows": 1,
            "closed_rows": 1,
            "pending_rows": 0,
            "wins": 1,
            "losses": 0,
            "win_rate": 1.0,
            "pnl_usd": 3.5,
            "decision": "bootstrap_positive_collect_to_10",
            "next_action": "keep paper-only until 10/25/40 closed rows confirm the class",
            "icaos": ["NZWN"],
        },
        "trial_money_lane_review_after_closeout": {
            "rows": 1,
            "closed_rows": 1,
            "pending_rows": 0,
            "wins": 0,
            "losses": 1,
            "win_rate": 0.0,
            "pnl_usd": -2.0,
            "decision": "negative_bootstrap_do_not_promote",
            "next_action": "keep out of TG/live and strict promotion; inspect loss rows before adding more flow",
            "icaos": ["UUWW"],
        },
    }
    assert summary["strict_review_backlog_loss_details"] == [
        {
            "icao": "UUWW",
            "city": "Wellington",
            "local_date": "2026-06-08",
            "strategy": "confirmed_bucket_lag",
            "side": "YES",
            "strategy_bucket": 16,
            "entry_price": 0.17,
            "paper_permission": "paper_trial_weather_supported",
            "paper_pnl_usd": -2.0,
            "strict_review_backlog_class": "trial_money_lane_review_after_closeout",
            "weather_brain_gate": "weather_brain_primary_aligned",
            "brain_verdict": None,
            "current_source_trust": None,
            "paper_timing_label": "entry_window",
        }
    ]
    trial_row = next(
        row for row in payload["rows"] if row["strict_review_backlog_class"] == "trial_money_lane_review_after_closeout"
    )
    assert trial_row["strict_review_backlog_class_decision"] == "negative_bootstrap_do_not_promote"
    assert "keep out of TG/live" in trial_row["strict_review_backlog_class_next_action"]
