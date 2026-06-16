from __future__ import annotations

from pathlib import Path

from scripts.source_runtime_repair_worklist import build_payload
from tests.source_runtime_repair_worklist_fixtures import empty, write_json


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
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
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
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"OPKC", "KBKF"},
    )

    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]
    assert payload["thresholds"]["cleared_to_watch_icaos"] == ["OPKC"]
    assert payload["thresholds"]["active_repair_icaos"] == ["KBKF"]


def test_runtime_worklist_reactivates_cleared_city_when_current_gate_is_hard_repair(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    clearance = tmp_path / "clearance.json"
    e = empty(tmp_path / "empty.json")
    write_json(response, {"rows": [{"icao": "OPKC", "status": "warning", "source_grade": "D", "issues": "weak_source_grade_D_live_block"}]})
    write_json(source, {"rows": [{"icao": "OPKC", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "effective_grade_hard_block",
                }
            ]
        },
    )
    write_json(clearance, {"rows": [{"icao": "OPKC", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=source_resolution,
        clearance_json=clearance,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"OPKC"},
    )

    row = payload["rows"][0]
    assert row["icao"] == "OPKC"
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert payload["thresholds"]["active_repair_icaos"] == ["OPKC"]


def test_runtime_worklist_drops_cleared_city_when_only_stale_hard_gate_remains(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    clearance = tmp_path / "clearance.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "RKPK",
                    "status": "warning",
                    "source_grade": "B",
                    "effective_brain_grade": "B",
                    "fastest_obs_age_min": 7,
                    "city_qc_age_min": 8,
                    "issues": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|stale_metar",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "RKPK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "RKPK",
                    "effective_brain_grade": "B",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "post_peak_closeout_repair",
                }
            ]
        },
    )
    write_json(clearance, {"rows": [{"icao": "RKPK", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=source_resolution,
        clearance_json=clearance,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"RKPK"},
    )

    assert payload["rows"] == []
    assert payload["thresholds"]["cleared_to_watch_icaos"] == ["RKPK"]
    assert payload["thresholds"]["active_repair_icaos"] == []


def test_runtime_worklist_includes_hard_source_city_outside_static_watchlist(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    clearance = tmp_path / "clearance.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles",
                    "status": "warning",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 7,
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "effective_grade_hard_block",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KLAX", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(clearance, {"rows": [{"icao": "KLAX", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=source_resolution,
        clearance_json=clearance,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos=set(),
    )

    row = next(row for row in payload["rows"] if row["icao"] == "KLAX")
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert "KLAX" in payload["thresholds"]["active_repair_icaos"]


def test_runtime_worklist_summary_separates_advisory_validation_from_true_runtime_repair(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "status": "warning",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                },
                {
                    "icao": "KBKF",
                    "status": "warning",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                },
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "source_preference_review_ready",
                },
                {
                    "icao": "KBKF",
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "effective_grade_hard_block",
                },
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {"icao": "LLBG", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
                {"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
            ]
        },
    )

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=source_resolution,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"LLBG", "KBKF"},
    )

    assert payload["summary"]["true_runtime_repair_icaos"] == ["KBKF"]
    assert payload["summary"]["advisory_validation_icaos"] == ["LLBG"]
    assert payload["thresholds"]["true_runtime_repair_icaos"] == ["KBKF"]
    assert payload["thresholds"]["advisory_validation_icaos"] == ["LLBG"]
