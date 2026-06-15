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
    assert source_action["recommended_action"] == "resolve TAF vs observed heating path before bucket judgment"
    assert source_action["next_action"] == source_action["recommended_action"]
    assert "resolution=source_context_conflict" in source_action["evidence"]
    assert "minimum_evidence=TAF and observed heating path agree on active bucket" in source_action["evidence"]


def test_quality_repair_board_exposes_summary_next_action_alias(tmp_path: Path) -> None:
    payload = build(tmp_path)

    assert payload["summary"]["next_action"] == payload["summary"]["next_focus"][0]["next_action"]
    assert payload["summary"]["next_action"] == payload["summary"]["next_focus"][0]["recommended_action"]


def test_quality_repair_board_prefers_runtime_action_for_hard_source_drilldown(tmp_path: Path) -> None:
    payload = build(tmp_path)
    rows = payload["rows"]
    source_action = next(row for row in rows if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KBKF")

    assert source_action["priority"] == "P1"
    assert source_action["recommended_action"] == "resolve TAF vs observed heating path before bucket judgment"
    assert "source_hard_repair_required=True" in source_action["evidence"]


def test_quality_repair_board_does_not_add_probability_p1_when_scored(tmp_path: Path) -> None:
    payload = build(tmp_path, probability_scored=9)

    assert not any(
        row["domain"] == "probability_calibration"
        and row["issue"] == "probability_calibration_has_no_scored_observations"
        for row in payload["rows"]
    )


def test_quality_repair_board_links_current_probability_blocker_to_repair_bin(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "UUWW",
                "row_state": "review_only",
                "candidate_core_probability": 0.233491,
                "candidate_market_yes_price": 0.385,
                "candidate_probability_method": "fallback_forecast_bucket_normal",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "UUWW"
    )
    assert action["priority"] == "P1"
    assert "probability_bin=20-29" in action["issue"]
    assert "medium_overconfidence_repair" in action["issue"]
    assert "core_probability_too_low" in action["issue"]
    assert "fragile_weather_context" in action["issue"]
    assert "expected=0.232595" in action["evidence"]
    assert "observed=0.080613" in action["evidence"]
    assert "shadow_probability_cap=55" in action["evidence"]
    assert action["read_only"] is True
    assert action["telegram_sent"] == 0
    assert action["orders_sent"] == 0
    assert action["live_flags_changed"] is False
    assert action["risk_limits_changed"] is False
    assert payload["summary"]["current_probability_context_actions"] == 1
    assert payload["summary"]["current_probability_context_icaos"] == ["UUWW"]
    focus_domains = [row["domain"] for row in payload["summary"]["next_focus"]]
    assert focus_domains.index("current_probability_context") < focus_domains.index("calibration_hardening")


def test_quality_repair_board_keeps_source_first_probability_context_secondary(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "candidate_core_probability": 0.202277,
                "candidate_market_yes_price": 0.42,
                "candidate_probability_method": "fallback_forecast_bucket_normal",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "blockers": [
                    "source_repair_required",
                    "fallback_probability_surface",
                    "review_only_low_core_bridge",
                    "fragile_weather_context",
                ],
            }
        ],
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "SBGR"
    )
    assert action["priority"] == "P2"
    assert "probability_bin=20-29" in action["issue"]
    assert "source_first" in action["issue"]
    assert "medium_overconfidence_repair" in action["issue"]
    assert "source_repair_required" not in action["issue"]


