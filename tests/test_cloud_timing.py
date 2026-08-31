import unittest

from analysis.project_cloud_timing import (
    classify_day_cloud_timing,
    classify_night_cloud_timing,
    cloud_cover_from_code,
    summarize_day_cloud_timing,
    summarize_night_cloud_timing,
)


class CloudTimingTests(unittest.TestCase):
    def test_classifies_peak_capped_day(self):
        self.assertEqual(
            classify_day_cloud_timing(pre_peak_cloud=20.0, peak_cloud=82.0, post_peak_cloud=65.0),
            "peak_capped",
        )

    def test_classifies_late_release_day(self):
        summary = summarize_day_cloud_timing(
            [
                {"local_hour": 10, "cloud_cover_pct": 90},
                {"local_hour": 11, "cloud_cover_pct": 80},
                {"local_hour": 14, "cloud_cover_pct": 25},
                {"local_hour": 16, "cloud_cover_pct": 20},
            ],
            peak_hour_local=14,
        )

        self.assertEqual(summary["cloud_timing_type"], "late_release")
        self.assertEqual(summary["tmax_effect"], "supports_late_recovery")
        self.assertIn("поздним добором", summary["reasoning_hint"])

    def test_post_peak_clouds_do_not_overstate_tmax_damage(self):
        summary = summarize_day_cloud_timing(
            [
                {"local_hour": 10, "cloud_cover_pct": 10},
                {"local_hour": 14, "cloud_cover_pct": 25},
                {"local_hour": 17, "cloud_cover_pct": 80},
            ],
            peak_hour_local=14,
        )

        self.assertEqual(summary["cloud_timing_type"], "post_peak_clouds")
        self.assertEqual(summary["tmax_effect"], "little_tmax_damage")

    def test_classifies_cloud_capped_night(self):
        self.assertEqual(
            classify_night_cloud_timing(evening_cloud=80.0, cold_core_cloud=85.0, pre_dawn_cloud=90.0),
            "cloud_capped_night",
        )

    def test_classifies_late_clear_cooling(self):
        summary = summarize_night_cloud_timing(
            [
                {"local_hour": 22, "cloud_cover_pct": 85},
                {"local_hour": 3, "cloud_cover_pct": 45},
                {"local_hour": 6, "cloud_cover_pct": 20},
            ]
        )

        self.assertEqual(summary["cloud_timing_type"], "late_clear_cooling")
        self.assertEqual(summary["tmin_effect"], "supports_late_cooling")
        self.assertIn("к рассвету", summary["reasoning_hint"])

    def test_cloud_code_mapping(self):
        self.assertEqual(cloud_cover_from_code("SKC"), 0.0)
        self.assertEqual(cloud_cover_from_code("FEW"), 20.0)
        self.assertEqual(cloud_cover_from_code("BKN"), 75.0)
        self.assertEqual(cloud_cover_from_code("OVC"), 100.0)

    def test_unknown_when_timing_data_is_too_thin(self):
        summary = summarize_day_cloud_timing([{"local_hour": 14, "cloud_cover_pct": 40}])

        self.assertEqual(summary["cloud_timing_type"], "cloud_timing_unknown")
        self.assertEqual(summary["tmax_effect"], "insufficient_data")


if __name__ == "__main__":
    unittest.main()

