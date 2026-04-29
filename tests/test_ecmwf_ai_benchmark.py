import json
import tempfile
import unittest
from pathlib import Path

from forecast.project_ecmwf_ai_benchmark import build_ecmwf_ai_benchmark_outputs


class EcmwfAiBenchmarkTests(unittest.TestCase):
    def test_build_outputs_from_cached_shadow_data(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "data" / "ecmwf_ai").mkdir(parents=True)
            (repo_root / "data" / "backtest_snapshots").mkdir(parents=True)
            (repo_root / "reports" / "analysis").mkdir(parents=True)

            (repo_root / "polymeteo_unified.py").write_text(
                """
STATIONS = {
    "TEST": {"name": "Test City", "lat": 50.0, "lon": 30.0, "tz": "Europe/Kiev", "peak_local": 14}
}
""",
                encoding="utf-8",
            )
            (repo_root / "forecast_history.json").write_text(
                json.dumps({"TEST": [{"date": "2026-04-21", "real_max": 15.0, "predicted_max": 14.0, "error": 1.0}]}),
                encoding="utf-8",
            )
            (repo_root / "data" / "backtest_snapshots" / "2026-04-21.jsonl").write_text(
                json.dumps(
                    {
                        "timestamp_utc": "2026-04-21T00:07:57+00:00",
                        "local_date": "2026-04-21",
                        "icao": "TEST",
                        "forecast": {"final_max": 14.0, "confidence": 72},
                        "models": {"avg": 14.1, "range": [13.9, 14.3], "maxes": {"ecmwf_ifs025": 14.3}},
                        "signals": {"day_state": "PRE_SUNRISE", "boundary_risk_status": "low", "nowcast_status": "low"},
                        "metar": {"temp": 8.0, "age_min": 7},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            (repo_root / "reports" / "analysis" / "market_edge_city_regime_matrix.csv").write_text(
                "icao,signal_led_days,market_led_days,five_minute_reprice_windows\nTEST,2,1,4\n",
                encoding="utf-8",
            )
            cache = {
                "generated_at_utc": "2026-04-22T00:00:00+00:00",
                "run_dates": ["20260421"],
                "run_cycle": "00z",
                "stations": {"TEST": {"name": "Test City", "lat": 50.0, "lon": 30.0, "tz": "Europe/Kiev"}},
                "ens_sampled_members": ["1", "5"],
                "ens_expected_member_count": 51,
                "single_records": [
                    {
                        "model": "aifs-single",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 0,
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T00:00:00+00:00",
                        "station_values_c": {"TEST": 10.0},
                    },
                    {
                        "model": "aifs-single",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 6,
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T06:00:00+00:00",
                        "station_values_c": {"TEST": 15.5},
                    },
                ],
                "ens_cf_records": [
                    {
                        "model": "aifs-ens-cf",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 6,
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T06:00:00+00:00",
                        "station_values_c": {"TEST": 15.0},
                    }
                ],
                "ens_pf_records": [
                    {
                        "model": "aifs-ens-pf",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 6,
                        "member": "1",
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T06:00:00+00:00",
                        "station_values_c": {"TEST": 15.2},
                    },
                    {
                        "model": "aifs-ens-pf",
                        "run_date": "20260421",
                        "run_cycle": "00z",
                        "step_hours": 6,
                        "member": "5",
                        "run_time_utc": "2026-04-21T00:00:00+00:00",
                        "valid_time_utc": "2026-04-21T06:00:00+00:00",
                        "station_values_c": {"TEST": 14.8},
                    },
                ],
            }
            (repo_root / "data" / "ecmwf_ai" / "ecmwf_ai_shadow_cache.json").write_text(
                json.dumps(cache, ensure_ascii=False),
                encoding="utf-8",
            )

            result = build_ecmwf_ai_benchmark_outputs(repo_root)
            self.assertTrue(Path(result["spec_path"]).exists())
            self.assertTrue(Path(result["single_csv_path"]).exists())
            self.assertTrue(Path(result["ens_csv_path"]).exists())
            self.assertTrue(Path(result["leadlag_report_path"]).exists())
            self.assertTrue(Path(result["station_matrix_path"]).exists())
            self.assertTrue(Path(result["shadow_report_path"]).exists())
            self.assertTrue(Path(result["integration_notes_path"]).exists())
            self.assertEqual(len(result["single_rows"]), 1)
            self.assertEqual(result["single_rows"][0]["aifs_single_dailymax_c"], 15.5)
            self.assertEqual(result["ens_rows"][0]["coverage_state"], "partial_sample")


if __name__ == "__main__":
    unittest.main()
