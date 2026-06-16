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

def test_calibration_hardening_recommends_shadow_cap_for_underforecast(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    cal = tmp_path / "calibration.json"
    write_json(
        truth,
        {
            "rows": [
                truth_row(local_date=f"2026-06-0{idx}", primary_bucket=85, truth_bucket=90, bucket_error=-5)
                for idx in range(1, 6)
            ]
        },
    )
    write_json(cal, {"executive_summary": {"forecast_bootstrap_only": True, "overall_calibration_quality": "needs_penalty_or_review"}})

    payload = calibration.build_payload(truth_audit_json=truth, calibration_json=cal, generated_at_utc="2026-06-08T09:00:00+00:00")

    city = next(row for row in payload["rows"] if row["segment"] == "city" and row["icao"] == "KAUS")
    assert city["cap_recommendation"] == "strong_shadow_confidence_cap"
    assert city["shadow_confidence_cap"] == 45
    assert payload["core_forecast_logic_changed"] is False
    assert payload["telegram_sent"] == 0


def test_source_drilldown_classifies_taf_conflict_and_suppresses_tg(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    registry = tmp_path / "source_registry.json"
    replay = tmp_path / "intraday_replay.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 70,
                    "source_flags": "taf_conflict",
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "KBKF", "source_flags": "taf_conflict|source_conflict", "fastest_obs_age_min": 5}]})
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "hard_source_conflict", "source_flags": "taf_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "review_only"}]})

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
    assert row["root_cause"] == "taf_conflict"
    assert row["data_gap_type"] == "taf_vs_observed_conflict"
    assert row["promotion_safety_state"] == "blocked_until_taf_conflict_resolved"
    assert "TAF conflict is reconciled against observed heating path" in row["unblock_conditions"]
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["telegram_sent"] == 0


