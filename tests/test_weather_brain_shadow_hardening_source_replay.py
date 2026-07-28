from __future__ import annotations

import json
import sys
from pathlib import Path

from scripts import weather_brain_calibration_hardening_board as calibration
from scripts import weather_brain_consensus_vs_primary_shadow_board as consensus
from scripts import weather_brain_probability_repair_board as probability
from scripts import weather_brain_settlement_city_verification_board as settlement
from scripts import weather_brain_source_reliability_drilldown_board as source

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_shadow_hardening_fixtures import truth_row, write_json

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
    intraday = tmp_path / "intraday.json"
    city_timing = tmp_path / "city_timing.json"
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
    write_json(intraday, {"summary": {}, "rows": []})
    write_json(city_timing, {"summary": {}, "rows": []})

    payload = source.build_payload(
        calibration_json=cal,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=truth,
        settlement_json=settle,
        tg_blocker_json=tg,
        intraday_replay_json=intraday,
        paper_sim_json=paper,
        strict_signal_json=strict,
        city_timing_json=city_timing,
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
