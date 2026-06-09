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


def test_temperature_core_audit_board_computes_f_market_next_bucket(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(
        passport,
        {"rows": [{"icao": "KMIA", "city": "Miami", "market_unit": "F", "source_status": "contract_ok", "source_grade": "B"}]},
    )
    write_json(repair, {"rows": []})
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "KMIA": {
                "date": "2026-06-02",
                "day_max": 21.4,
                "last_day_state_info": {
                    "state": "BUILDING",
                    "time_of_day_phase": "morning",
                    "temperature_phase": "morning_build",
                    "hours_to_peak": 3.0,
                    "closeout_mode": False,
                },
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KMIA",
                "target_local_date": "2026-06-02",
                "timestamp_utc": "2026-06-02T13:00:00+00:00",
                "actual_temp_age_min": 5,
                "current_temp_c": 21.1,
                "day_max_c": 21.4,
                "predicted_max_c": 22.0,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
        generated_at_utc="2026-06-02T13:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["market_unit"] == "F"
    assert row["day_max_bucket"] == 71
    assert row["next_bucket"] == 72
    assert 1.4 < row["distance_to_next_bucket"] < 1.6
    assert row["core_verdict"] in {"watch", "paper"}
    assert row["money_allowed_by_this_report"] is False


def test_temperature_core_audit_board_blocks_source_repair_city(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(
        passport,
        {"rows": [{"icao": "SBGR", "city": "Sao Paulo", "market_unit": "C", "source_status": "contract_ok", "source_grade": "B"}]},
    )
    write_json(
        repair,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "sample_blockers": ["runtime_grade_not_AB"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 3,
                }
            ]
        },
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "SBGR": {
                "date": "2026-06-02",
                "day_max": 29.0,
                "last_day_state_info": {"state": "ACCELERATING", "temperature_phase": "afternoon_build", "hours_to_peak": 2.0},
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "SBGR",
                "target_local_date": "2026-06-02",
                "timestamp_utc": "2026-06-02T13:00:00+00:00",
                "actual_temp_age_min": 5,
                "current_temp_c": 29.0,
                "day_max_c": 29.0,
                "predicted_max_c": 30.0,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["core_verdict"] == "blocked_source"
    assert "source_repair:weak_runtime_source_repair" in row["core_blockers"]
    assert "source:runtime_grade_not_AB" in row["core_blockers"]
    assert payload["summary"]["source_blocked_icaos"] == ["SBGR"]


def test_temperature_core_audit_board_blocks_missing_trace(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "LIMC", "city": "Milan", "market_unit": "C", "source_status": "contract_ok", "source_grade": "B"}]})
    write_json(repair, {"rows": []})
    write_json(herbie, {"surfaces": []})
    write_json(day_state, {})
    write_jsonl(feature_log, [])

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["core_verdict"] == "blocked_missing_trace"
    assert "missing_thermal_trace" in row["core_blockers"]


def test_temperature_core_audit_board_bridges_fresh_day_state_metar_when_feature_trace_missing(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "HKO", "city": "Hong Kong", "market_unit": "C", "source_status": "contract_ok", "source_grade": "C"}]})
    write_json(repair, {"rows": []})
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "HKO": {
                "date": "2026-06-05",
                "day_max": 31.0,
                "day_max_time_local": "13:30",
                "last_good_metar_at": "2026-06-04T18:00:00+00:00",
                "last_good_metar": {
                    "temp_c": 30,
                    "temp_c_precise": 30.0,
                    "raw": "METAR VHHH 041800Z 21011KT 9999 FEW015 30/26 Q1003 NOSIG",
                },
                "last_day_state_info": {
                    "state": "PRE_SUNRISE",
                    "temperature_phase": "morning_build",
                    "time_of_day_phase": "late_night",
                    "hours_to_peak": 10.0,
                    "closeout_mode": False,
                },
            }
        },
    )
    write_jsonl(feature_log, [])

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
        generated_at_utc="2026-06-04T18:30:00+00:00",
    )

    row = payload["rows"][0]
    assert row["core_verdict"] == "watch"
    assert row["current_temp_c"] == 30.0
    assert row["day_max_bucket"] == 31
    assert row["thermal_trace_source"] == "day_state_metar"
    assert "missing_thermal_trace" not in row["core_blockers"]
    assert "missing_current_temp" not in row["core_blockers"]
    assert "note:temperature_trace_bridge:day_state_metar" in row["core_blockers"]
    assert "note:insufficient_thermal_trace" in row["core_blockers"]


