from __future__ import annotations

import unittest

from scripts import polymeteo_hardened_floor_policy_resolution as resolution

HISTORICAL_INPUTS_AVAILABLE = (
    (resolution.REPO_ROOT / resolution.FLOOR_FORENSICS_CASES).exists()
    and (resolution.REPO_ROOT / resolution.DECISION_GRADE_SUMMARY).exists()
)

class HardenedFloorPolicyResolutionTests(unittest.TestCase):
    @unittest.skipUnless(
        HISTORICAL_INPUTS_AVAILABLE,
        "optional historical floor-policy data package is not installed",
    )
    def test_floor_hotspot_cases_remain_isolate_only(self) -> None:
        rows = resolution.floor_hotspot_cases()
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(row["recommendation"] == "isolate" for row in rows))
        self.assertEqual(resolution.floor_positive_case_count(rows), 0)

    @unittest.skipUnless(
        HISTORICAL_INPUTS_AVAILABLE,
        "optional historical floor-policy data package is not installed",
    )
    def test_signal_policy_overall_still_blocks_best_signal_upgrade(self) -> None:
        city_rows = resolution.load_city_rows()
        signal_rows = resolution.signal_policy_rows(city_rows, resolution.signal_segment_pairs())
        overall = next(row for row in signal_rows if row["scope"] == "overall_closeout")

        self.assertEqual(overall["proof_status"], "blocked_best_not_proven")
        self.assertIsNotNone(overall["best_hit_rate"])
        self.assertIsNotNone(overall["last_hit_rate"])
        self.assertLess(overall["best_hit_rate"], overall["last_hit_rate"])
        self.assertGreaterEqual(overall["comparable_n"], 30)

    @unittest.skipUnless(
        HISTORICAL_INPUTS_AVAILABLE,
        "optional historical floor-policy data package is not installed",
    )
    def test_station_correction_is_inspection_only_for_true_residual_cases(self) -> None:
        rows = resolution.station_correction_rows(resolution.load_city_rows())
        by_icao = {row["icao"]: row for row in rows}

        self.assertTrue(by_icao["EFHK"]["inspection_eligible"])
        self.assertFalse(by_icao["LTAC"]["inspection_eligible"])
        self.assertFalse(by_icao["LTFM"]["inspection_eligible"])
        self.assertFalse(by_icao["LLBG"]["inspection_eligible"])
        self.assertFalse(by_icao["UUWW"]["inspection_eligible"])

    def test_decision_states_keep_current_candidate_blocked(self) -> None:
        rows = resolution.decision_state_rows()
        by_direction = {row["direction"]: row for row in rows}

        self.assertEqual(by_direction["current_calibration_candidate"]["state"], "blocked")
        self.assertEqual(by_direction["narrow_floor_policy_replay"]["state"], "eligible_for_replay")
        self.assertEqual(by_direction["observed_floor_default_behavior"]["state"], "blocked")
        self.assertEqual(by_direction["best_signal_rollout_policy"]["state"], "blocked")

    def test_failure_state_policy_keeps_runtime_and_staging_blocked(self) -> None:
        rows = resolution.failure_state_rows()
        by_item = {row["blocked_item"]: row for row in rows}

        self.assertTrue(by_item["runtime calibration changes"]["baseline_stays"])
        self.assertTrue(by_item["staging promotion"]["baseline_stays"])
        self.assertEqual(
            by_item["observed-floor defaulting"]["inspect_only_status"],
            "floor behavior remains isolated",
        )

    def test_unblock_rows_keep_signal_and_station_paths_path_specific(self) -> None:
        rows = resolution.unblock_criteria_rows()
        by_id = {row["criterion_id"]: row for row in rows}

        self.assertEqual(by_id["UBL-001"]["mandatory_status"], "mandatory")
        self.assertEqual(by_id["UBL-005"]["path"], "signal_policy")
        self.assertIn("path-specific", by_id["UBL-005"]["mandatory_status"])
        self.assertEqual(by_id["UBL-006"]["path"], "station_correction")


if __name__ == "__main__":
    unittest.main()
