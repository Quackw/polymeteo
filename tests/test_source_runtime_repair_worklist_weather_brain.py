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


def test_runtime_worklist_carries_source_flags_for_progress_alignment(tmp_path: Path) -> None:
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
                    "icao": "KMIA",
                    "city": "Miami",
                    "status": "warning",
                    "source_grade": "B",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar",
                    "issues": "preview_blocked",
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 6,
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "source_preference_review_ready",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "root_cause": "observed_source_preference_conflict",
                    "recommended_action": "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KMIA", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "KMIA", "fastest_obs_age_min": 5}]})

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
        watch_icaos={"KMIA"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["source_flags"] == ["consensus_sparse_support", "metar_duplicate", "stale_metar"]


def test_runtime_worklist_promotes_stale_observation_root_cause_into_stale_actual_repair(tmp_path: Path) -> None:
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
                    "icao": "KMIA",
                    "city": "Miami",
                    "status": "warning",
                    "source_grade": "B",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar",
                    "issues": "preview_blocked",
                    "fastest_obs_age_min": 5,
                    "city_qc_age_min": 6,
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "source_preference_review_ready",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "root_cause": "stale_observation",
                    "source_flags": ["consensus_sparse_support", "metar_duplicate", "stale_metar"],
                    "source_issues": ["obs_signal_stale_over_25m", "weak_source_grade_D_live_block"],
                    "recommended_action": "restore freshness or keep city suppressed",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KMIA", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "KMIA", "fastest_obs_age_min": 5}]})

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
        watch_icaos={"KMIA"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "stale_actual_repair"
    assert row["source_flags"] == ["consensus_sparse_support", "metar_duplicate", "stale_metar"]
    assert "obs_signal_stale_over_25m" in row["issues"]
    assert row["next_action"] == "stale_actual_repair: restore freshness or keep city suppressed"


def test_runtime_worklist_keeps_fresh_observed_source_preference_conflict_in_advisory_lane(tmp_path: Path) -> None:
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
                    "icao": "KBKF",
                    "city": "Denver",
                    "status": "warning",
                    "source_grade": "D",
                    "effective_brain_grade": "C",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence",
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                    "fastest_obs_age_min": 7,
                    "city_qc_age_min": 6,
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
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "source_preference_review_ready",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "root_cause": "observed_source_preference_conflict",
                    "recommended_action": "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "KBKF", "fastest_obs_age_min": 7}]})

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
        watch_icaos={"KBKF"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["source_flags"] == ["consensus_sparse_support", "metar_duplicate", "stale_metar", "wu_metar_divergence"]
    assert row["next_action"] == "advisory_conflict_validation: review durable observed-source preference and keep Telegram suppressed until full strict gate is clean"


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


def test_runtime_worklist_keeps_taf_missing_hard_conflict_in_weak_runtime_lane_when_obs_is_fresh(tmp_path: Path) -> None:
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
                    "city": "Atlanta",
                    "status": "warning",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|taf_missing",
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                    "fastest_obs_age_min": 3,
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
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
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
                    "root_cause": "taf_missing",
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
        clearance_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KATL"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "weak_runtime_source_repair"
    assert row["next_action"] == "weak_runtime_source_repair: restore or confirm missing TAF context before strong candidate promotion"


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


def test_runtime_worklist_downgrades_documented_taf_bypass_to_source_c_evidence_upgrade(tmp_path: Path) -> None:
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
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "status": "warning",
                    "source_grade": "C",
                    "issues": "obs_signal_stale_over_25m|medium_source_grade_C|source_conflict|closeout_mode_active|preview_needs_review",
                    "fastest_obs_age_min": 28,
                    "city_qc_age_min": 8,
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "effective_brain_grade": "C",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "hard_source_conflict",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "root_cause": "taf_context_bypass_recorded",
                    "recommended_action": "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
                    "next_action": "collect_forward_hko_settlement_samples_and_keep_airport_support_deweighted",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "HKO", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "HKO", "fastest_obs_age_min": 28}]})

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
        watch_icaos={"HKO"},
    )

    row = next(row for row in payload["rows"] if row["icao"] == "HKO")
    assert row["repair_lane"] == "source_c_evidence_upgrade"
    assert row["repair_checks"][0] == "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"
    assert row["next_action"] == "source_c_evidence_upgrade: use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"


def test_runtime_worklist_summary_exposes_priority_focus_and_root_causes(tmp_path: Path) -> None:
    response = tmp_path / "response.json"
    source = tmp_path / "source.json"
    source_resolution = tmp_path / "source_resolution.json"
    source_reliability = tmp_path / "source_reliability.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        response,
        {
            "rows": [
                {"icao": "KATL", "status": "warning", "source_grade": "D", "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked", "fastest_obs_age_min": 8},
                {"icao": "KMIA", "status": "warning", "source_grade": "D", "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked", "fastest_obs_age_min": 3},
            ]
        },
    )
    write_json(source, {"rows": [
        {"icao": "KATL", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
        {"icao": "KMIA", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
    ]})
    write_json(source_resolution, {"rows": [
        {"icao": "KATL", "effective_brain_grade": "D", "conflict_class": "hard_source_conflict", "brain_gate_recommendation": "source_repair_required"},
        {"icao": "KMIA", "effective_brain_grade": "D", "conflict_class": "hard_source_conflict", "brain_gate_recommendation": "source_repair_required"},
    ]})
    write_json(source_reliability, {"rows": [
        {"icao": "KATL", "root_cause": "taf_missing", "recommended_action": "restore or confirm missing TAF context before strong candidate promotion"},
        {"icao": "KMIA", "root_cause": "taf_missing", "recommended_action": "restore or confirm missing TAF context before strong candidate promotion"},
    ]})

    payload = build_payload(
        source_response_json=response,
        source_passport_json=source,
        city_passport_json=e,
        hard_source_json=e,
        p0_json=e,
        source_conflict_resolution_json=source_resolution,
        weather_brain_source_reliability_json=source_reliability,
        clearance_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"KATL", "KMIA"},
    )

    summary = payload["summary"]
    assert summary["by_weather_brain_root_cause"] == {"taf_missing": 2}
    assert [row["icao"] for row in summary["current_priority_focus"]] == ["KATL", "KMIA"]


def test_runtime_worklist_prefers_refined_local_hotspot_next_action(tmp_path: Path) -> None:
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
                    "icao": "LLBG",
                    "status": "warning",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 1,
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
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "root_cause": "pws_metar_local_hotspot_conflict",
                    "hard_source_diagnostic_class": "pws_metar_local_hotspot_conflict",
                    "recommended_action": "resolve PWS/METAR local-hotspot divergence against observed heating path before promotion",
                    "next_action": "weak_runtime_source_repair: resolve PWS/METAR local-hotspot divergence against observed heating path before promotion",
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
        clearance_json=e,
        brain_drilldown_json=e,
        brain_gap_json=e,
        watch_icaos={"LLBG"},
    )

    row = payload["rows"][0]
    assert row["weather_brain_root_cause"] == "pws_metar_local_hotspot_conflict"
    assert row["repair_checks"][0] == "resolve PWS/METAR local-hotspot divergence against observed heating path before promotion"
    assert row["weather_brain_next_action"] == "resolve PWS/METAR local-hotspot divergence against observed heating path before promotion"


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
