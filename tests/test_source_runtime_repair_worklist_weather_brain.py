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


def test_runtime_worklist_prefers_immediate_runtime_repair_step_when_clean_sample_collection_is_active(tmp_path: Path) -> None:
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
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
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
                    "icao": "KBKF",
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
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
                    "root_cause": "taf_conflict",
                    "runtime_repair_status": "collecting_clean_samples",
                    "runtime_repair_next_action": "keep collecting clean samples until required threshold",
                    "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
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
    assert row["repair_checks"][0] == "keep collecting clean samples until required threshold"
    assert row["next_action"] == "advisory_conflict_validation: keep collecting clean samples until required threshold"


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


def test_runtime_worklist_downgrades_stale_primary_watch_only_context_into_advisory_shadow_lane(tmp_path: Path) -> None:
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
                    "icao": "LTAC",
                    "city": "Ankara",
                    "status": "warning",
                    "source_grade": "C",
                    "effective_brain_grade": "C",
                    "source_flags": "closeout_mode|consensus_sparse_support|metar_duplicate|stale_metar",
                    "issues": "medium_source_grade_C|closeout_mode_active|preview_blocked",
                    "fastest_obs_age_min": 6,
                    "city_qc_age_min": 12,
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "LTAC",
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
                    "icao": "LTAC",
                    "root_cause": "stale_observation",
                    "current_flow_block_type": "bootstrap_or_watch",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "active_lane_exposure": False,
                    "source_replay_priority": "watch",
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "resolution_class": "source_preference_review_ready",
                    "recommended_action": "restore freshness or keep city suppressed",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "LTAC", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "LTAC", "fastest_obs_age_min": 6}]})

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
        watch_icaos={"LTAC"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["shadow_watch_only"] is True
    assert row["money_lane_blocked"] is False
    assert row["next_action"] == "advisory_conflict_validation: keep advisory source replay in watch/shadow mode until fresh in-window timing context returns"


def test_runtime_worklist_strips_human_readable_lane_prefix_from_source_reliability_next_action(tmp_path: Path) -> None:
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
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "status": "warning",
                    "source_grade": "D",
                    "effective_brain_grade": "C",
                    "issues": "preview_blocked|taf_conflict_advisory",
                    "fastest_obs_age_min": 9,
                    "city_qc_age_min": 2,
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "effective_brain_grade": "C",
                    "conflict_class": "advisory_taf_mapping_conflict",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "advisory_taf_mapping_conflict",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "root_cause": "nocturnal_daymax_taf_nowcast_conflict",
                    "current_flow_block_type": "regime_replay_with_timing_context",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "active_lane_exposure": True,
                    "source_replay_priority": "P2",
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "runtime_repair_status": "collecting_clean_samples",
                    "runtime_repair_next_action": "advisory conflict validation: advisory conflict validation: replay daytime heating against overnight daymax before source promotion",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "ZGSZ", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "ZGSZ", "fastest_obs_age_min": 9}]})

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
        watch_icaos={"ZGSZ"},
    )

    row = payload["rows"][0]
    assert row["next_action"] == "advisory_conflict_validation: replay daytime heating against overnight daymax before source promotion"


def test_runtime_worklist_does_not_inherit_stale_observation_issue_from_source_reliability_when_current_response_is_fresh(tmp_path: Path) -> None:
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
                    "icao": "FACT",
                    "city": "Cape Town",
                    "status": "warning",
                    "source_grade": "C",
                    "effective_brain_grade": "C",
                    "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|stale_metar",
                    "issues": "medium_source_grade_C|source_conflict|closeout_mode_active|preview_blocked",
                    "fastest_obs_age_min": 2,
                    "city_qc_age_min": 3,
                }
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "FACT",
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
                    "icao": "FACT",
                    "root_cause": "post_peak_forecast_above_daymax_conflict",
                    "source_flags": ["closeout_mode", "consensus_sparse_support", "forecast_above_daymax_after_peak", "metar_duplicate", "stale_metar"],
                    "source_issues": ["obs_signal_stale_over_25m", "medium_source_grade_C", "closeout_mode_active", "preview_blocked"],
                    "recommended_action": "reconcile post-peak forecast-above-daymax conflict before strict-review promotion",
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "FACT", "source_grade": "C", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "FACT", "fastest_obs_age_min": 2}]})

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
        watch_icaos={"FACT"},
    )

    row = payload["rows"][0]
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert "obs_signal_stale_over_25m" not in row["issues"]
    assert row["next_action"] == "advisory_conflict_validation: reconcile post-peak forecast-above-daymax conflict before strict-review promotion"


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


def test_runtime_worklist_does_not_count_timing_masked_advisory_shadow_as_money_blocked(tmp_path: Path) -> None:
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
                    "source_grade": "B",
                    "issues": "taf_conflict_advisory|preview_blocked",
                    "fastest_obs_age_min": 8,
                    "city_qc_age_min": 10,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "KBKF", "fastest_obs_age_min": 8}]})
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
                    "root_cause": "taf_observed_source_divergence",
                    "current_flow_block_type": "source_context_replay",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "active_lane_exposure": False,
                    "source_replay_priority": "watch",
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "resolution_class": "source_preference_review_ready",
                    "recommended_action": "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
                }
            ]
        },
    )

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
    assert row["money_policy"] == "watch/shadow only while source replay stays advisory and inactive for the money lane"
    assert row["money_lane_blocked"] is False
    assert row["shadow_watch_only"] is True
    assert row["next_action"] == "advisory_conflict_validation: keep advisory source replay in watch/shadow mode until fresh in-window timing context returns"
    assert payload["summary"]["money_blocked_until_repaired"] == 0
    assert payload["summary"]["advisory_shadow_watch_rows"] == 1
    assert payload["summary"]["advisory_shadow_watch_icaos"] == ["KBKF"]
    assert payload["summary"]["current_priority_focus"][0]["icao"] == "KBKF"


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


