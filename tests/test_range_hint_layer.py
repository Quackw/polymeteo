import unittest

from forecast.project_range_hint import build_range_hint, build_range_hint_rows
from evidence.project_temperature_truth import build_temperature_truth_contract_from_parts


class RangeHintLayerTests(unittest.TestCase):
    def test_soft_rise_generation(self):
        hint = build_range_hint(
            proxy_max_c=15.0,
            forecast_max_c=16.6,
            market_reference_max_c=None,
            next_level_c=16.0,
            truth_status="market_confirmed",
            alert_status="market_confirmed_max",
            decision_ladder="market_confirmed",
            confidence=79,
            temperature_phase="afternoon_build",
        )

        self.assertEqual(hint["range_state"], "soft_rise")
        self.assertIn("рост ограничен", hint["range_hint"])

    def test_flat_closeout_generation(self):
        hint = build_range_hint(
            proxy_max_c=19.0,
            forecast_max_c=19.2,
            market_reference_max_c=19.0,
            truth_status="pending_confirmation",
            alert_status="pending_settlement_confirmation",
            decision_ladder="confirmed",
            confidence=67,
            temperature_phase="closing_day",
        )

        self.assertEqual(hint["range_state"], "flat")
        self.assertEqual(hint["range_hint"], "Диапазон: сценарий тянет к удержанию, а не к ускорению.")

    def test_source_mismatch_stays_neutral(self):
        hint = build_range_hint(
            proxy_max_c=19.0,
            forecast_max_c=21.0,
            market_reference_max_c=18.0,
            truth_status="blocked_by_source_mismatch",
            alert_status="pending_settlement_confirmation",
            decision_ladder="blocked_by_source_mismatch",
            confidence=82,
            temperature_phase="afternoon_build",
        )

        self.assertEqual(hint["range_state"], "neutral")
        self.assertIn("источники спорят", hint["range_hint"])

    def test_display_only_mode_stays_neutral_until_confirmation(self):
        hint = build_range_hint(
            proxy_max_c=17.0,
            forecast_max_c=19.2,
            market_reference_max_c=17.0,
            truth_status="display_only",
            alert_status="proxy_observation_only",
            decision_ladder="candidate",
            confidence=68,
            temperature_phase="afternoon_build",
        )

        self.assertEqual(hint["range_state"], "neutral")
        self.assertIn("без подтверждения", hint["range_hint"])

    def test_truth_contract_is_not_changed_by_range_hint(self):
        before = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=17.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="wu_source_open_day",
            settlement_source_finalized=False,
            current_temp_c=14.0,
            confidence=78,
        )
        _ = build_range_hint(
            proxy_max_c=17.0,
            forecast_max_c=18.1,
            market_reference_max_c=16.0,
            truth_status=before["truth_status"],
            alert_status=before["alert_status"],
            decision_ladder=before["decision_ladder"],
            confidence=78,
            temperature_phase="afternoon_build",
        )
        after = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=17.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="wu_source_open_day",
            settlement_source_finalized=False,
            current_temp_c=14.0,
            confidence=78,
        )

        self.assertEqual(before, after)
        self.assertEqual(after["truth_status"], "blocked_by_source_mismatch")

    def test_range_hint_rows_builder(self):
        rows = build_range_hint_rows(
            {
                "cities": [
                    {
                        "icao": "LLBG",
                        "name": "Tel Aviv",
                        "day_max": 29.1,
                        "predicted_max": 30.2,
                        "market_reference_max_c": 29.1,
                        "next_level_target_c": 30.0,
                        "temperature_truth_contract_status": "market_confirmed",
                        "temperature_alert_status": "market_confirmed_max",
                        "temperature_decision_ladder": "market_confirmed",
                        "confidence": 74,
                        "temperature_phase": "afternoon_build",
                    }
                ]
            }
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["range_state"], "soft_rise")
        self.assertIn("Диапазон:", rows[0]["range_hint"])


if __name__ == "__main__":
    unittest.main()
