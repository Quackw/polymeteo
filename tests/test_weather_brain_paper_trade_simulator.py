import sys
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
    decision_row,
    preflip_row,
    truth_row,
)


def test_supported_yes_bucket_scores_paper_win(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[alignment_row(strategy="confirmed_bucket_lag")],
        truth_rows=[truth_row()],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_outcome"] == "paper_win"
    assert row["paper_pnl_usd"] == 3.0
    assert payload["summary"]["paper_wins"] == 1


def test_duplicate_alignment_rows_count_as_one_paper_case(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(strategy="confirmed_bucket_lag", source_board="strategy_decision_board"),
            alignment_row(strategy="confirmed_bucket_lag", source_board="strategy_focus_execution_board"),
        ],
        truth_rows=[truth_row()],
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["raw_rows_before_dedup"] == 2
    assert payload["summary"]["duplicate_paper_cases"] == 1
    assert payload["summary"]["duplicate_rows_removed"] == 1
    assert payload["summary"]["paper_supported_rows"] == 1
    assert payload["summary"]["paper_wins"] == 1
    row = payload["rows"][0]
    assert row["paper_case_duplicate_count"] == 2
    assert row["paper_case_source_boards"] == ["strategy_decision_board", "strategy_focus_execution_board"]


def test_duplicate_paper_case_keeps_highest_evidence_and_conservative_seen(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_decision_board",
                weather_brain_gate="weather_brain_primary_aligned",
            ),
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_focus_execution_board",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
        ],
        truth_rows=[truth_row()],
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["paper_supported_rows"] == 1
    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_outcome"] == "paper_win"
    assert row["most_conservative_permission_seen"] == "paper_blocked_by_weather_brain"
    assert row["paper_case_canonical_selection"] == "highest_evidence_permission"
    assert row["paper_case_permissions_seen"] == ["paper_blocked_by_weather_brain", "paper_sim_weather_supported"]
    assert row["paper_case_history_key"] == "KMIA|2026-06-04|confirmed_bucket_lag|YES|82"


def test_duplicate_soft_and_blocked_case_keeps_soft_canonical(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                source_board="strategy_decision_board",
                side="NO",
                strategy_bucket=90,
                strategy_price=0.04,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                source_board="strategy_focus_execution_board",
                side="NO",
                strategy_bucket=90,
                strategy_price=0.04,
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
        ],
        truth_rows=[truth_row(truth_bucket=82)],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=90,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "active", "reasons": ["pre_peak_stall_upper_NO"]},
                yes_price=0.04,
                weather_path_status="supports_early_heating_path",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_case_permissions_seen"] == ["paper_blocked_by_weather_brain", "paper_sim_weather_supported_soft"]
    assert row["most_conservative_permission_seen"] == "paper_blocked_by_weather_brain"
    assert payload["summary"]["paper_soft_supported_rows"] == 1


def test_duplicate_strict_and_trial_case_keeps_strict_canonical(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_decision_board",
                weather_brain_gate="weather_brain_primary_aligned",
            ),
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_focus_execution_board",
                weather_brain_gate="weather_brain_runner_supported",
            ),
        ],
        truth_rows=[truth_row()],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_case_permissions_seen"] == ["paper_sim_weather_supported", "paper_trial_weather_supported"]
    assert row["most_conservative_permission_seen"] == "paper_trial_weather_supported"
    assert payload["summary"]["paper_supported_rows"] == 1


def test_history_accumulates_paper_case_across_snapshot_rebuilds(tmp_path: Path) -> None:
    first = build(
        tmp_path,
        alignment_rows=[alignment_row(strategy="confirmed_bucket_lag")],
        truth_rows=[truth_row()],
    )
    first_history = sim.build_history_payload(first, {"rows": []})

    second = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[truth_row()],
    )
    second_history = sim.build_history_payload(second, first_history)

    summary = second_history["summary"]
    assert summary["history_rows"] == 1
    assert summary["history_ever_strict_supported_rows"] == 1
    assert summary["history_ever_closed_rows"] == 1
    assert summary["history_strict_performance"]["closed_rows"] == 1
    assert summary["history_strict_performance"]["wins"] == 1

    row = second_history["rows"][0]
    assert row["current_paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["ever_strict_supported"] is True
    assert row["historical_paper_outcome"] == "paper_win"
    assert row["historical_paper_pnl_usd"] == 3.0
    assert row["paper_permissions_seen_history"] == [
        "paper_blocked_by_weather_brain",
        "paper_sim_weather_supported",
    ]


def test_supported_yes_bucket_scores_paper_loss(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[alignment_row(strategy="confirmed_bucket_lag")],
        truth_rows=[truth_row(truth_bucket=83)],
    )

    row = payload["rows"][0]
    assert row["paper_outcome"] == "paper_loss"
    assert row["paper_pnl_usd"] == -1.0
    assert payload["summary"]["paper_losses"] == 1


def test_supported_upper_no_uses_truth_not_equal_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=90,
                strategy_price=0.20,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[truth_row(truth_bucket=82)],
    )

    row = payload["rows"][0]
    assert row["paper_outcome"] == "paper_win"
    assert row["paper_pnl_usd"] == 4.0


