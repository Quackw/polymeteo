import unittest
from copy import deepcopy
import re

from card_renderers import (
    render_station_full_payload_card,
    render_station_payload_card,
    render_station_short_payload_card,
)
from city_reply_payload import build_city_reply_payload
from telegram_weather_card import (
    build_telegram_weather_card,
    get_example_weather_card_snapshots,
    get_telegram_weather_card_schema_json,
    render_telegram_weather_card,
)
from forecast.project_weather_scene_narrative import build_weather_scene_narrative


class TelegramWeatherCardTests(unittest.TestCase):
    def _sentence_count(self, text: str) -> int:
        return len([chunk for chunk in re.split(r"(?<=[.!?])\s+", str(text or "").strip()) if chunk.strip()])

    def test_schema_still_exposes_core_objects(self):
        schema = get_telegram_weather_card_schema_json()

        self.assertEqual(schema["title"], "TelegramWeatherCard")
        self.assertIn("fields", schema["required"])
        self.assertIn("historical_hint", schema["required"])
        self.assertIn("range_hint", schema["required"])
        self.assertIn("model_signal", schema["required"])
        self.assertIn("narrative", schema["required"])
        self.assertIn("scene_marker", schema["required"])
        self.assertIn("airport_sensor", schema["required"])
        self.assertIn("conclusion", schema["required"])

    def test_standard_render_is_short_and_core_only(self):
        snapshot = get_example_weather_card_snapshots()[0]
        card = build_telegram_weather_card(snapshot, mode="standard")

        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertIn("🕐 Твоё:", text)
        self.assertIn("☀️ 🌅 рассвет", text)
        self.assertIn("🎬 <b>СЦЕНА СЕГОДНЯ:</b>", text)
        self.assertIn("Сейчас:", text)
        self.assertIn("<b>Главное:</b>", text)
        self.assertIn("🌡️ Простыми словами:", text)
        self.assertIn("<b>Что должно измениться:</b>", text)
        self.assertIn("<b>Основа</b>", text)
        self.assertIn("<b>Сцена:</b>", text)
        self.assertIn("<b>Движение:</b>", text)
        self.assertIn("<b>Силы дня:</b>", text)
        self.assertIn("<b>Траектория:</b>", text)
        self.assertIn("<b>Смысл для max:</b>", text)
        self.assertIn("<b>Температура:</b>", text)
        self.assertIn("<b>Ветер:</b>", text)
        self.assertIn("<b>Облака:</b>", text)
        self.assertIn("<b>Влажность:</b>", text)
        self.assertIn("<b>Точка росы / дефицит:</b>", text)
        self.assertIn("<b>Осадки:</b>", text)
        self.assertIn("<b>Солнце:</b>", text)
        self.assertIn("<b>Максимум дня:</b>", text)
        self.assertIn("<b>Почему:</b>", text)
        if card["historical_hint_visible"]:
            self.assertIn("<b>Исторический хвост:</b>", text)
        else:
            self.assertNotIn("<b>Исторический хвост:</b>", text)
        self.assertIn("<b>Вывод</b>", text)
        self.assertIn("<b>Аэропорт:</b>", text)
        self.assertNotIn("<b>Диапазон:</b>", text)
        self.assertNotIn("<b>Модели:</b>", text)
        self.assertNotIn("<b>Что дальше</b>", text)
        self.assertNotIn("<b>Что помогает прогреву</b>", text)
        self.assertNotIn("<b>Что мешает прогреву</b>", text)
        self.assertNotIn("<b>Главный ограничитель</b>", text)
        self.assertNotIn("<b>Рыночный ориентир</b>", text)

    def test_card_keeps_canonical_scenario_layer(self):
        snapshot = get_example_weather_card_snapshots()[0]

        card = build_telegram_weather_card(snapshot, mode="standard")
        scenario = card["scenario"]

        self.assertIn("day_regime", scenario)
        self.assertIn("near_cap_flag", scenario)
        self.assertIn("post_peak_flag", scenario)
        self.assertIn("confidence_band", scenario)
        self.assertIn("sensor_reliability", scenario)
        self.assertEqual(card["synopsis"], scenario["current_state"])
        self.assertTrue(card["scene_marker"])
        self.assertIn("scene", card["narrative"])
        self.assertIn("motion", card["narrative"])
        self.assertIn("driver", card["narrative"])
        self.assertIn("tension", card["narrative"])
        self.assertIn("trajectory", card["narrative"])
        self.assertIn("meaning", card["narrative"])

    def test_narrative_scene_precedes_metric_foundation(self):
        snapshot = get_example_weather_card_snapshots()[0]
        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertLess(text.index("<b>Главное:</b>"), text.index("<b>Сцена:</b>"))
        self.assertLess(text.index("🌡️ Простыми словами:"), text.index("<b>Сцена:</b>"))
        self.assertLess(text.index("<b>Сцена:</b>"), text.index("<b>Основа</b>"))
        self.assertLess(text.index("<b>Смысл для max:</b>"), text.index("<b>Основа</b>"))

    def test_narrative_handles_source_mismatch_without_final_language(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["icao"] = "EGLC"
        snapshot["day_max_c"] = 21.0
        snapshot["market_reference_max_c"] = 20.0
        snapshot["resolution_mode"] = "wu_daily_history_finalized"
        snapshot["temperature_decision_ladder"] = "blocked_by_source_mismatch"
        snapshot["temperature_alert_status"] = "pending_settlement_confirmation"
        snapshot["temperature_truth_contract_status"] = "blocked_by_source_mismatch"
        snapshot["temperature_source_divergence_status"] = "proxy_above_settlement"

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertIn("settlement-aware максимум не подтверждает", card["narrative"]["scene"])
        self.assertIn("proxy 21.0°C остаётся кандидатом", card["narrative"]["meaning"])
        self.assertNotIn("уже подтверждён как рыночная опора", card["narrative"]["meaning"])

    def test_short_render_stays_compact(self):
        snapshot = get_example_weather_card_snapshots()[1]

        text = render_telegram_weather_card(snapshot, mode="short")

        self.assertLess(len(text), 350)
        self.assertIn("<b>Вывод:</b>", text)
        self.assertEqual(len(text.splitlines()), 3)

    def test_full_render_adds_confidence_but_stays_clean(self):
        snapshot = get_example_weather_card_snapshots()[3]

        card = build_telegram_weather_card(snapshot, mode="full")
        labels = {field["label"] for field in card["fields"]}
        text = render_telegram_weather_card(snapshot, mode="full")

        self.assertIn("Температура", labels)
        self.assertIn("Ветер", labels)
        self.assertIn("Облака", labels)
        self.assertIn("Максимум дня", labels)
        self.assertIn("Уверенность", labels)
        self.assertIn("<b>Уверенность:</b>", text)
        self.assertIn("<b>Почему:</b>", text)
        if card["historical_hint_visible"]:
            self.assertIn("<b>Исторический хвост:</b>", text)
        else:
            self.assertNotIn("<b>Исторический хвост:</b>", text)
        self.assertNotIn("<b>Диапазон:</b>", text)
        self.assertNotIn("<b>Модели:</b>", text)
        self.assertNotIn("<b>Что помогает прогреву</b>", text)

    def test_near_cap_day_has_one_simple_growth_message(self):
        snapshot = get_example_weather_card_snapshots()[3]

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertTrue(card["scenario"]["near_cap_flag"])
        self.assertEqual(card["conclusion"], "Температура может слегка добрать, но сильного роста не видно.")
        self.assertNotIn("Температура будет расти", card["conclusion"])
        self.assertIn("запас вверх уже небольшой", render_telegram_weather_card(snapshot, mode="standard"))

    def test_llbg_stalling_day_does_not_sell_distant_model_ceiling(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["icao"] = "LLBG"
        snapshot["city_name"] = "Tel Aviv"
        snapshot["temperature_c"] = 23.0
        snapshot["day_max_c"] = 23.0
        snapshot["market_reference_max_c"] = 23.0
        snapshot["forecast_max_c"] = 26.2
        snapshot["next_level_target_c"] = 24.0
        snapshot["temperature_phase"] = "near_peak"
        snapshot["time_of_day_phase"] = "midday"
        snapshot["hours_to_peak"] = 0.6
        snapshot["base_upside_c"] = 0.3
        snapshot["temperature_trend_1h_c_per_h"] = 0.1
        snapshot["confidence"] = 72
        snapshot["airport_quality_score"] = 0.7
        snapshot["airport_consensus_status"] = "local_hotspot"
        snapshot["source_conflict_flags"] = [
            "consensus_local_hotspot",
            "pws_metar_divergence",
            "nowcast_conflict",
        ]
        snapshot["temperature_alert_status"] = "market_confirmed_max"
        snapshot["temperature_decision_ladder"] = "market_confirmed"
        snapshot["temperature_truth_contract_status"] = "market_confirmed"
        snapshot["temperature_truth_status"] = "direct_observation"

        card = build_telegram_weather_card(snapshot, mode="standard")
        text = render_telegram_weather_card(snapshot, mode="standard")
        max_field = next(field for field in card["fields"] if field["label"] == "Максимум дня")

        self.assertNotIn("➜ 26.2°C", max_field["value"])
        self.assertNotIn("23.0°C ➜ 26.2°C", text)
        self.assertIn("🌡️ Простыми словами:", text)
        self.assertIn("Ожидание по текущему ходу: около 23°C", text)
        self.assertIn("для 24.0°C нужно новое тёплое наблюдение", text)
        self.assertIn("25–26°C — верхний риск, не основной сценарий", text)
        self.assertIn("день стоит тяжело", card["user_takeaway"])
        self.assertIn("верх остаётся риском, а не базой", card["growth_condition"])
        self.assertIn("модельный верх 26.2°C пока не подтверждён текущим ходом дня", max_field["meaning"])
        self.assertIn("верхние уровни пока не подтверждены текущим ходом дня", card["narrative"]["meaning"])
        self.assertEqual(card["conclusion"], "Температура будет стоять на месте.")

    def test_plain_temperature_outlook_is_present_for_network_city_cards(self):
        examples = get_example_weather_card_snapshots()
        city_samples = [
            ("LLBG", "Tel Aviv", examples[0]),
            ("LTFM", "Istanbul", examples[4]),
            ("UUWW", "Moscow", examples[1]),
            ("LTAC", "Ankara", examples[0]),
            ("EGLC", "London", examples[4]),
            ("LFPG", "Paris", examples[2]),
        ]

        for icao, city_name, base in city_samples:
            with self.subTest(city=icao):
                snapshot = deepcopy(base)
                snapshot["icao"] = icao
                snapshot["city_name"] = city_name

                card = build_telegram_weather_card(snapshot, mode="standard")
                text = render_telegram_weather_card(snapshot, mode="standard")

                self.assertIn("temperature_plain", card)
                self.assertIn("🌡️ Простыми словами:", card["temperature_plain"])
                self.assertIn("Ожидание по текущему ходу:", card["temperature_plain"])
                self.assertTrue(card["user_takeaway"])
                self.assertTrue(card["growth_condition"])
                self.assertIn(card["temperature_plain"], text)

    def test_header_shows_observation_time_when_available(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["observation_time_utc"] = "10:20Z"
        snapshot["observation_age_min"] = 14
        snapshot["utc_offset"] = 3

        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertIn("🛰️ Наблюдение: 13:20 местное (METAR 10:20Z, 14м назад)", text)

    def test_low_confidence_day_uses_soft_conclusion(self):
        snapshot = get_example_weather_card_snapshots()[2]

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertEqual(card["scenario"]["confidence_band"], "low")
        self.assertEqual(card["conclusion"], "Температура будет стоять на месте.")
        self.assertIn("вывод лучше держать осторожным", card["reasoning"].lower())
        self.assertNotIn("Температура ещё может расти", card["conclusion"])

    def test_market_reference_is_folded_into_max_line(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["icao"] = "EGLC"
        snapshot["day_max_c"] = 15.0
        snapshot["market_reference_max_c"] = 16.0
        snapshot["market_reference_bucket"] = 16
        snapshot["market_reference_source"] = "wu_daily_history_summary"
        snapshot["market_reference_status"] = "wu_source_open_day"
        snapshot["market_reference_finalized"] = False
        snapshot["resolution_mode"] = "wu_daily_history_finalized"
        snapshot["temperature_decision_ladder"] = "confirmed"
        snapshot["temperature_alert_status"] = "pending_settlement_confirmation"
        snapshot["temperature_truth_watchlist"] = True
        snapshot["temperature_source_divergence_status"] = "settlement_above_proxy"
        snapshot["temperature_truth_max_c"] = 16.0

        card = build_telegram_weather_card(snapshot, mode="standard")
        text = render_telegram_weather_card(snapshot, mode="standard")
        max_field = next(field for field in card["fields"] if field["label"] == "Максимум дня")

        self.assertIsNotNone(card["market_reference"])
        self.assertIn("📍 15.0°C | 🧭 16.0°C", max_field["value"])
        self.assertIn("день ещё не закрыт", max_field["meaning"])
        self.assertIn("<b>Рыночный ориентир:</b>", text)
        self.assertIn("<b>Почему:</b>", text)

    def test_source_mismatch_blocks_final_language(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["icao"] = "EGLC"
        snapshot["day_max_c"] = 17.0
        snapshot["market_reference_max_c"] = 16.0
        snapshot["market_reference_bucket"] = 16
        snapshot["market_reference_source"] = "wu_daily_history_summary"
        snapshot["market_reference_status"] = "wu_source_open_day"
        snapshot["market_reference_finalized"] = False
        snapshot["resolution_mode"] = "wu_daily_history_finalized"
        snapshot["temperature_decision_ladder"] = "blocked_by_source_mismatch"
        snapshot["temperature_alert_status"] = "pending_settlement_confirmation"
        snapshot["temperature_truth_status"] = "source_divergence"
        snapshot["temperature_truth_contract_status"] = "blocked_by_source_mismatch"
        snapshot["temperature_truth_watchlist"] = True
        snapshot["temperature_source_divergence_status"] = "proxy_above_settlement"
        snapshot["temperature_truth_max_c"] = 16.0

        card = build_telegram_weather_card(snapshot, mode="standard")
        max_field = next(field for field in card["fields"] if field["label"] == "Максимум дня")

        self.assertIn("⛔", max_field["meaning"])
        self.assertEqual(card["conclusion"], "Температура будет стоять на месте.")

    def test_early_clear_day_does_not_fake_near_cap(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[1])
        snapshot["city_name"] = "Helsinki"
        snapshot["icao"] = "EFHK"
        snapshot["local_time"] = "07:31"
        snapshot["user_time"] = "07:31"
        snapshot["sunrise"] = "05:37"
        snapshot["solar_peak"] = "13:17"
        snapshot["sunset"] = "20:57"
        snapshot["temperature_c"] = 1.0
        snapshot["day_max_c"] = 8.0
        snapshot["forecast_max_c"] = 8.4
        snapshot["sun_status"] = "blocked"
        snapshot["sun_efficiency"] = 0.34
        snapshot["sun_shortwave_wm2"] = 130
        snapshot["cloud_cover_pct"] = 5
        snapshot["cloud_low_pct"] = 0
        snapshot["cloud_mid_pct"] = 0
        snapshot["cloud_high_pct"] = 27
        snapshot["sky_codes"] = ["FEW250"]
        snapshot["temperature_phase"] = "morning_build"
        snapshot["hours_to_peak"] = 5.8
        snapshot["past_peak"] = False
        snapshot["peak_locked"] = False
        snapshot["closeout_mode"] = False
        snapshot["temperature_decision_ladder"] = "candidate"
        snapshot["temperature_alert_status"] = "proxy_observation_only"
        snapshot["temperature_truth_status"] = "proxy_only_open_day"
        snapshot["temperature_truth_contract_status"] = "display_only"
        snapshot["temperature_truth_watchlist"] = False
        snapshot["humidity_pct"] = 60
        snapshot["dewpoint_gap_c"] = 9.0
        snapshot["confidence"] = 95
        snapshot["next_level_target_c"] = 9.0

        card = build_telegram_weather_card(snapshot, mode="standard")
        text = render_telegram_weather_card(snapshot, mode="standard")
        max_field = next(field for field in card["fields"] if field["label"] == "Максимум дня")

        self.assertEqual(card["scenario"]["growth_state"], "uncertain")
        self.assertNotIn("пик уже близко", card["synopsis"])
        self.assertIn("это пока только наблюдение", max_field["meaning"])
        self.assertEqual(card["conclusion"], "Температура будет стоять на месте.")
        self.assertNotIn("станция уже почти на своей вершине", text)

    def test_airport_block_is_one_short_status(self):
        strong_snapshot = get_example_weather_card_snapshots()[3]
        strong_text = render_telegram_weather_card(strong_snapshot, mode="standard")
        weak_snapshot = get_example_weather_card_snapshots()[4]
        weak_text = render_telegram_weather_card(weak_snapshot, mode="standard")

        self.assertIn("<b>Аэропорт:</b> репрезентативен.", strong_text)
        self.assertIn("<b>Аэропорт:</b> ⚠️ нужна осторожность —", weak_text)
        self.assertNotIn("Как опора", strong_text)
        self.assertNotIn("Как опора", weak_text)

    def test_emoji_signal_layer_marks_scene_motion_forces_and_max(self):
        snapshot = {
            "icao": "LLBG",
            "temperature_c": 24.7,
            "day_max_c": 25.0,
            "market_reference_max_c": 25.0,
            "temperature_trend_1h_c_per_h": -0.4,
        }
        scenario = {
            "day_regime": "closeout",
            "growth_state": "post_peak",
            "market_truth_mode": "market_confirmed",
            "main_support": "сухой воздух не душит прогрев",
            "main_limit": "пик уже позади",
            "conclusion": "Температура будет стоять на месте.",
        }

        narrative = build_weather_scene_narrative(snapshot, scenario)
        text = render_telegram_weather_card(get_example_weather_card_snapshots()[0], mode="standard")

        self.assertTrue(narrative["scene"].startswith("💤 "))
        self.assertTrue(narrative["motion"].startswith("⬇️ "))
        self.assertTrue(narrative["driver"].startswith("🔆 "))
        self.assertTrue(narrative["tension"].startswith("⚠️ "))
        self.assertTrue(narrative["meaning"].startswith("📌 "))
        self.assertIn("<b>Силы дня:</b>\n", text)

    def test_missing_fields_keep_clean_fallbacks(self):
        snapshot = {
            "city_name": "Test City",
            "icao": "TEST",
            "temperature_c": None,
            "forecast_max_c": None,
            "day_max_c": None,
            "humidity_pct": None,
            "sky_codes": [],
            "phenomena": [],
        }

        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertIn("<b>Test City</b>", text)
        self.assertIn("☀️ Дневной ход солнца: данные уточняются", text)
        self.assertIn("<b>Основа</b>", text)
        self.assertIn("<b>Температура:</b> не подтверждена", text)
        self.assertIn("<b>Максимум дня:</b> не подтверждён", text)
        self.assertIn("<b>Почему:</b>", text)
        self.assertNotIn("<b>Исторический хвост:</b>", text)
        self.assertNotIn("<b>Диапазон:</b>", text)
        self.assertNotIn("<b>Модели:</b>", text)

    def test_range_hint_is_short_and_truth_aware(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["temperature_truth_contract_status"] = "display_only"
        snapshot["temperature_alert_status"] = "proxy_observation_only"
        snapshot["temperature_decision_ladder"] = "candidate"
        snapshot["confidence"] = 54

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertIn("Диапазон:", card["range_hint"])
        self.assertIn("нейтральным", card["range_hint"])

    def test_model_divergence_can_lower_confidence_without_touching_truth(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[3])
        snapshot["confidence"] = 92
        snapshot["temperature_alert_status"] = "market_confirmed_max"
        snapshot["temperature_decision_ladder"] = "market_confirmed"
        snapshot["temperature_truth_contract_status"] = "market_confirmed"
        snapshot["temperature_truth_status"] = "direct_observation"
        snapshot["model_maxes"] = {
            "ecmwf_ifs025": 15.0,
            "gfs_seamless": 17.7,
            "icon_seamless": 18.1,
        }
        snapshot["model_max_avg"] = 16.9
        snapshot["model_max_range"] = (15.0, 18.1)

        card = build_telegram_weather_card(snapshot, mode="full")
        confidence_field = next(field for field in card["fields"] if field["label"] == "Уверенность")

        self.assertEqual(card["scenario"]["confidence_band"], "low")
        self.assertEqual(confidence_field["value"], "ограниченная (92%)")
        self.assertIn("Модели заметно расходятся", confidence_field["meaning"])
        self.assertEqual(card["conclusion"], "Температура может слегка добрать, но сильного роста не видно.")

    def test_proxy_only_day_cannot_keep_high_confidence(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["confidence"] = 82
        snapshot["temperature_alert_status"] = "proxy_observation_only"
        snapshot["temperature_decision_ladder"] = "candidate"
        snapshot["temperature_truth_contract_status"] = "display_only"
        snapshot["temperature_truth_status"] = "proxy_only_open_day"
        snapshot["model_maxes"] = {"ecmwf_ifs025": 28.0, "gfs_seamless": 29.1, "icon_seamless": 29.8}
        snapshot["model_max_avg"] = 29.0
        snapshot["model_max_range"] = [28.0, 29.8]

        card = build_telegram_weather_card(snapshot, mode="full")
        confidence_field = next(field for field in card["fields"] if field["label"] == "Уверенность")

        self.assertEqual(card["scenario"]["confidence_band"], "low")
        self.assertEqual(confidence_field["value"], "ограниченная (82%)")
        self.assertIn("Рыночный источник максимум ещё не подтвердил", confidence_field["meaning"])
        self.assertIn("без подтверждения по рыночному источнику", card["reasoning"])

    def test_payload_renderer_prefers_snapshot_renderer(self):
        snapshot = get_example_weather_card_snapshots()[2]
        card = build_telegram_weather_card(snapshot, mode="standard")
        payload = build_city_reply_payload(
            headline="<b>Paris (LFPG)</b>",
            status_label="⚠️ <b>Ответ сейчас частично ограничен.</b>",
            current_summary="legacy current",
            forecast_summary="legacy forecast",
            trust_label="legacy trust",
            freshness_label="legacy freshness",
            metadata={"telegram_weather_card_snapshot": snapshot},
        )

        text = render_station_payload_card(payload)

        self.assertIn("🕐 Твоё:", text)
        self.assertIn("Ответ сейчас частично ограничен", text)
        self.assertIn("<b>Основа</b>", text)
        self.assertIn("<b>Температура:</b>", text)
        self.assertIn("<b>Почему:</b>", text)
        if card["historical_hint_visible"]:
            self.assertIn("<b>Исторический хвост:</b>", text)
        else:
            self.assertNotIn("<b>Исторический хвост:</b>", text)
        self.assertNotIn("legacy forecast", text)
        self.assertLess(text.index("Ответ сейчас частично ограничен"), text.index("Сейчас:"))

    def test_historical_hint_supports_closeout_without_repeating_reasoning(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[3])
        snapshot["historical_profile_override"] = {
            "station_day_n": 6,
            "statistical_reliability": "medium",
            "stability_status": "unstable",
            "signal_status": "last_better",
            "worst_peak_regime": "past_peak_or_locked",
            "confidence_status": "usable_mid_only",
            "contract_hit_rate": 0.66,
        }

        card = build_telegram_weather_card(snapshot, mode="standard")
        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertEqual(card["historical_hint"], "📊 чаще стоит на месте.")
        self.assertTrue(card["historical_hint_visible"])
        self.assertIn("<b>Исторический хвост:</b> 📊 чаще стоит на месте.", text)
        self.assertNotEqual(card["historical_hint"], card["reasoning"])

    def test_historical_hint_warns_when_live_rise_is_stronger_than_history(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["historical_profile_override"] = {
            "station_day_n": 5,
            "statistical_reliability": "medium",
            "stability_status": "unstable",
            "signal_status": "roughly_equal",
            "worst_peak_regime": "past_peak_or_locked",
            "confidence_status": "usable_mid_only",
            "contract_hit_rate": 0.62,
        }

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertEqual(card["conclusion"], "Температура будет расти.")
        self.assertEqual(card["historical_hint"], "⚠️ сильный рост здесь по истории встречается редко.")

    def test_historical_hint_uses_insufficient_fallback_for_weak_history(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[1])
        snapshot["historical_profile_override"] = {
            "station_day_n": 2,
            "statistical_reliability": "low",
            "stability_status": "unstable",
            "signal_status": "roughly_equal",
            "worst_peak_regime": "past_peak_or_locked",
            "confidence_status": "insufficient_data",
            "contract_hit_rate": 0.50,
        }

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertEqual(card["historical_hint"], "🟦 данных недостаточно.")
        self.assertFalse(card["historical_hint_visible"])

    def test_historical_hint_stays_short_and_distinct_from_conclusion(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[0])
        snapshot["historical_profile_override"] = {
            "station_day_n": 6,
            "statistical_reliability": "medium",
            "stability_status": "mixed",
            "signal_status": "last_better",
            "worst_peak_regime": "pre_peak",
            "confidence_status": "usable_mid_only",
            "contract_hit_rate": 0.76,
            "closeout_consistency": 0.30,
        }

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertLess(len(card["historical_hint"]), 60)
        self.assertNotEqual(card["historical_hint"].strip(), card["conclusion"].strip())

    def test_short_and_full_payload_wrappers_use_snapshot_modes(self):
        snapshot = get_example_weather_card_snapshots()[4]
        payload = build_city_reply_payload(
            headline="<b>Istanbul (LTFM)</b>",
            current_summary="legacy",
            forecast_summary="legacy",
            trust_label="legacy",
            freshness_label="legacy",
            metadata={"telegram_weather_card_snapshot": snapshot},
        )

        short_text = render_station_short_payload_card(payload)
        full_text = render_station_full_payload_card(payload)

        self.assertLess(len(short_text), len(full_text))
        self.assertIn("<b>Вывод:</b>", short_text)
        self.assertIn("<b>Уверенность:</b>", full_text)

    def test_reasoning_uses_two_or_three_short_sentences(self):
        for snapshot in get_example_weather_card_snapshots():
            with self.subTest(city=snapshot["city_name"]):
                card = build_telegram_weather_card(snapshot, mode="standard")
                sentence_count = self._sentence_count(card["reasoning"])
                self.assertGreaterEqual(sentence_count, 2)
                self.assertLessEqual(sentence_count, 3)
                self.assertLess(len(card["reasoning"]), 340)

    def test_reasoning_does_not_repeat_conclusion_verbatim(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[1])
        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertNotEqual(card["reasoning"].strip(), card["conclusion"].strip())
        self.assertNotIn(card["conclusion"].strip().rstrip("."), card["reasoning"])

    def test_suppressed_days_use_consistent_reasoning_pattern(self):
        moscow = build_telegram_weather_card(get_example_weather_card_snapshots()[1], mode="standard")
        paris = build_telegram_weather_card(get_example_weather_card_snapshots()[2], mode="standard")

        self.assertIn("не показывает чистого импульса вверх", moscow["reasoning"])
        self.assertIn("не показывает чистого импульса вверх", paris["reasoning"])
        self.assertEqual(moscow["conclusion"], "Температура будет стоять на месте.")
        self.assertEqual(paris["conclusion"], "Температура будет стоять на месте.")

    def test_near_cap_reasoning_stays_short_but_honest(self):
        snapshot = deepcopy(get_example_weather_card_snapshots()[3])
        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertEqual(card["conclusion"], "Температура может слегка добрать, но сильного роста не видно.")
        self.assertIn("запас вверх уже короткий", card["reasoning"])
        self.assertIn("сильное ускорение", card["reasoning"])

    def test_examples_render_with_safe_lengths(self):
        for snapshot in get_example_weather_card_snapshots():
            with self.subTest(city=snapshot["city_name"]):
                short_text = render_telegram_weather_card(snapshot, mode="short")
                standard_text = render_telegram_weather_card(snapshot, mode="standard")
                full_text = render_telegram_weather_card(snapshot, mode="full")

                self.assertLess(len(short_text), 350)
                self.assertLess(len(standard_text), 2400)
                self.assertLess(len(full_text), 2700)


if __name__ == "__main__":
    unittest.main()
