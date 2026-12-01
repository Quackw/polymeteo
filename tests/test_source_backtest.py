import unittest

from analysis.project_source_backtest import run_source_backtest_suite


class SourceBacktestTests(unittest.TestCase):
    def _rows(self):
        return [
            {
                "date_local": "2026-04-17",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-17T09:00:00+00:00",
                "issued_phase": "before_peak",
                "tmax_absolute_error": 1.2,
                "peak_timing_error": 2.0,
                "metar_age_at_issue": 42,
                "model_spread_at_issue": 2.6,
                "taf_present_at_issue": True,
                "taf_support_flag": False,
                "wu_supported_flag": None,
                "pws_supported_flag": None,
                "nearby_supported_flag": False,
                "confidence_at_issue": 78,
                "realized_rain_flag": True,
                "realized_ts_flag": False,
                "nowcast_hit_flag": False,
                "nowcast_false_alarm_flag": True,
                "source_qc_snapshot": {
                    "stale_flags": ["stale_metar"],
                    "source_conflict_flags": ["forecast_above_daymax_after_peak", "nowcast_conflict"],
                    "source_quality_grade": "D",
                    "verification_ready_flag": True,
                    "model_spread": 2.6,
                    "forecast_semantic_stale_flag": True,
                },
            },
            {
                "date_local": "2026-04-18",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-18T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.4,
                "peak_timing_error": 0.5,
                "metar_age_at_issue": 8,
                "model_spread_at_issue": 1.0,
                "taf_present_at_issue": True,
                "taf_support_flag": True,
                "wu_supported_flag": True,
                "pws_supported_flag": None,
                "nearby_supported_flag": True,
                "confidence_at_issue": 54,
                "realized_rain_flag": False,
                "realized_ts_flag": False,
                "nowcast_hit_flag": True,
                "nowcast_false_alarm_flag": False,
                "source_qc_snapshot": {
                    "stale_flags": [],
                    "source_conflict_flags": [],
                    "source_quality_grade": "A",
                    "verification_ready_flag": True,
                    "model_spread": 1.0,
                },
            },
            {
                "date_local": "2026-04-19",
                "icao": "ZSPD",
                "issued_at_utc": "2026-04-19T09:00:00+00:00",
                "issued_phase": "before_peak",
                "tmax_absolute_error": 0.6,
                "peak_timing_error": 1.0,
                "metar_age_at_issue": 18,
                "model_spread_at_issue": 1.8,
                "taf_present_at_issue": False,
                "taf_support_flag": None,
                "wu_supported_flag": False,
                "pws_supported_flag": None,
                "nearby_supported_flag": None,
                "confidence_at_issue": 70,
                "realized_rain_flag": True,
                "realized_ts_flag": True,
                "nowcast_hit_flag": True,
                "nowcast_false_alarm_flag": False,
                "source_qc_snapshot": {
                    "stale_flags": [],
                    "source_conflict_flags": ["wu_metar_divergence"],
                    "source_quality_grade": "C",
                    "verification_ready_flag": True,
                    "model_spread": 1.8,
                },
            },
        ]

    def test_backtest_suite_returns_city_source_regime_and_confidence_comparison(self):
        result = run_source_backtest_suite(self._rows())
        self.assertEqual(result["summary"]["row_count"], 3)
        self.assertTrue(result["city_day_backtest"])
        self.assertTrue(result["source_backtest"])
        self.assertTrue(result["regime_backtest"])
        comparison = result["confidence_calibration_comparison"]
        self.assertEqual(comparison["row_count"], 3)
        self.assertIsNotNone(comparison["overconfidence_rate_before"])
        self.assertIsNotNone(comparison["overconfidence_rate_after"])


if __name__ == "__main__":
    unittest.main()
