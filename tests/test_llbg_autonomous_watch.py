import csv
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_autonomous_watch import (  # noqa: E402
    build_llbg_autonomous_watch_outputs,
    classify_watch_verdict,
)


class LLBGAutonomousWatchTests(unittest.TestCase):
    def test_classify_watch_verdict_keeps_small_alignment_tail_out_of_red(self):
        verdict = classify_watch_verdict(
            archive_summary={"archive_state": "stable", "duplicate_timestamps": 0, "utc_local_alignment_failures": 16, "conflict_rate": 0.00004},
            best_bucket={"policy": "max_preserving"},
            raw_source={"source_name": "NOAA_ISD"},
            timing_best_bucket={"not_at_all_rate": "0.000", "p90_abs_peak_timestamp_error_min": "30.0"},
            consensus_summary={"consensus_gap": True, "ecmwf_peak_gap": True},
            quality_status={"gates": {"settlement_agreement_gate": {"status": "needs_reference"}}},
        )

        self.assertEqual(verdict["state"], "YELLOW")
        self.assertNotIn("source issue", verdict["issue_categories"])

    def test_classify_watch_verdict_stays_yellow_when_settlement_reference_is_missing(self):
        verdict = classify_watch_verdict(
            archive_summary={"archive_state": "stable", "duplicate_timestamps": 0, "utc_local_alignment_failures": 0, "conflict_rate": 0.0},
            best_bucket={"policy": "max_preserving"},
            raw_source={"source_name": "NOAA_ISD"},
            timing_best_bucket={"not_at_all_rate": "0.000", "p90_abs_peak_timestamp_error_min": "30.0"},
            consensus_summary={"consensus_gap": True, "ecmwf_peak_gap": False},
            quality_status={"gates": {"settlement_agreement_gate": {"status": "needs_reference"}}},
        )

        self.assertEqual(verdict["state"], "YELLOW")
        self.assertIn("model disagreement", verdict["issue_categories"])
        self.assertIn("settlement sensitivity", verdict["issue_categories"])

    def test_build_outputs_write_requested_artifacts(self):
        outputs = build_llbg_autonomous_watch_outputs(REPO_ROOT)

        for key in [
            "watch_md_path",
            "watch_csv_path",
            "bucket_rank_path",
            "source_trust_refresh_path",
            "timing_lag_audit_path",
            "consensus_refresh_path",
        ]:
            self.assertTrue(Path(outputs[key]).exists(), key)

        with Path(outputs["watch_csv_path"]).open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))

        self.assertEqual(len(rows), 1)
        self.assertIn(rows[0]["state"], {"GREEN", "YELLOW", "RED"})
        self.assertEqual(rows[0]["icao"], "LLBG")
        self.assertEqual(rows[0]["live_runtime_impact"], "none")


if __name__ == "__main__":
    unittest.main()
