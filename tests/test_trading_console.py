import csv
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_trading_console import build_trading_console_outputs, build_trading_console_rows  # noqa: E402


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


class TradingConsoleTests(unittest.TestCase):
    def test_truth_mismatch_forces_do_not_touch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/operator_city_panel.csv",
                [
                    {
                        "icao": "RJTT",
                        "city": "Tokyo",
                        "current_status": "shadow_only",
                        "truth_alignment": "block",
                        "truth_state": "pending_confirmation",
                        "settlement_state": "mismatch_detected",
                        "readiness_score": "0",
                        "severity": "critical",
                        "recommendation": "gate",
                        "last_critical_mismatch": "truth divergence: settlement_above_proxy",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/city_settlement_profile.csv",
                [
                    {
                        "icao": "RJTT",
                        "city": "Tokyo",
                        "settlement_profile": "mismatch-prone city",
                        "mismatch_frequency": "active_mismatch",
                        "conflict_severity": "critical",
                    }
                ],
            )

            rows = build_trading_console_rows(root)

            self.assertEqual(rows[0]["trading_actionability"], "do_not_touch")
            self.assertEqual(rows[0]["console_bucket"], "critical_cities")

    def test_clean_live_allowed_city_can_be_trade_candidate(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/operator_city_panel.csv",
                [
                    {
                        "icao": "LLBG",
                        "city": "Tel Aviv",
                        "current_status": "ready",
                        "truth_alignment": "pass",
                        "truth_state": "market_confirmed",
                        "settlement_state": "verified_direct",
                        "readiness_score": "0.95",
                        "severity": "low",
                        "recommendation": "ready",
                        "support_noise": "pass",
                        "alert_timing_grade": "low",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/city_settlement_profile.csv",
                [
                    {
                        "icao": "LLBG",
                        "city": "Tel Aviv",
                        "settlement_profile": "stable settlement city",
                        "mismatch_frequency": "none_seen",
                        "conflict_severity": "low",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/active_trading_truth_alignment.csv",
                [
                    {
                        "icao": "LLBG",
                        "city": "Tel Aviv",
                        "current_truth_status": "market_confirmed",
                        "settlement_verification_state": "verified_direct",
                        "divergence_status": "aligned",
                        "trading_status": "ready",
                        "preview_status": "allow",
                    }
                ],
            )

            rows = build_trading_console_rows(root)

            self.assertEqual(rows[0]["trading_actionability"], "trade_candidate")
            self.assertEqual(rows[0]["console_bucket"], "best_candidates_now")

    def test_support_noise_cannot_override_shadow_policy(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/operator_city_panel.csv",
                [
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "current_status": "gate",
                        "truth_alignment": "pass",
                        "truth_state": "market_confirmed",
                        "settlement_state": "verified_direct",
                        "readiness_score": "0.75",
                        "severity": "medium",
                        "recommendation": "monitor",
                        "support_noise": "watch",
                        "alert_timing_grade": "low",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/city_settlement_profile.csv",
                [
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "settlement_profile": "stable settlement city",
                        "mismatch_frequency": "none_seen",
                        "conflict_severity": "low",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/active_trading_truth_alignment.csv",
                [
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "current_truth_status": "market_confirmed",
                        "settlement_verification_state": "verified_direct",
                        "divergence_status": "aligned",
                        "trading_status": "shadow_only",
                        "preview_status": "blocked",
                    }
                ],
            )

            rows = build_trading_console_rows(root)

            self.assertEqual(rows[0]["trading_actionability"], "watch_only")
            self.assertEqual(rows[0]["console_bucket"], "best_candidates_now")
            self.assertNotEqual(rows[0]["trading_actionability"], "trade_candidate")

    def test_preview_blocker_labels_flow_into_console_rows(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/operator_city_panel.csv",
                [
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "current_status": "gate",
                        "truth_alignment": "pass",
                        "truth_state": "market_confirmed",
                        "settlement_state": "verified_direct",
                        "readiness_score": "0.75",
                        "severity": "medium",
                        "recommendation": "monitor",
                        "support_noise": "watch",
                        "alert_timing_grade": "low",
                    }
                ],
            )
            _write_csv(
                root / "reports/trading_readiness/01_preview_gate_blockers.csv",
                [
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "classification": "POLICY_REVIEW_CANDIDATE",
                        "manual_watch_bucket": "MANUAL_WATCH_OBSERVE_ONLY",
                        "pressure_class": "shadow_only_policy",
                        "blocking_gates": "shadow_only_policy",
                        "recommended_action": "add to manual watch board only",
                        "rationale": "policy gate remains",
                        "is_false_positive_block": "no",
                    }
                ],
            )

            rows = build_trading_console_rows(root)

            self.assertEqual(rows[0]["preview_blocker_classification"], "POLICY_REVIEW_CANDIDATE")
            self.assertEqual(rows[0]["manual_watch_bucket"], "MANUAL_WATCH_OBSERVE_ONLY")
            self.assertEqual(rows[0]["preview_pressure_class"], "shadow_only_policy")
            self.assertEqual(rows[0]["preview_blocking_gates"], "shadow_only_policy")
            self.assertEqual(rows[0]["preview_blocker_action"], "add to manual watch board only")
            self.assertEqual(rows[0]["preview_false_positive_block"], "no")

    def test_fix_timing_watch_city_goes_to_promotion_candidates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/operator_city_panel.csv",
                [
                    {
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "current_status": "watch",
                        "truth_alignment": "pass",
                        "truth_state": "market_confirmed",
                        "settlement_state": "verified_direct",
                        "readiness_score": "0.45",
                        "severity": "high",
                        "recommendation": "fix next",
                        "support_noise": "watch",
                        "alert_timing_grade": "high",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/city_settlement_profile.csv",
                [
                    {
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "settlement_profile": "stable settlement city",
                        "mismatch_frequency": "none_seen",
                        "conflict_severity": "low",
                    }
                ],
            )
            _write_csv(
                root / "reports/analysis/active_trading_truth_alignment.csv",
                [
                    {
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "current_truth_status": "market_confirmed",
                        "settlement_verification_state": "verified_direct",
                        "divergence_status": "aligned",
                        "trading_status": "shadow_only",
                        "preview_status": "blocked",
                    }
                ],
            )

            rows = build_trading_console_rows(root)

            self.assertEqual(rows[0]["trading_actionability"], "watch_only")
            self.assertEqual(rows[0]["console_bucket"], "promotion_candidates")

    def test_outputs_write_all_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            outputs = build_trading_console_outputs(root)

            self.assertTrue(Path(outputs["spec_path"]).exists())
            self.assertTrue(Path(outputs["matrix_path"]).exists())
            self.assertTrue(Path(outputs["recommendation_path"]).exists())
            self.assertTrue(Path(outputs["priority_path"]).exists())


if __name__ == "__main__":
    unittest.main()
