from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_strict_paper_signal_board as board

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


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
    assert payload["filter_diagnostic_classes"] == summary["filter_diagnostic_classes"] == {"passed": 1}
    assert payload["source_repair_classes"] == summary["source_repair_classes"] == summary["by_source_repair_class"]
    assert payload["price_repair_classes"] == summary["price_repair_classes"] == summary["by_price_context_repair_class"]
    assert payload["bucket_repair_classes"] == summary["bucket_repair_classes"] == summary["by_effective_flow_blocker_class"]
    assert payload["timing_repair_classes"] == summary["timing_repair_classes"] == summary["timing_allowed_core_confirmation_by_repair_class"]
    assert payload["brain_repair_classes"] == summary["brain_repair_classes"] == summary["by_underlying_repair_class"]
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