def test_blocked_candidate_is_replay_only_without_pnl(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[alignment_row(weather_brain_gate="strategy_contradicts_weather_brain")],
        truth_rows=[truth_row()],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["paper_pnl_usd"] is None


def test_supported_candidate_waits_for_truth(tmp_path: Path) -> None:
    payload = build(tmp_path, alignment_rows=[alignment_row()], truth_rows=[])

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_trial_weather_supported"
    assert row["paper_trial_reason"] == "paper_trial_printed_bucket_market_lag_v2:weather_brain_primary_aligned"
    assert row["paper_outcome"] == "paper_pending_truth"
    assert row["paper_pnl_usd"] is None
    assert payload["summary"]["paper_trial_pending_truth_rows"] == 1
    assert payload["summary"]["by_permission"]["paper_trial_weather_supported"] == 1


def test_supported_candidate_without_local_date_is_not_counted_as_supported(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                local_date=None,
                weather_brain_gate="weather_brain_primary_aligned",
            )
        ],
        truth_rows=[truth_row()],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_missing_local_date"
    assert row["operational_policy_reason"] == "missing_local_date"
    assert row["paper_pnl_usd"] is None
    assert payload["summary"]["paper_supported_rows"] == 0


def test_preflip_cancelled_signal_blocks_paper_support(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTAC",
                city="Ankara",
                strategy_bucket=26,
                weather_brain_gate="weather_brain_runner_supported",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTAC",
                primary_bucket=25,
                candidate_next_bucket=None,
                alert_status="observe_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["bucket_hold_too_early_before_peak:1.75h"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["preflip_signal_status"] == "cancelled"
    assert row["preflip_signal_reasons"] == ["bucket_hold_too_early_before_peak:1.75h"]
    assert payload["summary"]["paper_supported_rows"] == 0


def test_bucket_hold_waiting_near_peak_does_not_enter_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                city="Miami",
                strategy="confirmed_bucket_lag",
                strategy_bucket=84,
                weather_brain_gate="weather_brain_bucket_hold_supported",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KMIA",
                primary_bucket=84,
                candidate_next_bucket=84,
                alert_status="bucket_hold_waiting_near_peak",
                entry_timing_state="waiting_near_peak_confirmation",
                telegram_alert_candidate=False,
                signal_state={
                    "status": "cancelled",
                    "reasons": ["bucket_hold_waiting_near_peak:temp_near_max,warming_slows"],
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_waiting_near_peak"
    assert row["preflip_alert_status"] == "bucket_hold_waiting_near_peak"
    assert row["paper_timing_label"] == "waiting_near_peak_confirmation"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_printed_bucket_market_lag_v2_gets_trial_lane_not_strict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EGLC",
                strategy="printed_bucket_market_lag_v2",
                strategy_bucket=19,
                strategy_price=0.18,
                weather_brain_gate="weather_brain_runner_supported",
                brain_verdict="brain_bucket_hold_market_catchup",
            )
        ],
        truth_rows=[truth_row(icao="EGLC", truth_bucket=19)],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_trial_weather_supported"
    assert row["paper_trial_reason"] == "paper_trial_runner_supported_review:printed_bucket_market_lag_v2"
    assert row["paper_outcome"] == "paper_win"
    assert row["paper_pnl_usd"] is not None
    assert payload["summary"]["paper_trial_supported_rows"] == 1
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["by_strategy_trial_supported"] == {"printed_bucket_market_lag_v2": 1}


def test_runner_supported_money_lane_strategy_is_trial_review_not_strict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="UUWW",
                city="Moscow",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=26,
                strategy_price=0.485,
                weather_brain_gate="weather_brain_runner_supported",
                brain_verdict="brain_bucket_hold_market_catchup",
            )
        ],
        truth_rows=[truth_row(icao="UUWW", truth_bucket=26)],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_trial_weather_supported"
    assert row["paper_trial_reason"] == "paper_trial_runner_supported_review:pre_peak_stall_upper_NO"
    assert row["paper_outcome"] == "paper_loss"
    assert row["paper_pnl_usd"] == -1.0
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["paper_closed_rows"] == 0
    assert payload["summary"]["paper_trial_supported_rows"] == 1
    assert payload["summary"]["paper_trial_closed_rows"] == 1


