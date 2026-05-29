from __future__ import annotations

from scripts.bucket_shape_guard import local_bucket_ladder_shape, strategy_shape_blocker


def quote(icao: str, bucket: int, yes: float, *, local_date: str = "2026-05-29") -> dict:
    return {
        "icao": icao,
        "local_date": local_date,
        "side": "YES",
        "bucket_c": bucket,
        "yes_price": yes,
        "no_price": round(1.0 - yes, 6),
    }


def test_shape_guard_blocks_far_upper_no_neighbor_cliff() -> None:
    candidate = {
        "icao": "KHOU",
        "local_date": "2026-05-29",
        "side": "NO",
        "thermal_core_label": "post_peak_upper_NO",
        "actual_market_bucket": 76,
        "bucket_c": 90,
    }

    shape = local_bucket_ladder_shape(
        candidate,
        [
            quote("KHOU", 76, 0.001),
            quote("KHOU", 89, 0.105),
            quote("KHOU", 90, 0.885),
        ],
    )

    assert shape["market_shape_target_yes"] == 0.885
    assert strategy_shape_blocker(candidate, shape) == "upper_no_neighbor_cliff:lower_yes=0.105,target_yes=0.885"


def test_shape_guard_allows_clean_printed_yes_ladder() -> None:
    candidate = {
        "icao": "LEMD",
        "local_date": "2026-05-29",
        "side": "YES",
        "thermal_core_label": "yes_ladder_hot",
        "actual_market_bucket": 35,
        "current_market_bucket": 35,
        "bucket_c": 35,
    }

    shape = local_bucket_ladder_shape(
        candidate,
        [
            quote("LEMD", 34, 0.02),
            quote("LEMD", 35, 0.24),
            quote("LEMD", 36, 0.30),
        ],
    )

    assert shape["market_shape_target_yes"] == 0.24
    assert strategy_shape_blocker(candidate, shape) is None


def test_shape_guard_blocks_printed_yes_when_target_is_not_actual_bucket() -> None:
    candidate = {
        "icao": "LEMD",
        "local_date": "2026-05-29",
        "side": "YES",
        "thermal_core_label": "confirmed_bucket_lag",
        "actual_market_bucket": 35,
        "current_market_bucket": 35,
        "bucket_c": 36,
    }

    shape = local_bucket_ladder_shape(candidate, [quote("LEMD", 35, 0.9), quote("LEMD", 36, 0.1)])

    assert strategy_shape_blocker(candidate, shape) == "yes_shape_target_not_actual_bucket"
