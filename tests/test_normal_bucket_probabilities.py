import unittest

from forecast.normal_bucket_probabilities import NormalErrorCalibration, bucket_probabilities_for_exact_strike


class NormalBucketProbabilityTests(unittest.TestCase):
    def test_bucket_probabilities_sum_reasonably(self):
        calibration = NormalErrorCalibration(
            station="TEST",
            sample_size=100,
            mean_error_c=0.0,
            std_error_c=1.0,
            method="all_time",
        )
        probs = bucket_probabilities_for_exact_strike(
            forecast_tmax_c=25.0,
            strike_c=25.0,
            calibration=calibration,
        )
        p_lower = probs["p_bucket_lower"]
        p_current = probs["p_bucket_current"]
        p_upper = probs["p_bucket_upper"]
        self.assertGreater(p_current, p_lower)
        self.assertGreater(p_current, p_upper)
        self.assertGreater(p_current, 0.3)
        self.assertLess(p_current, 0.5)
        self.assertGreaterEqual(p_lower + p_current + p_upper, 0.75)

    def test_evt_tail_diagnostic_flags_deep_tails(self):
        calibration = NormalErrorCalibration(
            station="TEST",
            sample_size=100,
            mean_error_c=0.0,
            std_error_c=1.0,
            method="all_time",
        )
        probs = bucket_probabilities_for_exact_strike(
            forecast_tmax_c=20.0,
            strike_c=23.0,
            calibration=calibration,
        )
        self.assertTrue(probs["evt_tail_diagnostic_flag"])
        self.assertEqual(probs["evt_tail_diagnostic_side"], "upper")


if __name__ == "__main__":
    unittest.main()
