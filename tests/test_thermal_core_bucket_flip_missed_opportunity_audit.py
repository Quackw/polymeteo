from __future__ import annotations

from scripts.thermal_core_bucket_flip_missed_opportunity_audit import (
    city_summaries,
    classify_missed,
    classify_plan,
)


def test_below_min_tick_miss_is_learn_only() -> None:
    recommendation, reason = classify_missed({"missed_reason": "entry_price_below_min:0.0050<0.0100"})

    assert recommendation == "below_min_tick_learn_only"
    assert "earlier detection" in reason


def test_pending_plan_stays_collection_only() -> None:
    recommendation, reason = classify_plan({}, {"status": "pending"})

    assert recommendation == "keep_collecting_closeout"
    assert "pending" in reason


def test_exit_status_stop_hit_is_shadow_loss() -> None:
    recommendation, reason = classify_plan({}, {"exit_status": "stop_hit", "paper_pnl_usd": -0.1})

    assert recommendation == "shadow_loss_or_flat"
    assert "loss" in reason


def test_city_summary_waits_for_pending_before_promotion() -> None:
    cities = city_summaries(
        [
            {
                "row_type": "paper_plan",
                "recommendation": "keep_collecting_closeout",
                "strategy": "bucket_flip_printed_YES",
                "region": "Asia",
                "city": "Busan",
                "icao": "RKPK",
            },
            {
                "row_type": "missed_entry",
                "recommendation": "below_min_tick_learn_only",
                "strategy": "bucket_flip_upper_NO",
                "region": "Asia",
                "city": "Busan",
                "icao": "RKPK",
            },
        ]
    )

    assert cities[0]["recommended_action"] == "wait_for_pending_closeout"
    assert cities[0]["paper_plans"] == 1
    assert cities[0]["missed_entries"] == 1
