from __future__ import annotations

import unittest

from scripts import build_london_truth_path_root_cause as london


class LondonTruthPathRootCauseTests(unittest.TestCase):
    def test_detects_non_monotonic_day_max_reset(self) -> None:
        points = [
            {"timestamp_utc": "2026-04-23T12:00:00Z", "local_time": "13:00", "observed_day_max_c": 16.0},
            {"timestamp_utc": "2026-04-23T15:00:00Z", "local_time": "16:00", "observed_day_max_c": 18.0},
            {
                "timestamp_utc": "2026-04-23T18:35:00Z",
                "local_time": "19:35",
                "observed_day_max_c": 12.0,
                "market_reference_max_c": 18.0,
                "temperature_truth_status": "wu_source_open_day",
            },
        ]

        resets = london.detect_non_monotonic_resets(points)

        self.assertEqual(len(resets), 1)
        self.assertEqual(resets[0]["previous_high_c"], 18.0)
        self.assertEqual(resets[0]["reset_day_max_c"], 12.0)
        self.assertEqual(resets[0]["drop_c"], 6.0)

    def test_classifier_marks_closeout_that_used_reset_day_max(self) -> None:
        classification = london.classify_truth_path_case(
            archive_max=18.0,
            wu_max=18.0,
            snapshot_max=18.0,
            latest_snapshot_day_max=10.0,
            latest_market_reference=18.0,
            runtime_actual=10.0,
            closeout_day_max=10.0,
            reset_count=3,
        )

        self.assertEqual(classification, "runtime_closeout_used_reset_day_max")

    def test_classifier_keeps_wu_archive_divergence_separate(self) -> None:
        classification = london.classify_truth_path_case(
            archive_max=16.0,
            wu_max=18.0,
            snapshot_max=18.0,
            latest_snapshot_day_max=18.0,
            latest_market_reference=18.0,
            runtime_actual=18.0,
            closeout_day_max=18.0,
            reset_count=0,
        )

        self.assertEqual(classification, "archive_wu_divergent")


if __name__ == "__main__":
    unittest.main()
