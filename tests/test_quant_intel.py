import json
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import tempfile

from market.project_polymarket_client import PolymarketOutcome
from scripts.quant_intel.liquidity_profiler import (
    QuantMarketSnapshot,
    append_market_snapshot_rows,
    build_market_snapshot_rows,
    classify_phase,
    discover_gamma_weather_event,
    event_matches_city_date,
    fetch_current_open_market,
    fetch_gamma_market_snapshot,
    fetch_live_market_quote,
    group_for_icao,
    local_time_for_offset,
    poll_market_quotes_once,
    get_cached_market_quote,
    normalize_market_kind,
)
from scripts.quant_intel.reversal_scanner import (
    HistoricalPricePoint,
    detect_sharp_reversal,
    find_reversal_alerts,
)


def _gamma_payload(*, liquidity="2500", volume_24h="700", yes_price="0.78"):
    return json.dumps(
        [
            {
                "title": "Highest temperature in London",
                "active": True,
                "closed": False,
                "volumeNum": "12000",
                "liquidityNum": liquidity,
                "volume24hr": volume_24h,
                "markets": [
                    {
                        "conditionId": "condition-123",
                        "groupItemTitle": "18°C or higher",
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps([yes_price, str(1 - float(yes_price))]),
                        "clobTokenIds": json.dumps(["yes-token", "no-token"]),
                    }
                ],
            }
        ]
    )


def test_liquidity_parser_handles_high_liquidity_gamma_payload():
    snapshot = fetch_gamma_market_snapshot(
        icao="EGLC",
        city_slug="london",
        target_date=datetime(2026, 4, 30).date(),
        fetcher=lambda url: _gamma_payload(liquidity="4200", volume_24h="900", yes_price="0.76"),
    )

    assert snapshot.ok is True
    assert snapshot.liquidity == 4200
    assert snapshot.volume_24h == 900
    assert snapshot.outcomes["≥18"] == 0.76


def test_liquidity_parser_keeps_low_liquidity_visible():
    snapshot = fetch_gamma_market_snapshot(
        icao="EGLC",
        city_slug="london",
        target_date=datetime(2026, 4, 30).date(),
        fetcher=lambda url: _gamma_payload(liquidity="12", volume_24h="3", yes_price="0.81"),
    )

    assert snapshot.ok is True
    assert snapshot.liquidity == 12
    assert snapshot.volume_24h == 3


def test_reversal_detector_fires_on_twenty_cent_drop_with_stable_forecast():
    fired, reason = detect_sharp_reversal(
        old_price=0.90,
        new_price=0.70,
        old_forecast=18.0,
        current_forecast=18.1,
    )

    assert fired is True
    assert reason == "price_drop>0.15"


def test_reversal_detector_ignores_five_cent_drop():
    fired, reason = detect_sharp_reversal(
        old_price=0.85,
        new_price=0.80,
        old_forecast=18.0,
        current_forecast=18.1,
    )

    assert fired is False
    assert reason == "price_move_small"


def test_find_reversal_alerts_returns_alert_for_mocked_market_drop():
    current = {
        "EGLC": QuantMarketSnapshot(
            icao="EGLC",
            city_slug="london",
            slug="highest-temperature-in-london-on-april-30-2026",
            event_url="https://polymarket.com/event/highest-temperature-in-london-on-april-30-2026",
            active=True,
            closed=False,
            liquidity=2500,
            volume_24h=900,
            outcomes={"≥18": 0.70},
            outcome_rows=[PolymarketOutcome(label="≥18", yes_price=0.70, raw_title="18°C or higher")],
        )
    }
    historical = {
        ("EGLC", "≥18"): HistoricalPricePoint(
            icao="EGLC",
            contract="≥18",
            price=0.90,
            forecast=18.0,
            timestamp_utc="2026-04-29T10:00:00Z",
        )
    }

    alerts = find_reversal_alerts(
        current_markets=current,
        historical=historical,
        forecasts={"EGLC": 18.1},
    )

    assert len(alerts) == 1
    assert alerts[0].icao == "EGLC"
    assert alerts[0].price_drop == 0.2


