import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.qrf_feature_logger import (
    build_feature_rows,
    contract_hit,
    extract_feature_row,
    run_qrf_feature_logging,
    season_for_month,
)


SAMPLE_SNAPSHOT = {
    "schema_version": 1,
    "timestamp_utc": "2026-05-06T14:00:00+00:00",
    "local_date": "2026-05-06",
    "local_time": "16:00",
    "icao": "EGLC",
    "city": "London 🇬🇧",
    "station_tz": "Europe/London",
    "metar": {
        "temp": 13.0,
        "raw_temp": 13.0,
        "age_min": 4,
        "time_utc": "13:50Z",
        "source": "NOAA txt",
        "wind_kt": 11,
        "dewpoint": 8.0,
        "sky": ["BKN020"],
        "phenomena": [],
    },
    "observed": {
        "day_max": 13.0,
        "market_reference_max": 13.0,
        "market_reference_bucket": 13,
        "market_reference_source": "wu_daily_history_summary",
        "market_reference_status": "wu_source_open_day",
        "temperature_truth_max": 13.0,
        "temperature_truth_status": "wu_source_open_day",
        "temperature_truth_contract_status": "pending_confirmation",
        "temperature_decision_ladder": "confirmed",
    },
    "forecast": {
        "final_max": 13.4,
        "confidence": 62,
        "source": "trading_context",
        "locked": False,
        "resolution_mode": "wu_daily_history_finalized",
        "resolution_status": "wu_history_open_day_unfinalized",
    },
    "models": {
        "avg": 14.2,
        "range": [13.2, 15.1],
        "maxes": {
            "ecmwf_ifs025": 13.2,
            "gfs_seamless": 15.1,
            "icon_seamless": 14.3,
        },
    },
    "market": {
        "odds": {"12": 0.01, "13": 0.99, "14": 0.01},
        "odds_updated_at": "2026-05-06T13:55:00+00:00",
        "predicted_contract": "13",
        "predicted_contract_price": 0.99,
        "polymarket_url": "https://polymarket.com/event/highest-temperature-in-london-on-may-6-2026",
    },
    "signals": {
        "decision": "NO_TRADE",
        "decision_reason": "shadow-only",
        "edge_pct": -0.2,
        "contract_label": "13",
        "consensus_status": "soft_confirmed",
        "nowcast_status": "low",
        "boundary_risk_status": "high",
        "day_state": "PEAK_LOCKED",
        "day_state_bias": "avoid_upper_tail",
        "past_peak": True,
        "closeout_mode": True,
    },
    "source_qc": {
        "taf_present": True,
        "taf_parse_ok": True,
        "forecast_loaded": True,
        "ensemble_loaded": True,
        "wu_present": True,
        "pws_present": False,
        "nearby_count": 1,
        "nearby_fresh_count": 1,
        "model_spread": 1.9,
        "source_quality_grade": "B",
        "source_conflict_flags": ["closeout_mode"],
        "observation_trust_score": 0.93,
    },
    "source_reliability": {
        "sample_size": 12,
        "reliability_score": 0.72,
        "reliability_bucket": "medium",
    },
    "weather_core": {
        "schema_version": 1,
        "regime": "boundary_day",
        "regime_title": "Boundary day",
        "scenario_center_c": 13.3,
        "scenario_center_bucket": 13.0,
        "scenario_center_source": "shadow_centerline",
        "remaining_gain_c": 0.4,
    },
}