def test_quality_repair_board_promotes_soft_support_current_live_focus(tmp_path: Path) -> None:
    probability_rows = [
        {
            "segment": "probability_bin",
            "segment_value": "20-29",
            "repair_action": "medium_overconfidence_repair",
            "n": 5942,
            "expected_hit_rate": 0.232595,
            "observed_hit_rate": 0.080613,
            "calibration_gap": -0.151982,
            "shadow_probability_cap": 55,
        }
    ]
    payload = build(
        tmp_path,
        probability_repair_rows=probability_rows,
        telegram_blocker_rows=[
            {
                "icao": "CYYZ",
                "row_state": "observe_blocked",
                "candidate_core_probability": 0.243735,
                "candidate_market_yes_price": 0.345,
                "candidate_probability_method": "fallback_forecast_bucket_normal",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "weather_context_watch",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            },
            {
                "icao": "UUWW",
                "row_state": "review_only",
                "candidate_core_probability": 0.233491,
                "candidate_market_yes_price": 0.385,
                "candidate_probability_method": "fallback_forecast_bucket_normal",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            },
        ],
        soft_support_summary={
            "upstream_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "UUWW",
                    "current_repair_focus_class": "core_market_probability_surface_core_probability_fragile_current",
                    "diagnostic_blocker_class": "core_market",
                    "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                    "paper_timing_label": "entry_window",
                }
            ]
        },
        core_error_rows=[
            {
                "icao": "UUWW",
                "error_type": "stale_herbie_probability_surface",
                "severity": "medium",
                "next_action": "refresh current-day Herbie probability surface before trusting bucket-quality improvements",
            },
            {
                "icao": "UUWW",
                "error_type": "fallback_probability_surface",
                "severity": "low",
                "next_action": "prefer fresh Herbie/model probability surface when available",
            },
            {
                "icao": "UUWW",
                "error_type": "low_core_confidence",
                "severity": "medium",
                "next_action": "collect more weather/trace evidence before promotion",
            },
        ],
        bucket_probability_rows=[
            {
                "icao": "UUWW",
                "probability_method": "fallback_forecast_bucket_normal",
                "herbie_surface_status": "stale_local_date_available",
                "herbie_surface_local_date": None,
                "core_confidence": "core_confidence_low",
                "core_confidence_score": 34,
                "surface_width": 5,
                "surface_entropy": 0.901277,
            }
        ],
        tooling_readiness_summary={
            "verdict": "blocked",
            "critical_missing": ["pytest"],
        },
    )

    uuww_action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "UUWW"
    )
    assert uuww_action["current_live_repair_focus"] is True
    assert "current_live_repair_focus" in uuww_action["issue"]
    assert "current_repair_focus_class=core_market_probability_surface_core_probability_fragile_current" in uuww_action[
        "evidence"
    ]
    assert "soft-support focus annotation only" in uuww_action["safety"]
    assert uuww_action["probability_surface_runtime_context"] is True
    assert uuww_action["bucket_probability_method"] == "fallback_forecast_bucket_normal"
    assert uuww_action["herbie_surface_status"] == "stale_local_date_available"
    assert uuww_action["bucket_core_confidence"] == "core_confidence_low"
    assert uuww_action["core_error_types"] == [
        "stale_herbie_probability_surface",
        "fallback_probability_surface",
        "low_core_confidence",
    ]
    assert "core_errors=stale_herbie_probability_surface,fallback_probability_surface,low_core_confidence" in uuww_action[
        "issue"
    ]
    assert "herbie_surface_status=stale_local_date_available" in uuww_action["evidence"]
    assert "bucket_probability_method=fallback_forecast_bucket_normal" in uuww_action["evidence"]
    assert "bucket_core_confidence=core_confidence_low" in uuww_action["evidence"]
    assert "tooling_verdict=blocked" in uuww_action["evidence"]
    assert uuww_action["recommended_action"].startswith("refresh current-day Herbie/model probability surface")
    assert "probability surface context annotation only" in uuww_action["safety"]
    assert payload["summary"]["current_live_repair_focus_actions"] == 1
    assert payload["summary"]["current_live_repair_focus_icaos"] == ["UUWW"]
    assert payload["summary"]["probability_surface_runtime_context_actions"] == 1
    assert payload["summary"]["probability_surface_runtime_context_icaos"] == ["UUWW"]
    assert payload["summary"]["probability_surface_stale_icaos"] == ["UUWW"]
    assert payload["summary"]["probability_surface_missing_icaos"] == []
    assert payload["summary"]["probability_surface_status_by_icao"]["UUWW"]["herbie_surface_status"] == (
        "stale_local_date_available"
    )
    focus_pairs = [(row["domain"], row["icao"]) for row in payload["summary"]["next_focus"]]
    assert focus_pairs.index(("current_probability_context", "UUWW")) < focus_pairs.index(
        ("current_probability_context", "CYYZ")
    )


