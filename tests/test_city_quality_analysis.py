import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_city_quality_analysis import (  # noqa: E402
    confidence_status_for_city,
    promotability_status,
    signal_status_for_city,
    stability_for_city,
)


class CityQualityAnalysisTests(unittest.TestCase):
    def test_confidence_status_marks_high_bucket_as_adequate(self):
        rows = [
            {"confidence_bucket": "75+", "forecast_error": 0.0, "error": 0.0, "contract_hit": True},
            {"confidence_bucket": "75+", "forecast_error": -0.1, "error": -0.1, "contract_hit": True},
            {"confidence_bucket": "55-64", "forecast_error": -0.4, "error": -0.4, "contract_hit": False},
            {"confidence_bucket": "55-64", "forecast_error": -0.2, "error": -0.2, "contract_hit": True},
        ]
        overall = {"mae": 0.175, "contract_hit_rate": 0.75}
        status = confidence_status_for_city(rows, overall)
        self.assertEqual(status["status"], "adequate")
        self.assertEqual(status["high_conf_n"], 2)

    def test_confidence_status_marks_high_bucket_as_miscalibrated(self):
        rows = [
            {"confidence_bucket": "75+", "forecast_error": -1.0, "error": -1.0, "contract_hit": False},
            {"confidence_bucket": "75+", "forecast_error": -0.8, "error": -0.8, "contract_hit": False},
            {"confidence_bucket": "55-64", "forecast_error": -0.2, "error": -0.2, "contract_hit": True},
            {"confidence_bucket": "55-64", "forecast_error": -0.1, "error": -0.1, "contract_hit": True},
        ]
        overall = {"mae": 0.525, "contract_hit_rate": 0.5}
        status = confidence_status_for_city(rows, overall)
        self.assertEqual(status["status"], "miscalibrated")

    def test_signal_status_prefers_last_when_last_hits_more(self):
        rows = [
            {
                "best_signal_contract_final": "21",
                "last_signal_contract_final": "20",
                "actual_contract": "20",
                "best_signal_edge_pct_final": 0.18,
                "last_signal_edge_pct_final": 0.08,
            },
            {
                "best_signal_contract_final": "22",
                "last_signal_contract_final": "22",
                "actual_contract": "22",
                "best_signal_edge_pct_final": 0.12,
                "last_signal_edge_pct_final": 0.07,
            },
        ]
        status = signal_status_for_city(rows)
        self.assertEqual(status["status"], "last_better")
        self.assertEqual(status["signal_n"], 2)

    def test_stability_detects_hourly_instability(self):
        rows = []
        for _ in range(40):
            rows.append({"local_hour_bucket": "08:00", "forecast_error": -0.1})
            rows.append({"local_hour_bucket": "09:00", "forecast_error": 0.0})
            rows.append(
                {
                    "local_hour_bucket": "15:00",
                    "forecast_error": -3.0,
                    "hours_to_peak_bucket": "peak_window",
                    "peak_regime": "past_peak_or_locked",
                }
            )
        status = stability_for_city(rows)
        self.assertEqual(status["status"], "unstable")
        self.assertEqual(status["worst_hour"], "15:00")

    def test_promotability_flags_need_gating_for_large_bias(self):
        status, reason = promotability_status(
            {
                "station_day_n": 4,
                "contract_hit_rate": 0.75,
                "bias": -0.55,
                "overforecast_share": 0.75,
                "confidence_status": "miscalibrated",
                "stability_status": "mixed",
                "runtime_normal_mae": 0.2,
                "runtime_degraded_mae": 0.7,
            }
        )
        self.assertEqual(status, "needs_gating")
        self.assertIn("bias", reason)


if __name__ == "__main__":
    unittest.main()
