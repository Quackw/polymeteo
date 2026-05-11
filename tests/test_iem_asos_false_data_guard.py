import unittest

from scripts.iem_asos_false_data_guard import classify_review_row


class IemAsosFalseDataGuardTests(unittest.TestCase):
    def test_current_day_is_held(self):
        row = {
            "icao": "UUWW",
            "local_date": "2026-05-06",
            "action": "append_candidate_low_coverage_review",
            "shadow_daily_max_c": "17.0",
            "shadow_daily_obs": "6",
            "shadow_max_time_local": "2026-05-06T00:00+03:00",
            "shadow_top": "2026-05-06T00:00+03:00 17.0C UUWW 052100Z 16003MPS CAVOK 17/09 Q1007",
        }

        guarded = classify_review_row(row)

        self.assertEqual(guarded["verdict"], "hold")
        self.assertEqual(guarded["risk"], "high_false_data_risk")

    def test_full_day_with_matching_metar_becomes_approval_candidate(self):
        row = {
            "icao": "UUWW",
            "local_date": "2025-08-25",
            "action": "replace_low_coverage_existing_review",
            "existing_daily_max_c": "11.0",
            "shadow_daily_max_c": "15.0",
            "existing_daily_obs": "2",
            "shadow_daily_obs": "55",
            "shadow_hourly_max_c": "15.0",
            "shadow_max_time_local": "2025-08-25T14:14+03:00",
            "shadow_top": "2025-08-25T14:14+03:00 15.0C UUWW 251114Z 23005MPS 9999 BKN022CB 15/10 Q1005",
        }

        guarded = classify_review_row(row)

        self.assertEqual(guarded["verdict"], "approval_candidate")
        self.assertEqual(guarded["risk"], "low_false_data_risk")
        self.assertEqual(guarded["metar_support"], "strong")

    def test_large_delta_stays_manual_even_with_matching_metar(self):
        row = {
            "icao": "LLBG",
            "local_date": "2026-05-02",
            "action": "replace_low_coverage_existing_review",
            "existing_daily_max_c": "16.0",
            "shadow_daily_max_c": "29.0",
            "existing_daily_obs": "6",
            "shadow_daily_obs": "48",
            "shadow_hourly_max_c": "29.0",
            "shadow_max_time_local": "2026-05-02T12:20+03:00",
            "shadow_top": "2026-05-02T12:20+03:00 29.0C LLBG 020920Z VRB02KT CAVOK 29/01 Q1010",
        }

        guarded = classify_review_row(row)

        self.assertEqual(guarded["verdict"], "manual_approval_candidate")
        self.assertEqual(guarded["risk"], "medium_false_data_risk")
        self.assertIn("large delta", guarded["reasons"])


if __name__ == "__main__":
    unittest.main()
