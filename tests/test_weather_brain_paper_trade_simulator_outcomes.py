import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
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
    assert payload["summary"]["strict_supported_rows"] == 1
    assert payload["summary"]["strict_closed_rows"] == 1
    assert payload["summary"]["supported_closed_rows"] == 1
    assert payload["summary"]["supported_win_rate"] == 1.0
    assert payload["summary"]["supported_pnl_usd"] == 3.0
    assert payload["generated_at"] == payload["generated_at_utc"]
    assert payload["current_rows"] == payload["summary"]["rows"] == 1
    assert payload["strict_supported_rows"] == 1
    assert payload["strict_closed_rows"] == 1
    assert payload["supported_closed_rows"] == 1
    assert payload["supported_win_rate"] == 1.0
    assert payload["supported_pnl_usd"] == 3.0


def test_extreme_thermal_core_strategy_price_does_not_score_pnl(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="WMKK",
                city="Kuala Lumpur",
                local_date="2026-06-08",
                source_board="thermal_core_candidate_generator",
                strategy="yes_ladder_hot",
                side="YES",
                strategy_bucket=33,
                strategy_price=0.0005,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
                brain_primary_bucket=32,
                brain_runner_buckets=[31, 33, 34],
            )
        ],
        truth_rows=[
            truth_row(
                icao="WMKK",
                local_date="2026-06-08",
                truth_bucket=33,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["entry_price"] == 0.0005
    assert row["price_trust_status"] == "untrusted"
    assert row["price_untrusted_reason"] == "untrusted_extreme_thermal_core_strategy_price"
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["paper_win"] is None
    assert row["paper_pnl_usd"] is None
    assert payload["summary"]["paper_trial_supported_rows"] == 0
    assert payload["summary"]["paper_trial_closed_rows"] == 0
    assert payload["summary"]["paper_trial_pnl_usd"] == 0


def test_supported_extreme_thermal_core_price_is_visible_in_summary(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="WMKK",
                city="Kuala Lumpur",
                local_date="2026-06-08",
                source_board="thermal_core_candidate_generator",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=33,
                strategy_price=0.0005,
                weather_brain_gate="weather_brain_primary_aligned",
                brain_verdict="brain_weather_watch",
                brain_primary_bucket=33,
                brain_runner_buckets=[31, 32, 34],
            )
        ],
        truth_rows=[
            truth_row(
                icao="WMKK",
                local_date="2026-06-08",
                truth_bucket=33,
            )
        ],
    )

    summary = payload["summary"]
    assert summary["strict_supported_rows"] == 1
    assert summary["supported_closed_rows"] == 0
    assert summary["paper_untrusted_price_rows"] == 1
    assert summary["paper_supported_untrusted_price_rows"] == 1
    assert summary["paper_money_lane_untrusted_price_rows"] == 1
    assert summary["by_supported_untrusted_price_reason"] == {
        "untrusted_extreme_thermal_core_strategy_price": 1
    }
    assert summary["by_untrusted_price_source"] == {"strategy_price": 1}
    assert summary["by_untrusted_price_source_board"] == {"thermal_core_candidate_generator": 1}


def test_strategy_decision_lineage_is_preserved_from_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_decision="paper_rehearsal",
                strategy_reason="operator paper rehearsal only",
                strategy_score=71,
                strategy_blockers=["strict_signal_wait"],
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["strategy_decision"] == "paper_rehearsal"
    assert row["strategy_decision_reason"] == "operator paper rehearsal only"
    assert row["strategy_score"] == 71
    assert row["strategy_blockers"] == ["strict_signal_wait"]


