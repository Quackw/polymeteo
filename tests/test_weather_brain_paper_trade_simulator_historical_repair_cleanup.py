from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
    decision_row,
    preflip_row,
)


def test_summary_excludes_historical_repair_snapshot_cleared_rows_from_current_live_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                alignment_reason="source_repair_required",
                gap_priority="P1",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-14",
                primary_bucket=78,
                candidate_next_bucket=79,
                strategy_alignment_bucket=72,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                model_quality_only=True,
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
            )
        ],
        decision_rows=[
            decision_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-14",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["current_decision_repair_cleared"] is True
    assert row["historical_repair_snapshot_cleared"] is True
    assert row["effective_alignment_reason"] == "historical_repair_snapshot_cleared_by_current_decision"
    assert summary["historical_repair_snapshot_cleared_rows"] == 1
    assert summary["paper_money_lane_current_repair_focus_rows"] == 0
    assert summary["paper_money_lane_current_repair_focus_icaos"] == []
    assert summary["paper_money_lane_current_live_repair_focus_rows"] == 0
    assert summary["paper_money_lane_current_live_repair_focus_icaos"] == []


def test_summary_excludes_historical_preflip_not_selected_rows_from_post_window_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLGA",
                city="New York",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.012,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
                alignment_reason="source_repair_required",
                strategy_blockers=["source_repair_required"],
                gap_priority="P2",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLGA",
                local_date="2026-06-14",
                primary_bucket=88,
                candidate_next_bucket=89,
                strategy_alignment_bucket=68,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="pre_flip_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                model_quality_only=False,
                signal_state={"status": "weakened", "reasons": ["water_cloud_brake", "market_price_already_high"]},
                strategy_core_gate="strategy_entry_window_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.66,
                    "candidate_market_no_price": 0.34,
                    "candidate_core_probability": 0.27552,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_verdict": "market_richer_than_core",
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="KLGA",
                city="New York",
                local_date="2026-06-14",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "KLGA",
                "local_date": "2026-06-14",
                "strategy": "printed_bucket_market_lag_v2",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["historical_repair_snapshot_cleared"] is True
    assert row["effective_alignment_reason"] == "historical_repair_snapshot_cleared_by_current_decision"
    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}
