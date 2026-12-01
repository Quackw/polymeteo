import unittest

from experiments.project_model_blending_lab import (
    blend_non_interference_guard,
    build_model_blending_case_rows,
    build_weighted_model_blend,
    classify_blend_status,
    model_weight,
)


class ModelBlendingLabTests(unittest.TestCase):
    def test_weighted_blend_prefers_higher_weight_ecmwf(self):
        result = build_weighted_model_blend(
            {"gfs_seamless": 30.0, "ecmwf_ifs025": 28.0, "icon_seamless": 29.0},
            city_key="EGLC",
            regime="cloud_capped",
        )

        self.assertEqual(result["blend_status"], "use_with_caution")
        self.assertLess(result["blend_value_c"], 29.0)
        self.assertIn("ecmwf_ifs025", result["models_used"])

    def test_regional_bonus_for_tokyo_jma(self):
        base = model_weight("jma_msm", city_key="", regime="")
        tokyo = model_weight("jma_msm", city_key="RJTT", regime="")

        self.assertGreater(tokyo, base)

    def test_degraded_source_forces_shadow_only(self):
        result = build_weighted_model_blend(
            {"gfs_seamless": 10.0, "ecmwf_ifs025": 10.3, "icon_seamless": 10.1},
            source_quality="degraded",
        )

        self.assertEqual(result["blend_status"], "shadow_only_source_quality")
        self.assertEqual(result["confidence_hint"], "do_not_raise_confidence")

    def test_wide_spread_is_shadow_only(self):
        self.assertEqual(classify_blend_status(3.0, 3), "wide_spread_shadow_only")

    def test_non_interference_blocks_settlement_fail(self):
        guard = blend_non_interference_guard(
            truth_status="wu_source_open_day",
            settlement_status="fail",
            blend_status="usable_support",
        )

        self.assertEqual(guard["allowed_use"], "audit_only")

    def test_non_interference_allows_support_only_when_truth_gate_clean(self):
        guard = blend_non_interference_guard(
            truth_status="direct_observation",
            settlement_status="pass",
            blend_status="usable_support",
        )

        self.assertEqual(guard["allowed_use"], "support_reasoning")

    def test_pending_settlement_keeps_shadow_or_card_caution(self):
        guard = blend_non_interference_guard(
            truth_status="wu_source_open_day",
            settlement_status="watch",
            blend_status="usable_support",
        )

        self.assertEqual(guard["allowed_use"], "shadow_or_card_caution")

    def test_cases_cover_expected_safety_modes(self):
        rows = build_model_blending_case_rows()
        allowed = {row["allowed_use"] for row in rows}

        self.assertIn("support_reasoning", allowed)
        self.assertIn("audit_only", allowed)
        self.assertIn("shadow_or_card_caution", allowed)
        self.assertIn("shadow_only", allowed)


if __name__ == "__main__":
    unittest.main()
