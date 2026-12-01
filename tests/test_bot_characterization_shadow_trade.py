import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import polymeteo_unified as pm
from bot_characterization_test_base import BotCharacterizationTestBase


class BotCharacterizationShadowTradeTests(BotCharacterizationTestBase, unittest.TestCase):
    def test_metar_physics_aliases_are_extracted_for_weather_gate(self):
        parsed = pm.parse_metar("EGLC 301950Z 24015KT 9999 BKN020 12/08 Q1012", "EGLC")

        self.assertEqual(parsed["dew_point"], 8.0)
        self.assertEqual(parsed["wind_speed_knots"], 15)
        self.assertEqual(parsed["cloud_cover_category"], "BKN")
        self.assertEqual(parsed["weather_description_ru"], "Облачно, без осадков")

    def test_metar_no_cloud_detected_inherits_clear_cloud_category(self):
        parsed = pm.parse_metar("EGLC 300720Z AUTO 09005KT 9999 NCD 12/03 Q1022", "EGLC")

        self.assertEqual(parsed["cloud_cover_category"], "CLR")
        self.assertEqual(parsed["weather_description_ru"], "Ясно, хорошая видимость")

    def test_metar_weather_description_translates_precipitation(self):
        parsed = pm.parse_metar("EGLC 301950Z 24015KT 9999 -RA BKN020 12/08 Q1012", "EGLC")

        self.assertEqual(parsed["weather_description_ru"], "Небольшой дождь, облачно")

    def test_metar_temp_dewpoint_parser_is_strict_token_only(self):
        parsed = pm.parse_metar("LLBG 011120Z 21015G25KT 9999 BKN020 15/10 Q1012", "LLBG")
        negative = pm.parse_metar("EFHK 011120Z 03008KT 9999 FEW020 M02/M05 Q1008", "EFHK")
        malformed = pm.parse_metar("LLBG 011120Z 21015G25KT 9999 TEMPO 0112/0118 Q1012 A2992", "LLBG")

        self.assertEqual(parsed["temp_c"], 15)
        self.assertEqual(parsed["dewpoint_c"], 10)
        self.assertEqual(parsed["temp_dewpoint_token"], "15/10")
        self.assertEqual(negative["temp_c"], -2)
        self.assertEqual(negative["dewpoint_c"], -5)
        self.assertIsNone(malformed["temp_c"])
        self.assertIsNone(malformed["dewpoint_c"])

    def test_metar_parser_discards_impossible_temp_below_dewpoint(self):
        self._patch("_physics_gate_log", lambda *args, **kwargs: None)
        parsed = pm.parse_metar("LLBG 011120Z 21010KT 9999 FEW035 09/11 Q1012", "LLBG")

        self.assertIsNone(parsed)

    def test_dashboard_current_temp_ignores_pws_when_airport_metar_is_valid(self):
        original_state = pm.state.get("LLBG")
        self._patch("_read_json_dict", lambda _path: {})
        pm.state["LLBG"] = {
            "pws_temp": 9.0,
            "last_metar": {
                "raw": "LLBG 010850Z 30010KT 9999 FEW035 23/11 Q1012 NOSIG",
                "temp_c": 23,
                "dewpoint_c": 11,
                "dew_point": 11,
                "sky": ["FEW035"],
                "phenomena": [],
                "cavok": False,
            },
            "last_good_metar": {
                "raw": "LLBG 010850Z 30010KT 9999 FEW035 23/11 Q1012 NOSIG",
                "temp_c": 23,
                "dewpoint_c": 11,
            },
            "day_max": 23.0,
            "day_min": 23.0,
            "day_max_time_local": "11:50",
            "day_min_time_local": "11:50",
            "last_observation_local_date": "2026-05-01",
            "last_day_state_info": {
                "state": "TRACKING",
                "title": "пик отслеживается",
                "trading_bias": "neutral",
                "confidence": 0.7,
                "remaining_gain": 0.5,
                "time_of_day_phase": "midday",
            },
            "last_source_qc_info": {"source_quality_grade": "C", "consensus_status": "local_hotspot"},
        }

        try:
            ctx = pm._station_shadow_trade_context("LLBG")
        finally:
            if original_state is None:
                pm.state.pop("LLBG", None)
            else:
                pm.state["LLBG"] = original_state

        self.assertEqual(ctx["current_temp"], 23.0)
        self.assertEqual(ctx["dew_point"], 11.0)

    def test_all_active_stations_have_explicit_iana_timezones(self):
        for icao in pm.TELEGRAM_ACTIVE_ICAOS:
            with self.subTest(icao=icao):
                tz_name = pm.station_timezone_name(icao)
                self.assertEqual(tz_name, pm.ICAO_TIMEZONES[icao])
                self.assertNotEqual(tz_name, "UTC")
                self.assertEqual(pm.station_local_dt(icao, datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)).tzinfo.key, tz_name)

        self.assertEqual(pm.ICAO_TIMEZONES["RKSI"], "Asia/Seoul")
        self.assertEqual(pm.ICAO_TIMEZONES["RKPK"], "Asia/Seoul")
        self.assertEqual(pm.ICAO_TIMEZONES["ZGSZ"], "Asia/Shanghai")
        self.assertEqual(pm.ICAO_TIMEZONES["ZUUU"], "Asia/Shanghai")
        self.assertEqual(pm.ICAO_TIMEZONES["NZWN"], "Pacific/Auckland")

    def test_local_midnight_reset_is_station_scoped(self):
        original_llbg = pm.state.get("LLBG")
        original_eglc = pm.state.get("EGLC")
        self._patch("_finalize_station_local_day", lambda *args, **kwargs: None)
        self._patch("save_day_state", lambda: None)
        self._patch("_apply_saved_day_max_floor_to_state", lambda *args, **kwargs: False)
        pm.state["LLBG"] = {
            "day_state_date": "2026-05-01",
            "day_max": 22.0,
            "day_min": 14.0,
        }
        pm.state["EGLC"] = {
            "day_state_date": "2026-05-01",
            "day_max": 99.0,
            "day_min": -99.0,
        }

        try:
            changed = pm.ensure_station_day_state_current(
                "LLBG",
                now_utc=datetime(2026, 5, 1, 22, 30, tzinfo=timezone.utc),
            )
            self.assertTrue(changed)
            self.assertEqual(pm.state["LLBG"]["day_state_date"], "2026-05-02")
            self.assertIsNone(pm.state["LLBG"]["day_max"])
            self.assertEqual(pm.state["EGLC"]["day_state_date"], "2026-05-01")
            self.assertEqual(pm.state["EGLC"]["day_max"], 99.0)
            self.assertEqual(pm.station_local_dt("EGLC", datetime(2026, 5, 1, 22, 30, tzinfo=timezone.utc)).date().isoformat(), "2026-05-01")
        finally:
            if original_llbg is None:
                pm.state.pop("LLBG", None)
            else:
                pm.state["LLBG"] = original_llbg
            if original_eglc is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_eglc

    def test_peak_locked_forces_zero_upside_potential(self):
        original_state = pm.state.get("EGLC")
        api_calls = []
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))
        self._patch("_station_local_peak_lock_allowed", lambda *args, **kwargs: True)
        pm.state["EGLC"] = {
            "day_max": 18.0,
            "day_min": 14.0,
            "day_max_time_local": "14:20",
            "day_min_time_local": "05:40",
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0, "cavok": True, "sky": [], "phenomena": []},
            "last_day_state_info": {
                "state": "PEAK_LOCKED",
                "title": "пик зафиксирован",
                "trading_bias": "avoid_upper_tail",
                "confidence": 0.91,
                "remaining_gain": 1.2,
                "time_of_day_phase": "closed",
            },
            "last_source_qc_info": {"source_quality_grade": "B"},
        }

        try:
            pm.send_station_analysis_card("EGLC", chat_id="chat-1")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        text = api_calls[0][1]["text"]
        self.assertIn("🌤 Погода сейчас: Ясно, хорошая видимость", text)
        self.assertIn("• <b>Потенциал роста:</b> ~0.0°C", text)

    def test_min_engine_physics_update_is_disabled(self):
        original_state = pm.state.get("EGLC")
        pm.state["EGLC"] = {
            "day_max": 14.0,
        }
        try:
            result = pm._update_tmin_physics_state(
                "EGLC",
                {
                    "dew_point": 7.0,
                    "wind_speed_knots": 14,
                    "cloud_cover_category": "BKN",
                },
                14.0,
                now_ts=4600.0,
            )
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertIsNone(result)

    def test_shadow_trade_buttons_show_live_market_suffix_when_cached(self):
        original_state = pm.state.get("EGLC")

        class Quote:
            display_price = 0.12
            display_pool_size = 4200.0

        self._patch("get_cached_market_quote", lambda *args, **kwargs: Quote())
        pm.state["EGLC"] = {
            "day_max": 18.0,
            "day_min": 14.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "trading_bias": "avoid_upper_tail",
                "remaining_gain": 1.2,
            },
            "last_source_qc_info": {"source_quality_grade": "C"},
        }

        try:
            row = pm._build_shadow_trade_keyboard_row("EGLC")
            button_texts = [button["text"] for button in row]
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertIn("🟢 YES 19.0°C | 12¢ | $4.2k", button_texts)
        self.assertIn("🎯 Центр 19°C", button_texts)
        self.assertFalse(any(text.startswith("🔴 NO") for text in button_texts))
        self.assertIn("👀 WAIT (19.0°C)", button_texts)

    def test_cached_no_quote_uses_yes_price_complement(self):
        original_state = pm.state.get("EGLC")
        pm.state["EGLC"] = {"live_odds": {"19°C": 0.12}}

        try:
            yes_quote = pm.get_cached_market_quote("EGLC", 19.0, "2026-05-01", side="YES")
            no_quote = pm.get_cached_market_quote("EGLC", 19.0, "2026-05-01", side="NO")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertEqual(yes_quote.display_price, 0.12)
        self.assertEqual(no_quote.display_price, 0.88)
        self.assertEqual(yes_quote.yes_price, 0.12)
        self.assertEqual(no_quote.no_price, 0.88)

    def test_dry_plateau_cap_is_visible_and_forces_no_trade_size(self):
        original_state = pm.state.get("LEMD")
        self._patch("get_cached_market_quote", lambda *args, **kwargs: None)
        pm.state["LEMD"] = {
            "day_max": 25.0,
            "predicted_max": 25.2,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {
                "temp_c": 25.0,
                "dewpoint_c": 6.0,
                "wind_kt": 7,
                "cloud_cover_category": "SCT",
                "phenomena": [],
            },
            "last_factors": {
                "dry_plateau_dampener": True,
                "dry_plateau_cap": 25.2,
                "dry_plateau_label": "dry plateau dampener",
            },
            "last_day_state_info": {
                "state": "TRACKING",
                "title": "пик отслеживается",
                "trading_bias": "support_upper_tail",
                "confidence": 0.74,
                "remaining_gain": 0.2,
                "time_of_day_phase": "afternoon",
            },
            "last_source_qc_info": {"source_quality_grade": "A"},
        }

        try:
            text = pm._render_operator_trader_dashboard_card("LEMD")
        finally:
            if original_state is None:
                pm.state.pop("LEMD", None)
            else:
                pm.state["LEMD"] = original_state

        self.assertIn("Сухое плато", text)
        self.assertIn("апсайд заблокирован", text)
        self.assertIn("Рекомендуемая ставка:</b> $0.00", text)
        self.assertIn("Грейд:</b> Grade D", text)

    def test_shadow_trade_center_button_replaces_no_for_dry_run_review(self):
        original_state = pm.state.get("EGLC")
        pm.state["EGLC"] = {
            "day_max": 19.0,
            "day_min": 14.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 19.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "trading_bias": "avoid_upper_tail",
                "remaining_gain": 0.2,
            },
            "last_source_qc_info": {"source_quality_grade": "C"},
        }

        try:
            row = pm._build_shadow_trade_keyboard_row("EGLC")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        button_texts = [button["text"] for button in row]
        callback_data = [button["callback_data"] for button in row]
        self.assertIn("🟢 YES (19.0°C)", button_texts)
        self.assertIn("🎯 Центр 19°C", button_texts)
        self.assertNotIn("🔴 NO (19.0°C)", button_texts)
        self.assertIn("👀 WAIT (19.0°C)", button_texts)
        self.assertIn("shdw_EGLC_center_19.0_20260501", callback_data)

    def test_shadow_trade_center_button_prefers_scenario_center_temperature(self):
        original_state = pm.state.get("EHAM")
        pm.state["EHAM"] = {
            "day_max": 14.0,
            "predicted_max": 14.3,
            "target_strike": 14.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 14.0, "dewpoint_c": 10.0},
            "last_weather_snapshot": {
                "forecast_max_c": 14.3,
                "parallel_consensus_max_c": 17.4,
                "monte_carlo_p50_tmax_c": 17.9,
            },
        }

        try:
            row = pm._build_shadow_trade_keyboard_row("EHAM")
        finally:
            if original_state is None:
                pm.state.pop("EHAM", None)
            else:
                pm.state["EHAM"] = original_state

        button_texts = [button["text"] for button in row]
        callback_data = [button["callback_data"] for button in row]
        self.assertIn("🎯 Центр 18°C", button_texts)
        self.assertIn("shdw_EHAM_center_18.0_20260501", callback_data)

    def test_no_side_callback_logs_buy_no_shadow_trade(self):
        original_state = pm.state.get("EGLC")
        answers = []
        logged = []
        self._patch("answer_callback", lambda callback_id, text="": answers.append((callback_id, text)))
        self._patch("log_operator_shadow_trade", lambda **kwargs: logged.append(kwargs) or {
            "action": kwargs["action"],
            "market_strike": kwargs["market_strike"],
        })
        pm.state["EGLC"] = {
            "day_max": 18.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "trading_bias": "avoid_upper_tail",
                "remaining_gain": 1.2,
            },
            "last_source_qc_info": {"source_quality_grade": "C"},
        }

        try:
            pm.handle_callback("cb-1", "chat-1", "shdw_EGLC_no_19.0_20260501")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]["market_side"], "NO")
        self.assertEqual(logged[0]["market_strike"], 19.0)
        self.assertIn("button_pressed_at_utc", logged[0])
        self.assertIn("button_pressed_at_local", logged[0])
        self.assertEqual(logged[0]["station_timezone"], "Europe/London")
        self.assertEqual(answers, [("cb-1", "Shadow Trade: NO TMAX 19.0°C записан.")])

    def test_scenario_center_callback_is_informational_only(self):
        original_state = pm.state.get("EHAM")
        answers = []
        logged = []
        self._patch("answer_callback", lambda callback_id, text="": answers.append((callback_id, text)))
        self._patch("log_operator_shadow_trade", lambda **kwargs: logged.append(kwargs))
        pm.state["EHAM"] = {
            "day_max": 14.0,
            "target_strike": 14.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 14.0, "dewpoint_c": 10.0},
            "last_weather_snapshot": {
                "forecast_max_c": 14.3,
                "parallel_consensus_max_c": 17.4,
                "monte_carlo_p50_tmax_c": 17.9,
            },
        }

        try:
            pm.handle_callback("cb-1", "chat-1", "shdw_EHAM_center_18.0_20260501")
        finally:
            if original_state is None:
                pm.state.pop("EHAM", None)
            else:
                pm.state["EHAM"] = original_state

        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]["action"], "CENTER")
        self.assertIsNone(logged[0]["market_side"])
        self.assertEqual(logged[0]["market_kind"], "scenario_center")
        self.assertEqual(logged[0]["bot_target"], 17.9)
        self.assertEqual(logged[0]["market_strike"], 18.0)
        self.assertEqual(answers, [("cb-1", "Центр: 17.9°C → 18°C · факт 14.0°C · цель 14.0°C")])

    def test_scenario_center_bucket_rounding_keeps_half_as_wait_zone(self):
        self.assertEqual(pm._format_scenario_center_bucket(26.6), "27°C")
        self.assertEqual(pm._format_scenario_center_bucket(26.4), "26°C")
        self.assertEqual(pm._format_scenario_center_bucket(26.5), "между 26/27°C")
        self.assertEqual(pm._format_scenario_center_button({"center_c": 26.5}), "🎯 Центр 26/27°C")
        self.assertEqual(pm._operator_center_token(26.5), "26.5")

    def test_scenario_center_half_click_logs_between_buckets_not_market_bucket(self):
        original_state = pm.state.get("UUWW")
        answers = []
        logged = []
        self._patch("answer_callback", lambda callback_id, text="": answers.append((callback_id, text)))
        self._patch("log_operator_shadow_trade", lambda **kwargs: logged.append(kwargs))
        pm.state["UUWW"] = {
            "day_max": 27.0,
            "target_strike": 28.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 27.0, "dewpoint_c": 12.0},
            "last_weather_snapshot": {
                "forecast_max_c": 27.0,
                "parallel_consensus_max_c": 27.5,
            },
        }

        try:
            row = pm._build_shadow_trade_keyboard_row("UUWW")
            pm.handle_callback("cb-1", "chat-1", "shdw_UUWW_center_27.5_20260501")
        finally:
            if original_state is None:
                pm.state.pop("UUWW", None)
            else:
                pm.state["UUWW"] = original_state

        self.assertIn("🎯 Центр 27/28°C", [button["text"] for button in row])
        self.assertIn("shdw_UUWW_center_27.5_20260501", [button["callback_data"] for button in row])
        self.assertEqual(len(logged), 1)
        self.assertIsNone(logged[0]["market_strike"])
        self.assertTrue(logged[0]["extra"]["scenario_center_between_buckets"])
        self.assertEqual(logged[0]["extra"]["scenario_center_between_c"], 27.5)
        self.assertEqual(
            answers,
            [("cb-1", "Центр: 27.5°C → между 27/28°C · это не бакет Polymarket, лучше WAIT · факт 27.0°C · цель 28.0°C")],
        )

    def test_scenario_center_stats_lines_compare_bucket_to_closeout(self):
        rows = [
            {
                "icao": "EHAM",
                "action": "CENTER",
                "target_local_date": "2026-05-01",
                "market_strike": 18.0,
                "bot_target": 17.9,
            },
            {
                "icao": "EGLC",
                "action": "CENTER",
                "target_local_date": "2026-05-02",
                "market_strike": 15.0,
                "bot_target": 15.2,
            },
            {
                "icao": "LTFM",
                "action": "CENTER",
                "target_local_date": "2026-05-03",
                "market_strike": 19.0,
                "bot_target": 19.0,
            },
        ]
        state_map = {
            "EHAM": {"stats_log": [{"date": "2026-05-01", "real_max": 18.1}]},
            "EGLC": {"stats_log": [{"date": "2026-05-02", "real_max": 16.0}]},
            "LTFM": {"stats_log": []},
        }

        lines = pm._build_scenario_center_stats_lines(rows, state_map)
        text = "\n".join(lines)

        self.assertIn("Сценарный центр", text)
        self.assertIn("совпало: <b>1/2</b> (50%)", text)
        self.assertIn("ждём: <b>1</b>", text)
        self.assertIn("Amsterdam", text)

    def test_shadow_trade_callback_logs_auto_strike_payload(self):
        original_state = pm.state.get("EGLC")
        answers = []
        logged = []
        self._patch("answer_callback", lambda callback_id, text="": answers.append((callback_id, text)))
        self._patch("log_operator_shadow_trade", lambda **kwargs: logged.append(kwargs) or {
            "action": kwargs["action"],
            "market_strike": kwargs["market_strike"],
        })
        pm.state["EGLC"] = {
            "day_max": 18.0,
            "day_min": 14.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "trading_bias": "avoid_upper_tail",
                "remaining_gain": 1.2,
            },
            "last_source_qc_info": {"source_quality_grade": "C"},
        }

        try:
            pm.handle_callback("cb-1", "chat-1", "shdw_EGLC_buy_19.0_20260501")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]["icao"], "EGLC")
        self.assertEqual(logged[0]["action"], "BUY")
        self.assertEqual(logged[0]["market_side"], "YES")
        self.assertEqual(logged[0]["market_strike"], 19.0)
        self.assertEqual(logged[0]["market_kind"], "tmax")
        self.assertEqual(logged[0]["bot_target"], 19.2)
        self.assertEqual(logged[0]["day_max_at_entry"], 18.0)
        self.assertEqual(logged[0]["target_local_date"], "2026-05-01")
        self.assertEqual(logged[0]["bias"], "avoid_upper_tail")
        self.assertIn("button_pressed_at_utc", logged[0])
        self.assertIn("button_pressed_at_local", logged[0])
        self.assertEqual(logged[0]["station_timezone"], "Europe/London")
        self.assertEqual(answers, [("cb-1", "Shadow Trade: YES TMAX 19.0°C записан.")])

    def test_shadow_trade_wait_callback_logs_observation_with_strike(self):
        original_state = pm.state.get("EGLC")
        answers = []
        logged = []
        self._patch("answer_callback", lambda callback_id, text="": answers.append((callback_id, text)))
        self._patch("log_operator_shadow_trade", lambda **kwargs: logged.append(kwargs) or {
            "action": kwargs["action"],
            "market_strike": kwargs["market_strike"],
        })
        pm.state["EGLC"] = {
            "day_max": 18.0,
            "day_min": 14.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "trading_bias": "avoid_upper_tail",
                "remaining_gain": 1.2,
            },
            "last_source_qc_info": {"source_quality_grade": "C"},
        }

        try:
            pm.handle_callback("cb-1", "chat-1", "shdw_EGLC_wait_19.0_20260501")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]["icao"], "EGLC")
        self.assertEqual(logged[0]["action"], "WAIT")
        self.assertIsNone(logged[0]["market_side"])
        self.assertEqual(logged[0]["market_strike"], 19.0)
        self.assertEqual(logged[0]["market_kind"], "tmax")
        self.assertEqual(logged[0]["entry_temp"], 18.0)
        self.assertEqual(logged[0]["day_max_at_entry"], 18.0)
        self.assertEqual(logged[0]["bot_target"], 19.2)
        self.assertEqual(logged[0]["target_local_date"], "2026-05-01")
        self.assertIn("button_pressed_at_utc", logged[0])
        self.assertIn("button_pressed_at_local", logged[0])
        self.assertEqual(logged[0]["station_timezone"], "Europe/London")
        self.assertEqual(answers, [("cb-1", "Наблюдение записано.")])

    def test_shadow_trade_callback_rejects_disabled_min_payload(self):
        answers = []
        logged = []
        self._patch("answer_callback", lambda callback_id, text="": answers.append((callback_id, text)))
        self._patch("log_operator_shadow_trade", lambda **kwargs: logged.append(kwargs))

        pm.handle_callback("cb-1", "chat-1", "shdm_EGLC_buy_14.0_20260501")

        self.assertEqual(logged, [])
        self.assertEqual(answers, [("cb-1", "MIN Engine отключён: сделка не записана.")])

    def test_shadow_settlement_date_prefers_station_local_target_date(self):
        row = {
            "trade_date": "2026-04-30",
            "target_local_date": "2026-05-01",
        }

        self.assertEqual(pm._track_date_from_row(row), "2026-05-01")

    def test_callback_menu_shows_menu_and_reply_keyboard(self):
        calls = []
        self._patch("send_menu", lambda chat_id=None: calls.append(("menu", chat_id)))
        self._patch("send_reply_keyboard", lambda chat_id=None: calls.append(("reply_keyboard", chat_id)))

        pm.handle_callback("cb-1", "chat-1", "menu")

        self.assertEqual(calls, [("menu", "chat-1"), ("reply_keyboard", "chat-1")])

    def test_callback_menu_is_suppressed_to_signal_only_notice_when_mode_enabled(self):
        calls = []
        self._patch("send_signal_only_notice", lambda chat_id=None: calls.append(("signal_only", chat_id)))
        self._patch("unified_signal_only_telegram_mode", lambda: True)

        pm.handle_callback("cb-1", "chat-1", "menu")

        self.assertEqual(calls, [("signal_only", "chat-1")])

    def test_callback_active_city_routes_to_station_analysis_card(self):
        calls = []
        self._patch(
            "send_station_analysis_card",
            lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)),
        )

        pm.handle_callback("cb-1", "chat-1", "tlv")

        self.assertEqual(calls, [("LLBG", "chat-1", False)])

    def test_callback_ankara_city_routes_to_station_analysis_card(self):
        calls = []
        self._patch(
            "send_station_analysis_card",
            lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)),
        )

        pm.handle_callback("cb-1", "chat-1", "ank")

        self.assertEqual(calls, [("LTAC", "chat-1", False)])

    def test_callback_tomorrow_city_routes_to_tomorrow_card(self):
        calls = []
        self._patch("send_tomorrow_analysis_card", lambda icao, chat_id=None: calls.append((icao, chat_id)))

        pm.handle_callback("cb-1", "chat-1", "tomorrow_tlv")

        self.assertEqual(calls, [("LLBG", "chat-1")])

    def test_details_command_for_ankara_routes_to_station_analysis_card(self):
        calls = []
        self._patch(
            "send_station_analysis_card",
            lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)),
        )

        pm.handle_command("chat-1", "/details_ank")

        self.assertEqual(calls, [("LTAC", "chat-1", False)])

    def test_day_max_alert_dedupe_state_persists_across_restart(self):
        original_ltfm = copy.deepcopy(pm.state["LTFM"])
        original_day_state_file = pm.DAY_STATE_FILE
        original_day_state_floor_file = pm.DAY_STATE_FLOOR_FILE

        with tempfile.TemporaryDirectory() as tmp:
            try:
                pm.DAY_STATE_FILE = Path(tmp) / "day_state.json"
                pm.DAY_STATE_FLOOR_FILE = Path(tmp) / "day_state_floor.json"
                pm.state["LTFM"].update({
                    "day_state_date": "2026-05-13",
                    "day_max": 23.0,
                    "day_max_time_local": "14:10",
                    "last_max_alert_time": 12345.0,
                    "last_max_alert_key": "2026-05-13|23.0",
                    "last_max_alert_temp": 23.0,
                })

                pm.save_day_state()

                saved = json.loads(pm.DAY_STATE_FILE.read_text(encoding="utf-8"))
                self.assertEqual(saved["LTFM"]["last_max_alert_time"], 12345.0)
                self.assertEqual(saved["LTFM"]["last_max_alert_key"], "2026-05-13|23.0")
                self.assertEqual(saved["LTFM"]["last_max_alert_temp"], 23.0)
            finally:
                pm.DAY_STATE_FILE = original_day_state_file
                pm.DAY_STATE_FLOOR_FILE = original_day_state_floor_file
                pm.state["LTFM"] = original_ltfm


if __name__ == "__main__":
    unittest.main()
