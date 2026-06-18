from __future__ import annotations

from pathlib import Path

from scripts import weather_brain_quality_repair_action_board as board
from tests.weather_brain_quality_repair_action_board_fixtures import build, write_json

def test_quality_repair_board_next_focus_prefers_runtime_source_frontier_over_calibration(tmp_path: Path) -> None:
    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    strict_signal = tmp_path / "strict_signal.json"
    paper_simulator = tmp_path / "paper_simulator.json"
    soft_support = tmp_path / "soft_support.json"
    core_error = tmp_path / "core_error.json"
    bucket_probability = tmp_path / "bucket_probability.json"
    tooling_readiness = tmp_path / "tooling_readiness.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    source_quality_execution = tmp_path / "source_quality_execution.json"
    write_json(
        calibration,
        {
            "executive_summary": {},
            "source_scoring_table": [{"icao": "KATL", "operational_status": "blocked", "effective_brain_grade": "D"}],
            "city_trust_matrix": [{"icao": "KATL", "telegram_candidate_risk": "high"}],
            "forecast_calibration_report": {
                "by_city": [
                    {
                        "icao": "KATL",
                        "quality": "needs_penalty_or_review",
                        "bias": -3.2,
                        "mae": 4.0,
                        "rows": 100,
                        "usable_hit_rate": 0.46,
                    }
                ]
            },
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P1",
                    "icao": "KATL",
                    "brain_gaps": ["pending_truth", "taf_context_missing_blocks_brain"],
                    "primary_repair": "repair_or_clear_source_before_model_judgment",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.4,
                    "surface_concentration": "surface_concentrated",
                    "weather_trust_verdict": "weather_context_watch",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 10}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "root_cause": "taf_missing",
                    "resolution_class": "source_context_missing",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_repair",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: restore or confirm missing TAF context before strong candidate promotion"
                    ),
                    "next_evidence_gate": "restore_taf_or_record_explicit_multisource_bypass",
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})
    write_json(
        source_quality_execution,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "city": "Atlanta",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "priority": "P1",
                    "action": "repair_source_context_then_grade",
                    "action_detail": "weak_runtime_source_repair: restore or confirm missing TAF context before strong candidate promotion",
                    "runtime_source_grade": "D",
                    "passport_source_grade": "B",
                    "sample_blockers": ["runtime_grade_not_AB", "stale_or_weak_issue_still_present"],
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        telegram_blocker_json=telegram_blocker,
        strict_signal_json=strict_signal,
        paper_simulator_json=paper_simulator,
        soft_support_json=soft_support,
        core_error_json=core_error,
        bucket_probability_core_json=bucket_probability,
        tooling_readiness_json=tooling_readiness,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        source_quality_execution_json=source_quality_execution,
        generated_at_utc="2026-06-16T09:00:00+00:00",
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "source_quality_execution"
    assert next_focus[0]["icao"] == "KATL"
    assert next_focus[0]["next_action"].startswith("weak_runtime_source_repair:")
    assert payload["summary"]["next_action"].startswith("weak_runtime_source_repair:")
    assert payload["summary"]["operator_queue_rows"] >= len(next_focus)
    assert payload["operator_queue"][0]["domain"] == next_focus[0]["domain"]
    assert payload["operator_queue"][0]["icao"] == next_focus[0]["icao"]
    assert payload["summary"]["source_quality_execution_rows"] == 1
    assert payload["summary"]["source_quality_execution_icaos"] == ["KATL"]


def test_quality_repair_board_prefers_concrete_source_execution_over_generic_timing_watch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_quality_execution_rows=[
            {
                "icao": "EGLC",
                "city": "London",
                "repair_status": "collecting_clean_samples",
                "repair_lane": "advisory_conflict_validation",
                "priority": "P2",
                "action": "monitor_clean_samples",
                "action_detail": "collect required clean samples before money review",
                "runtime_source_grade": "D",
                "passport_source_grade": "B",
                "sample_blockers": [],
                "consecutive_pass": 2,
                "required_clean_samples": 6,
                "sample_counted": False,
                "duplicate_sample_suppressed": True,
                "last_counted_at_utc": "2026-06-01T00:00:00+00:00",
                "next_sample_eligible_at_utc": "2026-06-01T00:15:00+00:00",
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "CYYZ",
                "source_name": "metar",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "late_context_conflict",
                "resolution_class": "timing_wait",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "timing_wait",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
            }
        ],
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "source_quality_execution"
    assert next_focus[0]["icao"] == "EGLC"
    assert next_focus[0]["next_action"] == "collect required clean samples before money review"
    assert next_focus[0]["source_quality_consecutive_pass"] == 2
    assert next_focus[0]["source_quality_required_clean_samples"] == 6
    assert next_focus[0]["source_quality_clean_samples_remaining"] == 4
    assert next_focus[0]["source_quality_sample_counted"] is False
    assert next_focus[0]["source_quality_duplicate_sample_suppressed"] is True
    assert next_focus[0]["source_quality_last_counted_at_utc"] == "2026-06-01T00:00:00+00:00"
    assert next_focus[0]["source_quality_next_sample_eligible_at_utc"] == "2026-06-01T00:15:00+00:00"
    assert (
        next_focus[0]["operator_decision_basis"]
        == "monitor_clean_samples; clean_samples=2/6; remaining=4; "
        "keep source repair in sampling mode until required clean threshold is met"
    )


def test_quality_repair_board_keeps_source_timing_wait_below_active_go_no_go_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_drilldown_rows=[
            {
                "icao": "CYYZ",
                "source_name": "metar",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "late_context_conflict",
                "resolution_class": "timing_wait",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "timing_wait",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "city_timing_status": "preheat_wait",
                "recommended_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
            }
        ],
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "RJTT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "strategy_bucket": 27,
                    "price_context_candidate_bucket": 28,
                    "price_context_primary_bucket": 27,
                    "price_context_market_status": "market_watching_candidate",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    pairs = [(row["domain"], row["icao"]) for row in next_focus]
    assert pairs.index(("go_no_go_watch", "RJTT")) < pairs.index(("source_reliability_drilldown", "CYYZ"))
    source_row = next(row for row in next_focus if row["domain"] == "source_reliability_drilldown")
    assert source_row["source_drilldown_timing_wait"] is True
    assert source_row["operator_decision_basis"] == (
        "source_drilldown_timing_wait; city_timing_status=preheat_wait; "
        "current_lane_exposure_state=strict_blocked_by_timing; "
        "keep as watch/timing evidence until a fresh local entry window makes source replay actionable"
    )


def test_quality_repair_board_marks_probability_source_timing_wait_decision_basis(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "10-19",
                "repair_action": "light_overconfidence_watch",
                "n": 20,
                "expected_hit_rate": 0.15,
                "observed_hit_rate": 0.05,
                "calibration_gap": -0.10,
                "shadow_probability_cap": 25,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "CYYZ",
                "row_state": "observe_blocked",
                "candidate_core_probability": 0.16,
                "candidate_market_verdict": "core_context_only",
                "candidate_probability_method": "herbie_probability_surface",
                "weather_trust_verdict": "late_weather_context_only",
                "blockers": ["strategy_core_not_ready", "not_in_entry_window"],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "CYYZ",
                "source_name": "metar",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "late_context_conflict",
                "resolution_class": "timing_wait",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "timing_wait",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "city_timing_status": "preheat_wait",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
            }
        ],
    )

    row = next(
        item
        for item in payload["summary"]["next_focus"]
        if item["domain"] == "current_probability_context" and item["icao"] == "CYYZ"
    )
    assert row["source_drilldown_timing_wait"] is True
    assert row["operator_decision_basis"] == (
        "source_drilldown_timing_wait; city_timing_status=preheat_wait; "
        "current_lane_exposure_state=strict_blocked_by_timing; "
        "probability context remains review-only until a fresh local entry window makes source replay actionable"
    )


