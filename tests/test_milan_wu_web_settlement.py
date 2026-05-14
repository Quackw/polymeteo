from unittest import TestCase

from scripts.probe_milan_wu_web_settlement import (
    bucket_label_mode,
    bucket_matches_label,
    bucket_matches_market_label,
    market_label_bounds,
    summarize_wu_web_payload,
)


class MilanWUWebSettlementTests(TestCase):
    def test_fahrenheit_market_label_matching_handles_ranges_and_tails(self):
        self.assertEqual(market_label_bounds("66-67°F"), (66, 67))
        self.assertEqual(market_label_bounds("65°F or below"), (None, 65))
        self.assertEqual(market_label_bounds("72°F or higher"), (72, None))
        self.assertEqual(bucket_label_mode("66-67°F"), "range")
        self.assertTrue(bucket_matches_label("66-67°F", 67))
        self.assertTrue(bucket_matches_label("65°F or below", 64))
        self.assertTrue(bucket_matches_label("72°F or higher", 73))
        self.assertFalse(bucket_matches_label("66-67°F", 68))
        self.assertTrue(bucket_matches_market_label("20°C", source_temp_c=20.0, source_temp_f=68.0))
        self.assertFalse(bucket_matches_market_label("20°C", source_temp_c=21.0, source_temp_f=69.8))

    def test_wu_payload_summary_uses_whole_fahrenheit_max(self):
        payload = {
            "metadata": {"status_code": 200},
            "observations": [
                {"valid_time_gmt": 1778004000, "temp": 66, "obs_name": "Milan Malpensa"},
                {"valid_time_gmt": 1778011200, "temp": 69, "obs_name": "Milan Malpensa"},
            ],
        }

        summary = summarize_wu_web_payload(payload, "2026-05-05")

        self.assertEqual(summary["wu_web_v1_max_f"], 69)
        self.assertEqual(summary["wu_web_v1_bucket_f"], 69)
        self.assertEqual(summary["wu_web_v1_status"], "OK")
