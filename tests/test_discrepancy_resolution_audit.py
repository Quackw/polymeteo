import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_discrepancy_resolution_audit import (  # noqa: E402
    anti_circumvention_rules,
    blocked_if_floor_replay_fails,
    decision_confidence,
    disposition_from_eligibility,
    enhance_conflict_register,
    floor_case_table,
    replay_design_rows,
    primary_blocking_reason,
)


class DiscrepancyResolutionAuditTests(unittest.TestCase):
    def test_decision_confidence_weak_for_low_trust(self):
        self.assertEqual(decision_confidence({"trust_level": "low", "statistical_reliability": "medium"}), "weak")

    def test_disposition_mapping(self):
        self.assertEqual(disposition_from_eligibility({"promotion_eligibility": "ready now"}), "promote")
        self.assertEqual(disposition_from_eligibility({"promotion_eligibility": "need more history"}), "defer")
        self.assertEqual(disposition_from_eligibility({"promotion_eligibility": "separate gate required"}), "gate")

    def test_primary_blocking_reason_prefers_confidence_issue(self):
        reason = primary_blocking_reason(
            {
                "promotion_eligibility": "separate gate required",
                "confidence_action": "cap",
                "signal_status": "roughly_equal",
                "regime_change_warning": "",
                "contract_hit_rate": "1.0",
                "bias": "-0.2",
                "overforecast_share": "0.2",
            }
        )
        self.assertEqual(reason, "high-confidence miscalibration")

    def test_enhanced_conflict_register_adds_metadata(self):
        rows = enhance_conflict_register(
            [
                {
                    "area": "city_rollout",
                    "artifact_a": "a",
                    "artifact_b": "b",
                    "inconsistency": "x",
                    "correct_interpretation": "y",
                    "action": "z",
                }
            ]
        )
        self.assertEqual(rows[0]["id"], "CF-001")
        self.assertEqual(rows[0]["severity"], "high")

    def test_floor_case_table_keeps_only_triggered_cases(self):
        rows = floor_case_table(
            [
                {
                    "floor_override_triggered": "True",
                    "delta_abs_error": "1.2",
                    "eval_date": "2026-04-17",
                    "city": "Test",
                    "icao": "TEST",
                    "peak_regime": "past_peak_or_locked",
                    "boundary_risk_status": "high",
                    "consensus_status": "soft_confirmed",
                    "nowcast_status": "medium",
                    "freshness_bucket": "aging",
                    "observed_floor": "18.0",
                    "baseline_predictedmax": "16.0",
                    "shadow_predictedmax": "18.0",
                    "baseline_abs_error": "0.0",
                    "shadow_abs_error": "1.2",
                    "prediction_increased": "True",
                },
                {
                    "floor_override_triggered": "False",
                    "delta_abs_error": "0.1",
                },
            ]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["rule_suggestion"], "isolate")

    def test_anti_circumvention_rules_cover_high_confidence(self):
        rules = anti_circumvention_rules()
        self.assertTrue(any(rule["rule"] == "no high-confidence = safe assumption" for rule in rules))

    def test_blocked_if_floor_replay_fails_includes_runtime_and_staging(self):
        rows = blocked_if_floor_replay_fails()
        blocked_items = {row["blocked_item"] for row in rows}
        self.assertIn("temperature calibration changes in runtime", blocked_items)
        self.assertIn("promotion to staging for calibration candidate", blocked_items)

    def test_replay_design_mentions_baseline_only_comparison(self):
        rows = replay_design_rows()
        self.assertTrue(any("baseline vs floor-policy-only candidate only" in row["value"] for row in rows))


if __name__ == "__main__":
    unittest.main()
