import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.polymeteo_weather_core_scoreboard import (
    build_method_weights_payload,
    city_method_recommendations,
    metrics,
    problem_queue,
    prediction_values,
    round_half_up,
    run_weather_core_scoreboard,
    unique_weather_snapshots,
    weather_core_rows,
)


class WeatherCoreScoreboardTests(unittest.TestCase):
    def test_rounding_and_core_blend_are_weather_only(self):
        row = {"forecast_final_max_c": 24.4, "model_avg_c": 25.6}

        self.assertEqual(round_half_up(24.5), 25)
        self.assertEqual(round_half_up(24.4), 24)
        self.assertEqual(prediction_values(row)["core_blend"], 25.0)

    def test_unique_snapshots_deduplicate_contract_rows(self):
        base = {
            "timestamp_utc": "2026-05-06T12:00:00+00:00",
            "icao": "EGLC",
            "local_date": "2026-05-06",
            "truth_status": "direct_observation",
            "truth_bucket": 13,
            "truth_max_c": 13.0,
            "forecast_final_max_c": 13.2,
        }
        duplicate = dict(base, market_contract_bucket_c=14, model_avg_c=13.4)

        rows = unique_weather_snapshots([base, duplicate])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model_avg_c"], 13.4)

    def test_weather_core_rows_score_all_methods_without_market_price(self):
        row = {
            "timestamp_utc": "2026-05-06T12:00:00+00:00",
            "icao": "EPWA",
            "city": "Warsaw",
            "local_date": "2026-05-06",
            "truth_status": "direct_observation",
            "truth_bucket": 24,
            "truth_max_c": 24.0,
            "forecast_final_max_c": 24.2,
            "model_avg_c": 25.2,
            "market_predicted_contract_price": 0.01,
        }

        scored = weather_core_rows([row])

        self.assertEqual({item["method"] for item in scored}, {"forecast", "model_avg", "core_blend"})
        core = next(item for item in scored if item["method"] == "core_blend")
        self.assertEqual(core["prediction_bucket"], 25.0)
        self.assertEqual(core["bucket_error"], 1)

    def test_metrics_capture_exact_and_severe_misses(self):
        rows = [
            {"error_c": 0.2, "bucket_error": 0},
            {"error_c": 1.2, "bucket_error": 1},
            {"error_c": -2.2, "bucket_error": -2},
        ]
        result = metrics(rows)

        self.assertEqual(result["n"], 3)
        self.assertAlmostEqual(result["exact_bucket_hit_rate"], 1 / 3)
        self.assertAlmostEqual(result["within_one_bucket_rate"], 2 / 3)
        self.assertAlmostEqual(result["severe_miss_rate"], 1 / 3)

    def test_run_writes_report_csv_and_json(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            input_path = tmp / "features.jsonl"
            input_path.write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "timestamp_utc": "2026-05-06T12:00:00+00:00",
                                "icao": "EGLC",
                                "local_date": "2026-05-06",
                                "truth_status": "direct_observation",
                                "truth_bucket": 13,
                                "truth_max_c": 13.0,
                                "forecast_final_max_c": 13.1,
                                "model_avg_c": 13.2,
                            }
                        ),
                        json.dumps(
                            {
                                "timestamp_utc": "2026-05-06T13:00:00+00:00",
                                "icao": "EGLC",
                                "local_date": "2026-05-06",
                                "truth_status": "direct_observation",
                                "truth_bucket": 13,
                                "truth_max_c": 13.0,
                                "forecast_final_max_c": 15.1,
                                "model_avg_c": 15.2,
                            }
                        ),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            result = run_weather_core_scoreboard(
                input_path=input_path,
                report_path=tmp / "report.md",
                csv_path=tmp / "score.csv",
                json_path=tmp / "latest.json",
                weights_path=tmp / "weights.json",
            )

            self.assertEqual(result["strict_snapshot_count"], 2)
            self.assertIn("core_blend", result["overall"])
            self.assertTrue((tmp / "weights.json").exists())
            self.assertTrue((tmp / "report.md").exists())
            self.assertTrue((tmp / "score.csv").exists())
            self.assertTrue((tmp / "latest.json").exists())
            latest = json.loads((tmp / "latest.json").read_text(encoding="utf-8"))
            self.assertIn("problem_queue", latest)

    def test_city_method_recommendations_choose_lowest_mae(self):
        rows = [
            {"method": "forecast", "segment": "icao", "segment_value": "EGLC", "n": 50, "mae_c": 0.5, "exact_bucket_hit_rate": 0.6, "severe_miss_rate": 0.05},
            {"method": "core_blend", "segment": "icao", "segment_value": "EGLC", "n": 50, "mae_c": 0.8, "exact_bucket_hit_rate": 0.5, "severe_miss_rate": 0.1},
            {"method": "model_avg", "segment": "icao", "segment_value": "EGLC", "n": 50, "mae_c": 1.2, "exact_bucket_hit_rate": 0.4, "severe_miss_rate": 0.2},
        ]

        rec = city_method_recommendations(rows)["EGLC"]

        self.assertEqual(rec["recommended_method"], "forecast")
        self.assertAlmostEqual(rec["mae_gain_vs_core_blend_c"], 0.3)

    def test_method_weights_payload_is_shadow_only(self):
        rows = [
            {"method": "forecast", "segment": "icao", "segment_value": "EGLC", "n": 50, "mae_c": 0.5, "exact_bucket_hit_rate": 0.6, "severe_miss_rate": 0.05},
            {"method": "core_blend", "segment": "icao", "segment_value": "EGLC", "n": 50, "mae_c": 0.8, "exact_bucket_hit_rate": 0.5, "severe_miss_rate": 0.1},
        ]

        payload = build_method_weights_payload(rows, generated_at="2026-05-07T00:00:00+00:00")
        city = payload["cities"]["EGLC"]

        self.assertEqual(payload["mode"], "shadow_only")
        self.assertEqual(city["recommended_method"], "forecast")
        self.assertEqual(city["weights"], {"forecast": 0.85, "model_avg": 0.15})
        self.assertIn("forecast primary", city["operator_note"])

    def test_problem_queue_prioritizes_overheated_city(self):
        rows = [
            {
                "method": "core_blend",
                "segment": "icao",
                "segment_value": "ZSPD",
                "n": 40,
                "mae_c": 2.0,
                "bias_c": 1.4,
                "exact_bucket_hit_rate": 0.35,
                "within_one_bucket_rate": 0.55,
                "over_bucket_rate": 0.70,
                "under_bucket_rate": 0.05,
                "upper_neighbor_error_rate": 0.32,
                "severe_miss_rate": 0.28,
                "status": "unstable",
            }
        ]

        queue = problem_queue(rows)

        self.assertEqual(queue[0]["segment_value"], "ZSPD")
        self.assertEqual(queue[0]["read"], "завышает температуру")
        self.assertIn("WAIT-heavy", queue[0]["action"])

    def test_night_runner_weather_core_scoreboard_is_fail_open(self):
        with patch(
            "scripts.polymeteo_weather_core_scoreboard.run_weather_core_scoreboard",
            return_value={
                "strict_snapshot_count": 2,
                "overall": {"core_blend": {"exact_bucket_hit_rate": 0.5, "mae_c": 0.8}},
            },
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_weather_core_scoreboard_maintenance())

        with patch(
            "scripts.polymeteo_weather_core_scoreboard.run_weather_core_scoreboard",
            side_effect=RuntimeError("boom"),
        ), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_weather_core_scoreboard_maintenance())


if __name__ == "__main__":
    unittest.main()
