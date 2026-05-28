from __future__ import annotations

from scripts.thermal_core_city_group_review import action_for_b_city, action_for_c_city


def test_c_group_keeps_bucket_flip_shadow_when_missed_rows_exist() -> None:
    action, rationale = action_for_c_city(
        "NZWN",
        quote_rows=[],
        missed_rows=[{"strategy": "bucket_flip_printed_YES"}],
    )

    assert action == "keep_shadow_collect_bucket_flip"
    assert "Bucket Flip" in rationale


def test_c_group_retires_late_repricing_from_entry() -> None:
    action, rationale = action_for_c_city(
        "KAUS",
        quote_rows=[{"scanner_block_reason": "no_price_above_review_cap:1.000>0.550;market_repriced_before_review:0.100->1.000"}],
        missed_rows=[],
    )

    assert action == "retire_late_repricing_from_entry"
    assert "missed-opportunity" in rationale


def test_b_group_prioritizes_review_eligible_rows() -> None:
    action, _rationale, score = action_for_b_city(
        "KLAX",
        quote_rows=[{"thermal_core_review_eligible": True}],
        shortlist_rows=[{"thermal_core_label": "confirmed_bucket_lag"}],
    )

    assert action == "manual_review_now"
    assert score > 0
