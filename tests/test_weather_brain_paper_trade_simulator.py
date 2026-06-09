import json
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def alignment_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "city": "Miami",
        "local_date": "2026-06-04",
        "strategy": "printed_bucket_market_lag_v2",
        "source_board": "strategy_decision_board",
        "side": "YES",
        "strategy_bucket": 82,
        "strategy_price": 0.25,
        "weather_brain_gate": "weather_brain_primary_aligned",
        "brain_verdict": "brain_primary_bucket_focus",
        "brain_primary_bucket": 82,
        "brain_runner_buckets": [83, 81],
        "gap_priority": "P2",
    }
    row.update(overrides)
    return row


def truth_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "local_date": "2026-06-04",
        "truth_bucket": 82,
        "audit_verdict": "exact_hit",
        "detected_at_utc": "2026-06-05T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "local_date": "2026-06-04",
        "primary_bucket": 82,
        "candidate_next_bucket": 82,
        "alert_status": "bucket_hold_strong",
        "entry_timing_state": "late_hold",
        "telegram_alert_candidate": True,
        "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
    }
    row.update(overrides)
    return row


def decision_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "city": "Miami",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_primary_bucket_focus",
        "source_trust": "high_weather_trust",
        "generated_at_utc": "2026-06-04T12:00:00+00:00",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    alignment_rows: list[dict],
    truth_rows: list[dict],
    preflip_rows: list[dict] | None = None,
    decision_rows: list[dict] | None = None,
) -> dict:
    alignment = tmp_path / "alignment.json"
    truth = tmp_path / "truth.json"
    preflip = tmp_path / "preflip.json"
    decision = tmp_path / "decision.json"
    write_json(alignment, {"rows": alignment_rows})
    write_json(truth, {"rows": truth_rows})
    write_json(preflip, {"rows": preflip_rows or []})
    write_json(decision, {"rows": decision_rows or []})
    return sim.build_payload(
        alignment_json=alignment,
        truth_json=truth,
        preflip_json=preflip,
        decision_json=decision,
        generated_at_utc="2026-06-04T12:00:00+00:00",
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


def test_duplicate_paper_case_keeps_conservative_blocker(tmp_path: Path) -> None:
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
    assert payload["summary"]["paper_supported_rows"] == 0
    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["paper_outcome"] == "paper_blocked_replay_would_win"
    assert row["paper_case_permissions_seen"] == ["paper_blocked_by_weather_brain", "paper_sim_weather_supported"]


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
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_too_early_preheat:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "timing_too_early_preheat:cancelled"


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
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_late_hold:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "late_context_core_blocked"
    assert payload["summary"]["paper_supported_rows"] == 0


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
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["diagnostic_blocker_subclass"] == "brain_strategy_without_bucket"
    assert row["diagnostic_blocker_reason_group"] == "brain_strategy_without_bucket"


def test_bucket_hold_watch_does_not_open_paper_lane(tmp_path: Path) -> None:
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
                alert_status="bucket_hold_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["base_paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_alert_status"] == "bucket_hold_watch"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_bucket_hold_late_timing_stays_blocked_in_paper_lane(tmp_path: Path) -> None:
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
                entry_timing_state="late_hold",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["base_paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_alert_status"] == "bucket_hold_strong"
    assert row["paper_timing_label"] == "late_hold"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_city_quarantine_overrides_supported_permission(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="HKO",
                city="Hong Kong",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=31,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["base_paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:HKO"
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["policy_overrides"]["city_quarantine:HKO"] == 1


def test_city_quarantine_takes_precedence_over_strategy_shadow_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[alignment_row(icao="EDDM", city="Munich")],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:EDDM"


def test_city_quarantine_still_applies_to_bucket_hold_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="HKO",
                city="Hong Kong",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=32,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="HKO",
                primary_bucket=32,
                candidate_next_bucket=32,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["base_paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:HKO"


def test_truth_lookup_prefers_matching_local_date_before_latest_icao_snapshot(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                local_date="2026-06-04",
                strategy="confirmed_bucket_lag",
                strategy_bucket=82,
            )
        ],
        truth_rows=[
            truth_row(local_date="2026-06-04", truth_bucket=82, detected_at_utc="2026-06-05T00:00:00+00:00"),
            truth_row(local_date="2026-06-05", truth_bucket=83, detected_at_utc="2026-06-06T00:00:00+00:00"),
        ],
    )

    row = payload["rows"][0]
    assert row["truth_bucket"] == 82
    assert row["paper_outcome"] == "paper_win"


def test_truth_lookup_does_not_close_with_other_local_date(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                local_date="2026-06-04",
                strategy="confirmed_bucket_lag",
                strategy_bucket=82,
            )
        ],
        truth_rows=[
            truth_row(local_date="2026-06-05", truth_bucket=82, detected_at_utc="2026-06-06T00:00:00+00:00"),
        ],
    )

    row = payload["rows"][0]
    assert row["truth_bucket"] is None
    assert row["paper_outcome"] == "paper_pending_truth"
    assert row["paper_pnl_usd"] is None


def test_preflip_lookup_prefers_matching_local_date_before_city_fallback(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                local_date="2026-06-04",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                local_date="2026-06-04",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            ),
            preflip_row(
                icao="LTFM",
                local_date="2026-06-05",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["market_already_moved"]},
            ),
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["paper_permission"] == "paper_sim_weather_supported"
