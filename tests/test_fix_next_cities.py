import csv
import tempfile
import unittest
from pathlib import Path

from legacy.project_fix_next_cities import (
    build_fix_next_transition_diagnostic,
    render_fix_next_cities_evidence,
    render_fix_next_city_actions,
    render_fix_next_city_transitions,
    write_fix_next_city_latency_csv,
)


class FixNextCitiesTests(unittest.TestCase):
    def test_eglc_candidate_trace_marks_unverified_watch_gap(self):
        diagnostic = build_fix_next_transition_diagnostic(
            {
                "icao": "EGLC",
                "temperature_truth_contract_status": "display_only",
                "temperature_alert_status": "proxy_observation_only",
                "temperature_decision_ladder": "candidate",
                "settlement_verification_state": "needs_verification",
                "temperature_source_divergence_status": "aligned",
                "hot_alert_state": "idle",
                "pre_alert_state": "none",
                "hot_market_watch_window_active": False,
                "pre_alert_next_gap_c": 1.0,
                "pre_alert_forecast_upside_c": 10.3,
                "resolution_guard_blocked": False,
            }
        )
        self.assertEqual(diagnostic["transition_trace_state"], "candidate")
        self.assertEqual(diagnostic["transition_loss_reason"], "watch_window_not_entered_under_unverified_settlement")
        self.assertEqual(diagnostic["transition_expected_next_state"], "watch")
        self.assertFalse(diagnostic["confirmed_alert_expected"])

    def test_rjtt_blocked_trace_marks_source_mismatch(self):
        diagnostic = build_fix_next_transition_diagnostic(
            {
                "icao": "RJTT",
                "temperature_truth_contract_status": "pending_confirmation",
                "temperature_alert_status": "pending_settlement_confirmation",
                "temperature_decision_ladder": "confirmed",
                "settlement_verification_state": "mismatch_detected",
                "settlement_mismatch_detected": True,
                "temperature_source_divergence_status": "settlement_above_proxy",
                "hot_alert_state": "stale/blocked",
                "pre_alert_state": "none",
                "hot_market_watch_window_active": False,
                "pre_alert_next_gap_c": 2.0,
                "pre_alert_forecast_upside_c": -1.0,
                "resolution_guard_blocked": True,
            }
        )
        self.assertEqual(diagnostic["transition_trace_state"], "blocked")
        self.assertEqual(diagnostic["transition_loss_reason"], "blocked_by_source_mismatch")
        self.assertEqual(diagnostic["transition_expected_next_state"], "none")

    def test_fix_next_renderers_and_csv_write(self):
        rows = [
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "first_truth_shift_utc": "2026-04-24T03:39:09+00:00",
                "first_detected_state_utc": "2026-04-24T03:54:09+00:00",
                "first_pre_alert_utc": "2026-04-24T00:09:09+00:00",
                "first_pending_alert_utc": "",
                "first_confirmed_alert_utc": "",
                "lag_start_stage": "eligible_alert",
                "transition_loss_reason": "settlement_unverified_no_transition",
                "transition_trace_state": "candidate",
                "transition_expected_next_state": "watch",
                "action_recommendation": "fix next",
                "action_summary": "Keep gate and restore tracing.",
                "local_date": "2026-04-24",
                "first_eligible_alert_utc": "2026-04-24T00:09:09+00:00",
                "lag_to_detection_min": 15.0,
                "lag_to_eligible_alert_min": -210.0,
                "lag_to_confirmed_alert_min": "",
                "current_truth_status": "display_only",
                "current_alert_status": "proxy_observation_only",
                "current_hot_alert_state": "stale/blocked",
                "settlement_verification_state": "needs_verification",
                "divergence_status": "aligned",
                "pending_alert_expected": False,
                "confirmed_alert_expected": False,
                "support_noise_score": 4,
            }
        ]
        self.assertIn("Shanghai", render_fix_next_cities_evidence(rows))
        self.assertIn("eligible_alert", render_fix_next_city_transitions(rows))
        self.assertIn("fix next", render_fix_next_city_actions(rows))

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "fix_next_city_latency.csv"
            write_fix_next_city_latency_csv(path, rows)
            with path.open(encoding="utf-8", newline="") as fh:
                parsed = list(csv.DictReader(fh))
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["icao"], "ZSPD")


if __name__ == "__main__":
    unittest.main()
