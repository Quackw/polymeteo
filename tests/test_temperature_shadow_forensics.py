import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_temperature_shadow_forensics import (  # noqa: E402
    build_row_diffs,
    floor_override_triggered,
    select_focus_dates,
)


class TemperatureShadowForensicsTests(unittest.TestCase):
    def test_floor_override_detects_upward_override_to_observed_floor(self):
        baseline = {"predictedmax_adjusted": 18.8}
        shadow = {"predictedmax_adjusted": 21.0, "observed_floor": 21.0}
        self.assertTrue(floor_override_triggered(baseline, shadow))

        shadow_no_override = {"predictedmax_adjusted": 18.35, "observed_floor": 21.0}
        self.assertFalse(floor_override_triggered(baseline, shadow_no_override))

    def test_build_row_diffs_marks_floor_override_and_delta(self):
        baseline_rows = [
            {
                "icao": "LTAC",
                "localdate": "2026-04-17",
                "predictedmax_adjusted": 20.0,
                "forecast_error": -0.5,
                "contract_hit": False,
                "confidence_bucket_adjusted": "75+",
                "selected_signal_contract": "20",
                "selected_signal_hit": False,
            }
        ]
        shadow_rows = [
            {
                "icao": "LTAC",
                "localdate": "2026-04-17",
                "eval_date": "2026-04-17",
                "city": "Ankara",
                "realmax": 19.0,
                "predictedmax_adjusted": 21.0,
                "observed_floor": 21.0,
                "forecast_error": -2.0,
                "contract_hit": False,
                "confidence_bucket_adjusted": "55-64",
                "boundary_risk_status": "high",
                "nowcast_status": "high",
                "consensus_status": "soft_confirmed",
                "freshness_bucket": "aging",
                "peak_regime": "past_peak_or_locked",
                "forecast_vs_model_avg": 1.2,
                "forecast_headroom": 2.1,
                "selected_signal_contract": "19",
                "selected_signal_hit": True,
            }
        ]
        diffs = build_row_diffs(baseline_rows, shadow_rows)
        self.assertEqual(len(diffs), 1)
        self.assertTrue(diffs[0]["floor_override_triggered"])
        self.assertAlmostEqual(diffs[0]["delta_abs_error"], 1.5, places=6)

    def test_select_focus_dates_picks_worst_average_delta(self):
        row_diffs = [
            {"eval_date": "2026-04-17", "delta_abs_error": 1.0},
            {"eval_date": "2026-04-17", "delta_abs_error": 2.0},
            {"eval_date": "2026-04-18", "delta_abs_error": 0.5},
            {"eval_date": "2026-04-18", "delta_abs_error": 0.6},
            {"eval_date": "2026-04-19", "delta_abs_error": 0.1},
        ]
        self.assertEqual(select_focus_dates(row_diffs, top_n=2), ["2026-04-17", "2026-04-18"])


if __name__ == "__main__":
    unittest.main()