def test_source_drilldown_splits_nocturnal_daymax_taf_nowcast_conflict(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    replay = tmp_path / "intraday_replay.json"
    flags = "consensus_sparse_support|nowcast_conflict|taf_conflict|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 69,
                    "source_flags": flags,
                }
            ],
            "city_trust_matrix": [{"icao": "FACT", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "source_flags": flags,
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_age_min": 6,
                    "day_max_time_local": "02:00",
                    "day_state": "STALLING",
                    "temperature_phase": "morning_build",
                    "thermal_movement": "post_peak_or_stalling",
                    "actual_bucket": "14",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "FACT", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "FACT", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "FACT", "row_state": "observe_blocked"}]})
    write_json(
        replay,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "local_date": "2026-06-07",
                    "replay_status": "truth_usable_hit",
                    "truth_audit_verdict": "exact_hit",
                    "truth_bucket": 19,
                    "bucket_error": 0,
                    "primary_path": [19],
                    "heating_path": ["peak_locked"],
                    "latest_timing_class": "late_context",
                },
                {
                    "icao": "FACT",
                    "local_date": "2026-06-08",
                    "replay_status": "truth_usable_hit",
                    "truth_audit_verdict": "exact_hit",
                    "truth_bucket": 17,
                    "bucket_error": 0,
                    "primary_path": [17],
                    "heating_path": ["peak_locked"],
                    "latest_timing_class": "late_context",
                },
                {
                    "icao": "FACT",
                    "local_date": "2026-06-09",
                    "replay_status": "bucket_hold_waiting_near_peak_replay",
                    "head_visibility_answer": "waiting_near_peak_confirmation",
                    "truth_audit_verdict": None,
                    "truth_bucket": None,
                    "bucket_error": None,
                    "primary_path": [18, 16, 14],
                    "heating_path": ["fragile", "preheat", "peak_locked"],
                    "latest_primary_bucket": 14,
                    "latest_timing_class": "bucket_hold_waiting_near_peak",
                    "next_replay_action": "bucket hold idea is visible but held until near-peak confirmation",
                },
            ]
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        intraday_replay_json=replay,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nocturnal_daymax_taf_nowcast_conflict"
    assert row["data_gap_type"] == "nocturnal_daymax_vs_daytime_heating_conflict"
    assert row["promotion_safety_state"] == "blocked_until_nocturnal_daymax_replay_resolved"
    assert row["resolution_class"] == "nocturnal_daymax_replay_required"
    assert row["next_evidence_gate"] == "replay_daytime_heating_vs_overnight_daymax"
    assert row["current_flow_block_type"] == "hard_source_background_repair"
    assert "no active strict/TG lane is currently exposed" in row["current_flow_interpretation"]
    assert payload["summary"]["by_current_flow_block_type"] == {"hard_source_background_repair": 1}
    assert row["auto_unblock_allowed"] is False
    assert row["safe_policy_effect"] == "keep_hard_for_tg_until_nocturnal_daymax_replay_clears"
    assert "overnight daymax is replayed against daytime heating path" in row["unblock_conditions"]
    assert row["day_max_time_local"] == "02:00"
    assert row["thermal_movement"] == "post_peak_or_stalling"
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["trading_logic_changed"] is False
    assert row["telegram_sent"] == 0
    assert row["replay_evidence_state"] == "current_truth_pending"
    assert row["replay_closed_rows"] == 2
    assert row["replay_exact_rows"] == 2
    assert row["replay_miss_rows"] == 0
    assert row["replay_current_status"] == "bucket_hold_waiting_near_peak_replay"
    assert row["replay_current_primary_path"] == [18, 16, 14]
    assert row["replay_current_heating_path"] == ["fragile", "preheat", "peak_locked"]
    assert row["replay_promotion_hint"] == "current_truth_pending_keep_tg_suppressed"
    assert row["replay_operator_state"] == "source_repair_waiting_for_timing_or_evidence"
    assert row["replay_operator_action"] == "keep suppressed; collect timing/evidence before promotion review"
    assert payload["summary"]["by_replay_evidence_state"] == {"current_truth_pending": 1}
    assert payload["summary"]["by_replay_operator_state"] == {
        "source_repair_waiting_for_timing_or_evidence": 1
    }
    assert payload["summary"]["nowcast_vs_observed_replay_icaos"] == ["FACT"]
    replay_detail = payload["summary"]["nowcast_vs_observed_replay_details"][0]
    assert replay_detail["icao"] == "FACT"
    assert replay_detail["data_gap_type"] == "nocturnal_daymax_vs_daytime_heating_conflict"
    assert replay_detail["repair_queue"] == "hard_source_repair"
    assert replay_detail["replay_priority"] == "P1"
    assert replay_detail["current_lane_exposure_state"] == row["current_lane_exposure_state"]
    assert replay_detail["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert replay_detail["active_lane_exposure"] is False
    assert replay_detail["replay_evidence_state"] == "current_truth_pending"
    assert replay_detail["replay_closed_rows"] == 2
    assert replay_detail["replay_miss_rows"] == 0
    assert replay_detail["replay_operator_state"] == "source_repair_waiting_for_timing_or_evidence"
    assert replay_detail["replay_operator_action"] == "keep suppressed; collect timing/evidence before promotion review"
    assert replay_detail["next_evidence_gate"] == "replay_daytime_heating_vs_overnight_daymax"


def test_source_drilldown_marks_advisory_nocturnal_daymax_as_regime_replay_not_hard_source(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    flags = "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_taf_mapping_conflict",
                    "reliability_score": 85,
                    "source_flags": flags,
                    "freshest_source": "wu",
                    "freshest_age_min": 3,
                    "metar_age_min": 54,
                    "wu_age_min": 3,
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": flags,
                    "issues": "weak_source_grade_D_obs_support_advisory|taf_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 3,
                    "metar_age_min": 54,
                    "wu_age_min": 3,
                    "day_max_time_local": "00:13",
                    "day_state": "PRE_SUNRISE",
                    "temperature_phase": "morning_build",
                    "thermal_movement": "post_peak_or_stalling",
                    "actual_bucket": "63",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_taf_mapping_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "observe_blocked"}]})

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
    assert row["root_cause"] == "nocturnal_daymax_taf_nowcast_conflict"
    assert row["source_hard_repair_required"] is False
    assert row["repair_queue"] == "nocturnal_daymax_replay"
    assert row["replay_priority"] == "P2"
    assert row["current_flow_block_type"] == "regime_replay_with_timing_context"
    assert "rather than a hard source outage" in row["current_flow_interpretation"]
    assert payload["summary"]["by_current_flow_block_type"] == {"regime_replay_with_timing_context": 1}


