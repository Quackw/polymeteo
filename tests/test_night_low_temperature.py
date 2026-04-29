import unittest

from analysis.project_night_low_temperature import (
    build_daily_low_profiles,
    build_night_paris_status,
    classify_night_low_segment,
    filter_observations,
    merge_saved_night_min_floor,
    summarize_low_max_correlation,
)


class NightLowTemperatureTests(unittest.TestCase):
    def test_classifies_local_day_segments(self):
        self.assertEqual(classify_night_low_segment("00:10"), "night")
        self.assertEqual(classify_night_low_segment("05:59"), "night")
        self.assertEqual(classify_night_low_segment("06:00"), "morning")
        self.assertEqual(classify_night_low_segment("10:45"), "morning")
        self.assertEqual(classify_night_low_segment("11:00"), "day")
        self.assertEqual(classify_night_low_segment("17:59"), "day")
        self.assertEqual(classify_night_low_segment("18:00"), "evening")
        self.assertEqual(classify_night_low_segment("23:40"), "evening")

    def test_builds_segment_mins_and_cold_window_min(self):
        rows = [
            self._row("2026-04-25", "00:20", 7.0),
            self._row("2026-04-25", "06:30", 5.0),
            self._row("2026-04-25", "12:30", 16.0),
            self._row("2026-04-25", "19:30", 8.0),
        ]
        profiles = build_daily_low_profiles(filter_observations(rows))

        self.assertEqual(len(profiles), 1)
        profile = profiles[0]
        self.assertEqual(profile["night_min_c"], 7.0)
        self.assertEqual(profile["morning_min_c"], 5.0)
        self.assertEqual(profile["day_min_c"], 16.0)
        self.assertEqual(profile["evening_min_c"], 8.0)
        self.assertEqual(profile["cold_window_min_c"], 5.0)
        self.assertEqual(profile["day_max_c"], 16.0)
        self.assertEqual(profile["daily_amplitude_c"], 11.0)
        self.assertEqual(profile["coverage_status"], "good")

    def test_filters_to_paris_only(self):
        rows = [
            self._row("2026-04-25", "06:30", 5.0, icao="LFPG"),
            self._row("2026-04-25", "06:30", 2.0, icao="EGLC"),
        ]
        observations = filter_observations(rows, icao="LFPG")

        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].icao, "LFPG")
        self.assertEqual(observations[0].temperature_c, 5.0)

    def test_correlation_summary_uses_cold_min_and_day_max(self):
        profiles = [
            {"cold_window_min_c": 4.0, "day_max_c": 14.0, "daily_amplitude_c": 10.0},
            {"cold_window_min_c": 6.0, "day_max_c": 16.0, "daily_amplitude_c": 10.0},
            {"cold_window_min_c": 8.0, "day_max_c": 18.0, "daily_amplitude_c": 10.0},
            {"cold_window_min_c": 10.0, "day_max_c": 20.0, "daily_amplitude_c": 10.0},
            {"cold_window_min_c": 12.0, "day_max_c": 22.0, "daily_amplitude_c": 10.0},
            {"cold_window_min_c": 14.0, "day_max_c": 24.0, "daily_amplitude_c": 10.0},
            {"cold_window_min_c": 16.0, "day_max_c": 26.0, "daily_amplitude_c": 10.0},
        ]
        summary = summarize_low_max_correlation(profiles)

        self.assertEqual(summary["sample_days"], 7)
        self.assertEqual(summary["correlation"], 1.0)
        self.assertIn("сильная связь", summary["interpretation"])

    def test_small_samples_stay_shadow_only(self):
        profiles = [
            {"cold_window_min_c": 4.0, "day_max_c": 14.0, "daily_amplitude_c": 10.0},
            {"cold_window_min_c": 6.0, "day_max_c": 16.0, "daily_amplitude_c": 10.0},
        ]
        status = build_night_paris_status(profiles)

        self.assertEqual(status["decision"], "shadow_only")
        self.assertEqual(status["low_max_correlation"]["sample_days"], 2)
        self.assertIn("settlement rule", status["reason"])

    def test_night_min_floor_preserves_lower_saved_min_for_same_date(self):
        candidate = {
            "local_date": "2026-04-26",
            "cold_window_min_c": 7.0,
            "cold_window_min_time_local": "08:00",
        }
        saved = {
            "local_date": "2026-04-26",
            "cold_window_min_c": 5.0,
            "cold_window_min_time_local": "05:40",
            "cold_window_count": 8,
        }

        merged, prevented = merge_saved_night_min_floor(candidate, saved)

        self.assertTrue(prevented)
        self.assertEqual(merged["cold_window_min_c"], 5.0)
        self.assertEqual(merged["cold_window_min_time_local"], "05:40")
        self.assertEqual(merged["night_min_floor_status"], "prevented_upward_regression")

    def test_night_min_floor_accepts_new_lower_candidate(self):
        candidate = {
            "local_date": "2026-04-26",
            "cold_window_min_c": 4.0,
            "cold_window_min_time_local": "06:10",
        }
        saved = {
            "local_date": "2026-04-26",
            "cold_window_min_c": 5.0,
            "cold_window_min_time_local": "05:40",
        }

        merged, prevented = merge_saved_night_min_floor(candidate, saved)

        self.assertFalse(prevented)
        self.assertEqual(merged["cold_window_min_c"], 4.0)
        self.assertEqual(merged["cold_window_min_time_local"], "06:10")

    def test_night_min_floor_ignores_different_local_date(self):
        candidate = {
            "local_date": "2026-04-27",
            "cold_window_min_c": 7.0,
        }
        saved = {
            "local_date": "2026-04-26",
            "cold_window_min_c": 5.0,
        }

        merged, prevented = merge_saved_night_min_floor(candidate, saved)

        self.assertFalse(prevented)
        self.assertEqual(merged["cold_window_min_c"], 7.0)

    @staticmethod
    def _row(local_date, local_time, temp, icao="LFPG"):
        return {
            "icao": icao,
            "local_date": local_date,
            "local_time": local_time,
            "timestamp_utc": f"{local_date}T{local_time}:00+00:00",
            "metar": {
                "temp": temp,
                "dewpoint": temp - 2.0,
                "wind_kt": 4,
                "source": "AviationWX",
            },
            "forecast": {
                "humidity": 70,
                "cloud_cover": 20,
                "precip": 0,
                "pressure": 1015,
            },
        }


if __name__ == "__main__":
    unittest.main()
