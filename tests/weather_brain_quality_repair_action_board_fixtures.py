from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_quality_repair_action_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    probability_scored: int = 0,
    probability_repair_rows: list[dict] | None = None,
    telegram_blocker_rows: list[dict] | None = None,
    strict_signal_rows: list[dict] | None = None,
    paper_simulator_rows: list[dict] | None = None,
    source_drilldown_rows: list[dict] | None = None,
    soft_support_summary: dict | None = None,
    core_error_rows: list[dict] | None = None,
    bucket_probability_rows: list[dict] | None = None,
    tooling_readiness_summary: dict | None = None,
    source_quality_execution_rows: list[dict] | None = None,
    source_quality_execution_summary: dict | None = None,
    go_no_go_summary: dict | None = None,
    hardening_rows: list[dict] | None = None,
    forecast_calibration_rows: list[dict] | None = None,
    gap_rows: list[dict] | None = None,
) -> dict:
    calibration = tmp_path / "calibration.json"
    gap = tmp_path / "gap.json"
    probability = tmp_path / "probability.json"
    hardening = tmp_path / "hardening.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    probability_repair = tmp_path / "probability_repair.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    strict_signal = tmp_path / "strict_signal.json"
    paper_simulator = tmp_path / "paper_simulator.json"
    soft_support = tmp_path / "soft_support.json"
    core_error = tmp_path / "core_error.json"
    bucket_probability = tmp_path / "bucket_probability.json"
    tooling_readiness = tmp_path / "tooling_readiness.json"
    settlement = tmp_path / "settlement.json"
    consensus = tmp_path / "consensus.json"
    source_quality_execution = tmp_path / "source_quality_execution.json"
    go_no_go = tmp_path / "go_no_go.json"
    write_json(
        calibration,
        {
            "executive_summary": {
                "forecast_scored_rows": 66,
                "overall_calibration_quality": "needs_penalty_or_review",
            },
            "forecast_calibration_report": {
                "by_city": forecast_calibration_rows
                if forecast_calibration_rows is not None
                else [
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
            "rows": gap_rows
            if gap_rows is not None
            else [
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
            "rows": hardening_rows
            if hardening_rows is not None
            else [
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
            "rows": source_drilldown_rows
            if source_drilldown_rows is not None
            else [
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
            "rows": probability_repair_rows
            if probability_repair_rows is not None
            else [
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
            ],
        },
    )
    write_json(telegram_blocker, {"rows": telegram_blocker_rows or []})
    write_json(strict_signal, {"rows": strict_signal_rows or []})
    write_json(paper_simulator, {"rows": paper_simulator_rows or []})
    write_json(soft_support, {"summary": soft_support_summary or {}})
    write_json(core_error, {"rows": core_error_rows or []})
    write_json(bucket_probability, {"rows": bucket_probability_rows or []})
    write_json(tooling_readiness, {"summary": tooling_readiness_summary or {}})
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
    write_json(
        source_quality_execution,
        {
            "summary": source_quality_execution_summary or {},
            "rows": source_quality_execution_rows or [],
        },
    )
    write_json(go_no_go, {"summary": go_no_go_summary or {}})
    return board.build_payload(
        calibration_json=calibration,
        gap_repair_json=gap,
        probability_json=probability,
        calibration_hardening_json=hardening,
        source_drilldown_json=source_drilldown,
        probability_repair_json=probability_repair,
        telegram_blocker_json=telegram_blocker,
        strict_signal_json=strict_signal,
        paper_simulator_json=paper_simulator,
        soft_support_json=soft_support,
        core_error_json=core_error,
        bucket_probability_core_json=bucket_probability,
        tooling_readiness_json=tooling_readiness,
        settlement_verification_json=settlement,
        consensus_shadow_json=consensus,
        source_quality_execution_json=source_quality_execution,
        go_no_go_json=go_no_go,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )
