import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_city_rollout_priority import (  # noqa: E402
    cannot_prove_alone,
    classify_bucket,
    confidence_level,
    risk_level,
    special_correction,
)


class CityRolloutPriorityTests(unittest.TestCase):
    def test_ready_bucket_requires_reasonable_quality_and_no_confidence_break(self):
        conf = {"recommendation": "keep"}
        quality = {
            "station_day_n": "5",
            "contract_hit_rate": "0.60",
            "mae": "0.20",
            "bias": "-0.20",
            "promotability_status": "needs_gating",
            "stability_status": "mixed",
            "confidence_status": "insufficient_data",
        }
        typology = {"policy_gating_candidate": "False", "dominant_error_type": "noisy_but_unbiased"}
        self.assertEqual(classify_bucket(conf, quality, typology), "ready")

    def test_hold_bucket_for_hard_confidence_issue(self):
        conf = {"recommendation": "cap"}
        quality = {
            "station_day_n": "5",
            "contract_hit_rate": "1.0",
            "mae": "0.24",
            "bias": "-0.24",
            "promotability_status": "needs_gating",
            "stability_status": "unstable",
            "confidence_status": "miscalibrated",
        }
        typology = {"policy_gating_candidate": "True", "dominant_error_type": "high_confidence_overclaim"}
        self.assertEqual(classify_bucket(conf, quality, typology), "hold")

    def test_caution_bucket_for_late_day_city_with_keep_confidence(self):
        conf = {"recommendation": "keep"}
        quality = {
            "station_day_n": "3",
            "contract_hit_rate": "1.0",
            "mae": "0.50",
            "bias": "-0.50",
            "promotability_status": "needs_gating",
            "stability_status": "unstable",
            "confidence_status": "insufficient_data",
        }
        typology = {"policy_gating_candidate": "True", "dominant_error_type": "late_day_deterioration"}
        self.assertEqual(classify_bucket(conf, quality, typology), "caution")

    def test_confidence_and_risk_levels(self):
        conf = {"recommendation": "shrink"}
        quality = {
            "station_day_n": "5",
            "contract_hit_rate": "0.60",
            "promotability_status": "needs_gating",
            "stability_status": "unstable",
            "confidence_status": "insufficient_data",
        }
        typology = {"policy_gating_candidate": "False"}
        self.assertEqual(confidence_level(conf, quality), "guarded")
        self.assertEqual(risk_level(conf, quality, typology), "medium")

    def test_special_correction_and_not_proof_alone(self):
        conf = {"recommendation": "rebucket"}
        quality = {
            "station_day_n": "5",
            "promotability_status": "needs_gating",
        }
        typology = {"dominant_error_type": "late_day_deterioration"}
        self.assertEqual(special_correction(conf, typology), "confidence_rebucket")
        self.assertTrue(cannot_prove_alone(conf, quality, typology))


if __name__ == "__main__":
    unittest.main()
