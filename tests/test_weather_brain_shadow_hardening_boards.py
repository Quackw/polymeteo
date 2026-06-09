from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_calibration_hardening_board as calibration
from scripts import weather_brain_consensus_vs_primary_shadow_board as consensus
from scripts import weather_brain_probability_repair_board as probability
from scripts import weather_brain_settlement_city_verification_board as settlement
from scripts import weather_brain_source_reliability_drilldown_board as source


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def truth_row(**overrides: object) -> dict:
    row = {
        "icao": "KAUS",
        "local_date": "2026-06-01",
        "detected_at_utc": "2026-06-01T18:00:00+00:00",
        "audit_verdict": "wrong_bucket",
        "primary_bucket": 85,
        "truth_bucket": 90,
        "bucket_error": -5,
        "confidence": 82,
        "heating_path": "accelerating",
        "brain_verdict": "brain_primary_bucket_focus",
    }
    row.update(overrides)
    return row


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
    assert row["current_flow_block_type"] == "hard_source_repair"
    assert "hard blocker" in row["current_flow_interpretation"]
    assert payload["summary"]["by_current_flow_block_type"] == {"hard_source_repair": 1}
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


def test_source_drilldown_includes_current_hard_source_response_row(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    flags = "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|taf_conflict|wu_metar_divergence"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "ZBAA",
                    "city": "Beijing",
                    "source_name": "metar",
                    "operational_status": "trusted",
                    "source_conflict_class": "no_source_conflict",
                    "reliability_score": 88,
                }
            ],
            "city_trust_matrix": [],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "city": "Beijing",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                    "source_grade": "D",
                    "effective_brain_grade": "D",
                    "primary_observed_source": "metar",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 6,
                    "wu_age_min": 5,
                    "source_flags": flags,
                    "issues": "weak_source_grade_D_live_block|source_conflict|closeout_mode_active|preview_blocked",
                    "actual_bucket": "28",
                    "actual_bucket_scanned": True,
                    "wu_metar_delta_c": 3.0,
                    "source_consistency_score": 0.26,
                    "observation_trust_score": 0.7,
                }
            ]
        },
    )
    write_json(conflict, {"rows": []})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "ZBAA", "source_match_status": "match"}]})
    write_json(
        tg,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "row_state": "observe_blocked",
                    "blockers": [{"blocker": "not_in_entry_window"}],
                }
            ]
        },
    )
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "paper_permission": "paper_blocked_by_signal_state",
                    "paper_timing_label": "late_hold",
                }
            ]
        },
    )
    write_json(
        strict,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "paper_timing_label": "late_hold",
                    "blockers": ["not_strict_paper", "late_timing:late_hold", "late_local_time_for_tg_watch"],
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
        generated_at_utc="2026-06-09T08:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["icao"] == "ZBAA"
    assert row["root_cause"] == "taf_observed_source_divergence"
    assert row["source_gate_recommendation"] == "source_repair_required"
    assert row["source_hard_repair_required"] is True
    assert row["promotion_block_type"] == "hard_source_repair"
    assert row["source_replay_queue"] == "hard_source_repair"
    assert row["source_replay_priority"] == "P1"
    assert payload["summary"]["hard_source_repair_icaos"] == ["ZBAA"]
    assert payload["summary"]["by_source_repair_operator_priority"] == {"P1": 1}
    assert payload["summary"]["source_repair_priority_queue"][0]["priority"] == "P1"
    assert payload["summary"]["source_repair_priority_queue"][0]["icao"] == "ZBAA"
    assert payload["summary"]["source_repair_priority_queue"][0]["repair_queue"] == "hard_source_repair"
    assert payload["summary"]["source_repair_priority_queue"][0]["tg_policy"] == "keep_suppressed_until_full_strict_gate_clean"
    assert payload["summary"]["active_hard_source_repair_icaos"] == []
    assert payload["summary"]["background_hard_source_repair_icaos"] == ["ZBAA"]
    assert payload["summary"]["active_lane_source_blocker_icaos"] == []
    assert payload["summary"]["source_watch_or_timing_icaos"] == []
    assert row["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert row["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert row["active_lane_exposure"] is False
    assert row["hard_source_diagnostic_class"] == "multi_source_truth_conflict"
    assert row["hard_source_operator_reason"].startswith("TAF, nowcast, and observed-source disagreement")
    assert row["hard_source_diagnostic_components"] == [
        "closeout_context",
        "forecast_above_observed_daymax",
        "high_wu_metar_delta",
        "low_source_consistency",
        "nowcast_conflict",
        "stale_nearby_support",
        "taf_conflict",
        "wu_metar_divergence",
    ]
    assert payload["summary"]["by_hard_source_diagnostic_class"] == {"multi_source_truth_conflict": 1}
    hard_detail = payload["summary"]["hard_source_repair_details"][0]
    assert hard_detail["icao"] == "ZBAA"
    assert hard_detail["root_cause"] == "taf_observed_source_divergence"
    assert hard_detail["diagnostic_class"] == "multi_source_truth_conflict"
    assert hard_detail["components"] == row["hard_source_diagnostic_components"]
    assert hard_detail["next_evidence_gate"] == "reconcile_taf_metar_wu_pws_against_active_bucket_truth"
    assert hard_detail["current_lane_exposure_state"] == "strict_blocked_by_timing"
    assert hard_detail["source_alert_scope"] == "quality_repair_no_current_signal_exposure"
    assert hard_detail["observed_source_split_class"] == "observed_sources_split"
    assert row["data_gap_type"] == "taf_plus_observed_source_divergence"
    assert row["resolution_class"] == "multi_source_replay_required"
    assert row["safe_policy_effect"] == "keep_hard_for_tg_until_multi_source_divergence_clears"
    assert row["auto_unblock_allowed"] is False
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["telegram_sent"] == 0


def test_source_drilldown_marks_durable_observed_source_preference_as_operator_review_ready(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    journal = tmp_path / "source_split_journal.json"
    flags = "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence"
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
                    "reliability_score": 78,
                    "source_flags": flags,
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
                    "issues": "source_conflict|preview_blocked",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_conflict_class": "hard_source_conflict",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "hard_source_conflict", "source_flags": flags}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "observe_blocked"}]})
    write_json(
        journal,
        {
            "samples": [
                {
                    "sample_key": f"kbkf-{idx}",
                    "icao": "KBKF",
                    "local_date": f"2026-06-0{idx}",
                    "recorded_at_utc": f"2026-06-0{idx}T20:00:00+00:00",
                    "observed_source_exact_match_sources": ["wu"] if idx <= 4 else ["metar"],
                    "observed_source_closest_sources": ["wu"] if idx <= 4 else ["metar"],
                    "observed_source_errors_c": {"metar": 1.6, "wu": 0.4},
                }
                for idx in range(1, 6)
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
        generated_at_utc="2026-06-09T08:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "observed_source_preference_conflict"
    assert row["data_gap_type"] == "observed_source_preference_conflict"
    assert row["source_hard_repair_required"] is True
    assert row["resolution_class"] == "source_preference_review_ready"
    assert row["source_replay_queue"] == "hard_source_operator_review"
    assert row["repair_queue"] == "hard_source_operator_review"
    assert row["hard_source_diagnostic_class"] == "observed_source_preference_review_ready"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["observed_source_split_durable_sample_count"] == 5
    assert row["observed_source_truth_exact_counts"] == {"metar": 1, "wu": 4}
    assert row["safe_policy_effect"] == "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate"
    assert row["candidate_safety_rule"] == "suppress Telegram until source root cause is resolved"
    assert row["telegram_sent"] == 0
    assert payload["summary"]["by_root_cause"] == {"observed_source_preference_conflict": 1}
    assert payload["summary"]["by_source_replay_queue"] == {"hard_source_operator_review": 1}
    assert payload["summary"]["by_source_repair_operator_priority"] == {"P1": 1}
    assert payload["summary"]["source_repair_priority_queue"][0]["priority"] == "P1"
    assert payload["summary"]["source_repair_priority_queue"][0]["repair_queue"] == "hard_source_operator_review"
    assert payload["summary"]["source_repair_priority_queue"][0]["tg_policy"] == "keep_suppressed_until_full_strict_gate_clean"


def test_source_drilldown_separates_intraday_pending_bucket_from_source_repair(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "grade_only_watch",
                    "reliability_score": 69,
                    "source_flags": "stale_metar|taf_missing",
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
                    "issues": "weak_source_grade_D_intraday_pending|actual_bucket_pending_intraday|preview_blocked",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|taf_missing",
                    "source_conflict_class": "grade_only_watch",
                    "brain_gate_recommendation": "advisory_watch",
                    "fastest_obs_age_min": 4,
                    "fastest_obs_source": "wu",
                    "metar_age_min": 74,
                    "preview_blocking_gates": "closeout_review_required",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "grade_only_watch", "source_flags": "stale_metar|taf_missing"}]})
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
    assert row["root_cause"] == "intraday_pending_bucket"
    assert row["data_gap_type"] == "actual_bucket_pending_intraday"
    assert row["operational_status"] == "conditional"
    assert row["telegram_candidate_risk"] == "medium"
    assert row["promotion_safety_state"] == "waiting_for_first_usable_intraday_bucket"
    assert row["candidate_safety_rule"] == "suppress Telegram until first usable bucket, fresh timing, and real price"
    assert "first usable intraday actual bucket is visible" in row["unblock_conditions"]


def test_source_drilldown_writes_nowcast_unblock_conditions(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|stale_metar|wu_metar_soft_divergence",
                    "freshest_source": "wu",
                    "freshest_age_min": 4,
                    "metar_age_min": 34,
                    "wu_age_min": 4,
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "KBKF", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory", "fastest_obs_source": "wu", "fastest_obs_age_min": 4}]})
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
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
    assert row["root_cause"] == "nowcast_conflict"
    assert row["source_hard_repair_required"] is False
    assert row["promotion_block_type"] == "advisory_source_replay_before_promotion"
    assert row["source_replay_queue"] == "observed_support_refresh"
    assert row["source_replay_priority"] == "P2"
    assert row["repair_queue"] == "observed_support_refresh"
    assert row["replay_priority"] == "P2"
    assert row["next_action"] == "refresh_observed_trace_then_rescore_nowcast"
    assert payload["summary"]["observed_support_refresh_icaos"] == ["KBKF"]
    assert payload["summary"]["hard_source_repair_icaos"] == []
    assert payload["summary"]["active_hard_source_repair_icaos"] == []
    assert payload["summary"]["background_hard_source_repair_icaos"] == []
    assert payload["summary"]["source_watch_or_timing_icaos"] == ["KBKF"]
    assert payload["summary"]["source_watch_or_timing_by_flow_block"] == {"source_context_replay": 1}
    assert any(
        item["icao"] == "KBKF"
        and item["root_cause"] == "nowcast_conflict"
        and item["repair_queue"] == "observed_support_refresh"
        and item["replay_priority"] == "P2"
        and item["next_action"] == "refresh_observed_trace_then_rescore_nowcast"
        and item["data_gap_type"] == "nowcast_vs_observed_conflict"
        for item in payload["summary"]["immediate_next_actions"]
    )
    assert payload["summary"]["by_source_repair_operator_priority"] == {"P2": 1}
    assert payload["summary"]["source_repair_priority_queue"][0]["priority"] == "P2"
    assert payload["summary"]["source_repair_priority_queue"][0]["icao"] == "KBKF"
    assert payload["summary"]["source_repair_priority_queue"][0]["repair_queue"] == "observed_support_refresh"
    assert payload["summary"]["source_repair_priority_queue"][0]["next_action"] == "refresh_observed_trace_then_rescore_nowcast"
    assert row["data_gap_type"] == "nowcast_vs_observed_conflict"
    assert row["promotion_safety_state"] == "blocked_until_nowcast_matches_observed_heating"
    assert row["fastest_source"] == "wu"
    assert row["metar_age_min"] == 34
    assert row["wu_age_min"] == 4
    assert row["nowcast_repair_class"] == "repair_observed_support_before_nowcast_judgment"
    assert "stale_observed_support" in row["nowcast_repair_tags"]
    assert row["next_nowcast_repair_step"] == "refresh observed support and re-score nowcast against temperature trace"
    assert row["resolution_class"] == "observed_support_refresh_required"
    assert row["next_evidence_gate"] == "refresh_observed_trace_then_rescore_nowcast"
    assert row["auto_unblock_allowed"] is False
    assert "nowcast agrees with observed heating path or is downgraded as noisy" in row["unblock_conditions"]


def test_source_drilldown_routes_coherent_observed_support_to_direct_nowcast_replay(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 76,
                    "source_flags": "consensus_mixed|nowcast_conflict|pws_metar_divergence",
                    "freshest_source": "wu",
                    "freshest_age_min": 6,
                    "metar_age_min": 28,
                    "wu_age_min": 6,
                    "pws_age_min": 6,
                }
            ],
            "city_trust_matrix": [{"icao": "EGLC", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "source_flags": "consensus_mixed|nowcast_conflict|pws_metar_divergence",
                    "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 6,
                    "metar_age_min": 28,
                    "wu_age_min": 6,
                    "pws_age_min": 6,
                    "wu_metar_delta_c": 0.0,
                    "pws_metar_delta_c": 1.0,
                    "source_consistency_score": 0.92,
                    "pws_support_rate": 1.0,
                    "pws_metar_divergence_rate": 0.0,
                    "nearby_support_rate": 1.0,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "EGLC", "conflict_class": "advisory_nowcast_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EGLC", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EGLC", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["nowcast_repair_class"] == "direct_nowcast_vs_observed_replay"
    assert row["source_replay_queue"] == "direct_nowcast_replay"
    assert row["resolution_class"] == "nowcast_replay_required"
    assert row["next_action"] == "compare_nowcast_metar_wu_observed_trace_for_local_window"
    assert "coherent_observed_support" in row["nowcast_repair_tags"]
    assert "stale_observed_support" not in row["nowcast_repair_tags"]
    assert payload["summary"]["direct_nowcast_replay_icaos"] == ["EGLC"]
    assert payload["summary"]["observed_support_refresh_icaos"] == []
    assert payload["summary"]["nowcast_vs_observed_replay_icaos"] == ["EGLC"]
    assert payload["summary"]["nowcast_vs_observed_replay_details"][0]["repair_queue"] == "direct_nowcast_replay"
    assert payload["summary"]["nowcast_vs_observed_replay_details"][0]["data_gap_type"] == "nowcast_vs_observed_conflict"
    assert payload["summary"]["nowcast_replay_plan"][0]["icao"] == "EGLC"
    assert payload["summary"]["nowcast_replay_plan"][0]["repair_queue"] == "direct_nowcast_replay"
    assert payload["summary"]["nowcast_replay_plan"][0]["source_hard_repair_required"] is False


def test_source_drilldown_routes_fresh_backup_over_stale_primary_to_direct_nowcast_replay(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KHOU",
                    "city": "Houston",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 76,
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar",
                    "freshest_source": "wu",
                    "freshest_age_min": 5,
                    "metar_age_min": 48,
                    "wu_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "KHOU", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "KHOU",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar",
                    "issues": "medium_source_grade_C|nowcast_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 48,
                    "wu_age_min": 5,
                    "wu_metar_delta_c": 0.7,
                    "source_consistency_score": 0.92,
                    "observation_trust_score": 0.59,
                    "pws_metar_divergence_rate": 0.0,
                    "nearby_support_rate": 1.0,
                    "metar_observation_key": "14:00Z|28.3",
                    "wu_observation_key": "1781010017|29.0",
                    "day_max_c": 29.0,
                    "actual_bucket": 82,
                    "actual_bucket_unit": "F",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KHOU", "conflict_class": "advisory_nowcast_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "KHOU", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KHOU", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T14:05:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["nowcast_repair_class"] == "direct_nowcast_vs_observed_replay"
    assert row["source_replay_queue"] == "direct_nowcast_replay"
    assert row["resolution_class"] == "nowcast_replay_required"
    assert row["next_action"] == "compare_nowcast_metar_wu_observed_trace_for_local_window"
    assert "fresh_backup_support_over_stale_primary" in row["nowcast_repair_tags"]
    assert "coherent_observed_support" in row["nowcast_repair_tags"]
    assert "stale_observed_support" not in row["nowcast_repair_tags"]
    assert "fresh WU/PWS observed trace" in row["next_nowcast_repair_step"]
    assert payload["summary"]["direct_nowcast_replay_icaos"] == ["KHOU"]
    assert payload["summary"]["observed_support_refresh_icaos"] == []
    assert payload["summary"]["nowcast_replay_plan"][0]["repair_queue"] == "direct_nowcast_replay"


def test_source_drilldown_routes_low_trust_observed_split_to_split_replay_queue(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 77,
                    "source_flags": "nowcast_conflict",
                    "freshest_source": "wu",
                    "freshest_age_min": 5,
                    "metar_age_min": 7,
                    "wu_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "CYYZ", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "source_flags": "nowcast_conflict",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 7,
                    "wu_age_min": 5,
                    "metar_observation_key": "13:00Z|19.0",
                    "wu_observation_key": "1781003717|20.0",
                    "source_consistency_score": 0.42,
                    "observation_trust_score": 0.31,
                    "day_max_c": 20.0,
                    "actual_bucket": 19,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "CYYZ", "conflict_class": "advisory_nowcast_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "CYYZ", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "CYYZ", "row_state": "observe_blocked"}]})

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
    assert row["source_hard_repair_required"] is False
    assert row["resolution_class"] == "observed_source_split_replay_required"
    assert row["source_replay_queue"] == "observed_source_split_replay"
    assert row["source_replay_priority"] == "P2"
    assert row["observed_source_split_class"] == "observed_sources_coherent_low_trust"
    assert payload["summary"]["observed_source_split_repair_icaos"] == ["CYYZ"]
    assert payload["summary"]["observed_source_split_replay_icaos"] == ["CYYZ"]
    assert payload["summary"]["observed_support_refresh_icaos"] == []
    assert payload["summary"]["nowcast_vs_observed_replay_details"][0]["repair_queue"] == "observed_source_split_replay"
    assert payload["summary"]["observed_source_split_repair_details"] == payload["summary"]["observed_source_split_replay_details"]
    assert payload["summary"]["observed_source_split_replay_details"][0]["icao"] == "CYYZ"
    assert payload["summary"]["observed_source_split_replay_details"][0]["next_evidence_gate"] == "replay_observed_source_split_against_bucket_truth"
    plan = payload["summary"]["nowcast_replay_plan"]
    assert len(plan) == 1
    assert plan[0]["icao"] == "CYYZ"
    assert plan[0]["root_cause"] == "nowcast_conflict"
    assert plan[0]["repair_queue"] == "observed_source_split_replay"
    assert plan[0]["replay_priority"] == "P2"
    assert plan[0]["source_hard_repair_required"] is False
    assert plan[0]["next_evidence_gate"] == "replay_observed_source_split_against_bucket_truth"
    assert plan[0]["minimum_evidence_target"] == "METAR/WU/PWS split replay chooses or deweights the noisy source before strict/TG review"
    assert plan[0]["observed_source_split_class"] == "observed_sources_coherent_low_trust"
    assert plan[0]["observed_source_split_summary"] == "metar=19.0, wu=20.0, day_max=20.0, actual_bucket=19.0"


def test_source_drilldown_marks_truth_between_metar_wu_split_as_unresolved_hard_repair(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 85,
                    "source_flags": "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|wu_metar_divergence",
                    "freshest_source": "wu",
                    "freshest_age_min": 3,
                    "metar_age_min": 31,
                    "wu_age_min": 3,
                }
            ],
            "city_trust_matrix": [{"icao": "CYYZ", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|wu_metar_divergence",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 2,
                    "metar_age_min": 59,
                    "wu_age_min": 2,
                    "metar_observation_key": "12:00Z|19.0",
                    "wu_observation_key": "1781009858|21.0",
                    "source_consistency_score": 0.62,
                    "observation_trust_score": 0.17,
                    "wu_metar_delta_c": 2.0,
                    "nearby_support_rate": 0.727,
                    "day_max_c": 21.0,
                    "actual_bucket": "20",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "CYYZ", "conflict_class": "hard_source_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 17, "usable_hit_rate": 0.58}]})
    write_json(settle, {"rows": [{"icao": "CYYZ", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "CYYZ", "row_state": "review_only"}]})
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "paper_permission": "paper_sim_weather_supported_soft",
                    "paper_outcome": "paper_pending_truth",
                }
            ]
        },
    )
    write_json(strict, {"summary": {}, "rows": []})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        paper_sim_json=paper,
        strict_signal_json=strict,
        generated_at_utc="2026-06-09T13:05:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_hard_repair_required"] is True
    assert row["source_alert_scope"] == "active_lane_source_blocker"
    assert row["source_replay_queue"] == "hard_source_repair"
    assert row["observed_source_split_class"] == "primary_metar_vs_backup_split"
    assert row["observed_source_errors_c"] == {"metar": 1.0, "wu": 1.0}
    assert row["observed_source_signed_errors_c"] == {"metar": -1.0, "wu": 1.0}
    assert row["observed_source_exact_match_sources"] == []
    assert row["observed_source_closest_sources"] == ["metar", "wu"]
    assert row["observed_source_split_sample_count"] == 1
    assert row["observed_source_split_min_samples"] == 3
    assert row["observed_source_split_rows_to_resolution"] == 2
    assert row["observed_source_split_sample_state"] == "current_snapshot_only"
    assert row["observed_source_split_decision"] == "truth_between_split_sources_low_trust"
    assert row["observed_source_preferred_source"] is None
    assert row["observed_source_deweight_candidates"] == []
    assert "do not choose a source from this sample" in row["observed_source_split_operator_decision"]
    plan = payload["summary"]["nowcast_replay_plan"][0]
    assert plan["icao"] == "CYYZ"
    assert plan["source_hard_repair_required"] is True
    assert plan["observed_source_split_sample_count"] == 1
    assert plan["observed_source_split_rows_to_resolution"] == 2
    assert plan["observed_source_split_decision"] == "truth_between_split_sources_low_trust"
    assert plan["observed_source_preferred_source"] is None
    assert plan["observed_source_deweight_candidates"] == []


def test_source_drilldown_accumulates_durable_observed_source_split_journal(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    journal = tmp_path / "source_split_journal.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 85,
                    "source_flags": "nowcast_conflict|wu_metar_divergence",
                }
            ],
            "city_trust_matrix": [{"icao": "CYYZ", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(conflict, {"rows": [{"icao": "CYYZ", "conflict_class": "hard_source_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 17, "usable_hit_rate": 0.58}]})
    write_json(settle, {"rows": [{"icao": "CYYZ", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "CYYZ", "row_state": "review_only"}]})

    def run_sample(local_date: str, metar: float, wu: float, actual: float) -> dict:
        write_json(
            response,
            {
                "rows": [
                    {
                        "icao": "CYYZ",
                        "local_date": local_date,
                        "source_conflict_class": "hard_source_conflict",
                        "brain_gate_recommendation": "source_repair_required",
                        "source_flags": "nowcast_conflict|wu_metar_divergence",
                        "issues": "source_conflict|preview_blocked",
                        "metar_observation_key": f"{local_date}T12:00Z|{metar}",
                        "wu_observation_key": f"{local_date}T12:00Z|{wu}",
                        "source_consistency_score": 0.61,
                        "observation_trust_score": 0.55,
                        "wu_metar_delta_c": wu - metar,
                        "day_max_c": actual,
                        "actual_bucket": actual,
                    }
                ]
            },
        )
        return source.build_payload(
            calibration_json=cal,
            source_response_json=response,
            source_conflict_json=conflict,
            source_truth_json=truth,
            settlement_json=settle,
            tg_blocker_json=tg,
            source_split_journal_json=journal,
            write_source_split_journal_enabled=True,
            generated_at_utc=f"{local_date}T13:05:00+00:00",
        )

    first = run_sample("2026-06-09", 20.0, 21.0, 21.0)
    duplicate = run_sample("2026-06-09", 20.0, 21.0, 21.0)
    second = run_sample("2026-06-10", 19.0, 22.0, 22.0)
    third = run_sample("2026-06-11", 18.0, 23.0, 23.0)

    assert first["rows"][0]["observed_source_split_durable_sample_count"] == 1
    assert duplicate["rows"][0]["observed_source_split_durable_sample_count"] == 1
    assert second["rows"][0]["observed_source_split_durable_sample_count"] == 2
    row = third["rows"][0]
    assert row["observed_source_split_durable_sample_count"] == 3
    assert row["observed_source_split_durable_rows_to_resolution"] == 0
    assert row["observed_source_truth_exact_counts"] == {"wu": 3}
    assert row["observed_source_durable_decision"] == "preferred_source_candidate_review_only"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["observed_source_durable_deweight_candidates"] == ["metar"]
    assert "keep TG/live suppressed" in row["observed_source_durable_operator_decision"]
    assert third["summary"]["source_split_journal_samples"] == 3
    assert third["summary"]["by_observed_source_durable_decision"] == {
        "preferred_source_candidate_review_only": 1
    }
    journal_payload = json.loads(journal.read_text(encoding="utf-8"))
    assert len(journal_payload["samples"]) == 3


def test_source_drilldown_backfills_source_split_from_historical_snapshots(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    journal = tmp_path / "source_split_journal.json"
    snapshots = tmp_path / "backtest_snapshots"
    snapshots.mkdir()
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 85,
                    "source_flags": "nowcast_conflict|wu_metar_divergence",
                }
            ],
            "city_trust_matrix": [{"icao": "CYYZ", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-11",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_flags": "nowcast_conflict|wu_metar_divergence",
                    "issues": "source_conflict|preview_blocked",
                    "metar_observation_key": "2026-06-11T12:00Z|18.0",
                    "wu_observation_key": "2026-06-11T12:00Z|23.0",
                    "source_consistency_score": 0.61,
                    "observation_trust_score": 0.55,
                    "wu_metar_delta_c": 5.0,
                    "day_max_c": 23.0,
                    "actual_bucket": 23.0,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "CYYZ", "conflict_class": "hard_source_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 17, "usable_hit_rate": 0.58}]})
    write_json(settle, {"rows": [{"icao": "CYYZ", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "CYYZ", "row_state": "review_only"}]})
    historical_rows = [
        {
            "timestamp_utc": "2026-06-09T12:00:00+00:00",
            "local_date": "2026-06-09",
            "icao": "CYYZ",
            "observed": {"market_reference_bucket": 21, "market_reference_max": 21.0},
            "source_qc": {
                "metar_observation_key": "2026-06-09T12:00Z|20.0",
                "wu_observation_key": "2026-06-09T12:00Z|21.0",
                "source_consistency_score": 0.61,
                "observation_trust_score": 0.55,
                "wu_metar_delta": 1.0,
            },
        },
        {
            "timestamp_utc": "2026-06-10T12:00:00+00:00",
            "local_date": "2026-06-10",
            "icao": "CYYZ",
            "observed": {"market_reference_bucket": 22, "market_reference_max": 22.0},
            "source_qc": {
                "metar_observation_key": "2026-06-10T12:00Z|19.0",
                "wu_observation_key": "2026-06-10T12:00Z|22.0",
                "source_consistency_score": 0.61,
                "observation_trust_score": 0.55,
                "wu_metar_delta": 3.0,
            },
        },
    ]
    (snapshots / "2026-06-09.jsonl").write_text(
        "\n".join(json.dumps(row) for row in historical_rows) + "\n",
        encoding="utf-8",
    )

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        source_split_journal_json=journal,
        write_source_split_journal_enabled=True,
        backtest_snapshot_dir=snapshots,
        source_split_backfill_enabled=True,
        generated_at_utc="2026-06-11T13:05:00+00:00",
    )

    row = payload["rows"][0]
    assert payload["summary"]["source_split_backfill_added"] == 2
    assert payload["summary"]["source_split_journal_samples"] == 3
    assert row["observed_source_split_durable_sample_count"] == 3
    assert row["observed_source_truth_exact_counts"] == {"wu": 3}
    assert row["observed_source_durable_decision"] == "preferred_source_candidate_review_only"
    assert row["observed_source_durable_preferred_source"] == "wu"
    assert row["telegram_sent"] == 0
    assert row["orders_sent"] == 0
    assert row["live_flags_changed"] is False


def test_source_drilldown_marks_coherent_observed_sources_missing_truth_not_source_split(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "SAEZ",
                    "city": "Buenos Aires",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 88,
                    "source_flags": "nowcast_conflict|taf_conflict",
                }
            ],
            "city_trust_matrix": [{"icao": "SAEZ", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "SAEZ",
                    "source_flags": "nowcast_conflict|taf_conflict",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "metar_observation_key": "12:00Z|8.0",
                    "wu_observation_key": "1781009858|8.0",
                    "source_consistency_score": 0.92,
                    "observation_trust_score": 0.82,
                    "wu_metar_delta_c": 0.0,
                    "day_max_c": 11.0,
                    "actual_bucket": "11",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "SAEZ", "conflict_class": "advisory_nowcast_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 17, "usable_hit_rate": 0.58}]})
    write_json(settle, {"rows": [{"icao": "SAEZ", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "SAEZ", "row_state": "review_only"}]})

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
    assert row["source_hard_repair_required"] is False
    assert row["observed_source_split_class"] == "observed_sources_coherent"
    assert row["observed_source_errors_c"] == {"metar": 3.0, "wu": 3.0}
    assert row["observed_source_signed_errors_c"] == {"metar": -3.0, "wu": -3.0}
    assert row["observed_source_split_decision"] == "observed_sources_coherent_but_miss_truth"
    assert "replay nowcast/daymax path" in row["observed_source_split_operator_decision"]


def test_source_drilldown_explains_primary_metar_cold_vs_backup_daymax_split(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 34,
                    "source_flags": "consensus_mixed|nowcast_conflict|pws_metar_divergence|wu_metar_divergence",
                }
            ],
            "city_trust_matrix": [{"icao": "EGLC", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "source_conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "source_flags": "consensus_mixed|nowcast_conflict|pws_metar_divergence|wu_metar_divergence",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 3,
                    "metar_age_min": 29,
                    "wu_age_min": 3,
                    "pws_age_min": 9,
                    "metar_observation_key": "10:50Z|12.0",
                    "wu_observation_key": "1781003717|14.0",
                    "pws_observation_key": "2026-06-09T11:10:00Z|16.0",
                    "wu_metar_delta_c": 2.0,
                    "pws_metar_delta_c": 4.0,
                    "source_consistency_score": 0.22,
                    "observation_trust_score": 0.19,
                    "day_max_c": 16.0,
                    "actual_bucket": 16,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "EGLC", "conflict_class": "hard_source_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EGLC", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EGLC", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T11:20:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_hard_repair_required"] is True
    assert row["hard_source_diagnostic_class"] == "observed_source_split_conflict"
    assert row["resolution_class"] == "observed_source_split_replay_required"
    assert row["source_replay_queue"] == "hard_source_repair"
    assert row["source_replay_priority"] == "P1"
    assert row["next_evidence_gate"] == "replay_observed_source_split_against_bucket_truth"
    assert "chooses or deweights the noisy source" in row["minimum_evidence_target"]
    assert row["observed_source_split_class"] == "primary_metar_cold_backup_supports_daymax"
    assert row["observed_source_split_summary"] == "metar=12.0, wu=14.0, pws=16.0, day_max=16.0, actual_bucket=16.0"
    assert row["metar_observed_temp_c"] == 12.0
    assert row["wu_observed_temp_c"] == 14.0
    assert row["pws_observed_temp_c"] == 16.0
    assert "primary_metar_cold_vs_backups" in row["observed_source_split_tags"]
    assert "pws_matches_daymax" in row["observed_source_split_tags"]
    assert "deweight METAR" in row["suggested_source_repair_step"]
    assert payload["summary"]["by_observed_source_split_class"] == {
        "primary_metar_cold_backup_supports_daymax": 1
    }
    assert payload["summary"]["hard_source_repair_details"][0]["observed_source_split_class"] == "primary_metar_cold_backup_supports_daymax"
    assert payload["summary"]["observed_source_split_repair_icaos"] == ["EGLC"]
    assert payload["summary"]["observed_source_split_repair_details"][0]["next_evidence_gate"] == "replay_observed_source_split_against_bucket_truth"
    assert payload["summary"]["observed_source_split_replay_icaos"] == []
    assert payload["summary"]["immediate_next_actions"][0]["observed_source_split_class"] == "primary_metar_cold_backup_supports_daymax"


def test_source_drilldown_normalizes_fahrenheit_actual_bucket_for_source_split(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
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
                    "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict",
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
                    "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict",
                    "issues": "medium_source_grade_C_advisory|taf_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 3,
                    "metar_age_min": 27,
                    "metar_observation_key": "12:00Z|15.2",
                    "wu_observation_key": "1781003717|15.0",
                    "wu_metar_delta_c": -0.2,
                    "source_consistency_score": 0.92,
                    "observation_trust_score": 0.59,
                    "day_max_c": 17.0,
                    "actual_bucket": 63,
                    "actual_bucket_scanned": True,
                    "unit": "F",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_taf_mapping_conflict"}]})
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
        generated_at_utc="2026-06-09T11:20:00+00:00",
    )

    row = payload["rows"][0]
    assert row["actual_bucket_unit"] == "F"
    assert row["actual_bucket_c"] == 17.22
    assert row["observed_source_split_class"] == "observed_sources_coherent"
    assert row["observed_source_split_summary"] == (
        "metar=15.2, wu=15.0, day_max=17.0, actual_bucket_market_F=63.0, actual_bucket_c=17.2"
    )
    assert "actual_bucket_unit_normalized" in row["observed_source_split_tags"]


def test_source_drilldown_marks_directionally_coherent_but_low_trust_support(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "wu",
                    "operational_status": "blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "reliability_score": 72,
                    "source_flags": "consensus_sparse_support|nowcast_conflict|stale_metar",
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
                    "source_flags": "consensus_sparse_support|nowcast_conflict|stale_metar",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 2,
                    "metar_age_min": 63,
                    "metar_observation_key": "10:58Z|15.2",
                    "wu_observation_key": "1781006377|14.0",
                    "wu_metar_delta_c": -1.2,
                    "source_consistency_score": 0.77,
                    "observation_trust_score": 0.3,
                    "day_max_c": 17.0,
                    "actual_bucket": 63,
                    "actual_bucket_scanned": True,
                    "unit": "F",
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "hard_source_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "wu", "scored_rows": 207, "usable_hit_rate": 0.6522}]})
    write_json(settle, {"rows": [{"icao": "KBKF", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "KBKF", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        generated_at_utc="2026-06-09T12:20:00+00:00",
    )

    row = payload["rows"][0]
    assert row["observed_source_split_class"] == "observed_sources_coherent_low_trust"
    assert "low_observation_trust" in row["observed_source_split_tags"]
    assert row["suggested_source_repair_step"] == (
        "observed sources are directionally coherent, but trust/support is too weak; "
        "refresh observed trace before nowcast promotion"
    )
    assert payload["summary"]["by_observed_source_split_class"] == {
        "observed_sources_coherent_low_trust": 1
    }


def test_source_drilldown_marks_wu_leads_stale_metar_as_observed_support_repair(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EPWA",
                    "city": "Warsaw",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 85,
                    "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict",
                    "freshest_source": "wu",
                    "freshest_age_min": 10,
                    "metar_age_min": 21,
                    "wu_age_min": 10,
                }
            ],
            "city_trust_matrix": [{"icao": "EPWA", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(response, {"rows": [{"icao": "EPWA", "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict", "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked", "thermal_issues": "forecast_conflict", "fastest_obs_source": "wu", "metar_age_min": 21, "wu_age_min": 10}]})
    write_json(conflict, {"rows": [{"icao": "EPWA", "conflict_class": "advisory_nowcast_conflict", "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EPWA", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EPWA", "row_state": "blocked_pre_flip"}]})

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
    assert row["root_cause"] == "nowcast_conflict"
    assert row["nowcast_repair_class"] == "repair_observed_support_before_nowcast_judgment"
    assert row["nowcast_repair_tags"] == ["forecast_conflict", "wu_leads_stale_metar"]
    assert row["next_nowcast_repair_step"] == "refresh observed support and re-score nowcast against temperature trace"


def test_source_drilldown_attaches_replay_evidence_to_direct_nowcast_queue(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    replay = tmp_path / "intraday_replay.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 78,
                    "source_flags": "consensus_mixed|nowcast_conflict",
                    "freshest_source": "metar",
                    "freshest_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "EGLC", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "source_flags": "consensus_mixed|nowcast_conflict",
                    "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 5,
                    "wu_age_min": 10,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "EGLC", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EGLC", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EGLC", "row_state": "observe_blocked"}]})
    write_json(
        replay,
        {
            "rows": [
                {
                    "icao": "EGLC",
                    "local_date": "2026-06-08",
                    "replay_status": "truth_usable_hit",
                    "truth_audit_verdict": "exact_hit",
                    "truth_bucket": 17,
                    "bucket_error": 0,
                    "primary_path": [17],
                    "heating_path": ["accelerating"],
                },
                {
                    "icao": "EGLC",
                    "local_date": "2026-06-09",
                    "replay_status": "bucket_hold_waiting_near_peak_replay",
                    "truth_audit_verdict": "pending_truth",
                    "truth_bucket": None,
                    "bucket_error": None,
                    "primary_path": [17, 18],
                    "heating_path": ["preheat", "accelerating"],
                    "latest_primary_bucket": 18,
                    "latest_timing_class": "bucket_hold_waiting_near_peak",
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
    assert row["source_replay_queue"] == "direct_nowcast_replay"
    assert row["replay_evidence_state"] == "current_truth_pending"
    assert row["replay_closed_rows"] == 1
    assert row["replay_exact_rows"] == 1
    assert row["replay_current_primary_path"] == [17, 18]
    assert payload["summary"]["by_replay_evidence_state"] == {"current_truth_pending": 1}


def test_source_drilldown_marks_shadow_only_nowcast_repair_class(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EFHK",
                    "city": "Helsinki",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 99,
                    "source_flags": "nowcast_conflict",
                    "freshest_source": "metar",
                    "freshest_age_min": 4,
                    "metar_age_min": 4,
                    "wu_age_min": 5,
                }
            ],
            "city_trust_matrix": [{"icao": "EFHK", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EFHK",
                    "source_flags": "nowcast_conflict",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "preview_blocking_reason": "preview gate blocked: nightly policy keeps this city in shadow-only mode",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 4,
                    "metar_age_min": 4,
                    "wu_age_min": 5,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "EFHK", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EFHK", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EFHK", "row_state": "observe_blocked"}]})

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
    assert row["root_cause"] == "nowcast_conflict"
    assert row["preview_policy_class"] == "shadow_only_policy"
    assert row["next_preview_policy_step"] == "keep shadow-only until current policy/evidence allows strict-review promotion"
    assert row["nowcast_repair_class"] == "shadow_policy_nowcast_review"
    assert row["nowcast_repair_tags"] == ["forecast_conflict", "shadow_only_policy"]
    assert row["next_nowcast_repair_step"] == "keep shadow-only until nowcast/observed disagreement is replayed through current policy"


def test_source_drilldown_marks_missing_policy_nowcast_repair_class(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    positioning = tmp_path / "current_positioning_matrix.csv"
    city_status = tmp_path / "city_status_matrix.csv"
    readiness = tmp_path / "confidence_activation_readiness.csv"
    promotion = tmp_path / "city_promotion_review.csv"
    maturity = tmp_path / "city_maturity_report.csv"
    readiness.write_text(
        "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
        "ready,stage_verdict,True,preview,ready,all criteria must pass\n",
        encoding="utf-8",
    )
    positioning.write_text("icao,city\nEFHK,Helsinki\n", encoding="utf-8")
    city_status.write_text("icao,city\nEFHK,Helsinki\n", encoding="utf-8")
    promotion.write_text("icao,city\nEFHK,Helsinki\n", encoding="utf-8")
    maturity.write_text("icao,city\n", encoding="utf-8")
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "WMKK",
                    "city": "Kuala Lumpur",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|nearby_all_stale|stale_metar",
                    "freshest_source": "wu",
                    "freshest_age_min": 4,
                    "metar_age_min": 37,
                    "wu_age_min": 3,
                }
            ],
            "city_trust_matrix": [{"icao": "WMKK", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "WMKK",
                    "source_flags": "nowcast_conflict|nearby_all_stale|stale_metar",
                    "issues": "weak_source_grade_D_obs_support_advisory|nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "preview_blocking_reason": "preview gate blocked: nightly policy rows are missing for this city",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 3,
                    "metar_age_min": 37,
                    "wu_age_min": 3,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "WMKK", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "WMKK", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "WMKK", "row_state": "observe_blocked"}]})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        positioning_csv=positioning,
        city_status_csv=city_status,
        readiness_csv=readiness,
        promotion_review_csv=promotion,
        maturity_report_csv=maturity,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["preview_policy_class"] == "policy_coverage_missing"
    assert row["next_preview_policy_step"] == "restore policy/maturity coverage before judging this as source-ready"
    assert row["policy_artifact_state"] == "policy_artifact_gap"
    assert row["policy_artifact_gaps"] == [
        "current_positioning_matrix",
        "city_status_matrix",
        "city_promotion_or_maturity",
    ]
    assert row["nowcast_repair_class"] == "repair_policy_rows_before_nowcast_promotion"
    assert row["nowcast_repair_tags"] == [
        "forecast_conflict",
        "missing_nightly_policy_rows",
        "stale_observed_support",
        "weak_observed_support",
        "wu_leads_stale_metar",
    ]
    assert row["next_nowcast_repair_step"] == "restore nightly policy rows, then compare nowcast against fresh observed heating path"


def test_source_drilldown_marks_base_config_error_before_nowcast_repair(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    positioning = tmp_path / "current_positioning_matrix.csv"
    city_status = tmp_path / "city_status_matrix.csv"
    readiness = tmp_path / "confidence_activation_readiness.csv"
    promotion = tmp_path / "city_promotion_review.csv"
    maturity = tmp_path / "city_maturity_report.csv"
    readiness.write_text(
        "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
        "ready,stage_verdict,True,preview,ready,all criteria must pass\n",
        encoding="utf-8",
    )
    positioning.write_text("icao,city\nKBKF,Denver\n", encoding="utf-8")
    city_status.write_text("icao,city\nKBKF,Denver\n", encoding="utf-8")
    promotion.write_text("icao,city\n", encoding="utf-8")
    maturity.write_text(
        "icao,city,maturity_stage,trade_readiness,base_status,blocking_reason\n"
        "KBKF,Denver,blocked_or_unknown,blocked,BASE_CONFIG_ERROR,missing_hourly_archive|missing_daily_archive\n",
        encoding="utf-8",
    )
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "reliability_score": 80,
                    "source_flags": "nowcast_conflict|stale_metar",
                    "freshest_source": "wu",
                    "freshest_age_min": 5,
                    "metar_age_min": 41,
                    "wu_age_min": 5,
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
                    "source_flags": "nowcast_conflict|stale_metar",
                    "issues": "weak_source_grade_D_obs_support_advisory|nowcast_conflict_advisory|preview_blocked",
                    "thermal_issues": "forecast_conflict",
                    "preview_blocking_gates": "base_config_error",
                    "preview_blocking_reason": "preview gate blocked: city base/config/data contract is not ready: missing_hourly_archive|missing_daily_archive",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 5,
                    "metar_age_min": 41,
                    "wu_age_min": 5,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "advisory_nowcast_conflict", "source_flags": "nowcast_conflict", "issues": "nowcast_conflict_advisory"}]})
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
        positioning_csv=positioning,
        city_status_csv=city_status,
        readiness_csv=readiness,
        promotion_review_csv=promotion,
        maturity_report_csv=maturity,
        generated_at_utc="2026-06-09T05:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "nowcast_conflict"
    assert row["preview_policy_class"] == "base_config_error"
    assert row["next_preview_policy_step"] == "repair hourly/daily archive and forecast-error-memory contract before source or strict-review promotion"
    assert row["nowcast_repair_class"] == "repair_base_config_before_nowcast_promotion"
    assert "base_config_error" in row["nowcast_repair_tags"]
    assert row["next_nowcast_repair_step"] == "repair city base/config/data contract before judging nowcast against observed trace"


def test_source_drilldown_separates_late_context_from_true_nowcast_conflict(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "late_context_conflict_watch",
                    "reliability_score": 93,
                    "source_flags": "nowcast_conflict|stale_metar|wu_metar_soft_divergence",
                    "freshest_source": "wu",
                    "freshest_age_min": 4,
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
                    "source_flags": "nowcast_conflict|stale_metar",
                    "issues": "late_context_conflict_advisory|preview_blocked",
                    "thermal_issues": "missing_temperature_trace|after_peak_or_closeout",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 4,
                }
            ]
        },
    )
    write_json(conflict, {"rows": [{"icao": "KBKF", "conflict_class": "late_context_conflict_watch", "source_flags": "nowcast_conflict", "issues": "late_context_conflict_advisory"}]})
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
    assert row["root_cause"] == "late_context_conflict"
    assert row["data_gap_type"] == "late_context_or_stale_observed_support"
    assert row["promotion_safety_state"] == "blocked_until_fresh_entry_window_context"
    assert row["thermal_issues"] == ["missing_temperature_trace", "after_peak_or_closeout"]
    assert "city is inside local entry window rather than post-peak/closeout context" in row["unblock_conditions"]


def test_source_drilldown_late_context_class_wins_over_stale_nowcast_advisory(tmp_path: Path) -> None:
    cal = tmp_path / "calibration.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    truth = tmp_path / "source_truth.json"
    settle = tmp_path / "settlement.json"
    tg = tmp_path / "tg.json"
    write_json(
        cal,
        {
            "source_scoring_table": [
                {
                    "icao": "EPWA",
                    "city": "Warsaw",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "source_conflict_class": "late_context_conflict_watch",
                    "reliability_score": 85,
                    "source_flags": "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict",
                    "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory|preview_blocked",
                    "freshest_source": "wu",
                    "freshest_age_min": 9,
                    "metar_age_min": 30,
                    "wu_age_min": 9,
                }
            ],
            "city_trust_matrix": [{"icao": "EPWA", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        response,
        {
            "rows": [
                {
                    "icao": "EPWA",
                    "source_conflict_class": "late_context_conflict_watch",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict",
                    "issues": "medium_source_grade_C_advisory|late_context_conflict_advisory|preview_blocked",
                    "fastest_obs_source": "wu",
                    "fastest_obs_age_min": 2,
                    "metar_age_min": 24,
                    "wu_age_min": 2,
                }
            ]
        },
    )
    write_json(
        conflict,
        {
            "rows": [
                {
                    "icao": "EPWA",
                    "conflict_class": "late_context_conflict_watch",
                    "source_flags": "nowcast_conflict",
                    "issues": "nowcast_conflict_advisory",
                }
            ]
        },
    )
    write_json(truth, {"rows": [{"source_name": "metar", "scored_rows": 12, "usable_hit_rate": 0.7}]})
    write_json(settle, {"rows": [{"icao": "EPWA", "source_match_status": "match"}]})
    write_json(tg, {"rows": [{"icao": "EPWA", "row_state": "observe_blocked"}]})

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
    assert row["root_cause"] == "late_context_conflict"
    assert row["repair_queue"] == "timing_wait"
    assert row["replay_priority"] == "watch"
    assert row["next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert row["data_gap_type"] == "late_context_or_stale_observed_support"


def test_probability_repair_flags_overconfident_bin(tmp_path: Path) -> None:
    prob = tmp_path / "probability.json"
    write_json(
        prob,
        {
            "summary": {"scored_observations": 61, "high_probability_observations": 61, "high_probability_misses": 52},
            "by_probability_bin": [
                {
                    "probability_bin": "60-69",
                    "n": 61,
                    "expected_hit_rate": 0.643,
                    "observed_hit_rate": 0.148,
                    "calibration_gap": -0.495,
                    "mean_brier": 0.37,
                    "quality": "miscalibrated_repair",
                }
            ],
        },
    )

    payload = probability.build_payload(probability_json=prob, generated_at_utc="2026-06-08T09:00:00+00:00")

    assert payload["rows"][0]["repair_action"] == "strong_overconfidence_repair"
    assert payload["rows"][0]["shadow_probability_cap"] == 45
    assert payload["trading_logic_changed"] is False


def test_settlement_city_verification_blocks_mismatch(tmp_path: Path) -> None:
    settle = tmp_path / "settlement.json"
    truth = tmp_path / "truth.json"
    closeout = tmp_path / "closeout.json"
    conflict = tmp_path / "conflict.json"
    write_json(settle, {"rows": [{"icao": "LLBG", "source_match_status": "mismatch", "issues": ["station_mismatch:LLBG!=XXXX"]}]})
    write_json(truth, {"rows": [truth_row(icao="LLBG")]})
    write_json(closeout, {"rows": []})
    write_json(conflict, {"rows": [{"icao": "LLBG", "source_role": "weather_fact_primary"}]})

    payload = settlement.build_payload(
        settlement_json=settle,
        truth_audit_json=truth,
        closeout_json=closeout,
        source_conflict_json=conflict,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert payload["rows"][0]["settlement_verification_status"] == "blocked_settlement_mismatch"
    assert payload["summary"]["blocked_icaos"] == ["LLBG"]


def test_consensus_shadow_reports_missing_history_without_inventing_uplift(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    decision = tmp_path / "decision.json"
    journal = tmp_path / "consensus.jsonl"
    write_json(truth, {"rows": [truth_row(icao="KAUS", primary_bucket=85, truth_bucket=85, bucket_error=0)]})
    write_json(decision, {"rows": [{"icao": "KAUS", "local_date": "2026-06-01", "primary_bucket": 85}]})

    payload = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert payload["summary"]["comparable_consensus_rows"] == 0
    assert payload["summary"]["verdict"] == "missing_consensus_history"
    assert payload["summary"]["new_snapshots_appended"] == 1
    assert payload["summary"]["journal_rows"] == 1
    assert payload["rows"][0]["comparison"] == "missing_consensus_history"


def test_consensus_shadow_compares_when_bucket_exists(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    decision = tmp_path / "decision.json"
    journal = tmp_path / "consensus.jsonl"
    write_json(truth, {"rows": [truth_row(icao="KAUS", primary_bucket=85, truth_bucket=90, bucket_error=-5)]})
    write_json(decision, {"rows": [{"icao": "KAUS", "local_date": "2026-06-01", "primary_bucket": 85, "consensus_bucket": 90}]})

    payload = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert payload["summary"]["comparable_consensus_rows"] == 1
    assert payload["summary"]["verdict"] == "consensus_shows_shadow_uplift"
    assert payload["summary"]["new_snapshots_appended"] == 1
    assert payload["rows"][0]["comparison"] == "consensus_beats_primary"


def test_consensus_shadow_journal_dedupes_snapshot_rows(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    decision = tmp_path / "decision.json"
    journal = tmp_path / "consensus.jsonl"
    write_json(truth, {"rows": [truth_row(icao="KAUS", primary_bucket=85, truth_bucket=90, bucket_error=-5)]})
    write_json(decision, {"rows": [{"icao": "KAUS", "local_date": "2026-06-01", "primary_bucket": 85, "consensus_bucket": 90}]})

    first = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )
    second = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert first["summary"]["new_snapshots_appended"] == 1
    assert second["summary"]["new_snapshots_appended"] == 0
    assert second["summary"]["journal_rows"] == 1
