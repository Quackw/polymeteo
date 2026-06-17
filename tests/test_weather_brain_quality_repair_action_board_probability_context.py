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


def test_quality_repair_board_caps_shadow_hardening_operator_queue_noise(tmp_path: Path) -> None:
    hardening_rows = [
        {
            "segment": "city_bucket",
            "icao": f"K{i:03d}",
            "segment_value": f"K{i:03d}",
            "cap_recommendation": "strong_shadow_confidence_cap",
            "shadow_confidence_cap": 45,
            "rows": 5,
            "bias": -4.5,
            "mae": 4.5,
            "usable_hit_rate": 0.2,
        }
        for i in range(30)
    ]
    payload = build(tmp_path, hardening_rows=hardening_rows)

    raw_hardening_rows = [row for row in payload["rows"] if row["domain"] == "calibration_hardening"]
    queue_hardening_rows = [row for row in payload["operator_queue"] if row["domain"] == "calibration_hardening"]

    assert len(raw_hardening_rows) == 30
    assert len(queue_hardening_rows) == 24
    assert payload["summary"]["shadow_cap_rows"] == 30
    assert payload["summary"]["operator_queue_suppressed_by_domain"] == {"calibration_hardening": 6}
    assert payload["summary"]["operator_queue_suppressed_rows"] == 6


def test_quality_repair_board_caps_forecast_calibration_operator_queue_noise(tmp_path: Path) -> None:
    forecast_calibration_rows = [
        {
            "icao": f"F{i:03d}",
            "rows": 5,
            "quality": "needs_penalty_or_review",
            "bias": -4.5,
            "mae": 4.5,
            "usable_hit_rate": 0.2,
        }
        for i in range(30)
    ]
    payload = build(tmp_path, forecast_calibration_rows=forecast_calibration_rows)

    raw_forecast_rows = [row for row in payload["rows"] if row["domain"] == "forecast_calibration"]
    queue_forecast_rows = [row for row in payload["operator_queue"] if row["domain"] == "forecast_calibration"]

    assert len(raw_forecast_rows) == 30
    assert len(queue_forecast_rows) == 24
    assert payload["summary"]["forecast_scored_rows"] == 66
    assert payload["summary"]["operator_queue_suppressed_by_domain"] == {"forecast_calibration": 6}
    assert payload["summary"]["operator_queue_suppressed_rows"] == 6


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
    assert payload["summary"]["active_current_probability_context_actions"] == 1
    assert payload["summary"]["downgraded_current_probability_context_actions"] == 0
    assert payload["summary"]["current_probability_context_icaos"] == ["UUWW"]
    assert payload["summary"]["active_current_probability_context_icaos"] == ["UUWW"]
    assert payload["summary"]["downgraded_current_probability_context_icaos"] == []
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
    assert uuww_action["operator_decision_basis"] == (
        "current_probability_context; market_verdict=core_probability_too_low; "
        "weather_trust=fragile_heating_path_weather_risk; surface_status=stale_local_date_available; "
        "core_confidence=core_confidence_low; "
        "core_errors=stale_herbie_probability_surface,fallback_probability_surface,low_core_confidence; "
        "keep TG/live strict until core-vs-market and weather trust confirm promotion"
    )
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


