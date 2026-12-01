import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_city_promotion_engine import (  # noqa: E402
    build_city_promotion_outputs,
    evaluate_city_promotion,
)


def _base_evidence():
    return {
        "city_status": {},
        "temperature": {},
        "nightly": {},
        "active": {},
        "source_reliability": {},
        "backtest_dashboard": {},
        "backtest_promotion": {},
    }


class CityPromotionEngineTests(unittest.TestCase):
    def test_ready_requires_all_dimensions_and_unblocked_global_gate(self):
        evidence = _base_evidence()
        evidence["temperature"]["LLBG"] = {"icao": "LLBG", "city": "Tel Aviv", "classification": "safe", "source_divergence_status": "aligned"}
        evidence["active"]["LLBG"] = {
            "icao": "LLBG",
            "city": "Tel Aviv",
            "current_truth_status": "market_confirmed",
            "divergence_status": "aligned",
            "alert_timing_severity": "low",
            "support_noise_severity": "low",
            "settlement_verification_label": "primary-ready",
        }
        evidence["source_reliability"]["LLBG"] = {
            "icao": "LLBG",
            "evidence_status": "verified",
            "usable_verified_sample_size": "12",
            "reliability_bucket": "medium",
            "reliability_score": "0.72",
            "weak_sample_flag": "False",
        }
        evidence["backtest_dashboard"]["LLBG"] = {"icao": "LLBG", "backtest_guard_status": "support_ready", "matched_closeout_days": "10"}
        evidence["backtest_promotion"]["LLBG"] = {
            "icao": "LLBG",
            "backtest_guard_status": "support_ready",
            "promotion_status": "promotion_candidate",
            "global_calibration_gate_status": "candidate",
        }

        row = evaluate_city_promotion("LLBG", evidence=evidence)

        self.assertEqual(row["current_status"], "ready")
        self.assertEqual(row["truth_alignment"], "pass")
        self.assertEqual(row["backtest_maturity"], "pass")

    def test_global_backtest_gate_caps_ready_at_gate(self):
        evidence = _base_evidence()
        evidence["temperature"]["UUWW"] = {"icao": "UUWW", "classification": "safe", "source_divergence_status": "aligned"}
        evidence["active"]["UUWW"] = {
            "icao": "UUWW",
            "current_truth_status": "market_confirmed",
            "divergence_status": "aligned",
            "alert_timing_severity": "low",
            "support_noise_severity": "low",
            "settlement_verification_label": "primary-ready",
        }
        evidence["source_reliability"]["UUWW"] = {
            "icao": "UUWW",
            "evidence_status": "verified",
            "usable_verified_sample_size": "12",
            "reliability_bucket": "high",
            "reliability_score": "0.8",
            "weak_sample_flag": "False",
        }
        evidence["backtest_dashboard"]["UUWW"] = {"icao": "UUWW", "backtest_guard_status": "support_ready", "matched_closeout_days": "10"}
        evidence["backtest_promotion"]["UUWW"] = {
            "icao": "UUWW",
            "backtest_guard_status": "support_ready",
            "promotion_status": "promotion_candidate",
            "global_calibration_gate_status": "blocked",
        }

        row = evaluate_city_promotion("UUWW", evidence=evidence)

        self.assertEqual(row["current_status"], "gate")
        self.assertIn("global_backtest_gate", row["blockers"])

    def test_truth_mismatch_forces_shadow_only(self):
        evidence = _base_evidence()
        evidence["temperature"]["RJTT"] = {
            "icao": "RJTT",
            "city": "Tokyo",
            "classification": "watch",
            "source_divergence_status": "settlement_above_proxy",
        }
        evidence["nightly"]["RJTT"] = {
            "icao": "RJTT",
            "alert_timing_severity": "low",
            "support_severity": "low",
            "settlement_verification_label": "needs verification",
        }
        evidence["source_reliability"]["RJTT"] = {
            "icao": "RJTT",
            "evidence_status": "verified",
            "usable_verified_sample_size": "8",
            "reliability_score": "0.6",
            "weak_sample_flag": "False",
        }
        evidence["backtest_dashboard"]["RJTT"] = {"icao": "RJTT", "backtest_guard_status": "watch_support"}

        row = evaluate_city_promotion("RJTT", evidence=evidence)

        self.assertEqual(row["current_status"], "shadow_only")
        self.assertIn("truth_mismatch", row["downgrade_triggers"])

    def test_high_support_noise_caps_city_at_watch(self):
        evidence = _base_evidence()
        evidence["temperature"]["EGLC"] = {"icao": "EGLC", "classification": "safe", "source_divergence_status": "aligned"}
        evidence["nightly"]["EGLC"] = {
            "icao": "EGLC",
            "alert_timing_severity": "low",
            "support_severity": "critical",
            "support_noise_score": "6",
            "settlement_verification_label": "primary-ready",
        }
        evidence["source_reliability"]["EGLC"] = {
            "icao": "EGLC",
            "evidence_status": "verified",
            "usable_verified_sample_size": "12",
            "reliability_bucket": "medium",
            "reliability_score": "0.7",
            "weak_sample_flag": "False",
        }
        evidence["backtest_dashboard"]["EGLC"] = {"icao": "EGLC", "backtest_guard_status": "support_ready", "matched_closeout_days": "10"}
        evidence["backtest_promotion"]["EGLC"] = {
            "icao": "EGLC",
            "backtest_guard_status": "support_ready",
            "promotion_status": "promotion_candidate",
            "global_calibration_gate_status": "candidate",
        }

        row = evaluate_city_promotion("EGLC", evidence=evidence)

        self.assertEqual(row["current_status"], "watch")
        self.assertEqual(row["support_noise"], "block")

    def test_outputs_write_all_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            outputs = build_city_promotion_outputs(root)

            self.assertTrue(Path(outputs["spec_path"]).exists())
            self.assertTrue(Path(outputs["matrix_path"]).exists())
            self.assertTrue(Path(outputs["thresholds_path"]).exists())
            self.assertTrue(Path(outputs["blockers_path"]).exists())


if __name__ == "__main__":
    unittest.main()
