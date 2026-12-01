import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis import llbg_consensus_benchmark_utils, project_llbg_consensus_benchmark  # noqa: E402
from analysis.project_llbg_consensus_benchmark import (  # noqa: E402
    build_benchmark_panel_rows,
    build_layer_scorecard_rows,
    build_llbg_consensus_benchmark_outputs,
)


def _write_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class LLBGConsensusBenchmarkTests(unittest.TestCase):
    def test_consensus_benchmark_facade_reexports_utility_helpers(self):
        self.assertIs(project_llbg_consensus_benchmark._clean, llbg_consensus_benchmark_utils._clean)
        self.assertIs(project_llbg_consensus_benchmark._safe_float, llbg_consensus_benchmark_utils._safe_float)
        self.assertIs(project_llbg_consensus_benchmark._read_csv_rows, llbg_consensus_benchmark_utils._read_csv_rows)
        self.assertIs(project_llbg_consensus_benchmark._markdown_table, llbg_consensus_benchmark_utils._markdown_table)

    def write_minimal_inputs(self, root: Path):
        _write_csv(
            root / "reports/analysis/llbg_daily_max_reconstruction.csv",
            [
                {
                    "local_date": "2023-01-01",
                    "raw_max_c": "20.0",
                    "raw_max_time_local": "2023-01-01T14:20:00+02:00",
                    "max_preserving_max_c": "20.0",
                    "last_valid_max_c": "19.0",
                    "hybrid_max_c": "20.0",
                    "conflict_count": "0",
                    "last_valid_lost_daily_max": "True",
                },
                {
                    "local_date": "2023-01-02",
                    "raw_max_c": "21.0",
                    "raw_max_time_local": "2023-01-02T13:20:00+02:00",
                    "max_preserving_max_c": "21.0",
                    "last_valid_max_c": "21.0",
                    "hybrid_max_c": "21.0",
                    "conflict_count": "1",
                    "last_valid_lost_daily_max": "False",
                },
                {
                    "local_date": "2026-01-01",
                    "raw_max_c": "22.0",
                    "max_preserving_max_c": "22.0",
                    "last_valid_max_c": "22.0",
                    "hybrid_max_c": "22.0",
                    "conflict_count": "0",
                    "last_valid_lost_daily_max": "False",
                },
            ],
        )
        _write_csv(
            root / "reports/analysis/llbg_max_timeline.csv",
            [
                {
                    "local_date": "2023-01-01",
                    "timeline_status": "ok",
                    "raw_peak_time_local": "2023-01-01T14:20:00+02:00",
                    "max_preserving_peak_time_local": "2023-01-01T14:20:00+02:00",
                    "last_valid_peak_time_local": "2023-01-01T13:50:00+02:00",
                    "hybrid_peak_time_local": "2023-01-01T14:20:00+02:00",
                    "boundary_sensitivity": "False",
                },
                {
                    "local_date": "2023-01-02",
                    "timeline_status": "ok",
                    "raw_peak_time_local": "2023-01-02T23:20:00+02:00",
                    "max_preserving_peak_time_local": "2023-01-02T23:20:00+02:00",
                    "last_valid_peak_time_local": "2023-01-02T23:20:00+02:00",
                    "hybrid_peak_time_local": "2023-01-02T23:20:00+02:00",
                    "boundary_sensitivity": "True",
                },
            ],
        )
        _write_csv(
            root / "reports/analysis/llbg_alert_lag_metrics.csv",
            [
                {
                    "policy": "max_preserving",
                    "segment_type": "overall",
                    "segment_value": "all",
                    "days": "2",
                    "median_peak_timestamp_error_min": "0.0",
                    "p90_abs_peak_timestamp_error_min": "0.0",
                    "not_at_all_rate": "0.000",
                    "boundary_sensitivity_rate": "0.500",
                },
                {
                    "policy": "hybrid",
                    "segment_type": "overall",
                    "segment_value": "all",
                    "days": "2",
                    "median_peak_timestamp_error_min": "0.0",
                    "p90_abs_peak_timestamp_error_min": "0.0",
                    "not_at_all_rate": "0.000",
                    "boundary_sensitivity_rate": "0.500",
                },
                {
                    "policy": "last_valid",
                    "segment_type": "overall",
                    "segment_value": "all",
                    "days": "2",
                    "median_peak_timestamp_error_min": "-30.0",
                    "p90_abs_peak_timestamp_error_min": "30.0",
                    "not_at_all_rate": "0.500",
                    "boundary_sensitivity_rate": "0.500",
                },
            ],
        )
        (root / "forecast_history.json").write_text(
            json.dumps(
                {
                    "LLBG": [
                        {
                            "date": "2026-04-20",
                            "real_max": 21.0,
                            "predicted_max": 21.2,
                            "confidence": 70,
                            "model_maxes": {
                                "gfs_seamless": 20.0,
                                "ecmwf_ifs025": 22.0,
                                "icon_seamless": 21.0,
                            },
                            "actual_peak_local": "14:20",
                        },
                        {
                            "date": "2026-04-21",
                            "real_max": 22.0,
                            "predicted_max": 21.8,
                            "confidence": 65,
                            "model_maxes": {
                                "gfs_seamless": 20.5,
                                "ecmwf_ifs025": 23.0,
                                "icon_seamless": 22.0,
                            },
                            "boundary_risk_status": "high",
                        },
                    ]
                }
            ),
            encoding="utf-8",
        )
        _write_csv(
            root / "reports/analysis/ecmwf_aifs_single_comparison.csv",
            [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv 🇮🇱",
                    "local_date": "2026-04-20",
                    "actual_daymax_c": "21.0",
                    "aifs_single_dailymax_c": "20.5",
                    "aifs_single_error_c": "-0.5",
                    "internal_forecast_max_c": "21.2",
                    "existing_ecmwf_ifs025_c": "22.0",
                }
            ],
        )
        _write_csv(
            root / "reports/analysis/ecmwf_aifs_ens_comparison.csv",
            [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv 🇮🇱",
                    "local_date": "2026-04-20",
                    "actual_daymax_c": "21.0",
                    "aifs_ens_control_dailymax_c": "20.0",
                    "aifs_ens_mean_dailymax_c": "20.2",
                    "aifs_ens_spread_c": "1.0",
                }
            ],
        )

    def test_panel_filters_archive_window_and_keeps_shadow_rows(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self.write_minimal_inputs(root)

            panel = build_benchmark_panel_rows(root)
            archive_days = [row["local_date"] for row in panel if row["section"] == "archive_reconstruction"]

            self.assertEqual(archive_days, ["2023-01-01", "2023-01-02"])
            self.assertTrue(any(row["local_date"] == "2026-04-20" for row in panel))

    def test_scorecard_marks_last_valid_unsafe_and_consensus_shadow_only(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self.write_minimal_inputs(root)

            scorecard = build_layer_scorecard_rows(build_benchmark_panel_rows(root))
            by_layer = {row["layer"]: row for row in scorecard}

            self.assertEqual(by_layer["last_valid_bucket"]["verdict"], "not_reliable_for_hard_max_or_alert_timing")
            self.assertEqual(by_layer["hybrid_bucket"]["verdict"], "trusted_for_archive_max_detection")
            self.assertEqual(by_layer["consensus_all_available"]["verdict"], "shadow_only_until_date_matched_uplift")

    def test_outputs_write_required_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self.write_minimal_inputs(root)

            outputs = build_llbg_consensus_benchmark_outputs(root)

            self.assertTrue(Path(outputs["panel_path"]).exists())
            self.assertTrue(Path(outputs["report_path"]).exists())
            self.assertTrue(Path(outputs["scorecard_path"]).exists())
            self.assertTrue(Path(outputs["timing_path"]).exists())
            self.assertTrue(Path(outputs["recommendation_path"]).exists())


if __name__ == "__main__":
    unittest.main()
