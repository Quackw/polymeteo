import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import alignment_row, build, preflip_row, truth_row


def test_printed_bucket_market_lag_v2_is_quarantined_from_trial_lane(tmp_path: Path) -> None:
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
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["paper_trial_reason"] is None
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["paper_pnl_usd"] is None
    assert payload["summary"]["paper_trial_supported_rows"] == 0
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["by_strategy_trial_supported"] == {}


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


def test_confirmed_bucket_lag_uncertain_runner_stays_watch_only(tmp_path: Path) -> None:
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
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["paper_trial_reason"] is None
    assert row["paper_outcome"] == "paper_pending_truth"
    assert payload["summary"]["paper_trial_pending_truth_rows"] == 0


def test_money_lane_near_support_gets_observation_not_supported(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EPWA",
                city="Warsaw",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=25,
                strategy_price=0.18,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                brain_primary_bucket=28,
                brain_runner_buckets=[30, 31, 32],
            )
        ],
        truth_rows=[truth_row(icao="EPWA", truth_bucket=24)],
        preflip_rows=[
            preflip_row(
                icao="EPWA",
                primary_bucket=28,
                candidate_next_bucket=30,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={
                    "status": "cancelled",
                    "reasons": [
                        "brain_context:brain_uncertain",
                        "no_strategy_bucket_alignment",
                        "core_market_not_confirming_strategy",
                    ],
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.62,
                    "candidate_market_no_price": 0.38,
                    "candidate_core_probability": 0.19,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["paper_observation_reason"] == "paper_observation_bucket_alignment"
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["paper_pnl_usd"] is None
    assert row["diagnostic_blocker_class"] == "observation"
    assert payload["summary"]["paper_observation_candidate_rows"] == 1
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["paper_soft_supported_rows"] == 0
    assert payload["summary"]["paper_trial_supported_rows"] == 0
    assert payload["summary"]["paper_observation_closed_rows"] == 0
    assert payload["summary"]["paper_observation_wins"] == 0
    assert payload["summary"]["by_observation_reason"] == {"paper_observation_bucket_alignment": 1}


def test_confirmed_bucket_lag_runner_supported_uses_generic_trial_review_path(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="RKSI",
                strategy="confirmed_bucket_lag",
                strategy_bucket=23,
                strategy_price=0.19,
                weather_brain_gate="weather_brain_runner_supported",
                brain_verdict="brain_bucket_hold_market_catchup",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="RKSI",
                primary_bucket=23,
                candidate_next_bucket=23,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_trial_weather_supported"
    assert row["paper_trial_reason"] == "paper_trial_runner_supported_review:confirmed_bucket_lag"
    assert row["paper_outcome"] == "paper_pending_truth"
    assert payload["summary"]["paper_trial_supported_rows"] == 1


def test_fast_warm_breakout_is_quarantined_from_watch_only_lane(tmp_path: Path) -> None:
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
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["paper_trial_reason"] is None


def test_yes_ladder_hot_is_quarantined_from_watch_only_lane(tmp_path: Path) -> None:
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
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["paper_trial_reason"] is None


def test_yes_ladder_hot_early_uncertain_is_quarantined_not_observation(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                city="Los Angeles",
                strategy="yes_ladder_hot",
                side="YES",
                strategy_bucket=72,
                strategy_price=0.21,
                weather_brain_gate="primary_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                brain_primary_bucket=71,
                brain_runner_buckets=[72, 73],
            )
        ],
        truth_rows=[truth_row(icao="KLAX", truth_bucket=72)],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                primary_bucket=71,
                candidate_next_bucket=72,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                heating_path="accelerating",
                weather_trust_verdict="supports_early_heating_path",
                signal_state={
                    "status": "cancelled",
                    "reasons": [
                        "brain_context:brain_uncertain",
                        "core_market_not_confirming_strategy",
                    ],
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.21,
                    "candidate_market_no_price": 0.79,
                    "candidate_core_probability": 0.32,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["paper_observation_reason"] == "paper_observation_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["diagnostic_blocker_class"] == "observation"
    assert payload["summary"]["paper_observation_candidate_rows"] == 1
    assert payload["summary"]["paper_trial_supported_rows"] == 0
    assert payload["summary"]["by_observation_reason"] == {"paper_observation_yes_noise_quarantine": 1}


def test_yes_observation_rejects_expensive_or_weather_blocked_chase(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                city="Los Angeles",
                strategy="yes_ladder_hot",
                side="YES",
                strategy_bucket=72,
                strategy_price=0.44,
                weather_brain_gate="primary_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                primary_bucket=71,
                candidate_next_bucket=72,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                heating_path="accelerating",
                weather_trust_verdict="weather_warns_against_bucket_chase",
                signal_state={
                    "status": "cancelled",
                    "reasons": [
                        "brain_context:brain_uncertain",
                        "weather_not_supportive:weather_warns_against_bucket_chase",
                    ],
                },
                market_comparison={"candidate_market_yes_price": 0.44},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["paper_observation_reason"] == "paper_observation_yes_noise_quarantine"
    assert payload["summary"]["paper_observation_candidate_rows"] == 1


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
                strategy="pre_peak_stall_upper_NO",
                side="NO",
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
                strategy="pre_peak_stall_upper_NO",
                side="NO",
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


def test_pre_peak_runner_uncertain_without_preflip_stays_watch_only(tmp_path: Path) -> None:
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
    assert row["base_paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["paper_pnl_usd"] is None
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "brain"
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["paper_soft_supported_rows"] == 0
    assert payload["summary"]["paper_supported_rows_all"] == 0
    assert payload["summary"]["paper_soft_wins"] == 0


def test_pre_peak_primary_uncertain_without_preflip_stays_watch_only(tmp_path: Path) -> None:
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
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "brain"
    assert payload["summary"]["paper_soft_supported_rows"] == 0
    assert payload["summary"]["by_soft_reason"] == {}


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
