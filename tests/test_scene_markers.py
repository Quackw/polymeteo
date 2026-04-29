import unittest

from forecast.project_scene_markers import build_today_scene_marker, build_tomorrow_scene_marker


class SceneMarkerTests(unittest.TestCase):
    def test_today_markers_are_city_specific_and_compact(self):
        marker = build_today_scene_marker(
            {
                "icao": "LLBG",
                "temperature_c": 24.2,
                "day_max_c": 25.0,
                "cloud_cover_pct": 20,
                "humidity_pct": 55,
                "wind_speed_kt": 9,
            },
            {
                "day_regime": "closeout",
                "growth_state": "post_peak",
                "post_peak_flag": True,
                "near_cap_flag": False,
                "market_truth_mode": "market_confirmed",
                "max_consistency_state": "aligned",
            },
        )

        self.assertEqual(marker, "сухой быстрый прогрев")
        self.assertLessEqual(len(marker.split()), 4)

    def test_today_cloudy_london_marker_reads_as_day_type(self):
        marker = build_today_scene_marker(
            {
                "icao": "EGLC",
                "temperature_c": 13.0,
                "day_max_c": 14.0,
                "cloud_cover_pct": 88,
                "humidity_pct": 72,
                "wind_speed_kt": 10,
            },
            {
                "day_regime": "cloud_suppressed",
                "growth_state": "flat",
                "post_peak_flag": False,
                "near_cap_flag": True,
                "market_truth_mode": "proxy_only",
                "max_consistency_state": "aligned",
            },
        )

        self.assertEqual(marker, "мягкий серый день")

    def test_tomorrow_markers_follow_scenario_catalog(self):
        self.assertEqual(build_tomorrow_scene_marker("LTAC", "clean_warming_day"), "сухой высокогорный рывок")
        self.assertEqual(build_tomorrow_scene_marker("UUWW", "plateau_day"), "медленное удержание")
        self.assertEqual(build_tomorrow_scene_marker("LTFM", "capped_day"), "морской приглушённый день")
        self.assertEqual(build_tomorrow_scene_marker("LLBG", "risky_spike_day"), "узкое окно вспышки")
        self.assertEqual(build_tomorrow_scene_marker("EGLC", "late_release_day"), "позднее окно потепления")


if __name__ == "__main__":
    unittest.main()