def test_quality_repair_board_uses_strict_signal_rows_for_probability_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "side": "YES",
                "preflip_candidate_core_probability": 0.272174,
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "preflip_candidate_market_verdict": "after_fact_price",
                "telegram_blockers": [
                    "not_active_pre_flip_shape",
                    "signal_state_not_active",
                    "not_in_entry_window",
                    "strategy_core_not_ready",
                    "fragile_weather_context",
                    "missing_candidate_bucket",
                ],
                "telegram_fragile_weather_context": True,
            }
        ],
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "SBGR"
    )
    assert action["priority"] == "P1"
    assert "probability_bin=20-29" in action["issue"]
    assert "strategy_core_not_ready" in action["issue"]
    assert "fragile_weather_context" in action["issue"]
    assert "core_probability=0.272174" in action["evidence"]
    assert "method=herbie_probability_surface" in action["evidence"]
    assert "market_verdict=after_fact_price" in action["evidence"]
    assert action["recommended_action"].startswith("keep TG/live suppressed")
    assert payload["summary"]["current_probability_context_icaos"] == ["SBGR"]


def test_quality_repair_board_attaches_current_surface_context_without_fallback_or_live_focus(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[],
        strict_signal_rows=[
            {
                "icao": "CYYZ",
                "preflip_candidate_core_probability": 0.220965,
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "preflip_candidate_market_verdict": "core_probability_too_low",
                "preflip_candidate_market_yes_price": 0.5,
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "row_state": "blocked_pre_flip",
                "telegram_blockers": [
                    "signal_state_not_active",
                    "strategy_core_not_ready",
                    "core_market_not_confirming_strategy",
                    "core_probability_too_low",
                    "fragile_weather_context",
                ],
                "telegram_fragile_weather_context": True,
            }
        ],
        core_error_rows=[
            {
                "icao": "CYYZ",
                "error_type": "forward_core_false_positive",
                "severity": "high",
            }
        ],
        bucket_probability_rows=[
            {
                "icao": "CYYZ",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_confidence_low",
                "core_confidence_score": 34,
                "surface_width": 5,
                "surface_entropy": 0.862262,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "CYYZ"
    )
    assert action["probability_surface_runtime_context"] is True
    assert action["bucket_probability_method"] == "herbie_probability_surface"
    assert action["herbie_surface_status"] == "matched_current_local_date"
    assert action["core_error_types"] == ["forward_core_false_positive"]
    assert "core_errors=forward_core_false_positive" in action["issue"]
    assert "bucket_probability_method=herbie_probability_surface" in action["evidence"]
    assert action["recommended_action"].startswith("current-day Herbie/model probability surface is refreshed")
    assert action["next_action"] == action["recommended_action"]
    assert payload["summary"]["probability_surface_current_icaos"] == ["CYYZ"]


def test_quality_repair_board_highlights_market_richer_than_core_when_surface_is_current(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[],
        strict_signal_rows=[
            {
                "icao": "CYYZ",
                "preflip_candidate_core_probability": 0.220965,
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "preflip_candidate_market_verdict": "core_probability_too_low",
                "preflip_candidate_market_yes_price": 0.52,
                "weather_trust_verdict": "weather_context_watch",
                "row_state": "blocked_pre_flip",
                "telegram_blockers": [
                    "signal_state_not_active",
                    "strategy_core_not_ready",
                    "core_market_not_confirming_strategy",
                    "core_probability_too_low",
                ],
            }
        ],
        core_error_rows=[
            {
                "icao": "CYYZ",
                "error_type": "forward_core_false_positive",
                "severity": "high",
            },
            {
                "icao": "CYYZ",
                "error_type": "market_richer_than_core",
                "severity": "medium",
            },
        ],
        bucket_probability_rows=[
            {
                "icao": "CYYZ",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_confidence_low",
                "core_confidence_score": 42,
                "surface_width": 5,
                "surface_entropy": 0.844734,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "CYYZ"
    )
    assert action["core_error_types"] == ["forward_core_false_positive", "market_richer_than_core"]
    assert "core_errors=forward_core_false_positive,market_richer_than_core" in action["issue"]
    assert action["recommended_action"].startswith(
        "current-day Herbie/model probability surface is refreshed, but market already prices richer than core"
    )
    assert action["next_action"] == action["recommended_action"]


def test_quality_repair_board_attaches_sbgr_strict_and_simulator_context_to_source_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        source_drilldown_rows=[
            {
                "icao": "SBGR",
                "source_name": "metar",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "nocturnal_daymax_taf_nowcast_conflict",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "nocturnal_daymax_replay",
                "source_replay_priority": "P2",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "city_timing_status": "preheat_wait",
                "next_evidence_gate": "replay_daytime_heating_vs_overnight_daymax",
                "resolution_class": "nocturnal_daymax_replay_required",
                "minimum_evidence_target": (
                    "daytime heating path, TAF/nowcast, and active bucket agree after overnight daymax replay"
                ),
            }
        ],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "preflip_candidate_core_probability": 0.272174,
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "preflip_candidate_market_verdict": "after_fact_price",
            }
        ],
        paper_simulator_rows=[
            {
                "icao": "SBGR",
                "telegram_blockers": [
                    "not_active_pre_flip_shape",
                    "signal_state_not_active",
                    "not_in_entry_window",
                    "strategy_core_not_ready",
                    "fragile_weather_context",
                    "missing_candidate_bucket",
                ],
                "telegram_fragile_weather_context": True,
            }
        ],
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "SBGR"
    )
    assert action["priority"] == "P2"
    assert action["source_drilldown_timing_wait"] is True
    assert action["strict_signal_context_attached"] is True
    assert action["paper_simulator_context_attached"] is True
    assert "strict_core_probability=0.272174" in action["evidence"]
    assert "strict_market_verdict=after_fact_price" in action["evidence"]
    assert "strict_probability_method=herbie_probability_surface" in action["evidence"]
    assert "paper_simulator_blockers=not_active_pre_flip_shape,signal_state_not_active" in action["evidence"]
    assert "fragile_weather_context" in action["evidence"]
    assert action["recommended_action"] == "replay_daytime_heating_vs_overnight_daymax"


def test_quality_repair_board_marks_refreshed_probability_surface_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "UUWW",
                "row_state": "review_only",
                "candidate_core_probability": 0.233491,
                "candidate_market_yes_price": 0.385,
                "candidate_probability_method": "fallback_forecast_bucket_normal",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        soft_support_summary={
            "upstream_money_lane_current_live_repair_focus_details": [
                {
                    "icao": "UUWW",
                    "current_repair_focus_class": "core_market_probability_surface_core_probability_fragile_current",
                    "diagnostic_blocker_class": "core_market",
                    "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                    "paper_timing_label": "entry_window",
                }
            ]
        },
        core_error_rows=[
            {
                "icao": "UUWW",
                "error_type": "forward_core_false_positive",
                "severity": "medium",
            },
            {
                "icao": "UUWW",
                "error_type": "low_core_confidence",
                "severity": "medium",
            },
            {
                "icao": "UUWW",
                "error_type": "market_seen_but_core_probability_too_low",
                "severity": "medium",
            },
        ],
        bucket_probability_rows=[
            {
                "icao": "UUWW",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_confidence_low",
                "core_confidence_score": 34,
                "surface_width": 4,
                "surface_entropy": 0.764373,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    uuww_action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "UUWW"
    )
    assert uuww_action["current_probability_surface_refreshed"] is True
    assert uuww_action["bucket_probability_method"] == "herbie_probability_surface"
    assert uuww_action["herbie_surface_status"] == "matched_current_local_date"
    assert "current_probability_surface_refreshed" in uuww_action["issue"]
    assert "core_errors=forward_core_false_positive,low_core_confidence,market_seen_but_core_probability_too_low" in uuww_action[
        "issue"
    ]
    assert "bucket_probability_method=herbie_probability_surface" in uuww_action["evidence"]
    assert "herbie_surface_status=matched_current_local_date" in uuww_action["evidence"]
    assert uuww_action["recommended_action"].startswith("current-day Herbie/model probability surface is refreshed")
    assert uuww_action["next_action"] == uuww_action["recommended_action"]
    assert payload["summary"]["probability_surface_current_icaos"] == ["UUWW"]
    assert payload["summary"]["probability_surface_missing_icaos"] == []


def test_quality_repair_board_downgrades_late_context_only_probability_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "row_state": "observe_blocked",
                "candidate_core_probability": 0.205993,
                "candidate_market_yes_price": 0.001,
                "candidate_probability_method": "herbie_probability_surface",
                "candidate_market_verdict": "core_context_only",
                "weather_trust_verdict": "late_weather_context_only",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        core_error_rows=[
            {
                "icao": "OPKC",
                "error_type": "forward_core_false_positive",
                "severity": "medium",
            },
            {
                "icao": "OPKC",
                "error_type": "late_core_context_only",
                "severity": "medium",
            },
        ],
        bucket_probability_rows=[
            {
                "icao": "OPKC",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_blocked_late",
                "core_confidence_score": 5,
                "surface_width": 3,
                "surface_entropy": 0.742029,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "OPKC"
    )
    assert action["priority"] == "P2"
    assert action["late_context_review_only"] is True
    assert "late_context_review_only" in action["issue"]
    assert action["recommended_action"].startswith(
        "current-day probability surface is refreshed, but this row is late-context/core-context-only"
    )
    assert action["next_action"] == action["recommended_action"]
    assert "late-context review-only downgrade" in action["safety"]


def test_quality_repair_board_downgrades_current_probability_timing_wait_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KDAL",
                "row_state": "observe_blocked",
                "candidate_core_probability": 0.263207,
                "candidate_market_yes_price": 0.0335,
                "candidate_probability_method": "herbie_probability_surface",
                "candidate_market_verdict": "core_market_edge_unconfirmed",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "KDAL",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "late_context_conflict_watch",
                "source_hard_repair_required": False,
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "city_timing_blocks_active_exposure": True,
                "city_timing_status": "preheat_wait",
                "resolution_class": "timing_wait",
                "next_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "current_flow_interpretation": "current row is waiting for fresh timing/truth context, not a hard source repair",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "timing_wait",
            }
        ],
        core_error_rows=[
            {
                "icao": "KDAL",
                "error_type": "weather_contradicts_chase",
                "severity": "medium",
            }
        ],
        bucket_probability_rows=[
            {
                "icao": "KDAL",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_watch_only",
                "core_confidence_score": 19,
                "surface_width": 2,
                "surface_entropy": 0.419671,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "KDAL"
    )
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_timing_wait"] is True
    assert "source_drilldown_timing_wait" in action["issue"]
    assert "resolution=timing_wait" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert action["next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert "source timing-wait downgrade" in action["safety"]


def test_quality_repair_board_downgrades_current_probability_timing_wait_gate_or_policy_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KDAL",
                "row_state": "observe_blocked",
                "candidate_core_probability": 0.263207,
                "candidate_market_yes_price": 0.033,
                "candidate_probability_method": "herbie_probability_surface",
                "candidate_market_verdict": "core_market_edge_unconfirmed",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "KDAL",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "late_context_conflict_watch",
                "source_hard_repair_required": False,
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "city_timing_blocks_active_exposure": False,
                "city_timing_status": "sniper_window_watch",
                "resolution_class": "timing_wait",
                "next_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "current_flow_interpretation": "current row is waiting for fresh timing/truth context, not a hard source repair",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "timing_wait",
            }
        ],
        core_error_rows=[
            {
                "icao": "KDAL",
                "error_type": "weather_contradicts_chase",
                "severity": "medium",
            }
        ],
        bucket_probability_rows=[
            {
                "icao": "KDAL",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_watch_only",
                "core_confidence_score": 19,
                "surface_width": 2,
                "surface_entropy": 0.419671,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "KDAL"
    )
    assert action["priority"] == "P2"
    assert action["source_drilldown_timing_wait"] is True
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"


def test_quality_repair_board_downgrades_current_probability_review_ready_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "30-39",
                "repair_action": "medium_overconfidence_repair",
                "n": 4200,
                "expected_hit_rate": 0.340402,
                "observed_hit_rate": 0.119279,
                "calibration_gap": -0.221123,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KLGA",
                "row_state": "observe_blocked",
                "candidate_core_probability": 0.390036,
                "candidate_market_yes_price": 0.0035,
                "candidate_probability_method": "herbie_probability_surface",
                "candidate_market_verdict": "core_market_edge_unconfirmed",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_edge_unconfirmed"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "KLGA",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "source_preference_review",
                "source_hard_repair_required": False,
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "city_timing_blocks_active_exposure": False,
                "resolution_class": "source_preference_review_ready",
                "next_action": "operator_review_source_preference_keep_tg_suppressed",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "current_flow_interpretation": "insufficient evidence for promotion; keep in watch/shadow mode",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "source_preference_review",
                "hard_source_diagnostic_class": "observed_source_preference_review_ready",
            }
        ],
        core_error_rows=[
            {
                "icao": "KLGA",
                "error_type": "low_core_confidence",
                "severity": "medium",
            },
            {
                "icao": "KLGA",
                "error_type": "market_seen_but_core_probability_too_low",
                "severity": "medium",
            },
        ],
        bucket_probability_rows=[
            {
                "icao": "KLGA",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_confidence_low",
                "core_confidence_score": 34,
                "surface_width": 3,
                "surface_entropy": 0.61724,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "KLGA"
    )
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_review_ready"] is True
    assert "source_drilldown_review_ready" in action["issue"]
    assert "resolution=source_preference_review_ready" in action["issue"]
    assert action["recommended_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert action["next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert "source review-ready downgrade" in action["safety"]


def test_quality_repair_board_downgrades_review_only_probability_review_ready_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        probability_repair_rows=[
            {
                "segment": "probability_bin",
                "segment_value": "20-29",
                "repair_action": "medium_overconfidence_repair",
                "n": 5942,
                "expected_hit_rate": 0.232595,
                "observed_hit_rate": 0.080613,
                "calibration_gap": -0.151982,
                "shadow_probability_cap": 55,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "row_state": "review_only",
                "candidate_core_probability": 0.208917,
                "candidate_market_yes_price": 0.48,
                "candidate_probability_method": "herbie_probability_surface",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "weather_context_watch",
                "blockers": [
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "SAEZ",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "source_preference_review",
                "source_hard_repair_required": False,
                "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                "city_timing_blocks_active_exposure": False,
                "resolution_class": "source_preference_review_ready",
                "next_action": "operator_review_source_preference_keep_tg_suppressed",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "current_flow_interpretation": "insufficient evidence for promotion; keep in watch/shadow mode",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_queue": "source_preference_review",
                "hard_source_diagnostic_class": "observed_source_preference_review_ready",
            }
        ],
        core_error_rows=[
            {
                "icao": "SAEZ",
                "error_type": "forward_core_false_positive",
                "severity": "medium",
            },
            {
                "icao": "SAEZ",
                "error_type": "low_core_confidence",
                "severity": "medium",
            },
            {
                "icao": "SAEZ",
                "error_type": "market_seen_but_core_probability_too_low",
                "severity": "medium",
            },
        ],
        bucket_probability_rows=[
            {
                "icao": "SAEZ",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-15",
                "core_confidence": "core_confidence_low",
                "core_confidence_score": 42,
                "surface_width": 5,
                "surface_entropy": 0.845471,
            }
        ],
        tooling_readiness_summary={
            "verdict": "usable_with_gaps",
            "critical_missing": [],
        },
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "SAEZ"
    )
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_review_ready"] is True
    assert "source_drilldown_review_ready" in action["issue"]
    assert action["recommended_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert action["next_action"] == "operator_review_source_preference_keep_tg_suppressed"


def test_quality_repair_board_attaches_hard_source_context_to_brain_gap(tmp_path: Path) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "LLBG",
                    "brain_gaps": ["pending_truth", "taf_observed_source_divergence_blocks_brain"],
                    "primary_repair": "reconcile_taf_metar_wu_pws_against_active_bucket_truth",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.11129,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_context_watch",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "source_name": "metar",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "root_cause": "taf_observed_source_divergence",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_repair",
                    "source_replay_priority": "P1",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: resolve TAF and observed-source divergence "
                        "against active bucket truth before promotion"
                    ),
                    "resolution_class": "multi_source_replay_required",
                    "minimum_evidence_target": (
                        "TAF, METAR/WU/PWS, and active bucket agree or noisy source is explicitly deweighted by replay"
                    ),
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})

    payload = board.build_payload(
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
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "LLBG")
    assert action["priority"] == "P0"
    assert action["source_drilldown_hard_context"] is True
    assert "source_hard_repair_required" in action["issue"]
    assert "resolution=multi_source_replay_required" in action["issue"]
    assert action["recommended_action"].startswith("weak_runtime_source_repair:")
    assert "source_drilldown_root=taf_observed_source_divergence" in action["evidence"]
    assert "source_replay_queue=hard_source_repair" in action["evidence"]
    assert "minimum_evidence=TAF, METAR/WU/PWS" in action["evidence"]
    assert "Telegram/live unchanged" in action["safety"]
    assert action["telegram_sent"] == 0
    assert action["orders_sent"] == 0
    assert action["live_flags_changed"] is False
    assert action["risk_limits_changed"] is False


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
    telegram_blocker = tmp_path / "telegram_blocker.json"
    strict_signal = tmp_path / "strict_signal.json"
    paper_simulator = tmp_path / "paper_simulator.json"
    soft_support = tmp_path / "soft_support.json"
    core_error = tmp_path / "core_error.json"
    bucket_probability = tmp_path / "bucket_probability.json"
    tooling_readiness = tmp_path / "tooling_readiness.json"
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
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})

    payload = board.build_payload(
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


def test_quality_repair_board_downgrades_review_ready_hard_source_gap(tmp_path: Path) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "KBKF",
                    "brain_gaps": ["pending_truth", "taf_conflict_blocks_brain"],
                    "primary_repair": "resolve_taf_conflict_against_observed_heating_path",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.111988,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_context_watch",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_name": "wu",
                    "operational_status": "blocked",
                    "telegram_candidate_risk": "high",
                    "root_cause": "taf_conflict",
                    "hard_source_diagnostic_class": "observed_source_preference_review_ready",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_operator_review",
                    "source_replay_priority": "P1",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: replay daytime heating against overnight daymax before source promotion"
                    ),
                    "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                    "resolution_class": "source_preference_review_ready",
                    "minimum_evidence_target": (
                        "metar has durable observed-source support and matches the current TAF-vs-observed split"
                    ),
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})

    payload = board.build_payload(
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
        generated_at_utc="2026-06-15T07:30:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KBKF")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_review_ready"] is True
    assert "source_drilldown_review_ready" in action["issue"]
    assert "resolution=source_preference_review_ready" in action["issue"]
    assert action["recommended_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert action["next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert "Telegram/live unchanged" in action["safety"]
    drilldown_action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KBKF"
    )
    assert drilldown_action["priority"] == "P2"
    assert drilldown_action["source_drilldown_review_ready"] is True
    assert payload["summary"]["source_downgraded_gap_action_icaos"] == ["KBKF"]


