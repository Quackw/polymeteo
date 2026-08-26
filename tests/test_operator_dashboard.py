import csv
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_operator_dashboard import (  # noqa: E402
    build_operator_city_panel_rows,
    build_operator_dashboard_outputs,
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


class OperatorDashboardTests(unittest.TestCase):
    def test_truth_mismatch_becomes_gate_recommendation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/city_promotion_matrix.csv",
                [
                    {
                        "icao": "RJTT",
                        "city": "Tokyo",
                        "current_status": "shadow_only",
                        "truth_alignment": "block",
                        "settlement_maturity": "block",
                        "alert_timing_quality": "pass",
                        "support_noise": "watch",
                        "verification_strength": "watch",
                        "backtest_maturity": "watch",
                        "settlement_reason": "settlement state is mismatch_detected",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/nightly_cases.csv",
                [
                    {
                        "icao": "RJTT",
                        "city": "Tokyo",
                        "current_truth_status": "pending_confirmation",
                        "current_source_state": "mismatch_detected",
                        "divergence_status": "settlement_above_proxy",
                        "divergence_severity": "critical",
                    }
                ],
            )

            rows = build_operator_city_panel_rows(root)

            self.assertEqual(rows[0]["recommendation"], "gate")
            self.assertEqual(rows[0]["severity"], "critical")
            self.assertIn("truth divergence", rows[0]["last_critical_mismatch"])

    def test_alert_timing_block_becomes_fix_next_when_truth_is_not_blocked(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/city_promotion_matrix.csv",
                [
                    {
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "current_status": "watch",
                        "truth_alignment": "pass",
                        "settlement_maturity": "pass",
                        "alert_timing_quality": "block",
                        "alert_timing_reason": "alert timing severity is high: no_prealert_gap",
                        "support_noise": "watch",
                        "verification_strength": "watch",
                        "backtest_maturity": "watch",
                    }
                ],
            )

            rows = build_operator_city_panel_rows(root)

            self.assertEqual(rows[0]["recommendation"], "fix next")
            self.assertEqual(rows[0]["severity"], "high")
            self.assertEqual(rows[0]["trade_use"], "too_early")

    def test_ready_requires_clean_readiness_and_no_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/city_promotion_matrix.csv",
                [
                    {
                        "icao": "LLBG",
                        "city": "Tel Aviv",
                        "current_status": "ready",
                        "truth_alignment": "pass",
                        "settlement_maturity": "pass",
                        "alert_timing_quality": "pass",
                        "support_noise": "pass",
                        "verification_strength": "pass",
                        "backtest_maturity": "pass",
                    }
                ],
            )

            rows = build_operator_city_panel_rows(root)

            self.assertEqual(rows[0]["recommendation"], "ready")
            self.assertEqual(rows[0]["trade_use"], "possible_trade_use")

    def test_outputs_write_all_operator_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            outputs = build_operator_dashboard_outputs(root)

            self.assertTrue(Path(outputs["spec_path"]).exists())
            self.assertTrue(Path(outputs["panel_path"]).exists())
            self.assertTrue(Path(outputs["queue_path"]).exists())
            self.assertTrue(Path(outputs["health_path"]).exists())


if __name__ == "__main__":
    unittest.main()
