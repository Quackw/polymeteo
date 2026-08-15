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
        self._patch("rounding_risk_str", lambda ref_t, thrs, icao=None: "")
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
        self._patch(
            "_resolve_live_gamma_anchor",
            lambda icao, target_local_date_iso, fd: {
                "anchor_tmax": None,
                "anchor_source": "test",
                "anchor_status": "not_available",
                "target_local_date": target_local_date_iso,
                "historical_anchor_allowed": False,
            },
        )
        self._patch(
            "_quant_memory_context",
            lambda *args, **kwargs: {"probability_pct": None, "total_similar_days": 0},
        )
        self._patch("simulate_monte_carlo_lite", lambda *args, **kwargs: {"available": False})
        # These tests exercise card/snapshot consistency with synthetic station
        # state. Keep them detached from the live runtime monotonic day-max floor,
        # otherwise today's persisted bot state leaks into deterministic fixtures.
        self._patch("_apply_saved_day_max_floor_to_state", lambda icao, local_date=None: False)
        # Other full-suite modules may leave a live odds refresh thread running.
        # These fixtures intentionally exercise the static synthetic ladder, so
        # a concurrent odds_updated_at write must not remap its bucket topology.
        self._patch("_fresh_market_odds_for_outcome", lambda icao, max_age_sec=None: {})
        self._patch("save_day_state", lambda: None)

        for icao in pm.STATIONS:
            pm.state[icao].clear()
            pm.state[icao].update(copy.deepcopy(self.original_state[icao]))
            local_day, _ = pm.get_station_local_day(icao)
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
                    "odds_updated_at": None,
                    "wu_temp": None,
                    "pws_temp": None,
                    "stats_log": [],
                    "last_signal_snapshot": None,
                    "best_signal_snapshot": None,
                    "day_state_date": local_day,
                    "forecast_decision": None,
                    "last_display_forecast": None,
                    "last_temperature_contract": None,
                    "last_safety_audit": None,
                    "last_day_state_info": None,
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
                self.assertIn(f"{final_forecast:.1f}°c", text.lower())
                self.assertIn("Сейчас:", text)
                self.assertIn("<b>Температура:</b>", text)
                self.assertIn("<b>Максимум дня:</b>", text)
                self.assertIn("<b>Почему:</b>", text)
                self.assertIn("<b>Вывод</b>", text)
                self.assertIn("<b>Аэропорт:</b>", text)
                self.assertNotIn("<b>Диапазон:</b>", text)
                self.assertNotIn("<b>Модели:</b>", text)
                self.assertNotIn("<b>Что помогает прогреву</b>", text)
                self.assertNotIn("<b>Что мешает прогреву</b>", text)
                self.assertIn("<b>Вывод</b>", text)
                self.assertNotIn("Airport source:", text)
                self.assertNotIn("Проверка прогноза", text)
                self.assertNotIn("💹 Рынок vs мы:", text)
                self.assertNotIn("🧠 <b>ПОДРОБНЫЙ РАЗБОР</b>", text)
                self.assertNotIn("💎 <b>РЫНОЧНЫЕ ВОЗМОЖНОСТИ</b>", text)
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

    def test_one_liner_prefers_wu_temp_for_current_outcome(self):
        pm.state["EGLC"]["day_max"] = None
        pm.state["EGLC"]["wu_temp"] = 19.0
        pm.state["EGLC"]["last_metar"]["temp_c"] = 17.0
        pm.state["EGLC"]["last_metar"]["temp_c_precise"] = 17.0

        text = pm.station_one_liner("EGLC")

        self.assertIn("T=<b>19.0°C</b>", text)
        self.assertIn("→ <b>≥17°C</b>", text)

    def test_one_liner_prefers_market_reference_for_wu_settled_city(self):
        pm.state["EGLC"]["day_max"] = 15.0
        pm.state["EGLC"]["wu_temp"] = 11.0
        pm.state["EGLC"]["last_wu_history_confirm"] = {
            "source_confirmed_intraday": True,
            "source_summary_max_c": 16.0,
            "source_summary_bucket": 16,
            "confirm_status": "current_day_summary_open",
            "finalized": False,
        }

        text = pm.station_one_liner("EGLC")

        self.assertIn("MAX=15.0°C", text)
        self.assertIn("→ <b>16°C</b>", text)
        self.assertNotIn("→ <b>15°C</b>", text)

    def test_station_card_uses_wu_temp_as_primary_input_for_prediction(self):
        captured = {}

        def fake_predict_max(icao, temp, wind_dir, wind_kt, spread, phenomena, taf_tx, visibility_m):
            captured["temp"] = temp
            captured["spread"] = spread
            return 21.0, {
                "past_peak": False,
                "hrs_left": 2.0,
                "rain_penalty": 0.0,
                "ts_penalty": 0.0,
                "visibility_penalty": 0.0,
                "peak_locked": False,
                "peak_lock_reason": None,
                "sea_breeze_penalty": 0.0,
                "wind_label": "",
                "precip_label": "",
                "use_taf_tx": False,
            }

        self._patch("predict_max", fake_predict_max)
        pm.state["EGLC"]["wu_temp"] = 19.0
        pm.state["EGLC"]["last_metar"]["temp_c"] = 17.0
        pm.state["EGLC"]["last_metar"]["temp_c_precise"] = 17.0

        pm.build_station_analysis("EGLC")

        self.assertEqual(captured["temp"], 19.0)
        self.assertEqual(captured["spread"], 9.0)

    def test_detailed_station_card_alias_uses_full_weather_card(self):
        text = pm.build_station_analysis("RJTT", detailed=True)
        self.assertIn("Сейчас:", text)
        self.assertIn("<b>Температура:</b>", text)
        self.assertIn("<b>Максимум дня:</b>", text)
        self.assertIn("<b>Почему:</b>", text)
        self.assertIn("<b>Аэропорт:</b>", text)
        self.assertIn("<b>Вывод</b>", text)
        self.assertIn("<b>Уверенность:</b>", text)
        self.assertNotIn("<b>Что помогает прогреву</b>", text)

    def test_shanghai_late_day_fact_first_contract_blocks_growth_wording(self):
        self._patch(
            "predict_max",
            lambda icao, temp, wind_dir, wind_kt, spread, phenomena, taf_tx, visibility_m: (
                22.0,
                {
                    "past_peak": True,
                    "hrs_left": 0.4,
                    "rain_penalty": 0.0,
                    "ts_penalty": 0.0,
                    "visibility_penalty": 0.0,
                    "peak_locked": True,
                    "peak_lock_reason": "cooling_after_peak",
                    "sea_breeze_penalty": 0.0,
                    "wind_label": "",
                    "precip_label": "",
                    "use_taf_tx": False,
                },
            ),
        )
        self._patch(
            "local_time_str",
            lambda icao: "20:46",
        )
        self._patch(
            "get_daily_forecast",
            lambda icao, day=0: {
                "precip_prob": 0,
                "precip_sum": 0,
                "sunrise": "05:19",
                "sunset": "18:23",
            },
        )
        pm.state["ZSPD"]["day_max"] = 20.8
        pm.state["ZSPD"]["day_state_date"] = pm.get_station_local_day("ZSPD")[0]
        pm.state["ZSPD"]["metar_age_min"] = 41
        pm.state["ZSPD"]["last_metar"]["temp_c"] = 18.0
        pm.state["ZSPD"]["last_metar"]["temp_c_precise"] = 18.0

        text = pm.build_station_analysis("ZSPD")
        ctx = pm._get_trading_context("ZSPD")
        contract = pm.state["ZSPD"]["last_temperature_contract"]

        self.assertEqual(contract["display_tmax"], 20.8)
        self.assertTrue(contract["past_peak"])
        self.assertTrue(contract["peak_locked"])
        self.assertTrue(contract["closeout_mode"])
        self.assertIsNone(contract["hours_to_peak"])
        self.assertIn("forecast_above_daymax_after_peak", contract["conflict_flags"])
        self.assertTrue(
            "день близок к закрытию" in text.lower()
            or "день уже близок к закрытию" in text.lower()
            or "день уже идёт к закрытию" in text.lower()
            or "день уже закрывается" in text.lower()
        )
        self.assertNotIn("добираем ли ещё вверх", text.lower())
        self.assertNotIn("перепишем максимум", text.lower())
        self.assertEqual(ctx["display_tmax"], 20.8)
        self.assertTrue(ctx["closeout_mode"])
        self.assertIsNone(ctx["hours_to_peak"])

    def test_normal_station_card_humanizes_partial_runtime_state(self):
        pm.state["LTAC"]["runtime_status"] = "partial"
        pm.state["LTAC"]["runtime_publish_status"] = "blocked"
        pm.state["LTAC"]["runtime_last_error_stage"] = "publish"
        pm.state["LTAC"]["runtime_last_error"] = "trade_snapshot_not_ready"

        text = pm.build_station_analysis("LTAC")

        self.assertIn("LTAC сейчас в режиме с ограничениями", text)
        self.assertNotIn("trade_snapshot_not_ready", text)

    def test_peak_locked_card_does_not_show_future_peak_or_extra_growth(self):
        self._patch(
            "predict_max",
            lambda icao, temp, wind_dir, wind_kt, spread, phenomena, taf_tx, visibility_m: (
                24.0,
                {
                    "past_peak": False,
                    "hrs_left": 1.4,
                    "rain_penalty": 0.0,
                    "ts_penalty": 0.0,
                    "visibility_penalty": 0.0,
                    "peak_locked": True,
                    "peak_lock_reason": "максимум почти выбран",
                    "sea_breeze_penalty": 0.0,
                    "wind_label": "",
                    "precip_label": "",
                    "use_taf_tx": False,
                },
            ),
        )
        pm.state["EGLC"]["day_max"] = 19.0

        text = pm.build_station_analysis("EGLC").lower()

        self.assertTrue(
            "день близок к закрытию" in text
            or "день уже близок к закрытию" in text
            or "день уже идёт к закрытию" in text
            or "день уже закрывается" in text
        )
        self.assertNotIn("пик около", text)
        self.assertNotIn("добираем ли ещё", text)
        self.assertNotIn("добор ещё возможен", text)

    def test_trading_context_uses_daymax_when_peak_locked(self):
        self._patch(
            "predict_max",
            lambda icao, temp, wind_dir, wind_kt, spread, phenomena, taf_tx, visibility_m: (
                26.0,
                {
                    "past_peak": False,
                    "hrs_left": 2.0,
                    "rain_penalty": 0.0,
                    "ts_penalty": 0.0,
                    "visibility_penalty": 0.0,
                    "peak_locked": True,
                    "peak_lock_reason": "максимум почти выбран",
                    "sea_breeze_penalty": 0.0,
                    "wind_label": "",
                    "precip_label": "",
                    "use_taf_tx": False,
                },
            ),
        )
        pm.state["EGLC"]["day_max"] = 24.0
        pm.state["EGLC"]["day_state_date"] = pm.get_station_local_day("EGLC")[0]
        pm.state["EGLC"]["forecast_decision"] = None
        pm.state["EGLC"]["predicted_max"] = 26.0
        pm.state["EGLC"]["last_factors"]["past_peak"] = False
        pm.state["EGLC"]["last_factors"]["peak_locked"] = True

        ctx = pm._get_trading_context("EGLC")

        self.assertIsNotNone(ctx)
        self.assertEqual(ctx["best"], 24.0)
        self.assertTrue(ctx["locked"])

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
        pm.state["RJTT"]["stats_log"] = [
            {"date": "2026-04-11", "real_max": 21.0},
        ]

        text = pm.build_tomorrow_analysis("RJTT")

        self.assertIn(("RJTT", 13, 0), calls)
        self.assertIn("База завтра: <b>23.0°C</b>", text)
        self.assertIn("ЗАВТРА (12.04.2026)", text)
        self.assertIn("По твоему времени это завтра", text)
        self.assertIn("🔮 <b>СЦЕНА ЗАВТРА:</b>", text)
        self.assertIn("<b>ОБРАЗ ЗАВТРА</b>", text)
        self.assertIn("<b>ЧТО ДВИГАЕТ ДЕНЬ</b>", text)
        self.assertIn("<b>СЦЕНАРИЙ TMAX</b>", text)
        self.assertIn("<b>ГЛАВНЫЙ КОНФЛИКТ</b>", text)
        self.assertIn("<b>МОДЕЛИ И РЫНОК</b>", text)
        self.assertIn("Макс прошлого дня: <b>21.0°C</b> → завтра <b>23.0°C</b> (+2.0°C).", text)
        self.assertIn("Облака: облака 10%", text)
        self.assertIn("Ветер:", text)
        self.assertIn("Влага/осадки:", text)


if __name__ == "__main__":
    unittest.main()
