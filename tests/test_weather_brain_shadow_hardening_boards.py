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
    assert city["usable_hit_count"] == 0
    assert city["wrong_bucket_count"] == 5
    assert city["high_confidence_wrong_count"] == 5
    assert city["wrong_bucket_rate"] == 1.0
    assert city["high_confidence_wrong_rate"] == 1.0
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