def test_quality_repair_board_surfaces_source_runtime_queue_and_watch_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_quality_execution_rows=[
            {
                "icao": "LTAC",
                "city": "Ankara",
                "repair_status": "collecting_clean_samples",
                "repair_lane": "advisory_conflict_validation",
                "priority": "P2",
                "action": "monitor_clean_samples",
                "action_detail": "collect required clean samples before money review",
                "runtime_source_grade": "B",
                "passport_source_grade": "B",
                "sample_blockers": [],
                "row_scope": "runtime_repair_execution",
            },
            {
                "icao": "KSFO",
                "city": "San Francisco",
                "repair_status": "repair_ready_to_clear_to_watch",
                "repair_lane": "advisory_conflict_validation",
                "priority": "P2",
                "action": "clear_to_watch_review",
                "action_detail": "move from repair queue to normal watch/shadow review",
                "runtime_source_grade": "A",
                "passport_source_grade": "A",
                "sample_blockers": [],
                "row_scope": "runtime_repair_execution",
            },
            {
                "icao": "ZUUU",
                "city": "Chengdu",
                "repair_status": "watch_only_followup",
                "repair_lane": "source_drilldown_watch_queue",
                "priority": "P2",
                "action": "replay_nocturnal_daymax_context",
                "action_detail": "wait for current truth and next valid local entry window",
                "runtime_source_grade": None,
                "passport_source_grade": None,
                "sample_blockers": ["nocturnal_daymax_taf_nowcast_conflict"],
                "row_scope": "source_drilldown_watch_followup",
                "immediate_operator_state": "wait_current_truth_and_timing",
                "source_drilldown_fallback": True,
            },
        ],
        go_no_go_summary={
            "source_replay_watch_icaos": ["ZGSZ"],
            "background_quality_repair_icaos": ["SBGR"],
        },
    )

    summary = payload["summary"]
    assert summary["source_runtime_sampling_icaos"] == ["LTAC"]
    assert summary["source_runtime_ready_to_clear_icaos"] == ["KSFO"]
    assert summary["source_runtime_repair_execution_rows"] == 2
    assert summary["source_drilldown_watch_followup_rows"] == 1
    assert summary["source_watch_followup_wait_rows"] == 1
    assert summary["source_watch_followup_wait_icaos"] == ["ZUUU"]
    assert summary["source_watch_followup_repair_review_ready_rows"] == 0
    assert summary["source_watch_icaos"] == ["KSFO", "LTAC", "SBGR", "ZGSZ"]
    assert summary["background_focus_icaos"] == ["SBGR", "ZGSZ"]
    assert summary["active_focus_icaos"][0] == "LTAC"
    assert summary["current_focus"]["icao"] == "LTAC"
    assert summary["current_focus"]["domain"] == "source_quality_execution"


def test_quality_repair_board_keeps_cleared_source_runtime_icaos_in_summary_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_quality_execution_rows=[],
        source_quality_execution_summary={
            "cleared_from_execution_queue_icaos": ["KMIA"],
        },
    )

    summary = payload["summary"]
    assert summary["source_runtime_ready_to_clear_icaos"] == ["KMIA"]
    assert ("source_quality_execution", "KMIA") not in [
        (row.get("domain"), row.get("icao")) for row in summary["next_focus"]
    ]


