import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_temperature_calibration_analysis import (  # noqa: E402
    build_signal_audit,
    calibration_metrics,
    confidence_bucket,
    forecast_uplift_bucket,
    headroom_bucket,
    hours_to_peak_bucket,
    parse_local_hour,
)


class TemperatureCalibrationAnalysisTests(unittest.TestCase):
    def test_time_and_headroom_buckets_are_stable(self):
        self.assertEqual(parse_local_hour("03:30"), 3.5)
        self.assertIsNone(parse_local_hour(None))

        self.assertEqual(hours_to_peak_bucket(4.0), ">3h_before_peak")
        self.assertEqual(hours_to_peak_bucket(2.0), "1-3h_before_peak")
        self.assertEqual(hours_to_peak_bucket(0.0), "peak_window")
        self.assertEqual(hours_to_peak_bucket(-2.0), "1-3h_after_peak")
        self.assertEqual(hours_to_peak_bucket(-4.0), ">3h_after_peak")

        self.assertEqual(headroom_bucket(0.3), "<=0.5C")
        self.assertEqual(headroom_bucket(0.8), "0.5-1.0C")
        self.assertEqual(headroom_bucket(1.4), "1.0-2.0C")
        self.assertEqual(headroom_bucket(2.4), ">2.0C")

        self.assertEqual(forecast_uplift_bucket(-0.2), "<=0.0C")
        self.assertEqual(forecast_uplift_bucket(0.3), "0.0-0.5C")
        self.assertEqual(forecast_uplift_bucket(0.8), "0.5-1.0C")
        self.assertEqual(forecast_uplift_bucket(1.3), ">1.0C")

    def test_confidence_bucket_matches_targeted_walk_forward_contract(self):
        self.assertEqual(confidence_bucket(None), "unknown")
        self.assertEqual(confidence_bucket(54.9), "<55")
        self.assertEqual(confidence_bucket(55), "55-64")
        self.assertEqual(confidence_bucket(64.9), "55-64")
        self.assertEqual(confidence_bucket(65), "65-74")
        self.assertEqual(confidence_bucket(74.9), "65-74")
        self.assertEqual(confidence_bucket(75), "75+")

    def test_calibration_metrics_capture_overforecast_and_hit_rate(self):
        rows = [
            {"forecast_error": -1.0, "contract_hit": False, "confidence": 80, "model_range": 1.5, "forecast_headroom": 1.2},
            {"forecast_error": 0.0, "contract_hit": True, "confidence": 60, "model_range": 0.8, "forecast_headroom": 0.2},
            {"forecast_error": -0.5, "contract_hit": True, "confidence": 55, "model_range": 1.0, "forecast_headroom": 0.6},
        ]
        metrics = calibration_metrics(rows)
        self.assertEqual(metrics["n"], 3)
        self.assertAlmostEqual(metrics["mae"], (1.0 + 0.0 + 0.5) / 3, places=6)
        self.assertAlmostEqual(metrics["bias"], (-1.5) / 3, places=6)
        self.assertAlmostEqual(metrics["contract_hit_rate"], 2 / 3, places=6)
        self.assertAlmostEqual(metrics["overforecast_share"], 2 / 3, places=6)

    def test_signal_audit_detects_when_last_beats_best(self):
        rows = [
            {
                "actual_contract": "20",
                "last_signal_contract": "20",
                "best_signal_contract": "21",
                "last_signal_edge_pct": 0.12,
                "best_signal_edge_pct": 0.18,
                "boundary_risk_status": "high",
                "nowcast_status": "medium",
                "consensus_status": "mixed",
                "peak_regime": "past_peak_or_locked",
                "hours_to_peak_bucket": "1-3h_after_peak",
                "lastsignal": '{"timestamp_utc":"16:30"}',
                "bestsignal": '{"timestamp_utc":"13:00"}',
            },
            {
                "actual_contract": "18",
                "last_signal_contract": "18",
                "best_signal_contract": "18",
                "last_signal_edge_pct": 0.08,
                "best_signal_edge_pct": 0.08,
                "boundary_risk_status": "low",
                "nowcast_status": "low",
                "consensus_status": "soft_confirmed",
                "peak_regime": "pre_peak",
                "hours_to_peak_bucket": "1-3h_before_peak",
                "lastsignal": '{"timestamp_utc":"10:00"}',
                "bestsignal": '{"timestamp_utc":"10:00"}',
            },
        ]
        audit = build_signal_audit(rows)
        self.assertEqual(audit["n"], 2)
        self.assertAlmostEqual(audit["last_hit_rate"], 1.0, places=6)
        self.assertAlmostEqual(audit["best_hit_rate"], 0.5, places=6)
        self.assertEqual(audit["last_beats_best_n"], 1)
        self.assertEqual(audit["best_higher_edge_but_worse_n"], 1)


if __name__ == "__main__":
    unittest.main()
