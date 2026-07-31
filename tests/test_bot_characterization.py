import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import polymeteo_unified as pm
from bot_characterization_test_base import BotCharacterizationTestBase


class BotCharacterizationTests(BotCharacterizationTestBase, unittest.TestCase):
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

    def test_market_outcome_follows_live_celsius_ladder_not_legacy_thresholds(self):
        original_odds = pm.state["RJTT"].get("live_odds")
        original_updated_at = pm.state["RJTT"].get("odds_updated_at")
        try:
            pm.state["RJTT"]["live_odds"] = {
                "34°C": 0.25,
                "35°C": 0.50,
                "36°C or higher": 0.25,
            }
            pm.state["RJTT"]["odds_updated_at"] = datetime.now(timezone.utc)
            self.assertEqual(pm.get_outcome(35.1, "RJTT"), "35°C")
            self.assertEqual(pm.get_outcome(36.2, "RJTT"), "36°C or higher")
            self.assertNotIn("≥23°C", {pm.get_outcome(35.1, "RJTT"), pm.get_outcome(36.2, "RJTT")})
        finally:
            pm.state["RJTT"]["live_odds"] = original_odds
            pm.state["RJTT"]["odds_updated_at"] = original_updated_at

    def test_market_outcome_ignores_unstamped_saved_ladder(self):
        original_odds = pm.state["EGLC"].get("live_odds")
        original_updated_at = pm.state["EGLC"].get("odds_updated_at")
        try:
            pm.state["EGLC"]["live_odds"] = {"≥12°C": 0.99}
            pm.state["EGLC"]["odds_updated_at"] = None
            self.assertEqual(pm.get_outcome(16.0, "EGLC"), "16°C")
        finally:
            pm.state["EGLC"]["live_odds"] = original_odds
            pm.state["EGLC"]["odds_updated_at"] = original_updated_at

    def test_market_bucket_parser_accepts_plain_language_tails(self):
        upper = pm._parse_market_bucket_label("34°C or higher")
        lower = pm._parse_market_bucket_label("27°C or below")

        self.assertEqual(upper["operator"], "exceed")
        self.assertTrue(pm._market_bucket_contains_value(upper, 35.0))
        self.assertEqual(lower["operator"], "below")
        self.assertTrue(pm._market_bucket_contains_value(lower, 26.0))
        self.assertEqual(pm._format_market_label("36 or higher", "RJTT"), "36°C or higher")
        self.assertEqual(pm._format_market_label("27 or below", "RJTT"), "27°C or below")

    def test_san_francisco_market_is_explicitly_fahrenheit(self):
        self.assertEqual(pm._station_market_unit("KSFO"), "F")
        self.assertEqual(
            pm._format_market_outcome_from_c(20.0, "KSFO", live_odds={"68-69°F": 0.5}),
            "68-69°F",
        )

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
            "ZGGG",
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
            if any(label in button["text"] for label in ("Tel Aviv", "Istanbul", "Moscow", "Ankara", "London", "Shanghai", "Qingdao", "Shenzhen", "Guangzhou", "Chengdu", "Tokyo", "Seoul", "Busan", "Hong Kong", "Taipei", "NYC", "LA", "Seattle", "Austin", "Dallas", "Atlanta", "Houston", "Chicago", "Miami", "Milan", "Munich", "Paris", "Warsaw", "Amsterdam", "Madrid", "Helsinki", "Wellington", "Singapore", "Denver", "Mexico City", "Beijing", "Buenos Aires", "Kuala Lumpur", "Manila", "Jeddah", "Lucknow", "Wuhan", "San Francisco", "Chongqing", "Sao Paulo", "Cape Town", "Karachi", "Toronto"))
        ]
        self.assertEqual(len(city_buttons), 48)


if __name__ == "__main__":
    unittest.main()