def test_source_drilldown_nowcast_conflict_uses_durable_source_preference_review(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_sparse_support|stale_metar|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "wu",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 96,
                    "source_flags": flags,
                    "freshest_source": "wu",
                    "freshest_age_min": 1,
                    "metar_age_min": 23,
                    "wu_age_min": 1,
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": flags,
                    "issues": "nowcast_conflict_advisory|weak_source_grade_D_obs_support_advisory|preview_blocked",
                    "brain_gate_recommendation": "advisory_watch",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 1,
                    "metar_age_min": 23,
                    "wu_age_min": 1,
                    "metar_observed_temp_c": 19.7,
                    "wu_observed_temp_c": 22.0,
                    "wu_metar_delta_c": 2.3,
                    "source_consistency_score": 0.7,
                    "observation_trust_score": 0.17,
                    "day_max_c": 22.0,
                    "actual_bucket": "70",
                    "actual_bucket_unit": "F",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_nowcast_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "wu", "scored_rows": 207, "usable_hit_rate": 0.65}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "blocked_pre_flip"}]})
    write_json(
        journal,
        {
            "samples": [
                {
                    "icao": "KBKF",
                    "recorded_at_utc": f"2026-06-09T1{idx}:00:00+00:00",
                    "observed_source_exact_match_sources": ["wu"],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_errors_c": {"metar": 2.0, "wu": 0.1},
                    "sample_key": f"sample-{idx}",
                }
                for idx in range(3)
            ]
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        source_split_journal_json=journal,
        generated_at_utc="2026-06-09T16:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["source_replay_queue"] == "source_preference_review"
    assert row["replay_priority"] == "watch"
    assert row["next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["observed_source_durable_decision"] == "preferred_source_candidate_review_only"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["auto_unblock_allowed"] is False
    assert row["telegram_sent"] == 0
    assert row["trading_logic_changed"] is False
    assert payload["summary"]["by_source_replay_queue"] == {"source_preference_review": 1}


def test_source_drilldown_splits_pws_metar_local_hotspot_conflict(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    flags = "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|pws_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 78,
                    "source_flags": flags,
                    "freshest_source": "pws",
                    "freshest_age_min": 0,
                    "metar_age_min": 5,
                    "pws_age_min": 0,
                }
            ],
            "city_trust_matrix": [{"icao": "LLBG", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "source_flags": flags,
                    "issues": "medium_source_grade_C|source_conflict",
                    "pws_metar_delta_c": -5.0,
                    "source_consistency_score": 0.45,
                    "observation_trust_score": 0.58,
                    "pws_support_rate": 0.0,
                    "pws_metar_divergence_rate": 1.0,
                    "nearby_support_rate": 0.0,
                    "source_reliability_score": 0.014,
                    "source_reliability_sample_size": 1,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LLBG", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "LLBG", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LLBG", "row_state": "observe_blocked"}]})
    write_json(paper, {"rows": []})
    write_json(strict, {"rows": []})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        paper_sim_json=paper,
        strict_signal_json=strict,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "pws_metar_local_hotspot_conflict"
    assert row["data_gap_type"] == "pws_metar_local_hotspot_divergence"
    assert row["promotion_safety_state"] == "blocked_until_local_hotspot_source_split_resolved"
    assert "PWS and METAR agree on the active bucket or the local hotspot source is explicitly deweighted" in row["unblock_conditions"]
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["pws_metar_delta_c"] == -5.0
    assert row["source_consistency_score"] == 0.45
    assert row["observation_trust_score"] == 0.58
    assert row["pws_support_rate"] == 0.0
    assert row["pws_metar_divergence_rate"] == 1.0
    assert row["source_reliability_score"] == 0.014
    assert row["source_reliability_sample_size"] == 1
    assert row["resolution_class"] == "source_split_validation_required"
    assert row["next_evidence_gate"] == "collect_pws_metar_support_sample_or_deweight_local_hotspot_source"
    assert row["auto_unblock_allowed"] is False
    assert row["safe_policy_effect"] == "keep_hard_until_source_split_is_validated"
    assert row["minimum_evidence_target"] == "at least 10 source-split samples or explicit PWS deweight rule with replay"
    assert row["trading_logic_changed"] is False
    assert payload["summary"]["active_lane_source_blocker_icaos"] == []
    assert payload["summary"]["source_repair_waiting_for_timing_or_evidence_icaos"] == ["LLBG"]
    assert payload["summary"]["hard_source_repair_by_alert_scope"] == {
        "quality_repair_no_current_signal_exposure": 1
    }
    waiting_detail = payload["summary"]["source_repair_waiting_for_timing_or_evidence_details"][0]
    assert waiting_detail["icao"] == "LLBG"
    assert waiting_detail["root_cause"] == "pws_metar_local_hotspot_conflict"
    assert waiting_detail["current_lane_exposure_state"] == "no_current_lane_exposure"
    assert waiting_detail["next_evidence_gate"] == "collect_pws_metar_support_sample_or_deweight_local_hotspot_source"
    assert waiting_detail["safe_policy_effect"] == "keep_hard_until_source_split_is_validated"
    assert waiting_detail["observed_source_split_class"] == "observed_sources_split"


