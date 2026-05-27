import csv
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_green_cities_night_sweep import (  # noqa: E402
    GREEN_CONTROL_ICAOS,
    build_green_cities_night_sweep_outputs,
    classify_green_city_status,
)


class GreenCitiesNightSweepTests(unittest.TestCase):
    def test_classify_marks_source_deterioration_as_caution(self):
        status, reason = classify_green_city_status(
            {
                "divergence_status": "aligned",
                "settlement_agreement_rate": 1.0,
                "source_quality_grade": "D",
                "source_continuity_score": 0.37,
                "recent_conflict_density": 0.6,
                "support_noise_score": 3.0,
                "alert_timing_severity": "low",
                "alert_lag_min": 0.0,
                "max_detection_lag_min": 0.0,
                "false_upside_after_closeout_flag": False,
            }
        )

        self.assertEqual(status, "GREEN-CAUTION")
        self.assertIn("source quality", reason)

    def test_classify_marks_timing_gap_as_watch(self):
        status, reason = classify_green_city_status(
            {
                "divergence_status": "aligned",
                "settlement_agreement_rate": 1.0,
                "source_quality_grade": "B",
                "source_continuity_score": 0.95,
                "recent_conflict_density": 0.1,
                "support_noise_score": 4.0,
                "alert_timing_severity": "high",
                "alert_lag_min": 30.0,
                "max_detection_lag_min": 0.0,
                "false_upside_after_closeout_flag": False,
            }
        )

        self.assertEqual(status, "GREEN-WATCH")
        self.assertIn("alert timing", reason)

    def test_build_outputs_write_requested_artifacts(self):
        outputs = build_green_cities_night_sweep_outputs(REPO_ROOT)

        for key in [
            "status_md_path",
            "status_csv_path",
            "drift_csv_path",
            "support_readiness_path",
            "exceptions_path",
        ]:
            self.assertTrue(Path(outputs[key]).exists(), key)

        with Path(outputs["status_csv_path"]).open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))

        self.assertEqual(len(rows), len(GREEN_CONTROL_ICAOS))
        self.assertEqual({row["icao"] for row in rows}, set(GREEN_CONTROL_ICAOS))
        self.assertTrue(all(row["green_status"] in {"GREEN-STABLE", "GREEN-WATCH", "GREEN-CAUTION"} for row in rows))


if __name__ == "__main__":
    unittest.main()