def test_confirmed_bucket_lag_uncertain_runner_gets_trial_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="NZWN",
                strategy="confirmed_bucket_lag",
                strategy_bucket=16,
                strategy_price=0.17,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_trial_weather_supported"
    assert row["paper_trial_reason"] == "paper_trial_confirmed_bucket_lag_watch:runner_visible_but_brain_uncertain"
    assert row["paper_outcome"] == "paper_pending_truth"
    assert payload["summary"]["paper_trial_pending_truth_rows"] == 1


def test_fast_warm_breakout_runner_uncertain_gets_trial_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                strategy="fast_warm_breakout",
                strategy_bucket=72,
                strategy_price=0.24,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_trial_weather_supported"
    assert row["paper_trial_reason"] == "paper_trial_fast_warm_breakout:runner_visible_but_brain_uncertain"


def test_yes_ladder_hot_watch_gate_gets_trial_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KSEA",
                strategy="yes_ladder_hot",
                strategy_bucket=71,
                strategy_price=0.04,
                weather_brain_gate="primary_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_trial_weather_supported"
    assert row["paper_trial_reason"] == "paper_trial_yes_ladder_hot_watch:primary_visible_but_brain_uncertain"


def test_trial_lane_blocks_after_fact_market_moved(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                strategy="printed_bucket_market_lag_v2",
                strategy_bucket=23,
                strategy_price=0.37,
                weather_brain_gate="weather_brain_bucket_hold_supported",
                brain_verdict="brain_bucket_hold_market_catchup",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=23,
                candidate_next_bucket=23,
                alert_status="bucket_hold_strong",
                entry_timing_state="late_hold",
                signal_state={"status": "cancelled", "reasons": ["market_already_moved"]},
                market_comparison={"candidate_market_yes_price": 0.90, "candidate_recent_lift_move": 0.05},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_after_fact_market_moved"
    assert row["paper_trial_reason"] is None
    assert payload["summary"]["paper_trial_supported_rows"] == 0


def test_active_bucket_hold_strong_enters_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["base_paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_alert_status"] == "bucket_hold_strong"
    assert row["operational_policy_reason"] is None
    assert row["paper_outcome"] == "paper_pending_truth"
    assert payload["summary"]["paper_supported_rows"] == 1
    assert payload["summary"]["paper_pending_truth_rows"] == 1


def test_review_only_preflip_signal_stays_active_for_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KATL",
                city="Atlanta",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KATL",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert payload["summary"]["paper_supported_rows"] == 1


def test_pre_peak_runner_uncertain_without_preflip_enters_soft_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=28,
                strategy_price=0.25,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[truth_row(icao="CYYZ", local_date="2026-06-04", truth_bucket=27)],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "not_linked"
    assert row["base_paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_outcome"] == "paper_win"
    assert row["paper_pnl_usd"] == 3.0
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["paper_soft_supported_rows"] == 1
    assert payload["summary"]["paper_supported_rows_all"] == 1
    assert payload["summary"]["paper_soft_wins"] == 1


def test_pre_peak_primary_uncertain_enters_soft_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=28,
                strategy_price=0.25,
                weather_brain_gate="primary_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[truth_row(icao="CYYZ", local_date="2026-06-04", truth_bucket=27)],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_soft_reason"] == "watch_only_uncertain_gate:primary_visible_but_brain_uncertain"
    assert row["diagnostic_blocker_class"] == "passed"
    assert payload["summary"]["paper_soft_supported_rows"] == 1
    assert payload["summary"]["by_soft_reason"]["watch_only_uncertain_gate:primary_visible_but_brain_uncertain"] == 1


def test_soft_paper_lane_rejects_active_p1_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=28,
                strategy_price=0.25,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                gap_priority="P1",
            )
        ],
        truth_rows=[],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["diagnostic_blocker_subclass"] == "brain_active_p0_p1"
    assert payload["summary"]["paper_soft_supported_rows"] == 0


def test_soft_paper_lane_rejects_source_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=28,
                strategy_price=0.25,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                strategy_blockers=["source_conflict_block"],
            )
        ],
        truth_rows=[],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "source"
    assert payload["summary"]["paper_soft_supported_rows"] == 0
