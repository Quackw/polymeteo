from __future__ import annotations

from pathlib import Path

from scripts import weather_brain_quality_repair_action_board as board
from tests.weather_brain_quality_repair_action_board_fixtures import build, write_json


def test_quality_repair_board_attaches_hard_source_context_to_brain_gap(tmp_path: Path) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "LLBG",
                    "brain_gaps": ["pending_truth", "taf_observed_source_divergence_blocks_brain"],
                    "primary_repair": "reconcile_taf_metar_wu_pws_against_active_bucket_truth",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.11129,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_context_watch",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "root_cause": "taf_observed_source_divergence",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_repair",
                    "source_replay_priority": "P1",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: resolve TAF and observed-source divergence "
                        "against active bucket truth before promotion"
                    ),
                    "resolution_class": "multi_source_replay_required",
                    "minimum_evidence_target": (
                        "TAF, METAR/WU/PWS, and active bucket agree or noisy source is explicitly deweighted by replay"
                    ),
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
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "LLBG")
    assert action["priority"] == "P0"
    assert action["source_drilldown_hard_context"] is True
    assert "source_hard_repair_required" in action["issue"]
    assert "resolution=multi_source_replay_required" in action["issue"]
    assert action["recommended_action"].startswith("weak_runtime_source_repair:")
    assert "source_drilldown_root=taf_observed_source_divergence" in action["evidence"]
    assert "source_replay_queue=hard_source_repair" in action["evidence"]
    assert "minimum_evidence=TAF, METAR/WU/PWS" in action["evidence"]
    assert "Telegram/live unchanged" in action["safety"]
    assert action["telegram_sent"] == 0
    assert action["orders_sent"] == 0
    assert action["live_flags_changed"] is False
    assert action["risk_limits_changed"] is False


def test_quality_repair_board_downgrades_source_gap_when_drilldown_says_watch_only(tmp_path: Path) -> None:
    payload = build(tmp_path)

    gap_action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "OEJN")
    assert gap_action["priority"] == "P1"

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
    write_json(
        calibration,
        {
            "executive_summary": {},
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "operational_status": "blocked",
                    "conflict_class": "hard_source_conflict",
                    "reliability_score": 70,
                    "effective_brain_grade": "D",
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P1",
                    "icao": "KBKF",
                    "brain_gaps": ["nowcast_or_source_conflict_blocks_brain", "pending_truth"],
                    "primary_repair": "resolve_nowcast_or_source_conflict_before_bucket_judgment",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.43,
                    "surface_concentration": "surface_concentrated",
                    "weather_trust_verdict": "late_weather_context_only",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 5}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "source_hard_repair_required": False,
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_queue": "timing_wait",
                    "root_cause": "late_context_conflict",
                    "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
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
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KBKF")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert "source_drilldown_watch_or_timing" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert "source_drilldown_root=late_context_conflict" in action["evidence"]
    source_action = next(row for row in payload["rows"] if row["domain"] == "source_reliability" and row["icao"] == "KBKF")
    assert source_action["priority"] == "P2"
    assert source_action["source_drilldown_downgrade"] is True
    drilldown_action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KBKF"
    )
    assert drilldown_action["priority"] == "P2"
    assert "source_drilldown_watch_or_timing" in drilldown_action["issue"]
    assert payload["summary"]["source_downgraded_gap_actions"] == 1
    assert payload["summary"]["source_downgraded_gap_action_icaos"] == ["KBKF"]


def test_quality_repair_board_downgrades_review_ready_hard_source_gap(tmp_path: Path) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "KBKF",
                    "brain_gaps": ["pending_truth", "taf_conflict_blocks_brain"],
                    "primary_repair": "resolve_taf_conflict_against_observed_heating_path",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.111988,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_context_watch",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_name": "wu",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "root_cause": "taf_conflict",
                    "hard_source_diagnostic_class": "observed_source_preference_review_ready",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_operator_review",
                    "source_replay_priority": "P1",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: replay daytime heating against overnight daymax before source promotion"
                    ),
                    "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                    "resolution_class": "source_preference_review_ready",
                    "minimum_evidence_target": (
                        "metar has durable observed-source support and matches the current TAF-vs-observed split"
                    ),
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
        generated_at_utc="2026-06-15T07:30:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KBKF")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_review_ready"] is True
    assert "source_drilldown_review_ready" in action["issue"]
    assert "resolution=source_preference_review_ready" in action["issue"]
    assert action["recommended_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert action["next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert "Telegram/live unchanged" in action["safety"]
    drilldown_action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KBKF"
    )
    assert drilldown_action["priority"] == "P2"
    assert drilldown_action["source_drilldown_review_ready"] is True
    assert payload["summary"]["source_downgraded_gap_action_icaos"] == ["KBKF"]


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