def test_runtime_worklist_summary_hides_shadow_watch_rows_from_priority_focus_when_active_rows_exist(tmp_path: Path) -> None:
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
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 3,
                },
                {
                    "icao": "KBKF",
                    "status": "warning",
                    "source_grade": "B",
                    "issues": "taf_conflict_advisory|preview_blocked",
                    "fastest_obs_age_min": 8,
                    "city_qc_age_min": 10,
                },
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {"icao": "KATL", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
                {"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
            ]
        },
    )
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                },
                {
                    "icao": "KBKF",
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                },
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
                },
                {
                    "icao": "KBKF",
                    "root_cause": "taf_observed_source_divergence",
                    "current_flow_block_type": "source_context_replay",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "active_lane_exposure": False,
                    "source_replay_priority": "watch",
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "resolution_class": "source_preference_review_ready",
                    "recommended_action": "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
                },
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
        watch_icaos={"KATL", "KBKF"},
    )

    summary = payload["summary"]
    assert summary["advisory_shadow_watch_icaos"] == ["KBKF"]
    assert [row["icao"] for row in summary["current_priority_focus"]] == ["KATL"]


def test_runtime_worklist_summary_hides_closeout_evidence_only_rows_from_priority_focus_when_active_rows_exist(tmp_path: Path) -> None:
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
                    "icao": "KBKF",
                    "status": "warning",
                    "source_grade": "D",
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                    "fastest_obs_age_min": 7,
                },
                {
                    "icao": "VILK",
                    "status": "warning",
                    "source_grade": "B",
                    "issues": "closeout_mode_active|forecast_above_daymax_post_peak_edge|preview_blocked",
                    "fastest_obs_age_min": 3,
                },
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
                {"icao": "VILK", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"},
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
                    "brain_gate_reason": "advisory_taf_mapping_conflict",
                },
                {
                    "icao": "VILK",
                    "effective_brain_grade": "B",
                    "conflict_class": "no_source_conflict",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "preview_blocked",
                },
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "root_cause": "taf_conflict",
                    "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
                },
                {
                    "icao": "VILK",
                    "root_cause": "post_peak_forecast_above_daymax_conflict",
                    "recommended_action": "reconcile post-peak forecast-above-daymax conflict before strict-review promotion",
                },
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
        watch_icaos={"KBKF", "VILK"},
    )

    summary = payload["summary"]
    assert summary["true_runtime_repair_rows"] == 0
    assert [row["icao"] for row in summary["current_priority_focus"]] == ["KBKF"]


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


def test_runtime_worklist_registers_source_reliability_replay_followup_outside_static_watchlist(tmp_path: Path) -> None:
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
                    "icao": "RCSS",
                    "city": "Taipei",
                    "status": "warning",
                    "source_grade": "B",
                    "issues": "taf_conflict_advisory|preview_blocked",
                    "fastest_obs_age_min": 6,
                    "city_qc_age_min": 9,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "RCSS", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "RCSS", "fastest_obs_age_min": 6}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "RCSS",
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
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "RCSS",
                        "priority": "P2",
                        "repair_queue": "observed_source_split_replay",
                        "root_cause": "observed_source_preference_conflict",
                    }
                ]
            },
            "rows": [
                {
                    "icao": "RCSS",
                    "root_cause": "observed_source_preference_conflict",
                    "current_flow_block_type": "source_context_replay",
                    "recommended_action": "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
                }
            ],
        },
    )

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
        watch_icaos=set(),
    )

    row = payload["rows"][0]
    assert row["icao"] == "RCSS"
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["next_action"] == "advisory_conflict_validation: review durable observed-source preference and keep Telegram suppressed until full strict gate is clean"
    assert payload["thresholds"]["source_reliability_followup_icaos"] == ["RCSS"]


def test_runtime_worklist_registers_post_peak_closeout_followup_outside_static_watchlist(tmp_path: Path) -> None:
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
                    "icao": "LTFM",
                    "city": "Istanbul",
                    "status": "warning",
                    "source_grade": "C",
                    "issues": "medium_source_grade_C|source_conflict|closeout_mode_active|preview_blocked",
                    "fastest_obs_age_min": 4,
                    "city_qc_age_min": 6,
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "LTFM", "source_grade": "B", "source_status": "contract_ok", "settlement_match_status": "match"}]})
    write_json(city, {"rows": [{"icao": "LTFM", "fastest_obs_age_min": 4}]})
    write_json(
        source_resolution,
        {
            "rows": [
                {
                    "icao": "LTFM",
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
            "summary": {
                "source_repair_priority_queue": [
                    {
                        "icao": "LTFM",
                        "priority": "P2",
                        "repair_queue": "post_peak_closeout_replay",
                        "root_cause": "post_peak_forecast_above_daymax_conflict",
                    }
                ]
            },
            "rows": [
                {
                    "icao": "LTFM",
                    "root_cause": "post_peak_forecast_above_daymax_conflict",
                    "current_flow_block_type": "closeout_replay",
                    "recommended_action": "reconcile post-peak forecast-above-daymax conflict before strict-review promotion",
                }
            ],
        },
    )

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
        watch_icaos=set(),
    )

    row = payload["rows"][0]
    assert row["icao"] == "LTFM"
    assert row["repair_lane"] == "advisory_conflict_validation"
    assert row["next_action"] == "advisory_conflict_validation: reconcile post-peak forecast-above-daymax conflict before strict-review promotion"
    assert payload["thresholds"]["source_reliability_followup_icaos"] == ["LTFM"]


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
