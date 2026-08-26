import unittest

from evidence.project_backtest_verification import (
    compute_source_backtest_metrics,
    run_source_verification_backtest,
)


class BacktestVerificationTests(unittest.TestCase):
    def _rows(self):
        return [
            {
                "date_local": "2026-04-17",
                "icao": "EGLC",
                "issued_at_utc": "10:00",
                "tmax_absolute_error": 0.6,
                "peak_timing_error": 1.0,
                "taf_support_flag": True,
                "nowcast_hit_flag": True,
                "nowcast_false_alarm_flag": False,
                "false_upside_after_closeout_flag": False,
                "source_qc_snapshot": {"stale_flags": [], "source_conflict_flags": [], "consensus_status": "confirmed"},
            },
            {
                "date_local": "2026-04-18",
                "icao": "EGLC",
                "issued_at_utc": "10:00",
                "tmax_absolute_error": 1.1,
                "peak_timing_error": 2.0,
                "taf_support_flag": False,
                "nowcast_hit_flag": False,
                "nowcast_false_alarm_flag": True,
                "false_upside_after_closeout_flag": True,
                "source_qc_snapshot": {"stale_flags": ["stale_metar"], "source_conflict_flags": ["wu_metar_divergence"], "consensus_status": "mixed"},
            },
            {
                "date_local": "2026-04-19",
                "icao": "EGLC",
                "issued_at_utc": "10:00",
                "tmax_absolute_error": 0.4,
                "peak_timing_error": 0.5,
                "taf_support_flag": True,
                "nowcast_hit_flag": True,
                "nowcast_false_alarm_flag": False,
                "false_upside_after_closeout_flag": False,
                "source_qc_snapshot": {"stale_flags": [], "source_conflict_flags": [], "consensus_status": "soft_confirmed"},
            },
            {
                "date_local": "2026-04-20",
                "icao": "EGLC",
                "issued_at_utc": "10:00",
                "tmax_absolute_error": 0.7,
                "peak_timing_error": 1.5,
                "taf_support_flag": True,
                "nowcast_hit_flag": False,
                "nowcast_false_alarm_flag": False,
                "false_upside_after_closeout_flag": False,
                "source_qc_snapshot": {"stale_flags": [], "source_conflict_flags": [], "consensus_status": "confirmed"},
            },
        ]

    def test_metrics_aggregate_expected_rates(self):
        metrics = compute_source_backtest_metrics(self._rows())

        self.assertEqual(metrics["row_count"], 4)
        self.assertAlmostEqual(metrics["taf_support_rate"], 0.75)
        self.assertAlmostEqual(metrics["stale_data_rate"], 0.25)
        self.assertAlmostEqual(metrics["false_upside_after_closeout_rate"], 0.25)

    def test_walk_forward_replay_uses_only_prior_rows(self):
        result = run_source_verification_backtest(self._rows(), warmup_rows=2)
        rows = result["rows"]

        self.assertEqual(rows[0]["historical_sample_before"], 0)
        self.assertFalse(rows[0]["eligible_for_scored_eval"])
        self.assertEqual(rows[2]["historical_sample_before"], 2)
        self.assertTrue(rows[2]["eligible_for_scored_eval"])
        self.assertTrue(result["summary"]["walk_forward_integrity"])
        self.assertTrue(result["summary"]["no_leakage_assumed"])


if __name__ == "__main__":
    unittest.main()
