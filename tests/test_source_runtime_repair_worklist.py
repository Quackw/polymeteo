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
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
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
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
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
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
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
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KMIA"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["priority"] == "P1"
    assert "advisory remains non-hard for repeated cycles" in row["exit_criteria"]


def test_runtime_worklist_uses_normalized_conflict_resolution_board(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    e = empty(tmp_path / "empty.json")
    write_json(response, {"rows": [{"icao": "KLGA", "status": "warning", "source_grade": "D", "issues": "preview_blocked"}]})
    write_json(source, {"rows": [{"icao": "KLGA", "source_grade": "C", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KLGA",
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "candidate_conflict_can_be_sampled",
                }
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
        watch_icaos={"KLGA"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["effective_brain_grade"] == "C"
    assert row["source_conflict_class"] == "candidate_for_advisory_downgrade"
    assert row["brain_gate_recommendation"] == "advisory_watch"


def test_runtime_worklist_prefers_resolution_when_source_response_stays_harder(tmp_path: Path) -> None:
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
                    "effective_brain_grade": "D",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "effective_grade_hard_block",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 10,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "LLBG", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "effective_brain_grade": "C",
                    "conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "late_context_conflict_watch",
                }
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
        watch_icaos={"LLBG"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "monitor_ok"
    assert row["effective_brain_grade"] == "C"
    assert row["source_conflict_class"] == "late_context_conflict_watch"
    assert row["brain_gate_recommendation"] == "advisory_watch"


def test_runtime_worklist_keeps_late_context_conflict_watch_out_of_repair_lane(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    e = empty(tmp_path / "empty.json")
    write_json(response, {"rows": [{"icao": "RKPK", "status": "warning", "source_grade": "B", "issues": "late_context_conflict_advisory|preview_blocked"}]})
    write_json(source, {"rows": [{"icao": "RKPK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "RKPK",
                    "effective_brain_grade": "B",
                    "conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "late_context_conflict_watch",
                }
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
        watch_icaos={"RKPK"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "monitor_ok"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["source_conflict_class"] == "late_context_conflict_watch"


def test_runtime_worklist_downgrades_stale_p0_runtime_grade_when_fresh_advisory_response_exists(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    p0 = tmp_path / "p0.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "status": "warning",
                    "source_grade": "B",
                    "issues": "source_conflict|preview_blocked",
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 1,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "CYYZ", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(p0, {"rows": [{"icao": "CYYZ", "runtime_source_grade": "D", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=p0,
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"CYYZ"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["runtime_source_grade"] == "B"


def test_runtime_worklist_downgrades_obs_supported_grade_d_into_advisory_lane(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "status": "warning",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_obs_support_advisory|preview_blocked",
                    "fastest_obs_age_min": 2,
                    "city_qc_age_min": 3,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KATL", "source_grade": "C", "source_status": "contract_ok", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KATL"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["runtime_source_grade"] == "D"


def test_runtime_worklist_prefers_fresh_source_audit_over_stale_resolution(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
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
                    "brain_gate_reason": "late_context_conflict_watch",
                    "fastest_obs_age_min": 8,
                    "city_qc_age_min": 8,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "effective_grade_hard_block",
                }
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
        watch_icaos={"KBKF"},
    )

    row = payload["rows"][0]
    assert row["effective_brain_grade"] == "B"
    assert row["source_conflict_class"] == "late_context_conflict_watch"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["repair_lane"] == "monitor_ok"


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


def test_runtime_worklist_uses_weather_brain_specific_next_action_when_available(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    city = tmp_path / "city.json"
    source_resolution = tmp_path / "source_resolution.json"
    source_reliability = tmp_path / "source_reliability.json"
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
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "hard_source_diagnostic_class": "taf_missing",
                    "root_cause": "taf_missing",
                    "next_action": "restore_taf_or_record_explicit_multisource_bypass",
                    "recommended_action": "restore or confirm missing TAF context before strong candidate promotion",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KLAX", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "KLAX", "fastest_obs_age_min": 7}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=city,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=source_resolution,
        weather_brain_source_reliability_json=source_reliability,
        clearance_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KLAX"},
    )

    row = next(row for row in payload["rows"] if row["icao"] == "KLAX")
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert row["weather_brain_root_cause"] == "taf_missing"
    assert row["repair_checks"][0] == "restore or confirm missing TAF context before strong candidate promotion"
    assert row["next_action"] == "weak_runtime_source_repair: restore or confirm missing TAF context before strong candidate promotion"


def test_runtime_worklist_monitor_ok_still_carries_source_replay_next_action_when_present(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    source_reliability = tmp_path / "source_reliability.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles",
                    "status": "warning",
                    "source_grade": "C",
                    "effective_brain_grade": "C",
                    "source_conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "late_context_conflict_watch",
                    "issues": "late_context_conflict_advisory|medium_source_grade_C_advisory|preview_blocked",
                    "fastest_obs_age_min": 4,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KLAX", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "effective_brain_grade": "C",
                    "conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "late_context_conflict_watch",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "current_flow_block_type": "source_context_replay",
                    "hard_source_diagnostic_class": "taf_missing",
                    "root_cause": "taf_missing",
                    "next_action": "restore_taf_or_record_explicit_multisource_bypass",
                    "recommended_action": "restore or confirm missing TAF context before strong candidate promotion",
                }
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
        weather_brain_source_reliability_json=source_reliability,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KLAX"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "monitor_ok"
    assert row["repair_checks"][0] == "restore or confirm missing TAF context before strong candidate promotion"
    assert row["next_action"] == "monitor_ok: restore or confirm missing TAF context before strong candidate promotion"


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
        source_conflict_resolution_json=e,
        brain_drilldown_json=brain,
        brain_gap_json=e,
        watch_icaos=set(),
    )

    row = payload["rows"][0]
    assert row["icao"] == "FACT"
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert row["brain_source_grade"] == "D"
    assert payload["thresholds"]["brain_source_block_icaos"] == ["FACT"]


def test_runtime_worklist_registers_active_gap_source_conflict_outside_static_watchlist(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    gap = tmp_path / "gap.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "status": "warning",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 7,
                }
            ]
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "priority": "P1",
                    "brain_gaps": ["nowcast_or_source_conflict_blocks_brain", "runner_up_too_close"],
                    "primary_repair": "resolve_nowcast_or_source_conflict_before_bucket_judgment",
                    "source_trust": "low_or_watch_weather_trust",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=response,
        source_passport_json=e,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        clearance_json=e,
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=gap,
        watch_icaos=set(),
    )

    row = payload["rows"][0]
    assert row["icao"] == "EGLC"
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert row["runtime_source_grade"] == "D"
    assert payload["thresholds"]["brain_source_block_icaos"] == ["EGLC"]


def test_runtime_worklist_classifies_active_gap_with_source_response_conflict_as_advisory_validation(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    gap = tmp_path / "gap.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "status": "warning",
                    "source_grade": "C",
                    "issues": "medium_source_grade_C|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 1,
                    "city_qc_age_min": 9,
                }
            ]
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "priority": "P1",
                    "brain_gaps": ["nowcast_or_source_conflict_blocks_brain"],
                    "primary_repair": "resolve_nowcast_or_source_conflict_before_bucket_judgment",
                    "source_trust": "low_or_watch_weather_trust",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=response,
        source_passport_json=e,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        clearance_json=e,
        source_conflict_resolution_json=e,
        brain_drilldown_json=e,
        brain_gap_json=gap,
        watch_icaos=set(),
    )

    row = payload["rows"][0]
    assert row["icao"] == "EGLC"
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["priority"] == "P1"
