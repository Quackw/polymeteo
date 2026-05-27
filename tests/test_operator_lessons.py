import unittest

import polymeteo_unified as pm


class OperatorLessonsTests(unittest.TestCase):
    def test_london_cloud_cap_caps_early_upside(self):
        contract = pm._build_temperature_display_contract(
            icao="EGLC",
            current_temp=13.0,
            day_max=15.0,
            forecast_max=18.6,
            hours_to_peak=3.0,
            past_peak=False,
            peak_locked=False,
            factors={"cloud_penalty": -1.1},
        )

        self.assertTrue(contract["operator_lesson_active"])
        self.assertEqual(contract["operator_lesson_id"], "LONDON_CLOUD_CAP_EARLY_PEAK")
        self.assertEqual(contract["display_tmax"], 16.0)
        self.assertEqual(contract["remaining_gain"], 1.0)
        self.assertIn("лондонский облачный кап", contract["main_limiter"])

    def test_london_cloud_cap_does_not_affect_other_cities(self):
        contract = pm._build_temperature_display_contract(
            icao="EHAM",
            current_temp=13.0,
            day_max=15.0,
            forecast_max=18.6,
            hours_to_peak=3.0,
            past_peak=False,
            peak_locked=False,
            factors={"cloud_penalty": -1.1},
        )

        self.assertFalse(contract.get("operator_lesson_active", False))
        self.assertEqual(contract["display_tmax"], 18.6)

    def test_london_cloud_cap_does_not_fire_when_clouds_are_not_blocking(self):
        contract = pm._build_temperature_display_contract(
            icao="EGLC",
            current_temp=13.0,
            day_max=15.0,
            forecast_max=18.6,
            hours_to_peak=3.0,
            past_peak=False,
            peak_locked=False,
            factors={"cloud_penalty": -0.2},
        )

        self.assertFalse(contract.get("operator_lesson_active", False))
        self.assertEqual(contract["display_tmax"], 18.6)


if __name__ == "__main__":
    unittest.main()