def test_quality_repair_board_rebuilds_canonical_source_execution_payload_from_live_inputs(tmp_path: Path, monkeypatch) -> None:
    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    strict_signal = tmp_path / "strict_signal.json"
    paper_simulator = tmp_path / "paper_simulator.json"
    soft_support = tmp_path / "soft_support.json"
    core_error = tmp_path / "core_error.json"
    bucket_probability = tmp_path / "bucket_probability.json"
    tooling_readiness = tmp_path / "tooling_readiness.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    canonical_source_quality_execution = tmp_path / "source_quality_execution.json"

    for path in (
        calibration,
        gap,
        probability,
        hardening,
        source_drilldown,
        probability_repair,
        telegram_blocker,
        strict_signal,
        paper_simulator,
        soft_support,
        core_error,
        bucket_probability,
        tooling_readiness,
        settlement,
        consensus,
        canonical_source_quality_execution,
    ):
        write_json(path, {"rows": []} if path.name.endswith(".json") else {})
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(probability, {"summary": {"scored_observations": 0}})
    write_json(soft_support, {"summary": {}})
    write_json(tooling_readiness, {"summary": {}})
    write_json(consensus, {"summary": {}})
    write_json(
        canonical_source_quality_execution,
        {
            "rows": [
                {
                    "icao": "OLD1",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "action": "clear_to_watch_review",
                    "action_detail": "stale file row should be ignored",
                    "priority": "P2",
                }
            ]
        },
    )

    monkeypatch.setattr(board, "SOURCE_QUALITY_EXECUTION_JSON", canonical_source_quality_execution)
    monkeypatch.setattr(
        board,
        "build_source_quality_execution_payload",
        lambda generated_at_utc=None: {
            "rows": [
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "action": "monitor_clean_samples",
                    "action_detail": "collect required clean samples before money review",
                    "runtime_source_grade": "C",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                },
                {
                    "icao": "LTAC",
                    "city": "Ankara",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "action": "clear_to_watch_review",
                    "action_detail": "remove from repair queue after one more board refresh; keep watch/shadow only",
                    "runtime_source_grade": "B",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                },
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        telegram_blocker_json=telegram_blocker,
        strict_signal_json=strict_signal,
        paper_simulator_json=paper_simulator,
        soft_support_json=soft_support,
        core_error_json=core_error,
        bucket_probability_core_json=bucket_probability,
        tooling_readiness_json=tooling_readiness,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        source_quality_execution_json=canonical_source_quality_execution,
        generated_at_utc="2026-06-16T21:00:00+00:00",
    )

    summary = payload["summary"]
    assert summary["source_quality_execution_rows"] == 1
    assert summary["source_quality_execution_icaos"] == ["RKSI"]
    assert summary["source_runtime_sampling_icaos"] == ["RKSI"]
    assert summary["source_runtime_ready_to_clear_icaos"] == ["LTAC"]
    assert summary["current_focus"]["icao"] == "RKSI"
    assert payload["source_paths"]["source_quality_execution_refresh_mode"] == "rebuilt_from_live_inputs"


def test_quality_repair_board_orders_source_execution_replay_before_review_handoff(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_quality_execution_rows=[
            {
                "icao": "KORD",
                "city": "Chicago",
                "repair_status": "watch_only_followup",
                "repair_lane": "source_drilldown_watch_queue",
                "priority": "P2",
                "action": "review_source_preference",
                "action_detail": "operator_review_source_preference_keep_tg_suppressed",
                "runtime_source_grade": None,
                "passport_source_grade": None,
                "sample_blockers": ["nowcast_conflict", "source_context_replay", "source_preference_review"],
                "source_drilldown_fallback": True,
            },
            {
                "icao": "RCSS",
                "city": "Taipei",
                "repair_status": "watch_only_followup",
                "repair_lane": "source_drilldown_watch_queue",
                "priority": "P2",
                "action": "replay_observed_source_split",
                "action_detail": "replay_observed_source_split_against_bucket_truth",
                "runtime_source_grade": None,
                "passport_source_grade": None,
                "sample_blockers": ["nowcast_conflict", "source_context_replay", "observed_source_split_replay"],
                "source_drilldown_fallback": True,
            },
        ],
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "source_quality_execution"
    assert next_focus[0]["icao"] == "RCSS"
    assert next_focus[0]["next_action"] == "replay_observed_source_split_against_bucket_truth"


def test_quality_repair_board_hides_duplicate_source_rows_when_execution_queue_exists(tmp_path: Path) -> None:
    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    strict_signal = tmp_path / "strict_signal.json"
    paper_simulator = tmp_path / "paper_simulator.json"
    soft_support = tmp_path / "soft_support.json"
    core_error = tmp_path / "core_error.json"
    bucket_probability = tmp_path / "bucket_probability.json"
    tooling_readiness = tmp_path / "tooling_readiness.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    source_quality_execution = tmp_path / "source_quality_execution.json"

    write_json(
        calibration,
        {
            "executive_summary": {},
            "source_scoring_table": [
                {
                    "icao": "EGLC",
                    "operational_status": "blocked",
                    "conflict_class": "hard_source_conflict",
                    "reliability_score": 71,
                    "effective_brain_grade": "D",
                }
            ],
            "city_trust_matrix": [{"icao": "EGLC", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P2",
                    "icao": "EGLC",
                    "brain_gaps": ["pending_truth", "source_advisory_watch"],
                    "primary_repair": "validate_source_advisory_against_next_truth",
                    "brain_verdict": "brain_uncertain",
                    "runner_gap": 0.05,
                    "surface_concentration": "surface_neighbor_blur",
                    "weather_trust_verdict": "late_weather_context_only",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 4}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "telegram_candidate_risk": "high",
                    "root_cause": "observed_source_preference_conflict",
                    "resolution_class": "source_preference_review_ready",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_operator_review",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                    "runtime_repair_next_action": "weak_runtime_source_repair: wait for fresh in-window context or repair stale observed support before promotion",
                    "minimum_evidence_target": "metar has durable observed-source support; review/deweight source policy without TG/live promotion",
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})
    write_json(
        source_quality_execution,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "repair_status": "collecting_clean_samples",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "action": "monitor_clean_samples",
                    "action_detail": "collect required clean samples before money review",
                    "runtime_source_grade": "D",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        telegram_blocker_json=telegram_blocker,
        strict_signal_json=strict_signal,
        paper_simulator_json=paper_simulator,
        soft_support_json=soft_support,
        core_error_json=core_error,
        bucket_probability_core_json=bucket_probability,
        tooling_readiness_json=tooling_readiness,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        source_quality_execution_json=source_quality_execution,
        generated_at_utc="2026-06-16T09:00:00+00:00",
    )

    next_focus_pairs = [(row["domain"], row["icao"]) for row in payload["summary"]["next_focus"]]
    assert ("source_quality_execution", "EGLC") in next_focus_pairs
    assert ("brain_gap_repair", "EGLC") not in next_focus_pairs
    assert ("source_reliability_drilldown", "EGLC") not in next_focus_pairs
    assert ("source_reliability", "EGLC") not in next_focus_pairs


def test_quality_repair_board_hides_monitor_only_source_tail_from_next_focus(tmp_path: Path) -> None:
    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    strict_signal = tmp_path / "strict_signal.json"
    paper_simulator = tmp_path / "paper_simulator.json"
    soft_support = tmp_path / "soft_support.json"
    core_error = tmp_path / "core_error.json"
    bucket_probability = tmp_path / "bucket_probability.json"
    tooling_readiness = tmp_path / "tooling_readiness.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    source_quality_execution = tmp_path / "source_quality_execution.json"
    source_runtime_tail = tmp_path / "source_runtime_tail.json"

    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(gap, {"rows": []})
    write_json(probability, {"summary": {"scored_observations": 4}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "telegram_candidate_risk": "high",
                    "root_cause": "observed_source_preference_conflict",
                    "resolution_class": "source_preference_review_ready",
                    "source_hard_repair_required": False,
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_queue": "timing_wait",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                    "next_action": "operator_review_source_preference_keep_tg_suppressed",
                    "recommended_action": "operator_review_source_preference_keep_tg_suppressed",
                    "minimum_evidence_target": "metar has durable observed-source support; review/deweight source policy without TG/live promotion",
                },
                {
                    "icao": "CYYZ",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "telegram_candidate_risk": "high",
                    "root_cause": "late_context_conflict",
                    "resolution_class": "timing_wait",
                    "source_hard_repair_required": False,
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_queue": "timing_wait",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "next_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "recommended_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "minimum_evidence_target": "fresh in-window source row and non-defaulted price",
                },
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})
    write_json(source_quality_execution, {"rows": []})
    write_json(
        source_runtime_tail,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "root_cause": "monitor",
                    "repair_lane": None,
                    "next_action": "normal monitoring",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        telegram_blocker_json=telegram_blocker,
        strict_signal_json=strict_signal,
        paper_simulator_json=paper_simulator,
        soft_support_json=soft_support,
        core_error_json=core_error,
        bucket_probability_core_json=bucket_probability,
        tooling_readiness_json=tooling_readiness,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        source_quality_execution_json=source_quality_execution,
        source_runtime_tail_json=source_runtime_tail,
        generated_at_utc="2026-06-16T10:00:00+00:00",
    )

    next_focus_pairs = [(row["domain"], row["icao"]) for row in payload["summary"]["next_focus"]]
    assert ("source_reliability_drilldown", "EGLC") not in next_focus_pairs
    assert ("source_reliability_drilldown", "CYYZ") in next_focus_pairs


def test_quality_repair_board_hides_clear_to_watch_execution_handoff_from_next_focus(tmp_path: Path) -> None:
    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    strict_signal = tmp_path / "strict_signal.json"
    paper_simulator = tmp_path / "paper_simulator.json"
    soft_support = tmp_path / "soft_support.json"
    core_error = tmp_path / "core_error.json"
    bucket_probability = tmp_path / "bucket_probability.json"
    tooling_readiness = tmp_path / "tooling_readiness.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    source_quality_execution = tmp_path / "source_quality_execution.json"
    source_runtime_tail = tmp_path / "source_runtime_tail.json"

    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P2",
                    "icao": "KBKF",
                    "brain_gaps": ["pending_truth"],
                    "primary_repair": "operator_review_source_preference_keep_tg_suppressed",
                    "brain_verdict": "brain_uncertain",
                    "runner_gap": 0.03,
                    "surface_concentration": "surface_neighbor_blur",
                    "weather_trust_verdict": "supports_early_heating_path",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 4}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_name": "wu",
                    "operational_status": "noisy",
                    "telegram_candidate_risk": "high",
                    "root_cause": "nowcast_conflict",
                    "resolution_class": "source_preference_review_ready",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_operator_review",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                    "next_action": "move from repair queue to normal watch/shadow review",
                    "recommended_action": "move from repair queue to normal watch/shadow review",
                    "minimum_evidence_target": "review source preference without TG/live promotion",
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})
    write_json(
        source_quality_execution,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "action": "clear_to_watch_review",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "passport_source_grade": "B",
                    "sample_blockers": [],
                    "source_flags": "nowcast_conflict|stale_metar",
                    "issues": ["preview_blocked", "source_conflict"],
                    "action_detail": "remove from repair queue after one more board refresh; keep watch/shadow only",
                },
                {
                    "icao": "KATL",
                    "action": "repair_source_context_then_grade",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "runtime_source_grade": "D",
                    "passport_source_grade": "B",
                    "sample_blockers": ["runtime_grade_not_AB"],
                    "source_flags": "nowcast_conflict|stale_metar",
                    "issues": ["preview_blocked", "source_conflict"],
                    "action_detail": "weak_runtime_source_repair: compare WU settlement fact against METAR/nearby source",
                },
            ]
        },
    )
    write_json(
        source_runtime_tail,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "root_cause": "monitor",
                    "repair_lane": "advisory_conflict_validation",
                    "next_action": "remove from repair queue after one more board refresh; keep watch/shadow only",
                },
                {
                    "icao": "KATL",
                    "root_cause": "weak_runtime_grade",
                    "repair_lane": "weak_runtime_source_repair",
                    "next_action": "repair source/runtime: lift runtime grade to A/B",
                },
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        telegram_blocker_json=telegram_blocker,
        strict_signal_json=strict_signal,
        paper_simulator_json=paper_simulator,
        soft_support_json=soft_support,
        core_error_json=core_error,
        bucket_probability_core_json=bucket_probability,
        tooling_readiness_json=tooling_readiness,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        source_quality_execution_json=source_quality_execution,
        source_runtime_tail_json=source_runtime_tail,
        generated_at_utc="2026-06-16T10:30:00+00:00",
    )

    next_focus_pairs = [(row["domain"], row["icao"]) for row in payload["summary"]["next_focus"]]
    assert ("source_quality_execution", "KBKF") not in next_focus_pairs
    assert ("source_reliability_drilldown", "KBKF") not in next_focus_pairs
    assert ("brain_gap_repair", "KBKF") not in next_focus_pairs
    assert ("source_quality_execution", "KATL") in next_focus_pairs
    assert payload["summary"]["source_quality_execution_rows"] == 1
    assert payload["summary"]["source_quality_execution_icaos"] == ["KATL"]


