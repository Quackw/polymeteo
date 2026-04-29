import unittest

from evidence.project_source_monitor import (
    build_calibration_movement_over_time,
    build_city_support_trend,
    build_grade_distribution_trend,
    build_sparse_field_monitor,
    build_verification_daily_trend,
)


class SourceMonitorTests(unittest.TestCase):
    def _rows(self):
        return [
            {
                "date_local": "2026-04-19",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-19T09:00:00+00:00",
                "verification_quality_grade": "C",
                "taf_support_flag": None,
                "wu_supported_flag": None,
                "pws_supported_flag": None,
                "nearby_supported_flag": True,
                "peak_timing_error": None,
                "realized_rain_flag": False,
                "realized_ts_flag": False,
                "issued_phase": "closing_day",
                "confidence_at_issue": 56,
                "tmax_absolute_error": 0.5,
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
            {
                "date_local": "2026-04-20",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-20T09:00:00+00:00",
                "verification_quality_grade": "D",
                "taf_support_flag": None,
                "wu_supported_flag": None,
                "pws_supported_flag": None,
                "nearby_supported_flag": False,
                "peak_timing_error": None,
                "realized_rain_flag": True,
                "realized_ts_flag": False,
                "issued_phase": "closing_day",
                "confidence_at_issue": 78,
                "tmax_absolute_error": 1.4,
                "source_qc_snapshot": {"source_quality_grade": "D", "model_spread": 2.8, "stale_flags": ["stale_metar"]},
            },
        ]

    def test_monitor_builders_return_daily_grade_and_sparse_outputs(self):
        rows = self._rows()
        daily = build_verification_daily_trend(rows)
        sparse = build_sparse_field_monitor(rows)
        grades = build_grade_distribution_trend(rows)
        city = build_city_support_trend(rows)
        calibration = build_calibration_movement_over_time(rows)
        self.assertEqual(len(daily), 2)
        self.assertTrue(any(row["field_name"] == "taf_support_flag" for row in sparse))
        self.assertTrue(any(row["verification_quality_grade"] == "C" for row in grades))
        self.assertTrue(any(row["icao"] == "RJTT" for row in city))
        self.assertTrue(calibration)


if __name__ == "__main__":
    unittest.main()
