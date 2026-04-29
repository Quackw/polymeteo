import unittest

from forecast.project_tomorrow_narrative import build_tomorrow_narrative


class TomorrowNarrativeCardTests(unittest.TestCase):
    def test_trading_city_narrative_has_required_sections(self):
        narrative = build_tomorrow_narrative(
            icao="LLBG",
            cfg={"name": "Tel Aviv", "wind_south_range": (135, 225), "wind_west_range": (255, 315), "wind_cold_range": (315, 90)},
            fh={
                "cloud_cover": 20,
                "humidity": 55,
                "dew_point": 12,
                "wind_spd": 14,
                "wind_dir": 280,
            },
            fd={"precip_prob": 5, "precip_sum": 0},
            reference_max=24.0,
            reference_label="Макс прошлого дня",
            tmax_ensemble=25.4,
            tmin=16.0,
            model_values=[25.0, 25.5, 25.7],
            model_spread=0.7,
            model_line="Модели: GFS 25.0°C | ECMWF 25.5°C | ICON 25.7°C",
            tmr_odds={"≥25": 0.42},
            outcome="≥25°C",
            tomorrow_risk=None,
            peak_time_label="12:45",
            taf_tx=None,
        )

        self.assertEqual(narrative["city"], "Тель-Авив")
        self.assertIn("прибреж", narrative["profile_lens"])
        self.assertTrue(narrative["scene"].startswith(("🔆 ", "🌅 ", "⚖️ ", "⛅ ", "🔥 ")))
        self.assertIn("Завтра", narrative["scene"])
        self.assertTrue(narrative["motion"].startswith(("⬆️ ", "↔️ ", "⚖️ ", "⚠️ ")))
        self.assertEqual(len(narrative["forces"]), 3)
        self.assertTrue(narrative["forces"][0].startswith(("⛅ ", "☁️ ")))
        self.assertTrue(narrative["forces"][1].startswith(("💨 ", "🌊 ")))
        self.assertTrue(narrative["forces"][2].startswith(("💧 ", "💦 ")))
        self.assertIn("База завтра: <b>25.4°C</b>", narrative["trajectory"][0])
        self.assertTrue(narrative["trajectory"][0].startswith("📌 "))
        self.assertTrue(narrative["tension"])
        self.assertEqual(len(narrative["models_market"]), 2)
        self.assertIn("Человеческий вывод:", narrative["human_take"])

    def test_capped_day_does_not_sound_like_final_clean_growth(self):
        narrative = build_tomorrow_narrative(
            icao="EGLC",
            cfg={"name": "London", "wind_south_range": (135, 225), "wind_west_range": (255, 315), "wind_cold_range": (315, 90)},
            fh={
                "cloud_cover": 88,
                "humidity": 86,
                "dew_point": 13,
                "wind_spd": 22,
                "wind_dir": 300,
            },
            fd={"precip_prob": 45, "precip_sum": 0.7},
            reference_max=18.0,
            reference_label="Макс прошлого дня",
            tmax_ensemble=18.4,
            tmin=13.5,
            model_values=[17.8, 18.4, 19.2],
            model_spread=1.4,
            model_line="Модели: GFS 17.8°C | ECMWF 18.4°C | ICON 19.2°C",
            tmr_odds={},
            outcome="≥18°C",
            tomorrow_risk=None,
            peak_time_label="13:05",
            taf_tx=None,
            confidence_reason="Надёжность ниже: London settlement path ещё требует контроля.",
        )

        self.assertIn(narrative["scenario"], {"capped_day", "heavy_humid_day", "plateau_day"})
        joined = " ".join([narrative["scene"], *narrative["tension"], narrative["human_take"]])
        self.assertNotIn("точно", joined.lower())
        self.assertIn("Надёжность ниже", joined)
        self.assertTrue(any("Рынок:" in line for line in narrative["models_market"]))


if __name__ == "__main__":
    unittest.main()
