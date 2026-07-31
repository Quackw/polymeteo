from core.paper_decision_trace import build_decision_trace, case_trace_id


def test_case_trace_id_is_stable_for_same_city_market_and_token() -> None:
    first = case_trace_id(
        city="Tokyo", market_date="2026-07-31", token_id="token-35", bucket=35
    )
    second = case_trace_id(
        city="Tokyo", market_date="2026-07-31", token_id="token-35", bucket=35
    )

    assert first == second


def test_trace_measures_each_available_stage_without_blocking() -> None:
    trace = build_decision_trace(
        city="Tokyo",
        market_date="2026-07-31",
        token_id="token-35",
        bucket=35,
        weather_at_utc="2026-07-31T04:00:00Z",
        model_at_utc="2026-07-31T04:01:00Z",
        book_source_at_utc="2026-07-31T04:02:00Z",
        book_captured_at_utc="2026-07-31T04:02:05Z",
        paper_at_utc="2026-07-31T04:03:00Z",
        telegram_at_utc="2026-07-31T04:04:00Z",
        telegram_status="sent",
    )

    assert trace["lags"]["weather_to_model_seconds"] == 60.0
    assert trace["lags"]["book_source_to_book_captured_seconds"] == 5.0
    assert trace["lags"]["paper_to_telegram_seconds"] == 60.0
    assert trace["timestamp_anomalies"] == []
    assert trace["changes_eligibility"] is False


def test_trace_marks_timestamp_inversion_as_evidence_not_a_filter() -> None:
    trace = build_decision_trace(
        city="Tokyo",
        market_date="2026-07-31",
        token_id="token-35",
        weather_at_utc="2026-07-31T04:02:00Z",
        model_at_utc="2026-07-31T04:01:00Z",
    )

    assert trace["timestamp_anomalies"] == [
        "timestamp_inversion:weather_at_utc>model_at_utc"
    ]
    assert trace["observation_only"] is True
