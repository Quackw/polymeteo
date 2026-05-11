import unittest

from scripts.city_temperature_logic_audit import _classify_story


class CityTemperatureLogicAuditTests(unittest.TestCase):
    def test_exact_contract_flags_probability_mismatch(self):
        story = _classify_story(
            day_max=14.0,
            current=14.0,
            forecast=14.3,
            model_high=15.1,
            phase="afternoon_build",
            source_grade="B",
            contract_operator="exact",
            our_prob=1.0,
            bucket_current=0.24,
        )

        self.assertEqual(story["upper_risk"], "medium")
        self.assertIn("probability_display_guard", story["flags"])
        self.assertIn("show_upper_risk", story["flags"])

    def test_threshold_contract_keeps_bucket_wording_cautious(self):
        story = _classify_story(
            day_max=24.0,
            current=24.0,
            forecast=24.5,
            model_high=26.1,
            phase="near_peak",
            source_grade="B",
            contract_operator="exceed",
            our_prob=0.32,
            bucket_current=None,
        )

        self.assertEqual(story["upper_risk"], "high")
        self.assertIn("threshold_contract", story["flags"])
        self.assertIn("show_upper_risk", story["flags"])

    def test_after_peak_warns_not_to_chase_upper(self):
        story = _classify_story(
            day_max=21.0,
            current=18.0,
            forecast=21.3,
            model_high=21.8,
            phase="past_peak",
            source_grade="B",
            contract_operator="",
            our_prob=None,
            bucket_current=None,
        )

        self.assertEqual(story["upper_risk"], "medium")
        self.assertIn("do_not_chase_upper_after_peak", story["flags"])
        self.assertNotIn("show_upper_risk", story["flags"])


if __name__ == "__main__":
    unittest.main()
