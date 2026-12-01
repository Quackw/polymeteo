import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_source_reliability import (  # noqa: E402
    build_llbg_source_reliability_outputs,
    build_settlement_crosscheck_rows,
    build_source_reliability_rows,
)


class LLBGSourceReliabilityTests(unittest.TestCase):
    def test_source_reliability_ranks_primary_with_better_coverage(self):
        noaa_rows = []
        iem_rows = []
        canonical = []
        canonical_daily = {}
        for hour in range(24):
            key = f"2023-01-01T{hour:02d}:00:00Z"
            noaa_row = {
                "timestamp_utc": key,
                "timestamp_local": key,
                "local_date": "2023-01-01",
                "local_hour": f"2023-01-01T{hour:02d}:00:00+02:00",
                "source_name": "NOAA_ISD",
                "temperature_c": 20.0 + hour / 10,
                "dew_point_c": 10.0,
                "pressure_hpa": 1010.0,
                "wind_speed": 5.0,
                "visibility_m": 10000.0,
            }
            noaa_rows.append(noaa_row)
            canonical.append(dict(noaa_row))
            canonical_daily["2023-01-01"] = 22.3
            if hour < 12:
                iem_rows.append({**noaa_row, "source_name": "IEM_ASOS", "temperature_c": noaa_row["temperature_c"] + 0.1})

        rows = build_source_reliability_rows(noaa_rows, iem_rows, canonical, canonical_daily)
        by_source = {row["source_name"]: row for row in rows}

        self.assertGreater(float(by_source["NOAA_ISD"]["reliability_score"]), float(by_source["IEM_ASOS"]["reliability_score"]))
        self.assertIn("primary", by_source["NOAA_ISD"]["role"])

    def test_settlement_crosscheck_reports_no_archive_overlap(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            rows = build_settlement_crosscheck_rows(root, {"2023-01-01": 22.0})

            self.assertEqual(rows[0]["divergence_status"], "no_date_matched_settlement_reference")
            self.assertEqual(rows[0]["overlap_days"], 0)

    @unittest.skipUnless(
        (REPO_ROOT / "data/llbg/raw/llbg_noaa_global_hourly_2023-01-01_2025-12-31.json").exists(),
        "optional LLBG historical data package is not installed",
    )
    def test_outputs_write_required_artifacts_from_real_fixture(self):
        outputs = build_llbg_source_reliability_outputs(REPO_ROOT)

        self.assertTrue(Path(outputs["source_reliability_scores_path"]).exists())
        self.assertTrue(Path(outputs["source_reliability_report_path"]).exists())
        self.assertTrue(Path(outputs["settlement_crosscheck_path"]).exists())
        self.assertTrue(Path(outputs["divergence_map_path"]).exists())
        self.assertTrue(Path(outputs["operational_recommendation_path"]).exists())
        self.assertGreaterEqual(outputs["score_rows"], 3)


if __name__ == "__main__":
    unittest.main()
