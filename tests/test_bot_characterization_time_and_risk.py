import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import polymeteo_unified as pm
from bot_characterization_test_base import BotCharacterizationTestBase


class BotCharacterizationTimeAndRiskTests(BotCharacterizationTestBase, unittest.TestCase):
    def test_station_local_day_uses_iana_timezone_for_asian_markets(self):
        now_utc = datetime(2026, 4, 30, 15, 1, tzinfo=timezone.utc)

        local_day, offset = pm.get_station_local_day("RJTT", now_utc=now_utc)

        self.assertEqual(local_day, "2026-05-01")
        self.assertEqual(offset, 9.0)

    def test_time_to_close_uses_station_local_midnight(self):
        now_utc = datetime(2026, 4, 30, 14, 30, tzinfo=timezone.utc)

        self.assertEqual(pm.station_local_dt("RJTT", now_utc).strftime("%Y-%m-%d %H:%M"), "2026-04-30 23:30")
        self.assertEqual(pm.station_seconds_until_local_close("RJTT", now_utc), 1799)

    def test_metar_timestamp_converts_from_utc_to_station_local_time(self):
        obs_utc = datetime(2026, 4, 30, 14, 30, tzinfo=timezone.utc)

        local_dt = pm.station_observation_local_dt("RJTT", {"obs_dt": obs_utc})

        self.assertEqual(local_dt.strftime("%Y-%m-%d %H:%M"), "2026-04-30 23:30")

    def test_metar_local_date_crosses_into_station_calendar_day(self):
        obs_utc = datetime(2026, 4, 30, 15, 20, tzinfo=timezone.utc)

        local_date, local_dt = pm.station_observation_local_date("RJTT", {"obs_dt": obs_utc})

        self.assertEqual(local_date, "2026-05-01")
        self.assertEqual(local_dt.strftime("%H:%M"), "00:20")

    def test_tomorrow_command_sends_forecast_for_each_visible_city(self):
        sent_messages = []
        self._patch("iter_ui_icaos", lambda: ["LTAC", "EFHK"])
        self._patch("build_tomorrow_analysis", lambda icao: f"TOMORROW:{icao}")
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))

        pm.handle_command("chat-1", "/tomorrow")

        self.assertEqual(
            sent_messages,
            [("TOMORROW:LTAC", "chat-1"), ("TOMORROW:EFHK", "chat-1")],
        )

    def test_polymarket_command_preserves_compact_flag_behavior(self):
        calls = []
        sent_messages = []
        self._patch(
            "build_polymarket_opportunities",
            lambda compact=True, icaos=None: calls.append((compact, tuple(icaos or ()))) or f"PM compact={compact}",
        )
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))

        pm.handle_command("chat-1", "/pm")
        pm.handle_command("chat-1", "/pm full")

        self.assertEqual(calls, [(True, tuple(pm.iter_ui_icaos())), (False, tuple(pm.iter_ui_icaos()))])
        self.assertEqual(
            sent_messages,
            [("PM compact=True", "chat-1"), ("PM compact=False", "chat-1")],
        )

    def test_preconfirmation_alert_suppresses_same_city_level_spam(self):
        original_state = copy.deepcopy(pm.state["LEMD"])
        sent_messages = []
        signal = {
            "pre_alert_state": "likely_flip_soon",
            "pre_alert_signature": "noisy-sig-1",
            "pre_alert_line": "Предварительный сигнал.",
            "current_temp_c": 21.0,
            "day_max_c": 21.0,
            "next_level_c": 22.0,
            "truth_status": "display_only",
            "alert_status": "proxy_observation_only",
            "hot_market_tier": "hot",
            "threshold_pressure_score": 72.0,
            "confidence_band": "high",
            "odds_status": "live_quotes",
            "local_hour": 13.0,
        }
        self._patch("send_city_tg", lambda icao, msg: sent_messages.append((icao, msg)))
        self._patch("save_day_state", lambda: None)
        self._patch("get_station_local_day", lambda icao: ("2026-05-18", 2))
        try:
            pm.state["LEMD"].update({
                "last_pre_alert_state": "none",
                "last_pre_alert_signature": None,
                "last_pre_alert_ts": 0.0,
                "last_pre_alert_sent_keys": {},
            })

            pm._emit_preconfirmation_alert_if_needed("LEMD", hot_signal=dict(signal))
            noisy_same_level = dict(signal)
            noisy_same_level["pre_alert_signature"] = "noisy-sig-2"
            pm._emit_preconfirmation_alert_if_needed("LEMD", hot_signal=noisy_same_level)
            noisy_same_level["pre_alert_state"] = "candidate_max"
            noisy_same_level["pre_alert_signature"] = "candidate-max-same-level"
            pm._emit_preconfirmation_alert_if_needed("LEMD", hot_signal=noisy_same_level)
        finally:
            pm.state["LEMD"] = original_state

        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sent_messages[0][0], "LEMD")

    def test_preconfirmation_alert_suppresses_warm_operator_noise(self):
        original_state = copy.deepcopy(pm.state["LEMD"])
        sent_messages = []
        signal = {
            "pre_alert_state": "approaching_max",
            "pre_alert_signature": "warm-sig",
            "pre_alert_line": "Warm signal.",
            "current_temp_c": 21.0,
            "day_max_c": 21.0,
            "next_level_c": 22.0,
            "truth_status": "display_only",
            "alert_status": "proxy_observation_only",
            "hot_market_tier": "warm",
            "threshold_pressure_score": 48.0,
            "confidence_band": "medium",
            "odds_status": "live_quotes",
            "local_hour": 13.0,
        }
        self._patch("send_city_tg", lambda icao, msg: sent_messages.append((icao, msg)))
        self._patch("save_day_state", lambda: None)
        self._patch("get_station_local_day", lambda icao: ("2026-05-18", 2))
        try:
            pm.state["LEMD"].update({
                "last_pre_alert_state": "none",
                "last_pre_alert_signature": None,
                "last_pre_alert_ts": 0.0,
                "last_pre_alert_sent_keys": {},
            })

            pm._emit_preconfirmation_alert_if_needed("LEMD", hot_signal=dict(signal))
        finally:
            pm.state["LEMD"] = original_state

        self.assertEqual(sent_messages, [])

    def test_preconfirmation_alert_can_be_disabled_without_muting_order_alerts(self):
        original_state = copy.deepcopy(pm.state["LEMD"])
        original_enabled = pm.PRECONFIRMATION_ALERTS_ENABLED
        sent_messages = []
        signal = {
            "pre_alert_state": "likely_flip_soon",
            "pre_alert_signature": "disabled-sig",
            "pre_alert_line": "Предварительный сигнал.",
            "current_temp_c": 21.0,
            "day_max_c": 21.0,
            "next_level_c": 22.0,
            "truth_status": "display_only",
            "alert_status": "proxy_observation_only",
            "hot_market_tier": "hot",
            "threshold_pressure_score": 72.0,
            "confidence_band": "high",
            "odds_status": "live_quotes",
            "local_hour": 13.0,
        }
        self._patch("send_city_tg", lambda icao, msg: sent_messages.append((icao, msg)))
        self._patch("save_day_state", lambda: None)
        self._patch("get_station_local_day", lambda icao: ("2026-05-18", 2))
        try:
            pm.PRECONFIRMATION_ALERTS_ENABLED = False
            pm.state["LEMD"].update({
                "last_pre_alert_state": "none",
                "last_pre_alert_signature": None,
                "last_pre_alert_ts": 0.0,
                "last_pre_alert_sent_keys": {},
            })

            pm._emit_preconfirmation_alert_if_needed("LEMD", hot_signal=dict(signal))
        finally:
            pm.PRECONFIRMATION_ALERTS_ENABLED = original_enabled
            pm.state["LEMD"] = original_state

        self.assertEqual(sent_messages, [])

    def test_weather_change_alerts_ignore_non_precip_phenomena(self):
        self.assertFalse(pm._phenomena_has_precip(["BR"]))
        self.assertFalse(pm._phenomena_has_precip(["HZ"]))
        self.assertTrue(pm._phenomena_has_precip(["-RA"]))
        self.assertTrue(pm._phenomena_has_precip(["TSRA"]))

    def test_day_max_operator_alert_requires_bucket_boundary_or_big_jump(self):
        self.assertFalse(pm._day_max_operator_alert_allowed("LEMD", 24.0, 24.49, local_hour=13.0))
        self.assertTrue(pm._day_max_operator_alert_allowed("LEMD", 24.1, 24.6, local_hour=13.0))
        self.assertTrue(pm._day_max_operator_alert_allowed("LEMD", 24.0, 25.0, local_hour=13.0))
        self.assertFalse(pm._day_max_operator_alert_allowed("NZWN", 14.0, 15.0, local_hour=13.0))

    def test_edge_alerts_do_not_emit_for_shadow_active_cities(self):
        sent_messages = []
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))

        pm._send_edge_alert("NZWN", [("15", 0.1, 0.7, 0.6, "test")])

        self.assertEqual(sent_messages, [])

    def test_polymarket_opportunities_show_market_reference_for_wu_city(self):
        original_state = pm.state.get("EGLC")
        self._patch(
            "build_market_scan_rows",
            lambda *_args, **_kwargs: [
                {
                    "icao": "EGLC",
                    "name": "London",
                    "predicted": 15.8,
                    "confidence": 74.0,
                    "top_item": {
                        "market_prob": 0.21,
                        "our_prob": 0.47,
                        "edge_pct": 0.26,
                        "contract_label": "16",
                        "label": "proxy max уже не равен settlement-source",
                    },
                }
            ],
        )
        self._patch("get_forecast_decision", lambda icao: {"source": "NEW_MAX", "locked": False})
        self._patch(
            "build_resolution_guard",
            lambda *_args, **_kwargs: {"resolution_mode": "wu_daily_history_finalized"},
        )
        pm.state["EGLC"] = {
            "day_max": 15.0,
            "last_wu_history_confirm": {
                "source_confirmed_intraday": True,
                "source_summary_max_c": 16.0,
                "finalized": False,
                "confirm_status": "current_day_summary_open",
            },
        }

        try:
            text = pm.build_polymarket_opportunities(compact=True)
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertIn("🧭", text)
        self.assertIn("WU daily summary", text)
        self.assertIn("16.0°C", text)
        self.assertIn("не финальный резолв", text)
        self.assertNotIn("🤖", text)
        self.assertNotIn("🪜", text)

    def test_polymarket_historical_hint_respects_rollout_gate(self):
        original_state = pm.state.get("LLBG")
        self._patch(
            "build_market_scan_rows",
            lambda *_args, **_kwargs: [
                {
                    "icao": "LLBG",
                    "name": "Tel Aviv",
                    "predicted": 30.4,
                    "confidence": 76.0,
                    "top_item": {
                        "market_prob": 0.41,
                        "our_prob": 0.58,
                        "edge_pct": 0.17,
                        "contract_label": "30",
                        "label": "candidate heat edge",
                    },
                }
            ],
        )
        self._patch("get_forecast_decision", lambda icao: {"source": "NEW_MAX", "locked": False})
        self._patch("build_resolution_guard", lambda *_args, **_kwargs: {"resolution_mode": "airport_station"})
        self._patch(
            "build_historical_hint_summary",
            lambda *_args, **_kwargs: {"summary_line": "📊 чаще стоит на месте.", "show_in_pm": True},
        )
        pm.state["LLBG"] = {
            "day_max": 29.0,
            "last_wu_history_confirm": {},
        }

        try:
            compact_text = pm.build_polymarket_opportunities(compact=True)
            full_text = pm.build_polymarket_opportunities(compact=False)
        finally:
            if original_state is None:
                pm.state.pop("LLBG", None)
            else:
                pm.state["LLBG"] = original_state

        self.assertNotIn("чаще стоит на месте", compact_text)
        self.assertNotIn("📊 чаще стоит на месте.", full_text)

    def test_performance_command_sends_performance_report(self):
        sent_messages = []
        self._patch("build_performance_report", lambda: "PERFORMANCE REPORT")
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))

        pm.handle_command("chat-1", "/performance")

        self.assertEqual(sent_messages, [("PERFORMANCE REPORT", "chat-1")])

    def test_market_implied_probability_maps_live_odds_to_exact_bucket(self):
        implied, label = pm._market_implied_for_target({"15": 0.0035, "16": 0.0225, "17": 0.15}, 16.0)

        self.assertEqual(label, "16°C")
        self.assertAlmostEqual(implied, 0.0225)
        self.assertAlmostEqual(pm._quant_market_edge_pct(80.0, implied), 77.75)

    def test_market_implied_probability_uses_exact_settlement_bucket(self):
        implied, label = pm._market_implied_for_target(
            {"23": 0.18, "24": 0.645, "25": 0.155, "26": 0.0215, "≥27": 0.009},
            24.0,
        )

        self.assertEqual(label, "24°C")
        self.assertAlmostEqual(implied, 0.645)

    def test_market_implied_probability_supports_upper_tail_bucket(self):
        implied, label = pm._market_implied_for_target(
            {"20": 0.0005, "21": 0.565, "22": 0.365, "≥23": 0.085},
            23.0,
        )

        self.assertEqual(label, "≥23°C")
        self.assertAlmostEqual(implied, 0.085)

    def test_live_gamma_anchor_never_uses_historical_memory_as_today_anchor(self):
        self._patch("_cached_gamma_anchor_tmax", lambda *_args, **_kwargs: None)

        anchor = pm._resolve_live_gamma_anchor(
            "RJTT",
            "2026-05-05",
            {"tmax_model": 20.6, "historical_anchor_tmax": 26.9},
        )

        self.assertEqual(anchor["anchor_tmax"], 20.6)
        self.assertEqual(anchor["anchor_source"], "open_meteo_daily_forecast")
        self.assertFalse(anchor["historical_anchor_allowed"])

    def test_live_gamma_anchor_prefers_exact_station_day_cache(self):
        self._patch("_cached_gamma_anchor_tmax", lambda *_args, **_kwargs: 20.8)

        anchor = pm._resolve_live_gamma_anchor("RJTT", "2026-05-05", {"tmax_model": 20.6})

        self.assertEqual(anchor["anchor_tmax"], 20.8)
        self.assertEqual(anchor["anchor_source"], "gamma_anchors_live_cache")
        self.assertEqual(anchor["target_local_date"], "2026-05-05")

    def test_trading_target_uses_projected_bucket_not_next_observed_degree(self):
        self.assertEqual(pm._trading_target_strike_from_forecast(22.8, 18.0), 23.0)
        self.assertEqual(pm._trading_target_strike_from_forecast(19.4, 16.0), 19.0)
        self.assertEqual(pm._trading_target_strike_from_forecast(19.5, 16.0), 20.0)
        self.assertEqual(pm._trading_target_strike_from_forecast(23.1, 22.0), 23.0)
        self.assertEqual(pm._trading_target_strike_from_forecast(23.1, 23.0), 23.0)
        self.assertEqual(pm._trading_target_strike_from_forecast(None, 18.0), 18.0)
        self.assertEqual(pm._trading_target_strike_from_forecast(21.0, 21.0), 21.0)

    def test_trading_target_bucket_policy_applies_to_all_active_cards(self):
        for icao in pm.TELEGRAM_ACTIVE_ICAOS:
            with self.subTest(icao=icao):
                target = pm._trading_target_strike_from_forecast(22.8, 18.0)
                self.assertEqual(target, 23.0)

    def test_status_command_uses_status_provider_and_formatter_path(self):
        sent_messages = []
        status_rows = [{"kind": "ok", "name": "Ankara", "temperature_text": "18.0°C", "age_text": "5м", "model_value": 20.6}]
        seen_station_sets = []
        self._patch(
            "build_runtime_status_snapshots",
            lambda stations, state, temp_formatter: seen_station_sets.append(tuple(stations.keys())) or status_rows,
        )
        self._patch("render_status_report", lambda checked_at_utc, rows, uptime_min: f"STATUS rows={len(rows)} uptime={uptime_min}")
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))
        pm.bot_state["startup_ts"] = pm.time.time() - 600

        pm.handle_command("chat-1", "/status")

        self.assertEqual(seen_station_sets, [tuple(pm.iter_ui_icaos())])
        self.assertEqual(sent_messages, [("STATUS rows=1 uptime=10", "chat-1")])

    def test_ltac_command_routes_to_station_analysis_card(self):
        calls = []
        self._patch(
            "send_station_analysis_card",
            lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)),
        )

        pm.handle_command("chat-1", "/ltac")

        self.assertEqual(calls, [("LTAC", "chat-1", False)])

    def test_send_station_analysis_card_does_not_expose_detailed_button(self):
        api_calls = []
        self._patch("build_station_analysis", lambda icao, detailed=False: "CARD")
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))

        pm.send_station_analysis_card("LLBG", chat_id="chat-1")

        self.assertEqual(len(api_calls), 1)
        self.assertEqual(api_calls[0][0], "sendMessage")
        keyboard = api_calls[0][1]["reply_markup"]["inline_keyboard"]
        button_texts = [button["text"] for row in keyboard for button in row]
        self.assertNotIn("🔎 Подробный разбор", button_texts)

    def test_send_station_analysis_card_restores_shadow_trade_auto_strike_buttons(self):
        original_state = pm.state.get("EGLC")
        api_calls = []
        self._patch("build_station_analysis", lambda icao, detailed=False: "OLD VERBOSE CARD")
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))
        pm.state["EGLC"] = {
            "day_max": 18.0,
            "day_min": 14.0,
            "day_max_time_local": "14:20",
            "day_min_time_local": "05:40",
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "state": "STALLING",
                "title": "темп стоит",
                "trading_bias": "avoid_upper_tail",
                "confidence": 0.82,
                "remaining_gain": 1.2,
                "time_of_day_phase": "midday",
            },
            "last_source_qc_info": {
                "source_quality_grade": "C",
                "consensus_status": "soft_confirmed",
                "quality_summary": "источники согласованы",
            },
        }

        try:
            pm.send_station_analysis_card("EGLC", chat_id="chat-1")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        self.assertEqual(len(api_calls), 1)
        text = api_calls[0][1]["text"]
        self.assertEqual(text, "OLD VERBOSE CARD")
        keyboard = api_calls[0][1]["reply_markup"]["inline_keyboard"]
        button_texts = [button["text"] for row in keyboard for button in row]
        callback_data = [button["callback_data"] for row in keyboard for button in row]
        self.assertIn("🟢 YES (19.0°C)", button_texts)
        self.assertIn("🎯 Центр 19°C", button_texts)
        self.assertFalse(any(text.startswith("🔴 NO") for text in button_texts))
        self.assertIn("👀 WAIT (19.0°C)", button_texts)
        self.assertFalse(any("MIN" in text or "❄️" in text for text in button_texts))
        self.assertIn("shdw_EGLC_buy_19.0_20260501", callback_data)
        self.assertIn("shdw_EGLC_center_19.0_20260501", callback_data)
        self.assertIn("shdw_EGLC_wait_19.0_20260501", callback_data)
        self.assertFalse(any(data.startswith("shdm_") for data in callback_data))

    def test_auto_strike_uses_nearest_integer_rounding(self):
        self.assertEqual(pm._operator_target_strike_token(19.2), "19.0")
        self.assertEqual(pm._operator_target_strike_token(19.6), "20.0")

    def test_risk_sizing_maps_grades_to_units(self):
        cases = [
            ("A", 3.0),
            ("B", 1.5),
            ("C", 0.5),
            ("D", 0.0),
            ("?", 0.0),
        ]
        self._patch("get_cached_market_quote", lambda *_args, **_kwargs: None)
        for grade, expected_units in cases:
            with self.subTest(grade=grade):
                ctx = pm._risk_sizing_context({
                    "icao": "EGLC",
                    "source_quality_grade": grade,
                    "trading_bias": "support_upper_tail",
                    "target_strike": "19.0",
                    "target_local_date": "2026-05-01",
                })
                self.assertEqual(ctx["units"], expected_units)
                self.assertEqual(ctx["usd"], expected_units * pm.BASE_UNIT_USD)

    def test_risk_sizing_flags_poor_rr_and_dead_money(self):
        class PoorNoQuote:
            yes_price = 0.12
            no_price = 0.88

        class DeadYesQuote:
            yes_price = 0.08
            no_price = 0.92

        self._patch(
            "get_cached_market_quote",
            lambda icao, strike, date, **kwargs: PoorNoQuote(),
        )
        poor_no = pm._risk_sizing_context({
            "icao": "EGLC",
            "source_quality_grade": "A",
            "trading_bias": "avoid_upper_tail",
            "target_strike": "19.0",
            "target_local_date": "2026-05-01",
        })
        self.assertIn("POOR R/R", poor_no["rr_label"])
        self.assertEqual(poor_no["side"], "NO")

        self._patch(
            "get_cached_market_quote",
            lambda icao, strike, date, **kwargs: DeadYesQuote(),
        )
        dead_yes = pm._risk_sizing_context({
            "icao": "EGLC",
            "source_quality_grade": "A",
            "trading_bias": "support_upper_tail",
            "target_strike": "19.0",
            "target_local_date": "2026-05-01",
        })
        self.assertIn("DEAD MONEY", dead_yes["rr_label"])
        self.assertEqual(dead_yes["side"], "YES")

    def test_eglc_quant_memory_caps_low_probability_risk_size(self):
        original_state = pm.state.get("EGLC")
        api_calls = []
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))
        self._patch(
            "get_quant_memory_tmax_probability",
            lambda **kwargs: {
                "total_similar_days": 18,
                "exceeding_strike_days": 1,
                "probability_pct": 5.56,
                "matching_date_range": "2023-05-06 -> 2025-05-21",
            },
        )
        pm.state["EGLC"] = {
            "day_max": 18.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "state": "ACCELERATING",
                "title": "импульс вверх",
                "trading_bias": "support_upper_tail",
                "confidence": 0.91,
                "remaining_gain": 2.0,
                "time_of_day_phase": "midday",
            },
            "last_source_qc_info": {
                "source_quality_grade": "A",
                "consensus_status": "confirmed",
                "quality_summary": "reactive models agree",
            },
        }

        try:
            pm.send_station_analysis_card("EGLC", chat_id="chat-1")
        finally:
            if original_state is None:
                pm.state.pop("EGLC", None)
            else:
                pm.state["EGLC"] = original_state

        text = api_calls[0][1]["text"]
        self.assertIn("• 🧠 <b>Quant Memory:</b> 5.56% (База: 18 похожих дней)", text)
        self.assertIn("• <b>Рекомендуемая ставка:</b> $0.00 (0.0 Юнита)", text)
        self.assertIn("• <b>Грейд:</b> Grade D", text)
        self.assertIn("Quant Memory 5.56% &lt; 15%", text)
        self.assertIn("• <b>Грейд качества:</b> 🟢 [ A ]", text)

    def test_lfpb_quant_memory_caps_low_probability_risk_size(self):
        original_state = pm.state.get("LFPB")
        api_calls = []
        calls = []
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))
        self._patch(
            "get_quant_memory_tmax_probability",
            lambda **kwargs: calls.append(kwargs) or {
                "station": "LFPB",
                "city": "Paris",
                "total_similar_days": 18,
                "exceeding_strike_days": 1,
                "probability_pct": 5.56,
            }
        )
        pm.state["LFPB"] = {
            "day_max": 18.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "state": "ACCELERATING",
                "title": "импульс вверх",
                "trading_bias": "support_upper_tail",
                "confidence": 0.91,
                "remaining_gain": 2.0,
                "time_of_day_phase": "midday",
            },
            "last_source_qc_info": {
                "source_quality_grade": "A",
                "consensus_status": "confirmed",
                "quality_summary": "reactive models agree",
            },
        }

        try:
            pm.send_station_analysis_card("LFPB", chat_id="chat-1")
        finally:
            if original_state is None:
                pm.state.pop("LFPB", None)
            else:
                pm.state["LFPB"] = original_state

        text = api_calls[0][1]["text"]
        self.assertEqual(calls[0]["station_id"], "LFPB")
        self.assertIn("• 🧠 <b>Quant Memory:</b> 5.56% (База: 18 похожих дней)", text)
        self.assertIn("• <b>Рекомендуемая ставка:</b> $0.00 (0.0 Юнита)", text)
        self.assertIn("• <b>Грейд:</b> Grade D", text)

    def test_ltfm_quant_memory_caps_low_probability_risk_size(self):
        original_state = pm.state.get("LTFM")
        api_calls = []
        calls = []
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))
        self._patch(
            "get_quant_memory_tmax_probability",
            lambda **kwargs: calls.append(kwargs) or {
                "station": "LTFM",
                "city": "Istanbul",
                "total_similar_days": 18,
                "exceeding_strike_days": 1,
                "probability_pct": 5.56,
            }
        )
        pm.state["LTFM"] = {
            "day_max": 18.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
            "last_day_state_info": {
                "state": "ACCELERATING",
                "title": "импульс вверх",
                "trading_bias": "support_upper_tail",
                "confidence": 0.91,
                "remaining_gain": 2.0,
                "time_of_day_phase": "midday",
            },
            "last_source_qc_info": {
                "source_quality_grade": "A",
                "consensus_status": "confirmed",
                "quality_summary": "reactive models agree",
            },
        }

        try:
            pm.send_station_analysis_card("LTFM", chat_id="chat-1")
        finally:
            if original_state is None:
                pm.state.pop("LTFM", None)
            else:
                pm.state["LTFM"] = original_state

        text = api_calls[0][1]["text"]
        self.assertEqual(calls[0]["station_id"], "LTFM")
        self.assertIn("• 🧠 <b>Quant Memory:</b> 5.56% (База: 18 похожих дней)", text)
        self.assertIn("• <b>Рекомендуемая ставка:</b> $0.00 (0.0 Юнита)", text)
        self.assertIn("• <b>Грейд:</b> Grade D", text)

    def test_lemd_eddm_quant_memory_caps_low_probability_risk_size(self):
        originals = {icao: pm.state.get(icao) for icao in ("LEMD", "EDDM")}
        api_calls = []
        calls = []
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))
        self._patch(
            "get_quant_memory_tmax_probability",
            lambda **kwargs: calls.append(kwargs) or {
                "station": kwargs["station_id"],
                "total_similar_days": 18,
                "exceeding_strike_days": 1,
                "probability_pct": 5.56,
            },
        )

        try:
            for icao in ("LEMD", "EDDM"):
                pm.state[icao] = {
                    "day_max": 18.0,
                    "last_observation_local_date": "2026-05-01",
                    "last_metar": {"temp_c": 18.0, "dewpoint_c": 12.0},
                    "last_day_state_info": {
                        "state": "ACCELERATING",
                        "title": "импульс вверх",
                        "trading_bias": "support_upper_tail",
                        "confidence": 0.91,
                        "remaining_gain": 2.0,
                        "time_of_day_phase": "midday",
                    },
                    "last_source_qc_info": {
                        "source_quality_grade": "A",
                        "consensus_status": "confirmed",
                        "quality_summary": "reactive models agree",
                    },
                }
                pm.send_station_analysis_card(icao, chat_id="chat-1")
        finally:
            for icao, original_state in originals.items():
                if original_state is None:
                    pm.state.pop(icao, None)
                else:
                    pm.state[icao] = original_state

        self.assertEqual({call["station_id"] for call in calls}, {"LEMD", "EDDM"})
        for _method, payload in api_calls:
            text = payload["text"]
            self.assertIn("• 🧠 <b>Quant Memory:</b> 5.56% (База: 18 похожих дней)", text)
            self.assertIn("• <b>Рекомендуемая ставка:</b> $0.00 (0.0 Юнита)", text)
            self.assertIn("• <b>Грейд:</b> Grade D", text)

    def test_quant_memory_covers_full_active_roster(self):
        self._patch(
            "get_quant_memory_tmax_probability",
            lambda **kwargs: {
                "total_similar_days": 18,
                "exceeding_strike_days": 1,
                "probability_pct": 5.56,
            },
        )

        for icao in pm.TELEGRAM_ACTIVE_ICAOS:
            self.assertIsNotNone(
                pm._quant_memory_context(icao, current_temp=18.0, target_strike=20.0),
                icao,
            )

    def test_backtest_snapshot_rows_cover_new_shadow_roster(self):
        for icao in ("KAUS", "KDAL", "LIMC"):
            with self.subTest(icao=icao):
                row = pm.build_backtest_snapshot_row(icao)
                self.assertEqual(row["icao"], icao)
                self.assertEqual(row["local_date"], pm.get_station_local_day(icao)[0])
                self.assertTrue(row["city"])
                self.assertIn("signals", row)
                self.assertIn("forecast", row)
                self.assertIn("observed", row)
                self.assertIn("market", row)

    def test_tier_one_quant_memory_zero_sample_is_visible_and_no_trade(self):
        original_state = pm.state.get("LTFM")
        api_calls = []
        self._patch("tg_api", lambda method, payload: api_calls.append((method, payload)))
        self._patch(
            "get_quant_memory_tmax_probability",
            lambda **kwargs: {
                "station": "LTFM",
                "city": "Istanbul",
                "total_similar_days": 0,
                "exceeding_strike_days": 0,
                "probability_pct": 0.0,
            },
        )
        pm.state["LTFM"] = {
            "day_max": 11.0,
            "last_observation_local_date": "2026-05-01",
            "last_metar": {"temp_c": 11.0, "dewpoint_c": 7.0},
            "last_day_state_info": {
                "state": "ACCELERATING",
                "title": "импульс вверх",
                "trading_bias": "support_upper_tail",
                "confidence": 0.91,
                "remaining_gain": 1.0,
                "time_of_day_phase": "midday",
            },
            "last_source_qc_info": {
                "source_quality_grade": "A",
                "consensus_status": "confirmed",
                "quality_summary": "reactive models agree",
            },
        }

        try:
            pm.send_station_analysis_card("LTFM", chat_id="chat-1")
        finally:
            if original_state is None:
                pm.state.pop("LTFM", None)
            else:
                pm.state["LTFM"] = original_state

        text = api_calls[0][1]["text"]
        self.assertIn("• 🧠 <b>Quant Memory:</b> 0.00% (База: 0 похожих дней)", text)
        self.assertIn("• <b>Рекомендуемая ставка:</b> $0.00 (0.0 Юнита)", text)
        self.assertIn("• <b>Грейд:</b> Grade D", text)


if __name__ == "__main__":
    unittest.main()
