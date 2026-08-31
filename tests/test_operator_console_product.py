import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_operator_console_product import (  # noqa: E402
    build_city_edge_ranking_rows,
    build_operator_console_product_outputs,
    build_repair_queue_rows,
    build_trend_change_rows,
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


class OperatorConsoleProductTests(unittest.TestCase):
    def test_high_potential_watch_candidate_is_ranked_first(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/trading_console_city_matrix.csv",
                [
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "trading_actionability": "watch_only",
                        "edge_score": "68",
                        "truth_alignment": "pass",
                        "truth_state": "market_confirmed",
                        "settlement_risk": "stable settlement city",
                        "last_alert_timing_quality": "low",
                        "support_noise": "watch",
                        "policy_gate_status": "shadow_only_policy",
                        "preview_status": "blocked",
                        "trading_status": "shadow_only",
                        "source_rows_used": "console,operator,settlement,active,promotion,market_edge",
                        "preview_blocker_classification": "POLICY_REVIEW_CANDIDATE",
                        "manual_watch_bucket": "MANUAL_WATCH_OBSERVE_ONLY",
                        "preview_pressure_class": "shadow_only_policy",
                        "preview_blocking_gates": "shadow_only_policy",
                    },
                    {
                        "icao": "RJTT",
                        "city": "Tokyo",
                        "trading_actionability": "do_not_touch",
                        "edge_score": "5",
                        "truth_alignment": "block",
                        "truth_state": "pending_confirmation",
                        "settlement_risk": "mismatch-prone city",
                        "source_rows_used": "console,operator,settlement",
                        "preview_blocker_classification": "REAL_BLOCK",
                        "manual_watch_bucket": "KEEP_BLOCKED",
                    },
                ],
            )
            _write_csv(
                root / "reports/analysis/city_settlement_profile.csv",
                [
                    {"icao": "UUWW", "settlement_profile": "stable settlement city", "mismatch_frequency": "none_seen"},
                    {"icao": "RJTT", "settlement_profile": "mismatch-prone city", "mismatch_frequency": "active_mismatch"},
                ],
            )

            rows = build_city_edge_ranking_rows(root)

            self.assertEqual(rows[0]["icao"], "UUWW")
            self.assertEqual(rows[0]["edge_bucket"], "high potential")
            self.assertEqual(rows[0]["preview_blocker_classification"], "POLICY_REVIEW_CANDIDATE")
            self.assertEqual(rows[0]["manual_watch_bucket"], "MANUAL_WATCH_OBSERVE_ONLY")
            self.assertEqual(rows[0]["preview_pressure_class"], "shadow_only_policy")
            self.assertEqual(rows[-1]["edge_bucket"], "do not trade")

    def test_display_only_city_gets_compact_reason(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports/analysis/trading_console_city_matrix.csv",
                [
                    {
                        "icao": "LTAC",
                        "city": "Ankara",
                        "trading_actionability": "blocked",
                        "edge_score": "7",
                        "truth_alignment": "watch",
                        "truth_state": "display_only",
                        "settlement_risk": "open-day support city",
                        "last_alert_timing_quality": "high",
                        "support_noise": "watch",
                    }
                ],
            )

            rows = build_city_edge_ranking_rows(root)

            self.assertEqual(rows[0]["why_not_trade_code"], "display_only")
            self.assertIn("display-only", rows[0]["compact_reason"])

    def test_repair_queue_prioritizes_truth_ready_alert_timing(self):
        edge_rows = [
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "why_not_trade_code": "alert timing",
                "alert_timing": "medium",
                "operator_recommendation": "fix_alert_timing",
                "operational_edge_score": 62.0,
                "truth_alignment": "pass",
                "truth_state": "market_confirmed",
                "trading_actionability": "watch_only",
            }
        ]

        rows = build_repair_queue_rows(edge_rows)

        self.assertEqual(rows[0]["priority"], "P0")
        self.assertEqual(rows[0]["expected_impact"], "high")

    def test_repair_queue_keeps_only_top_shadow_hold_item(self):
        edge_rows = [
            {
                "icao": "LTAC",
                "city": "Ankara",
                "why_not_trade_code": "display_only",
                "alert_timing": "high",
                "operator_recommendation": "truth status is display_only",
                "operational_edge_score": 7.0,
                "truth_alignment": "watch",
                "truth_state": "display_only",
                "trading_actionability": "blocked",
            },
            {
                "icao": "EFHK",
                "city": "Helsinki",
                "why_not_trade_code": "display_only",
                "alert_timing": "high",
                "operator_recommendation": "truth status is display_only",
                "operational_edge_score": 3.0,
                "truth_alignment": "watch",
                "truth_state": "display_only",
                "trading_actionability": "blocked",
            },
        ]

        rows = build_repair_queue_rows(edge_rows)

        self.assertEqual([row["icao"] for row in rows], ["LTAC"])

    def test_trend_detects_improvement_and_mismatch(self):
        edge_rows = [
            {
                "icao": "UUWW",
                "city": "Moscow",
                "trading_actionability": "watch_only",
                "why_not_trade_code": "policy gate",
                "alert_timing": "low",
                "support_noise": "watch",
            },
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "trading_actionability": "do_not_touch",
                "why_not_trade_code": "truth mismatch",
                "alert_timing": "low",
                "support_noise": "block",
            },
        ]
        previous = {
            "cities": {
                "UUWW": {"trading_actionability": "blocked", "why_not_trade_code": "display_only", "alert_timing": "high", "support_noise": "watch"},
                "RJTT": {"trading_actionability": "blocked", "why_not_trade_code": "display_only", "alert_timing": "low", "support_noise": "watch"},
            }
        }

        rows = build_trend_change_rows(edge_rows, previous)
        changes = {row["change_type"] for row in rows}

        self.assertIn("city_improved", changes)
        self.assertIn("new_mismatch_appeared", changes)
        self.assertIn("support_noise_changed", changes)

    def test_outputs_write_all_artifacts_and_state(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            outputs = build_operator_console_product_outputs(root)

            self.assertTrue(Path(outputs["summary_path"]).exists())
            self.assertTrue(Path(outputs["edge_ranking_path"]).exists())
            self.assertTrue(Path(outputs["trend_path"]).exists())
            self.assertTrue(Path(outputs["repair_queue_path"]).exists())
            self.assertTrue(Path(outputs["why_not_trade_path"]).exists())
            self.assertTrue(Path(outputs["state_path"]).exists())
            json.loads(Path(outputs["state_path"]).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
