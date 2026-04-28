import unittest

import polymeteo_unified as pm


class BotCharacterizationTests(unittest.TestCase):
    def setUp(self):
        self.original_functions = {}
        self._patch("register_chat_id", lambda chat_id: None)
        self._patch("answer_callback", lambda callback_id, text="": None)
        self.original_sleep = pm.time.sleep
        pm.time.sleep = lambda *_args, **_kwargs: None

    def tearDown(self):
        for name, original in self.original_functions.items():
            setattr(pm, name, original)
        pm.time.sleep = self.original_sleep

    def _patch(self, name, replacement):
        self.original_functions.setdefault(name, getattr(pm, name))
        setattr(pm, name, replacement)

    def test_start_command_shows_menu_and_reply_keyboard(self):
        calls = []
        self._patch("send_menu", lambda chat_id=None: calls.append(("menu", chat_id)))
        self._patch("send_reply_keyboard", lambda chat_id=None: calls.append(("reply_keyboard", chat_id)))

        pm.handle_command("chat-1", "/start")

        self.assertEqual(calls, [("menu", "chat-1"), ("reply_keyboard", "chat-1")])

    def test_reply_button_routes_through_callback_map(self):
        calls = []
        self._patch("handle_callback", lambda callback_id, chat_id, data: calls.append((callback_id, chat_id, data)))

        pm.handle_command("chat-1", "📈 решения")

        self.assertEqual(calls, [("", "chat-1", "performance")])

    def test_active_city_command_routes_to_station_analysis_card(self):
        calls = []
        self._patch(
            "send_station_analysis_card",
            lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)),
        )

        pm.handle_command("chat-1", "/tlv")

        self.assertEqual(calls, [("LLBG", "chat-1", False)])

    def test_ankara_command_routes_to_station_analysis_card(self):
        calls = []
        self._patch(
            "send_station_analysis_card",
            lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)),
        )

        pm.handle_command("chat-1", "/ank")
        pm.handle_command("chat-1", "/ltac")

        self.assertEqual(calls, [("LTAC", "chat-1", False), ("LTAC", "chat-1", False)])

    def test_ankara_is_visible_but_city_alerts_remain_gated(self):
        sent_messages = []
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))

        self.assertTrue(pm.is_telegram_active_icao("LTAC"))
        self.assertFalse(pm.is_telegram_alert_icao("LTAC"))
        self.assertFalse(pm.send_city_tg("LTAC", "alert", "chat-1"))
        self.assertEqual(sent_messages, [])

    def test_london_is_visible_but_city_alerts_remain_gated(self):
        sent_messages = []
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))

        self.assertTrue(pm.is_telegram_active_icao("EGLC"))
        self.assertFalse(pm.is_telegram_alert_icao("EGLC"))
        self.assertFalse(pm.send_city_tg("EGLC", "alert", "chat-1"))
        self.assertEqual(sent_messages, [])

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

    def test_callback_menu_shows_menu_and_reply_keyboard(self):
        calls = []
        self._patch("send_menu", lambda chat_id=None: calls.append(("menu", chat_id)))
        self._patch("send_reply_keyboard", lambda chat_id=None: calls.append(("reply_keyboard", chat_id)))

        pm.handle_callback("cb-1", "chat-1", "menu")

        self.assertEqual(calls, [("menu", "chat-1"), ("reply_keyboard", "chat-1")])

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


if __name__ == "__main__":
    unittest.main()
