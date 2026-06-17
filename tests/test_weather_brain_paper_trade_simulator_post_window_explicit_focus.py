from __future__ import annotations

from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim
from scripts.weather_brain_paper_trade_summary import summarize as summarize_paper_rows


def test_summary_excludes_explicit_post_window_lesson_only_rows(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "RKSI",
                "city": "Seoul",
                "local_date": "2026-06-17",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "candidate_bucket_mismatch_late_or_historical",
                "strategy_decision": "lesson_only",
                "promotion_target": "none",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 0
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == []
    assert summary["paper_money_lane_post_window_repair_focus_details"] == []
    assert summary["by_money_lane_post_window_repair_focus_class"] == {}


def test_summary_falls_back_to_explicit_intraday_pending_bucket_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "OPKC",
                "city": "Karachi",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "intraday_bucket_pending_after_window",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["OPKC"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "intraday_bucket_pending_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "OPKC",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "intraday_bucket_pending_after_window",
        }
    ]


def test_summary_falls_back_to_explicit_core_probability_market_confirmation_focus(
    tmp_path: Path,
) -> None:
    summary = summarize_paper_rows(
        [
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_signal_state",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                "paper_timing_label": "watch_only",
                "post_timing_repair_candidate": True,
                "post_timing_primary_blocker_class": "core_probability_market_confirmation_after_window",
            }
        ],
        strict_supported_permission=sim.STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=sim.SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=sim.TRIAL_SUPPORTED_PERMISSION,
        tradable_paper_permissions=sim.TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=sim.SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=sim.MONEY_LANE_STRATEGIES,
    )

    assert summary["paper_money_lane_post_window_repair_focus_rows"] == 1
    assert summary["paper_money_lane_post_window_repair_focus_icaos"] == ["RJTT"]
    assert summary["by_money_lane_post_window_repair_focus_class"] == {
        "core_probability_market_confirmation_after_window": 1
    }
    assert summary["paper_money_lane_post_window_repair_focus_details"] == [
        {
            "icao": "RJTT",
            "local_date": "2026-06-16",
            "diagnostic_blocker_class": "timing",
            "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
            "paper_timing_label": "watch_only",
            "post_window_repair_class": "core_probability_market_confirmation_after_window",
        }
    ]
