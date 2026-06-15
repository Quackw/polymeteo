from __future__ import annotations

from pathlib import Path

from tests.weather_brain_quality_repair_action_board_fixtures import build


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
