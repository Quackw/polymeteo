from datetime import date
from unittest import TestCase

from scripts.build_busan_readiness import (
    bucket_matches_label,
    build_market_settlement_alignment,
    build_nearby_rows,
    build_wu_iem_comparison,
    summarize_market,
    summarize_market_settlement_alignment,
    summarize_wu_web_probe,
    summarize_wu_iem_comparison,
)
from scripts.refresh_busan_market_history import event_to_city_day, merge_city_days


class BusanReadinessTests(TestCase):
    def test_nearby_rows_include_context_only_candidates(self):
        rows = build_nearby_rows()
        by_icao = {row["icao"]: row for row in rows}

        self.assertIn("RKTN", by_icao)
        self.assertIn("RJDT", by_icao)
        self.assertEqual(by_icao["RKTN"]["status"], "SPARSE_CONTEXT_ONLY")
        self.assertGreater(by_icao["RKTN"]["distance_km"], 70)

    def test_market_summary_tracks_busan_tail_days(self):
        summary = summarize_market(
            [
                {"city": "Busan", "contract_date_iso": "2026-04-15", "winning_position": "edge", "source_hints": ["wunderground"]},
                {"city": "Busan", "contract_date_iso": "2026-04-16", "winning_position": "near_edge", "source_hints": ["wunderground"]},
                {"city": "Wellington", "contract_date_iso": "2026-04-15", "winning_position": "center", "source_hints": ["wunderground"]},
            ]
        )

        self.assertEqual(summary["city_days"], 2)
        self.assertEqual(summary["tail_like_days"], 2)
        self.assertEqual(summary["source_hints"], {"wunderground": 2})

    def test_wu_iem_comparison_flags_bucket_divergence(self):
        daily_rows = [
            {"local_date": "2026-05-12", "daily_max_c": "21.0", "observation_count": "31"},
            {"local_date": "2026-05-11", "daily_max_c": "24.0", "observation_count": "29"},
        ]
        wu_payload = {
            "validTimeLocal": ["2026-05-12T00:00:00+0900", "2026-05-11T00:00:00+0900"],
            "temperatureMax": [23, 24],
        }

        rows = build_wu_iem_comparison(daily_rows, wu_payload)
        summary = summarize_wu_iem_comparison(rows)

        self.assertEqual(rows[0]["bucket_match"], "false")
        self.assertEqual(summary["status"], "BLOCKED_WU_IEM_DIVERGENCE")

    def test_market_settlement_alignment_catches_wu_api_conflict(self):
        market_rows = [
            {"city": "Busan", "contract_date_iso": "2026-05-12", "winning_bucket": "21°C"},
            {"city": "Busan", "contract_date_iso": "2026-05-11", "winning_bucket": "24°C"},
        ]
        wu_iem_rows = [
            {"local_date": "2026-05-12", "wu_bucket": "22", "iem_bucket": "21", "iem_observation_count": "31"},
            {"local_date": "2026-05-11", "wu_bucket": "25", "iem_bucket": "24", "iem_observation_count": "29"},
        ]

        rows = build_market_settlement_alignment(market_rows, wu_iem_rows)
        summary = summarize_market_settlement_alignment(rows)

        self.assertEqual(rows[0]["market_matches_wu_api"], "false")
        self.assertEqual(rows[0]["market_matches_iem_rkpk"], "true")
        self.assertEqual(summary["market_wu_match_rate"], 0.0)
        self.assertEqual(summary["market_iem_match_rate"], 1.0)
        self.assertEqual(summary["status"], "BLOCKED_WU_API_CONFLICT_IEM_ALIGNED")

    def test_market_settlement_alignment_treats_tail_buckets_as_ranges(self):
        self.assertTrue(bucket_matches_label("20°C or higher", 26))
        self.assertTrue(bucket_matches_label("15°C or below", 14))
        self.assertFalse(bucket_matches_label("22°C", 23))

    def test_wu_web_probe_summary_can_resolve_v3_conflict(self):
        summary = summarize_wu_web_probe(
            [
                {
                    "market_matches_wu_web_v1": "true",
                    "market_matches_wu_v3_api": "false",
                    "market_matches_iem_rkpk": "true",
                    "wu_web_matches_iem": "true",
                }
                for _ in range(10)
            ]
        )

        self.assertEqual(summary["status"], "WU_WEB_MARKET_ALIGNED")
        self.assertEqual(summary["market_wu_web_match_rate"], 1.0)
        self.assertEqual(summary["market_wu_v3_match_rate"], 0.0)

    def test_event_to_city_day_extracts_closed_busan_winner(self):
        event = {
            "closed": True,
            "endDate": "2026-04-15T12:00:00Z",
            "resolutionSource": "https://www.wunderground.com/history/daily/kr/busan/RKPK",
            "markets": [
                {"groupItemTitle": "17°C", "groupItemThreshold": "0", "slug": "low", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                {"groupItemTitle": "18°C", "groupItemThreshold": "1", "slug": "winner", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
            ],
        }

        row = event_to_city_day(event)

        self.assertIsNotNone(row)
        self.assertEqual(row["city"], "Busan")
        self.assertEqual(row["winning_bucket"], "18°C")
        self.assertEqual(row["source_hints"], ["wunderground"])

    def test_merge_replaces_busan_rows_after_since_only(self):
        existing = [
            {"city": "Busan", "contract_date_iso": "2026-04-14", "winning_bucket": "keep"},
            {"city": "Busan", "contract_date_iso": "2026-04-15", "winning_bucket": "old"},
            {"city": "Tokyo", "contract_date_iso": "2026-04-15", "winning_bucket": "keep"},
        ]
        refreshed = [{"city": "Busan", "contract_date_iso": "2026-04-15", "winning_bucket": "new"}]

        merged = merge_city_days(existing, refreshed, since_date=date(2026, 4, 14))

        self.assertEqual(
            [(row["city"], row["contract_date_iso"], row["winning_bucket"]) for row in merged],
            [
                ("Busan", "2026-04-14", "keep"),
                ("Tokyo", "2026-04-15", "keep"),
                ("Busan", "2026-04-15", "new"),
            ],
        )