def test_simulator_inherits_single_same_day_city_blocker_when_candidate_missing_and_strategy_mismatched(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=None,
                weather_brain_gate="strategy_without_bucket",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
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
                strategy_core_gate="weather_only_watch",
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
    )

    row = payload["rows"][0]
    assert row["strategy"] == "pre_peak_stall_upper_NO"
    assert row["telegram_row_state"] == "observe_blocked"
    assert row["telegram_blockers"] == [
        "source_preference_review_ready",
        "not_active_pre_flip_shape",
        "signal_state_not_active",
        "not_in_entry_window",
        "strategy_core_not_ready",
        "fragile_weather_context",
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
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["paper_pnl_usd"] is None


def test_clean_current_printed_bucket_probe_is_quarantined(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.23,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_primary_bucket_focus",
            )
        ],
        truth_rows=[],
        preflip_rows=[preflip_row(entry_timing_state="entry_window")],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_outcome"] == "paper_pending_truth"
    assert row["paper_pnl_usd"] is None
    assert payload["summary"]["paper_trial_pending_truth_rows"] == 0


def test_uncertain_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.23,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[preflip_row(entry_timing_state="watch_only")],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_cancelled_cheap_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.23,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_primary_bucket_focus",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_next_threshold_runner"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "cancelled"
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_expensive_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.36,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[preflip_row(entry_timing_state="watch_only")],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_bad_yes_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.23,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                signal_state={
                    "status": "cancelled",
                    "reasons": [
                        "weather_not_supportive:weather_warns_against_bucket_chase",
                        "humid_weather_brake",
                    ],
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_late_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.23,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[preflip_row(entry_timing_state="late_hold")],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_lesson_only_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.23,
                strategy_decision="lesson_only",
                strategy_reason="local timing/heating path is late or spent; keep closeout evidence only",
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_primary_bucket_focus",
            )
        ],
        truth_rows=[],
        preflip_rows=[preflip_row(entry_timing_state="entry_window")],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_far_bucket_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_bucket=66,
                brain_primary_bucket=79,
                brain_runner_buckets=[75, 77, 81],
                strategy_price=0.23,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_primary_bucket_focus",
            )
        ],
        truth_rows=[],
        preflip_rows=[preflip_row(candidate_next_bucket=66, primary_bucket=79, entry_timing_state="entry_window")],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_late_weather_current_printed_bucket_probe_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy_price=0.23,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_primary_bucket_focus",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                entry_timing_state="entry_window",
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_yes_noise_quarantine"
    assert row["paper_trial_reason"] is None
    assert row["paper_pnl_usd"] is None


