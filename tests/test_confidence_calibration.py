import unittest

from forecast.project_confidence_calibration import run_confidence_calibration_diagnostics


class ConfidenceCalibrationDiagnosticsTests(unittest.TestCase):
    def test_calibration_excludes_weak_rows_and_builds_summary(self):
        rows = [
            {
                "date_local": "2026-04-17",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-17T09:00:00+00:00",
                "issued_phase": "before_peak",
                "tmax_absolute_error": 1.2,
                "confidence_at_issue": 82,
                "verification_quality_grade": "F",
                "source_qc_snapshot": {"source_quality_grade": "D"},
            },
            {
                "date_local": "2026-04-18",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-18T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.4,
                "confidence_at_issue": 56,
                "verification_quality_grade": "B",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
            {
                "date_local": "2026-04-19",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-19T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.5,
                "confidence_at_issue": 54,
                "verification_quality_grade": "B",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
            {
                "date_local": "2026-04-20",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-20T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.6,
                "confidence_at_issue": 58,
                "verification_quality_grade": "B",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
            {
                "date_local": "2026-04-21",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-21T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.7,
                "confidence_at_issue": 60,
                "verification_quality_grade": "B",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
        ]
        result = run_confidence_calibration_diagnostics(rows, warmup_rows=3)
        self.assertEqual(result["overall"]["row_count"], 2)
        self.assertEqual(result["overall"]["excluded_row_count"], 3)
        self.assertTrue(result["summary_rows"])


if __name__ == "__main__":
    unittest.main()
