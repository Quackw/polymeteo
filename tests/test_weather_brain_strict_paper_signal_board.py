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

