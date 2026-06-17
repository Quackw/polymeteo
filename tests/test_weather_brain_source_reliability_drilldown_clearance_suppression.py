from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_source_reliability_drilldown_board as board


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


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
