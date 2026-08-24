from __future__ import annotations

from scripts.polymarket_settlement_source_audit import (
    build_row,
    first_sentence_with_resolution,
    infer_family,
    infer_unit,
    publication_rejection_reason,
)


def event(description: str) -> dict:
    return {"description": description, "active": True, "closed": False}


def test_hko_domain_is_not_misclassified_as_us_weather_gov() -> None:
    assert infer_family("https://www.weather.gov.hk/en/cis/climat.htm HKO Daily Extract") == "HKO"


def test_celsius_resolution_wins_over_toggle_help_text() -> None:
    rules = (
        "This market resolves to the highest temperature recorded by NOAA in degrees Celsius. "
        "To toggle between Fahrenheit and Celsius, click Switch to Metric Units."
    )
    assert infer_unit(event(rules), {}, rules) == "C"


def test_fahrenheit_resolution_is_read_from_resolution_clause() -> None:
    rules = "This market resolves to the highest temperature recorded at KLAX in degrees Fahrenheit."
    assert infer_unit(event(rules), {}, rules) == "F"


def test_hko_row_has_hko_family_station_and_celsius_unit() -> None:
    rules = (
        "This market will resolve to the temperature range that contains the highest temperature "
        "recorded by the Hong Kong Observatory in degrees Celsius. The resolution source is "
        "https://www.weather.gov.hk/en/cis/climat.htm Absolute Daily Max."
    )
    cfg = {
        "name": "Hong Kong",
        "polymarket_city": "hong-kong",
        "source": "Hong Kong Observatory Daily Extract",
        "source_url": "https://www.weather.gov.hk/en/cis/climat.htm",
        "tz": "Asia/Hong_Kong",
    }
    row = build_row("HKO", cfg, __import__("datetime").date(2026, 8, 3), event(rules))
    assert row["polymarket_resolution_family"] == "HKO"
    assert row["polymarket_station_hint"] == "HKO"
    assert row["configured_source_family"] == "HKO"
    assert row["configured_station_hint"] == "HKO"
    assert row["market_unit"] == "C"
    assert row["configured_market_unit"] == "C"
    assert row["source_match_status"] == "match"


def test_unit_mismatch_is_not_green() -> None:
    rules = "This market resolves to the highest temperature at KLAX in degrees Celsius."
    cfg = {
        "name": "Los Angeles",
        "polymarket_city": "los-angeles",
        "source": "Weather Underground (KLAX)",
        "source_url": "https://www.wunderground.com/history/daily/us/ca/los-angeles/KLAX",
        "tz": "America/Los_Angeles",
    }
    row = build_row("KLAX", cfg, __import__("datetime").date(2026, 8, 3), event(rules))
    assert row["source_match_status"] == "mismatch"
    assert "unit_mismatch:F!=C" in row["issues"]


def test_rule_excerpt_does_not_split_station_name_at_initial() -> None:
    rules = (
        "This market resolves from Daily Observations. This market will resolve to the "
        "highest temperature recorded at the William P. Hobby Airport Station in degrees "
        "Fahrenheit."
    )
    excerpt = first_sentence_with_resolution(rules)
    assert "William P. Hobby Airport Station" in excerpt


def test_all_missing_network_candidate_cannot_be_published() -> None:
    payload = {
        "summary": {
            "rows": 49,
            "matches": 0,
            "mismatches": 0,
            "event_missing": 49,
        }
    }
    assert publication_rejection_reason(payload) == "ALL_EVENTS_MISSING"


def test_partial_truthful_audit_is_publishable() -> None:
    payload = {
        "summary": {
            "rows": 49,
            "matches": 48,
            "mismatches": 0,
            "event_missing": 1,
        }
    }
    assert publication_rejection_reason(payload) == ""