def test_quality_repair_board_downgrades_timing_wait_hard_source_gap(tmp_path: Path) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "KSEA",
                    "brain_gaps": ["nowcast_or_source_conflict_blocks_brain", "pending_truth"],
                    "primary_repair": "resolve_nowcast_or_source_conflict_before_bucket_judgment",
                    "brain_verdict": "brain_blocked_source",
                    "runner_gap": 0.111988,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_context_watch",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KSEA",
                    "source_name": "metar",
                    "operational_status": "conditional",
                    "telegram_candidate_risk": "high",
                    "root_cause": "late_context_conflict",
                    "source_hard_repair_required": True,
                    "source_alert_scope": "quality_repair_no_current_signal_exposure",
                    "source_replay_queue": "hard_source_repair",
                    "source_replay_priority": "P1",
                    "city_timing_blocks_active_exposure": True,
                    "city_timing_status": "post_close_block",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "runtime_repair_next_action": (
                        "weak_runtime_source_repair: wait for fresh in-window context or repair stale observed support before promotion"
                    ),
                    "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "resolution_class": "timing_wait",
                    "minimum_evidence_target": "fresh in-window source row and non-defaulted price",
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})

    payload = board.build_payload(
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
        generated_at_utc="2026-06-15T07:30:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KSEA")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_timing_wait"] is True
    assert "source_drilldown_timing_wait" in action["issue"]
    assert "resolution=timing_wait" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert action["next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    drilldown_action = next(
        row for row in payload["rows"] if row["domain"] == "source_reliability_drilldown" and row["icao"] == "KSEA"
    )
    assert drilldown_action["priority"] == "P2"
    assert drilldown_action["source_drilldown_timing_wait"] is True
    assert payload["summary"]["source_downgraded_gap_action_icaos"] == ["KSEA"]


