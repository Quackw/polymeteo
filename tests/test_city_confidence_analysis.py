import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_city_confidence_analysis import (  # noqa: E402
    high_conf_regime_flags,
    monotonicity_audit,
    recommendation_for_city,
)


class CityConfidenceAnalysisTests(unittest.TestCase):
    def test_monotonicity_audit_detects_ceiling_effect(self):
        metrics = {
            "<55": {"n": 3, "mae": 0.25, "contract_hit_rate": 0.67},
            "55-64": {"n": 3, "mae": 0.18, "contract_hit_rate": 0.75},
            "75+": {"n": 3, "mae": 0.58, "contract_hit_rate": 0.60},
        }
        audit = monotonicity_audit(metrics)
        self.assertEqual(audit["status"], "hard_violation")
        self.assertTrue(audit["ceiling_effect"])

    def test_regime_flags_detect_late_day_and_degraded_high_conf(self):
        rows = [
            {"confidence_bucket": "75+", "local_hour_float": 18.0, "peak_regime": "past_peak_or_locked", "runtime_mode": "degraded"},
            {"confidence_bucket": "75+", "local_hour_float": 19.0, "peak_regime": "past_peak_or_locked", "runtime_mode": "stale"},
        ]
        flags = high_conf_regime_flags(rows)
        self.assertTrue(flags["all_high_conf_late_day"])
        self.assertTrue(flags["all_high_conf_stale_or_degraded"])

    def test_recommendation_prefers_cap_for_strong_high_conf_overclaim(self):
        city_row = {"station_day_n": 5, "confidence_status": "miscalibrated"}
        metrics = {
            "55-64": {"n": 2, "mae": 0.15, "contract_hit_rate": 1.0},
            "75+": {"n": 2, "mae": 0.30, "contract_hit_rate": 0.50},
        }
        audit = monotonicity_audit(metrics)
        flags = {"high_conf_n": 2, "all_high_conf_late_day": False, "all_high_conf_stale_or_degraded": False}
        recommendation, reason = recommendation_for_city(city_row, metrics, audit, flags)
        self.assertEqual(recommendation, "cap")
        self.assertIn("75+", reason)

    def test_recommendation_prefers_shrink_when_high_conf_only_breaks_in_late_day(self):
        city_row = {"station_day_n": 5, "confidence_status": "insufficient_data"}
        metrics = {
            "55-64": {"n": 2, "mae": 0.20, "contract_hit_rate": 1.0},
            "75+": {"n": 1, "mae": 1.00, "contract_hit_rate": 0.0},
        }
        audit = monotonicity_audit(metrics)
        flags = {"high_conf_n": 1, "all_high_conf_late_day": True, "all_high_conf_stale_or_degraded": True}
        recommendation, _ = recommendation_for_city(city_row, metrics, audit, flags)
        self.assertEqual(recommendation, "shrink")

    def test_recommendation_can_keep_when_no_high_conf_problem_visible(self):
        city_row = {"station_day_n": 5, "confidence_status": "usable_mid_only"}
        metrics = {
            "<55": {"n": 2, "mae": 0.30, "contract_hit_rate": 0.5},
            "55-64": {"n": 3, "mae": 0.20, "contract_hit_rate": 0.67},
        }
        audit = monotonicity_audit(metrics)
        flags = {"high_conf_n": 0, "all_high_conf_late_day": False, "all_high_conf_stale_or_degraded": False}
        recommendation, _ = recommendation_for_city(city_row, metrics, audit, flags)
        self.assertEqual(recommendation, "keep")


if __name__ == "__main__":
    unittest.main()
