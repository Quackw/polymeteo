from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_calibration_hardening_board as calibration
from scripts import weather_brain_consensus_vs_primary_shadow_board as consensus
from scripts import weather_brain_probability_repair_board as probability
from scripts import weather_brain_settlement_city_verification_board as settlement
from scripts import weather_brain_source_reliability_drilldown_board as source

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_shadow_hardening_fixtures import truth_row, write_json

def test_source_drilldown_splits_post_peak_forecast_above_daymax_conflict(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    flags = "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|stale_metar"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "ZUCK",
                    "city": "Chongqing",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 78,
                    "source_flags": flags,
                    "freshest_source": "wu",
                    "freshest_age_min": 9,
                    "metar_age_min": 22,
                    "wu_age_min": 9,
                }
            ],
            "city_trust_matrix": [{"icao": "ZUCK", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "ZUCK", "source_flags": flags, "issues": "medium_source_grade_C|source_conflict|closeout_mode_active"}]})
    write_json(conflict, {"rows": [{"icao": "ZUCK", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "ZUCK", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "ZUCK", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "post_peak_forecast_above_daymax_conflict"
    assert row["data_gap_type"] == "post_peak_forecast_vs_observed_daymax_conflict"
    assert row["promotion_safety_state"] == "blocked_until_post_peak_forecast_conflict_resolved"
    assert "settlement/source closeout review is complete for the city" in row["unblock_conditions"]
    assert row["telegram_sent"] == 0


def test_source_drilldown_labels_post_peak_observed_trace_lagging_daymax(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    flags = "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nearby_all_stale"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "post_peak_closeout_watch",
                    "reliability_score": 83,
                    "source_flags": flags,
                    "freshest_source": "wu",
                    "freshest_age_min": 1,
                    "metar_age_min": 13,
                    "wu_age_min": 1,
                }
            ],
            "city_trust_matrix": [{"icao": "RKSI", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "source_flags": flags,
                    "issues": "forecast_above_daymax_post_peak_edge|closeout_mode_active|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 1,
                    "metar_age_min": 13,
                    "wu_age_min": 1,
                    "metar_observation_key": "10:20Z|19.0",
                    "wu_observation_key": "1781011111|19.0",
                    "wu_metar_delta_c": 0.0,
                    "source_consistency_score": 0.74,
                    "observation_trust_score": 0.83,
                    "day_max_c": 24.0,
                    "day_max_time_local": "10:49",
                    "day_state": "PEAK_LOCKED",
                    "temperature_phase": "past_peak",
                    "thermal_movement": "post_peak_or_stalling",
                    "actual_bucket": "24",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "RKSI", "conflict_class": "post_peak_closeout_watch", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "RKSI", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "RKSI", "row_state": "review_only"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T13:05:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "post_peak_forecast_above_daymax_conflict"
    assert row["source_hard_repair_required"] is False
    assert row["source_replay_queue"] == "post_peak_closeout_replay"
    assert row["post_peak_closeout_repair_class"] == "observed_trace_lags_daymax_closeout"
    assert "observed_sources_lag_daymax" in row["post_peak_closeout_repair_tags"]
    assert row["observed_source_split_decision"] == "observed_sources_coherent_but_miss_truth"
    assert "official daymax/actual bucket" in row["next_post_peak_closeout_repair_step"]
    assert payload["summary"]["by_post_peak_closeout_repair_class"] == {
        "observed_trace_lags_daymax_closeout": 1
    }
    assert payload["summary"]["post_peak_closeout_replay_icaos"] == ["RKSI"]
    assert payload["summary"]["post_peak_closeout_replay_details"][0]["post_peak_closeout_repair_class"] == (
        "observed_trace_lags_daymax_closeout"
    )
    assert row["telegram_sent"] == 0
    assert row["trading_logic_changed"] is False


def test_source_drilldown_labels_taf_post_peak_daymax_lag_replay(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    flags = "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nowcast_conflict|taf_conflict"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "ZHHH",
                    "city": "Wuhan",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_taf_mapping_conflict",
                    "reliability_score": 77,
                    "source_flags": flags,
                }
            ],
            "city_trust_matrix": [{"icao": "ZHHH", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "ZHHH",
                    "source_flags": flags,
                    "issues": "medium_source_grade_C_advisory|taf_conflict_advisory|forecast_above_daymax_post_peak_edge|closeout_mode_active|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 8,
                    "metar_age_min": 18,
                    "wu_age_min": 8,
                    "metar_observation_key": "07:00Z|22.0",
                    "wu_observation_key": "1781012222|22.0",
                    "wu_metar_delta_c": 0.0,
                    "source_consistency_score": 0.56,
                    "observation_trust_score": 0.59,
                    "day_max_c": 29.0,
                    "day_max_time_local": "15:08",
                    "day_state": "PEAK_LOCKED",
                    "temperature_phase": "past_peak",
                    "thermal_movement": "post_peak_or_stalling",
                    "actual_bucket": "29",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "ZHHH", "conflict_class": "advisory_taf_mapping_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "ZHHH", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "ZHHH", "row_state": "review_only"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T13:05:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "taf_conflict"
    assert row["source_replay_queue"] == "taf_vs_observed_reconcile"
    assert row["taf_conflict_repair_class"] == "taf_post_peak_daymax_lag_replay"
    assert "observed_sources_lag_daymax" in row["taf_conflict_repair_tags"]
    assert "post-peak daymax closeout" in row["next_taf_conflict_repair_step"]
    assert row["observed_source_split_decision"] == "observed_sources_coherent_but_miss_truth"
    assert payload["summary"]["by_taf_conflict_repair_class"] == {
        "taf_post_peak_daymax_lag_replay": 1
    }
    assert payload["summary"]["taf_vs_observed_replay_details"][0]["taf_conflict_repair_class"] == (
        "taf_post_peak_daymax_lag_replay"
    )
    assert row["telegram_sent"] == 0
    assert row["trading_logic_changed"] is False


def test_source_drilldown_does_not_treat_sparse_support_as_parser_issue(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    registry = tmp_path / "source_registry.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles",
                    "source_name": "metar",
                    "operational_status": "trusted",
                    "source_conflict_class": "no_source_conflict",
                    "reliability_score": 100,
                    "source_flags": "consensus_sparse_support|nearby_partly_stale",
                    "freshest_source": "wu",
                    "freshest_age_min": 5,
                    "metar_age_min": 18,
                    "wu_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "KLAX", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "KLAX", "source_flags": "consensus_sparse_support|nearby_partly_stale", "issues": "medium_source_grade_C_advisory|preview_blocked"}]})
    write_json(conflict, {"rows": [{"icao": "KLAX", "conflict_class": "grade_only_watch", "source_flags": "consensus_sparse_support|nearby_partly_stale"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KLAX", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KLAX", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] != "parser_issue"
    assert row["data_gap_type"] != "parser_issue"
    assert row["root_cause"] == "low_reliability_or_bootstrap"
    assert row["source_flags"] == ["consensus_sparse_support", "nearby_partly_stale"]


def test_source_drilldown_does_not_call_taf_missing_a_taf_conflict(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    registry = tmp_path / "source_registry.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "late_context_conflict_watch",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|taf_missing",
                }
            ],
            "city_trust_matrix": [{"icao": "HKO", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "HKO", "source_flags": "nowcast_conflict|taf_missing", "fastest_obs_age_min": 9}]})
    write_json(conflict, {"rows": [{"icao": "HKO", "conflict_class": "late_context_conflict_watch", "source_flags": "nowcast_conflict|taf_missing"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "HKO", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "HKO", "row_state": "observe_blocked"}]})
    write_json(registry, {"defaults": {}, "icaos": {}})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        source_registry_json=registry,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "taf_missing"
    assert row["root_cause"] != "taf_conflict"
    assert row["data_gap_type"] == "taf_context_missing"
    assert row["promotion_safety_state"] == "blocked_until_taf_context_or_multisource_bypass"
    assert row["promotion_block_type"] == "advisory_source_replay_before_promotion"
    assert row["repair_queue"] == "taf_context_or_bypass"
    assert row["replay_priority"] == "P2"
    assert row["current_flow_block_type"] == "source_context_replay"
    assert row["next_action"] == "restore_taf_or_record_explicit_multisource_bypass"
    assert "TAF context restored or explicitly marked unavailable for this city" in row["unblock_conditions"]
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"


def test_source_drilldown_records_hko_support_only_taf_bypass(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    registry = tmp_path / "source_registry.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "late_context_conflict_watch",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|taf_missing",
                }
            ],
            "city_trust_matrix": [{"icao": "HKO", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "HKO", "source_flags": "nowcast_conflict|taf_missing", "fastest_obs_age_min": 9}]})
    write_json(conflict, {"rows": [{"icao": "HKO", "conflict_class": "late_context_conflict_watch", "source_flags": "nowcast_conflict|taf_missing"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "HKO", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "HKO", "row_state": "observe_blocked"}]})
    write_json(
        registry,
        {
            "defaults": {},
            "icaos": {
                "HKO": {
                    "source_role": "settlement_daily_primary_with_airport_support",
                    "settlement_reference_source": "hko_daily_extract_absolute_daily_max",
                    "support_hourly_icao": "VHHH",
                    "taf_context_policy": "support_only_optional",
                }
            },
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        source_registry_json=registry,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "taf_context_bypass_recorded"
    assert row["data_gap_type"] == "taf_context_bypass_recorded"
    assert row["repair_queue"] == "source_truth_sample"
    assert row["replay_priority"] == "watch"
    assert row["current_flow_block_type"] == "bootstrap_or_watch"
    assert row["source_role"] == "settlement_daily_primary_with_airport_support"
    assert row["taf_context_policy"] == "support_only_optional"
    assert row["settlement_reference_source"] == "hko_daily_extract_absolute_daily_max"
    assert row["support_hourly_icao"] == "VHHH"
    assert row["telegram_sent"] == 0
    assert row["orders_sent"] == 0


def test_source_drilldown_marks_hko_hard_bypass_as_background_repair(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    registry = tmp_path / "source_registry.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|taf_missing",
                }
            ],
            "city_trust_matrix": [{"icao": "HKO", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "source_flags": "nowcast_conflict|taf_missing",
                    "fastest_obs_age_min": 9,
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "HKO", "conflict_class": "hard_source_conflict", "source_flags": "nowcast_conflict|taf_missing"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "HKO", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "HKO", "row_state": "observe_blocked"}]})
    write_json(
        registry,
        {
            "defaults": {},
            "icaos": {
                "HKO": {
                    "source_role": "settlement_daily_primary_with_airport_support",
                    "settlement_reference_source": "hko_daily_extract_absolute_daily_max",
                    "support_hourly_icao": "VHHH",
                    "taf_context_policy": "support_only_optional",
                }
            },
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        source_registry_json=registry,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "taf_context_bypass_recorded"
    assert row["source_hard_repair_required"] is True
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["active_lane_exposure"] is False
    assert row["repair_queue"] == "hard_source_repair"
    assert row["current_flow_block_type"] == "hard_source_background_repair"
    assert "no active strict/TG lane is currently exposed" in row["current_flow_interpretation"]
    assert row["promotion_block_type"] == "hard_source_background_repair"
    assert payload["summary"]["by_current_flow_block_type"] == {"hard_source_background_repair": 1}
    assert payload["summary"]["by_promotion_block_type"] == {"hard_source_background_repair": 1}
    assert payload["summary"]["hard_source_repair_icaos"] == ["HKO"]
    assert payload["summary"]["background_hard_source_repair_icaos"] == ["HKO"]
    assert payload["summary"]["source_repair_waiting_for_timing_or_evidence_icaos"] == ["HKO"]