def test_quality_repair_board_hides_review_ready_watch_handoff_without_runtime_tail_row(tmp_path: Path) -> None:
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
                },
                {
                    "priority": "P2",
                    "icao": "CYYZ",
                    "brain_gaps": ["pending_truth"],
                    "primary_repair": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "brain_verdict": "brain_weather_watch",
                    "runner_gap": 0.05,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "late_weather_context_only",
                },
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
    write_json(source_runtime_tail, {"rows": []})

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
        generated_at_utc="2026-06-16T11:00:00+00:00",
    )

    next_focus_pairs = [(row["domain"], row["icao"]) for row in payload["summary"]["next_focus"]]
    assert ("source_reliability_drilldown", "KBKF") not in next_focus_pairs
    assert ("brain_gap_repair", "KBKF") not in next_focus_pairs
    assert ("source_reliability_drilldown", "CYYZ") in next_focus_pairs


def test_quality_repair_board_downgrades_timing_wait_hard_source_gap(tmp_path: Path) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "KSEA",
                    "brain_gaps": ["nowcast_or_source_conflict_blocks_brain", "pending_truth"],
                    "primary_repair": "resolve_nowcast_or_source_conflict_before_bucket_judgment",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.111988,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_context_watch",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KSEA",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "telegram_candidate_risk": "high",
                    "root_cause": "late_context_conflict",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_repair",
                    "source_replay_priority": "P1",
                    "city_timing_blocks_active_exposure": True,
                    "city_timing_status": "post_close_block",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: wait for fresh in-window context or repair stale observed support before promotion"
                    ),
                    "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "resolution_class": "timing_wait",
                    "minimum_evidence_target": "fresh in-window source row and non-defaulted price",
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
        generated_at_utc="2026-06-15T07:30:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KSEA")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_timing_wait"] is True
    assert "source_drilldown_timing_wait" in action["issue"]
    assert "resolution=timing_wait" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert action["next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    drilldown_action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KSEA"
    )
    assert drilldown_action["priority"] == "P2"
    assert drilldown_action["source_drilldown_timing_wait"] is True
    assert payload["summary"]["source_downgraded_gap_action_icaos"] == ["KSEA"]


def test_quality_repair_board_downgrades_gate_policy_suppressed_hard_source_gap(
    tmp_path: Path,
) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "NZWN",
                    "brain_gaps": ["nowcast_or_source_conflict_blocks_brain", "pending_truth"],
                    "primary_repair": "resolve_nowcast_or_source_conflict_before_bucket_judgment",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.387064,
                    "surface_concentration": "surface_concentrated",
                    "weather_trust_verdict": "weather_warns_against_bucket_chase",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "NZWN",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "root_cause": "nowcast_conflict",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_repair",
                    "source_replay_priority": "P1",
                    "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                    "city_timing_blocks_active_exposure": False,
                    "city_timing_status": "sniper_window_watch",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: wait for fresh in-window context or repair stale observed support before promotion"
                    ),
                    "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
                    "resolution_class": "observed_source_split_replay_required",
                    "minimum_evidence_target": "METAR/WU/PWS split replay chooses or deweights the noisy source before strict/TG review",
                    "reliability_score": 77,
                    "source_truth_usable_hit_rate": 0.5623,
                    "settlement_status": "settlement_match",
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
        generated_at_utc="2026-06-16T09:00:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "NZWN")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_timing_wait"] is True
    assert "source_drilldown_timing_wait" in action["issue"]
    assert action["recommended_action"] == "replay_observed_source_split_against_bucket_truth"
    drilldown_action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "NZWN"
    )
    assert drilldown_action["priority"] == "P2"


def test_quality_repair_board_downgrades_temperature_trace_gap_when_source_drilldown_is_timing_wait(
    tmp_path: Path,
) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P1",
                    "icao": "KAUS",
                    "brain_gaps": ["pending_truth", "temperature_trace_missing"],
                    "primary_repair": "restore_temperature_trace_before_bucket_judgment",
                    "brain_verdict": "brain_uncertain",
                    "runner_gap": 0.168084,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_warns_against_bucket_chase",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KAUS",
                    "operational_status": "conditional",
                    "telegram_candidate_risk": "high",
                    "root_cause": "late_context_conflict_watch",
                    "source_hard_repair_required": False,
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "city_timing_blocks_active_exposure": True,
                    "city_timing_status": "preheat_wait",
                    "resolution_class": "timing_wait",
                    "next_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
                    "minimum_evidence_target": "fresh in-window source row and non-defaulted price",
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_queue": "timing_wait",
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
        generated_at_utc="2026-06-15T07:30:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KAUS")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_timing_wait"] is True
    assert "source_drilldown_timing_wait" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert action["next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
