from core.wu_market_units import normalize_history_entry, wu_market_unit


def test_us_station_defaults_to_fahrenheit_when_old_config_omits_unit():
    assert wu_market_unit("KSFO", {"tz": "America/Los_Angeles"}) == "F"
    assert wu_market_unit("CYYZ", {"tz": "America/Toronto"}) == "C"


def test_whole_fahrenheit_value_is_not_reconstructed_from_rounded_celsius():
    row = normalize_history_entry(
        {
            "source_summary_max_c": 70.0,
            "source_summary_min_c": 55.0,
            "source_summary_bucket": 70,
        },
        market_unit="F",
    )

    assert row["source_summary_max_native"] == 70.0
    assert row["source_summary_max_market_unit"] == 70.0
    assert round(row["source_summary_max_c"], 6) == 21.111111
    assert row["source_summary_bucket_market_unit"] == 70
