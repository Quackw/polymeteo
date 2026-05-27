from unittest import TestCase

from scripts.probe_shenzhen_wu_web_settlement import (
    bucket_label_mode,
    bucket_matches_label,
    market_label_bounds,
    summarize_wu_web_payload,
)


class ShenzhenWUWebSettlementTests(TestCase):
    def test_celsius_market_label_matching_handles_ranges_and_tails(self):
        self.assertEqual(market_label_bounds("28-29°C"), (28, 29))
        self.assertEqual(market_label_bounds("27°C or below"), (None, 27))
        self.assertEqual(market_label_bounds("30°C or higher"), (30, None))
        self.assertEqual(bucket_label_mode("28-29°C"), "range")
        self.assertTrue(bucket_matches_label("28-29°C", 29))
        self.assertTrue(bucket_matches_label("27°C or below", 26))
        self.assertTrue(bucket_matches_label("30°C or higher", 31))
        self.assertFalse(bucket_matches_label("28-29°C", 30))

    def test_wu_payload_summary_uses_whole_celsius_max(self):
        payload = {
            "metadata": {"status_code": 200},
            "observations": [
                {"temp": 28, "obs_name": "Shenzhen Baoan"},
                {"temp": 29, "obs_name": "Shenzhen Baoan"},
            ],
        }

        summary = summarize_wu_web_payload(payload, "2026-05-05")

        self.assertEqual(summary["wu_web_v1_max_c"], 29)
        self.assertEqual(summary["wu_web_v1_bucket_c"], 29)
        self.assertEqual(summary["wu_web_v1_status"], "OK")
