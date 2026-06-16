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