def test_rjtt_is_night_early_morning_when_utc_is_2200():
    group, offset = group_for_icao("RJTT")
    local_dt = local_time_for_offset(datetime(2026, 4, 29, 22, 0, tzinfo=timezone.utc), offset)

    assert group == "ASIAN_MORNING"
    assert local_dt.hour == 7
    assert classify_phase(local_dt) == "Night/Early Morning"


def test_qingdao_is_tracked_as_asia_market():
    from scripts.quant_intel.liquidity_profiler import CITY_SLUGS

    group, offset = group_for_icao("ZSQD")

    assert CITY_SLUGS["ZSQD"] == "qingdao"
    assert group == "ASIAN_MORNING"
    assert offset == 6


def test_market_inertia_no_radar_city_slugs_cover_active_targets():
    from scripts.quant_intel.liquidity_profiler import CITY_SLUGS

    expected = {
        "CYYZ": "toronto",
        "KBKF": "denver",
        "KSFO": "san-francisco",
        "MMMX": "mexico-city",
        "OEJN": "jeddah",
        "SAEZ": "buenos-aires",
        "SBGR": "sao-paulo",
        "VILK": "lucknow",
        "WSSS": "singapore",
        "ZBAA": "beijing",
        "ZHHH": "wuhan",
    }

    for icao, slug in expected.items():
        assert CITY_SLUGS[icao] == slug

    assert group_for_icao("CYYZ")[0] == "US_EAST"
    assert group_for_icao("KBKF")[0] == "US_MOUNTAIN"
    assert group_for_icao("KSFO")[0] == "US_PACIFIC"
    assert group_for_icao("WSSS") == ("ASIAN_MORNING", 6)
    assert group_for_icao("WMKK") == ("ASIAN_MORNING", 6)
    assert group_for_icao("RPLL") == ("ASIAN_MORNING", 6)


def test_current_open_market_can_prioritize_station_local_date():
    seen = []

    def fetcher(url):
        seen.append(url)
        return _gamma_payload(liquidity="4200", volume_24h="900", yes_price="0.76")

    snapshot = fetch_current_open_market(
        icao="RJTT",
        city_slug="tokyo",
        now_utc=datetime(2026, 4, 30, 18, 0, tzinfo=timezone.utc),
        target_dates=(datetime(2026, 5, 1).date(),),
        fetcher=fetcher,
    )

    assert snapshot.ok is True
    assert "may-1-2026" in seen[0]


def test_dynamic_market_discovery_filters_city_and_local_date():
    raw = json.dumps(
        [
            {
                "slug": "highest-temperature-in-london-on-april-30-2026",
                "title": "Highest temperature in London on April 30, 2026",
                "active": True,
                "closed": False,
                "markets": [],
            }
        ]
    )

    event, slug, error = asyncio.run(
        discover_gamma_weather_event(
            icao="EGLC",
            city_slug="london",
            target_date=datetime(2026, 4, 30).date(),
            fetcher=lambda url: raw,
        )
    )

    assert error is None
    assert slug == "highest-temperature-in-london-on-april-30-2026"
    assert event["title"].startswith("Highest temperature in London")


def test_lowest_temperature_markets_are_disabled_in_oracle():
    raw = json.dumps(
        [
            {
                "slug": "lowest-temperature-in-london-on-april-30-2026",
                "title": "Lowest temperature in London on April 30, 2026",
                "active": True,
                "closed": False,
                "markets": [],
            }
        ]
    )
    seen_urls = []

    def fetcher(url):
        seen_urls.append(url)
        return raw

    event, slug, error = asyncio.run(
        discover_gamma_weather_event(
            icao="EGLC",
            city_slug="london",
            target_date=datetime(2026, 4, 30).date(),
            market_kind="tmin",
            fetcher=fetcher,
        )
    )

    assert normalize_market_kind("tmin") == "tmax"
    assert event is None
    assert slug == "highest-temperature-in-london-on-april-30-2026"
    assert error == "event_not_found"
    assert all("lowest-temperature" not in url for url in seen_urls)


