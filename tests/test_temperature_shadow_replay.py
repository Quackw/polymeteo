import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_temperature_calibration_backtest import CalibrationProfile  # noqa: E402
from scripts.polymeteo_temperature_shadow_replay import (  # noqa: E402
    SHADOW_VARIANT,
    build_overall_row,
    transform_baseline_row,
    transform_shadow_row,
)


class TemperatureShadowReplayTests(unittest.TestCase):
    def test_shadow_row_uses_penalty_cap_and_last_signal_without_station_correction(self):
        profile = CalibrationProfile(
            overall_bias=-0.5,
            station_corrections={"LTAC": 0.3},
            high_confidence_miscalibrated=True,
            train_rows=10,
            train_days=3,
        )
        row = {
            "icao": "LTAC",
            "realmax": 24.0,
            "predictedmax": 24.6,
            "actual_contract": "24",
            "confidence": 80,
            "forecast_vs_model_avg": 1.2,
            "boundary_risk_status": "high",
            "nowcast_status": "high",
            "consensus_status": "local_hotspot",
            "freshness_bucket": "aging",
            "peak_regime": "past_peak_or_locked",
            "forecast_headroom": 2.2,
            "observed_floor": 24.0,
            "model_avg": 23.0,
            "metar_temp": 24.0,
            "last_signal_contract": "24",
            "last_signal_edge_pct": 0.08,
            "best_signal_contract": "25",
            "best_signal_edge_pct": 0.14,
        }
        thresholds = {"LTAC": [22.5, 23.5, 24.5, 25.5]}
        transformed = transform_shadow_row(row, profile, thresholds)
        self.assertEqual(transformed["variant"], SHADOW_VARIANT)
        self.assertLess(transformed["predictedmax_adjusted"], 24.6)
        self.assertGreaterEqual(transformed["predictedmax_adjusted"], 24.15)
        self.assertEqual(transformed["confidence_adjusted"], 64.0)
        self.assertEqual(transformed["confidence_bucket_adjusted"], "55-64")
        self.assertEqual(transformed["selected_signal_contract"], "24")
        self.assertEqual(transformed["selected_signal_source"], "last")

    def test_baseline_row_keeps_existing_prediction_and_best_signal_selection(self):
        row = {
            "predictedmax": 20.5,
            "forecast_error": -0.2,
            "contract_hit": True,
            "confidence": 62,
            "confidence_bucket": "55-64",
            "predicted_contract_actual_schema": "20",
            "actual_contract": "20",
            "best_signal_contract": "20",
            "best_signal_edge_pct": 0.11,
            "last_signal_contract": "19",
            "last_signal_edge_pct": 0.04,
        }
        transformed = transform_baseline_row(row, {})
        self.assertEqual(transformed["predictedmax_adjusted"], 20.5)
        self.assertEqual(transformed["selected_signal_contract"], "20")
        self.assertEqual(transformed["selected_signal_source"], "best")
        self.assertTrue(transformed["selected_signal_hit"])

    def test_overall_row_marks_high_confidence_capped_away(self):
        rows = [
            {
                "forecast_error": -0.2,
                "error": -0.2,
                "contract_hit": True,
                "confidence_bucket_adjusted": "55-64",
                "selected_signal_hit": True,
                "selected_signal_edge_pct": 0.08,
            },
            {
                "forecast_error": 0.0,
                "error": 0.0,
                "contract_hit": True,
                "confidence_bucket_adjusted": "55-64",
                "selected_signal_hit": False,
                "selected_signal_edge_pct": 0.03,
            },
        ]
        overall = build_overall_row(SHADOW_VARIANT, rows, baseline_signal_hit_rate=0.25)
        self.assertEqual(overall["high_confidence_status"], "75+ capped away")
        self.assertEqual(overall["selected_signal_n"], 2)


if __name__ == "__main__":
    unittest.main()
