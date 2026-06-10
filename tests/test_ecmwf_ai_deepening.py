import json
import tempfile
import unittest
from pathlib import Path

from forecast import ecmwf_ai_deepening_metrics
from forecast import project_ecmwf_ai_deepening
from forecast.project_ecmwf_ai_deepening import build_ecmwf_ai_deepening_outputs


class EcmwfAiDeepeningTests(unittest.TestCase):
    def test_deepening_metric_helpers_are_reexported_from_canonical_module(self):
        self.assertIs(project_ecmwf_ai_deepening._iso_to_dt, ecmwf_ai_deepening_metrics._iso_to_dt)
        self.assertIs(project_ecmwf_ai_deepening._bucket_label_c, ecmwf_ai_deepening_metrics._bucket_label_c)
        self.assertIs(project_ecmwf_ai_deepening._hours_between, ecmwf_ai_deepening_metrics._hours_between)
        self.assertIs(
            project_ecmwf_ai_deepening._event_distribution_metrics,
            ecmwf_ai_deepening_metrics._event_distribution_metrics,
        )

    def test_build_deepening_outputs_from_shadow_cache(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "data" / "ecmwf_ai").mkdir(parents=True)
            (repo_root / "data" / "backtest_snapshots").mkdir(parents=True)
            (repo_root / "reports" / "analysis").mkdir(parents=True)

            (repo_root / "polymeteo_unified.py").write_text(
                """
STATIONS = {
    "TEST": {"name": "Test City", "lat": 50.0, "lon": 30.0, "tz": "Europe/Kyiv", "peak_local": 14}
}
""",
                encoding="utf-8",
            )
            (repo_root / "forecast_history.json").write_text(
                json.dumps(
                    {
                        "TEST": [
                            {
                                "date": "2026-04-21",
                                "real_max": 15.0,
                                "predicted_max": 14.0,
                                "error": -1.0,
                                "cloud_cover": 10,
                                "boundary_risk_status": "high",
                                "day_state": "PEAK_LOCKED",
                                "nowcast_status": "medium",
                                "actual_peak_last_uptick_local": "16:00",
                                "actual_peak_closeout_local": "19:00",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (repo_root / "data" / "backtest_snapshots" / "2026-04-21.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "timestamp_utc": "2026-04-21T00:00:00+00:00",
                                "local_date": "2026-04-21",
                                "icao": "TEST",
                                "forecast": {"final_max": 13.0},
                                "signals": {"last_signal": {"hours_to_peak": 14.0}},
                            }
                        ),
                        json.dumps(
                            {
                                "timestamp_utc": "2026-04-21T02:00:00+00:00",
                                "local_date": "2026-04-21",
                                "icao": "TEST",
                                "forecast": {"final_max": 15.0},
                                "signals": {"last_signal": {"hours_to_peak": 12.0}},
                            }
                        ),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            cache = {
                "generated_at_utc": "2026-04-22T00:00:00+00:00",
                "run_dates": ["20260421"],
                "run_cycle": "00z",
                "stations": {"TEST": {"name": "Test City", "lat": 50.0, "lon": 30.0, "tz": "Europe/Kyiv"}},
                "ens_sampled_members": ["1", "2"],
                "ens_expected_member_count": 51,
                "missing_items": [],
                "single_records": [
                    {
                        "model": "aifs-single",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 6,
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T06:00:00+00:00",
                        "station_values_c": {"TEST": 12.0},
                    },
                    {
                        "model": "aifs-single",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 18,
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T18:00:00+00:00",
                        "station_values_c": {"TEST": 15.0},
                    },
                ],
                "ens_cf_records": [
                    {
                        "model": "aifs-ens-cf",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 18,
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T18:00:00+00:00",
                        "station_values_c": {"TEST": 15.0},
                    }
                ],
                "ens_pf_records": [
                    {
                        "model": "aifs-ens-pf",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 18,
                        "member": "1",
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T18:00:00+00:00",
                        "station_values_c": {"TEST": 15.2},
                    },
                    {
                        "model": "aifs-ens-pf",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 18,
                        "member": "2",
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T18:00:00+00:00",
                        "station_values_c": {"TEST": 14.8},
                    },
                ],
            }
            (repo_root / "data" / "ecmwf_ai" / "ecmwf_ai_shadow_cache.json").write_text(
                json.dumps(cache, ensure_ascii=False),
                encoding="utf-8",
            )

            result = build_ecmwf_ai_deepening_outputs(repo_root)
            self.assertTrue(Path(result["spec_path"]).exists())
            self.assertTrue(Path(result["coverage_path"]).exists())
            self.assertTrue(Path(result["scorecards_path"]).exists())
            self.assertTrue(Path(result["calibration_path"]).exists())
            self.assertTrue(Path(result["leadlag_path"]).exists())
            self.assertTrue(Path(result["usefulness_path"]).exists())
            self.assertTrue(Path(result["shadow_report_path"]).exists())
            self.assertTrue(result["joined_rows"])
            self.assertTrue(any(row["regime_tag"] == "warming_afternoon" for row in result["regime_scorecards"]))
            self.assertTrue(any(row["leadlag_category"] == "aifs_led" for row in result["leadlag_rows"]))


if __name__ == "__main__":
    unittest.main()
