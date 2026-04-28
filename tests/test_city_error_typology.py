import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_city_error_typology import (  # noqa: E402
    bias_correction_candidate,
    city_causes,
    dominant_error_type,
    late_day_flag,
    needs_policy_gating,
    regime_sign_flip_flag,
)


class CityErrorTypologyTests(unittest.TestCase):
    def test_late_day_flag_detects_post_peak_drop(self):
        city_row = {"icao": "RJTT", "worst_peak_regime": "past_peak_or_locked", "worst_hour": "18:00"}
        segment_rows = [
            {"icao": "RJTT", "scope": "intraday", "segment": "peak_regime", "segment_value": "pre_peak", "mae": 0.4},
            {"icao": "RJTT", "scope": "intraday", "segment": "peak_regime", "segment_value": "past_peak_or_locked", "mae": 1.2},
        ]
        self.assertTrue(late_day_flag(city_row, segment_rows))

    def test_regime_sign_flip_detects_bias_sign_change(self):
        rows = [
            {"icao": "LTAC", "scope": "intraday", "segment": "nowcast_status", "segment_value": "high", "n": 20, "bias": 2.0},
            {"icao": "LTAC", "scope": "intraday", "segment": "nowcast_status", "segment_value": "low", "n": 20, "bias": -2.0},
        ]
        self.assertTrue(regime_sign_flip_flag("LTAC", rows))

    def test_city_causes_include_confidence_and_signal_when_relevant(self):
        city_row = {
            "icao": "LLBG",
            "station_day_n": 5,
            "bias": -0.3,
            "overforecast_share": 0.8,
            "underforecast_share": 0.0,
            "contract_hit_rate": 1.0,
            "confidence_status": "miscalibrated",
            "signal_status": "last_better",
            "stability_status": "unstable",
            "worst_peak_regime": "past_peak_or_locked",
            "worst_hour": "18:00",
            "runtime_normal_n": 1,
            "runtime_normal_mae": 0.2,
            "runtime_degraded_n": 1,
            "runtime_degraded_mae": 0.8,
        }
        segment_rows = [
            {"icao": "LLBG", "scope": "intraday", "segment": "peak_regime", "segment_value": "pre_peak", "mae": 3.6},
            {"icao": "LLBG", "scope": "intraday", "segment": "peak_regime", "segment_value": "past_peak_or_locked", "mae": 4.5},
            {"icao": "LLBG", "scope": "intraday", "segment": "boundary_risk_status", "segment_value": "high", "n": 100, "bias": 3.2},
            {"icao": "LLBG", "scope": "intraday", "segment": "boundary_risk_status", "segment_value": "medium", "n": 20, "bias": -4.5},
        ]
        causes = city_causes(city_row, segment_rows)
        self.assertIn("high_confidence_overclaim", causes)
        self.assertIn("best_signal_weaker_than_last", causes)
        self.assertIn("time_of_day_instability", causes)
        self.assertIn("late_day_peak_locked_drop", causes)
        self.assertIn("regime_sign_flip", causes)

    def test_dominant_type_prefers_high_confidence_overclaim(self):
        city_row = {
            "icao": "LLBG",
            "station_day_n": 5,
            "bias": -0.24,
            "overforecast_share": 0.8,
            "underforecast_share": 0.0,
            "confidence_status": "miscalibrated",
            "stability_status": "unstable",
            "worst_peak_regime": "past_peak_or_locked",
            "worst_hour": "18:00",
        }
        error_type = dominant_error_type(city_row, ["high_confidence_overclaim"], [])
        self.assertEqual(error_type, "high_confidence_overclaim")

    def test_bias_correction_candidate_requires_stable_systematic_bias(self):
        row = {
            "station_day_n": 5,
            "bias": -0.5,
            "contract_hit_rate": 0.8,
            "stability_status": "mixed",
            "confidence_status": "insufficient_data",
        }
        self.assertTrue(bias_correction_candidate(row, "systematic_overforecast"))
        row["stability_status"] = "unstable"
        self.assertFalse(bias_correction_candidate(row, "systematic_overforecast"))

    def test_policy_gating_targets_regime_and_confidence_failures(self):
        row = {
            "station_day_n": 5,
            "confidence_status": "miscalibrated",
        }
        self.assertTrue(needs_policy_gating(row, "high_confidence_overclaim", ["high_confidence_overclaim"]))
        self.assertTrue(needs_policy_gating(row, "regime_sensitive_city", ["regime_sign_flip"]))
        self.assertFalse(needs_policy_gating({"station_day_n": 2, "confidence_status": "insufficient_data"}, "unstable_low_sample_city", ["low_validated_sample"]))


if __name__ == "__main__":
    unittest.main()
