from __future__ import annotations

from pathlib import Path

from tests.weather_brain_telegram_blocker_board_fixtures import build, preflip_row


def test_timing_or_truth_wait_prefers_source_reliability_action_for_primary_next_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                near_peak_confirmation_state="waiting_near_peak_confirmation",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 22},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_core_probability": 0.195256,
                    "candidate_market_yes_price": 0.415,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.0,
                },
                blockers=["bucket_hold_waiting_near_peak:temp_near_max,core_stable,no_clear_weather_upside"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fragile_weather_context" in blockers
    assert row["primary_next_action"] == "wait for fresh in-window context or repair stale observed support before promotion"


def test_model_quality_probability_blockers_override_background_source_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="HKO",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 32},
                strategy_core_blockers=["core_probability_too_low"],
                market_comparison={
                    "candidate_core_probability": 0.220296,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.595,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0,
                },
                weather_trust_verdict="weather_context_watch",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "HKO",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "recommended_action": "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fallback_probability_surface" in blockers
    assert "core_probability_too_low" in blockers
    assert row["primary_next_action"] == "raise core probability quality before TG; do not bridge thin probability blindly"


def test_low_core_bridge_action_overrides_background_source_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="OPKC",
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
                    "aligned_upper_no_low_core_bridge:0.19:0.243735",
                ],
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.19,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.015,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="weather_context_watch",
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
    assert "review_only_low_core_bridge" in blockers
    assert row["primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )


def test_hard_source_repair_action_overrides_low_core_bridge_action(tmp_path: Path) -> None:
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
                    "aligned_upper_no_low_core_bridge:0.177:0.202277",
                ],
                market_comparison={
                    "candidate_core_probability": 0.202277,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.177,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="weather_warns_against_bucket_chase",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": True,
                "current_flow_block_type": "hard_source_background_repair",
                "root_cause": "taf_conflict",
                "next_action": "resolve TAF vs observed heating path before bucket judgment",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert blockers[0] == "source_repair_required"
    assert "review_only_low_core_bridge" in blockers
    assert row["primary_next_action"] == "resolve TAF vs observed heating path before bucket judgment"


def test_observe_only_late_context_near_peak_shadow_keeps_fragile_weather_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                near_peak_confirmation_state="waiting_near_peak_confirmation",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 22},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_core_probability": 0.182943,
                    "candidate_market_yes_price": 0.42,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.0,
                },
                blockers=["bucket_hold_waiting_near_peak:temp_near_max,core_stable,no_clear_weather_upside"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "core_market_not_confirming_strategy" in blockers
    assert "fragile_weather_context" in blockers
    assert row["model_quality_only"] is True


def test_market_already_moved_row_is_not_model_quality_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="bucket_hold_strong",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="late_hold",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "printed_bucket_market_lag_v2"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.48885,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_market_yes_price": 0.997,
                    "candidate_market_verdict": "after_fact_price",
                    "candidate_recent_lift_move": 0.147,
                },
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "market_already_moved" in blockers
    assert row["model_quality_only"] is False
