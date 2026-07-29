import unittest

import polymeteo_unified as pm
from core.time_oracle import ICAO_TIMEZONES
from scripts.quant_memory_core import STATION_PROFILES


class SeoulShadowOnboardingTest(unittest.TestCase):
    def test_seoul_is_collected_but_not_alerted(self):
        cfg = pm.STATIONS["RKSI"]

        self.assertEqual(cfg["cmd"], "seo")
        self.assertEqual(cfg["polymarket_city"], "seoul")
        self.assertEqual(cfg["tz"], "Asia/Seoul")
        self.assertTrue(cfg.get("shadow_mode"))
        self.assertIn("RKSI", pm.TELEGRAM_ACTIVE_ICAOS)
        self.assertNotIn("RKSI", pm.TELEGRAM_ALERT_ICAOS)

    def test_seoul_has_time_and_memory_profiles(self):
        profile = STATION_PROFILES["RKSI"]

        self.assertEqual(ICAO_TIMEZONES["RKSI"], "Asia/Seoul")
        self.assertEqual(profile.hourly_path.name, "RKSI_hourly_archive.csv")
        self.assertEqual(profile.daily_path.name, "RKSI_daily_max_series.csv")
        self.assertEqual(profile.hourly_temp_column, "temp_c")
        self.assertEqual(profile.daily_tmax_column, "daily_max_c")


if __name__ == "__main__":
    unittest.main()
