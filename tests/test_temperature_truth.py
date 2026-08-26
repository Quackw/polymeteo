import unittest

from evidence.project_temperature_truth import (
    build_temperature_safety_rows,
    build_temperature_truth_rows,
    build_temperature_divergence_alert,
    build_temperature_regression_rows,
    build_temperature_truth_contract_from_parts,
    should_emit_temperature_divergence_alert,
    temperature_truth_status,
)


class TemperatureTruthTests(unittest.TestCase):
    def test_source_lag_is_observed_in_two_paper_lanes_not_used_as_filter(self):
        contract = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=33.3,
            settlement_source_max_c=31.7,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="current_day_summary_open",
            settlement_source_finalized=False,
        )
        self.assertEqual(
            contract["source_alignment_observation"],
            "settlement_source_trailing_live_station",
        )
        self.assertEqual(
            contract["paper_comparison_lanes"],
            [
                "winner_hold_from_settlement_source",
                "source_lag_short_trade_from_real_book",
            ],
        )
        self.assertFalse(contract["source_lag_decision_influence"])
        self.assertFalse(contract["physical_pass_is_final_settlement"])

    def test_wu_proxy_above_settlement_blocks_market_truth(self):
        contract = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=17.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="wu_source_open_day",
            settlement_source_finalized=False,
            current_temp_c=11.0,
            confidence=63,
        )

        self.assertEqual(contract["decision_ladder"], "blocked_by_source_mismatch")
        self.assertEqual(contract["alert_status"], "pending_settlement_confirmation")
        self.assertFalse(contract["hard_max_alert_allowed"])
        self.assertEqual(contract["canonical_max_c"], 16.0)
        self.assertEqual(contract["source_divergence_status"], "proxy_above_settlement")
        self.assertEqual(contract["truth_status"], "blocked_by_source_mismatch")

    def test_wu_fallback_proxy_does_not_become_market_confirmed(self):
        contract = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=15.0,
            settlement_source_max_c=15.0,
            settlement_source_source="observed_day_max",
            settlement_source_status="observed_day_max",
            settlement_source_finalized=False,
            current_temp_c=11.0,
            confidence=58,
        )

        self.assertEqual(contract["decision_ladder"], "candidate")
        self.assertEqual(contract["alert_status"], "proxy_observation_only")
        self.assertFalse(contract["hard_max_alert_allowed"])
        self.assertEqual(contract["canonical_source"], "proxy_observation")
        self.assertEqual(contract["truth_status"], "display_only")

    def test_wu_finalized_summary_becomes_market_confirmed(self):
        contract = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=16.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="wu_source_finalized",
            settlement_source_finalized=True,
            current_temp_c=11.0,
            confidence=84,
        )

        self.assertEqual(contract["decision_ladder"], "market_confirmed")
        self.assertEqual(contract["alert_status"], "market_confirmed_max")
        self.assertTrue(contract["hard_max_alert_allowed"])
        self.assertEqual(contract["canonical_source"], "wu_daily_history_summary")
        self.assertEqual(contract["truth_status"], "market_confirmed")

    def test_direct_observation_city_keeps_day_max_as_market_truth(self):
        contract = build_temperature_truth_contract_from_parts(
            resolution_mode="noaa_timeseries",
            proxy_max_c=13.0,
            settlement_source_max_c=13.0,
            settlement_source_source="observed_day_max",
            settlement_source_status="observed_day_max",
            settlement_source_finalized=True,
            current_temp_c=8.0,
            confidence=72,
        )

        self.assertEqual(contract["decision_ladder"], "market_confirmed")
        self.assertEqual(contract["alert_status"], "market_confirmed_max")
        self.assertTrue(contract["hard_max_alert_allowed"])
        self.assertEqual(contract["canonical_max_c"], 13.0)
        self.assertEqual(contract["truth_status"], "market_confirmed")

    def test_wu_settlement_above_proxy_is_watch_not_safe(self):
        row = {
            "icao": "EGLC",
            "city": "London",
            "resolution_mode": "wu_daily_history_finalized",
            "proxy_max_c": 10.0,
            "settlement_source_max_c": 16.0,
            "settlement_source_status": "wu_source_open_day",
            "decision_ladder": "confirmed",
            "alert_status": "pending_settlement_confirmation",
            "source_divergence_status": "settlement_above_proxy",
            "watchlist": True,
            "reason": "settlement source already shows a higher max than proxy",
        }
        audit = build_temperature_regression_rows([row])
        self.assertEqual(audit[0]["classification"], "watch")

    def test_wu_proxy_only_open_day_requires_manual_review(self):
        row = {
            "icao": "RJTT",
            "city": "Tokyo",
            "resolution_mode": "wu_daily_history_finalized",
            "proxy_max_c": 19.0,
            "settlement_source_max_c": 19.0,
            "settlement_source_status": "row_missing",
            "decision_ladder": "candidate",
            "alert_status": "proxy_observation_only",
            "source_divergence_status": "aligned",
            "watchlist": False,
            "reason": "settlement source has not confirmed the day yet",
        }
        audit = build_temperature_regression_rows([row])
        self.assertEqual(audit[0]["classification"], "needs manual review")

    def test_divergence_alert_for_proxy_above_settlement_is_blocking_not_confirming(self):
        contract = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=17.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="current_day_summary_open",
            settlement_source_finalized=False,
            current_temp_c=11.0,
            confidence=63,
        )

        alert = build_temperature_divergence_alert(contract, proxy_max_c=17.0)
        self.assertIsNotNone(alert)
        self.assertEqual(alert["divergence_status"], "proxy_above_settlement")
        self.assertIn("нельзя считать рыночно подтверждённым", alert["status_line"])

    def test_divergence_alert_does_not_fire_on_initial_seed_state(self):
        contract = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=10.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="current_day_summary_open",
            settlement_source_finalized=False,
            current_temp_c=9.0,
            confidence=61,
        )

        alert = build_temperature_divergence_alert(contract, proxy_max_c=10.0)
        self.assertFalse(should_emit_temperature_divergence_alert(None, None, alert))
        self.assertTrue(
            should_emit_temperature_divergence_alert(
                "settlement_above_settlement|15|16|pending_settlement_confirmation|confirmed",
                "settlement_above_proxy",
                alert,
            )
        )

    def test_temperature_safety_dashboard_marks_mismatch_as_blocked(self):
        rows = [
            {
                "icao": "EGLC",
                "city": "London",
                "decision_ladder": "blocked_by_source_mismatch",
                "alert_status": "pending_settlement_confirmation",
                "source_divergence_status": "proxy_above_settlement",
                "watchlist": True,
                "reason": "proxy above settlement",
                "resolution_mode": "wu_daily_history_finalized",
                "proxy_max_c": 17.0,
                "settlement_source_max_c": 16.0,
                "confidence_band": "medium",
            }
        ]
        safety = build_temperature_safety_rows(rows)
        self.assertEqual(safety[0]["safety_status"], "blocked")

    def test_temperature_safety_dashboard_marks_proxy_only_as_manual_review(self):
        rows = [
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "decision_ladder": "candidate",
                "alert_status": "proxy_observation_only",
                "source_divergence_status": "aligned",
                "watchlist": False,
                "reason": "proxy only",
                "resolution_mode": "wu_daily_history_finalized",
                "proxy_max_c": 19.0,
                "settlement_source_max_c": 19.0,
                "confidence_band": "low",
            }
        ]
        safety = build_temperature_safety_rows(rows)
        self.assertEqual(safety[0]["safety_status"], "manual_review")

    def test_truth_status_helper_maps_pending_confirmation(self):
        self.assertEqual(
            temperature_truth_status({"decision_ladder": "confirmed", "alert_status": "pending_settlement_confirmation"}),
            "pending_confirmation",
        )

    def test_temperature_truth_rows_include_market_reference_and_truth_status(self):
        payload = {
            "cities": [
                {
                    "icao": "EGLC",
                    "name": "London",
                    "current_temp": 7.0,
                    "day_max": 9.0,
                    "market_reference_max_c": 9.0,
                    "market_reference_source": "observed_day_max",
                    "market_reference_status": "observed_day_max",
                    "market_reference_finalized": False,
                    "resolution_mode": "wu_daily_history_finalized",
                    "confidence": 62.0,
                }
            ]
        }
        rows = build_temperature_truth_rows(payload)
        self.assertEqual(rows[0]["market_reference_max_c"], 9.0)
        self.assertEqual(rows[0]["truth_status"], "display_only")

    def test_temperature_safety_rows_include_required_city_fields(self):
        rows = [
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "truth_status": "market_confirmed",
                "resolution_mode": "noaa_timeseries",
                "current_temp_c": 22.0,
                "proxy_max_c": 22.0,
                "market_reference_max_c": 22.0,
                "settlement_source_max_c": 22.0,
                "decision_ladder": "market_confirmed",
                "alert_status": "market_confirmed_max",
                "source_divergence_status": "aligned",
                "source_divergence_c": 0.0,
                "watchlist": False,
                "confidence": 71.0,
                "confidence_band": "medium",
                "reason": "direct observation is the market truth for this city",
            }
        ]
        safety = build_temperature_safety_rows(rows)[0]
        self.assertEqual(safety["status"], "market_confirmed")
        self.assertEqual(safety["safety_status"], "safe")
        self.assertEqual(safety["decision"], "market_confirmed")
        self.assertIn("canonical truth path", safety["action_taken"])
        self.assertEqual(safety["card_narrative_state"], "market_confirmed_clean")


if __name__ == "__main__":
    unittest.main()
