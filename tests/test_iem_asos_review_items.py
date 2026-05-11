import unittest

from scripts.iem_asos_review_items import evidence_verdict, format_top_rows, summarize_hourly


class IemAsosReviewItemsTests(unittest.TestCase):
    def test_summarize_hourly_selects_top_rows(self):
        summary = summarize_hourly(
            [
                {"timestamp_local": "2026-01-01T10:00+02:00", "temp_c": 16.0, "raw_metar": "A"},
                {"timestamp_local": "2026-01-01T12:00+02:00", "temp_c": 19.0, "raw_metar": "B"},
            ]
        )

        self.assertEqual(summary["obs"], 2)
        self.assertEqual(summary["max_c"], "19.0")
        self.assertEqual(summary["max_time_local"], "2026-01-01T12:00+02:00")

    def test_evidence_verdict_identifies_fuller_shadow_day(self):
        verdict = evidence_verdict(
            "replace_low_coverage_existing_review",
            {"obs": 6},
            {"obs": 48},
        )

        self.assertEqual(verdict, "shadow_fuller_than_existing")

    def test_format_top_rows_is_single_line(self):
        text = format_top_rows(
            [
                {
                    "timestamp_local": "2026-01-01T12:00+02:00",
                    "temp_c": 19.0,
                    "raw_metar": "METAR|WITH PIPE",
                }
            ]
        )

        self.assertIn("19.0C", text)
        self.assertNotIn("|", text)


if __name__ == "__main__":
    unittest.main()
