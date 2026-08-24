from __future__ import annotations

import pytest

from core.paper_entry_normalization_v1 import (
    MIN_NOTIONAL_USD,
    SAFE_MIN_SHARES,
    normalize_paper_entry,
)


@pytest.mark.parametrize(("shares", "price"), [(2.0, 0.60), (3.0, 0.40), (4.0, 0.30)])
def test_notional_above_one_does_not_bypass_venue_minimum(shares: float, price: float) -> None:
    row = normalize_paper_entry(price=price, shares=shares, venue_min_shares=5.0)

    assert row["status"] == "NORMALIZED"
    assert row["final_shares"] == 5.0
    assert row["final_notional_usd"] >= MIN_NOTIONAL_USD


def test_one_share_cannot_reach_one_dollar_at_a_valid_binary_price() -> None:
    row = normalize_paper_entry(price=0.99, shares=1.0, venue_min_shares=5.0)

    assert row["status"] == "NORMALIZED"
    assert row["final_shares"] == 5.0


def test_five_shares_at_one_dollar_notional_are_unchanged() -> None:
    row = normalize_paper_entry(price=0.20, shares=5.0, venue_min_shares=5.0)

    assert row["status"] == "UNCHANGED"
    assert row["final_shares"] == 5.0


def test_below_both_thresholds_normalizes_instead_of_minimum_rejection() -> None:
    row = normalize_paper_entry(price=0.15, shares=5.0, venue_min_shares=5.0)

    assert row["status"] == "NORMALIZED"
    assert row["final_shares"] == float(SAFE_MIN_SHARES)
    assert row["reason"] is None


def test_normalizes_to_one_dollar_when_fewer_than_six_shares_are_needed() -> None:
    row = normalize_paper_entry(price=0.20, shares=3.0, venue_min_shares=5.0)

    assert row["final_shares"] == 5.0
    assert row["final_notional_usd"] == pytest.approx(1.0)


def test_normalizes_to_six_when_that_is_the_nearest_valid_size() -> None:
    row = normalize_paper_entry(price=0.15, shares=5.0, venue_min_shares=5.0)

    assert row["final_shares"] == 6.0
    assert row["final_notional_usd"] == pytest.approx(0.90)


def test_normal_request_is_unchanged() -> None:
    row = normalize_paper_entry(price=0.20, shares=5.25, venue_min_shares=5.0)

    assert row["status"] == "UNCHANGED"
    assert row["final_shares"] == 5.25


def test_hard_cost_cap_has_priority_over_normalization() -> None:
    row = normalize_paper_entry(
        price=0.70,
        shares=1.0,
        venue_min_shares=5.0,
        maximum_total_cost_usd=3.0,
    )

    assert row["status"] == "REJECTED"
    assert row["reason"] == "entry_normalization_hard_total_cost_cap_exceeded"
    assert "minimum" not in row["reason"]


def test_normalization_has_no_shadow_model_or_bucket_authority() -> None:
    row = normalize_paper_entry(price=0.15, shares=5.0, venue_min_shares=5.0)

    assert row["safety"] == {
        "paper_only": True,
        "decision_influence": False,
        "bucket_selection_changed": False,
        "shadow_model_influence": False,
    }
