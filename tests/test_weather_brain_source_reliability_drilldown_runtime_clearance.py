from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_source_reliability_drilldown_board as board


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_build_payload_keeps_runtime_repair_holdout_visible_without_calibration_candidate(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "fastest_obs_age_min": 5.0,
                    "effective_brain_grade": "D",
                    "issues": "preview_blocked",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "weak_runtime_source_repair",
                    "repair_status": "still_blocked",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "hard_source_conflict",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                    "next_action": "collect fresh runtime sample before reconsidering source trust",
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "hard_source_conflict",
                    "hard_source_live_blocked": False,
                    "issues": ["preview_blocked", "source_conflict"],
                    "next_action": "brain_source_block_registration: register weather brain source block in runtime repair worklist",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "clearance_verdict": "hold_repair",
                    "clearance_blockers": ["runtime_not_fresh_enough", "runtime_grade_not_AB"],
                    "next_action": "repair source/runtime before clearing",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=empty_rows,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "SBGR")
    assert row["operational_status"] == "blocked"
    assert row["source_hard_repair_required"] is True
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["current_flow_block_type"] == "hard_source_background_repair"
    assert row["runtime_repair_lane"] == "weak_runtime_source_repair"
    assert row["runtime_repair_status"] == "still_blocked"
    assert row["runtime_repair_priority"] == "P1"
    assert row["runtime_repair_clearance_verdict"] == "hold_repair"
    assert row["runtime_repair_blockers"] == ["runtime_not_fresh_enough", "runtime_grade_not_AB"]
    assert row["runtime_repair_next_action"] == "collect fresh runtime sample before reconsidering source trust"
    assert row["next_action"] == "collect fresh runtime sample before reconsidering source trust"


def test_build_payload_strips_repair_lane_prefix_from_runtime_repair_next_action(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 3.0,
                    "issues": "preview_blocked",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 3.0,
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "sample_blockers": [],
                    "next_action": "advisory_conflict_validation: replay daytime heating against overnight daymax before source promotion",
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 3.0,
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "next_action": "advisory_conflict_validation: advisory_conflict_validation: replay daytime heating against overnight daymax before source promotion",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "clearance_verdict": "continue_sampling",
                    "clearance_blockers": [],
                    "next_action": "",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=empty_rows,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "ZGSZ")
    assert row["runtime_repair_next_action"] == "replay daytime heating against overnight daymax before source promotion"
    assert row["next_action"] == "replay daytime heating against overnight daymax before source promotion"


def test_build_payload_strips_human_readable_repair_lane_prefix_from_runtime_repair_next_action(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 3.0,
                    "issues": "preview_blocked",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 3.0,
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "sample_blockers": [],
                    "next_action": "advisory conflict validation: replay daytime heating against overnight daymax before source promotion",
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 3.0,
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "next_action": "advisory conflict validation: advisory conflict validation: replay daytime heating against overnight daymax before source promotion",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen 🇨🇳",
                    "clearance_verdict": "continue_sampling",
                    "clearance_blockers": [],
                    "next_action": "",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=empty_rows,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "ZGSZ")
    assert row["runtime_repair_next_action"] == "replay daytime heating against overnight daymax before source promotion"
    assert row["next_action"] == "replay daytime heating against overnight daymax before source promotion"


def test_build_payload_marks_runtime_hold_without_active_lane_as_background_runtime_repair(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "fastest_obs_age_min": 5.0,
                    "effective_brain_grade": "D",
                    "issues": "preview_blocked",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "brain_source_block_registration",
                    "repair_status": "still_blocked",
                    "priority": "P2",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "brain_source_block_registration",
                    "priority": "P2",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "D",
                    "next_action": "brain_source_block_registration: register weather brain source block in runtime repair worklist",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "clearance_verdict": "hold_repair",
                    "clearance_blockers": ["runtime_not_fresh_enough", "runtime_grade_not_AB"],
                    "next_action": "repair source/runtime before clearing",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=empty_rows,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "SBGR")
    assert row["source_hard_repair_required"] is False
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["current_flow_block_type"] == "runtime_source_background_repair"
    assert row["next_action"] == "register weather brain source block in runtime repair worklist"
    assert payload["summary"]["background_runtime_source_repair_icaos"] == ["SBGR"]
    assert payload["summary"]["runtime_repair_active_icaos"] == ["SBGR"]
    assert payload["summary"]["runtime_repair_hold_icaos"] == ["SBGR"]
    assert payload["summary"]["runtime_repair_sampling_icaos"] == []
    assert payload["summary"]["runtime_repair_ready_to_clear_icaos"] == []
    assert payload["summary"]["runtime_repair_watch_scope_icaos"] == []


