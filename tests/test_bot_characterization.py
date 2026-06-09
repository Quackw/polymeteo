import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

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

    def test_day_max_alert_dedupe_persists_semantic_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "day_max_alert_dedupe.json"
            contract = {
                "canonical_max_c": 27.0,
                "alert_status": "market_confirmed_max",
            }
            semantic_key = pm._day_max_alert_semantic_key(
                "LLBG",
                "2026-05-19",
                27.0,
                contract,
            )
            basic_key = "LLBG|2026-05-19|27.0"

            self.assertFalse(
                pm._day_max_alert_already_sent(
                    "LLBG",
                    "2026-05-19",
                    basic_key,
                    semantic_key,
                    path=path,
                )
            )

            self.assertTrue(
                pm._mark_day_max_alert_sent(
                    "LLBG",
                    "2026-05-19",
                    basic_key,
                    semantic_key,
                    path=path,
                    sent_at=123.0,
                )
            )
            self.assertTrue(
                pm._day_max_alert_already_sent(
                    "LLBG",
                    "2026-05-19",
                    basic_key,
                    semantic_key,
                    path=path,
                )
            )
            self.assertFalse(
                pm._day_max_alert_already_sent(
                    "LLBG",
                    "2026-05-20",
                    basic_key,
                    semantic_key,
                    path=path,
                )
            )

    def test_city_telegram_dedupe_suppresses_exact_auto_card_repeats(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "telegram_city_alert_dedupe.json"
            msg = "📈 <b>Tel Aviv | НОВЫЙ ДНЕВНОЙ MAX</b>\nT = 27.0°C"

            self.assertFalse(
                pm._should_suppress_city_tg_duplicate(
                    "LLBG",
                    msg,
                    now_ts=1000.0,
                    path=path,
                    ttl_sec=900,
                )
            )
            self.assertTrue(
                pm._should_suppress_city_tg_duplicate(
                    "LLBG",
                    msg,
                    now_ts=1001.0,
                    path=path,
                    ttl_sec=900,
                )
            )
            self.assertFalse(
                pm._should_suppress_city_tg_duplicate(
                    "LLBG",
                    msg,
                    now_ts=2001.0,
                    path=path,
                    ttl_sec=900,
                )
            )

    def test_watchdog_source_telegram_filters_noisy_transients(self):
        self.assertFalse(
            pm.should_send_watchdog_source_telegram(
                "taf_fetch",
                {"status": "failed", "health_state": "down", "age_seconds": 6},
            )
        )
        self.assertFalse(
            pm.should_send_watchdog_source_telegram(
                "forecast",
                {"status": "stale", "health_state": "degraded", "age_seconds": 3 * 3600},
            )
        )
        self.assertFalse(
            pm.should_send_watchdog_source_telegram(
                "forecast",
                {"status": "stale", "health_state": "degraded", "age_seconds": 5 * 3600},
            )
        )
        self.assertTrue(
            pm.should_send_watchdog_source_telegram(
                "metar_pipeline",
                {"status": "failed", "health_state": "down", "age_seconds": 30},
            )
        )

    def test_start_command_sends_signal_only_notice(self):
        calls = []
        self._patch("send_signal_only_notice", lambda chat_id=None: calls.append(("signal_only", chat_id)))
        self._patch("unified_signal_only_telegram_mode", lambda: True)

        pm.handle_command("chat-1", "/start")

        self.assertEqual(calls, [("signal_only", "chat-1")])

    def test_status_command_is_suppressed_to_signal_only_notice_when_mode_enabled(self):
        calls = []
        self._patch("send_signal_only_notice", lambda chat_id=None: calls.append(("signal_only", chat_id)))
        self._patch("unified_signal_only_telegram_mode", lambda: True)

        pm.handle_command("chat-1", "/status")

        self.assertEqual(calls, [("signal_only", "chat-1")])

    def test_reply_button_routes_through_callback_map(self):
        calls = []
        self._patch("handle_callback", lambda callback_id, chat_id, data: calls.append((callback_id, chat_id, data)))

        pm.handle_command("chat-1", "📈 решения")

        self.assertEqual(calls, [("", "chat-1", "performance")])

    def test_all_visible_city_reply_buttons_route_to_their_city_cards(self):
        calls = []
        self._patch("send_station_analysis_card", lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)))

        for icao in pm.iter_ui_icaos():
            pm.handle_command("chat-1", pm.public_station_label(icao))

        self.assertEqual(
            calls,
            [(icao, "chat-1", False) for icao in pm.iter_ui_icaos()],
        )

    def test_seoul_alias_commands_route_to_station_analysis_card(self):
        calls = []
        self._patch("send_station_analysis_card", lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)))

        pm.handle_command("chat-1", "/seo")
        pm.handle_command("chat-1", "/seoul")
        pm.handle_command("chat-1", "/rksi")

        self.assertEqual(calls, [("RKSI", "chat-1", False), ("RKSI", "chat-1", False), ("RKSI", "chat-1", False)])

    def test_wellington_alias_commands_route_to_station_analysis_card(self):
        calls = []
        self._patch("send_station_analysis_card", lambda icao, chat_id=None, detailed=False: calls.append((icao, chat_id, detailed)))

        pm.handle_command("chat-1", "/wel")
        pm.handle_command("chat-1", "/wellington")
        pm.handle_command("chat-1", "/nzwn")

        self.assertEqual(calls, [("NZWN", "chat-1", False), ("NZWN", "chat-1", False), ("NZWN", "chat-1", False)])

    def test_physics_taf_brief_flags_cloud_humidity_and_boundary(self):
        brief = pm.build_physics_taf_brief(
            "LLBG",
            temp=28.8,
            day_max=29.0,
            forecast_max=29.4,
            spread=3.2,
            metar={"wind_dir": 270, "wind_kt": 12, "sky": ["BKN030"], "phenomena": []},
            taf={"wind_groups": ["BASE: западный, 12 kt"], "phenomena": ["TEMPO: дождь"]},
            fh={"cloud_cover": 72, "cloud_low": 20, "precip": 0},
            fd={"precip_prob": 65, "precip_sum": 1.2},
        )

        text = "\n".join(brief)

        self.assertIn("ΔT T-Td: 3.2°C", text)
        self.assertIn("latent heat trap", text)
        self.assertIn("прострел", text)
        self.assertIn("Граница .5", text)
        self.assertIn("ВЕРДИКТ: верх хрупкий", text)

    def test_analysis_reply_button_opens_full_summary(self):
        calls = []
        self._patch("handle_callback", lambda callback_id, chat_id, data: calls.append((callback_id, chat_id, data)))

        pm.handle_command("chat-1", "📊 Анализ")

        self.assertEqual(calls, [("", "chat-1", "all")])

    def test_analysis_command_opens_full_summary(self):
        sent = []
        self._patch("build_full_summary", lambda: "FULL ANALYSIS")
        self._patch("send_tg", lambda msg, chat_id=None: sent.append((msg, chat_id)))

        pm.handle_command("chat-1", "/analysis")
        pm.handle_command("chat-1", "/анализ")

        self.assertEqual(sent, [("FULL ANALYSIS", "chat-1"), ("FULL ANALYSIS", "chat-1")])

    def test_analysis_report_is_compact_operator_focus(self):
        original_ui_visible_icaos = pm.UI_VISIBLE_ICAOS
        original_eglc = copy.deepcopy(pm.state["EGLC"])
        original_efhk = copy.deepcopy(pm.state["EFHK"])
        self._patch("build_trading_window_compact_line", lambda now_utc=None: "⏱ окна тест")
        self._patch(
            "_trading_window_city_snapshot",
            lambda icao, now_utc=None: {
                "status": "active" if icao == "EGLC" else "closed",
                "status_label": "🟢 актив" if icao == "EGLC" else "🔴 поздно",
                "active_user": None,
                "close_user": None,
            },
        )
        try:
            pm.UI_VISIBLE_ICAOS = ("EGLC", "EFHK")
            pm.state["EGLC"].update({
                "last_metar": {
                    "temp_c": 16,
                    "wind_dir": "240",
                    "wind_kt": 8,
                    "wind_gust": None,
                    "phenomena": [],
                    "sky": ["BKN030"],
                    "cavok": False,
                },
                "wu_temp": None,
                "day_max": 17.0,
                "forecast_decision": {"final_max": 18.2},
                "last_source_qc_info": {
                    "source_quality_grade": "B",
                    "quality_summary": "источники рабочие",
                },
                "last_day_state_info": {
                    "trading_bias": "support_upper_tail",
                    "remaining_gain": 1.1,
                    "closeout_mode": False,
                },
            })
            pm.state["EFHK"].update({
                "last_metar": {"temp_c": 10},
                "day_max": 11.0,
                "forecast_decision": {"final_max": 11.0},
                "last_source_qc_info": {"source_quality_grade": "C"},
                "last_day_state_info": {"trading_bias": "avoid_upper_tail", "closeout_mode": True},
            })

            msg = pm.build_full_summary()
        finally:
            pm.UI_VISIBLE_ICAOS = original_ui_visible_icaos
            pm.state["EGLC"] = original_eglc
            pm.state["EFHK"] = original_efhk

        self.assertIn("АНАЛИЗ СЕЙЧАС", msg)
        self.assertIn("Куда смотреть", msg)
        self.assertIn("London", msg)
        self.assertIn("T 16.0°", msg)
        self.assertIn("src B", msg)
        self.assertIn("Осторожно по источникам", msg)
        self.assertIn("Helsinki", msg)
        self.assertNotIn("Прогноз MAX:", msg)

    def test_stats_report_is_compact_quality_dashboard(self):
        original_logs = {
            icao: [dict(item) for item in pm.state[icao].get("stats_log", [])]
            for icao in pm.STATIONS
        }
        try:
            for icao in pm.STATIONS:
                pm.state[icao]["stats_log"] = []
            pm.state["EFHK"]["stats_log"] = [
                {"date": "2026-05-01", "error": 1.0},
                {"date": "2026-05-02", "error": 1.2},
                {"date": "2026-05-03", "error": 0.8},
            ]
            pm.state["EGLC"]["stats_log"] = [
                {"date": "2026-05-01", "error": 0.1},
                {"date": "2026-05-02", "error": 0.0},
                {"date": "2026-05-03", "error": -0.1},
            ]

            msg = pm.build_stats_report()
        finally:
            for icao, logs in original_logs.items():
                pm.state[icao]["stats_log"] = logs

        self.assertIn("СТАТИСТИКА МОДЕЛИ", msg)
        self.assertIn("Требуют внимания", msg)
        self.assertIn("Helsinki", msg)
        self.assertIn("Стабильно сейчас", msg)
        self.assertIn("Решения", msg)
        self.assertNotIn("Средняя абс ошибка", msg)
        self.assertNotIn("Последний день:", msg)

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

    def test_seoul_is_shadow_visible_but_alerts_remain_gated(self):
        sent_messages = []
        self._patch("send_tg", lambda msg, chat_id=None: sent_messages.append((msg, chat_id)))

        self.assertTrue(pm.is_telegram_active_icao("RKSI"))
        self.assertFalse(pm.is_telegram_alert_icao("RKSI"))
        self.assertFalse(pm.send_city_tg("RKSI", "alert", "chat-1"))
        self.assertEqual(pm.STATIONS["RKSI"]["polymarket_city"], "seoul")
        self.assertTrue(pm.STATIONS["RKSI"].get("shadow_mode"))
        self.assertEqual(sent_messages, [])

    def test_wellington_is_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["NZWN"]

        self.assertFalse(pm.is_telegram_alert_icao("NZWN"))
        self.assertEqual(cfg["polymarket_city"], "wellington")
        self.assertEqual(cfg["timezone"], "Pacific/Auckland")
        self.assertEqual(cfg["cmd"], "wel")
        self.assertAlmostEqual(cfg["lat"], -41.3272)
        self.assertAlmostEqual(cfg["lon"], 174.8053)
        self.assertEqual(cfg["nearby_radius_deg"], 2.0)
        self.assertTrue(cfg.get("shadow_mode"))

    def test_busan_is_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["RKPK"]

        self.assertTrue(pm.is_telegram_active_icao("RKPK"))
        self.assertFalse(pm.is_telegram_alert_icao("RKPK"))
        self.assertEqual(cfg["polymarket_city"], "busan")
        self.assertEqual(cfg["timezone"], "Asia/Seoul")
        self.assertEqual(cfg["cmd"], "bus")
        self.assertAlmostEqual(cfg["lat"], 35.1795)
        self.assertAlmostEqual(cfg["lon"], 128.9382)
        self.assertEqual(cfg["nearby_radius_deg"], 1.0)
        self.assertTrue(cfg.get("shadow_mode"))

    def test_hong_kong_is_hko_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["HKO"]

        self.assertTrue(pm.is_telegram_active_icao("HKO"))
        self.assertFalse(pm.is_telegram_alert_icao("HKO"))
        self.assertEqual(cfg["polymarket_city"], "hong-kong")
        self.assertEqual(cfg["timezone"], "Asia/Hong_Kong")
        self.assertEqual(cfg["cmd"], "hko")
        self.assertEqual(cfg["support_hourly_icao"], "VHHH")
        self.assertEqual(cfg["settlement_daily_id"], "HKO")
        self.assertTrue(cfg.get("shadow_mode"))

    def test_nyc_is_klga_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["KLGA"]

        self.assertTrue(pm.is_telegram_active_icao("KLGA"))
        self.assertFalse(pm.is_telegram_alert_icao("KLGA"))
        self.assertEqual(cfg["polymarket_city"], "nyc")
        self.assertEqual(cfg["timezone"], "America/New_York")
        self.assertEqual(cfg["cmd"], "nyc")
        self.assertEqual(cfg["wu_location"], "KLGA:9:US")
        self.assertIn("KLGA", cfg["source_url"])
        self.assertTrue(cfg.get("shadow_mode"))

    def test_los_angeles_is_klax_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["KLAX"]

        self.assertTrue(pm.is_telegram_active_icao("KLAX"))
        self.assertFalse(pm.is_telegram_alert_icao("KLAX"))
        self.assertEqual(cfg["polymarket_city"], "los-angeles")
        self.assertEqual(cfg["timezone"], "America/Los_Angeles")
        self.assertEqual(cfg["cmd"], "la")
        self.assertEqual(cfg["wu_location"], "KLAX:9:US")
        self.assertIn("KLAX", cfg["source_url"])
        self.assertTrue(cfg.get("shadow_mode"))

    def test_seattle_is_ksea_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["KSEA"]

        self.assertTrue(pm.is_telegram_active_icao("KSEA"))
        self.assertFalse(pm.is_telegram_alert_icao("KSEA"))
        self.assertEqual(cfg["polymarket_city"], "seattle")
        self.assertEqual(cfg["timezone"], "America/Los_Angeles")
        self.assertEqual(cfg["cmd"], "sea")
        self.assertEqual(cfg["wu_location"], "KSEA:9:US")
        self.assertIn("KSEA", cfg["source_url"])
        self.assertTrue(cfg.get("shadow_mode"))

    def test_atlanta_is_katl_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["KATL"]

        self.assertTrue(pm.is_telegram_active_icao("KATL"))
        self.assertFalse(pm.is_telegram_alert_icao("KATL"))
        self.assertEqual(cfg["polymarket_city"], "atlanta")
        self.assertEqual(cfg["timezone"], "America/New_York")
        self.assertEqual(cfg["cmd"], "atl")
        self.assertEqual(cfg["wu_location"], "KATL:9:US")
        self.assertIn("KATL", cfg["source_url"])
        self.assertTrue(cfg.get("shadow_mode"))

    def test_new_us_range_bucket_cities_are_shadow_only(self):
        cases = {
            "KHOU": ("houston", "America/Chicago", "hou", "KHOU:9:US"),
            "KORD": ("chicago", "America/Chicago", "chi", "KORD:9:US"),
            "KMIA": ("miami", "America/New_York", "mia", "KMIA:9:US"),
        }
        for icao, (slug, timezone, command, wu_location) in cases.items():
            with self.subTest(icao=icao):
                cfg = pm.STATIONS[icao]
                self.assertTrue(pm.is_telegram_active_icao(icao))
                self.assertFalse(pm.is_telegram_alert_icao(icao))
                self.assertEqual(cfg["polymarket_city"], slug)
                self.assertEqual(cfg["timezone"], timezone)
                self.assertEqual(cfg["cmd"], command)
                self.assertEqual(cfg["wu_location"], wu_location)
                self.assertEqual(cfg["market_temperature_unit"], "F")
                self.assertIn(icao, cfg["source_url"])
                self.assertTrue(cfg.get("shadow_mode"))

    def test_shenzhen_is_zgsz_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["ZGSZ"]

        self.assertTrue(pm.is_telegram_active_icao("ZGSZ"))
        self.assertFalse(pm.is_telegram_alert_icao("ZGSZ"))
        self.assertEqual(cfg["polymarket_city"], "shenzhen")
        self.assertEqual(cfg["timezone"], "Asia/Shanghai")
        self.assertEqual(cfg["cmd"], "szx")
        self.assertEqual(cfg["wu_location"], "ZGSZ:9:CN")
        self.assertIn("ZGSZ", cfg["source_url"])
        self.assertTrue(cfg.get("shadow_mode"))

    def test_taipei_is_rcss_shadow_station_but_alerts_remain_gated(self):
        cfg = pm.STATIONS["RCSS"]

        self.assertTrue(pm.is_telegram_active_icao("RCSS"))
        self.assertFalse(pm.is_telegram_alert_icao("RCSS"))
        self.assertEqual(cfg["polymarket_city"], "taipei")
        self.assertEqual(cfg["timezone"], "Asia/Taipei")
        self.assertEqual(cfg["cmd"], "tpe")
        self.assertEqual(cfg["wu_location"], "RCSS:9:TW")
        self.assertIn("RCSS", cfg["source_url"])
        self.assertTrue(cfg.get("shadow_mode"))

    def test_station_timezone_mapping_covers_active_and_asian_expansion(self):
        for icao in pm.iter_ui_icaos():
            self.assertIn(icao, pm.ICAO_TIMEZONES)
            self.assertEqual(pm.STATIONS[icao]["timezone"], pm.ICAO_TIMEZONES[icao])

        self.assertEqual(pm.ICAO_TIMEZONES["RJTT"], "Asia/Tokyo")
        self.assertEqual(pm.ICAO_TIMEZONES["RKSI"], "Asia/Seoul")
        self.assertEqual(pm.ICAO_TIMEZONES["RKPK"], "Asia/Seoul")
        self.assertEqual(pm.ICAO_TIMEZONES["HKO"], "Asia/Hong_Kong")
        self.assertEqual(pm.ICAO_TIMEZONES["KLGA"], "America/New_York")
        self.assertEqual(pm.ICAO_TIMEZONES["KLAX"], "America/Los_Angeles")
        self.assertEqual(pm.ICAO_TIMEZONES["KSEA"], "America/Los_Angeles")
        self.assertEqual(pm.ICAO_TIMEZONES["KAUS"], "America/Chicago")
        self.assertEqual(pm.ICAO_TIMEZONES["KDAL"], "America/Chicago")
        self.assertEqual(pm.ICAO_TIMEZONES["KATL"], "America/New_York")
        self.assertEqual(pm.ICAO_TIMEZONES["KHOU"], "America/Chicago")
        self.assertEqual(pm.ICAO_TIMEZONES["KORD"], "America/Chicago")
        self.assertEqual(pm.ICAO_TIMEZONES["KMIA"], "America/New_York")
        self.assertEqual(pm.ICAO_TIMEZONES["LIMC"], "Europe/Rome")
        self.assertEqual(pm.ICAO_TIMEZONES["ZGSZ"], "Asia/Shanghai")
        self.assertEqual(pm.ICAO_TIMEZONES["ZUUU"], "Asia/Shanghai")
        self.assertEqual(pm.ICAO_TIMEZONES["RCSS"], "Asia/Taipei")

    def test_us_market_buckets_render_as_fahrenheit_not_celsius(self):
        live_odds = {"≤39": 0.001, "56-57°F": 0.0155, "≥58": 0.9745}

        self.assertEqual(pm._station_market_unit("KSEA"), "F")
        self.assertEqual(
            pm._format_market_outcome_from_c(13.3, "KSEA", live_odds=live_odds),
            "56-57°F",
        )
        leader = pm._market_leader_bucket_context(
            live_odds,
            reference_value=pm._station_market_value_from_c("KSEA", 13.3),
            icao="KSEA",
        )
        note = pm._market_leader_compact_note({
            "market_reference": {"market_reference_bucket": 13},
            "market_leader": leader,
        })

        self.assertIn("≥58°F", note)
        self.assertIn("WU 56°F", note)
        self.assertNotIn("≥58°C", note)
        risk_line = pm.rounding_risk_str(13.3, pm.STATIONS["KSEA"]["alert_thresholds"], "KSEA")
        self.assertIn("°F", risk_line)
        self.assertNotIn("°C", risk_line)
        key, price = pm._market_odds_price_for_outcome(live_odds, "≥58°F", "KSEA")
        self.assertEqual((key, price), ("≥58", 0.9745))

    def test_telegram_active_roster_keeps_all_shadow_city_buttons(self):
        expected = (
            "LLBG",
            "LTFM",
            "UUWW",
            "LTAC",
            "EGLC",
            "ZSPD",
            "ZSQD",
            "ZGSZ",
            "ZUUU",
            "RJTT",
            "RKSI",
            "RKPK",
            "HKO",
            "RCSS",
            "KLGA",
            "KLAX",
            "KSEA",
            "KAUS",
            "KDAL",
            "KATL",
            "KHOU",
            "KORD",
            "KMIA",
            "LIMC",
            "EDDM",
            "LFPB",
            "EPWA",
            "EHAM",
            "LEMD",
            "EFHK",
            "NZWN",
            "WSSS",
            "KBKF",
            "MMMX",
            "ZBAA",
            "SAEZ",
            "WMKK",
            "RPLL",
            "OEJN",
            "VILK",
            "ZHHH",
            "KSFO",
            "ZUCK",
            "SBGR",
            "FACT",
            "OPKC",
            "CYYZ",
        )

        self.assertEqual(pm.TELEGRAM_ACTIVE_ICAOS, expected)
        self.assertEqual(tuple(pm.iter_ui_icaos()), expected)
        self.assertEqual(len(pm.build_inline_city_rows()), 24)
        city_buttons = [
            button
            for row in pm.build_reply_keyboard_rows()
            for button in row
            if any(label in button["text"] for label in ("Tel Aviv", "Istanbul", "Moscow", "Ankara", "London", "Shanghai", "Qingdao", "Shenzhen", "Chengdu", "Tokyo", "Seoul", "Busan", "Hong Kong", "Taipei", "NYC", "LA", "Seattle", "Austin", "Dallas", "Atlanta", "Houston", "Chicago", "Miami", "Milan", "Munich", "Paris", "Warsaw", "Amsterdam", "Madrid", "Helsinki", "Wellington", "Singapore", "Denver", "Mexico City", "Beijing", "Buenos Aires", "Kuala Lumpur", "Manila", "Jeddah", "Lucknow", "Wuhan", "San Francisco", "Chongqing", "Sao Paulo", "Cape Town", "Karachi", "Toronto"))
        ]
        self.assertEqual(len(city_buttons), 47)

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
                now_utc=datetime(2026, 5, 1, 21, 30, tzinfo=timezone.utc),
            )
            self.assertTrue(changed)
            self.assertEqual(pm.state["LLBG"]["day_state_date"], "2026-05-02")
            self.assertIsNone(pm.state["LLBG"]["day_max"])
            self.assertEqual(pm.state["EGLC"]["day_state_date"], "2026-05-01")
            self.assertEqual(pm.state["EGLC"]["day_max"], 99.0)
            self.assertEqual(pm.station_local_dt("EGLC", datetime(2026, 5, 1, 21, 30, tzinfo=timezone.utc)).date().isoformat(), "2026-05-01")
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
