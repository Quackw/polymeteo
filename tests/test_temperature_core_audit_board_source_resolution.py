from __future__ import annotations

import json
from pathlib import Path

from scripts import temperature_core_audit_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def test_temperature_core_audit_board_uses_conflict_resolution_board_metadata(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    source_response = tmp_path / "source_response.json"
    source_resolution = tmp_path / "source_resolution.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "KLGA", "city": "New York", "market_unit": "F", "source_status": "warning", "source_grade": "D"}]})
    write_json(repair, {"rows": []})
    write_json(source_response, {"rows": [{"icao": "KLGA", "status": "warning", "source_grade": "D", "issues": "preview_blocked"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KLGA",
                    "source_role": "weather_fact_primary",
                    "primary_observed_source": "metar",
                    "settlement_reference_source": "market_station",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_confidence_cap": 58,
                    "brain_gate_reason": "candidate_for_advisory_downgrade",
                    "settlement_detached": True,
                    "brain_truth_domain": "weather_physics"
                }
            ]
        },
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "KLGA": {
                "date": "2026-06-05",
                "day_max": 32.0,
                "last_day_state_info": {"state": "BUILDING", "temperature_phase": "building", "hours_to_peak": 2.0, "closeout_mode": False},
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KLGA",
                "target_local_date": "2026-06-05",
                "timestamp_utc": "2026-06-05T16:00:00+00:00",
                "actual_temp_age_min": 3,
                "current_temp_c": 31.5,
                "day_max_c": 32.0,
                "predicted_max_c": 32.8,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        source_response_json=source_response,
        source_conflict_resolution_json=source_resolution,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "C"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["source_role"] == "weather_fact_primary"
    assert row["core_verdict"] != "blocked_source"
    assert "source_grade:D" not in row["core_blockers"]
    assert "note:source_conflict_class:candidate_for_advisory_downgrade" in row["core_blockers"]


def test_temperature_core_audit_board_ignores_stale_repair_lane_when_normalized_gate_is_advisory(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    source_response = tmp_path / "source_response.json"
    source_resolution = tmp_path / "source_resolution.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "KLGA", "city": "New York", "market_unit": "F", "source_status": "warning", "source_grade": "D"}]})
    write_json(
        repair,
        {
            "rows": [
                {
                    "icao": "KLGA",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "sample_blockers": ["runtime_grade_not_AB"],
                }
            ]
        },
    )
    write_json(source_response, {"rows": [{"icao": "KLGA", "status": "warning", "source_grade": "D", "issues": "weak_source_grade_D_obs_support_advisory|preview_blocked"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KLGA",
                    "source_role": "weather_fact_primary",
                    "primary_observed_source": "metar",
                    "settlement_reference_source": "market_station",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_confidence_cap": 58,
                    "brain_gate_reason": "candidate_for_advisory_downgrade",
                    "settlement_detached": True,
                    "brain_truth_domain": "weather_physics",
                }
            ]
        },
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "KLGA": {
                "date": "2026-06-05",
                "day_max": 32.0,
                "last_day_state_info": {"state": "BUILDING", "temperature_phase": "building", "hours_to_peak": 2.0, "closeout_mode": False},
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KLGA",
                "target_local_date": "2026-06-05",
                "timestamp_utc": "2026-06-05T16:00:00+00:00",
                "actual_temp_age_min": 3,
                "current_temp_c": 31.5,
                "day_max_c": 32.0,
                "predicted_max_c": 32.8,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        source_response_json=source_response,
        source_conflict_resolution_json=source_resolution,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "C"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["core_verdict"] != "blocked_source"
    assert "source_repair:weak_runtime_source_repair" not in row["core_blockers"]
    assert "note:source_repair_stale:weak_runtime_source_repair" in row["core_blockers"]


def test_temperature_core_audit_board_prefers_resolution_when_source_response_stays_harder(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    source_response = tmp_path / "source_response.json"
    source_resolution = tmp_path / "source_resolution.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "LLBG", "city": "Tel Aviv", "market_unit": "C", "source_status": "warning", "source_grade": "D"}]})
    write_json(
        repair,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "sample_blockers": ["runtime_grade_not_AB", "stale_or_weak_issue_still_present"],
                }
            ]
        },
    )
    write_json(
        source_response,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "status": "warning",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_confidence_cap": 20,
                    "brain_gate_reason": "effective_grade_hard_block",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "source_role": "weather_fact_primary",
                    "primary_observed_source": "wu",
                    "settlement_reference_source": "wu",
                    "conflict_class": "late_context_conflict_watch",
                    "effective_brain_grade": "C",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_confidence_cap": 48,
                    "brain_gate_reason": "late_context_conflict_watch",
                    "settlement_detached": True,
                    "brain_truth_domain": "weather_physics",
                }
            ]
        },
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "LLBG": {
                "date": "2026-06-06",
                "day_max": 31.0,
                "last_day_state_info": {"state": "PEAK_LOCKED", "temperature_phase": "past_peak", "hours_to_peak": 0.0, "closeout_mode": True},
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "LLBG",
                "target_local_date": "2026-06-06",
                "timestamp_utc": "2026-06-06T15:00:00+00:00",
                "actual_temp_age_min": 3,
                "current_temp_c": 30.8,
                "day_max_c": 31.0,
                "predicted_max_c": 31.2,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        source_response_json=source_response,
        source_conflict_resolution_json=source_resolution,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "C"
    assert row["source_conflict_class"] == "late_context_conflict_watch"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["brain_gate_reason"] == "late_context_conflict_watch"
    assert row["core_verdict"] == "blocked_late"
    assert "source_grade:D" not in row["core_blockers"]
    assert "source_repair:weak_runtime_source_repair" not in row["core_blockers"]
    assert "note:source_repair_stale:weak_runtime_source_repair" in row["core_blockers"]
    assert "note:source_conflict_class:late_context_conflict_watch" in row["core_blockers"]


def test_temperature_core_audit_board_prefers_fresh_source_response_metadata_over_stale_resolution(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    source_response = tmp_path / "source_response.json"
    source_resolution = tmp_path / "source_resolution.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "KBKF", "city": "Denver", "market_unit": "F", "source_status": "warning", "source_grade": "D"}]})
    write_json(repair, {"rows": []})
    write_json(
        source_response,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "status": "warning",
                    "source_grade": "B",
                    "issues": "late_context_conflict_advisory|preview_blocked",
                    "source_conflict_class": "late_context_conflict_watch",
                    "effective_brain_grade": "B",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_confidence_cap": 48,
                    "brain_gate_reason": "late_context_conflict_watch",
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_role": "weather_fact_primary",
                    "primary_observed_source": "metar",
                    "settlement_reference_source": "market_station",
                    "conflict_class": "hard_source_conflict",
                    "effective_brain_grade": "D",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_confidence_cap": 20,
                    "brain_gate_reason": "effective_grade_hard_block",
                    "settlement_detached": True,
                    "brain_truth_domain": "weather_physics",
                }
            ]
        },
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "KBKF": {
                "date": "2026-06-06",
                "day_max": 22.0,
                "last_day_state_info": {"state": "BUILDING", "temperature_phase": "morning_build", "hours_to_peak": 2.0, "closeout_mode": False},
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KBKF",
                "target_local_date": "2026-06-06",
                "timestamp_utc": "2026-06-06T14:00:00+00:00",
                "actual_temp_age_min": 3,
                "current_temp_c": 21.5,
                "day_max_c": 22.0,
                "predicted_max_c": 23.0,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        source_response_json=source_response,
        source_conflict_resolution_json=source_resolution,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "B"
    assert row["source_conflict_class"] == "late_context_conflict_watch"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["core_verdict"] != "blocked_source"
    assert "source_grade:D" not in row["core_blockers"]
