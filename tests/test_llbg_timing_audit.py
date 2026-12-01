import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_bucket_calibration import load_llbg_archive_rows  # noqa: E402
from analysis.project_llbg_timing_audit import (  # noqa: E402
    build_alert_lag_metric_rows,
    build_llbg_timing_audit_outputs,
    build_max_timeline_rows,
)


@unittest.skipUnless(
    (REPO_ROOT / "data/llbg/raw/llbg_noaa_global_hourly_2023-01-01_2025-12-31.json").exists(),
    "optional LLBG historical data package is not installed",
)
class LLBGTimingAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive_rows = load_llbg_archive_rows(REPO_ROOT)
        cls.timeline_rows = build_max_timeline_rows(cls.archive_rows)
        cls.metric_rows = build_alert_lag_metric_rows(cls.timeline_rows)

    def _overall_metric(self, policy):
        for row in self.metric_rows:
            if row["policy"] == policy and row["segment_type"] == "overall" and row["segment_value"] == "all":
                return row
        self.fail(f"missing overall metric row for {policy}")

    def test_timeline_is_limited_to_requested_local_date_window(self):
        dates = [row["local_date"] for row in self.timeline_rows]

        self.assertEqual(dates[0], "2023-01-01")
        self.assertEqual(dates[-1], "2025-12-31")
        self.assertEqual(len(self.timeline_rows), 1096)

    def test_bucket_policy_timing_impact_is_explicit(self):
        last_valid = self._overall_metric("last_valid")
        hybrid = self._overall_metric("hybrid")
        max_preserving = self._overall_metric("max_preserving")

        self.assertGreater(float(last_valid["not_at_all_rate"]), 0.0)
        self.assertEqual(float(hybrid["not_at_all_rate"]), 0.0)
        self.assertEqual(float(max_preserving["not_at_all_rate"]), 0.0)
        self.assertGreater(float(last_valid["intra_hour_peak_loss_rate"]), 0.0)

    def test_outputs_write_required_artifacts(self):
        outputs = build_llbg_timing_audit_outputs(REPO_ROOT)

        self.assertEqual(outputs["timeline_rows"], 1096)
        self.assertGreater(outputs["metric_rows"], 0)
        for key in [
            "timeline_path",
            "metrics_path",
            "audit_path",
            "boundary_review_path",
            "recommendation_path",
        ]:
            self.assertTrue(Path(outputs[key]).exists(), key)


if __name__ == "__main__":
    unittest.main()
