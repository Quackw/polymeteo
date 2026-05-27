import unittest
from datetime import date

from scripts.refresh_wellington_market_history import event_to_city_day, merge_city_days


class WellingtonMarketHistoryRefreshTests(unittest.TestCase):
    def test_event_to_city_day_extracts_closed_winner(self):
        event = {
            "closed": True,
            "endDate": "2026-04-15T12:00:00Z",
            "resolutionSource": "https://www.wunderground.com/history/daily/nz/wellington/NZWN",
            "markets": [
                {
                    "groupItemTitle": "17°C or below",
                    "groupItemThreshold": "0",
                    "slug": "low",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0", "1"]',
                },
                {
                    "groupItemTitle": "18°C",
                    "groupItemThreshold": "1",
                    "slug": "winner",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["1", "0"]',
                },
                {
                    "groupItemTitle": "19°C or higher",
                    "groupItemThreshold": "2",
                    "slug": "high",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0", "1"]',
                },
            ],
        }

        row = event_to_city_day(event)

        self.assertIsNotNone(row)
        self.assertEqual(row["contract_date_iso"], "2026-04-15")
        self.assertEqual(row["winning_bucket"], "18°C")
        self.assertEqual(row["winning_slug"], "winner")
        self.assertEqual(row["yes_count"], 1)
        self.assertEqual(row["no_count"], 2)
        self.assertEqual(row["source_hints"], ["wunderground"])

    def test_merge_replaces_wellington_rows_after_since_only(self):
        existing = [
            {"city": "Wellington", "contract_date_iso": "2026-04-14", "winning_bucket": "keep"},
            {"city": "Wellington", "contract_date_iso": "2026-04-15", "winning_bucket": "old"},
            {"city": "London", "contract_date_iso": "2026-04-16", "winning_bucket": "keep"},
        ]
        refreshed = [
            {"city": "Wellington", "contract_date_iso": "2026-04-15", "winning_bucket": "new"},
            {"city": "Wellington", "contract_date_iso": "2026-04-16", "winning_bucket": "newer"},
        ]

        merged = merge_city_days(existing, refreshed, since_date=date(2026, 4, 14))

        self.assertEqual(
            [(row["city"], row["contract_date_iso"], row["winning_bucket"]) for row in merged],
            [
                ("Wellington", "2026-04-14", "keep"),
                ("London", "2026-04-16", "keep"),
                ("Wellington", "2026-04-15", "new"),
                ("Wellington", "2026-04-16", "newer"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