def test_quality_repair_board_surfaces_go_no_go_post_timing_watch_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_drilldown_rows=[
            {
                "icao": "HKO",
                "source_name": "metar",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "late_context_conflict",
                "resolution_class": "timing_wait",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "timing_wait",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "next_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "recommended_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
            }
        ],
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "HKO",
                    "strategy": "confirmed_bucket_lag",
                    "paper_timing_label": "too_early_preheat",
                    "control_primary_blocker_class": "timing_preheat_wait",
                    "control_primary_next_action": "wait for local entry window before treating probability/weather repairs as current blockers",
                    "control_secondary_blockers": ["not_in_entry_window"],
                    "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
                    "post_timing_primary_next_action": "restore quote coverage for selected strategy-above-runner bucket before strict review",
                    "post_timing_secondary_blockers": ["missing_candidate_price", "strategy_core_not_ready"],
                    "telegram_row_state": "observe_blocked",
                    "telegram_primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "HKO"
    assert next_focus[0]["next_action"] == "restore quote coverage for selected strategy-above-runner bucket before strict review"
    assert next_focus[0]["issue"] == "post_timing:strategy_above_candidate_quote_missing_current"
    assert payload["summary"]["next_action"] == "restore quote coverage for selected strategy-above-runner bucket before strict review"


def test_quality_repair_board_explains_current_strategy_quote_gap_with_bucket_detail(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "ZUCK",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
                    "control_primary_next_action": (
                        "restore quote coverage for the selected strategy bucket above the quoted runner candidate "
                        "before strict review"
                    ),
                    "control_secondary_blockers": [
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    ],
                    "strategy_bucket": 28,
                    "price_context_candidate_bucket": 26,
                    "price_context_primary_bucket": 25,
                    "price_context_strategy_alignment_bucket": 28,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "strategy_above_candidate",
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "price_context_candidate_market_status": "market_not_pricing_candidate_yet",
                    "price_context_strategy_market_status": "market_not_pricing_candidate_yet",
                    "price_context_quote_gap_type": "strategy_bucket_quote_missing_candidate_bucket_quoted",
                    "price_context_missing_quote_bucket": 28,
                    "price_context_quoted_candidate_bucket": 26,
                    "price_context_candidate_quote_available": True,
                    "price_context_strategy_quote_missing": True,
                    "price_context_bucket_delta": -2,
                    "price_context_primary_bucket_delta": -3,
                    "telegram_row_state": "review_only",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "ZUCK"
    assert next_focus[0]["issue"] == "current:strategy_above_candidate_quote_missing_current"
    assert next_focus[0]["bucket_alignment_state"] == "strategy_not_selected_by_current_candidate"
    assert next_focus[0]["candidate_bucket_gap"] == -2
    assert next_focus[0]["operator_decision_basis"] == (
        "strategy_above_candidate_quote_missing_current; "
        "quote_gap_type=strategy_bucket_quote_missing_candidate_bucket_quoted; "
        "missing_strategy_bucket=28; quoted_candidate_bucket=26; "
        "strategy_quote_missing=True; candidate_quote_available=True; "
        "strict review waits for selected strategy-bucket quote coverage before core/market confirmation"
    )
    assert "missing_quote_bucket=28" in next_focus[0]["evidence"]
    assert "quoted_candidate_bucket=26" in next_focus[0]["evidence"]
    assert next_focus[0]["telegram_sent"] == 0
    assert next_focus[0]["orders_sent"] == 0
    assert next_focus[0]["live_flags_changed"] is False
    assert next_focus[0]["risk_limits_changed"] is False


def test_quality_repair_board_hides_duplicate_source_rows_when_go_no_go_watch_focus_exists(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_drilldown_rows=[
            {
                "icao": "HKO",
                "source_name": "metar",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "late_context_conflict",
                "resolution_class": "timing_wait",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "timing_wait",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "next_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "recommended_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
            }
        ],
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "HKO",
                    "strategy": "confirmed_bucket_lag",
                    "paper_timing_label": "too_early_preheat",
                    "control_primary_blocker_class": "timing_preheat_wait",
                    "control_primary_next_action": "wait for local entry window before treating probability/weather repairs as current blockers",
                    "control_secondary_blockers": ["not_in_entry_window"],
                    "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
                    "post_timing_primary_next_action": "restore quote coverage for selected strategy-above-runner bucket before strict review",
                    "post_timing_secondary_blockers": ["missing_candidate_price"],
                    "telegram_row_state": "observe_blocked",
                    "telegram_primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                }
            ]
        },
    )

    next_focus_pairs = [(row["domain"], row["icao"]) for row in payload["summary"]["next_focus"]]
    assert ("go_no_go_watch", "HKO") in next_focus_pairs
    assert ("source_reliability_drilldown", "HKO") not in next_focus_pairs