def test_live_quote_uses_clob_best_ask_and_depth_for_target_strike():
    gamma_raw = _gamma_payload(liquidity="4200", volume_24h="900", yes_price="0.76")
    book_raw = json.dumps({"asks": [{"price": "0.12", "size": "100"}, {"price": "0.15", "size": "200"}]})

    quote = asyncio.run(
        fetch_live_market_quote(
            icao="EGLC",
            city_slug="london",
            target_local_date="2026-04-30",
            target_strike=18.0,
            fetcher=lambda url: gamma_raw,
            clob_fetcher=lambda url: book_raw,
        )
    )

    assert quote.ok is True
    assert quote.condition_id is not None
    assert quote.yes_token_id == "yes-token"
    assert quote.best_yes_ask == 0.12
    assert quote.pool_size == 42.0


def test_live_quote_matches_fahrenheit_range_bucket():
    gamma_raw = json.dumps(
        [
            {
                "slug": "highest-temperature-in-seattle-on-may-21-2026",
                "title": "Highest temperature in Seattle on May 21?",
                "active": True,
                "closed": False,
                "markets": [
                    {
                        "conditionId": "condition-66-67",
                        "groupItemTitle": "66-67°F",
                        "active": True,
                        "closed": False,
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0.42", "0.58"]),
                        "clobTokenIds": json.dumps(["yes-66-67", "no-66-67"]),
                    }
                ],
            }
        ]
    )

    quote = asyncio.run(
        fetch_live_market_quote(
            icao="KSEA",
            city_slug="seattle",
            target_local_date="2026-05-21",
            target_strike=67.0,
            fetcher=lambda url: gamma_raw,
            clob_fetcher=lambda url: json.dumps({"asks": [{"price": "0.41", "size": "100"}]}),
        )
    )

    assert quote.ok is True
    assert quote.yes_token_id == "yes-66-67"
    assert quote.no_token_id == "no-66-67"
    assert quote.best_yes_ask == 0.41


def test_live_quote_matches_open_ended_fahrenheit_bucket():
    gamma_raw = json.dumps(
        [
            {
                "slug": "highest-temperature-in-dallas-on-may-21-2026",
                "title": "Highest temperature in Dallas on May 21?",
                "active": True,
                "closed": False,
                "markets": [
                    {
                        "conditionId": "condition-80",
                        "groupItemTitle": "80°F or higher",
                        "active": True,
                        "closed": False,
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0.62", "0.38"]),
                        "clobTokenIds": json.dumps(["yes-80", "no-80"]),
                    }
                ],
            }
        ]
    )

    quote = asyncio.run(
        fetch_live_market_quote(
            icao="KDAL",
            city_slug="dallas",
            target_local_date="2026-05-21",
            target_strike=81.0,
            fetcher=lambda url: gamma_raw,
            clob_fetcher=lambda url: json.dumps({"asks": [{"price": "0.60", "size": "100"}]}),
        )
    )

    assert quote.ok is True
    assert quote.yes_token_id == "yes-80"


