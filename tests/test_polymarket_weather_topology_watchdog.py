from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from market.project_polymarket_client import (
    PolymarketChildMarketTopology,
    PolymarketWeatherEventTopology,
)
from scripts.polymarket_weather_topology_watchdog import (
    flatten_topology_row,
    run_polymarket_weather_topology_watchdog,
)


def write_runtime(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "STATIONS = {",
                "    'EGLC': {",
                "        'name': 'London',",
                "        'polymarket_city': 'london',",
                "        'wu_location': 'EGLC:9:GB',",
                "        'source_url': 'https://www.wunderground.com/history/daily/gb/london/EGLC',",
                "        'resolution_note': 'Weather Underground Celsius',",
                "    },",
                "}",
                "TELEGRAM_ALERT_ICAOS = ('EGLC',)",
                "",
            ]
        ),
        encoding="utf-8",
    )


def test_topology_watchdog_discovers_page_slugs_and_child_market_gate(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.py"
    output_json = tmp_path / "watchdog.json"
    output_md = tmp_path / "watchdog.md"
    output_csv = tmp_path / "watchdog.csv"
    frozen = tmp_path / "frozen.json"
    write_runtime(runtime)

    event_payload = {
        "slug": "highest-temperature-in-london-on-may-20-2026",
        "title": "Highest temperature in London on May 20, 2026",
        "active": False,
        "closed": True,
        "description": "Resolution is based on Weather Underground station EGLC.",
        "resolutionSource": "https://www.wunderground.com/history/daily/gb/london/EGLC",
        "markets": [
            {
                "slug": "london-18c",
                "conditionId": "condition-123",
                "groupItemTitle": "18°C",
                "active": True,
                "closed": False,
                "acceptingOrders": True,
                "outcomes": json.dumps(["Yes", "No"]),
                "outcomePrices": json.dumps([0.4, 0.6]),
                "clobTokenIds": json.dumps(["yes-token", "no-token"]),
                "liquidityNum": "12",
                "volumeNum": "100",
                "orderPriceMinTickSize": "0.01",
                "orderMinSize": "5",
            }
        ],
    }

    def fetcher(url: str) -> str:
        if "weather/high-temperature" in url:
            return '<a href="/event/highest-temperature-in-london-on-may-20-2026">London</a>'
        if "/events/slug/" in url:
            return json.dumps(event_payload)
        return json.dumps([])

    payload = run_polymarket_weather_topology_watchdog(
        runtime_path=runtime,
        fetcher=fetcher,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        frozen_cohort_json=frozen,
        current_utc=datetime(2026, 5, 20, 12, tzinfo=timezone.utc),
    )

    assert payload["summary"]["visible_slugs"] == 1
    assert payload["summary"]["open_child_markets"] == 1
    row = payload["rows"][0]
    assert row["event_closed"] is True
    assert row["topology_status"] == "child_market_open"
    assert row["recommended_mode"] == "existing_policy_only"
    assert row["unit"] == "C"
    assert row["settlement_contract_status"] == "match"
    assert row["configured_settlement_station"] == "EGLC"
    assert row["polymarket_settlement_station"] == "EGLC"
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
    assert frozen.exists()


def test_topology_watchdog_uses_generated_station_slugs_when_listing_discovery_fails(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.py"
    output_json = tmp_path / "watchdog.json"
    output_md = tmp_path / "watchdog.md"
    output_csv = tmp_path / "watchdog.csv"
    frozen = tmp_path / "frozen.json"
    write_runtime(runtime)

    event_payload = {
        "slug": "highest-temperature-in-london-on-may-20-2026",
        "title": "Highest temperature in London on May 20, 2026",
        "active": True,
        "closed": False,
        "description": "Resolution is based on Weather Underground station EGLC.",
        "resolutionSource": "https://www.wunderground.com/history/daily/gb/london/EGLC",
        "markets": [
            {
                "slug": "london-18c",
                "conditionId": "condition-123",
                "groupItemTitle": "18°C",
                "active": True,
                "closed": False,
                "acceptingOrders": True,
                "outcomes": json.dumps(["Yes", "No"]),
                "outcomePrices": json.dumps([0.4, 0.6]),
                "clobTokenIds": json.dumps(["yes-token", "no-token"]),
                "liquidityNum": "12",
                "volumeNum": "100",
                "orderPriceMinTickSize": "0.01",
                "orderMinSize": "5",
            }
        ],
    }

    def fetcher(url: str) -> str | None:
        if "/events/slug/highest-temperature-in-london-on-may-20-2026" in url:
            return json.dumps(event_payload)
        return None

    payload = run_polymarket_weather_topology_watchdog(
        runtime_path=runtime,
        fetcher=fetcher,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        frozen_cohort_json=frozen,
        current_utc=datetime(2026, 5, 20, 12, tzinfo=timezone.utc),
    )

    summary = payload["summary"]
    assert summary["visible_page_status"] == "fetch_failed"
    assert summary["visible_slugs"] == 0
    assert summary["hidden_api_slugs"] == 0
    assert summary["generated_station_slugs"] == 1
    assert summary["generated_station_validated_rows"] == 1
    assert summary["listing_discovery_recovered_by_generated_slugs"] is True
    row = payload["rows"][0]
    assert row["slug"] == "highest-temperature-in-london-on-may-20-2026"
    assert "generated_station" in row["discovery_source"]
    assert row["topology_status"] == "child_market_open"


def test_topology_watchdog_uses_last_good_topology_when_refresh_empty(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.py"
    output_json = tmp_path / "watchdog.json"
    output_md = tmp_path / "watchdog.md"
    output_csv = tmp_path / "watchdog.csv"
    frozen = tmp_path / "frozen.json"
    last_good = tmp_path / "watchdog.last_good.json"
    last_good_quote_cache = tmp_path / "quote_cache.last_good.json"
    write_runtime(runtime)
    last_good.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-20T11:59:00+00:00",
                "summary": {
                    "validated_slugs": 1,
                    "open_child_markets": 1,
                    "tokenized_child_markets": 1,
                },
                "rows": [
                    {
                        "slug": "highest-temperature-in-london-on-may-20-2026",
                        "event_slug": "highest-temperature-in-london-on-may-20-2026",
                        "local_date": "2026-05-20",
                        "icao": "EGLC",
                        "city": "London",
                        "city_slug": "london",
                        "mapped_station": True,
                        "discovery_source": "generated_station",
                        "child_market_count": 1,
                        "tokenized_child_market_count": 1,
                        "open_child_market_count": 1,
                        "unit": "C",
                        "recommended_mode": "existing_policy_only",
                        "topology_status": "child_market_open",
                        "issues": [],
                        "child_markets": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    payload = run_polymarket_weather_topology_watchdog(
        runtime_path=runtime,
        fetcher=lambda _url: None,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        frozen_cohort_json=frozen,
        last_good_topology_json=last_good,
        last_good_quote_cache_json=last_good_quote_cache,
        current_utc=datetime(2026, 5, 20, 12, tzinfo=timezone.utc),
    )

    summary = payload["summary"]
    assert summary["visible_page_status"] == "fetch_failed"
    assert summary["topology_last_good_used"] is True
    assert summary["topology_last_good_generated_at_utc"] == "2026-05-20T11:59:00+00:00"
    assert summary["refresh_open_child_markets"] == 0
    assert summary["open_child_markets"] == 1
    assert payload["rows"][0]["topology_status"] == "child_market_open"


def test_topology_watchdog_reconstructs_topology_from_last_good_quote_cache(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.py"
    output_json = tmp_path / "watchdog.json"
    output_md = tmp_path / "watchdog.md"
    output_csv = tmp_path / "watchdog.csv"
    frozen = tmp_path / "frozen.json"
    last_good_topology = tmp_path / "watchdog.last_good.json"
    last_good_quote_cache = tmp_path / "quote_cache.last_good.json"
    write_runtime(runtime)
    last_good_quote_cache.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-20T11:59:00+00:00",
                "rows": [
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "city_slug": "london",
                        "local_date": "2026-05-20",
                        "event_slug": "highest-temperature-in-london-on-may-20-2026",
                        "market_slug": "london-18c",
                        "bucket_c": 18,
                        "bucket_label": "18°C",
                        "market_unit": "C",
                        "side": "YES",
                        "price": 0.4,
                        "token_id": "yes-token",
                        "yes_token_id": "yes-token",
                        "no_token_id": "no-token",
                        "condition_id": "condition-123",
                        "active": True,
                        "closed": False,
                        "accepting_orders": True,
                    },
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "city_slug": "london",
                        "local_date": "2026-05-20",
                        "event_slug": "highest-temperature-in-london-on-may-20-2026",
                        "market_slug": "london-18c",
                        "bucket_c": 18,
                        "bucket_label": "18°C",
                        "market_unit": "C",
                        "side": "NO",
                        "price": 0.6,
                        "token_id": "no-token",
                        "yes_token_id": "yes-token",
                        "no_token_id": "no-token",
                        "condition_id": "condition-123",
                        "active": True,
                        "closed": False,
                        "accepting_orders": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    payload = run_polymarket_weather_topology_watchdog(
        runtime_path=runtime,
        fetcher=lambda _url: None,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        frozen_cohort_json=frozen,
        last_good_topology_json=last_good_topology,
        last_good_quote_cache_json=last_good_quote_cache,
        current_utc=datetime(2026, 5, 20, 12, tzinfo=timezone.utc),
    )

    summary = payload["summary"]
    assert summary["topology_last_good_used"] is True
    assert summary["topology_last_good_source"] == "last_good_quote_cache_as_topology"
    assert summary["open_child_markets"] == 1
    assert summary["tokenized_child_markets"] == 1
    row = payload["rows"][0]
    assert row["topology_status"] == "child_market_open"
    assert row["child_markets"][0]["yes_token_id"] == "yes-token"
    assert row["child_markets"][0]["no_token_id"] == "no-token"


def test_topology_watchdog_does_not_skip_other_generated_cities_after_one_fetch_failure(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.py"
    output_json = tmp_path / "watchdog.json"
    output_md = tmp_path / "watchdog.md"
    output_csv = tmp_path / "watchdog.csv"
    frozen = tmp_path / "frozen.json"
    runtime.write_text(
        "\n".join(
            [
                "STATIONS = {",
                "    'EGLC': {'name': 'London', 'polymarket_city': 'london', 'wu_location': 'EGLC:9:GB', 'resolution_note': 'Weather Underground Celsius'},",
                "    'LFPG': {'name': 'Paris', 'polymarket_city': 'paris', 'wu_location': 'LFPB:9:FR', 'resolution_note': 'Weather Underground Celsius'},",
                "}",
                "TELEGRAM_ALERT_ICAOS = ('EGLC', 'LFPG')",
            ]
        ),
        encoding="utf-8",
    )
    paris_payload = {
        "slug": "highest-temperature-in-paris-on-may-20-2026",
        "title": "Highest temperature in Paris on May 20, 2026",
        "active": True,
        "closed": False,
        "description": "Resolution is based on Weather Underground station LFPG.",
        "resolutionSource": "https://www.wunderground.com/history/daily/fr/paris/LFPG",
        "markets": [
            {
                "slug": "paris-20c",
                "conditionId": "condition-paris",
                "groupItemTitle": "20°C",
                "active": True,
                "closed": False,
                "acceptingOrders": True,
                "outcomes": json.dumps(["Yes", "No"]),
                "outcomePrices": json.dumps([0.4, 0.6]),
                "clobTokenIds": json.dumps(["yes-token", "no-token"]),
                "liquidityNum": "12",
                "volumeNum": "100",
                "orderPriceMinTickSize": "0.01",
                "orderMinSize": "5",
            }
        ],
    }

    def fetcher(url: str) -> str | None:
        if "highest-temperature-in-london" in url:
            return None
        if "highest-temperature-in-paris" in url:
            return json.dumps(paris_payload)
        return None

    payload = run_polymarket_weather_topology_watchdog(
        runtime_path=runtime,
        fetcher=fetcher,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        frozen_cohort_json=frozen,
        current_utc=datetime(2026, 5, 20, 12, tzinfo=timezone.utc),
    )

    summary = payload["summary"]
    assert summary["generated_fetch_failures"] == 1
    assert summary["generated_skipped_after_probe_failed"] == 0
    assert summary["generated_station_validated_rows"] == 1
    assert {row["icao"]: row["topology_status"] for row in payload["rows"]}["LFPG"] == "child_market_open"


def test_topology_watchdog_maps_chengdu_shadow_station(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.py"
    output_json = tmp_path / "watchdog.json"
    output_md = tmp_path / "watchdog.md"
    output_csv = tmp_path / "watchdog.csv"
    frozen = tmp_path / "frozen.json"
    runtime.write_text(
        "\n".join(
            [
                "STATIONS = {",
                "    'ZUUU': {",
                "        'name': 'Chengdu / Shuangliu',",
                "        'polymarket_city': 'chengdu',",
                "        'wu_location': 'ZUUU:9:CN',",
                "        'resolution_note': 'Weather Underground whole-degree Celsius',",
                "        'tz': 'Asia/Shanghai',",
                "        'utc_offset': 8,",
                "    },",
                "}",
                "TELEGRAM_ALERT_ICAOS = ()",
            ]
        ),
        encoding="utf-8",
    )
    event_payload = {
        "slug": "highest-temperature-in-chengdu-on-may-23-2026",
        "title": "Highest temperature in Chengdu on May 23, 2026",
        "active": True,
        "closed": False,
        "description": "Resolution is based on Weather Underground station ZUUU.",
        "resolutionSource": "https://www.wunderground.com/history/daily/cn/chengdu/ZUUU",
        "markets": [
            {
                "slug": "chengdu-31c",
                "conditionId": "condition-chengdu",
                "groupItemTitle": "31°C",
                "active": True,
                "closed": False,
                "acceptingOrders": True,
                "outcomes": json.dumps(["Yes", "No"]),
                "outcomePrices": json.dumps([0.28, 0.74]),
                "clobTokenIds": json.dumps(["yes-token", "no-token"]),
                "liquidityNum": "720",
                "volumeNum": "17893",
                "orderPriceMinTickSize": "0.001",
                "orderMinSize": "5",
            }
        ],
    }

    def fetcher(url: str) -> str | None:
        if "highest-temperature-in-chengdu-on-may-23-2026" in url:
            return json.dumps(event_payload)
        return None

    payload = run_polymarket_weather_topology_watchdog(
        runtime_path=runtime,
        fetcher=fetcher,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        frozen_cohort_json=frozen,
        current_utc=datetime(2026, 5, 23, 3, tzinfo=timezone.utc),
    )

    row = payload["rows"][0]
    assert row["icao"] == "ZUUU"
    assert row["city_slug"] == "chengdu"
    assert row["unit"] == "C"
    assert row["topology_status"] == "child_market_open"
    assert row["recommended_mode"] == "shadow_only_existing_policy"


def _open_topology(*, slug: str, station: str, family: str = "WU") -> PolymarketWeatherEventTopology:
    if family == "HKO":
        source = "https://www.hko.gov.hk/en/cis/dailyExtract.htm"
        rule = "Resolution uses the Hong Kong Observatory HKO Daily Extract."
    else:
        source = f"https://www.wunderground.com/history/daily/pa/panama-city/{station}"
        rule = f"Resolution is based on Weather Underground station {station}."
    return PolymarketWeatherEventTopology(
        slug=slug,
        event_url=f"https://polymarket.com/event/{slug}",
        active=True,
        closed=False,
        resolution_source=source,
        rule_text=f"{rule} {source}",
        child_markets=[
            PolymarketChildMarketTopology(
                label="33",
                slug=f"{slug}-33c",
                active=True,
                closed=False,
                accepting_orders=True,
                yes_token_id="yes-token",
                no_token_id="no-token",
                min_tick=0.01,
                order_min_size=5.0,
                unit="C",
            )
        ],
    )


def test_panama_settlement_station_is_exact_mpmg_and_mpto_is_rejected() -> None:
    slug = "highest-temperature-in-panama-city-on-august-12-2026"
    cfg = {
        "name": "Panama City / Albrook",
        "polymarket_city": "panama-city",
        "source": "Weather Underground",
        "source_url": "https://www.wunderground.com/history/daily/pa/panama-city/MPMG",
        "resolution_note": "Weather Underground whole-degree Celsius at MPMG",
        "wu_location": "MPMG:9:PA",
    }
    good = flatten_topology_row(
        slug=slug,
        source="test",
        topology=_open_topology(slug=slug, station="MPMG"),
        city_to_icao={"panama-city": "MPMG"},
        cfg_by_icao={"MPMG": cfg},
        alert_icaos=set(),
    )
    wrong = flatten_topology_row(
        slug=slug,
        source="test",
        topology=_open_topology(slug=slug, station="MPTO"),
        city_to_icao={"panama-city": "MPMG"},
        cfg_by_icao={"MPMG": cfg},
        alert_icaos=set(),
    )

    assert good["settlement_contract_status"] == "match"
    assert good["polymarket_settlement_station"] == "MPMG"
    assert wrong["settlement_contract_status"] == "mismatch"
    assert wrong["topology_status"] == "settlement_contract_mismatch"
    assert wrong["recommended_mode"] == "shadow_only_settlement_contract_repair"
    assert "settlement_station_mismatch:MPMG!=MPTO" in wrong["issues"]


def test_hong_kong_hko_contract_does_not_accept_nearby_vhhh() -> None:
    slug = "highest-temperature-in-hong-kong-on-august-12-2026"
    cfg = {
        "name": "Hong Kong Observatory",
        "polymarket_city": "hong-kong",
        "source": "HKO Daily Extract",
        "source_url": "https://www.hko.gov.hk/en/cis/dailyExtract.htm",
        "resolution_note": "Hong Kong Observatory absolute daily maximum Celsius",
    }
    wrong = flatten_topology_row(
        slug=slug,
        source="test",
        topology=_open_topology(slug=slug, station="VHHH"),
        city_to_icao={"hong-kong": "HKO"},
        cfg_by_icao={"HKO": cfg},
        alert_icaos=set(),
    )

    assert wrong["settlement_contract_status"] == "mismatch"
    assert "settlement_source_family_mismatch:HKO!=WU" in wrong["issues"]
