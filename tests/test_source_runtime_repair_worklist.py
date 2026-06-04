from __future__ import annotations

import json
from pathlib import Path

from scripts.source_runtime_repair_worklist import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"rows": []})
    return path


def test_runtime_worklist_marks_integrity_critical_city(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "status": "critical",
                    "source_grade": "B",
                    "issues": "city_qc_stale_over_90m",
                    "fastest_obs_age_min": 12,
                    "city_qc_age_min": 100,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        brain_drilldown_json=e,
        watch_icaos={"KBKF"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "integrity_critical_repair"
    assert row["priority"] == "P0"
    assert row["money_policy"].startswith("money blocked")
    assert "city_qc_age_min < 45m" in row["exit_criteria"]


def test_runtime_worklist_marks_weak_runtime_even_with_clean_passport(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    p0 = tmp_path / "p0.json"
    e = empty(tmp_path / "empty.json")
    write_json(response, {"rows": [{"icao": "SBGR", "source_grade": "D", "fastest_obs_age_min": 1436}]})
    write_json(source, {"rows": [{"icao": "SBGR", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(p0, {"rows": [{"icao": "SBGR", "runtime_source_grade": "D", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=p0,
        brain_drilldown_json=e,
        watch_icaos={"SBGR"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "stale_actual_repair"
    assert row["passport_source_grade"] == "B"
    assert row["runtime_source_grade"] == "D"
    assert "fastest_obs_age_min < 20m" in row["exit_criteria"]


def test_runtime_worklist_marks_p0_runtime_grade_without_stale_age(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    p0 = tmp_path / "p0.json"
    e = empty(tmp_path / "empty.json")
    write_json(source, {"rows": [{"icao": "OPKC", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(p0, {"rows": [{"icao": "OPKC", "runtime_source_grade": "D", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=e,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=p0,
        brain_drilldown_json=e,
        watch_icaos={"OPKC"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert "runtime/source_response source_grade is A/B" in row["exit_criteria"]


def test_runtime_worklist_marks_advisory_conflict_validation(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(response, {"rows": [{"icao": "KMIA", "status": "warning", "source_grade": "B", "issues": "nowcast_conflict_advisory"}]})
    write_json(source, {"rows": [{"icao": "KMIA", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        brain_drilldown_json=e,
        watch_icaos={"KMIA"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["priority"] == "P1"
    assert "advisory remains non-hard for repeated cycles" in row["exit_criteria"]


def test_runtime_worklist_allows_monitor_ok_for_clean_city(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(response, {"rows": [{"icao": "NZWN", "status": "warning", "source_grade": "B", "fastest_obs_age_min": 4}]})
    write_json(source, {"rows": [{"icao": "NZWN", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        brain_drilldown_json=e,
        watch_icaos={"NZWN"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "monitor_ok"
    assert payload["summary"]["monitor_ok"] == 1


def test_runtime_worklist_drops_cleared_city_from_active_repair_rows(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    clearance = tmp_path / "clearance.json"
    e = empty(tmp_path / "empty.json")
    write_json(response, {"rows": [{"icao": "OPKC", "status": "warning", "source_grade": "C", "fastest_obs_age_min": 2}]})
    write_json(source, {"rows": [{"icao": "OPKC", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(clearance, {"rows": [{"icao": "OPKC", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        clearance_json=clearance,
        brain_drilldown_json=e,
        watch_icaos={"OPKC", "KBKF"},
    )

    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]
    assert payload["thresholds"]["cleared_to_watch_icaos"] == ["OPKC"]
    assert payload["thresholds"]["active_repair_icaos"] == ["KBKF"]


def test_runtime_worklist_registers_weather_brain_source_block(tmp_path: Path) -> None:
    brain = tmp_path / "brain.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        brain,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "severity": "P1",
                    "diagnostic_lane": "source_blocks_brain",
                    "source_grade": "D",
                    "source_trust": "source_repair_required",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=e,
        source_passport_json=e,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        clearance_json=e,
        brain_drilldown_json=brain,
        watch_icaos=set(),
    )

    row = payload["rows"][0]
    assert row["icao"] == "FACT"
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert row["brain_source_grade"] == "D"
    assert payload["thresholds"]["brain_source_block_icaos"] == ["FACT"]