def test_temperature_core_audit_board_keeps_source_warning_non_blocking(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "EPWA", "city": "Warsaw", "market_unit": "C", "source_status": "warning", "source_grade": "B"}]})
    write_json(repair, {"rows": []})
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "EPWA": {
                "date": "2026-06-02",
                "day_max": 23.0,
                "last_day_state_info": {
                    "state": "BUILDING",
                    "temperature_phase": "morning_build",
                    "hours_to_peak": 2.0,
                    "closeout_mode": False,
                },
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "EPWA",
                "target_local_date": "2026-06-02",
                "timestamp_utc": "2026-06-02T13:00:00+00:00",
                "actual_temp_age_min": 5,
                "current_temp_c": 23.0,
                "day_max_c": 23.0,
                "predicted_max_c": 24.0,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["core_verdict"] == "watch"
    assert "note:source_status:warning" in row["core_blockers"]
    assert payload["summary"]["source_blocked_icaos"] == []


def test_temperature_core_audit_board_uses_live_source_response_over_stale_passport_d(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    source_response = tmp_path / "source_response.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "KAUS", "city": "Austin", "market_unit": "F", "source_status": "contract_ok", "source_grade": "D"}]})
    write_json(repair, {"rows": []})
    write_json(
        source_response,
        {"rows": [{"icao": "KAUS", "status": "warning", "source_grade": "A", "issues": "nowcast_conflict_advisory|preview_blocked"}]},
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "KAUS": {
                "date": "2026-06-04",
                "day_max": 27.8,
                "last_day_state_info": {
                    "state": "ACCELERATING",
                    "time_of_day_phase": "late_morning",
                    "temperature_phase": "building",
                    "hours_to_peak": 2.0,
                    "closeout_mode": False,
                },
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KAUS",
                "target_local_date": "2026-06-04",
                "timestamp_utc": "2026-06-04T17:00:00+00:00",
                "actual_temp_age_min": 4,
                "current_temp_c": 27.7,
                "day_max_c": 27.8,
                "predicted_max_c": 28.5,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        source_response_json=source_response,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "A"
    assert row["passport_source_grade"] == "D"
    assert row["source_response_grade"] == "A"
    assert row["core_verdict"] != "blocked_source"
    assert "source_grade:D" not in row["core_blockers"]
    assert "note:source_issue:nowcast_conflict_advisory" in row["core_blockers"]
    assert payload["summary"]["source_blocked_icaos"] == []


def test_temperature_core_audit_board_keeps_live_source_grade_d_blocking(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    source_response = tmp_path / "source_response.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "KSFO", "city": "San Francisco", "market_unit": "F", "source_status": "contract_ok", "source_grade": "B"}]})
    write_json(repair, {"rows": []})
    write_json(
        source_response,
        {"rows": [{"icao": "KSFO", "status": "critical", "source_grade": "D", "issues": "weak_source_grade_D_live_block|preview_blocked"}]},
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "KSFO": {
                "date": "2026-06-04",
                "day_max": 18.2,
                "last_day_state_info": {
                    "state": "BUILDING",
                    "temperature_phase": "building",
                    "hours_to_peak": 3.0,
                    "closeout_mode": False,
                },
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KSFO",
                "target_local_date": "2026-06-04",
                "timestamp_utc": "2026-06-04T17:00:00+00:00",
                "actual_temp_age_min": 4,
                "current_temp_c": 18.0,
                "day_max_c": 18.2,
                "predicted_max_c": 19.0,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        source_response_json=source_response,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "D"
    assert row["passport_source_grade"] == "B"
    assert row["source_response_grade"] == "D"
    assert row["core_verdict"] == "blocked_source"
    assert "source_grade:D" in row["core_blockers"]
    assert payload["summary"]["source_blocked_icaos"] == ["KSFO"]


def test_temperature_core_audit_board_treats_grade_d_obs_support_as_brain_quality_note(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    repair = tmp_path / "repair.json"
    source_response = tmp_path / "source_response.json"
    herbie = tmp_path / "herbie.json"
    day_state = tmp_path / "day_state.json"
    feature_log = tmp_path / "features.jsonl"

    write_json(passport, {"rows": [{"icao": "KSEA", "city": "Seattle", "market_unit": "F", "source_status": "warning", "source_grade": "D"}]})
    write_json(repair, {"rows": []})
    write_json(
        source_response,
        {"rows": [{"icao": "KSEA", "status": "warning", "source_grade": "D", "issues": "weak_source_grade_D_obs_support_advisory|preview_blocked"}]},
    )
    write_json(herbie, {"surfaces": []})
    write_json(
        day_state,
        {
            "KSEA": {
                "date": "2026-06-04",
                "day_max": 16.0,
                "last_day_state_info": {
                    "state": "STALLING",
                    "temperature_phase": "morning_build",
                    "hours_to_peak": 2.0,
                    "closeout_mode": False,
                },
            }
        },
    )
    write_jsonl(
        feature_log,
        [
            {
                "icao": "KSEA",
                "target_local_date": "2026-06-04",
                "timestamp_utc": "2026-06-04T18:00:00+00:00",
                "actual_temp_age_min": 4,
                "current_temp_c": 15.5,
                "day_max_c": 16.0,
                "predicted_max_c": 16.5,
            }
        ],
    )

    payload = board.build_payload(
        city_passport_json=passport,
        source_repair_json=repair,
        source_response_json=source_response,
        herbie_prob_json=herbie,
        day_state_json=day_state,
        feature_log_jsonl=feature_log,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "C"
    assert row["source_response_grade"] == "D"
    assert row["core_verdict"] != "blocked_source"
    assert "source_grade:D" not in row["core_blockers"]
    assert "note:source_issue:weak_source_grade_D_obs_support_advisory" in row["core_blockers"]
    assert payload["summary"]["source_blocked_icaos"] == []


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
