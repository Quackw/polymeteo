import unittest

from core.card_renderers import render_station_snapshot_card
from core.telegram_weather_card import (
    build_telegram_weather_card,
    get_example_weather_card_snapshots,
    get_telegram_weather_card_schema_json,
    render_telegram_weather_card,
)


class TelegramWeatherCardTests(unittest.TestCase):
    def test_schema_still_exposes_core_objects(self):
        schema = get_telegram_weather_card_schema_json()

        self.assertEqual(schema["title"], "TelegramWeatherCard")
        for required in [
            "fields",
            "historical_hint",
            "range_hint",
            "model_signal",
            "narrative",
            "scene_marker",
            "airport_sensor",
            "conclusion",
        ]:
            self.assertIn(required, schema["required"])

    def test_short_render_stays_compact_and_has_conclusion(self):
        snapshot = get_example_weather_card_snapshots()[0]

        text = render_telegram_weather_card(snapshot, mode="short")

        self.assertTrue(text.startswith("<b>"))
        self.assertIn("Сейчас:", text)
        self.assertIn("<b>Вывод:</b>", text)
        self.assertLessEqual(len(text.splitlines()), 6)

    def test_standard_render_includes_core_sections(self):
        snapshot = get_example_weather_card_snapshots()[0]

        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertIn("⚡ БЫСТРЫЙ ВЫВОД", text)
        self.assertIn("🌦 СЕЙЧАС", text)
        self.assertIn("🧠 ПАМЯТЬ", text)
        self.assertIn("🎯 ДЕТАЛИ РЫНКА", text)
        self.assertIn("✅ ПРОВЕРКИ", text)
        self.assertIn("Рынок: цель", text)
        self.assertNotIn("Рекомендуемая ставка:", text)
        self.assertNotIn("РИСК И РАЗМЕР ВХОДА", text)
        self.assertNotIn("Target Strike:", text)
        self.assertNotIn("Bot True Prob:", text)
        self.assertNotIn("Temporal Gate:", text)
        self.assertNotIn("Sanity Gate:", text)
        self.assertNotIn("СЦЕНА СЕГОДНЯ", text)
        self.assertNotIn("<b>Сцена:</b>", text)
        self.assertNotIn("<b>Движение:</b>", text)
        self.assertNotIn("<b>Силы дня:</b>", text)
        self.assertNotIn("<b>Траектория:</b>", text)
        self.assertNotIn("Простыми словами", text)

    def test_compact_render_keeps_only_battle_summary(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Istanbul",
                "icao": "LTFM",
                "target_local_date": "2026-05-11",
                "local_time": "13:09",
                "temperature_c": 20.0,
                "day_max_c": 20.0,
                "forecast_max_c": 21.3,
                "target_strike": 21.0,
                "market_implied_prob": 0.46,
                "market_leader_bucket": 21.0,
                "market_leader_probability": 0.46,
                "bot_true_prob": 28.0,
                "history_matches": 8,
                "decision": "NO_TRADE",
                "weather_description": "небольшая облачность",
                "cloud_cover_pct": 27,
                "wind_kt": 11,
                "wind_dir_deg": 90,
                "boundary_risk_status": "high",
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 20.0,
                "wu_temp": 20.0,
                "money_side_context": {
                    "available": True,
                    "side": "WAIT",
                    "label": "WAIT",
                    "reason": (
                        "есть риск-флаги: against_strong_market_leader, "
                        "far_above_observed_max, thin_tail_contract; GFS/GEFS расходятся"
                    ),
                },
                "herbie_model_voice": {
                    "available": True,
                    "left_label": "GFS",
                    "right_label": "GEFS6",
                    "left_bucket_c": 22,
                    "right_bucket_c": 21,
                    "status": "conflict",
                },
                "herbie_risk_filter": {
                    "available": True,
                    "bucket_c": 21,
                    "action": "avoid_yes",
                    "action_text": "YES не усиливать",
                },
            },
            mode="compact",
        )

        self.assertIn("⚡ ВЫВОД", text)
        self.assertIn("• Деньги:", text)
        self.assertIn("• Риски:", text)
        self.assertIn("• Проверка:", text)
        self.assertNotIn("🧠 ПАМЯТЬ", text)
        self.assertNotIn("🎯 ДЕТАЛИ РЫНКА", text)
        self.assertNotIn("✅ ПРОВЕРКИ", text)
        self.assertLessEqual(len(text.splitlines()), 11)
        self.assertTrue(all(len(line) <= 185 for line in text.splitlines()))

    def test_standard_render_uses_explicit_missing_data_labels(self):
        text = render_telegram_weather_card(
            {
                "city_name": "London",
                "icao": "EGLC",
                "local_time": "07:24",
                "temperature_c": 12.0,
                "day_max_c": 15.0,
                "forecast_max_c": 18.2,
                "target_strike": 16.0,
                "bot_true_prob": 80.0,
                "quant_memory_probability_pct": 80.0,
                "history_matches": 10,
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 12.0,
                "wu_temp": 12.0,
            },
            mode="standard",
        )

        self.assertNotIn("—", text)
        self.assertIn("Рынок: цель <b>16°C</b> = рынок не найден", text)
        self.assertIn("История: 80% (n=10)", text)

    def test_standard_render_shows_market_implied_and_edge_when_present(self):
        text = render_telegram_weather_card(
            {
                "city_name": "London",
                "icao": "EGLC",
                "local_time": "09:24",
                "temperature_c": 14.0,
                "day_max_c": 15.0,
                "forecast_max_c": 18.2,
                "target_strike": 16.0,
                "market_implied_prob": 0.0225,
                "bot_true_prob": 80.0,
                "quant_memory_probability_pct": 80.0,
                "history_matches": 10,
                "edge_pct": 77.75,
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 14.0,
                "wu_temp": 14.0,
            },
            mode="standard",
        )

        self.assertIn("Рынок: цель <b>16°C</b> = 2%; наша оценка 80%", text)
        self.assertIn("Преимущество: +78%", text)

    def test_standard_render_adds_current_weather_scene_line(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Istanbul",
                "icao": "LTFM",
                "local_time": "11:24",
                "temperature_c": 17.0,
                "day_max_c": 17.0,
                "forecast_max_c": 18.2,
                "target_strike": 18.0,
                "temperature_trend_1h_c_per_h": 0.8,
                "wind_kt": 12,
                "wind_dir_deg": 220,
                "cloud_cover_pct": 12,
                "dewpoint_gap_c": 9.0,
                "bot_true_prob": 65.0,
                "history_matches": 10,
            },
            mode="standard",
        )

        self.assertIn("17.0°C у максимума дня", text)
        self.assertIn("быстро греется", text)
        self.assertIn("небо открыто", text)
        self.assertIn("воздух сухой", text)

    def test_standard_render_suppresses_implausible_public_trend(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Istanbul",
                "icao": "LTFM",
                "local_time": "13:37",
                "temperature_c": 22.0,
                "day_max_c": 22.0,
                "forecast_max_c": 23.4,
                "target_strike": 23.0,
                "temperature_trend_1h_c_per_h": 30.0,
                "wind_kt": 10,
                "wind_dir_deg": 90,
                "cloud_cover_pct": 27,
                "bot_true_prob": 26.0,
                "history_matches": 8,
            },
            mode="standard",
        )

        self.assertNotIn("+30.0°C/ч", text)
        self.assertIn("резкий скачок датчика", text)

    def test_standard_render_shows_herbie_model_voice(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Istanbul",
                "icao": "LTFM",
                "local_time": "13:20",
                "temperature_c": 21.0,
                "day_max_c": 24.0,
                "forecast_max_c": 24.0,
                "target_strike": 24.0,
                "bot_true_prob": 65.0,
                "history_matches": 10,
                "herbie_model_voice": {
                    "available": True,
                    "left_label": "GFS",
                    "right_label": "GEFS6",
                    "left_bucket_c": 24,
                    "right_bucket_c": 20,
                    "status": "conflict",
                    "short_reason": "конфликт, уверенность не повышать",
                },
            },
            mode="standard",
        )

        self.assertIn("Модельный голос: GFS <b>24°C</b> / GEFS6 <b>20°C</b>", text)
        self.assertIn("уверенность не повышать", text)

    def test_standard_render_shows_herbie_risk_filter(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Istanbul",
                "icao": "LTFM",
                "local_time": "13:20",
                "temperature_c": 21.0,
                "day_max_c": 24.0,
                "forecast_max_c": 24.0,
                "target_strike": 24.0,
                "bot_true_prob": 65.0,
                "history_matches": 10,
                "herbie_risk_filter": {
                    "available": True,
                    "bucket_c": 24,
                    "severity": "high",
                    "action_text": "смотреть NO/avoid",
                    "market_probability": 0.72,
                    "edge_pct": -18.0,
                    "short_reason": "рынок переоценил YES",
                },
            },
            mode="standard",
        )

        self.assertIn("Herbie-риск <b>24°C</b>: смотреть NO/avoid", text)
        self.assertIn("рынок 72%", text)
        self.assertIn("edge -18.0pp", text)
        self.assertIn("Деньги: <b>NO</b> по <b>24°C</b>", text)

    def test_standard_render_shows_money_side_wait_for_avoid_yes(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Shanghai",
                "icao": "ZSPD",
                "local_time": "13:20",
                "temperature_c": 21.0,
                "day_max_c": 24.0,
                "forecast_max_c": 24.0,
                "target_strike": 24.0,
                "bot_true_prob": 65.0,
                "history_matches": 10,
                "herbie_risk_filter": {
                    "available": True,
                    "bucket_c": 24,
                    "severity": "medium",
                    "action": "avoid_yes",
                    "action_text": "YES не усиливать",
                    "market_probability": 0.72,
                    "edge_pct": -8.0,
                    "short_reason": "верхний бакет опасен",
                },
            },
            mode="standard",
        )

        self.assertIn("Деньги: <b>WAIT</b>", text)
        self.assertIn("верхний бакет опасен", text)

    def test_standard_render_prefers_today_strategy_desk_money_side(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Shanghai",
                "icao": "ZSPD",
                "local_time": "13:20",
                "temperature_c": 21.0,
                "day_max_c": 24.0,
                "forecast_max_c": 24.0,
                "target_strike": 27.0,
                "bot_true_prob": 35.0,
                "history_matches": 10,
                "today_strategy_desk": {
                    "available": True,
                    "bucket_c": 27,
                    "battle_side": "NO",
                    "battle_label": "NO",
                    "priority": "high",
                    "reason": "edge -29.7pp против YES",
                },
                "herbie_risk_filter": {
                    "available": True,
                    "bucket_c": 27,
                    "severity": "medium",
                    "action": "avoid_yes",
                    "action_text": "YES не усиливать",
                    "short_reason": "fallback risk",
                },
            },
            mode="standard",
        )

        self.assertIn("Деньги: <b>NO</b> по <b>27°C</b>", text)
        self.assertIn("high: edge -29.7pp против YES", text)

    def test_standard_render_shows_monte_carlo_lite_range(self):
        text = render_telegram_weather_card(
            {
                "city_name": "London",
                "icao": "EGLC",
                "local_time": "09:24",
                "temperature_c": 14.0,
                "day_max_c": 15.0,
                "forecast_max_c": 18.2,
                "target_strike": 20.0,
                "market_implied_prob": 0.35,
                "bot_true_prob": 63.0,
                "quant_memory_probability_pct": 63.0,
                "history_matches": 18,
                "monte_carlo_available": True,
                "monte_carlo_simulations": 5000,
                "monte_carlo_base_days": 18,
                "monte_carlo_p50_tmax_c": 19.4,
                "monte_carlo_p80_tmax_c": 20.1,
                "monte_carlo_p95_tmax_c": 21.0,
                "monte_carlo_strike_probabilities": {"20.0": 63.0},
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 14.0,
                "wu_temp": 14.0,
            },
            mode="standard",
        )

        self.assertIn("🎲 MC: P50 <b>19.4°C</b> / P80 <b>20.1°C</b> / P95 <b>21.0°C</b> (база 18)", text)
        self.assertIn("Monte Carlo: P(≥<b>20.0°C</b>) = 63%", text)

    def test_standard_render_shows_scenario_center_delta_when_above_base(self):
        text = render_telegram_weather_card(
            {
                "city_name": "London",
                "icao": "EGLC",
                "local_time": "09:24",
                "temperature_c": 14.0,
                "day_max_c": 15.0,
                "forecast_max_c": 18.0,
                "parallel_consensus_max_c": 19.0,
                "target_strike": 16.0,
                "market_implied_prob": 0.35,
                "bot_true_prob": 63.0,
                "quant_memory_probability_pct": 63.0,
                "history_matches": 18,
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 14.0,
                "wu_temp": 14.0,
            },
            mode="standard",
        )

        self.assertIn("Сценарный центр:", text)
        self.assertIn("+1.0°C к базе", text)

    def test_zero_quant_base_is_not_rendered_as_zero_probability(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Ankara",
                "icao": "LTAC",
                "local_time": "13:20",
                "temperature_c": 7.0,
                "day_max_c": 7.0,
                "forecast_max_c": 8.0,
                "target_strike": 8.0,
                "bot_true_prob": None,
                "quant_memory_probability_pct": 0.0,
                "history_matches": 0,
                "market_implied_prob": 0.45,
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 7.0,
                "wu_temp": 7.0,
            },
            mode="standard",
        )

        self.assertIn("наша оценка история молчит", text)
        self.assertIn("История: нет похожей базы (n=0)", text)
        self.assertNotIn("Наша вероятность: 0%", text)
        self.assertNotIn("Историческая память: 0%", text)

    def test_standard_render_shows_shadow_bucket_context(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Amsterdam",
                "icao": "EHAM",
                "local_time": "15:40",
                "temperature_c": 13.8,
                "day_max_c": 14.0,
                "forecast_max_c": 14.3,
                "target_strike": 14.0,
                "bot_true_prob": 67.0,
                "quant_memory_probability_pct": 67.0,
                "history_matches": 12,
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 13.8,
                "wu_temp": 13.9,
                "temperature_truth_contract_status": "proxy_only",
                "temperature_truth_status": "current_day_proxy",
                "temperature_truth_max_c": 14.0,
                "boundary_risk_status": "medium",
                "boundary_gap_to_next_bucket_c": 0.5,
                "boundary_margin_c": 0.2,
                "bucket_probability_context": {
                    "mode": "shadow",
                    "target_strike_c": 14.0,
                    "truth_status": "proxy_only",
                    "canonical_status": "current_day_proxy",
                    "canonical_max_c": 14.0,
                    "boundary_risk_status": "medium",
                    "boundary_margin_c": 0.2,
                    "gap_to_next_bucket_c": 0.5,
                    "probabilities": {
                        "strike_c": 14.0,
                        "p_bucket_lower": 0.21,
                        "p_bucket_current": 0.58,
                        "p_bucket_upper": 0.16,
                        "calibration_sample_size": 44,
                        "evt_tail_diagnostic_flag": False,
                    },
                },
            },
            mode="standard",
        )

        self.assertIn("Статус max: provisional", text)
        self.assertIn("История: 67% для ≥14°C (n=12)", text)
        self.assertIn("Режим-память: <b>boundary trap</b>", text)
        self.assertIn(
            "Режим-память: <b>boundary trap</b> (T <b>14°C</b> → сосед <b>15°C</b>, граница <b>14.5°C</b>)",
            text,
        )
        self.assertIn("наша оценка 58% (exact bucket)", text)
        self.assertIn(
            "Бакеты L/C/U: <b>13°C</b> 21% / <b>14°C</b> 58% / <b>15°C</b> 16% (shadow, n=44)",
            text,
        )
        self.assertIn("Риск границы: средний", text)

    def test_standard_render_does_not_compare_threshold_memory_to_exact_bucket_market(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Amsterdam",
                "icao": "EHAM",
                "local_time": "13:18",
                "temperature_c": 14.0,
                "day_max_c": 14.0,
                "forecast_max_c": 14.3,
                "anchor_tmax_c": 19.0,
                "gamma_anchor_source": "open_meteo_daily_forecast",
                "gamma_anchor_target_local_date": "2026-05-06",
                "monte_carlo_available": True,
                "monte_carlo_p50_tmax_c": 17.9,
                "monte_carlo_p80_tmax_c": 18.7,
                "monte_carlo_p95_tmax_c": 19.6,
                "monte_carlo_simulations": 5000,
                "monte_carlo_base_days": 14,
                "monte_carlo_strike_probabilities": {"14.0": 100.0},
                "target_strike": 14.0,
                "market_implied_prob": 0.33,
                "bot_true_prob": 100.0,
                "quant_memory_probability_pct": 100.0,
                "history_matches": 14,
                "edge_pct": 67.0,
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 14.0,
                "wu_temp": 14.0,
                "bucket_probability_context": {
                    "mode": "shadow",
                    "target_strike_c": 14.0,
                    "market_contract_operator": "exact",
                    "boundary_risk_status": "medium",
                    "boundary_margin_c": 0.2,
                    "gap_to_next_bucket_c": 0.5,
                    "probabilities": {
                        "strike_c": 14.0,
                        "p_bucket_lower": 0.16,
                        "p_bucket_current": 0.24,
                        "p_bucket_upper": 0.24,
                        "calibration_sample_size": 64,
                    },
                },
            },
            mode="standard",
        )

        self.assertIn("История: 100% для ≥14°C (n=14)", text)
        self.assertIn("наша оценка 24% (exact bucket)", text)
        self.assertIn("Преимущество: -9%", text)
        self.assertIn("Верхний риск: сценарии смотрят до ~<b>19.0°C</b>; <b>14°C</b> не читать как уверенный финал", text)
        self.assertIn("Monte Carlo: P(≥<b>14.0°C</b>) = 100%", text)

    def test_standard_render_explains_pre_market_sniper_window(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Madrid",
                "icao": "LEMD",
                "local_time": "09:00",
                "temporal_status": "🟡 PRE-MARKET (WATCH)",
                "sniper_window_open_time": "13:30",
                "sniper_window_opens_in_min": 270,
                "temperature_c": 13.0,
                "forecast_max_c": 18.4,
                "target_strike": 18.0,
                "bot_true_prob": 55.0,
            },
            mode="standard",
        )

        self.assertIn("[ 🟡 РАНО ДЛЯ ВХОДА: снайперское окно откроется через 4.5 ч (13:30 местного) ]", text)
        self.assertIn("Время: 🟡 наблюдаем, вход ещё рано", text)

    def test_standard_render_shows_scenario_center_when_shadow_layers_are_warmer(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Istanbul",
                "icao": "LTFM",
                "local_time": "11:29",
                "temperature_c": 17.0,
                "day_max_c": 17.0,
                "forecast_max_c": 18.0,
                "parallel_consensus_max_c": 18.9,
                "monte_carlo_p50_tmax_c": 19.0,
                "day_state": "ACCELERATING",
                "day_state_summary": "темп роста пока позволяет добирать верхние бакеты",
                "target_strike": 18.0,
                "bot_true_prob": 67.0,
                "quant_memory_probability_pct": 67.0,
                "history_matches": 18,
                "temporal_status": "🟢 OPEN",
                "sanity_status": "🟢 PASS",
                "noaa_metar_temp": 17.0,
                "wu_temp": 17.0,
            },
            mode="standard",
        )

        self.assertIn("база ~<b>18.0°C</b>", text)
        self.assertIn("Сценарный центр: ~<b>19.0°C</b>", text)
        self.assertIn("Режим-память: <b>растущий день</b>", text)
        self.assertIn("consensus <b>18.9°C</b>", text)
        self.assertIn("MC P50 <b>19.0°C</b>", text)

    def test_standard_render_shows_exact_bucket_reliability_hint(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Warsaw",
                "icao": "EPWA",
                "local_time": "13:30",
                "temperature_c": 23.0,
                "day_max_c": 23.0,
                "forecast_max_c": 24.0,
                "target_strike": 24.0,
                "bot_true_prob": 55.0,
                "history_matches": 18,
                "exact_bucket_reliability": {
                    "n": 277,
                    "hit_rate": 0.462,
                    "tradable_upper_neighbor_trap_rate": 0.13,
                    "forecast_above_truth_rate": 0.282,
                    "model_above_truth_rate": 0.004,
                },
            },
            mode="standard",
        )

        self.assertIn("Память бакетов: <b>верхний сосед опасен</b>", text)
        self.assertIn("Память бакетов: <b>верхний сосед опасен</b> (T <b>24°C</b> → сосед <b>25°C</b>)", text)
        self.assertIn("ловушки 13%", text)

    def test_standard_render_warns_when_market_leader_conflicts_with_wu_open_day(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Shanghai",
                "icao": "ZSPD",
                "local_time": "16:15",
                "temperature_c": 27.0,
                "day_max_c": 29.0,
                "forecast_max_c": 29.0,
                "target_strike": 29.0,
                "market_implied_prob": 0.0,
                "bot_true_prob": 55.0,
                "history_matches": 20,
                "market_reference_bucket": 29,
                "temperature_truth_bucket": 29,
                "market_leader_label": "30",
                "market_leader_bucket": 30.0,
                "market_leader_probability": 0.9975,
                "market_leader_conflict": True,
            },
            mode="standard",
        )

        self.assertIn("Polymarket держит <b>30°C</b> 100%", text)
        self.assertIn("WU пока 29°C", text)
        self.assertIn("не считаем это финалом", text)

    def test_standard_render_warns_when_raw_metar_touched_upper_bucket(self):
        text = render_telegram_weather_card(
            {
                "city_name": "Shanghai",
                "icao": "ZSPD",
                "local_time": "14:52",
                "temperature_c": 29.0,
                "day_max_c": 29.0,
                "forecast_max_c": 30.0,
                "target_strike": 29.0,
                "market_implied_prob": 0.0,
                "bot_true_prob": 55.0,
                "history_matches": 20,
                "market_reference_bucket": 29,
                "temperature_truth_bucket": 29,
                "market_leader_bucket": 30.0,
                "market_leader_probability": 0.965,
                "raw_metar_touch_active": True,
                "raw_metar_touch_severity": "red",
                "raw_metar_touch_temp_c": 30.0,
                "raw_metar_touch_bucket": 30.0,
                "raw_metar_touch_reference_bucket": 29.0,
                "raw_metar_touch_metar_time_utc": "06:50",
            },
            mode="standard",
        )

        self.assertIn("Raw METAR <b>30°C</b>", text)
        self.assertIn("WU 29°C", text)
        self.assertIn("Polymarket уже смотрит туда 96%", text)

    def test_standard_render_shows_battle_summary_and_upper_neighbor_guard(self):
        text = render_telegram_weather_card(
            {
                "city_name": "London",
                "icao": "EGLC",
                "local_time": "13:20",
                "temperature_c": 14.0,
                "day_max_c": 14.0,
                "forecast_max_c": 14.2,
                "target_strike": 15.0,
                "market_implied_prob": 0.60,
                "bot_true_prob": 34.0,
                "history_matches": 20,
                "market_leader_bucket": 15.0,
                "market_leader_probability": 0.60,
                "decision": "NO_TRADE",
                "decision_reason": "день тормозится у границы, верхний сосед должен сначала подтвердиться raw/WU",
                "anti_upper_neighbor_guard_active": True,
                "anti_upper_neighbor_guard_level": "hard",
                "anti_upper_neighbor_guard_reason": "день тормозится у границы, верхний сосед должен сначала подтвердиться raw/WU",
                "weather_core": {
                    "corrected_forecast_bucket": 14.0,
                },
                "bucket_probability_context": {
                    "mode": "shadow",
                    "target_strike_c": 15.0,
                    "probabilities": {
                        "strike_c": 15.0,
                        "p_bucket_lower": 0.52,
                        "p_bucket_current": 0.34,
                        "p_bucket_upper": 0.09,
                        "calibration_sample_size": 40,
                    },
                },
            },
            mode="standard",
        )

        self.assertIn("⚡ БЫСТРЫЙ ВЫВОД", text)
        self.assertIn("Погода: бакет <b>14°C</b>", text)
        self.assertIn("Действие: WAIT/NO: верхний сосед заблокирован", text)
        self.assertIn("Анти-верхний сосед для <b>15°C</b>", text)

    def test_build_card_keeps_canonical_layers(self):
        snapshot = get_example_weather_card_snapshots()[0]

        card = build_telegram_weather_card(snapshot, mode="standard")

        self.assertIn("scenario", card)
        self.assertIn("fields", card)
        self.assertIsInstance(card["fields"], list)
        self.assertIn("narrative", card)
        self.assertIsInstance(card["narrative"], dict)
        self.assertIn("scene", card["narrative"])
        self.assertIn("meaning", card["narrative"])

    def test_station_snapshot_renderer_injects_status_label(self):
        snapshot = get_example_weather_card_snapshots()[0]

        text = render_station_snapshot_card(snapshot, status_label="TEST STATUS", mode="standard")

        self.assertIn("TEST STATUS", text)
        self.assertIn("Погода: бакет", text)

    def test_station_snapshot_renderer_shows_physics_taf_brief(self):
        snapshot = dict(get_example_weather_card_snapshots()[0])
        snapshot["physics_taf_brief"] = [
            "ΔT T-Td: 4.0°C — влажно, часть энергии уйдёт в испарение.",
            "ВЕРДИКТ: верх хрупкий; без подтверждения METAR/WU лучше WAIT.",
        ]

        text = render_station_snapshot_card(snapshot, mode="standard")

        self.assertIn("ФИЗИКА ДНЯ / TAF", text)
        self.assertIn("ΔT T-Td: 4.0°C", text)
        self.assertIn("ВЕРДИКТ: верх хрупкий", text)
