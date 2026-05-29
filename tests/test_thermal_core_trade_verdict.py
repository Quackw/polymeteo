from __future__ import annotations

from scripts.thermal_core_trade_verdict import build_trade_verdict


def base_row(**kwargs):
    row = {
        "thermal_core_label": "post_peak_upper_NO",
        "side": "NO",
        "bucket_c": 30,
        "actual_market_bucket": 27,
        "thermal_core_class": "post_peak_stall",
        "thermal_core_freshness_status": "fresh",
        "thermal_core_review_eligible": True,
        "market_shape_blocker": None,
    }
    row.update(kwargs)
    return row


def test_trade_verdict_allows_when_core_shape_and_price_ok() -> None:
    verdict = build_trade_verdict(base_row())

    assert verdict["trade_verdict"] == "review_allowed"
    assert verdict["trade_allowed"] is True
    assert verdict["trade_core_ok"] is True
    assert verdict["trade_shape_ok"] is True
    assert verdict["trade_price_ok"] is True


def test_trade_verdict_blocks_upper_no_when_core_target_not_above_actual() -> None:
    verdict = build_trade_verdict(base_row(bucket_c=27, actual_market_bucket=27))

    assert verdict["trade_verdict"] == "blocked_core"
    assert verdict["trade_core_ok"] is False
    assert "core_target_not_above_actual:27<=27" in verdict["trade_blockers"]


def test_trade_verdict_blocks_shape_before_price_noise() -> None:
    verdict = build_trade_verdict(
        base_row(
            market_shape_blocker="upper_no_neighbor_cliff:lower_yes=0.105,target_yes=0.885",
            thermal_core_review_eligible=False,
            thermal_core_review_reason="upper_no_neighbor_cliff:lower_yes=0.105,target_yes=0.885",
        )
    )

    assert verdict["trade_verdict"] == "blocked_shape"
    assert verdict["trade_shape_ok"] is False
    assert verdict["trade_price_ok"] is False


def test_trade_verdict_allows_printed_yes_when_target_matches_actual() -> None:
    verdict = build_trade_verdict(
        base_row(
            thermal_core_label="yes_ladder_hot",
            side="YES",
            bucket_c=20,
            actual_market_bucket=20,
            current_market_bucket=20,
            thermal_core_class="bucket_repricing",
        )
    )

    assert verdict["trade_verdict"] == "review_allowed"
    assert verdict["trade_allowed"] is True

