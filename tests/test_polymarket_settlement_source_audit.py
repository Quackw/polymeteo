from __future__ import annotations

from scripts.polymarket_settlement_source_audit import (
    build_audit,
    build_row,
    discover_temperature_event_slugs,
    first_sentence_with_resolution,
    infer_family,
    infer_unit,
    publication_rejection_reason,
    station_hint,
)
import scripts.polymarket_settlement_source_audit as audit_module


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


def test_noaa_site_query_wins_over_four_letter_words_in_station_name() -> None:
    rules = (
        "NOAA at Toronto Pearson INTL Airport Station "
        "https://www.weather.gov/wrh/timeseries?site=CYYZ"
    )
    assert station_hint(rules, "") == "CYYZ"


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


def test_temperature_page_discovery_deduplicates_exact_target_date() -> None:
    html = """
      <a href="/event/highest-temperature-in-jinan-on-august-26-2026">Jinan</a>
      <a href="/event/highest-temperature-in-zhengzhou-on-august-26-2026">Zhengzhou</a>
      <a href="/event/highest-temperature-in-jinan-on-august-27-2026">Tomorrow</a>
    """
    slugs = discover_temperature_event_slugs(
        target_dates=[__import__("datetime").date(2026, 8, 26)],
        page_fetcher=lambda _url: html,
    )
    assert slugs == [
        "highest-temperature-in-jinan-on-august-26-2026",
        "highest-temperature-in-zhengzhou-on-august-26-2026",
    ]


def _discovered_event(slug: str) -> dict:
    if "jinan" in slug:
        station = "ZSJN"
        source = "https://www.wunderground.com/history/daily/cn/jinan/ZSJN"
        provider = "the Jinan Yaoqiang International Airport Station"
    else:
        station = "ZHCC"
        source = "https://www.weather.gov/wrh/timeseries?site=ZHCC"
        provider = "NOAA at the Zhengzhou Xinzheng International Airport Station"
    return {
        "id": slug,
        "slug": slug,
        "active": True,
        "closed": False,
        "description": (
            f"This market resolves to the highest temperature recorded at {provider} "
            "in degrees Celsius."
        ),
        "resolutionSource": source,
    }


def test_discovered_markets_get_source_only_contracts_without_strategy_enablement(
    monkeypatch,
) -> None:
    monkeypatch.setattr(audit_module, "read_station_assignments", lambda: {"STATIONS": {}})
    slugs = [
        "highest-temperature-in-jinan-on-august-26-2026",
        "highest-temperature-in-zhengzhou-on-august-26-2026",
    ]

    def fetcher(url: str) -> str:
        slug = next(slug for slug in slugs if slug in url)
        return __import__("json").dumps(_discovered_event(slug))

    payload = build_audit(
        target_dates=[__import__("datetime").date(2026, 8, 26)],
        fetcher=fetcher,
        discovered_event_slugs=slugs,
    )
    assert payload["summary"]["source_contract_coverage_status"] == "PROVEN"
    assert payload["summary"]["discovered_event_covered_count"] == 2
    assert payload["summary"]["strategy_runtime_unconfigured_count"] == 2
    assert {row["icao"] for row in payload["rows"]} == {"ZSJN", "ZHCC"}
    assert all(row["strategy_runtime_station_configured"] is False for row in payload["rows"])
    assert all(row["paper_entry_allowed"] is False for row in payload["rows"])
    assert all(row["decision_influence"] is False for row in payload["rows"])


def test_discovered_event_without_exact_event_payload_breaks_coverage(monkeypatch) -> None:
    monkeypatch.setattr(audit_module, "read_station_assignments", lambda: {"STATIONS": {}})
    slugs = [
        "highest-temperature-in-jinan-on-august-26-2026",
        "highest-temperature-in-zhengzhou-on-august-26-2026",
    ]

    def fetcher(url: str) -> str | None:
        if slugs[0] in url:
            return __import__("json").dumps(_discovered_event(slugs[0]))
        return None

    payload = build_audit(
        target_dates=[__import__("datetime").date(2026, 8, 26)],
        fetcher=fetcher,
        discovered_event_slugs=slugs,
    )
    assert payload["summary"]["source_contract_coverage_status"] == "BROKEN"
    assert payload["summary"]["discovered_event_missing_count"] == 1
    assert payload["summary"]["discovered_event_missing_events"] == [slugs[1]]


def test_jinan_and_zhengzhou_are_source_configured_but_shadow_gated() -> None:
    stations = audit_module.read_station_assignments()["STATIONS"]
    target = __import__("datetime").date(2026, 8, 28)

    jinan = build_row(
        "ZSJN", stations["ZSJN"], target,
        _discovered_event("highest-temperature-in-jinan-on-august-28-2026"),
    )
    zhengzhou_event = _discovered_event(
        "highest-temperature-in-zhengzhou-on-august-28-2026"
    )
    zhengzhou_event["description"] = (
        "This market resolves to the highest temperature recorded by NOAA at the "
        "Zhengzhou Xinzheng International Airport Station in degrees Celsius. "
        "This market is for 28 Aug '26 and resolves from the Temp table."
    )
    zhengzhou = build_row("ZHCC", stations["ZHCC"], target, zhengzhou_event)

    assert jinan["source_match_status"] == "match"
    assert jinan["configured_source_family"] == "WU"
    assert jinan["strategy_runtime_station_configured"] is True
    assert stations["ZSJN"]["shadow_mode"] is True
    assert zhengzhou["source_match_status"] == "match"
    assert zhengzhou["configured_source_family"] == "NOAA_WRH"
    assert zhengzhou["strategy_runtime_station_configured"] is True
    assert stations["ZHCC"]["shadow_mode"] is True
