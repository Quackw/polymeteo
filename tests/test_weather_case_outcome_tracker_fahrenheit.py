from work.build_weather_case_outcome_tracker import classify, parse_bucket


def test_us_numeric_bucket_is_native_two_fahrenheit_range():
    assert parse_bucket("74", station="KSEA") == ("range", 74.0, "74-75F")
    assert parse_bucket("84", station="KBKF") == ("range", 84.0, "84-85F")


def test_seattle_no_74_loses_when_max_is_75f():
    candidate = {
        "station": "KSEA",
        "side": "BUY NO",
        "bucket": "74",
    }
    settlement = {
        "resolved_bucket": "75",
        "source": "test_official",
    }
    outcome, lesson = classify(
        candidate,
        None,
        None,
        None,
        settlement,
        {"market_timing_status": "after_local_day_end"},
    )
    assert outcome == "provisional_loss_exact_hit"
    assert "74-75F" in lesson


def test_us_no_range_wins_only_after_max_exceeds_upper_bound():
    candidate = {
        "station": "KBKF",
        "side": "BUY NO",
        "bucket": "84",
    }
    settlement = {
        "resolved_bucket": "86",
        "source": "test_official",
    }
    outcome, _ = classify(
        candidate,
        None,
        None,
        None,
        settlement,
        {"market_timing_status": "after_local_day_end"},
    )
    assert outcome == "provisional_win"


def test_celsius_numeric_bucket_remains_exact():
    assert parse_bucket("31", station="VILK") == ("exact", 31.0, "31")
