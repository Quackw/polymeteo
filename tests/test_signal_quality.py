import unittest

from analysis.project_signal_quality import (
    _score_local_bias,
    _score_model_delta,
    _score_obs_delta,
    _contingency,
    extract_station_peak_baselines,
)


class SignalQualityTests(unittest.TestCase):
    def test_extract_station_peak_baselines_finds_hours(self):
        text = '"UUWW": {"peak_local": 14}, "ZSPD": {"peak_local": 13}'
        baselines = extract_station_peak_baselines(text)
        self.assertEqual(baselines["UUWW"], 14)
        self.assertEqual(baselines["ZSPD"], 13)

    def test_score_model_delta_penalizes_flip_noise(self):
        stable = _score_model_delta({"model_delta_max": 1.8, "forecast_flip_count": 1, "model_delta_count": 2})
        noisy = _score_model_delta({"model_delta_max": 1.8, "forecast_flip_count": 8, "model_delta_count": 9})
        self.assertGreater(stable, noisy)

    def test_score_obs_delta_penalizes_old_metar(self):
        fresh = _score_obs_delta({"obs_delta_max": 2.0}, {"metar_age_at_issue": 5})
        old = _score_obs_delta({"obs_delta_max": 2.0}, {"metar_age_at_issue": 35})
        self.assertGreater(fresh, old)

    def test_score_local_bias_rewards_supported_stack(self):
        score, info = _score_local_bias(
            {
                "wu_supported_flag": True,
                "pws_supported_flag": False,
                "nearby_supported_flag": True,
                "source_conflict_flags_at_issue": [],
            }
        )
        self.assertGreater(score, 0.6)
        self.assertEqual(info["support_true_count"], 2.0)

    def test_contingency_counts_hits_and_false_alarms(self):
        metrics = _contingency([0.8, 0.7, 0.2, 0.1], [1, 0, 1, 0])
        self.assertEqual(metrics["tp"], 1)
        self.assertEqual(metrics["fp"], 1)
        self.assertEqual(metrics["fn"], 1)
        self.assertEqual(metrics["tn"], 1)

