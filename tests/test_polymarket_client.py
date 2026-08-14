import unittest
from datetime import date

from market.project_polymarket_client import (
    decode_gamma_events,
    extract_weather_snapshot,
    extract_weather_topology,
    extract_visible_event_slugs_from_weather_page,
    fetch_weather_event_by_slug,
    fetch_weather_topology_by_slug,
    make_weather_slug,
    normalize_temperature_outcome,
)


class PolymarketClientTests(unittest.TestCase):
    def test_make_weather_slug_uses_polymarket_date_format(self):
        self.assertEqual(
            make_weather_slug("tel-aviv", date(2026, 4, 12)),
            "highest-temperature-in-tel-aviv-on-april-12-2026",
        )

    def test_normalize_temperature_outcomes(self):
        self.assertEqual(normalize_temperature_outcome("3°C or below"), "≤3")
        self.assertEqual(normalize_temperature_outcome("7°C or higher"), "≥7")
        self.assertEqual(normalize_temperature_outcome("6°C"), "6")

    def test_extract_weather_snapshot_from_gamma_event(self):
        events = [
            {
                "title": "Highest temperature in Moscow on April 11?",
                "volume": "16917",
                "liquidity": "1234.5",
                "markets": [
                    {
                        "groupItemTitle": "5°C",
                        "outcomes": '["Yes","No"]',
                        "outcomePrices": '["0.145","0.855"]',
                        "clobTokenIds": '["yes-token","no-token"]',
                    },
                    {
                        "groupItemTitle": "7°C or higher",
                        "outcomes": '["Yes","No"]',
                        "outcomePrices": '["0.35","0.65"]',
                    },
                ],
            }
        ]
        snapshot = extract_weather_snapshot(events, "highest-temperature-in-moscow-on-april-11-2026")
        self.assertTrue(snapshot.ok)
        self.assertEqual(snapshot.outcomes["5"], 0.145)
        self.assertEqual(snapshot.outcomes["≥7"], 0.35)
        self.assertEqual(snapshot.outcome_rows[0].token_id, "yes-token")

    def test_extract_weather_topology_keeps_event_closed_as_metadata(self):
        events = [
            {
                "slug": "highest-temperature-in-london-on-may-20-2026",
                "title": "Highest temperature in London on May 20, 2026",
                "active": False,
                "closed": True,
                "description": "Resolution is based on Weather Underground station EGLC.",
                "resolutionSource": "https://www.wunderground.com/history/daily/gb/london/EGLC",
                "markets": [
                    {
                        "slug": "child-18c",
                        "conditionId": "condition-123",
                        "groupItemTitle": "18°C",
                        "active": True,
                        "closed": False,
                        "acceptingOrders": True,
                        "outcomes": '["Yes","No"]',
                        "outcomePrices": '["0.45","0.55"]',
                        "clobTokenIds": '["yes-token","no-token"]',
                        "orderPriceMinTickSize": "0.01",
                        "orderMinSize": "5",
                        "liquidityNum": "10",
                    }
                ],
            }
        ]
        topology = extract_weather_topology(events, "highest-temperature-in-london-on-may-20-2026")

        self.assertTrue(topology.ok)
        self.assertTrue(topology.closed)
        self.assertEqual(topology.child_market_count, 1)
        self.assertEqual(topology.open_child_market_count, 1)
        self.assertEqual(topology.child_markets[0].unit, "C")
        self.assertTrue(topology.child_markets[0].child_market_open)
        self.assertEqual(topology.resolution_source, "https://www.wunderground.com/history/daily/gb/london/EGLC")
        self.assertIn("station EGLC", topology.rule_text)

    def test_visible_weather_page_slug_extraction(self):
        html = '<a href="/event/highest-temperature-in-london-on-may-20-2026">London</a>'
        self.assertEqual(
            extract_visible_event_slugs_from_weather_page(html),
            ["highest-temperature-in-london-on-may-20-2026"],
        )

    def test_fetch_weather_event_by_slug_uses_fetcher(self):
        payload = '[{"markets":[{"groupItemTitle":"6°C","outcomes":"[\\"Yes\\",\\"No\\"]","outcomePrices":"[0.43,0.57]"}]}]'
        seen_urls = []

        def fake_fetcher(url):
            seen_urls.append(url)
            return payload

        snapshot = fetch_weather_event_by_slug("highest-temperature-in-moscow-on-april-11-2026", fetcher=fake_fetcher)
        self.assertTrue(snapshot.ok)
        self.assertEqual(snapshot.outcomes["6"], 0.43)
        self.assertTrue(seen_urls)

    def test_fetch_weather_topology_validates_events_slug_first(self):
        payload = '{"slug":"highest-temperature-in-london-on-may-20-2026","markets":[{"groupItemTitle":"18°C","outcomes":"[\\"Yes\\",\\"No\\"]","outcomePrices":"[0.43,0.57]","clobTokenIds":"[\\"yes\\",\\"no\\"]"}]}'
        seen_urls = []

        def fake_fetcher(url):
            seen_urls.append(url)
            return payload

        topology = fetch_weather_topology_by_slug("highest-temperature-in-london-on-may-20-2026", fetcher=fake_fetcher)

        self.assertTrue(topology.ok)
        self.assertIn("/events/slug/", seen_urls[0])
        self.assertEqual(topology.tokenized_child_market_count, 1)

    def test_decode_gamma_events_accepts_wrapped_response(self):
        events = decode_gamma_events('{"events":[{"markets":[]}]}')
        self.assertEqual(len(events), 1)


if __name__ == "__main__":
    unittest.main()
