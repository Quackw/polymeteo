from __future__ import annotations

import unittest

from scripts import build_london_operational_watch as watch


class LondonOperationalWatchTests(unittest.TestCase):
    def test_operational_status_waits_when_no_post_guard_closeouts_exist(self) -> None:
        rows = [
            {
                "local_date": "2026-04-24",
                "classification": "no_root_cause_mismatch_detected",
                "closeout_audit_status": "finalized",
                "runtime_actual_daymax_c": "18.0",
                "wu_summary_max_c": "19.0",
                "archive_raw_max_c": "18.0",
            }
        ]

        status = watch.classify_operational_status(rows)

        self.assertEqual(status["status"], "wait_for_guarded_closeouts")
        self.assertEqual(status["post_guard_clean_streak"], 0)

    def test_operational_status_holds_when_guard_blocks_fresh_case(self) -> None:
        rows = [
            {
                "local_date": "2026-04-25",
                "classification": "non_monotonic_day_max_reset_detected",
                "closeout_audit_status": "blocked_truth_path_loss",
            }
        ]

        status = watch.classify_operational_status(rows)

        self.assertEqual(status["status"], "guard_working_hold")
        self.assertIn("guard caught", status["recommendation"])

    def test_operational_status_marks_watch_review_after_clean_guarded_streak(self) -> None:
        rows = [
            {
                "local_date": f"2026-04-{day:02d}",
                "classification": "no_root_cause_mismatch_detected",
                "closeout_audit_status": "finalized",
            }
            for day in range(25, 32)
        ]

        status = watch.classify_operational_status(rows)

        self.assertEqual(status["status"], "watch_review_candidate")
        self.assertEqual(status["post_guard_clean_streak"], watch.TARGET_CLEAN_GUARDED_CLOSEOUTS)


if __name__ == "__main__":
    unittest.main()