class QrfFeatureLoggerTests(unittest.TestCase):
    def test_extract_feature_row_flattens_snapshot_for_qrf(self):
        row = extract_feature_row(SAMPLE_SNAPSHOT)

        self.assertEqual(row["feature_schema_version"], 1)
        self.assertEqual(row["icao"], "EGLC")
        self.assertEqual(row["month"], 5)
        self.assertEqual(row["season"], "spring")
        self.assertEqual(row["time_segment"], "afternoon")
        self.assertEqual(row["market_contract_operator"], "exact")
        self.assertEqual(row["market_contract_bucket_c"], 13.0)
        self.assertEqual(row["truth_bucket"], 13.0)
        self.assertEqual(row["contract_hit_int"], 1)
        self.assertEqual(row["forecast_error_c"], -0.4)
        self.assertEqual(row["model_avg_error_c"], -1.2)
        self.assertEqual(row["model_spread_c"], 1.9)
        self.assertEqual(row["model_ecmwf_ifs025_c"], 13.2)
        self.assertIn("closeout_mode", row["source_conflict_flags"])
        self.assertEqual(row["regime"], "boundary_day")
        self.assertEqual(row["scenario_center_bucket"], 13.0)
        self.assertAlmostEqual(row["scenario_center_delta_vs_model_avg_c"], -0.9)

    def test_contract_hit_supports_threshold_labels(self):
        self.assertTrue(contract_hit("gte", 24, 25))
        self.assertFalse(contract_hit("gte", 24, 23))
        self.assertTrue(contract_hit("lte", 12, 11))
        self.assertFalse(contract_hit("lte", 12, 13))
        self.assertTrue(contract_hit("exact", 13, 13))

    def test_run_qrf_feature_logging_writes_deduplicated_rows_and_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            snapshot_dir = root / "snapshots"
            snapshot_dir.mkdir()
            snapshot_path = snapshot_dir / "2026-05-06.jsonl"
            snapshot_path.write_text(
                json.dumps(SAMPLE_SNAPSHOT, ensure_ascii=False) + "\n"
                + json.dumps(SAMPLE_SNAPSHOT, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            output = root / "data" / "qrf_feature_log.jsonl"
            report = root / "reports" / "qrf_feature_log_report.md"

            result = run_qrf_feature_logging(snapshot_dir=snapshot_dir, output_path=output, report_path=report)
            rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
            report_text = report.read_text(encoding="utf-8")

        self.assertEqual(result["row_count"], 1)
        self.assertEqual(result["resolved_count"], 1)
        self.assertEqual(result["exact_count"], 1)
        self.assertEqual(len(rows), 1)
        self.assertIn("QRF Feature Log", report_text)
        self.assertIn("Resolution guard blocked", report_text)
        self.assertIn("## Nowcast coverage", report_text)
        self.assertIn("## Boundary risk coverage", report_text)
        self.assertIn("## Regime coverage", report_text)
        self.assertIn("## Scenario center coverage", report_text)
        self.assertIn("## Truth contract status coverage", report_text)
        self.assertIn("## Temperature decision ladder coverage", report_text)
        self.assertIn("pending_confirmation", report_text)

    def test_build_feature_rows_keeps_last_duplicate_by_key(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "snapshots.jsonl"
            second = dict(SAMPLE_SNAPSHOT)
            second["forecast"] = dict(SAMPLE_SNAPSHOT["forecast"], final_max=13.8)
            path.write_text(
                json.dumps(SAMPLE_SNAPSHOT, ensure_ascii=False) + "\n"
                + json.dumps(second, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

            rows = build_feature_rows([path])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["forecast_final_max_c"], 13.8)

    def test_season_for_month(self):
        self.assertEqual(season_for_month(1), "winter")
        self.assertEqual(season_for_month(4), "spring")
        self.assertEqual(season_for_month(7), "summer")
        self.assertEqual(season_for_month(10), "autumn")
        self.assertEqual(season_for_month(None), "unknown")

    def test_night_runner_qrf_feature_logging_is_fail_open(self):
        with patch(
            "scripts.qrf_feature_logger.run_qrf_feature_logging",
            return_value={"row_count": 3, "resolved_count": 2, "exact_count": 1},
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_qrf_feature_logging_maintenance())

        with patch("scripts.qrf_feature_logger.run_qrf_feature_logging", side_effect=RuntimeError("boom")), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_qrf_feature_logging_maintenance())


if __name__ == "__main__":
    unittest.main()
