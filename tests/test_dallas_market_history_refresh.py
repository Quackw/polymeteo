from datetime import date
from unittest import TestCase

from scripts.refresh_dallas_market_history import event_to_city_day, merge_city_days


class DallasMarketHistoryRefreshTests(TestCase):
    def test_event_to_city_day_extracts_kdal_wu_source_hint(self):
        event = {
            "closed": True,
            "endDate": "2026-05-05T12:00:00Z",
            "description": "Resolution source: Wunderground KDAL Dallas Love Field, whole degrees Fahrenheit.",
            "resolutionSource": "https://www.wunderground.com/history/daily/us/tx/dallas/KDAL",
            "markets": [
                {"groupItemTitle": "66-67°F", "groupItemThreshold": "0", "slug": "low", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                {"groupItemTitle": "68-69°F", "groupItemThreshold": "1", "slug": "winner", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
            ],
        }

        row = event_to_city_day(event)

        self.assertIsNotNone(row)
        self.assertEqual(row["city"], "Dallas")
        self.assertEqual(row["winning_bucket"], "68-69°F")
        self.assertEqual(row["source_hints"], ["wunderground", "kdal", "dallas love field", "whole_degree_fahrenheit"])

    def test_merge_replaces_dallas_alias_rows_after_since_only(self):
        existing = [
            {"city": "Dallas", "contract_date_iso": "2026-04-14", "winning_bucket": "keep"},
            {"city": "Dallas", "contract_date_iso": "2026-04-15", "winning_bucket": "old"},
            {"city": "Busan", "contract_date_iso": "2026-04-15", "winning_bucket": "keep"},
        ]
        refreshed = [{"city": "Dallas", "contract_date_iso": "2026-04-15", "winning_bucket": "new"}]

        merged = merge_city_days(existing, refreshed, since_date=date(2026, 4, 14))

        self.assertEqual(
            [(row["city"], row["contract_date_iso"], row["winning_bucket"]) for row in merged],
            [
                ("Dallas", "2026-04-14", "keep"),
                ("Busan", "2026-04-15", "keep"),
                ("Dallas", "2026-04-15", "new"),
            ],
        )
