import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_city_decision_grade import (  # noqa: E402
    bootstrap_ci,
    ci_string,
    promotion_eligibility,
    raw_vs_robust_conflict,
    sample_note,
    statistical_reliability,
    trust_level,
    wilson_interval,
)


class CityDecisionGradeTests(unittest.TestCase):
    def test_bootstrap_ci_returns_none_for_tiny_sample(self):
        low, high = bootstrap_ci([0.2], lambda xs: sum(xs) / len(xs))
        self.assertIsNone(low)
        self.assertIsNone(high)

    def test_wilson_interval_contains_observed_rate(self):
        low, high = wilson_interval(3, 5)
        self.assertIsNotNone(low)
        self.assertIsNotNone(high)
        self.assertLessEqual(low, 0.6)
        self.assertGreaterEqual(high, 0.6)

    def test_trust_level_high_requires_enough_data_and_reasonable_uncertainty(self):
        status = trust_level(
            {
                "station_day_n": 5,
                "sample_adequacy_score": 90.0,
                "stability_score": 70.0,
                "confidence_score": 70.0,
                "statistical_reliability": "high",
                "mae_ci_width": 0.40,
                "hit_rate_ci_width": 0.30,
            }
        )
        self.assertEqual(status, "high")

    def test_statistical_reliability_low_for_small_sample(self):
        status, reason = statistical_reliability({"station_day_n": 2, "mae_ci_width": 0.2, "hit_rate_ci_width": 0.2})
        self.assertEqual(status, "low")
        self.assertIn("sample", reason)

    def test_raw_vs_robust_conflict_flags_pretty_but_fragile_profile(self):
        conflict, reason = raw_vs_robust_conflict(
            {
                "quality_score": 90.0,
                "stability_score": 35.0,
                "confidence_score": 70.0,
                "sample_adequacy_score": 40.0,
                "regime_change_warning": "",
            }
        )
        self.assertTrue(conflict)
        self.assertIn("raw quality", reason)

    def test_promotion_eligibility_needs_history_for_small_sample(self):
        status, reason = promotion_eligibility(
            {
                "station_day_n": 2,
                "trust_level": "low",
                "contract_hit_rate": 1.0,
                "mae": 0.0,
                "bias": 0.0,
                "overforecast_share": 0.0,
                "confidence_action": "keep",
                "daily_stability_status": "insufficient_data",
                "promotability_status": "not_promotable_yet",
                "signal_status": "roughly_equal",
                "regime_change_warning": "",
            }
        )
        self.assertEqual(status, "need more history")
        self.assertIn("history", reason)

    def test_promotion_eligibility_requires_gate_for_major_issue(self):
        status, reason = promotion_eligibility(
            {
                "station_day_n": 5,
                "trust_level": "medium",
                "contract_hit_rate": 0.55,
                "mae": 0.50,
                "bias": -0.50,
                "overforecast_share": 0.80,
                "confidence_action": "cap",
                "daily_stability_status": "fragile",
                "promotability_status": "needs_gating",
                "signal_status": "last_better",
                "regime_change_warning": "late-day / locked regime remains weakest",
            }
        )
        self.assertEqual(status, "separate gate required")
        self.assertIn("локаль", reason)

    def test_sample_note_marks_two_rows_as_low_sample(self):
        self.assertIn("low sample", sample_note(2))
        self.assertEqual(ci_string(None, None), "approx unavailable")


if __name__ == "__main__":
    unittest.main()
