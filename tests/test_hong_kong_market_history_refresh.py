from datetime import date
from unittest import TestCase

from scripts.refresh_hong_kong_market_history import event_to_city_day, merge_city_days


class HongKongMarketHistoryRefreshTests(TestCase):
    def test_event_to_city_day_extracts_hko_source_hint(self):
        event = {
            "closed": True,
            "endDate": "2026-05-14T12:00:00Z",
            "description": "Resolution source: Hong Kong Observatory Daily Extract Absolute Daily Max.",
            "resolutionSource": "https://www.weather.gov.hk/en/cis/climat.htm",
            "markets": [
                {"groupItemTitle": "27°C", "groupItemThreshold": "0", "slug": "low", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                {"groupItemTitle": "28°C", "groupItemThreshold": "1", "slug": "winner", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
            ],
        }

        row = event_to_city_day(event)

        self.assertIsNotNone(row)
        self.assertEqual(row["city"], "Hong Kong")
        self.assertEqual(row["winning_bucket"], "28°C")
        self.assertEqual(row["source_hints"], ["hko_daily_extract", "absolute_daily_max"])

    def test_event_to_city_day_extracts_legacy_vhhh_wu_source_hint(self):
        event = {
            "closed": True,
            "endDate": "2026-03-13T12:00:00Z",
            "resolutionSource": "https://www.wunderground.com/history/daily/hk/hong-kong/VHHH",
            "markets": [
                {"groupItemTitle": "15°C or below", "groupItemThreshold": "0", "slug": "winner", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
                {"groupItemTitle": "16°C", "groupItemThreshold": "1", "slug": "next", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
            ],
        }

        row = event_to_city_day(event)

        self.assertEqual(row["source_hints"], ["wunderground", "vhhh"])

    def test_merge_replaces_hong_kong_rows_after_since_only(self):
        existing = [
            {"city": "Hong Kong", "contract_date_iso": "2026-03-01", "winning_bucket": "keep"},
            {"city": "Hong Kong", "contract_date_iso": "2026-03-02", "winning_bucket": "old"},
            {"city": "Busan", "contract_date_iso": "2026-03-02", "winning_bucket": "keep"},
        ]
        refreshed = [{"city": "Hong Kong", "contract_date_iso": "2026-03-02", "winning_bucket": "new"}]

        merged = merge_city_days(existing, refreshed, since_date=date(2026, 3, 1))

        self.assertEqual(
            [(row["city"], row["contract_date_iso"], row["winning_bucket"]) for row in merged],
            [
                ("Hong Kong", "2026-03-01", "keep"),
                ("Busan", "2026-03-02", "keep"),
                ("Hong Kong", "2026-03-02", "new"),
            ],
        )
