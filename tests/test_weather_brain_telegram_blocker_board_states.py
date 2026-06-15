from __future__ import annotations

from pathlib import Path

from tests.weather_brain_telegram_blocker_board_fixtures import build, preflip_row


def test_review_only_row_explains_core_gate_and_probability(tmp_path: Path) -> None:
    payload = build(tmp_path, preflip_rows=[preflip_row()])

    summary = payload["summary"]
    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert summary["review_only_rows"] == 1
    assert row["row_state"] == "review_only"
    assert "strategy_core_not_ready" in blockers
    assert "core_probability_too_low" in blockers
    assert row["primary_next_action"] == "repair upstream strategy/core confirmation before Telegram"
    assert "strategy_core_gate becomes strategy_core_ready" in row["telegram_unblock_criterion"]
    assert "candidate core probability clears Telegram threshold" in row["telegram_unblock_criterion"]


def test_non_money_lane_strategy_is_kept_out_of_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "post_peak_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.42,
                    "candidate_market_yes_price": 0.12,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "strategy_not_money_lane" in blockers


def test_core_market_unconfirmed_review_only_has_explicit_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="EFHK",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.27552,
                    "candidate_market_yes_price": 0.0015,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "review_only"
    assert "core_market_edge_unconfirmed" in blockers
    assert row["primary_next_action"] == "keep review-only until core_vs_market confirms the edge"


def test_telegram_ready_row_has_no_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                telegram_alert_candidate=True,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.42,
                    "candidate_market_yes_price": 0.12,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["row_state"] == "telegram_ready"
    assert row["blockers"] == []
    assert row["telegram_unblock_criterion"] == "candidate already satisfies Telegram blocker checks"
    assert payload["summary"]["telegram_ready_rows"] == 1


def test_probability_overconfidence_gate_issue_blocks_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                telegram_alert_candidate=True,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.64,
                    "candidate_market_yes_price": 0.22,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
        gate_rows=[
            {
                "icao": "LTFM",
                "issues": [
                    {
                        "issue_code": "telegram_probability_overconfidence_segment",
                        "severity": "P1",
                    }
                ],
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "gate_audit:telegram_probability_overconfidence_segment" in blockers
    assert "probability segment clears repair board" in row["telegram_unblock_criterion"]


def test_telegram_candidate_with_late_core_confidence_is_not_reported_as_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="EGLC",
                telegram_alert_candidate=True,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.41,
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_yes_price": 0.14,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "candidate_core_not_ready" in blockers
    assert "candidate core confidence is no longer late/source-blocked" in row["telegram_unblock_criterion"]


def test_preheat_probability_surface_row_with_candidate_core_not_ready_stays_model_quality_only(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="OPKC",
                city="Karachi",
                local_date="2026-06-14",
                alert_status="observe_only",
                alert_score=41,
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                candidate_next_bucket=36,
                candidate_bucket_market_comparison={
                    "candidate_core_probability": 0.224209,
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.105,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.005,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                strategy_core_blockers=[],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "OPKC",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fallback_probability_surface" in blockers
    assert "candidate_core_not_ready" in blockers
    assert row["model_quality_only"] is True


def test_review_only_low_core_bridge_is_not_reported_as_raw_core_probability_failure(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "aligned_upper_no_low_core_bridge:0.054:0.242",
                ],
                market_comparison={
                    "candidate_core_probability": 0.242216,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.0545,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0325,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="fragile_heating_path_weather_risk",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "review_only"
    assert "fallback_probability_surface" in blockers
    assert "review_only_low_core_bridge" in blockers
    assert "core_probability_too_low" not in blockers
    assert "fragile_weather_context" in blockers
    assert "review bridge either graduates on stronger probability/weather or stays review-only" in row["telegram_unblock_criterion"]
    assert "fresh model probability surface replaces fallback-only probability context" in row["telegram_unblock_criterion"]
    assert row["candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert row["model_quality_only"] is True


def test_review_only_low_core_bridge_can_be_inferred_without_reason_string(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[],
                market_comparison={
                    "candidate_core_probability": 0.242216,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.0545,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0325,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="fragile_heating_path_weather_risk",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "review_only"
    assert "fallback_probability_surface" in blockers
    assert "review_only_low_core_bridge" in blockers
    assert "core_probability_too_low" not in blockers
    assert "fragile_weather_context" in blockers


def test_observe_only_late_context_row_surfaces_fallback_probability_runtime_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_core_probability": 0.195256,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.435,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.03,
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fallback_probability_surface" in blockers
    assert row["candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert "fresh model/Herbie probability surface" in row["primary_next_action"]


def test_blocked_pre_flip_low_core_bridge_is_not_reported_as_raw_core_probability_failure(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                alert_status="pre_flip_strong",
                entry_timing_state="too_early_preheat",
                signal_state={"status": "active"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "core_edge:0.218",
                    "aligned_upper_no_low_core_bridge:0.025:0.244",
                ],
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_market_yes_price": 0.0255,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="supports_early_heating_path",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "not_in_entry_window" in blockers
    assert "review_only_low_core_bridge" in blockers
    assert "core_probability_too_low" not in blockers
    assert "review bridge either graduates on stronger probability/weather or stays review-only" in row["telegram_unblock_criterion"]


def test_observe_only_weather_warns_row_is_reported_as_observe_blocked_not_review_bridge(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "core_edge:0.263",
                ],
                market_comparison={
                    "candidate_core_probability": 0.268156,
                    "candidate_market_yes_price": 0.005,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                    "candidate_recent_lift_move": 0.0025,
                },
                weather_trust_verdict="weather_warns_against_bucket_chase",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "not_active_pre_flip_shape" in blockers
    assert "signal_state_not_active" in blockers
    assert "not_in_entry_window" in blockers
    assert "core_market_edge_unconfirmed" in blockers
    assert "fragile_weather_context" in blockers
    assert "review_only_low_core_bridge" not in blockers
    assert row["preflip_model_quality_only"] is False
    assert row["model_quality_only"] is True
