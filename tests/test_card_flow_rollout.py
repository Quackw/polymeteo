import unittest
from copy import deepcopy

from project_support_layer_rollout import (
    historical_hint_card_enabled,
    historical_hint_pm_enabled,
    support_layer_gate_decision,
    support_layer_rollout_stage,
)
from telegram_weather_card import build_telegram_weather_card, render_telegram_weather_card


def _example_snapshot():
    return {
        "city_name": "Test City",
        "icao": "LLBG",
        "temperature_c": 24.0,
        "day_max_c": 24.0,
        "forecast_max_c": 24.8,
        "next_level_target_c": 25.0,
        "temperature_phase": "afternoon_build",
        "confidence": 72,
        "wind_kt": 7,
        "wind_gust_kt": 10,
        "cloud_cover_pct": 12,
        "cloud_low_pct": 0,
        "cloud_mid_pct": 0,
        "cloud_high_pct": 12,
        "sky_codes": ["FEW120"],
        "humidity_pct": 42,
        "dewpoint_gap_c": 8.0,
        "precip_now_mm_h": 0.0,
        "sun_status": "strong",
        "sun_efficiency": 0.82,
        "sun_shortwave_wm2": 760,
        "airport_consensus_status": "confirmed",
        "airport_quality_score": 0.88,
        "resolution_mode": "airport_station",
        "temperature_truth_contract_status": "market_confirmed",
        "temperature_truth_status": "market_confirmed",
        "temperature_alert_status": "market_confirmed_max",
        "temperature_decision_ladder": "market_confirmed",
        "market_reference_max_c": 24.0,
        "market_reference_status": "settlement_finalized",
        "market_reference_finalized": True,
        "sunrise": "06:00",
        "sunset": "19:00",
        "solar_peak": "12:30",
        "local_time": "14:10",
        "user_time": "14:10",
        "utc_offset": 3,
    }


class CardFlowRolloutTests(unittest.TestCase):
    def test_block_order_follows_final_flow(self):
        snapshot = _example_snapshot()
        snapshot["historical_profile_override"] = {
            "station_day_n": 6,
            "statistical_reliability": "medium",
            "stability_status": "mixed",
            "signal_status": "roughly_equal",
            "worst_peak_regime": "past_peak_or_locked",
            "confidence_status": "usable_mid_only",
            "contract_hit_rate": 0.62,
            "closeout_consistency": 0.60,
            "trust_level": "medium",
        }

        text = render_telegram_weather_card(snapshot, mode="standard")
        self.assertLess(text.index("Сейчас:"), text.index("<b>Основа</b>"))
        self.assertLess(text.index("<b>Основа</b>"), text.index("<b>Максимум дня:</b>"))
        self.assertLess(text.index("<b>Максимум дня:</b>"), text.index("<b>Почему:</b>"))
        self.assertLess(text.index("<b>Почему:</b>"), text.index("<b>Исторический хвост:</b>"))
        self.assertLess(text.index("<b>Исторический хвост:</b>"), text.index("<b>Вывод</b>"))
        self.assertLess(text.index("<b>Вывод</b>"), text.index("<b>Аэропорт:</b>"))

    def test_historical_hint_hides_when_history_is_insufficient(self):
        snapshot = _example_snapshot()
        snapshot["historical_profile_override"] = {
            "station_day_n": 2,
            "statistical_reliability": "low",
            "stability_status": "unstable",
        }

        card = build_telegram_weather_card(snapshot, mode="standard")
        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertFalse(card["historical_hint_visible"])
        self.assertNotIn("<b>Исторический хвост:</b>", text)

    def test_historical_hint_visible_when_supportive_and_card_gate_allows(self):
        snapshot = _example_snapshot()
        snapshot["historical_profile_override"] = {
            "station_day_n": 6,
            "statistical_reliability": "medium",
            "stability_status": "mixed",
            "signal_status": "roughly_equal",
            "worst_peak_regime": "past_peak_or_locked",
            "confidence_status": "usable_mid_only",
            "contract_hit_rate": 0.62,
            "closeout_consistency": 0.60,
            "trust_level": "medium",
        }

        card = build_telegram_weather_card(snapshot, mode="standard")
        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertTrue(card["historical_hint_visible"])
        self.assertIn("<b>Исторический хвост:</b>", text)

    def test_range_and_model_layers_stay_hidden_under_shadow_gate(self):
        snapshot = _example_snapshot()
        card = build_telegram_weather_card(snapshot, mode="standard")
        text = render_telegram_weather_card(snapshot, mode="standard")

        self.assertFalse(card["range_hint_visible"])
        self.assertFalse(card["model_signal_visible"])
        self.assertNotIn("<b>Диапазон:</b>", text)
        self.assertNotIn("<b>Модели:</b>", text)

    def test_rollout_gate_decisions_are_staged(self):
        self.assertEqual(support_layer_rollout_stage("model_signal"), "shadow_only")
        self.assertEqual(support_layer_rollout_stage("range_hint"), "shadow_only")
        self.assertEqual(support_layer_rollout_stage("historical_hint"), "card_only")
        self.assertFalse(historical_hint_pm_enabled("LLBG"))
        self.assertTrue(historical_hint_card_enabled("LLBG"))

        decision = support_layer_gate_decision("historical_hint", "pm", icao="LLBG")
        self.assertFalse(decision["enabled"])
        self.assertEqual(decision["stage"], "card_only")


if __name__ == "__main__":
    unittest.main()