def test_quality_repair_board_downgrades_temperature_trace_gap_when_source_drilldown_is_timing_wait(
    tmp_path: Path,
) -> None:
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
    write_json(calibration, {"executive_summary": {}, "source_scoring_table": [], "city_trust_matrix": []})
    write_json(
        gap,
        {
            "rows": [
                {
                    "priority": "P1",
                    "icao": "KAUS",
                    "brain_gaps": ["pending_truth", "temperature_trace_missing"],
                    "primary_repair": "restore_temperature_trace_before_bucket_judgment",
                    "brain_verdict": "brain_uncertain",
                    "runner_gap": 0.168084,
                    "surface_concentration": "surface_watchable",
                    "weather_trust_verdict": "weather_warns_against_bucket_chase",
                }
            ]
        },
    )
    write_json(probability, {"summary": {"scored_observations": 9}})
    write_json(hardening, {"rows": []})
    write_json(
        source_drilldown,
        {
            "rows": [
                {
                    "icao": "KAUS",
                    "operational_status": "conditional",
                    "telegram_candidate_risk": "high",
                    "root_cause": "late_context_conflict_watch",
                    "source_hard_repair_required": False,
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "city_timing_blocks_active_exposure": True,
                    "city_timing_status": "preheat_wait",
                    "resolution_class": "timing_wait",
                    "next_action": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                    "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
                    "minimum_evidence_target": "fresh in-window source row and non-defaulted price",
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "source_replay_queue": "timing_wait",
                }
            ]
        },
    )
    write_json(probability_repair, {"rows": []})
    write_json(telegram_blocker, {"rows": []})
    write_json(strict_signal, {"rows": []})
    write_json(paper_simulator, {"rows": []})
    write_json(soft_support, {"summary": {}})
    write_json(core_error, {"rows": []})
    write_json(bucket_probability, {"rows": []})
    write_json(tooling_readiness, {"summary": {}})
    write_json(settlement, {"rows": []})
    write_json(consensus, {"summary": {}})

    payload = board.build_payload(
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
        generated_at_utc="2026-06-15T07:30:00+00:00",
    )

    action = next(row for row in payload["rows"] if row["domain"] == "brain_gap_repair" and row["icao"] == "KAUS")
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_timing_wait"] is True
    assert "source_drilldown_timing_wait" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert action["next_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
