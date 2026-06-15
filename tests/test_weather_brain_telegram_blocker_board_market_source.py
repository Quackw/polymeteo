from __future__ import annotations

from pathlib import Path

from tests.weather_brain_telegram_blocker_board_fixtures import build, preflip_row


def test_observe_only_primary_probability_low_without_candidate_bucket_surfaces_core_probability_blocker(
    tmp_path: Path,
) -> None:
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
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 19},
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                },
                strategy_core_blockers=["no_strategy_bucket_alignment"],
                blockers=["primary_probability_low:0.269", "runner_too_close:0.095"],
                weather_trust_verdict="weather_warns_against_bucket_chase",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "core_probability_too_low" in blockers
    assert "fragile_weather_context" in blockers
    assert "missing_candidate_bucket" in blockers
    assert row["primary_next_action"] == "raise core probability quality before TG; do not bridge thin probability blindly"
    assert row["model_quality_only"] is False


def test_blocker_board_prefers_candidate_bucket_market_when_candidate_bucket_exists(tmp_path: Path) -> None:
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
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 18},
                candidate_next_bucket=18,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                },
                candidate_bucket_market_comparison={
                    "market_compare_status": "market_not_pricing_candidate_yet",
                    "candidate_core_probability": 0.195256,
                    "candidate_market_yes_price": 0.0405,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.038,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["candidate_bucket"] == 18
    assert row["candidate_core_probability"] == 0.195256
    assert row["candidate_market_yes_price"] == 0.0405
    assert "missing_candidate_price" not in blockers
    assert "core_market_not_confirming_strategy" in blockers


def test_bucket_hold_waiting_near_peak_late_context_row_surfaces_fragile_weather_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="bucket_hold_waiting_near_peak",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="waiting_near_peak_confirmation",
                signal_state={"status": "cancelled"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.548828,
                    "candidate_market_yes_price": 0.44,
                    "candidate_market_verdict": "core_market_edge_watch",
                    "candidate_recent_lift_move": 0.015,
                },
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "not_active_pre_flip_shape" in blockers
    assert "signal_state_not_active" in blockers
    assert "not_in_entry_window" in blockers
    assert "fragile_weather_context" in blockers


def test_no_candidate_bucket_is_reported_as_missing_bucket_not_missing_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 72},
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": 0.0005,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert "missing_candidate_bucket" in blockers
    assert "missing_candidate_price" not in blockers


def test_source_blocked_row_surfaces_source_repair_instead_of_downstream_market_gaps(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_blocked_source"]},
                brain_verdict="brain_blocked_source",
                strategy_core_gate="weather_only_watch",
                strategy_alignment={
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 72,
                    "weather_brain_gate": "blocked_by_weather_brain_repair",
                },
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": 0.0005,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_repair_required" in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert "missing_candidate_bucket" not in blockers
    assert row["primary_next_action"] == "repair source/runtime context before Telegram candidate selection"
    assert "source/runtime repair is cleared" in row["telegram_unblock_criterion"]


def test_non_hard_source_context_replay_uses_replay_blocker_not_hard_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_blocked_source"]},
                brain_verdict="brain_blocked_source",
                strategy_core_gate="weather_only_watch",
                strategy_alignment={
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 72,
                    "weather_brain_gate": "blocked_by_weather_brain_repair",
                },
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": 0.0005,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "KLAX",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "root_cause": "taf_missing",
                "recommended_action": "restore or confirm missing TAF context before strong candidate promotion",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_context_replay" in blockers
    assert "source_repair_required" not in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert "missing_candidate_bucket" not in blockers
    assert row["primary_next_action"] == "restore or confirm missing TAF context before strong candidate promotion"
    assert row["model_quality_only"] is False


def test_source_preference_review_ready_uses_review_blocker_not_replay_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="UUWW",
                strategy_core_gate="strategy_entry_window_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy", "core_probability_too_low"],
            )
        ],
        source_reliability_rows=[
            {
                "icao": "UUWW",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_preference_review_ready" in blockers
    assert "source_context_replay" not in blockers
    assert "source_repair_required" not in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert row["primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["model_quality_only"] is False


def test_timing_wait_source_reliability_does_not_mask_core_quality_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="UUWW",
                strategy_core_gate="strategy_entry_window_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy", "core_probability_too_low"],
                market_comparison={
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_probability": 0.233491,
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.385,
                },
                weather_trust_verdict="fragile_heating_path_weather_risk",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "UUWW",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_context_replay" not in blockers
    assert "source_repair_required" not in blockers
    assert "source_preference_review_ready" not in blockers
    assert "core_market_not_confirming_strategy" in blockers
    assert "fallback_probability_surface" in blockers
    assert "core_probability_too_low" in blockers
    assert "fragile_weather_context" in blockers
    assert row["primary_next_action"] == (
        "refresh model/Herbie probability surface before treating this row as Telegram-ready"
    )


def test_runtime_source_background_repair_surfaces_source_blocker_before_missing_candidate_bucket(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled", "reasons": ["missing_primary_bucket"]},
                brain_verdict="brain_missing_bucket",
                strategy_core_gate="weather_only_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": None,
                },
                weather_trust_verdict="insufficient_weather_variables",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "runtime_source_background_repair",
                "root_cause": "stale_observation",
                "recommended_action": "restore freshness or keep city suppressed",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_repair_required" in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert "missing_candidate_bucket" not in blockers
    assert row["primary_next_action"] == "restore freshness or keep city suppressed"
    assert row["model_quality_only"] is False
