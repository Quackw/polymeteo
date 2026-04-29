import unittest
from datetime import date

from market.project_polymarket_client import (
    decode_gamma_events,
    extract_weather_snapshot,
    fetch_weather_event_by_slug,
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

    def test_decode_gamma_events_accepts_wrapped_response(self):
        events = decode_gamma_events('{"events":[{"markets":[]}]}')
        self.assertEqual(len(events), 1)


if __name__ == "__main__":
    unittest.main()
