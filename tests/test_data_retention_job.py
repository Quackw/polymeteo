import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from scripts.data_retention_job import find_retention_candidates, run_data_retention_job


def _write_old_file(path: Path, content: bytes, *, age_days: int = 8) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    old_time = time.time() - age_days * 24 * 60 * 60
    os.utime(path, (old_time, old_time))


class DataRetentionJobTests(unittest.TestCase):
    def test_dry_run_reports_old_grib_without_deleting(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            external = root / "external"
            old_grib = external / "noaa" / "forecast.grib2"
            report = root / "retention.json"
            _write_old_file(old_grib, b"grib-data")

            result = run_data_retention_job(target_dir=external, report_path=report, dry_run=True)

            self.assertEqual(result["candidate_count"], 1)
            self.assertEqual(result["deleted_count"], 0)
            self.assertTrue(old_grib.exists())
            self.assertTrue(report.exists())
            self.assertEqual(json.loads(report.read_text())["candidates"][0]["path"], "external/noaa/forecast.grib2")

    def test_delete_removes_old_raw_weather_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            external = root / "external"
            old_grib = external / "ecmwf" / "field.grb"
            fresh_grib = external / "ecmwf" / "fresh.grb"
            _write_old_file(old_grib, b"old")
            fresh_grib.parent.mkdir(parents=True, exist_ok=True)
            fresh_grib.write_bytes(b"fresh")

            result = run_data_retention_job(target_dir=external, report_path=root / "retention.json", dry_run=False)

            self.assertEqual(result["deleted_count"], 1)
            self.assertFalse(old_grib.exists())
            self.assertTrue(fresh_grib.exists())

    def test_bulky_data_json_is_candidate_but_node_modules_manifest_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            external = root / "external"
            raw_json = external / "raw" / "openmeteo_response.json"
            package_json = external / "vendor" / "node_modules" / "pkg" / "package.json"
            _write_old_file(raw_json, b"x" * 20)
            _write_old_file(package_json, b"x" * 100)

            candidates = find_retention_candidates(target_dir=external, min_api_bytes=10)
            paths = {candidate.path for candidate in candidates}

            self.assertIn("external/raw/openmeteo_response.json", paths)
            self.assertNotIn("external/vendor/node_modules/pkg/package.json", paths)

    def test_rejects_non_external_target(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(ValueError):
                find_retention_candidates(target_dir=Path(tmpdir) / "not_external")


if __name__ == "__main__":
    unittest.main()
