import json
import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_nightly_quality_pack import (  # noqa: E402
    build_delta_summary,
    build_llbg_nightly_quality_pack_outputs,
    build_quality_gates,
)


class LLBGNightlyQualityPackTests(unittest.TestCase):
    def test_quality_gates_keep_missing_settlement_reference_in_caution(self):
        gates = build_quality_gates(
            {
                "archive_row_coverage": 1.0,
                "hourly_bucket_completeness": 0.999,
                "conflict_count": 3,
                "conflict_rate": 0.00004,
                "timestamp_consistency_rate": 1.0,
                "daily_max_reconstruction_error_c": 0.0,
                "daily_max_preservation_rate": 1.0,
                "settlement_overlap_days": 0,
                "settlement_agreement_rate": None,
            }
        )

        self.assertEqual(gates["coverage_gate"]["status"], "pass")
        self.assertEqual(gates["conflict_gate"]["status"], "pass")
        self.assertEqual(gates["daily_max_preservation_gate"]["status"], "pass")
        self.assertEqual(gates["settlement_agreement_gate"]["status"], "needs_reference")

    def test_delta_summary_reports_conflict_and_gate_changes(self):
        current = {
            "recommendation": "caution",
            "metrics": {"conflict_count": 4, "conflict_rate": 0.00008},
            "gates": {"conflict_gate": {"status": "pass"}},
        }
        previous = {
            "recommendation": "go",
            "metrics": {"conflict_count": 3, "conflict_rate": 0.00004},
            "gates": {"conflict_gate": {"status": "pass"}},
        }

        delta = build_delta_summary(current, previous)

        self.assertTrue(delta["has_previous"])
        self.assertEqual(delta["night_over_night_drift"], "meaningful_change")
        self.assertTrue(any("conflict_count changed" in item for item in delta["changes"]))
        self.assertTrue(any("recommendation changed" in item for item in delta["changes"]))

    @unittest.skipUnless(
        (REPO_ROOT / "data/llbg/raw/llbg_noaa_global_hourly_2023-01-01_2025-12-31.json").exists(),
        "optional LLBG historical data package is not installed",
    )
    def test_build_outputs_write_nightly_artifacts_from_real_fixture(self):
        outputs = build_llbg_nightly_quality_pack_outputs(REPO_ROOT)

        for key in [
            "quality_pack_path",
            "quality_pack_csv_path",
            "delta_path",
            "status_json_path",
            "operator_card_path",
        ]:
            self.assertTrue(Path(outputs[key]).exists(), key)

        status = json.loads(Path(outputs["status_json_path"]).read_text(encoding="utf-8"))
        self.assertEqual(status["mode"], "shadow_only")
        self.assertEqual(status["live_runtime_impact"], "none")
        self.assertIn(status["recommendation"], {"go", "caution", "hold"})
        self.assertIn("settlement_agreement_gate", status["gates"])


if __name__ == "__main__":
    unittest.main()