def test_live_quote_reports_closed_target_strike_instead_of_not_found():
    gamma_raw = json.dumps(
        [
            {
                "slug": "highest-temperature-in-warsaw-on-july-3-2026",
                "title": "Highest temperature in Warsaw on July 3?",
                "active": True,
                "closed": False,
                "markets": [
                    {
                        "conditionId": "condition-25",
                        "groupItemTitle": "25°C",
                        "active": True,
                        "closed": True,
                        "acceptingOrders": False,
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0", "1"]),
                        "clobTokenIds": json.dumps(["yes-25", "no-25"]),
                    }
                ],
            }
        ]
    )

    quote = asyncio.run(
        fetch_live_market_quote(
            icao="EPWA",
            city_slug="warsaw",
            target_local_date="2026-07-03",
            target_strike=25.0,
            fetcher=lambda url: gamma_raw,
            clob_fetcher=lambda url: json.dumps({"asks": [{"price": "0.99", "size": "100"}]}),
        )
    )

    assert quote.ok is False
    assert quote.error == "target_strike_market_closed"


def test_market_quote_polling_populates_cache():
    gamma_raw = _gamma_payload(liquidity="4200", volume_24h="900", yes_price="0.76")

    asyncio.run(
        poll_market_quotes_once(
            [
                {
                    "icao": "EGLC",
                    "city_slug": "london",
                    "target_local_date": "2026-04-30",
                    "target_strike": 18.0,
                }
            ],
            fetcher=lambda url: gamma_raw,
            clob_fetcher=lambda url: json.dumps({"asks": [{"price": "0.11", "size": "100"}]}),
        )
    )

    cached = get_cached_market_quote("EGLC", 18.0, "2026-04-30")
    assert cached is not None
    assert cached.best_yes_ask == 0.11


def test_latam_weather_cities_have_timezone_groups():
    assert group_for_icao("SBGR") == ("LATAM_EAST", -6)
    assert group_for_icao("SAEZ") == ("LATAM_EAST", -6)
    assert group_for_icao("MMMX") == ("LATAM_CENTRAL", -9)


def test_market_snapshot_rows_have_exact_oracle_schema():
    gamma_raw = _gamma_payload(liquidity="4200", volume_24h="900", yes_price="0.76")
    quote = asyncio.run(
        fetch_live_market_quote(
            icao="EGLC",
            city_slug="london",
            target_local_date="2026-04-30",
            target_strike=18.0,
            fetcher=lambda url: gamma_raw,
            clob_fetcher=lambda url: json.dumps(
                {
                    "asks": [
                        {"price": "0.12", "size": "100"},
                        {"price": "0.15", "size": "200"},
                    ]
                }
            ),
        )
    )

    rows = build_market_snapshot_rows(
        [
            {
                "market_kind": "tmax",
                "icao": "EGLC",
                "city_slug": "london",
                "target_local_date": "2026-04-30",
                "target_strike": 18.0,
                "current_temp": 16.0,
                "expected_peak": 18.4,
                "wind_speed_knots": 8,
                "cloud_cover_category": "FEW",
            }
        ],
        [quote],
        timestamp_utc="2026-04-30T19:10:00+00:00",
    )

    assert list(rows[0].keys()) == [
        "timestamp",
        "market_kind",
        "icao",
        "local_date",
        "current_temp",
        "expected_peak",
        "wind_speed_knots",
        "cloud_cover_category",
        "target_strike",
        "yes_price",
        "no_price",
        "pool_size",
    ]
    assert rows[0]["yes_price"] == 12.0
    assert rows[0]["pool_size"] == 42.0


def test_market_snapshot_append_is_jsonl_safe():
    rows = [
        {
            "timestamp": "2026-04-30T19:10:00+00:00",
            "market_kind": "tmax",
            "icao": "EGLC",
            "local_date": "2026-04-30",
            "current_temp": 16.0,
            "expected_peak": 18.4,
            "wind_speed_knots": 8,
            "cloud_cover_category": "FEW",
            "target_strike": 18.0,
            "yes_price": 12.0,
            "no_price": 88.0,
            "pool_size": 42.0,
        }
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "market_snapshots.jsonl"
        written = asyncio.run(append_market_snapshot_rows(rows, path=path))
        payload = json.loads(path.read_text(encoding="utf-8").strip())

    assert written == 1
    assert payload["icao"] == "EGLC"
    assert payload["yes_price"] == 12.0
