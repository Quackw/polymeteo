from __future__ import annotations

import unittest

from scripts.polymeteo_floor_policy_only_replay import (
    apply_floor_policy_only_candidate,
    build_gate_summary,
)
from scripts.polymeteo_temperature_calibration_backtest import CalibrationProfile


class FloorPolicyOnlyReplayTests(unittest.TestCase):
    def test_floor_override_blocked_in_late_day(self) -> None:
        row = {
            "icao": "EFHK",
            "predictedmax": 12.0,
            "realmax": 13.0,
            "actual_contract": "13",
            "confidence": 80.0,
            "confidence_bucket": "75+",
            "observed_floor": 14.0,
            "peak_regime": "past_peak_or_locked",
            "forecast_vs_model_avg": 1.2,
            "boundary_risk_status": "high",
            "nowcast_status": "medium",
            "consensus_status": "soft_confirmed",
            "freshness_bucket": "aging",
            "best_signal_contract": "13",
            "best_signal_edge_pct": 0.08,
        }
        profile = CalibrationProfile(
            overall_bias=-0.30,
            station_corrections={},
            high_confidence_miscalibrated=False,
            train_rows=10,
            train_days=3,
        )
        transformed = apply_floor_policy_only_candidate(row, profile, {"EFHK": [13.0, 14.0]})
        self.assertFalse(transformed["floor_override_triggered"])
        self.assertEqual(transformed["floor_policy_action"], "late_day_floor_blocked")
        self.assertLess(transformed["predictedmax_adjusted"], 14.0)

    def test_floor_override_can_apply_pre_peak(self) -> None:
        row = {
            "icao": "EFHK",
            "predictedmax": 12.0,
            "realmax": 13.0,
            "actual_contract": "13",
            "confidence": 60.0,
            "confidence_bucket": "55-64",
            "observed_floor": 13.5,
            "peak_regime": "pre_peak",
            "forecast_vs_model_avg": 1.2,
            "boundary_risk_status": "high",
            "nowcast_status": "medium",
            "consensus_status": "soft_confirmed",
            "freshness_bucket": "fresh",
            "best_signal_contract": "13",
            "best_signal_edge_pct": 0.08,
        }
        profile = CalibrationProfile(
            overall_bias=-0.30,
            station_corrections={},
            high_confidence_miscalibrated=False,
            train_rows=10,
            train_days=3,
        )
        transformed = apply_floor_policy_only_candidate(row, profile, {"EFHK": [13.0, 14.0]})
        self.assertTrue(transformed["floor_override_triggered"])
        self.assertEqual(transformed["floor_policy_action"], "pre_peak_floor_allowed")
        self.assertEqual(transformed["predictedmax_adjusted"], 13.5)

    def test_gate_summary_fails_on_material_degradation(self) -> None:
        baseline_rows = [
            {
                "icao": "EDDM",
                "forecast_error": -0.1,
                "error": -0.1,
                "contract_hit": True,
                "confidence_bucket_adjusted": "55-64",
                "peak_regime": "past_peak_or_locked",
                "eval_date": "2026-04-17",
            },
            {
                "icao": "EGLC",
                "forecast_error": 0.0,
                "error": 0.0,
                "contract_hit": True,
                "confidence_bucket_adjusted": "75+",
                "peak_regime": "pre_peak",
                "eval_date": "2026-04-18",
            },
        ]
        variant_rows = [
            {
                "icao": "EDDM",
                "forecast_error": -0.6,
                "error": -0.6,
                "contract_hit": False,
                "confidence_bucket_adjusted": "55-64",
                "peak_regime": "past_peak_or_locked",
                "eval_date": "2026-04-17",
                "floor_override_triggered": False,
            },
            {
                "icao": "EGLC",
                "forecast_error": -0.4,
                "error": -0.4,
                "contract_hit": False,
                "confidence_bucket_adjusted": "75+",
                "peak_regime": "pre_peak",
                "eval_date": "2026-04-18",
                "floor_override_triggered": True,
            },
        ]
        row_diffs = [
            {"delta_abs_error": 0.5, "floor_override_triggered": False},
            {"delta_abs_error": 0.4, "floor_override_triggered": True},
        ]
        fold_rows = [
            {"variant": "baseline", "eval_date": "2026-04-17", "mae": 0.1},
            {"variant": "baseline", "eval_date": "2026-04-18", "mae": 0.0},
            {"variant": "floor_policy_only", "eval_date": "2026-04-17", "mae": 0.6},
            {"variant": "floor_policy_only", "eval_date": "2026-04-18", "mae": 0.4},
        ]
        gate = build_gate_summary(baseline_rows, variant_rows, row_diffs, fold_rows)
        self.assertFalse(gate["accepted_candidate"])
        self.assertIn("material_hit_rate_loss", gate["gate_reason"])
        self.assertIn("critical_city_regression", gate["gate_reason"])


if __name__ == "__main__":
    unittest.main()
