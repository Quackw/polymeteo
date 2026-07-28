from work.notify_weather_ready_telegram import (
    ready_execution_blockers,
    strict_ready_blockers,
)


def ready_row(**overrides):
    row = {
        "launch_status": "READY_FOR_$1_CONFIRM",
        "hunt_status": "MANUAL_$1_REVIEW",
        "weather_alignment": "strong",
        "token_id": "token",
        "best_ask": "0.01",
        "book_depth_usd": "100",
        "fact_age_min": "1",
        "quote_age_min": "1",
        "book_age_min": "1",
        "bucket": "29",
    }
    row.update(overrides)
    return row


def test_ready_rejects_available_model_against_the_bucket():
    blockers = strict_ready_blockers(
        ready_row(ifs_available=True, ifs_status="against")
    )
    assert "IFS против этой корзины" in blockers


def test_ready_rejects_far_herbie_bucket_even_when_price_is_cheap():
    blockers = strict_ready_blockers(
        ready_row(
            bucket="34",
            herbie_available=True,
            herbie_best_bucket_c=31,
        )
    )
    assert "основная модель слишком далеко от корзины" in blockers


def test_ready_preflight_requires_fresh_executable_exit_path():
    blockers = ready_execution_blockers(
        ready_row(),
        {
            "signal_book_fetch_status": "ok",
            "signal_book_age_min": 6.4,
            "signal_book_best_bid": None,
            "signal_book_bid_depth_usd": 0,
            "signal_book_simulated_fill": {
                "fully_filled": True,
                "avg_price": 0.01,
            },
        },
    )
    assert "стакан перед отправкой устарел" in blockers
    assert "нет bid для выхода" in blockers


def test_ready_preflight_accepts_fresh_fill_and_exit_path():
    assert ready_execution_blockers(
        ready_row(),
        {
            "signal_book_fetch_status": "ok",
            "signal_book_age_min": 0.4,
            "signal_book_best_bid": 0.009,
            "signal_book_bid_depth_usd": 2,
            "signal_book_simulated_fill": {
                "fully_filled": True,
                "avg_price": 0.0104,
            },
        },
    ) == []
