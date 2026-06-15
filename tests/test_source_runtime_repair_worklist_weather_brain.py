from __future__ import annotations

from pathlib import Path

from scripts.source_runtime_repair_worklist import build_payload
from tests.source_runtime_repair_worklist_fixtures import empty, write_json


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
