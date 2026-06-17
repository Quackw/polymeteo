from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_strict_paper_signal_board as board

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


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
        item["repair_class"] == "active_effective_flow:candidate_bucket_mismatch_current"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_runner_visible_uncertain_current_bucket_mismatch_is_bucket_alignment_not_brain(tmp_path: Path) -> None:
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
        item["repair_class"] == "active_effective_flow:candidate_bucket_mismatch_current"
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
        item["repair_class"] == "active_effective_flow:candidate_bucket_mismatch_current"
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
