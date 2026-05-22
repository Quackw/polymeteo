from datetime import date
from unittest import TestCase

from scripts.refresh_shenzhen_market_history import event_to_city_day, merge_city_days


class ShenzhenMarketHistoryRefreshTests(TestCase):
    def test_event_to_city_day_extracts_zgsz_wu_source_hint(self):
        event = {
            "closed": True,
            "endDate": "2026-05-05T12:00:00Z",
            "description": "Resolution source: Wunderground ZGSZ Shenzhen Baoan International, whole degrees Celsius.",
            "resolutionSource": "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
            "markets": [
                {"groupItemTitle": "28-29°C", "groupItemThreshold": "0", "slug": "low", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                {"groupItemTitle": "30°C or higher", "groupItemThreshold": "1", "slug": "winner", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
            ],
        }

        row = event_to_city_day(event)

        self.assertIsNotNone(row)
        self.assertEqual(row["city"], "Shenzhen")
        self.assertEqual(row["winning_bucket"], "30°C or higher")
        self.assertEqual(row["source_hints"], ["wunderground", "zgsz", "shenzhen", "whole_degree_celsius"])

    def test_merge_replaces_shenzhen_alias_rows_after_since_only(self):
        existing = [
            {"city": "Shenzhen", "contract_date_iso": "2026-04-14", "winning_bucket": "keep"},
            {"city": "Shenzhen", "contract_date_iso": "2026-04-15", "winning_bucket": "old"},
            {"city": "Busan", "contract_date_iso": "2026-04-15", "winning_bucket": "keep"},
        ]
        refreshed = [{"city": "Shenzhen", "contract_date_iso": "2026-04-15", "winning_bucket": "new"}]

        merged = merge_city_days(existing, refreshed, since_date=date(2026, 4, 14))

        self.assertEqual(
            [(row["city"], row["contract_date_iso"], row["winning_bucket"]) for row in merged],
            [
                ("Shenzhen", "2026-04-14", "keep"),
                ("Busan", "2026-04-15", "keep"),
                ("Shenzhen", "2026-04-15", "new"),
            ],
        )
