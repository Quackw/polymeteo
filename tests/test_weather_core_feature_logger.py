import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.weather_core_feature_logger import (
    extract_weather_core_row,
    run_weather_core_feature_logging,
)


SAMPLE_WEATHER_CORE_SNAPSHOT = {
    "timestamp_utc": "2026-05-06T12:00:00+00:00",
    "local_date": "2026-05-06",
    "local_time": "15:00",
    "icao": "EPWA",
    "city": "Warsaw",
    "station_tz": "Europe/Warsaw",
    "metar": {
        "temp": 23.0,
        "raw_temp": 23.0,
        "wind_kt": 8,
        "sky": ["FEW030"],
        "phenomena": [],
    },
    "observed": {
        "day_max": 24.0,
        "temperature_truth_max": 24.0,
        "temperature_truth_bucket": 24,
        "temperature_truth_status": "direct_observation",
    },
    "forecast": {
        "final_max": 24.4,
        "confidence": 68,
        "source": "weather_core",
        "locked": False,
    },
    "models": {
        "avg": 24.8,
        "range": [24.1, 25.4],
    },
    "signals": {
        "decision": "BUY",
        "edge_pct": 0.22,
        "contract_label": "24",
    },
    "market": {
        "odds": {"24": 0.78},
        "predicted_contract_price": 0.78,
    },
    "raw_metar_touch": {
        "active": True,
        "severity": "yellow",
        "raw_temp_c": 25.0,
        "raw_bucket": 25.0,
        "reference_bucket": 24.0,
        "delta_c": 1.0,
    },
    "weather_core": {
        "schema_version": 1,
        "market_free": True,
        "forecast_max_c": 24.4,
        "forecast_bucket": 24,
        "truth": {
            "max_c": 24.0,
            "bucket": 24,
            "status": "direct_observation",
            "divergence_status": "aligned",
        },
        "confidence": 68,
        "confidence_band": "medium",
        "scenario_center_c": 24.7,
        "scenario_center_bucket": 25,
        "forecast_source": "weather_core",
        "locked": False,
        "day_state": "NEAR_PEAK",
        "day_state_bias": "neutral",
        "regime": "growing",
        "nowcast_status": "usable",
        "boundary_risk_status": "medium",
        "source_agreement": {
            "status": "aligned",
            "quality_grade": "B",
            "conflict_flags": [],
        },
        "source_reliability": {
            "score": 0.73,
            "bucket": "medium",
            "sample_size": 32,
        },
    },
}


class WeatherCoreFeatureLoggerTests(unittest.TestCase):
    def test_extract_weather_core_row_is_market_free(self):
        row = extract_weather_core_row(SAMPLE_WEATHER_CORE_SNAPSHOT)

        forbidden_keys = {
            key
            for key in row
            if key != "market_free"
            and (
                key.startswith("market_")
                or "odds" in key
                or "price" in key
                or "edge" in key
                or "decision" in key
            )
        }
        self.assertFalse(forbidden_keys)
        self.assertEqual(row["icao"], "EPWA")
        self.assertEqual(row["season"], "spring")
        self.assertEqual(row["forecast_bucket"], 24.0)
        self.assertEqual(row["truth_bucket"], 24.0)
        self.assertEqual(row["exact_bucket_hit"], 1)
        self.assertEqual(row["bucket_error"], 0)
        self.assertEqual(row["scenario_center_bucket"], 25.0)
        self.assertEqual(row["source_agreement_status"], "aligned")
        self.assertEqual(row["raw_metar_touch_active"], 1)
        self.assertEqual(row["raw_metar_touch_bucket"], 25.0)

    def test_run_weather_core_feature_logging_writes_deduplicated_rows_and_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            snapshot_dir = root / "snapshots"
            snapshot_dir.mkdir()
            snapshot_path = snapshot_dir / "2026-05-06.jsonl"
            snapshot_path.write_text(
                json.dumps(SAMPLE_WEATHER_CORE_SNAPSHOT, ensure_ascii=False) + "\n"
                + json.dumps(SAMPLE_WEATHER_CORE_SNAPSHOT, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            output = root / "data" / "weather_core_feature_log.jsonl"
            report = root / "reports" / "analysis" / "weather_core_feature_log_report.md"

            result = run_weather_core_feature_logging(
                snapshot_dir=snapshot_dir,
                output_path=output,
                report_path=report,
            )
            rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
            report_text = report.read_text(encoding="utf-8")

        self.assertEqual(result["row_count"], 1)
        self.assertEqual(result["resolved_count"], 1)
        self.assertEqual(result["exact_hit_count"], 1)
        self.assertEqual(len(rows), 1)
        self.assertIn("Weather Core Feature Log", report_text)
        self.assertIn("No Polymarket odds", report_text)

    def test_night_runner_weather_core_feature_logging_is_fail_open(self):
        with patch(
            "scripts.weather_core_feature_logger.run_weather_core_feature_logging",
            return_value={"row_count": 3, "resolved_count": 2, "exact_hit_count": 1},
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_weather_core_feature_logging_maintenance())

        with patch(
            "scripts.weather_core_feature_logger.run_weather_core_feature_logging",
            side_effect=RuntimeError("boom"),
        ), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_weather_core_feature_logging_maintenance())


if __name__ == "__main__":
    unittest.main()
