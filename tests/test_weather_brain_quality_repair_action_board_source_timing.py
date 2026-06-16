from __future__ import annotations

from pathlib import Path

from scripts import weather_brain_quality_repair_action_board as board
from tests.weather_brain_quality_repair_action_board_fixtures import build, write_json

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
