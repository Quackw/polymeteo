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
