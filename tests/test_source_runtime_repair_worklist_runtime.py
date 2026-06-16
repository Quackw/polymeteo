from __future__ import annotations

from pathlib import Path

from scripts.source_runtime_repair_worklist import build_payload
from tests.source_runtime_repair_worklist_fixtures import empty, write_json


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
        weather_brain_source_reliability_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KMIA"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["priority"] == "P2"
    assert "advisory remains non-hard for repeated cycles" in row["exit_criteria"]


def test_runtime_worklist_downgrades_grade_d_obs_support_advisory_to_advisory_lane(tmp_path: Path) -> None:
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
                    "effective_brain_grade": "C",
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "candidate_for_advisory_downgrade",
                    "issues": "weak_source_grade_D_obs_support_advisory|nowcast_conflict_advisory|preview_blocked",
                    "fastest_obs_age_min": 4,
                    "city_qc_age_min": 5,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KATL", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=e,
        weather_brain_source_reliability_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KATL"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["priority"] == "P2"
    assert row["effective_brain_grade"] == "C"
    assert row["brain_gate_recommendation"] == "advisory_watch"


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


def test_runtime_worklist_surfaces_stale_upstream_inputs_in_summary(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    city = tmp_path / "city.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "generated_at_utc": "2026-06-01T00:00:00+00:00",
            "rows": [{"icao": "KBKF", "status": "warning", "source_grade": "B", "fastest_obs_age_min": 5}],
        },
    )
    write_json(
        source,
        {
            "generated_at_utc": "2026-06-01T00:00:00+00:00",
            "rows": [{"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}],
        },
    )
    write_json(
        city,
        {
            "generated_at_utc": "2026-06-01T00:00:00+00:00",
            "rows": [{"icao": "KBKF", "fastest_obs_age_min": 5}],
        },
    )

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=city,
        hard_source_json=e,
        p0_json=e,
        clearance_json=e,
        source_conflict_resolution_json=e,
        weather_brain_source_reliability_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KBKF"},
        generated_at_utc="2026-06-16T12:00:00+00:00",
    )

    summary = payload["summary"]
    freshness = payload["thresholds"]["artifact_freshness"]
    assert summary["snapshot_status"] == "stale"
    assert summary["stale_upstream_inputs"] == [
        "city_passport_matrix",
        "source_passport_backfill",
        "source_response_integrity_audit",
    ]
    assert freshness["source_response_integrity_audit"]["status"] == "stale"
    assert freshness["city_passport_matrix"]["status"] == "stale"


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
        weather_brain_source_reliability_json=e,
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
        weather_brain_source_reliability_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KBKF"},
    )

    row = payload["rows"][0]
    assert row["effective_brain_grade"] == "B"
    assert row["source_conflict_class"] == "late_context_conflict_watch"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["repair_lane"] == "monitor_ok"


def test_runtime_worklist_drops_stale_hard_issue_artifacts_after_monitor_downgrade(tmp_path: Path) -> None:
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
                    "icao": "KATL",
                    "status": "warning",
                    "source_grade": "B",
                    "effective_brain_grade": "B",
                    "source_conflict_class": "late_context_conflict_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "late_context_conflict_watch",
                    "issues": "late_context_conflict_advisory|preview_blocked",
                    "source_flags": "consensus_sparse_support|nowcast_conflict|taf_missing",
                    "fastest_obs_age_min": 6,
                    "city_qc_age_min": 8,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KATL", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "effective_brain_grade": "B",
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
                    "icao": "KATL",
                    "source_issues": "source_conflict|weak_source_grade_D_live_block|preview_blocked",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_missing",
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
        watch_icaos={"KATL"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "monitor_ok"
    assert row["issues"] == ["late_context_conflict_advisory", "preview_blocked"]
    assert row["source_flags"] == ["consensus_sparse_support", "nowcast_conflict", "taf_missing"]
