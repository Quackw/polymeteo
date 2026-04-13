import copy
import unittest
from datetime import date, datetime, timezone

import polymeteo_unified as pm


class StationCardConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.original_functions = {}
        self.original_state = {icao: copy.deepcopy(pm.state[icao]) for icao in pm.STATIONS}

        self._patch("parse_taf", lambda raw, icao: {"tx": 22})
        self._patch(
            "predict_max",
            lambda icao, temp, wind_dir, wind_kt, spread, phenomena, taf_tx, visibility_m: (
                27.6,
                {
                    "past_peak": False,
                    "hrs_left": 2.2,
                    "rain_penalty": 0.0,
                    "ts_penalty": 0.0,
                    "visibility_penalty": 0.0,
                    "peak_locked": False,
                    "peak_lock_reason": None,
                    "sea_breeze_penalty": 0.0,
                    "wind_label": "",
                    "precip_label": "",
                    "use_taf_tx": False,
                },
            ),
        )
        self._patch("compute_confidence", lambda model_spread, factors, metar_age, has_metar: 85)
        self._patch("weather_human", lambda phenomena, sky, cavok: "небольшая облачность")
        self._patch("wind_human", lambda wind_dir, wind_kt, wind_gust: "юго-западный, 20 км/ч")
        self._patch("local_time_str", lambda icao: "11:49")
        self._patch("metar_age_str", lambda icao: " (27м назад)")
        self._patch(
            "get_forecast_hour",
            lambda icao, day=0: {
                "humidity": 51,
                "cloud_low": 43,
                "cloud_mid": 0,
                "cloud_high": 0,
                "cloud_cover": 43,
                "precip": 0,
                "uv": 5,
                "t850": None,
                "cape": 0,
                "lifted_index": 3,
            },
        )
        self._patch("get_daily_forecast", lambda icao, day=0: {"precip_prob": 0, "precip_sum": 0})
        self._patch("estimate_solar_radiation", lambda *args, **kwargs: 650)
        self._patch("detect_outlier_models", lambda model_maxes, icao: {"reliable_forecast": 21.6, "outliers": {}})
        self._patch("rounding_risk_str", lambda ref_t, thrs: "")
        self._patch("detect_fog", lambda d, icao: (None, 0.0, "", False))
        self._patch("analyze_cape", lambda cape, lifted_index: (None, 0.0, ""))
        self._patch("analyze_cloud_type", lambda low, mid, high, cover: (None, 0.0, ""))
        self._patch("analyze_sea_breeze", lambda icao, temp, wind_dir, wind_kt, now_local_h, fh: (None, 0.0, ""))
        self._patch("fetch_nearby_for_icao", lambda icao: [])
        self._patch("build_decision_context_lines", lambda **kwargs: ["тестовый контекст"])
        self._patch("build_today_expert_lines", lambda **kwargs: ["Итог: ожидаю MAX 22.0°C → 22°C."])
        self._patch("compute_nowcast_risk", lambda **kwargs: {"status": "low", "summary": "", "reasons": []})
        self._patch("compute_market_edge", lambda icao, predicted, confidence: {
            "contract_label": "≥27",
            "threshold": "≥27",
            "edge_pct": 0.12,
            "action": "BUY",
            "our_prob": 0.64,
            "market_prob": 0.01,
            "boundary_margin": max(0.0, float(predicted) - 27.0),
        })
        self._patch("compute_temperature_anomaly", lambda predicted, hist_stats: {"rarity": "warm", "percentile": 80})
        self._patch("compute_station_consensus", lambda **kwargs: {"status": "confirmed", "score": 0.8, "delta_from_consensus": 0.0})
        self._patch("analyze_upstream_metar", lambda **kwargs: {
            "status": "insufficient_data",
            "signal": "no_upstream_stations",
            "lines": ["🔭 Что идёт к аэропорту: в наветренном секторе мало METAR-данных."],
        })
        self._patch("compute_trade_decision", lambda **kwargs: {"decision": "WAIT", "reason": "нужно перепроверить", "score": 0.55})
        self._patch(
            "select_forecast_method",
            lambda *args, **kwargs: {"method": "MODEL_BLEND", "forecast": 22.0, "confidence": 85},
        )

        for icao in pm.STATIONS:
            pm.state[icao].clear()
            pm.state[icao].update(copy.deepcopy(self.original_state[icao]))
            pm.state[icao].update(
                {
                    "last_metar": {
                        "temp_c": 22.0,
                        "temp_c_precise": 22.0,
                        "dewpoint_c": 10.0,
                        "dewpoint_c_precise": 10.0,
                        "wind_dir": 220,
                        "wind_kt": 11,
                        "wind_gust": None,
                        "phenomena": [],
                        "sky": ["FEW020"],
                        "cavok": False,
                        "visibility_m": 9999,
                        "time_utc": "08:20Z",
                        "source": "AviationWX",
                    },
                    "last_taf_raw": "TAF SAMPLE",
                    "day_max": 22.0,
                    "model_max_avg": 21.6,
                    "model_max_range": (21.1, 21.9),
                    "model_maxes": {
                        "gfs_seamless": 21.1,
                        "ecmwf_ifs025": 21.7,
                        "icon_seamless": 21.9,
                    },
                    "predicted_max": 27.6,
                    "metar_age_min": 27,
                    "last_factors": {
                        "rain_penalty": 0.0,
                        "ts_penalty": 0.0,
                        "visibility_penalty": 0.0,
                        "sea_breeze_penalty": 0.0,
                    },
                    "pressure_history": [],
                    "temp_history": [],
                    "hist_stats": {"p50": 20.0},
                    "live_odds": {
                        "22": 0.42,
                        "≥12": 0.31,
                        "≥17": 0.28,
                        "≥19": 0.26,
                        "≥21": 0.24,
                        "≥27": 0.01,
                    },
                    "wu_temp": None,
                    "pws_temp": None,
                    "stats_log": [],
                    "last_signal_snapshot": None,
                    "best_signal_snapshot": None,
                }
            )

    def tearDown(self):
        for name, original in self.original_functions.items():
            setattr(pm, name, original)
        for icao, original in self.original_state.items():
            pm.state[icao].clear()
            pm.state[icao].update(original)

    def _patch(self, name, replacement):
        self.original_functions.setdefault(name, getattr(pm, name))
        setattr(pm, name, replacement)

    def test_station_card_and_trade_snapshot_use_same_final_forecast_for_all_cities(self):
        for icao in pm.STATIONS:
            with self.subTest(icao=icao):
                text = pm.build_station_analysis(icao)
                final_forecast = pm.state[icao]["last_display_forecast"]
                forecast_decision = pm.state[icao]["forecast_decision"]
                self.assertIsNotNone(forecast_decision)
                self.assertEqual(forecast_decision["final_max"], final_forecast)
                self.assertIn(f"🎯 <b>Базовый прогноз дня: {final_forecast:.1f}°C", text)
                self.assertIn("Проверка прогноза", text)
                self.assertNotIn("🧭 <b>Принятие решения</b>", text)
                self.assertNotIn("📊 Базовая оценка дня:", text)
                self.assertNotIn("📡 Polymarket: сейчас <b>", text)
                self.assertNotIn("в наветренном секторе мало METAR-данных", text)
                self.assertIn("🧠 <b>ВЫВОД ДНЯ</b>", text)
                self.assertNotIn("🧠 <b>ПОДРОБНЫЙ РАЗБОР</b>", text)
                self.assertIsNotNone(pm.state[icao]["last_signal_snapshot"])
                self.assertEqual(pm.state[icao]["last_signal_snapshot"]["predicted_max"], final_forecast)

    def test_one_liner_uses_forecast_decision_over_raw_model(self):
        pm.set_forecast_decision(
            "EGLC",
            15.2,
            confidence=82,
            source="test",
            raw_forecast=20.0,
            model_ref=20.0,
        )
        pm.state["EGLC"]["model_max_avg"] = 20.0
        pm.state["EGLC"]["predicted_max"] = 20.0

        text = pm.station_one_liner("EGLC")

        self.assertIn("прогноз: 15°C", text)
        self.assertNotIn("прогноз: 20°C", text)

    def test_detailed_station_card_uses_detailed_expert_block(self):
        text = pm.build_station_analysis("RJTT", detailed=True)
        self.assertIn("🧠 <b>ПОДРОБНЫЙ РАЗБОР</b>", text)
        self.assertNotIn("🧠 <b>ВЫВОД ДНЯ</b>", text)

    def test_tomorrow_card_uses_peak_hour_and_model_ensemble(self):
        calls = []

        self._patch(
            "resolve_station_day_for_user",
            lambda icao, user_day_shift=1, now_utc=None: {
                "station_now": datetime(2026, 4, 12, 5, 0, tzinfo=timezone.utc),
                "user_now": datetime(2026, 4, 11, 23, 0, tzinfo=timezone.utc),
                "target_user_date": date(2026, 4, 12),
                "station_day_index": 0,
                "station_target_date": date(2026, 4, 12),
                "relation_note": "у города это уже сегодня",
            },
        )
        self._patch(
            "get_daily_forecast",
            lambda icao, day=0: {
                "solar_peak": "13:20",
                "tmax_model": 20.0,
                "tmin_model": 12.0,
                "precip_prob": 0,
                "precip_sum": 0,
            },
        )
        self._patch(
            "get_forecast_hour",
            lambda icao, day=0: {
                "humidity": 90,
                "dew_point": 18,
                "cloud_cover": 90,
                "cloud_low": 90,
                "cloud_mid": 0,
                "cloud_high": 0,
                "wind_spd": 5,
                "wind_dir": 0,
                "cape": 0,
                "lifted_index": 3,
            },
        )

        def peak_forecast(icao, local_hour, day=0):
            calls.append((icao, local_hour, day))
            return {
                "humidity": 40,
                "dew_point": 8,
                "cloud_cover": 10,
                "cloud_low": 0,
                "cloud_mid": 0,
                "cloud_high": 0,
                "wind_spd": 12,
                "wind_dir": 180,
                "cape": 0,
                "lifted_index": 3,
            }

        self._patch("get_forecast_at_local_hour", peak_forecast)
        self._patch("fetch_tomorrow_odds", lambda icao, day_shift=1: {})
        self._patch("build_tomorrow_expert_lines", pm.build_tomorrow_expert_lines)

        pm.state["RJTT"]["model_maxes"] = {
            "gfs_seamless": 22.0,
            "ecmwf_ifs025": 24.0,
            "icon_seamless": 23.0,
        }

        text = pm.build_tomorrow_analysis("RJTT")

        self.assertIn(("RJTT", 13, 0), calls)
        self.assertIn("MAX: 23.0°C", text)
        self.assertIn("ЗАВТРА (12.04.2026)", text)
        self.assertIn("По твоему времени это завтра", text)
        self.assertIn("ясно", text)


if __name__ == "__main__":
    unittest.main()
