from unittest import TestCase

from scripts.build_hong_kong_readiness import (
    build_nearby_rows,
    summarize_shadow_journal,
    summarize_source_comparison,
)
from scripts.update_hong_kong_shadow_journal import bucket_matches_label


class HongKongReadinessTests(TestCase):
    def test_nearby_rows_keep_hka_as_support_only(self):
        rows = build_nearby_rows()
        by_station = {row["station"]: row for row in rows}

        self.assertEqual(by_station["HKO"]["status"], "PRIMARY_SETTLEMENT_SOURCE")
        self.assertEqual(by_station["HKA/VHHH"]["status"], "SUPPORT_ONLY")
        self.assertGreater(by_station["HKA/VHHH"]["distance_km"], 20)

    def test_source_comparison_blocks_airport_as_settlement_when_buckets_diverge(self):
        summary = summarize_source_comparison(
            [
                {"bucket_match": "true", "delta_hko_minus_hka_c": "0.1"},
                {"bucket_match": "false", "delta_hko_minus_hka_c": "-3.4"},
            ]
        )

        self.assertEqual(summary["status"], "AIRPORT_NOT_SETTLEMENT_SAFE")
        self.assertEqual(summary["hko_hka_match_rate"], 0.5)

    def test_shadow_journal_seeded_until_forward_snapshots_exist(self):
        summary = summarize_shadow_journal(
            [
                {
                    "local_date": f"2026-04-{day:02d}",
                    "market_matches_hko_daily_extract": "true",
                    "market_matches_hka_airport": "false",
                    "hko_matches_hka_airport": "false",
                    "forecast_snapshot_status": "missing_forward_runtime_snapshot",
                }
                for day in range(1, 21)
            ]
        )

        self.assertEqual(summary["status"], "SEEDED_COLLECTING_FORWARD")
        self.assertEqual(summary["forward_snapshot_entries"], 0)

    def test_bucket_matching_handles_tail_labels(self):
        self.assertTrue(bucket_matches_label("31°C or higher", 31))
        self.assertTrue(bucket_matches_label("20°C or below", 19))
        self.assertFalse(bucket_matches_label("28°C", 29))