def test_quality_repair_board_prefers_post_timing_go_no_go_repair_over_late_context_wait_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "CYYZ",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "late_hold",
                    "control_primary_blocker_class": "timing_after_fact_or_late_context",
                    "control_primary_next_action": "wait for a fresh in-window row; keep this row as after-fact or late-context learning only",
                },
                {
                    "icao": "HKO",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_watch_only_wait",
                    "control_primary_next_action": "wait for local entry window before treating probability/weather repairs as current blockers",
                    "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_current",
                    "post_timing_primary_next_action": "restore quote coverage for selected strategy-above-runner bucket before strict review",
                    "telegram_row_state": "observe_blocked",
                    "telegram_primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                },
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "HKO"
    assert next_focus[0]["issue"] == "post_timing:strategy_above_candidate_quote_missing_current"
    assert payload["summary"]["next_action"] == "restore quote coverage for selected strategy-above-runner bucket before strict review"


def test_quality_repair_board_demotes_observe_only_go_no_go_rows_below_actionable_repairs(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "LTAC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_watch_only_wait",
                    "control_primary_next_action": "wait for local entry window before treating probability/weather repairs as current blockers",
                    "post_timing_primary_blocker_class": "core_or_strategy_repair_after_window",
                    "post_timing_primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                    "telegram_row_state": "observe_blocked",
                    "telegram_primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                },
                {
                    "icao": "RKSI",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_watch_only_wait",
                    "control_primary_next_action": "wait for local entry window before treating probability/weather repairs as current blockers",
                    "post_timing_primary_blocker_class": "candidate_bucket_mismatch_late_or_historical",
                    "post_timing_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the selected candidate bucket before treating the row as promotion-ready"
                    ),
                    "telegram_row_state": "observe_blocked",
                    "telegram_primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                },
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "RKSI"
    assert next_focus[0]["issue"] == "post_timing:candidate_bucket_mismatch_late_or_historical"
    assert payload["summary"]["next_action"].startswith("keep review-only until paper strategy bucket")


def test_quality_repair_board_carries_go_no_go_bucket_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "RJTT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "post_timing_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "post_timing_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "control_secondary_blockers": [
                        "signal_state_not_active",
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    ],
                    "strategy_bucket": 27,
                    "price_context_candidate_bucket": 28,
                    "price_context_primary_bucket": 27,
                    "price_context_strategy_alignment_bucket": 27,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "primary_fallback_mismatch",
                    "price_context_market_status": "market_watching_candidate",
                    "price_context_bucket_delta": 1,
                    "price_context_primary_bucket_delta": 0,
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "RJTT"
    assert next_focus[0]["priority"] == "P1"
    assert payload["summary"]["candidate_selection_repair_rows"] == 1
    assert payload["summary"]["candidate_selection_repair_icaos"] == ["RJTT"]
    assert payload["summary"]["candidate_selection_repair_classes"] == {
        "primary_vs_runner_candidate_mismatch": 1
    }
    assert payload["summary"]["candidate_selection_repair_actions"] == {
        "tighten_primary_vs_runner_weather_separation": 1
    }
    assert next_focus[0]["strategy_bucket"] == 27
    assert next_focus[0]["price_context_candidate_bucket"] == 28
    assert next_focus[0]["price_context_primary_bucket"] == 27
    assert next_focus[0]["price_context_strategy_alignment_bucket"] == 27
    assert next_focus[0]["price_context_candidate_bucket_source"] == "runner_next"
    assert next_focus[0]["price_context_candidate_bucket_link_status"] == "primary_fallback_mismatch"
    assert next_focus[0]["price_context_market_status"] == "market_watching_candidate"
    assert next_focus[0]["price_context_bucket_delta"] == 1
    assert next_focus[0]["price_context_primary_bucket_delta"] == 0
    assert next_focus[0]["bucket_alignment_state"] == "strategy_matches_primary_but_not_candidate"
    assert next_focus[0]["candidate_bucket_gap"] == 1
    assert next_focus[0]["recommended_action"] == (
        "resolve primary-vs-runner candidate selection before strict review; "
        "strategy already matches primary bucket, but current runner candidate differs"
    )
    assert next_focus[0]["next_action"] == next_focus[0]["recommended_action"]
    assert next_focus[0]["candidate_selection_repair_class"] == "primary_vs_runner_candidate_mismatch"
    assert next_focus[0]["candidate_selection_repair_action"] == (
        "tighten_primary_vs_runner_weather_separation"
    )
    assert next_focus[0]["candidate_selection_closure_criterion"] == (
        "primary vs runner separation is wide enough for bucket-specific confidence "
        "(strategy_bucket=27; primary_bucket=27; candidate_bucket=28; candidate_bucket_gap=1), "
        "then core/market confirmation is rechecked; otherwise the row remains review-only"
    )
    assert (
        next_focus[0]["operator_decision_basis"]
        == "strategy_matches_primary_but_not_candidate; market_status=market_watching_candidate; "
        "strict review waits until primary-vs-runner candidate selection is resolved; "
        "after bucket alignment, require core/market confirmation "
        "(strategy_core_not_ready,core_market_not_confirming_strategy,core_probability_too_low)"
    )
    assert "strategy_bucket=27" in next_focus[0]["evidence"]
    assert "candidate_bucket=28" in next_focus[0]["evidence"]
    assert "bucket_delta=1" in next_focus[0]["evidence"]
    assert "bucket_alignment_state=strategy_matches_primary_but_not_candidate" in next_focus[0]["evidence"]
    assert "candidate_bucket_gap=1" in next_focus[0]["evidence"]


def test_quality_repair_board_marks_current_candidate_bucket_mismatch_as_candidate_selection_repair(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "OPKC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "post_timing_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "post_timing_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "control_secondary_blockers": [
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    ],
                    "strategy_bucket": 36,
                    "price_context_candidate_bucket": 34,
                    "price_context_primary_bucket": 33,
                    "price_context_strategy_alignment_bucket": 36,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "strategy_above_candidate",
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "price_context_bucket_delta": -2,
                    "price_context_primary_bucket_delta": -3,
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "OPKC"
    assert next_focus[0]["bucket_alignment_state"] == "strategy_not_selected_by_current_candidate"
    assert next_focus[0]["candidate_bucket_gap"] == -2
    assert next_focus[0]["candidate_selection_repair_class"] == "candidate_bucket_mismatch_current"
    assert next_focus[0]["candidate_selection_repair_action"] == (
        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
    )
    assert next_focus[0]["candidate_selection_closure_criterion"] == (
        "paper strategy bucket aligns with the current preflip candidate bucket before strict review "
        "(strategy_bucket=36; candidate_bucket=34; primary_bucket=33; candidate_bucket_gap=-2), "
        "then core/market confirmation is rechecked; otherwise the row remains review-only"
    )
    assert next_focus[0]["closure_criterion"] == next_focus[0]["candidate_selection_closure_criterion"]
    assert next_focus[0]["next_action"] == next_focus[0]["candidate_selection_repair_action"]
    assert payload["summary"]["candidate_selection_repair_rows"] == 1
    assert payload["summary"]["candidate_selection_repair_icaos"] == ["OPKC"]
    assert payload["summary"]["candidate_selection_repair_classes"] == {
        "candidate_bucket_mismatch_current": 1
    }
    assert payload["summary"]["candidate_selection_repair_actions"] == {
        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review": 1
    }
    assert (
        next_focus[0]["operator_decision_basis"]
        == "strategy_not_selected_by_current_candidate; market_status=market_not_pricing_candidate_yet; "
        "strict review waits until strategy bucket and current runner candidate bucket align; "
        "after bucket alignment, require core/market confirmation "
        "(strategy_core_not_ready,core_market_not_confirming_strategy,core_probability_too_low)"
    )


def test_quality_repair_board_carries_non_actionable_city_quarantine_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "EDDM",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "control_secondary_blockers": [
                        "signal_state_not_active",
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    ],
                    "effective_flow_blocker_class": "non_actionable_city_quarantine",
                    "strategy_bucket": 22,
                    "price_context_candidate_bucket": 31,
                    "price_context_primary_bucket": 30,
                    "price_context_strategy_alignment_bucket": 22,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "primary_fallback_mismatch",
                    "price_context_market_status": "candidate_not_quoted",
                    "price_context_bucket_delta": 9,
                    "price_context_primary_bucket_delta": 8,
                },
                {
                    "icao": "LIMC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "control_secondary_blockers": [
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    ],
                    "effective_flow_blocker_class": "non_actionable_paper_rehearsal_bucket_mismatch",
                    "strategy_bucket": 27,
                    "price_context_candidate_bucket": 34,
                    "price_context_primary_bucket": 33,
                    "price_context_strategy_alignment_bucket": 27,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "primary_fallback_mismatch",
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "price_context_bucket_delta": 7,
                    "price_context_primary_bucket_delta": 6,
                },
                {
                    "icao": "OPKC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "control_secondary_blockers": [
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    ],
                    "strategy_bucket": 36,
                    "price_context_candidate_bucket": 34,
                    "price_context_primary_bucket": 33,
                    "price_context_strategy_alignment_bucket": 36,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "strategy_above_candidate",
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "price_context_bucket_delta": -2,
                    "price_context_primary_bucket_delta": -3,
                },
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["icao"] == "OPKC"
    eddm = next(row for row in next_focus if row["icao"] == "EDDM")
    limc = next(row for row in next_focus if row["icao"] == "LIMC")
    assert eddm["effective_flow_blocker_class"] == "non_actionable_city_quarantine"
    assert "effective_flow_blocker_class=non_actionable_city_quarantine" in eddm["evidence"]
    assert limc["effective_flow_blocker_class"] == "non_actionable_paper_rehearsal_bucket_mismatch"


