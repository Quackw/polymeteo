from work.notify_weather_ready_telegram import (
    build_paper_edge_message,
    build_message,
    fifth_layer_summary,
    ready_execution_blockers,
    ready_rows,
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


def test_ready_rejects_same_station_wrong_settlement_product():
    row = ready_row(
        city="Moscow",
        station="UUWW",
        side="BUY NO",
        source_alignment_status="same_station_wrong_product",
        source_alignment_reason=(
            "станция совпадает, но авиационная сводка не является "
            "расчётным продуктом рынка"
        ),
    )
    blockers = strict_ready_blockers(row)
    assert any(
        blocker.startswith("расчётный источник рынка ещё не подтвердил максимум")
        for blocker in blockers
    )


def test_wrong_settlement_product_is_preserved_as_rejected_observation():
    accepted, raw_count, rejected = ready_rows(
        [
            ready_row(
                city="Moscow",
                station="UUWW",
                side="BUY NO",
                source_alignment_status="same_station_wrong_product",
            )
        ]
    )
    assert raw_count == 1
    assert accepted == []
    assert rejected[0]["city"] == "Moscow"
    assert "расчётный источник рынка ещё не подтвердил максимум" in " ".join(
        rejected[0]["blockers"]
    )


def test_ready_keeps_verified_official_source_eligible():
    blockers = strict_ready_blockers(
        ready_row(
            station="CYYZ",
            source_alignment_status="verified_official_source",
        )
    )
    assert not any("расчётный источник рынка" in blocker for blocker in blockers)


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


def test_ready_message_includes_fifth_layer_explanation_without_changing_order_text():
    text = build_message(
        ready_row(
            city="Moscow",
            side="BUY YES",
            fifth_layer_summary=(
                "прогрев продолжается; сейчас 29°C, максимум 29°C"
            ),
        ),
        total_ready=1,
    )
    assert "Погода: прогрев продолжается" in text
    assert "Покупка только руками" in text


def test_fifth_layer_summary_keeps_the_warning_visible():
    summary = fifth_layer_summary(
        {
            "weather_snapshot": {"current_temp_c": 28, "observed_max_c": 29},
            "decision": {
                "verdict": "COOLING_STARTED",
                "hard_blocks": ["sustained cooling after the observed maximum"],
            },
        }
    )
    assert summary.startswith("началось охлаждение")
    assert "максимум 29°C" in summary
    assert "после достигнутого максимума держится охлаждение" in summary


def test_paper_edge_without_token_is_explicitly_not_ready_or_executable():
    text = build_paper_edge_message(
        {
            "city": "Jeddah",
            "side": "BUY YES",
            "bucket": "40",
            "price_cents": "6.5",
            "execution_proof": "watch_only",
            "_signal_book": {"signal_book_fetch_status": "missing_token"},
            "_paper_edge_execution_verified": False,
        },
        total_edges=1,
    )
    assert "НЕ READY" in text
    assert "Цена исходной идеи: 6.5" in text
    assert "Исполнимая цена сейчас: не подтверждена" in text
    assert "наблюдение без подтверждённого исполнения" in text


def test_paper_edge_shows_fresh_verified_fill_separately_from_source_price():
    text = build_paper_edge_message(
        {
            "city": "Jeddah",
            "side": "BUY YES",
            "bucket": "40",
            "price_cents": "6.5",
            "execution_proof": "fill_depth_ok",
            "_signal_book": {
                "signal_book_fetch_status": "ok",
                "signal_book_simulated_fill": {"avg_price": 0.85},
            },
            "_paper_edge_execution_verified": True,
        },
        total_edges=1,
    )
    assert "Цена исходной идеи: 6.5" in text
    assert "Исполнимая цена сейчас: 85.00c" in text
    assert "исполнение на $1 подтверждено" in text
