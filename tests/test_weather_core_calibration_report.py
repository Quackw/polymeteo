import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.weather_core_calibration_report import run_weather_core_calibration_report


class WeatherCoreCalibrationReportTests(unittest.TestCase):
    def test_run_writes_market_free_calibration_report(self):
        rows = [
            {
                "icao": "EGLC",
                "season": "spring",
                "confidence": 72,
                "confidence_band": "medium",
                "forecast_error_c": 0.2,
                "abs_bucket_error": 0,
                "exact_bucket_hit": 1,
            },
            {
                "icao": "EGLC",
                "season": "spring",
                "confidence": 82,
                "confidence_band": "high",
                "forecast_error_c": 1.8,
                "abs_bucket_error": 2,
                "exact_bucket_hit": 0,
                "market_predicted_contract_price": 0.99,
            },
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            input_path = tmp / "weather_core_feature_log.jsonl"
            input_path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
            report_path = tmp / "calibration.md"
            json_path = tmp / "calibration.json"

            result = run_weather_core_calibration_report(
                input_path=input_path,
                report_path=report_path,
                json_path=json_path,
            )
            report = report_path.read_text(encoding="utf-8")
            json_exists = json_path.exists()

        self.assertEqual(result["resolved_count"], 2)
        self.assertIn("Weather Core Calibration", report)
        self.assertIn("Polymarket prices are not used", report)
        self.assertTrue(json_exists)

    def test_night_runner_weather_core_calibration_is_fail_open(self):
        with patch(
            "scripts.weather_core_calibration_report.run_weather_core_calibration_report",
            return_value={"resolved_count": 5},
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_weather_core_calibration_maintenance())

        with patch(
            "scripts.weather_core_calibration_report.run_weather_core_calibration_report",
            side_effect=RuntimeError("boom"),
        ), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_weather_core_calibration_maintenance())


if __name__ == "__main__":
    unittest.main()