def test_build_payload_downgrades_advisory_sampling_from_hard_source_background_repair(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver 🇺🇸",
                    "operational_status": "noisy",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "effective_brain_grade": "C",
                    "issues": "preview_blocked",
                    "fastest_obs_age_min": 3.0,
                }
            ]
        },
    )
    conflict = write_json(
        tmp_path / "conflict.json",
        {"rows": [{"icao": "KBKF", "conflict_class": "observed_source_preference_conflict", "brain_gate_recommendation": "advisory_watch"}]},
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver 🇺🇸",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "C",
                    "sample_blockers": [],
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver 🇺🇸",
                    "repair_lane": "advisory_conflict_validation",
                    "priority": "P1",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "observed_source_preference_conflict",
                    "next_action": "collect advisory-clean samples",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver 🇺🇸",
                    "clearance_verdict": "continue_sampling",
                    "clearance_blockers": [],
                    "next_action": "keep collecting clean samples until required threshold",
                }
            ]
        },
    )

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "KBKF")
    assert row["operational_status"] == "conditional"
    assert row["source_hard_repair_required"] is False
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["current_flow_block_type"] == "runtime_source_background_repair"
    assert row["runtime_repair_lane"] == "advisory_conflict_validation"
    assert row["runtime_repair_status"] == "collecting_clean_samples"
    assert row["runtime_repair_clearance_verdict"] == "continue_sampling"
    assert row["runtime_repair_blockers"] == []
    assert payload["summary"]["runtime_repair_active_icaos"] == ["KBKF"]
    assert payload["summary"]["runtime_repair_hold_icaos"] == []
    assert payload["summary"]["runtime_repair_sampling_icaos"] == ["KBKF"]
    assert payload["summary"]["runtime_repair_watch_scope_icaos"] == []