def test_source_drilldown_refines_taf_plus_pws_conflict_into_local_hotspot_when_metar_is_durable(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|pws_metar_divergence|taf_conflict"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 68,
                    "source_flags": flags,
                    "freshest_source": "pws",
                    "freshest_age_min": 1,
                    "metar_age_min": 12,
                    "pws_age_min": 1,
                }
            ],
            "city_trust_matrix": [{"icao": "LLBG", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "source_flags": flags,
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "actual_bucket": "25",
                    "actual_bucket_scanned": True,
                    "day_max_c": 25.0,
                    "metar_observation_key": "05:50Z|25.0",
                    "pws_observation_key": "2026-06-16T05:55:39Z|22.0",
                    "pws_metar_delta_c": -3.0,
                    "source_consistency_score": 0.35,
                    "observation_trust_score": 0.58,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LLBG", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "LLBG", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LLBG", "row_state": "observe_blocked"}]})
    write_json(paper, {"rows": []})
    write_json(strict, {"rows": []})
    write_json(
        journal,
        {
            "samples": [
                {
                    "icao": "LLBG",
                    "generated_at_utc": "2026-06-10T09:00:00+00:00",
                    "local_date": "2026-06-10",
                    "actual_bucket_c": 25.0,
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "observed_source_preferred_source": "metar",
                    "observed_source_exact_match_sources": ["metar"],
                    "observed_source_closest_sources": ["metar"],
                    "observed_source_deweight_candidates": ["pws"],
                    "observed_source_errors_c": {"metar": 0.0, "pws": 3.0},
                },
                {
                    "icao": "LLBG",
                    "generated_at_utc": "2026-06-11T09:00:00+00:00",
                    "local_date": "2026-06-11",
                    "actual_bucket_c": 25.0,
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "observed_source_preferred_source": "metar",
                    "observed_source_exact_match_sources": ["metar"],
                    "observed_source_closest_sources": ["metar"],
                    "observed_source_deweight_candidates": ["pws"],
                    "observed_source_errors_c": {"metar": 0.0, "pws": 2.0},
                },
                {
                    "icao": "LLBG",
                    "generated_at_utc": "2026-06-12T09:00:00+00:00",
                    "local_date": "2026-06-12",
                    "actual_bucket_c": 25.0,
                    "observed_source_split_decision": "single_observed_source_matches_truth",
                    "observed_source_preferred_source": "metar",
                    "observed_source_exact_match_sources": ["metar"],
                    "observed_source_closest_sources": ["metar"],
                    "observed_source_deweight_candidates": ["pws"],
                    "observed_source_errors_c": {"metar": 0.0, "pws": 4.0},
                },
            ]
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        paper_sim_json=paper,
        strict_signal_json=strict,
        source_split_journal_json=journal,
        generated_at_utc="2026-06-16T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "pws_metar_local_hotspot_conflict"
    assert row["recommended_action"] == "resolve PWS/METAR local-hotspot divergence against observed heating path before promotion"
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["next_evidence_gate"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert row["hard_source_diagnostic_class"] == "pws_metar_local_hotspot_conflict"
    assert row["observed_source_durable_preferred_source"] == "metar"
    assert row["observed_source_durable_deweight_candidates"] == ["pws"]


def test_source_drilldown_downgrades_taf_observed_divergence_when_wu_is_durable(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_sparse_support|taf_conflict|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LEMD",
                    "city": "Madrid",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 77,
                    "source_flags": flags,
                    "freshest_source": "wu",
                    "freshest_age_min": 9,
                    "metar_age_min": 19,
                    "wu_age_min": 9,
                }
            ],
            "city_trust_matrix": [{"icao": "LEMD", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LEMD",
                    "source_flags": flags,
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "actual_bucket": "23",
                    "actual_bucket_scanned": True,
                    "day_max_c": 23.0,
                    "metar_observed_temp_c": 19.0,
                    "wu_observed_temp_c": 21.0,
                    "wu_metar_delta_c": 2.0,
                    "source_consistency_score": 0.6,
                    "observation_trust_score": 0.7,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LEMD", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 4233, "usable_hit_rate": 0.5535}]})
    write_json(settle, {"rows": [{"icao": "LEMD", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LEMD", "row_state": "blocked_pre_flip"}]})
    write_json(paper, {"rows": []})
    write_json(strict, {"rows": []})
    write_json(
        journal,
        {
            "samples": [
                {
                    "icao": "LEMD",
                    "generated_at_utc": "2026-06-10T09:00:00+00:00",
                    "local_date": "2026-06-10",
                    "actual_bucket_c": 23.0,
                    "observed_source_split_decision": "closest_observed_source_candidate",
                    "observed_source_preferred_source": "wu",
                    "observed_source_exact_match_sources": [],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_deweight_candidates": ["metar"],
                    "observed_source_errors_c": {"metar": 4.0, "wu": 2.0},
                },
                {
                    "icao": "LEMD",
                    "generated_at_utc": "2026-06-11T09:00:00+00:00",
                    "local_date": "2026-06-11",
                    "actual_bucket_c": 23.0,
                    "observed_source_split_decision": "closest_observed_source_candidate",
                    "observed_source_preferred_source": "wu",
                    "observed_source_exact_match_sources": [],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_deweight_candidates": ["metar"],
                    "observed_source_errors_c": {"metar": 5.0, "wu": 3.0},
                },
                {
                    "icao": "LEMD",
                    "generated_at_utc": "2026-06-12T09:00:00+00:00",
                    "local_date": "2026-06-12",
                    "actual_bucket_c": 23.0,
                    "observed_source_split_decision": "closest_observed_source_candidate",
                    "observed_source_preferred_source": "wu",
                    "observed_source_exact_match_sources": [],
                    "observed_source_closest_sources": ["wu"],
                    "observed_source_deweight_candidates": ["metar"],
                    "observed_source_errors_c": {"metar": 6.0, "wu": 4.0},
                },
            ]
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        paper_sim_json=paper,
        strict_signal_json=strict,
        source_split_journal_json=journal,
        generated_at_utc="2026-06-16T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "taf_observed_source_divergence"
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["next_evidence_gate"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["observed_source_durable_deweight_candidates"] == ["metar"]


def test_source_drilldown_uses_city_timing_to_suppress_active_lane_source_blocker(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    timing = tmp_path / "timing.json"
    flags = "nowcast_conflict|source_conflict"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "LTFM",
                    "city": "Istanbul",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 68,
                    "source_flags": flags,
                }
            ],
            "city_trust_matrix": [{"icao": "LTFM", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "LTFM",
                    "source_flags": flags,
                    "issues": "source_conflict|preview_blocked",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "metar_observed_temp_c": 22.0,
                    "day_max_c": 23.0,
                    "actual_bucket": "23",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "LTFM", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "LTFM", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "LTFM", "row_state": "observe_blocked"}]})
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "LTFM",
                    "paper_permission": "paper_sim_weather_supported_soft",
                    "paper_timing_label": "late_hold",
                }
            ]
        },
    )
    write_json(strict, {"rows": [{"icao": "LTFM", "blockers": ["late_local_time_for_tg_watch"]}]})
    write_json(
        timing,
        {
            "rows": [
                {
                    "icao": "LTFM",
                    "timing_status": "post_close_block",
                    "recommended_action": "block_late_local_time",
                }
            ]
        },
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        paper_sim_json=paper,
        strict_signal_json=strict,
        city_timing_json=timing,
        generated_at_utc="2026-06-09T16:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_hard_repair_required"] is True
    assert row["city_timing_status"] == "post_close_block"
    assert row["city_timing_recommended_action"] == "block_late_local_time"
    assert row["city_timing_blocks_active_exposure"] is True
    assert row["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["active_lane_exposure"] is False
    assert payload["summary"]["active_lane_source_blocker_icaos"] == []
    assert payload["summary"]["source_repair_waiting_for_timing_or_evidence_icaos"] == ["LTFM"]
    waiting_detail = payload["summary"]["source_repair_waiting_for_timing_or_evidence_details"][0]
    assert waiting_detail["city_timing_status"] == "post_close_block"
    assert waiting_detail["city_timing_blocks_active_exposure"] is True
