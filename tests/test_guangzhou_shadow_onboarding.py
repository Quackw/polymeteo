import unittest

import polymeteo_unified as pm
from core.time_oracle import ICAO_TIMEZONES


class GuangzhouShadowOnboardingTest(unittest.TestCase):
    def test_guangzhou_is_collected_but_not_alerted(self):
        cfg = pm.STATIONS["ZGGG"]

        self.assertEqual(cfg["cmd"], "can")
        self.assertEqual(cfg["polymarket_city"], "guangzhou")
        self.assertEqual(cfg["wu_location"], "ZGGG:9:CN")
        self.assertEqual(cfg["tz"], "Asia/Shanghai")
        self.assertTrue(cfg.get("shadow_mode"))
        self.assertIn("ZGGG", pm.TELEGRAM_ACTIVE_ICAOS)
        self.assertNotIn("ZGGG", pm.TELEGRAM_ALERT_ICAOS)
        self.assertEqual(ICAO_TIMEZONES["ZGGG"], "Asia/Shanghai")


if __name__ == "__main__":
    unittest.main()