def test_build_payload_downgrades_stale_snapshot_hard_source_after_runtime_clearance(tmp_path: Path) -> None:
    calibration = write_json(
        tmp_path / "calibration.json",
        {
            "source_scoring_table": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "effective_grade": "D",
                }
            ],
            "city_trust_matrix": [{"icao": "SBGR", "telegram_candidate_risk": "high"}],
        },
    )
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "status": "warning",
                    "source_grade": "C",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "late_context_conflict_watch",
                    "issues": "late_context_conflict_advisory|preview_blocked",
                    "source_flags": "nowcast_conflict|stale_metar",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5.0,
                    "metar_age_min": 30.0,
                    "wu_age_min": 5.0,
                }
            ]
        },
    )
    conflict = write_json(
        tmp_path / "conflict.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                }
            ]
        },
    )
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "monitor_ok",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                }
            ]
        },
    )
    worklist = write_json(
        tmp_path / "worklist.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "repair_lane": "monitor_ok",
                    "priority": "P2",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 5.0,
                    "source_conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "issues": ["late_context_conflict_advisory", "preview_blocked"],
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo 🇧🇷",
                    "clearance_verdict": "clear_to_watch",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=worklist,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    row = next(row for row in payload["rows"] if row["icao"] == "SBGR")
    assert row["operational_status"] == "conditional"
    assert row["source_hard_repair_required"] is False
    assert row["source_alert_scope"] == "watch_or_advisory_no_hard_source"
    assert row["current_flow_block_type"] == "timing_or_truth_wait"
    assert row["promotion_block_type"] == "timing_or_late_context_wait"
    assert payload["summary"]["runtime_repair_active_icaos"] == []
    assert payload["summary"]["runtime_repair_hold_icaos"] == []
    assert payload["summary"]["runtime_repair_sampling_icaos"] == []
    assert payload["summary"]["runtime_repair_ready_to_clear_icaos"] == ["SBGR"]
    assert payload["summary"]["runtime_repair_watch_scope_icaos"] == ["SBGR"]


def test_build_payload_uses_clearance_and_conflict_board_to_override_stale_response_hard_source(tmp_path: Path) -> None:
    calibration = write_json(tmp_path / "calibration.json", {"source_scoring_table": [], "city_trust_matrix": []})
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles 🇺🇸",
                    "status": "warning",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                }
            ]
        },
    )
    conflict = write_json(
        tmp_path / "conflict.json",
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "status": "warning",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "conflict_class": "advisory_nowcast_conflict",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles 🇺🇸",
                    "clearance_verdict": "clear_to_watch",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=empty_rows,
        source_repair_worklist_json=empty_rows,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    assert not any(row["icao"] == "KLAX" for row in payload["rows"])


def test_build_payload_skips_stale_hard_source_candidate_after_clear_to_watch_without_active_runtime_repair(tmp_path: Path) -> None:
    calibration = write_json(
        tmp_path / "calibration.json",
        {
            "source_scoring_table": [
                {
                    "icao": "KATL",
                    "city": "Atlanta / Hartsfield-Jackson 🇺🇸",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "effective_grade": "D",
                }
            ],
            "city_trust_matrix": [{"icao": "KATL", "telegram_candidate_risk": "high"}],
        },
    )
    response = write_json(
        tmp_path / "response.json",
        {
            "rows": [
                {
                    "icao": "KATL",
                    "city": "Atlanta / Hartsfield-Jackson 🇺🇸",
                    "status": "warning",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 6.0,
                }
            ]
        },
    )
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "KATL",
                    "city": "Atlanta / Hartsfield-Jackson 🇺🇸",
                    "repair_lane": "monitor_ok",
                    "repair_status": "cleared_persisted",
                    "priority": "P2",
                    "runtime_source_grade": "B",
                    "effective_brain_grade": "B",
                    "fastest_obs_age_min": 6.0,
                }
            ]
        },
    )
    clearance = write_json(
        tmp_path / "clearance.json",
        {
            "rows": [
                {
                    "icao": "KATL",
                    "city": "Atlanta / Hartsfield-Jackson 🇺🇸",
                    "repair_lane": "monitor_ok",
                    "repair_status": "cleared_persisted",
                    "clearance_verdict": "clear_to_watch",
                    "clearance_blockers": [],
                    "next_action": "already cleared from source repair; keep normal watch/shadow only",
                }
            ]
        },
    )
    empty_rows = write_json(tmp_path / "empty_rows.json", {"rows": []})

    payload = board.build_payload(
        calibration_json=calibration,
        source_response_json=response,
        source_conflict_json=empty_rows,
        source_truth_json=empty_rows,
        settlement_json=empty_rows,
        tg_blocker_json=empty_rows,
        intraday_replay_json=empty_rows,
        paper_sim_json=empty_rows,
        strict_signal_json=empty_rows,
        city_timing_json=empty_rows,
        source_repair_progress_json=progress,
        source_repair_worklist_json=empty_rows,
        source_repair_clearance_json=clearance,
        source_registry_json=empty_rows,
        positioning_csv=tmp_path / "positioning.csv",
        city_status_csv=tmp_path / "city_status.csv",
        readiness_csv=tmp_path / "readiness.csv",
        promotion_review_csv=tmp_path / "promotion.csv",
        maturity_report_csv=tmp_path / "maturity.csv",
        source_split_journal_json=tmp_path / "journal.json",
    )

    assert not any(row["icao"] == "KATL" for row in payload["rows"])
