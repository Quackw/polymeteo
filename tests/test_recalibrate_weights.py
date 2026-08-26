import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.recalibrate_weights import run_model_weight_recalibration


AS_OF = datetime(2026, 4, 30, 12, 0, tzinfo=timezone.utc)


def _iso(days_ago: int) -> str:
    return (AS_OF - timedelta(days=days_ago)).isoformat()


def _date(days_ago: int) -> str:
    return (AS_OF - timedelta(days=days_ago)).date().isoformat()


class RecalibrateWeightsTests(unittest.TestCase):
    def test_recalibration_writes_weights_and_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source = root / "source_verification.jsonl"
            output = root / "data" / "model_weights.json"
            report = root / "reports" / "model_weights_recalibration_latest.json"
            rows = []
            for days_ago in range(12):
                rows.append(
                    {
                        "icao": "LLBG",
                        "date_local": _date(days_ago),
                        "issued_at_utc": _iso(days_ago),
                        "model_errors": {
                            "ecmwf_ifs025": 0.6,
                            "gfs_seamless": 1.5,
                        },
                    }
                )
            source.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

            result = run_model_weight_recalibration(source_path=source, output_path=output, report_path=report)
            artifact = json.loads(output.read_text(encoding="utf-8"))
            saved_report = json.loads(report.read_text(encoding="utf-8"))

        self.assertEqual(result["status"], "weights_ready")
        self.assertEqual(saved_report["status"], "weights_ready")
        self.assertEqual(artifact["station_count"], 1)
        weights = artifact["stations"]["LLBG"]["weights"]
        self.assertGreater(weights["ecmwf_ifs025"], weights["gfs_seamless"])
        self.assertAlmostEqual(sum(weights.values()), 1.0, places=6)

    def test_recalibration_is_safe_when_model_history_is_absent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source = root / "source_verification.jsonl"
            output = root / "data" / "model_weights.json"
            report = root / "reports" / "model_weights_recalibration_latest.json"
            source.write_text(
                json.dumps(
                    {
                        "icao": "LLBG",
                        "date_local": _date(0),
                        "issued_at_utc": _iso(0),
                        "actual_daymax": 24.0,
                        "issued_forecast_max": 25.0,
                        "tmax_absolute_error": 1.0,
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            result = run_model_weight_recalibration(source_path=source, output_path=output, report_path=report)
            artifact = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(result["status"], "no_model_level_history")
        self.assertEqual(artifact["station_count"], 0)
        self.assertEqual(artifact["stations"], {})

    def test_recalibration_can_cover_runtime_cities_with_fallback_records(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source = root / "source_verification.jsonl"
            runtime = root / "runtime.json"
            output = root / "data" / "model_weights.json"
            report = root / "reports" / "model_weights_recalibration_latest.json"
            source.write_text(
                json.dumps(
                    {
                        "icao": "LLBG",
                        "date_local": _date(0),
                        "issued_at_utc": _iso(0),
                        "model_errors": {"ecmwf_ifs025": 0.6, "gfs_seamless": 1.4},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            runtime.write_text(json.dumps({"cities": {"LLBG": {}, "ZSPD": {}, "RKSI": {}}}), encoding="utf-8")

            result = run_model_weight_recalibration(
                source_path=source,
                output_path=output,
                report_path=report,
                include_runtime_stations=True,
                runtime_state_path=runtime,
            )
            artifact = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(result["runtime_target_station_count"], 3)
        self.assertEqual(artifact["station_count"], 3)
        self.assertIn("ZSPD", artifact["stations"])
        self.assertTrue(artifact["stations"]["ZSPD"]["fallback_required"])
        self.assertEqual(artifact["stations"]["ZSPD"]["reason_codes"], ["runtime_city_without_model_level_history"])

    def test_night_runner_recalibration_maintenance_is_fail_open(self):
        with patch(
            "scripts.nightly_model_weight_refresh.run_nightly_model_weight_refresh",
            return_value={
                "status": "pass",
                "summary": {
                    "runtime_city_count": 1,
                    "dynamic_weighted_cities": 1,
                    "dynamic_fallback_cities": 0,
                    "dynamic_missing_cities": 0,
                },
            },
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_model_weight_recalibration_maintenance())

        with patch("scripts.nightly_model_weight_refresh.run_nightly_model_weight_refresh", side_effect=RuntimeError("boom")), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_model_weight_recalibration_maintenance())


if __name__ == "__main__":
    unittest.main()
