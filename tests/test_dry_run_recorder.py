import json
import tempfile
import unittest
from pathlib import Path

from monitoring.project_dry_run_recorder import _contract_bucket_values, record_trade_feed_dry_run
from scripts.pnl_grader import _contract_yes_resolved


class DryRunRecorderTests(unittest.TestCase):
    def _feed(self, decision="BUY", edge=0.18):
        return {
            "generated_at_utc": "2026-05-04T09:00:00Z",
            "cities": [
                {
                    "icao": "UUWW",
                    "city": "Moscow",
                    "updated_at_utc": "2026-05-04T09:00:00Z",
                    "wu_history_target_local_date": "2026-05-04",
                    "decision": decision,
                    "decision_reason": "edge confirmed",
                    "decision_score": 3.0,
                    "contract_label": "25",
                    "edge_pct": edge,
                    "market_prob": 0.31,
                    "our_prob": 0.49,
                    "current_temp": 23.0,
                    "day_max": 23.0,
                    "predicted_max": 24.8,
                    "confidence": 82,
                    "boundary_margin": -0.2,
                    "range_state": "soft_rise",
                    "range_hint": "верхний сосед жив только при продолжении прогрева",
                    "model_divergence": "low",
                    "source_quality_grade": "B",
                    "preview_status": "blocked",
                    "preview_allowed_mode": "shadow",
                    "preview_blocking_gates": "shadow_only_policy",
                    "temperature_truth_status": "direct_observation",
                    "temperature_decision_ladder": "market_confirmed",
                    "resolution_guard_blocked": False,
                    "odds_status": "live_quotes",
                    "odds_live_quote_count": 11,
                }
            ],
        }

    def test_buy_signal_logs_audit_and_paper_trade_once(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            summary = record_trade_feed_dry_run(
                self._feed(),
                state_path=root / "state.json",
                signal_audit_path=root / "dry_run_signal_audit.jsonl",
                feature_log_path=root / "dry_run_feature_log.jsonl",
                operator_report_path=root / "dry_run_operator_report.md",
                ledger_path=root / "dry_run_ledger.jsonl",
            )
            second = record_trade_feed_dry_run(
                self._feed(),
                state_path=root / "state.json",
                signal_audit_path=root / "dry_run_signal_audit.jsonl",
                feature_log_path=root / "dry_run_feature_log.jsonl",
                operator_report_path=root / "dry_run_operator_report.md",
                ledger_path=root / "dry_run_ledger.jsonl",
            )

            audit_rows = [json.loads(line) for line in (root / "dry_run_signal_audit.jsonl").read_text().splitlines()]
            report_text = (root / "dry_run_operator_report.md").read_text(encoding="utf-8")
            self.assertEqual(summary["signal_audit_rows"], 1)
            self.assertEqual(summary["ledger_rows"], 1)
            self.assertEqual(second["signal_audit_rows"], 0)
            self.assertEqual(second["ledger_rows"], 0)
            self.assertEqual(audit_rows[0]["decision"], "BUY")
            self.assertEqual(audit_rows[0]["contract_label"], "25")
            self.assertIn("Temp read", report_text)
            self.assertIn("Regime", report_text)
            self.assertIn("Guard", report_text)
            self.assertIn("main 25°C", report_text)
            self.assertIn("soft_rise", report_text)

    def test_no_trade_with_edge_logs_audit_but_not_paper_trade(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            summary = record_trade_feed_dry_run(
                self._feed(decision="NO_TRADE", edge=0.16),
                state_path=root / "state.json",
                signal_audit_path=root / "dry_run_signal_audit.jsonl",
                feature_log_path=root / "dry_run_feature_log.jsonl",
                operator_report_path=root / "dry_run_operator_report.md",
                ledger_path=root / "dry_run_ledger.jsonl",
            )

            audit_rows = [json.loads(line) for line in (root / "dry_run_signal_audit.jsonl").read_text().splitlines()]
            self.assertEqual(summary["signal_audit_rows"], 1)
            self.assertEqual(summary["ledger_rows"], 0)
            self.assertEqual(audit_rows[0]["decision"], "NO_TRADE")

    def test_live_odds_write_actual_and_neighbor_coverage_rows(self):
        feed = self._feed(decision="NO_TRADE", edge=0.0)
        feed["cities"][0].update(
            {
                "current_temp": 23.1,
                "day_max": 24.0,
                "predicted_max": 24.7,
                "contract_label": "30",
                "market_prob": 0.02,
                "live_odds": {"23": 0.05, "24": 0.42, "25": 0.28, "26": 0.08, "30": 0.01},
            }
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            summary = record_trade_feed_dry_run(
                feed,
                state_path=root / "state.json",
                signal_audit_path=root / "dry_run_signal_audit.jsonl",
                feature_log_path=root / "dry_run_feature_log.jsonl",
                operator_report_path=root / "dry_run_operator_report.md",
                ledger_path=root / "dry_run_ledger.jsonl",
            )
            rows = [json.loads(line) for line in (root / "dry_run_feature_log.jsonl").read_text().splitlines()]

            coverage = [row for row in rows if row.get("dry_run_source") == "trade_feed_market_coverage"]
            self.assertGreaterEqual(summary["feature_log_rows"], 4)
            self.assertEqual({row["contract_label"] for row in coverage}, {"23", "24", "25", "26"})
            self.assertTrue(any(24 in row.get("market_bucket_values", []) for row in coverage))
            self.assertFalse(any(row["contract_label"] == "30" for row in coverage))

    def test_contract_resolution_supports_exact_and_tails(self):
        self.assertTrue(_contract_yes_resolved(25.2, 25.0, "25"))
        self.assertFalse(_contract_yes_resolved(24.4, 25.0, "25"))
        self.assertTrue(_contract_yes_resolved(25.0, 24.0, "≥24"))
        self.assertTrue(_contract_yes_resolved(18.0, 20.0, "≤20"))

    def test_contract_bucket_values_support_us_ranges(self):
        self.assertEqual(_contract_bucket_values("62-63°F"), [62, 63])
        self.assertEqual(_contract_bucket_values("66-67°F"), [66, 67])
        self.assertEqual(_contract_bucket_values("≥72°F"), [72])


if __name__ == "__main__":
    unittest.main()
