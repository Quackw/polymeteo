import unittest

from forecast.project_confidence_calibration_v3 import build_confidence_calibration_v3_preview


class ConfidenceCalibrationV3PreviewTests(unittest.TestCase):
    def test_v3_preview_marks_segment_not_ready_without_live_support(self):
        rows = [
            {
                "date_local": "2026-04-18",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-18T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.4,
                "confidence_at_issue": 56,
                "verification_quality_grade": "C",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
            {
                "date_local": "2026-04-19",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-19T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.5,
                "confidence_at_issue": 54,
                "verification_quality_grade": "C",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
            {
                "date_local": "2026-04-20",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-20T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.3,
                "confidence_at_issue": 52,
                "verification_quality_grade": "C",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
            },
            {
                "date_local": "2026-04-21",
                "icao": "RJTT",
                "issued_at_utc": "2026-04-21T09:00:00+00:00",
                "issued_phase": "closing_day",
                "tmax_absolute_error": 0.2,
                "confidence_at_issue": 53,
                "verification_quality_grade": "C",
                "source_qc_snapshot": {"source_quality_grade": "B", "model_spread": 1.0},
                "nearby_supported_flag": True,
            },
        ]
        preview = build_confidence_calibration_v3_preview(rows, warmup_rows=2)
        self.assertTrue(preview["preview_rows"])
        row = preview["preview_rows"][0]
        self.assertIn(row["status"], {"watch", "not_ready", "candidate"})


if __name__ == "__main__":
    unittest.main()
