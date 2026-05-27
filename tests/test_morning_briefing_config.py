import copy
import unittest
from datetime import datetime, timezone

import polymeteo_unified as pm


class MorningBriefingConfigTests(unittest.TestCase):
    def setUp(self):
        self.original_enabled = pm.MORNING_CITY_BRIEFS_ENABLED
        self.original_icaos = pm.MORNING_CITY_BRIEF_ICAOS
        self.original_ui_visible_icaos = pm.UI_VISIBLE_ICAOS
        self.original_eham_state = copy.deepcopy(pm.state["EHAM"])
        self.patches = []

    def tearDown(self):
        pm.MORNING_CITY_BRIEFS_ENABLED = self.original_enabled
        pm.MORNING_CITY_BRIEF_ICAOS = self.original_icaos
        pm.UI_VISIBLE_ICAOS = self.original_ui_visible_icaos
        pm.state["EHAM"] = self.original_eham_state
        for name, original in reversed(self.patches):
            setattr(pm, name, original)

    def _patch(self, name, value):
        self.patches.append((name, getattr(pm, name)))
        setattr(pm, name, value)

    def test_city_morning_briefs_are_disabled_by_default(self):
        pm.MORNING_CITY_BRIEFS_ENABLED = False
        pm.MORNING_CITY_BRIEF_ICAOS = ()

        self.assertEqual(pm.iter_morning_city_brief_icaos(), ())

    def test_city_morning_briefs_can_be_whitelisted(self):
        pm.MORNING_CITY_BRIEFS_ENABLED = True
        pm.MORNING_CITY_BRIEF_ICAOS = ("EGLC", "EHAM")

        self.assertEqual(pm.iter_morning_city_brief_icaos(), ("EGLC", "EHAM"))

    def test_one_card_morning_brief_is_weather_first(self):
        pm.UI_VISIBLE_ICAOS = ("EHAM",)
        pm.state["EHAM"].update({
            "last_metar": {
                "temp_c_precise": 11.2,
                "temp_c": 11,
                "wind_dir": "220",
                "wind_kt": 8,
                "wind_gust": None,
                "phenomena": [],
                "sky": ["BKN012"],
                "cavok": False,
            },
            "wu_temp": None,
            "day_max": 12.0,
            "model_max_avg": 15.1,
            "last_taf_raw": "TAF EHAM 050500Z 0506/0612 22008KT 9999 BKN012 TEMPO 0512/0518 SHRA",
        })
        self._patch("get_forecast_value", lambda icao: 15.1)
        self._patch("get_forecast_hour", lambda icao, day=0: {
            "cloud_cover": 88,
            "cloud_low": 72,
            "precip": 0.0,
            "cape": 0,
            "lifted_index": 2,
        })
        self._patch("get_daily_forecast", lambda icao, day=0: {"precip_prob": 65, "precip_sum": 0.0})

        msg = pm.build_morning_briefing_card(
            now_utc=datetime(2026, 5, 5, 7, 0, tzinfo=timezone.utc)
        )

        self.assertIn("Утренний брифинг Polymeteo", msg)
        self.assertIn("Amsterdam", msg)
        self.assertIn("11.2°→15.1°", msg)
        self.assertIn("низкая облачность", msg)
        self.assertIn("65% вероятно", msg)
        self.assertIn("⚡ нет", msg)

    def test_trading_window_card_shows_asia_active_start_in_user_time(self):
        pm.UI_VISIBLE_ICAOS = ("ZSPD", "RJTT")

        msg = pm.build_trading_window_schedule_card(
            now_utc=datetime(2026, 5, 5, 3, 0, tzinfo=timezone.utc)
        )

        self.assertIn("Окна торгов", msg)
        self.assertIn("Старт сессии → конец", msg)
        self.assertIn("Shanghai: 06:15 → 08:30", msg)
        self.assertIn("Tokyo: 05:45 → 08:30", msg)

    def test_morning_brief_includes_bucket_memory_line_when_available(self):
        pm.UI_VISIBLE_ICAOS = ("EPWA", "EHAM", "EFHK")

        def fake_reliability(icao):
            return {
                "EPWA": {"n": 277, "hit_rate": 0.46, "tradable_upper_neighbor_trap_rate": 0.13},
                "EHAM": {"n": 393, "hit_rate": 0.65, "tradable_upper_neighbor_trap_rate": 0.048},
                "EFHK": {"n": 380, "hit_rate": 0.40, "tradable_upper_neighbor_trap_rate": 0.079},
            }.get(icao)

        self._patch("_exact_bucket_reliability_for_city", fake_reliability)

        line = pm._morning_bucket_memory_line()

        self.assertIn("Память бакетов", line)
        self.assertIn("верхний сосед опасен: Warsaw", line)
        self.assertIn("шумно: Helsinki", line)
        self.assertIn("ровнее: Amsterdam", line)


if __name__ == "__main__":
    unittest.main()