def test_supported_candidate_waits_for_truth(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                weather_brain_gate="weather_brain_primary_aligned",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_trial_reason"] is None
    assert row["paper_outcome"] == "paper_pending_truth"
    assert row["paper_pnl_usd"] is None
    assert payload["summary"]["paper_pending_truth_rows"] == 1
    assert payload["summary"]["by_permission"]["paper_sim_weather_supported"] == 1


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
                strategy="pre_peak_stall_upper_NO",
                side="NO",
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
                entry_timing_state="too_early_preheat",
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
    assert payload["summary"]["paper_money_lane_rows"] == 1
    assert payload["summary"]["paper_money_lane_actionable_blocked_rows"] == 1
    assert payload["summary"]["paper_money_lane_current_actionable_blocked_rows"] == 1
    assert payload["summary"]["by_money_lane_actionable_blocker_class"] == {"timing": 1}
    assert payload["summary"]["by_money_lane_strategy_actionable_blocker_class"] == {
        "pre_peak_stall_upper_NO": {"timing": 1}
    }
    assert payload["summary"]["by_money_lane_strategy_actionable_reason_group"] == {
        "pre_peak_stall_upper_NO": {"timing_too_early_preheat:cancelled": 1}
    }
    assert payload["summary"]["by_money_lane_strategy_preflip_bucket_link_status"] == {
        "pre_peak_stall_upper_NO": {"primary_fallback_mismatch": 1}
    }
    assert payload["summary"]["by_money_lane_strategy_candidate_bucket_source"] == {
        "pre_peak_stall_upper_NO": {"primary_fallback": 1}
    }
    assert payload["summary"]["by_money_lane_actionable_reason_group"] == {
        "timing_too_early_preheat:cancelled": 1
    }
    assert payload["summary"]["by_money_lane_actionable_timing"] == {"too_early_preheat": 1}
    assert payload["summary"]["by_money_lane_current_actionable_blocker_class"] == {"timing": 1}
    assert payload["summary"]["by_money_lane_current_actionable_reason_group"] == {
        "timing_too_early_preheat:cancelled": 1
    }
    assert payload["summary"]["by_money_lane_current_actionable_timing"] == {"too_early_preheat": 1}
    assert payload["summary"]["paper_money_lane_current_timing_details"] == [
        {
            "icao": "LTAC",
            "local_date": "2026-06-04",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "diagnostic_blocker_reason_group": "timing_too_early_preheat:cancelled",
            "paper_timing_label": "too_early_preheat",
            "preflip_signal_status": "cancelled",
            "preflip_signal_reasons": ["bucket_hold_too_early_before_peak:1.75h"],
            "city_timing_status": None,
            "city_timing_recommended_action": None,
            "city_timing_tg_allowed": None,
            "telegram_row_state": None,
            "strategy_bucket": 26,
            "brain_primary_bucket": 82,
            "brain_runner_buckets": [83, 81],
            "brain_verdict": "brain_primary_bucket_focus",
            "weather_brain_gate": "weather_brain_runner_supported",
            "preflip_bucket_link_status": "primary_fallback_mismatch",
            "preflip_candidate_core_probability": None,
            "preflip_candidate_market_verdict": None,
        }
    ]
    assert payload["summary"]["by_money_lane_current_preflip_signal_reason"] == {
        "bucket_hold_too_early_before_peak:1.75h": 1
    }
    assert payload["summary"]["by_money_lane_current_telegram_blocker"] == {}
    assert payload["summary"]["paper_money_lane_current_before_peak_hours"] == {
        "count": 1,
        "min": 1.75,
        "max": 1.75,
        "values": [1.75],
    }
    assert payload["summary"]["paper_money_lane_current_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_repair_focus_details"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_rows"] == 0
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_icaos"] == []
    assert payload["summary"]["paper_money_lane_current_live_repair_focus_details"] == []
    assert payload["summary"]["by_money_lane_current_repair_focus_blocker_class"] == {}
    assert payload["summary"]["by_money_lane_current_repair_focus_reason_group"] == {}
    assert payload["summary"]["by_money_lane_current_repair_focus_timing"] == {}
    assert payload["summary"]["by_money_lane_current_live_repair_focus_blocker_class"] == {}
    assert payload["summary"]["by_money_lane_current_live_repair_focus_reason_group"] == {}
    assert payload["summary"]["by_money_lane_current_live_repair_focus_timing"] == {}


def test_current_money_lane_bucket_alignment_details_explain_core_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EHAM",
                city="Amsterdam",
                local_date="2026-06-24",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=25,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                brain_primary_bucket=35,
                brain_runner_buckets=[33, 34, 36],
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="EHAM",
                local_date="2026-06-24",
                primary_bucket=35,
                candidate_next_bucket=36,
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                signal_state={
                    "status": "cancelled",
                    "reasons": [
                        "no_strategy_bucket_alignment",
                        "strategy_core_not_ready",
                        "core_probability_too_low",
                    ],
                },
                strategy_core_blockers=["no_strategy_bucket_alignment", "core_probability_too_low"],
                candidate_bucket_market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
    )

    summary = payload["summary"]
    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["paper_observation_reason"] == "paper_observation_bucket_alignment"
    assert summary["paper_money_lane_current_actionable_blocked_rows"] == 0
    assert summary["paper_observation_candidate_rows"] == 1
    assert summary["by_observation_reason"] == {"paper_observation_bucket_alignment": 1}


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
