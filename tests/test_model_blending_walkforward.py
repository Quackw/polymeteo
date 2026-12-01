import json
import tempfile
import unittest
from pathlib import Path

from experiments.project_model_blending_walkforward import (
    build_model_blending_walkforward_rows,
    issue_bucket,
    load_actual_daymax_by_city_date,
    rollout_recommendation,
    select_first_model_snapshot_per_city_day,
    summarize_walkforward,
)


class ModelBlendingWalkforwardTests(unittest.TestCase):
    def test_issue_bucket(self):
        self.assertEqual(issue_bucket("08:59"), "morning")
        self.assertEqual(issue_bucket("10:30"), "pre_peak")
        self.assertEqual(issue_bucket("14:00"), "peak_window")
        self.assertEqual(issue_bucket("18:00"), "late_or_closeout")

    def test_load_actual_daymax_keeps_latest_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source_verification.jsonl"
            rows = [
                {"icao": "LLBG", "date_local": "2026-04-20", "actual_daymax": 22, "issued_at_utc": "2026-04-20T18:00:00+00:00"},
                {"icao": "LLBG", "date_local": "2026-04-20", "actual_daymax": 23, "issued_at_utc": "2026-04-20T20:00:00+00:00"},
            ]
            path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")

            actuals = load_actual_daymax_by_city_date(path)

            self.assertEqual(actuals[("LLBG", "2026-04-20")]["actual_daymax"], 23.0)

    def test_select_first_model_snapshot_per_city_day(self):
        rows = [
            {"icao": "LLBG", "local_date": "2026-04-20", "timestamp_utc": "2026-04-20T12:00:00+00:00", "models": {"maxes": {"gfs": 1}}},
            {"icao": "LLBG", "local_date": "2026-04-20", "timestamp_utc": "2026-04-20T08:00:00+00:00", "models": {"maxes": {"gfs": 1}}},
        ]

        selected = select_first_model_snapshot_per_city_day(rows)

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["timestamp_utc"], "2026-04-20T08:00:00+00:00")

    def test_build_walkforward_rows_computes_errors(self):
        snapshots = [
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-04-20",
                "timestamp_utc": "2026-04-20T08:00:00+00:00",
                "local_time": "11:00",
                "models": {
                    "avg": 22.0,
                    "maxes": {"gfs_seamless": 21.5, "ecmwf_ifs025": 22.5, "icon_seamless": 22.0},
                },
                "forecast": {"final_max": 22.1},
            }
        ]
        actuals = {("LLBG", "2026-04-20"): {"actual_daymax": 22.0}}

        rows = build_model_blending_walkforward_rows(snapshots, actuals)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["issue_bucket"], "pre_peak")
        self.assertEqual(rows[0]["actual_daymax_c"], "22")
        self.assertNotEqual(rows[0]["blend_value_c"], "")

    def test_summarize_walkforward_reports_gain(self):
        rows = [
            {
                "icao": "A",
                "issue_bucket": "pre_peak",
                "blend_status": "usable_support",
                "blend_error_c": "0.1",
                "model_avg_error_c": "0.5",
                "runtime_forecast_error_c": "0.4",
            },
            {
                "icao": "A",
                "issue_bucket": "pre_peak",
                "blend_status": "usable_support",
                "blend_error_c": "-0.2",
                "model_avg_error_c": "0.6",
                "runtime_forecast_error_c": "0.5",
            },
        ]

        scorecard = summarize_walkforward(rows)
        overall = next(row for row in scorecard if row["segment"] == "all")

        self.assertGreater(float(overall["blend_gain_vs_model_avg_mae_c"]), 0)
        self.assertEqual(overall["sample_size"], 2)

    def test_rollout_recommendation_holds_low_sample(self):
        recommendation = rollout_recommendation(
            [{"segment": "all", "sample_size": 2, "blend_gain_vs_model_avg_mae_c": "1", "blend_gain_vs_runtime_forecast_mae_c": "1"}],
            min_sample=8,
        )

        self.assertEqual(recommendation["verdict"], "HOLD_SHADOW_LOW_SAMPLE")

    def test_rollout_recommendation_candidate_when_gain_positive(self):
        recommendation = rollout_recommendation(
            [
                {
                    "segment": "all",
                    "sample_size": 10,
                    "blend_gain_vs_model_avg_mae_c": "0.2",
                    "blend_gain_vs_runtime_forecast_mae_c": "0.0",
                    "blend_mae_c": "0.8",
                }
            ],
            min_sample=8,
        )

        self.assertEqual(recommendation["verdict"], "CARD_SUPPORT_CANDIDATE")


if __name__ == "__main__":
    unittest.main()
