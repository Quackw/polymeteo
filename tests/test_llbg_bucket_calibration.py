import csv
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_bucket_calibration import (  # noqa: E402
    build_daily_max_reconstruction_rows,
    build_hourly_bucket_rows,
    build_llbg_bucket_calibration_outputs,
    build_policy_metric_rows,
    load_llbg_archive_rows,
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


class LLBGArchiveBucketingTests(unittest.TestCase):
    def sample_rows(self):
        return [
            {
                "timestamp_utc": "2023-01-01T08:00:00Z",
                "timestamp_local": "2023-01-01T10:00:00+02:00",
                "temperature_c": "20.0",
                "pressure_hpa": "1010",
                "wind_speed": "5",
                "wind_direction": "90",
                "visibility_m": "10000",
                "source_name": "NOAA_ISD",
                "source_quality": "primary_partial",
                "source_conflict": "",
            },
            {
                "timestamp_utc": "2023-01-01T08:20:00Z",
                "timestamp_local": "2023-01-01T10:20:00+02:00",
                "temperature_c": "22.0",
                "pressure_hpa": "1009",
                "wind_speed": "8",
                "wind_direction": "110",
                "visibility_m": "9900",
                "source_name": "IEM_ASOS",
                "source_quality": "iem_fallback",
                "source_conflict": "temperature_delta_gt_1c",
            },
            {
                "timestamp_utc": "2023-01-01T08:50:00Z",
                "timestamp_local": "2023-01-01T10:50:00+02:00",
                "temperature_c": "21.0",
                "pressure_hpa": "1008",
                "wind_speed": "12",
                "wind_direction": "130",
                "visibility_m": "9000",
                "source_name": "IEM_ASOS",
                "source_quality": "iem_fallback",
                "source_conflict": "",
            },
        ]

    def test_policies_preserve_or_lose_intrahour_peak_as_expected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(root / "reports/analysis/llbg_hourly_archive.csv", self.sample_rows())
            rows = load_llbg_archive_rows(root)

            max_rows = build_hourly_bucket_rows(rows, "max_preserving")
            last_rows = build_hourly_bucket_rows(rows, "last_valid")
            hybrid_rows = build_hourly_bucket_rows(rows, "hybrid")

            self.assertEqual(max_rows[0]["temperature_c"], 22.0)
            self.assertEqual(last_rows[0]["temperature_c"], 21.0)
            self.assertEqual(hybrid_rows[0]["temperature_c"], 22.0)
            self.assertEqual(hybrid_rows[0]["pressure_hpa"], 1008.0)

    def test_daily_reconstruction_marks_last_valid_loss(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(root / "reports/analysis/llbg_hourly_archive.csv", self.sample_rows())
            rows = load_llbg_archive_rows(root)

            daily = build_daily_max_reconstruction_rows(rows)

            self.assertEqual(daily[0]["raw_max_c"], "22.0")
            self.assertEqual(daily[0]["max_preserving_delta_c"], "0.00")
            self.assertEqual(daily[0]["last_valid_delta_c"], "-1.00")
            self.assertEqual(daily[0]["hybrid_delta_c"], "0.00")
            self.assertTrue(daily[0]["last_valid_lost_daily_max"])

    def test_policy_metrics_reject_last_valid_as_daily_max_target(self):
        daily = [
            {
                "raw_max_c": "22.0",
                "max_preserving_max_c": "22.0",
                "last_valid_max_c": "21.0",
                "hybrid_max_c": "22.0",
                "conflict_count": 1,
                "bucket_sensitivity_c": "1.0",
            }
        ]

        metrics = build_policy_metric_rows(daily)
        by_policy = {row["item"]: row for row in metrics}

        self.assertEqual(by_policy["max_preserving"]["verdict"], "approved_shadow")
        self.assertEqual(by_policy["hybrid"]["verdict"], "approved_shadow")
        self.assertEqual(by_policy["last_valid"]["verdict"], "limited_shadow")
        self.assertEqual(by_policy["last_valid"]["max_lost_days"], 1)

    def test_outputs_write_required_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(root / "reports/analysis/llbg_hourly_archive.csv", self.sample_rows())
            _write_csv(
                root / "reports/analysis/polymeteo_temperature_calibration_metrics.csv",
                [
                    {
                        "scope": "station_day_temperature",
                        "segment": "station",
                        "segment_value": "LLBG",
                        "n": "5",
                        "mae": "0.24",
                        "bias": "-0.24",
                        "rmse": "0.27",
                        "contract_hit_rate": "1.0",
                    }
                ],
            )

            outputs = build_llbg_bucket_calibration_outputs(root)

            self.assertTrue(Path(outputs["bucket_policy_path"]).exists())
            self.assertTrue(Path(outputs["shadow_calibration_path"]).exists())
            self.assertTrue(Path(outputs["model_comparison_path"]).exists())
            self.assertTrue(Path(outputs["policy_recommendation_path"]).exists())
            self.assertTrue(Path(outputs["daily_max_reconstruction_path"]).exists())


if __name__ == "__main__":
    unittest.main()
