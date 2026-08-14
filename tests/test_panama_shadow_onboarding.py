from __future__ import annotations

from datetime import datetime, timezone

import polymeteo_unified as pm
from core.market_source_passports import market_source_passport, physical_pass_source_check
from core.peak_timing_advisory import ICAO_TIMEZONES as PEAK_ICAO_TIMEZONES
from core.time_oracle import ICAO_TIMEZONES
from scripts.polymarket_connection_hub import build_health, build_quote_cache
from scripts.polymarket_weather_topology_watchdog import (
    build_station_indexes,
    discover_generated_station_slugs,
)
from work.wu_registry import WU_META


def test_panama_city_is_exact_mpmg_shadow_target_not_telegram_alert() -> None:
    cfg = pm.STATIONS["MPMG"]

    assert cfg["polymarket_city"] == "panama-city"
    assert cfg["wu_location"] == "MPMG:9:PA"
    assert cfg["tz"] == "America/Panama"
    assert cfg["not_interchangeable_with"] == "MPTO"
    assert cfg["shadow_mode"] is True
    assert "MPMG" not in pm.TELEGRAM_ACTIVE_ICAOS
    assert "MPMG" not in pm.TELEGRAM_ALERT_ICAOS
    assert ICAO_TIMEZONES["MPMG"] == "America/Panama"
    assert PEAK_ICAO_TIMEZONES["MPMG"] == "America/Panama"


def test_panama_city_registry_and_generated_market_slug_use_mpmg() -> None:
    city_to_icao, _ = build_station_indexes(pm.STATIONS)
    rows = discover_generated_station_slugs(
        {"MPMG": pm.STATIONS["MPMG"]},
        current_utc=datetime(2026, 8, 12, 12, tzinfo=timezone.utc),
    )

    assert city_to_icao["panama-city"] == "MPMG"
    assert rows == [
        {
            "slug": "highest-temperature-in-panama-city-on-august-12-2026",
            "source": "generated_station_today",
            "icao": "MPMG",
            "city_slug": "panama-city",
            "local_date": "2026-08-12",
        }
    ]


def test_panama_wu_and_source_passport_keep_mpto_context_only() -> None:
    passport = market_source_passport("MPTO", city="Panama City")

    assert WU_META["MPMG"]["location_id"] == "MPMG:9:PA"
    assert WU_META["MPMG"]["nearby_reference_station"] == "MPTO"
    assert passport.market_station == "MPMG"
    assert passport.settlement_station == "MPMG"
    assert passport.physical_pass_station == "MPMG"
    assert passport.live_temperature_station == "MPMG"
    assert passport.nearby_aviation_references == ("MPTO",)

    context = physical_pass_source_check(
        {
            "icao": "MPMG",
            "city": "Panama City",
            "weather_facts": {"observation_source_station": "MPTO"},
        }
    )
    exact = physical_pass_source_check(
        {
            "icao": "MPMG",
            "city": "Panama City",
            "weather_facts": {"observation_source_station": "MPMG"},
        }
    )

    assert context["physical_pass_allowed"] is False
    assert context["observation_source_role"] == "nearby_aviation_reference"
    assert exact["physical_pass_allowed"] is True


def test_mapped_panama_event_enters_quote_cache() -> None:
    generated = "2026-08-12T17:00:00+00:00"
    rows = [
        {
            "icao": "MPMG",
            "city": "Panama City / Albrook",
            "city_slug": "panama-city",
            "local_date": "2026-08-12",
            "unit": "C",
            "event_slug": "highest-temperature-in-panama-city-on-august-12-2026",
            "child_markets": [
                {
                    "label": "33°C",
                    "slug": "panama-city-33c",
                    "condition_id": "condition-33",
                    "yes_token_id": "yes-33",
                    "no_token_id": "no-33",
                    "yes_price": 0.23,
                    "no_price": 0.77,
                    "active": True,
                    "closed": False,
                    "accepting_orders": True,
                    "unit": "C",
                }
            ],
        }
    ]

    quotes = build_quote_cache(rows, generated_at_utc=generated)

    assert {row["quote_key"] for row in quotes} == {
        "MPMG|2026-08-12|YES|33",
        "MPMG|2026-08-12|NO|33",
    }


def test_unmapped_open_weather_market_is_visible_health_failure() -> None:
    generated = "2026-08-12T17:00:00+00:00"
    rows = [
        {
            "icao": "",
            "slug": "highest-temperature-in-new-city-on-august-12-2026",
            "event_slug": "highest-temperature-in-new-city-on-august-12-2026",
            "open_child_market_count": 4,
            "tokenized_child_market_count": 4,
            "child_markets": [],
        }
    ]
    topology = {
        "generated_at_utc": generated,
        "summary": {"open_child_markets": 4, "tokenized_child_markets": 4},
        "rows": rows,
    }

    health = build_health(
        topology_payload=topology,
        topology_rows=rows,
        quote_rows=[],
        generated_at_utc=generated,
        max_topology_age_sec=180,
    )

    assert health["status"] == "empty"
    assert "open_weather_event_unmapped" in health["issues"]
    assert health["unmapped_open_event_rows"] == 1
    assert health["unmapped_open_child_markets"] == 4
    assert health["unmapped_open_event_slugs"] == [
        "highest-temperature-in-new-city-on-august-12-2026"
    ]