def test_quality_repair_board_next_action_keeps_p0_quality_focus_visible_with_current_frontier(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            {
                "priority": "P0",
                "icao": "KMIA",
                "brain_gaps": [
                    "source_advisory_watch",
                    "surface_too_broad",
                    "truth_miss:wrong_bucket",
                    "weather_variables_disagree_with_heating",
                ],
                "primary_repair": "repair_weather_variable_weighting_or_heating_path",
                "brain_verdict": "brain_uncertain",
                "runner_gap": 0.116,
                "surface_width": 4,
                "surface_concentration": "surface_broad",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.25,
                "cloud_signal": "clear_heating_support",
                "moisture_signal": "humid_heating_suppression",
                "wind_signal": "neutral_wind",
                "precip_signal": "no_precip_signal",
                "weather_source": "day_state_with_archive_fallback",
                "source_quality_grade": "C",
                "observation_trust_score": 0.59,
            }
        ],
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "RJTT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
                    "control_secondary_blockers": [
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                    ],
                    "strategy_bucket": 27,
                    "price_context_candidate_bucket": 28,
                    "price_context_primary_bucket": 27,
                    "price_context_strategy_alignment_bucket": 27,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "primary_fallback_mismatch",
                    "price_context_market_status": "market_watching_candidate",
                    "price_context_bucket_delta": 1,
                    "price_context_primary_bucket_delta": 0,
                    "telegram_row_state": "review_only",
                }
            ]
        },
    )

    summary = payload["summary"]
    assert summary["current_focus"]["icao"] == "RJTT"
    assert summary["top_quality_focus"]["icao"] == "KMIA"
    assert summary["quality_next_action"] == "repair_weather_variable_weighting_or_heating_path"
    assert summary["next_action"].startswith("current frontier: resolve primary-vs-runner")
    assert "top quality focus: P0 brain_gap_repair KMIA" in summary["next_action"]
    assert "no TG/live/risk promotion" in summary["top_quality_focus"]["closure_criterion"]
    assert "current surface metrics: runner_gap=0.116; surface_width=4; surface=surface_broad" in summary[
        "top_quality_focus"
    ]["closure_criterion"]
    assert "close when runner_gap >= 0.10 or surface_width <= 3/concentrated" in summary["top_quality_focus"][
        "closure_criterion"
    ]
    assert (
        "current weather metrics: weather_trust_verdict=weather_warns_against_bucket_chase; "
        "weather_impact=weather_neutral_or_mixed; weather_impact_score=-0.25"
    ) in summary["top_quality_focus"]["closure_criterion"]
    assert "cloud_signal=clear_heating_support" in summary["top_quality_focus"]["closure_criterion"]
    assert "moisture_signal=humid_heating_suppression" in summary["top_quality_focus"]["operator_decision_basis"]
    assert "observation_trust_score=0.59" in summary["top_quality_focus"]["operator_decision_basis"]


def test_quality_repair_board_marks_pending_truth_brain_gap_as_wait_state(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            {
                "priority": "P1",
                "icao": "RPLL",
                "brain_gaps": [
                    "pending_truth",
                    "runner_up_too_close",
                    "source_advisory_watch",
                    "surface_too_broad",
                ],
                "primary_repair": "validate_source_advisory_against_next_truth",
                "brain_verdict": "brain_uncertain",
                "runner_gap": 0.027285,
                "surface_concentration": "surface_neighbor_blur",
                "weather_trust_verdict": "supports_early_heating_path",
            }
        ],
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "RPLL")
    assert action["priority"] == "P1"
    assert action["truth_wait"] is True
    assert action["recommended_action"] == (
        "wait for closed truth row, then validate_source_advisory_against_next_truth"
    )
    assert action["next_action"] == action["recommended_action"]
    assert "closed truth row is available before calling the brain repair actionable" in action["closure_criterion"]
    assert "truth_wait=closed truth required before active repair" in action["operator_decision_basis"]
    assert action["telegram_sent"] == 0
    assert action["orders_sent"] == 0
    assert action["live_flags_changed"] is False
    assert action["risk_limits_changed"] is False


def test_quality_repair_board_carries_brain_gap_local_date(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            {
                "priority": "P1",
                "icao": "KSEA",
                "local_date": "2026-06-17",
                "brain_gaps": ["temperature_trace_missing"],
                "primary_repair": "restore_temperature_trace_before_bucket_judgment",
                "brain_verdict": "brain_uncertain",
                "runner_gap": 0.055401,
                "surface_concentration": "surface_neighbor_blur",
                "weather_trust_verdict": "late_weather_context_only",
            }
        ],
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KSEA")
    assert action["local_date"] == "2026-06-17"
    assert "late_weather_context_only" in action["operator_decision_basis"]