def test_quality_repair_board_downgrades_timing_only_probability_context(tmp_path: Path) -> None:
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
                "icao": "RJTT",
                "row_state": "blocked_pre_flip",
                "candidate_core_probability": 0.244281,
                "candidate_market_yes_price": 0.415,
                "candidate_probability_method": "herbie_probability_surface",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "weather_context_watch",
                "blockers": [
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
        strict_signal_rows=[
            {
                "icao": "RJTT",
                "paper_timing_label": "too_early_preheat",
                "diagnostic_blocker_class": "timing",
                "telegram_blockers": [
                    "not_in_entry_window",
                    "strategy_core_not_ready",
                    "core_market_not_confirming_strategy",
                    "core_probability_too_low",
                ],
            }
        ],
        bucket_probability_rows=[
            {
                "icao": "RJTT",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-16",
                "core_confidence": "core_confidence_low",
                "core_confidence_score": 34,
                "surface_width": 5,
                "surface_entropy": 0.803119,
            }
        ],
        core_error_rows=[
            {"icao": "RJTT", "error_type": "forward_core_false_positive"},
            {"icao": "RJTT", "error_type": "low_core_confidence"},
            {"icao": "RJTT", "error_type": "market_seen_but_core_probability_too_low"},
        ],
        tooling_readiness_summary={"verdict": "usable_with_gaps", "critical_missing": []},
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "RJTT"
    )
    assert action["priority"] == "P2"
    assert action["timing_only_probability_context"] is True
    assert "timing_only_probability_context" in action["issue"]
    assert action["recommended_action"].startswith("wait for a real entry window")
    assert "timing_label=too_early_preheat" in action["evidence"]
    assert payload["summary"]["current_probability_context_actions"] == 1
    assert payload["summary"]["active_current_probability_context_actions"] == 0
    assert payload["summary"]["downgraded_current_probability_context_actions"] == 1
    assert payload["summary"]["current_probability_context_icaos"] == ["RJTT"]
    assert payload["summary"]["active_current_probability_context_icaos"] == []
    assert payload["summary"]["downgraded_current_probability_context_icaos"] == ["RJTT"]


def test_quality_repair_board_downgrades_blocked_preflip_probability_context_with_timing_wait_source(tmp_path: Path) -> None:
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
                "icao": "RPLL",
                "row_state": "blocked_pre_flip",
                "candidate_core_probability": 0.231162,
                "candidate_market_yes_price": 0.465,
                "candidate_probability_method": "herbie_probability_surface",
                "candidate_market_verdict": "core_probability_too_low",
                "weather_trust_verdict": "weather_context_watch",
                "blockers": [
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
        source_drilldown_rows=[
            {
                "icao": "RPLL",
                "source_name": "metar",
                "operational_status": "conditional",
                "telegram_candidate_risk": "high",
                "root_cause": "timing_context",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "current_lane_exposure_state": "strict_blocked_by_timing",
                "current_flow_interpretation": "source context must be replayed or restored before strict/TG promotion",
                "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
                "resolution_class": "observed_source_split_replay_required",
            }
        ],
        paper_simulator_rows=[
            {
                "icao": "RPLL",
                "paper_timing_label": "too_early_preheat",
                "diagnostic_blocker_class": "timing",
                "telegram_blockers": [
                    "not_active_pre_flip_shape",
                    "signal_state_not_active",
                    "not_in_entry_window",
                    "strategy_core_not_ready",
                    "core_market_not_confirming_strategy",
                    "core_probability_too_low",
                ],
            }
        ],
        bucket_probability_rows=[
            {
                "icao": "RPLL",
                "probability_method": "herbie_probability_surface",
                "herbie_surface_status": "matched_current_local_date",
                "herbie_surface_local_date": "2026-06-16",
                "core_confidence": "core_confidence_medium",
                "core_confidence_score": 59,
                "surface_width": 5,
                "surface_entropy": 0.831961,
            }
        ],
        core_error_rows=[
            {"icao": "RPLL", "error_type": "forward_core_false_positive"},
            {"icao": "RPLL", "error_type": "market_seen_but_core_probability_too_low"},
        ],
        tooling_readiness_summary={"verdict": "usable_with_gaps", "critical_missing": []},
    )

    action = next(
        row for row in payload["rows"] if row["domain"] == "current_probability_context" and row["icao"] == "RPLL"
    )
    assert action["priority"] == "P2"
    assert action["source_drilldown_downgrade"] is True
    assert action["source_drilldown_timing_wait"] is True
    assert "source_drilldown_timing_wait" in action["issue"]
    assert action["recommended_action"] == "rerun_inside_local_entry_window_with_fresh_observed_support"
    assert payload["summary"]["active_current_probability_context_actions"] == 0
    assert payload["summary"]["downgraded_current_probability_context_actions"] == 1
    assert payload["summary"]["active_current_probability_context_icaos"] == []
    assert payload["summary"]["downgraded_current_probability_context_icaos"] == ["RPLL"]
