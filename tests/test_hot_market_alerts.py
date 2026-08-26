import unittest

from trading.project_hot_market_alerts import (
    build_hot_market_rows,
    build_hot_market_signal,
    should_emit_preconfirmation_alert,
)


class HotMarketAlertTests(unittest.TestCase):
    def test_near_threshold_city_enters_hot_prealert_mode(self):
        signal = build_hot_market_signal(
            current_temp_c=15.7,
            day_max_c=15.8,
            forecast_max_c=16.4,
            market_reference_max_c=15.8,
            next_level_c=16.0,
            boundary_margin=0.12,
            edge_pct=0.11,
            market_prob=0.47,
            confidence=78,
            truth_status="display_only",
            alert_status="proxy_observation_only",
            decision_ladder="candidate",
            temperature_phase="before_peak",
            hours_to_peak=1.4,
            odds_status="live_quotes",
            local_hour=13.2,
        )
        self.assertEqual(signal["pre_alert_state"], "likely_flip_soon")
        self.assertEqual(signal["routing_state"], "pre-alert")
        self.assertEqual(signal["hot_market_tier"], "hot")
        self.assertEqual(signal["poll_interval_sec"], 15)
        self.assertTrue(signal["watch_window_active"])
        self.assertEqual(signal["threshold_pressure_band"], "high")

    def test_pending_settlement_confirmation_stays_pending_not_prealert(self):
        signal = build_hot_market_signal(
            current_temp_c=15.0,
            day_max_c=15.0,
            forecast_max_c=16.0,
            market_reference_max_c=16.0,
            next_level_c=16.0,
            boundary_margin=0.08,
            edge_pct=0.14,
            market_prob=0.49,
            confidence=74,
            truth_status="pending_confirmation",
            alert_status="pending_settlement_confirmation",
            decision_ladder="confirmed",
            temperature_phase="near_peak",
            hours_to_peak=0.9,
            odds_status="live_quotes",
            local_hour=12.8,
        )
        self.assertEqual(signal["routing_state"], "pending_confirmation")
        self.assertEqual(signal["pre_alert_state"], "none")
        self.assertEqual(signal["hot_market_tier"], "hot")

    def test_forecast_gap_watch_arms_warm_watch_without_prealert(self):
        signal = build_hot_market_signal(
            current_temp_c=6.0,
            day_max_c=8.0,
            forecast_max_c=18.3,
            market_reference_max_c=8.0,
            next_level_c=9.0,
            boundary_margin=None,
            edge_pct=None,
            market_prob=None,
            confidence=62,
            truth_status="display_only",
            alert_status="proxy_observation_only",
            decision_ladder="candidate",
            temperature_phase="before_peak",
            hours_to_peak=4.0,
            odds_status="live_quotes",
            local_hour=8.5,
        )
        self.assertEqual(signal["routing_state"], "watch")
        self.assertEqual(signal["hot_market_tier"], "warm")
        self.assertEqual(signal["pre_alert_state"], "none")
        self.assertIn("forecast_gap_watch", signal["reasons"])

    def test_blocked_mismatch_never_becomes_confirmed(self):
        signal = build_hot_market_signal(
            current_temp_c=17.0,
            day_max_c=17.0,
            forecast_max_c=17.4,
            market_reference_max_c=16.0,
            next_level_c=17.0,
            boundary_margin=0.02,
            edge_pct=0.18,
            market_prob=0.52,
            confidence=81,
            truth_status="blocked_by_source_mismatch",
            alert_status="pending_settlement_confirmation",
            decision_ladder="blocked_by_source_mismatch",
            temperature_phase="before_peak",
            hours_to_peak=1.1,
            resolution_guard_blocked=True,
            resolution_guard_reason="source mismatch",
            odds_status="live_quotes",
            local_hour=12.4,
        )
        self.assertEqual(signal["routing_state"], "stale/blocked")
        self.assertEqual(signal["pre_alert_state"], "none")
        self.assertNotEqual(signal["routing_state"], "market_confirmed_max")
        self.assertFalse(signal["watch_window_active"])

    def test_prealert_does_not_fire_on_empty_initial_seed(self):
        signal = build_hot_market_signal(
            current_temp_c=15.7,
            day_max_c=15.8,
            forecast_max_c=16.4,
            market_reference_max_c=15.8,
            next_level_c=16.0,
            boundary_margin=0.12,
            edge_pct=0.11,
            market_prob=0.47,
            confidence=78,
            truth_status="display_only",
            alert_status="proxy_observation_only",
            decision_ladder="candidate",
            temperature_phase="before_peak",
            hours_to_peak=1.4,
            odds_status="live_quotes",
            local_hour=13.2,
        )
        self.assertFalse(should_emit_preconfirmation_alert(None, None, signal))
        self.assertTrue(should_emit_preconfirmation_alert(None, "none", signal))

    def test_fast_temp_rate_enters_watch_window_before_immediate_threshold(self):
        signal = build_hot_market_signal(
            current_temp_c=15.1,
            day_max_c=15.3,
            forecast_max_c=16.1,
            market_reference_max_c=15.3,
            next_level_c=16.0,
            boundary_margin=0.22,
            edge_pct=0.04,
            market_prob=0.43,
            confidence=76,
            truth_status="display_only",
            alert_status="proxy_observation_only",
            decision_ladder="candidate",
            temperature_phase="before_peak",
            hours_to_peak=2.4,
            odds_status="live_quotes",
            local_hour=11.6,
            temp_history=[
                ("11:00", 14.6),
                ("11:05", 14.7),
                ("11:10", 14.8),
                ("11:15", 14.9),
                ("11:20", 15.0),
                ("11:25", 15.1),
            ],
        )
        self.assertEqual(signal["pre_alert_state"], "approaching_max")
        self.assertEqual(signal["routing_state"], "pre-alert")
        self.assertTrue(signal["watch_window_active"])
        self.assertEqual(signal["watch_window_reason"], "pressure_and_temp_rate")
        self.assertGreaterEqual(signal["threshold_pressure_score"], 50.0)
        self.assertEqual(signal["hot_market_tier"], "warm")

    def test_low_confidence_watch_window_stays_internal_without_prealert(self):
        signal = build_hot_market_signal(
            current_temp_c=15.2,
            day_max_c=15.3,
            forecast_max_c=16.1,
            market_reference_max_c=15.3,
            next_level_c=16.0,
            boundary_margin=0.18,
            edge_pct=0.1,
            market_prob=0.44,
            confidence=54,
            truth_status="display_only",
            alert_status="proxy_observation_only",
            decision_ladder="candidate",
            temperature_phase="before_peak",
            hours_to_peak=2.5,
            odds_status="live_quotes",
            local_hour=11.8,
            temp_history=[
                ("11:00", 14.8),
                ("11:05", 14.8),
                ("11:10", 14.9),
                ("11:15", 15.0),
                ("11:20", 15.1),
                ("11:25", 15.2),
            ],
        )
        self.assertTrue(signal["watch_window_active"])
        self.assertEqual(signal["routing_state"], "watch")
        self.assertEqual(signal["pre_alert_state"], "none")
        self.assertEqual(signal["confidence_band"], "low")

    def test_hot_market_rows_sort_hot_before_warm(self):
        rows = build_hot_market_rows(
            {
                "cities": [
                    {
                        "icao": "UUWW",
                        "name": "Moscow",
                        "current_temp": 10.0,
                        "day_max": 10.4,
                        "predicted_max": 10.7,
                        "market_reference_max_c": 10.4,
                        "next_level_target_c": 11.0,
                        "boundary_margin": 0.5,
                        "edge_pct": 0.02,
                        "market_prob": 0.62,
                        "confidence": 66,
                        "temperature_truth_contract_status": "market_confirmed",
                        "temperature_alert_status": "market_confirmed_max",
                        "temperature_decision_ladder": "market_confirmed",
                        "temperature_phase": "closing_day",
                        "odds_status": "live_quotes",
                    },
                    {
                        "icao": "LTFM",
                        "name": "Istanbul",
                        "current_temp": 15.7,
                        "day_max": 15.8,
                        "predicted_max": 16.4,
                        "market_reference_max_c": 15.8,
                        "next_level_target_c": 16.0,
                        "boundary_margin": 0.12,
                        "edge_pct": 0.11,
                        "market_prob": 0.47,
                        "confidence": 78,
                        "hot_market_short_temp_rate_c_per_h": 0.8,
                        "temperature_truth_contract_status": "display_only",
                        "temperature_alert_status": "proxy_observation_only",
                        "temperature_decision_ladder": "candidate",
                        "temperature_phase": "before_peak",
                        "odds_status": "live_quotes",
                    },
                ]
            }
        )
        self.assertEqual(rows[0]["icao"], "LTFM")
        self.assertEqual(rows[0]["hot_market_tier"], "hot")
        self.assertIn("pressure_", rows[0]["reasons"])


if __name__ == "__main__":
    unittest.main()