def test_quality_repair_board_keeps_clean_sample_monitoring_below_actionable_go_no_go(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        source_quality_execution_rows=[
            {
                "icao": "FACT",
                "city": "Cape Town",
                "repair_status": "collecting_clean_samples",
                "repair_lane": "advisory_conflict_validation",
                "priority": "P2",
                "action": "monitor_clean_samples",
                "action_detail": "collect required clean samples before money review",
                "runtime_source_grade": "B",
                "passport_source_grade": "B",
                "sample_blockers": [],
                "consecutive_pass": 2,
                "required_clean_samples": 6,
            }
        ],
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "RJTT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "strategy_bucket": 27,
                    "price_context_candidate_bucket": 28,
                    "price_context_primary_bucket": 27,
                    "price_context_market_status": "market_watching_candidate",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "RJTT"
    assert next_focus[0]["issue"] == "current:candidate_bucket_mismatch_current"
    assert ("source_quality_execution", "FACT") in [
        (row.get("domain"), row.get("icao")) for row in next_focus
    ]


def test_quality_repair_board_refines_after_fact_strict_review_gate_block(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "NZWN",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "late_hold",
                    "control_primary_blocker_class": "strict_review_gate_block",
                    "control_primary_next_action": "keep strict review blocked until a fresh row is available",
                    "diagnostic_blocker_subclass": "timing_after_fact_market_moved",
                    "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
                    "timing_allowed_failure_class": "after_fact_market_moved",
                    "timing_allowed_core_repair_class": "after_fact_market_moved_review_only",
                    "timing_allowed_next_repair": (
                        "keep after-fact row blocked; require a fresher/cheaper candidate before strict review"
                    ),
                    "strategy_bucket": 17,
                    "price_context_candidate_bucket": 15,
                    "price_context_primary_bucket": 14,
                    "price_context_strategy_alignment_bucket": 17,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "strategy_above_candidate",
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "price_context_bucket_delta": -2,
                    "price_context_primary_bucket_delta": -3,
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "NZWN"
    assert next_focus[0]["issue"] == "current:after_fact_market_moved"
    assert next_focus[0]["go_no_go_blocker_class"] == "after_fact_market_moved"
    assert next_focus[0]["timing_allowed_failure_class"] == "after_fact_market_moved"
    assert next_focus[0]["timing_allowed_core_repair_class"] == "after_fact_market_moved_review_only"
    assert (
        next_focus[0]["next_action"]
        == "keep after-fact row blocked; require a fresher/cheaper candidate before strict review"
    )
    assert (
        next_focus[0]["operator_decision_basis"]
        == "after_fact_market_moved; market_status=market_not_pricing_candidate_yet; "
        "keep strict review blocked until a fresher/cheaper candidate appears"
    )
    assert "timing_allowed_failure_class=after_fact_market_moved" in next_focus[0]["evidence"]
    assert "primary_blocker=strict_review_gate_block" not in next_focus[0]["operator_decision_basis"]


def test_quality_repair_board_explains_strict_review_gate_core_confirmation_block(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "RJTT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "strict_review_gate_block",
                    "control_primary_next_action": "repair upstream strategy/core confirmation before Telegram",
                    "control_secondary_blockers": [
                        "strategy_core_not_ready",
                        "core_market_not_confirming_strategy",
                        "core_probability_too_low",
                    ],
                    "strategy_bucket": 27,
                    "price_context_candidate_bucket": 27,
                    "price_context_primary_bucket": 26,
                    "price_context_strategy_alignment_bucket": 27,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "candidate_aligned",
                    "price_context_market_status": "market_watching_candidate",
                    "price_context_bucket_delta": 0,
                    "price_context_primary_bucket_delta": -1,
                    "preflip_candidate_core_confidence": "core_confidence_low",
                    "preflip_candidate_probability_method": "herbie_probability_surface",
                    "source_diagnostic_class": "source_advisory_conflict",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "RJTT"
    assert next_focus[0]["issue"] == "current:strict_review_gate_block"
    assert next_focus[0]["bucket_alignment_state"] == "strategy_matches_candidate"
    assert next_focus[0]["candidate_bucket_gap"] == 0
    assert next_focus[0]["preflip_candidate_core_confidence"] == "core_confidence_low"
    assert next_focus[0]["source_diagnostic_class"] == "source_advisory_conflict"
    assert (
        next_focus[0]["operator_decision_basis"]
        == "strict_review_gate_block; strategy_matches_candidate; market_status=market_watching_candidate; "
        "core_confidence=core_confidence_low; probability_method=herbie_probability_surface; "
        "source_diagnostic=source_advisory_conflict; require upstream strategy/core confirmation "
        "(strategy_core_not_ready,core_market_not_confirming_strategy,core_probability_too_low) before Telegram"
    )


def test_quality_repair_board_marks_secondary_bucket_context_for_model_quality_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "OEJN",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "too_early_preheat",
                    "control_primary_blocker_class": "timing_preheat_wait",
                    "control_primary_next_action": (
                        "wait for local entry window before treating probability/weather repairs as current blockers"
                    ),
                    "post_timing_primary_blocker_class": "model_quality_core_probability_market_confirmation_after_window",
                    "post_timing_primary_next_action": (
                        "refresh model/core probability quality first and recover core-vs-market confirmation "
                        "before treating the row as promotion-ready"
                    ),
                    "strategy_bucket": 38,
                    "price_context_candidate_bucket": 41,
                    "price_context_primary_bucket": 40,
                    "price_context_strategy_alignment_bucket": 38,
                    "price_context_candidate_bucket_source": "runner_next",
                    "price_context_candidate_bucket_link_status": "primary_fallback_mismatch",
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "preflip_candidate_core_confidence": "core_confidence_medium",
                    "preflip_candidate_probability_method": "herbie_probability_surface",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "OEJN"
    assert next_focus[0]["issue"] == "post_timing:model_quality_core_probability_market_confirmation_after_window"
    assert next_focus[0]["bucket_alignment_state"] == "strategy_not_selected_by_current_candidate"
    assert next_focus[0]["candidate_bucket_gap"] == 3
    assert next_focus[0]["preflip_candidate_core_confidence"] == "core_confidence_medium"
    assert next_focus[0]["preflip_candidate_probability_method"] == "herbie_probability_surface"
    assert (
        next_focus[0]["operator_decision_basis"]
        == "model/core confirmation first; core_confidence=core_confidence_medium; "
        "probability_method=herbie_probability_surface; market_status=market_not_pricing_candidate_yet; "
        "strategy_not_selected_by_current_candidate remains secondary but must be rechecked before promotion review"
    )
    assert next_focus[0]["parallel_repair_class"] == "bucket_alignment_gap_present"
    assert next_focus[0]["parallel_repair_next_action"] == (
        "after model/core confirmation improves, re-check strategy bucket alignment "
        "against the current runner candidate before promotion review"
    )
    assert next_focus[0]["closure_criterion"] == (
        "core probability quality is refreshed and core-vs-market confirmation supports the strategy after the window; "
        "core_confidence=core_confidence_medium; probability_method=herbie_probability_surface; "
        "bucket_alignment_state=strategy_not_selected_by_current_candidate; candidate_bucket_gap=3; "
        "market_status=market_not_pricing_candidate_yet; bucket alignment is rechecked before promotion review; "
        "otherwise keep the row review-only; no TG/live/risk promotion from this closure alone"
    )
    assert "bucket_alignment_state=strategy_not_selected_by_current_candidate" in next_focus[0]["evidence"]
    assert "candidate_bucket_gap=3" in next_focus[0]["evidence"]


def test_quality_repair_board_explains_fragile_core_probability_review_rows(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "OPKC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_preheat_wait",
                    "control_primary_next_action": "wait for local entry window before treating repairs as current blockers",
                    "post_timing_primary_blocker_class": "core_probability_fragile_review_after_window",
                    "post_timing_primary_next_action": (
                        "keep the row review-only until both core probability and weather trust strengthen after the window opens"
                    ),
                    "post_timing_secondary_blockers": [
                        "strategy_core_not_ready",
                        "fragile_weather_context",
                        "missing_candidate_bucket",
                        "core_probability_too_low",
                    ],
                    "strategy_bucket": 36,
                    "price_context_candidate_bucket": None,
                    "price_context_primary_bucket": 30,
                    "price_context_strategy_alignment_bucket": 36,
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "preflip_candidate_core_confidence": "core_watch_only",
                    "preflip_candidate_probability_method": "herbie_probability_surface",
                    "source_diagnostic_class": "source_advisory_conflict",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "OPKC"
    assert next_focus[0]["issue"] == "post_timing:core_probability_fragile_review_after_window"
    assert (
        next_focus[0]["operator_decision_basis"]
        == "core_probability_fragile_review_after_window; core_confidence=core_watch_only; "
        "probability_method=herbie_probability_surface; market_status=market_not_pricing_candidate_yet; "
        "source_diagnostic=source_advisory_conflict; candidate_bucket=missing; "
        "keep review-only until core probability and weather trust strengthen "
        "(strategy_core_not_ready,fragile_weather_context,missing_candidate_bucket,core_probability_too_low)"
    )


def test_quality_repair_board_explains_source_policy_shadow_wait_rows(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "FACT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_watch_only_wait",
                    "control_primary_next_action": "wait for a real local entry window before treating gaps as current",
                    "post_timing_primary_blocker_class": "source_policy_shadow_wait_after_window",
                    "post_timing_primary_next_action": "operator_review_source_preference_keep_tg_suppressed",
                    "post_timing_secondary_blockers": [
                        "source_preference_review_ready",
                        "strategy_core_not_ready",
                        "core_probability_too_low",
                        "missing_candidate_bucket",
                        "taf_conflict",
                        "taf_vs_observed_conflict",
                    ],
                    "strategy_bucket": 18,
                    "price_context_candidate_bucket": None,
                    "price_context_primary_bucket": 19,
                    "price_context_strategy_alignment_bucket": 18,
                    "price_context_market_status": "market_not_pricing_candidate_yet",
                    "preflip_candidate_core_confidence": "core_confidence_low",
                    "preflip_candidate_probability_method": "herbie_probability_surface",
                    "source_diagnostic_class": "source_advisory_conflict",
                    "source_repair_class": "source_advisory_shadow",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                }
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "FACT"
    assert next_focus[0]["issue"] == "post_timing:source_policy_shadow_wait_after_window"
    assert next_focus[0]["source_repair_class"] == "source_advisory_shadow"
    assert next_focus[0]["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert (
        next_focus[0]["operator_decision_basis"]
        == "source_policy_shadow_wait_after_window; source_diagnostic=source_advisory_conflict; "
        "source_repair=source_advisory_shadow; lane_exposure=strict_blocked_by_timing; "
        "core_confidence=core_confidence_low; market_status=market_not_pricing_candidate_yet; "
        "keep suppressed while collecting clean source samples "
        "(source_preference_review_ready,strategy_core_not_ready,core_probability_too_low,"
        "missing_candidate_bucket,taf_conflict,taf_vs_observed_conflict)"
    )


def test_quality_repair_board_explains_quote_missing_and_late_context_rows(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "EHAM",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_watch_only_wait",
                    "control_primary_next_action": "wait for a real local entry window",
                    "post_timing_primary_blocker_class": "strategy_above_candidate_quote_missing_after_window",
                    "post_timing_primary_next_action": (
                        "wait for a fresh entry window, then restore quote coverage for selected strategy-above-runner bucket before strict review"
                    ),
                    "strategy_bucket": 20,
                    "price_context_candidate_bucket": None,
                    "price_context_primary_bucket": 21,
                    "price_context_strategy_alignment_bucket": 20,
                    "price_context_market_status": "candidate_not_quoted",
                    "source_diagnostic_class": "source_advisory_conflict",
                },
                {
                    "icao": "EPWA",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_watch_only_wait",
                    "control_primary_next_action": "wait for a real local entry window",
                    "post_timing_primary_blocker_class": "strategy_not_selected_by_preflip_alignment",
                    "post_timing_primary_next_action": (
                        "do not repair this paper row first; preflip selected a different strategy bucket"
                    ),
                    "price_context_market_status": "no_candidate_bucket",
                },
                {
                    "icao": "KATL",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "late_hold",
                    "control_primary_blocker_class": "timing_after_fact_or_late_context",
                    "control_primary_next_action": (
                        "wait for a fresh in-window row; keep this row as after-fact or late-context learning only"
                    ),
                    "price_context_market_status": "candidate_not_quoted",
                    "source_diagnostic_class": "source_advisory_conflict",
                },
            ]
        },
    )

    by_icao = {
        row["icao"]: row
        for row in payload["summary"]["next_focus"]
        if row.get("domain") == "go_no_go_watch"
    }
    assert by_icao["EHAM"]["operator_decision_basis"] == (
        "strategy_above_candidate_quote_missing_after_window; market_status=candidate_not_quoted; "
        "source_diagnostic=source_advisory_conflict; wait for a fresh entry window and restore "
        "candidate quote/bucket coverage before strict review"
    )
    assert by_icao["EPWA"]["operator_decision_basis"] == (
        "strategy_not_selected_by_preflip_alignment; market_status=no_candidate_bucket; "
        "do not repair this paper row first because preflip selected a different strategy bucket"
    )
    assert by_icao["KATL"]["operator_decision_basis"] == (
        "timing_after_fact_or_late_context; market_status=candidate_not_quoted; "
        "source_diagnostic=source_advisory_conflict; not a current repair target; wait for a fresh in-window row"
    )
    assert by_icao["EHAM"]["closure_criterion"] == (
        "selected strategy/candidate bucket quote coverage exists in a fresh valid entry window before strict review; "
        "bucket_alignment_state=unknown; candidate_bucket_gap=None; market_status=candidate_not_quoted; "
        "otherwise keep the row review-only; no TG/live/risk promotion from this closure alone"
    )
    assert by_icao["EPWA"]["closure_criterion"] == (
        "a fresh in-window row selects the same strategy/candidate bucket before treating this as promotion-ready; "
        "bucket_alignment_state=unknown; candidate_bucket_gap=None; market_status=no_candidate_bucket; "
        "otherwise keep the row review-only; no TG/live/risk promotion from this closure alone"
    )
    assert by_icao["KATL"]["closure_criterion"] == (
        "a fresh valid local entry-window row replaces this late-context row; "
        "bucket_alignment_state=unknown; candidate_bucket_gap=None; market_status=candidate_not_quoted; "
        "otherwise keep the row review-only; no TG/live/risk promotion from this closure alone"
    )


def test_quality_repair_board_prioritizes_current_bucket_mismatch_over_late_rehearsal(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        go_no_go_summary={
            "current_money_lane_watchlist": [
                {
                    "icao": "EGLC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "watch_only",
                    "control_primary_blocker_class": "timing_preheat_wait",
                    "control_primary_next_action": "wait for local entry window before treating repairs as current blockers",
                    "post_timing_primary_blocker_class": "candidate_bucket_mismatch_late_or_historical",
                    "post_timing_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the selected candidate bucket before treating the row as promotion-ready"
                    ),
                    "strategy_bucket": 19,
                    "price_context_candidate_bucket": 26,
                },
                {
                    "icao": "RJTT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_timing_label": "entry_window",
                    "control_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "control_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "post_timing_primary_blocker_class": "candidate_bucket_mismatch_current",
                    "post_timing_primary_next_action": (
                        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                    ),
                    "strategy_bucket": 27,
                    "price_context_candidate_bucket": 28,
                },
            ]
        },
    )

    next_focus = payload["summary"]["next_focus"]
    assert next_focus[0]["domain"] == "go_no_go_watch"
    assert next_focus[0]["icao"] == "RJTT"
    assert next_focus[0]["issue"] == "current:candidate_bucket_mismatch_current"
    assert next_focus[1]["icao"] == "EGLC"
