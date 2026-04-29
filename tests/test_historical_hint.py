import unittest

from forecast.project_historical_hint import build_historical_hint_rows, build_historical_hint_summary


class HistoricalHintTests(unittest.TestCase):
    def test_supportive_hold_pattern_stays_short_and_clear(self):
        summary = build_historical_hint_summary(
            {"icao": "TEST", "historical_profile_override": {
                "station_day_n": 6,
                "statistical_reliability": "medium",
                "stability_status": "mixed",
                "signal_status": "roughly_equal",
                "worst_peak_regime": "past_peak_or_locked",
                "confidence_status": "usable_mid_only",
                "contract_hit_rate": 0.66,
                "closeout_consistency": 0.72,
                "trust_level": "medium",
            }},
            conclusion="Температура будет стоять на месте.",
            confidence_band="medium",
            truth_status="market_confirmed",
        )

        self.assertEqual(summary["relation_to_live"], "supports")
        self.assertEqual(summary["pattern_bias"], "hold")
        self.assertEqual(summary["summary_line"], "📊 исторически день тянется к удержанию.")

    def test_warning_appears_when_live_rise_is_stronger_than_history(self):
        summary = build_historical_hint_summary(
            {"icao": "TEST", "historical_profile_override": {
                "station_day_n": 5,
                "statistical_reliability": "medium",
                "stability_status": "unstable",
                "signal_status": "roughly_equal",
                "worst_peak_regime": "past_peak_or_locked",
                "confidence_status": "usable_mid_only",
                "contract_hit_rate": 0.62,
                "closeout_consistency": 0.80,
                "trust_level": "medium",
            }},
            conclusion="Температура будет расти.",
            confidence_band="medium",
            truth_status="market_confirmed",
        )

        self.assertEqual(summary["relation_to_live"], "warning")
        self.assertEqual(summary["summary_line"], "⚠️ сильный рост здесь по истории встречается редко.")

    def test_low_sample_falls_back_to_insufficient(self):
        summary = build_historical_hint_summary(
            {"icao": "TEST", "historical_profile_override": {
                "station_day_n": 2,
                "statistical_reliability": "low",
                "stability_status": "unstable",
                "signal_status": "last_better",
                "worst_peak_regime": "pre_peak",
                "confidence_status": "insufficient_data",
                "contract_hit_rate": 0.90,
            }},
            conclusion="Температура будет расти.",
            confidence_band="high",
            truth_status="market_confirmed",
        )

        self.assertEqual(summary["status"], "insufficient_history")
        self.assertEqual(summary["summary_line"], "🟦 данных недостаточно.")

    def test_similar_hold_profiles_keep_same_wording(self):
        profile_a = {
            "station_day_n": 6,
            "statistical_reliability": "medium",
            "stability_status": "mixed",
            "signal_status": "roughly_equal",
            "worst_peak_regime": "past_peak_or_locked",
            "confidence_status": "usable_mid_only",
            "contract_hit_rate": 0.60,
            "closeout_consistency": 0.58,
            "trust_level": "medium",
        }
        profile_b = {
            "station_day_n": 5,
            "statistical_reliability": "medium",
            "stability_status": "mixed",
            "signal_status": "roughly_equal",
            "worst_peak_regime": "past_peak_or_locked",
            "confidence_status": "usable_mid_only",
            "contract_hit_rate": 0.63,
            "closeout_consistency": 0.61,
            "trust_level": "medium",
        }

        summary_a = build_historical_hint_summary(
            {"icao": "A", "historical_profile_override": profile_a},
            conclusion="Температура будет стоять на месте.",
            confidence_band="medium",
            truth_status="market_confirmed",
        )
        summary_b = build_historical_hint_summary(
            {"icao": "B", "historical_profile_override": profile_b},
            conclusion="Температура будет стоять на месте.",
            confidence_band="medium",
            truth_status="market_confirmed",
        )

        self.assertEqual(summary_a["summary_line"], "📊 исторически день тянется к удержанию.")
        self.assertEqual(summary_a["summary_line"], summary_b["summary_line"])

    def test_rows_builder_preserves_truth_and_stays_non_authoritative(self):
        rows = build_historical_hint_rows(
            {
                "cities": [
                    {
                        "icao": "LLBG",
                        "name": "Tel Aviv",
                        "day_max": 29.0,
                        "predicted_max": 30.1,
                        "market_reference_max_c": 29.0,
                        "temperature_truth_contract_status": "market_confirmed",
                        "temperature_truth_status": "settlement_finalized",
                        "temperature_alert_status": "market_confirmed_max",
                        "confidence": 77,
                    }
                ]
            }
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["truth_status"], "market_confirmed")
        self.assertIn(rows[0]["summary_line"], {"🟦 данных недостаточно.", "📊 чаще стоит на месте.", "📊 исторически день тянется к удержанию.", "📊 обычно добирает слабо.", "✅ похожие дни чаще ещё растут.", "⚠️ сильный рост здесь по истории встречается редко.", "⚠️ по истории день иногда тянется сильнее."})


if __name__ == "__main__":
    unittest.main()
