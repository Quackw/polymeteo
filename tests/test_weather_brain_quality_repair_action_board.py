from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_quality_repair_action_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(tmp_path: Path, *, probability_scored: int = 0) -> dict:
    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    write_json(
        calibration,
        {
            "executive_summary": {
                "forecast_scored_rows": 66,
                "overall_calibration_quality": "needs_penalty_or_review",
            },
            "forecast_calibration_report": {
                "by_city": [
                    {
                        "icao": "KAUS",
                        "rows": 4,
                        "quality": "needs_penalty_or_review",
                        "bias": -4.5,
                        "mae": 4.5,
                        "usable_hit_rate": 0.25,
                    }
                ]
            },
            "source_scoring_table": [
                {
                    "icao": "LLBG",
                    "operational_status": "blocked",
                    "conflict_class": "hard_source_conflict",
                    "reliability_score": 22,
                    "effective_brain_grade": "D",
                }
            ],
            "city_trust_matrix": [
                {
                    "icao": "LLBG",
                    "telegram_candidate_risk": "high",
                }
            ],
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P1",
                    "icao": "OEJN",
                    "brain_gaps": ["runner_up_too_close"],
                    "primary_repair": "tighten_primary_vs_runner_weather_separation",
                    "brain_verdict": "brain_uncertain",
                    "runner_gap": 0.02,
                    "surface_concentration": "surface_too_broad",
                    "weather_trust_verdict": "supports_early_heating_path",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": probability_scored, "current_observations": 12}})
    write_json(
        hardening,
        {
            "rows": [
                {
                    "segment": "city",
                    "icao": "KAUS",
                    "segment_value": "KAUS",
                    "cap_recommendation": "strong_shadow_confidence_cap",
                    "shadow_confidence_cap": 45,
                    "rows": 5,
                    "bias": -4.5,
                    "mae": 4.5,
                    "usable_hit_rate": 0.2,
                }
            ]
        },
    )
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "root_cause": "taf_conflict",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
                    "next_evidence_gate": "reconcile_taf_vs_observed_heating_path",
                    "resolution_class": "source_context_conflict",
                    "minimum_evidence_target": "TAF and observed heating path agree on active bucket",
                    "reliability_score": 70,
                    "source_truth_usable_hit_rate": 0.6,
                    "settlement_status": "settlement_match",
                }
            ]
        },
    )
    write_json(
        probability_repair,
        {
            "rows": [
                {
                    "segment": "probability_bin",
                    "segment_value": "60-69",
                    "repair_action": "strong_overconfidence_repair",
                    "n": 61,
                    "expected_hit_rate": 0.64,
                    "observed_hit_rate": 0.15,
                    "calibration_gap": -0.49,
                    "shadow_probability_cap": 45,
                }
            ]
        },
    )
    write_json(settlement, {"rows": []})
    write_json(
        consensus,
        {
            "summary": {
                "verdict": "missing_consensus_history",
                "truth_rows_30d": 10,
                "journal_rows": 0,
                "new_snapshots_appended": 0,
            },
            "rows": [],
        },
    )
    return board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )


def test_quality_repair_board_keeps_actions_read_only(tmp_path: Path) -> None:
    payload = build(tmp_path)

    assert payload["read_only"] is True
    assert payload["core_forecast_logic_changed"] is False
    assert payload["trading_logic_changed"] is False
    assert payload["telegram_sent"] == 0
    assert payload["orders_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False


def test_quality_repair_board_prioritizes_source_calibration_and_probability(tmp_path: Path) -> None:
    payload = build(tmp_path)
    rows = payload["rows"]

    assert any(row["domain"] == "source_reliability" and row["icao"] == "LLBG" for row in rows)
    assert any(row["domain"] == "forecast_calibration" and row["icao"] == "KAUS" for row in rows)
    assert any(row["domain"] == "probability_calibration" and row["priority"] == "P1" for row in rows)
    assert any(row["domain"] == "calibration_hardening" and row["icao"] == "KAUS" for row in rows)
    assert any(row["domain"] == "source_reliability_drilldown" and row["icao"] == "KBKF" for row in rows)
    assert any(row["domain"] == "probability_overconfidence" and row["priority"] == "P1" for row in rows)
    assert any(row["domain"] == "consensus_shadow" and row["priority"] == "P2" for row in rows)
    assert payload["summary"]["by_priority"]["P1"] >= 6

    source_action = next(row for row in rows if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KBKF")
    assert source_action["recommended_action"] == "reconcile_taf_vs_observed_heating_path"
    assert "resolution=source_context_conflict" in source_action["evidence"]
    assert "minimum_evidence=TAF and observed heating path agree on active bucket" in source_action["evidence"]


def test_quality_repair_board_does_not_add_probability_p1_when_scored(tmp_path: Path) -> None:
    payload = build(tmp_path, probability_scored=9)

    assert not any(
        row["domain"] == "probability_calibration"
        and row["issue"] == "probability_calibration_has_no_scored_observations"
        for row in payload["rows"]
    )


def test_quality_repair_board_downgrades_source_gap_when_drilldown_says_watch_only(tmp_path: Path) -> None:
    payload = build(tmp_path)

    gap_action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "OEJN")
    assert gap_action["priority"] == "P1"

    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    write_json(
        calibration,
        {
            "executive_summary": {},
            "source_scoring_table": [
                {
                    "icao": "KBKF",
                    "operational_status": "blocked",
                    "conflict_class": "hard_source_conflict",
                    "reliability_score": 70,
                    "effective_brain_grade": "D",
                }
            ],
            "city_trust_matrix": [{"icao": "KBKF", "telegram_candidate_risk": "high"}],
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P1",
                    "icao": "KBKF",
                    "brain_gaps": ["nowcast_or_source_conflict_blocks_brain", "pending_truth"],
                    "primary_repair": "resolve_nowcast_or_source_conflict_before_bucket_judgment",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.43,
                    "surface_concentration": "surface_concentrated",
                    "weather_trust_verdict": "late_weather_context_only",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 5}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                    {
                        "icao": "KBKF",
                        "operational_status": "blocked",
                        "telegram_candidate_risk": "high",
                        "source_hard_repair_required": False,
                        "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_queue": "timing_wait",
                    "root_cause": "late_context_conflict",
                    "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})

    payload = board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KBKF")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert "source_drilldown_watch_or_timing" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert "source_drilldown_root=late_context_conflict" in action["evidence"]
    source_action = next(row for row in payload["rows"] if row["domain"] == "source_reliability" and row["icao"] == "KBKF")
    assert source_action["priority"] == "P2"
    assert source_action["source_drilldown_downgrade"] is True
    drilldown_action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KBKF"
    )
    assert drilldown_action["priority"] == "P2"
    assert "source_drilldown_watch_or_timing" in drilldown_action["issue"]
    assert payload["summary"]["source_downgraded_gap_actions"] == 1
    assert payload["summary"]["source_downgraded_gap_action_icaos"] == ["KBKF"]
