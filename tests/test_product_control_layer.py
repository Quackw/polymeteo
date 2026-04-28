from __future__ import annotations

import csv
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import project_product_control_layer as pcl


def write_rows(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class ProductControlLayerTests(unittest.TestCase):
    def test_priority_score_rewards_impact_and_penalizes_effort(self) -> None:
        high = pcl.priority_score(impact=5.0, confidence=0.9, effort=2.0)
        low = pcl.priority_score(impact=2.0, confidence=0.9, effort=4.0)

        self.assertGreater(high, low)

    def test_revenue_multiplier_boosts_trading_blockers(self) -> None:
        self.assertGreater(pcl.revenue_multiplier("blocks_trading"), pcl.revenue_multiplier("cleanup"))
        self.assertGreater(pcl.revenue_multiplier("blocks_trading"), pcl.revenue_multiplier("reduces_edge"))

    def test_run_generates_backlog_and_registry_outputs(self) -> None:
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            analysis = base / "reports" / "analysis"
            write_rows(
                analysis / "reliability_gate_matrix.csv",
                [
                    "city_key",
                    "city",
                    "reliability",
                    "best_source",
                    "weakest_link",
                    "trading_ok",
                    "completeness_status",
                    "settlement_gate",
                    "next_action",
                ],
                [
                    {
                        "city_key": "EGLC",
                        "city": "London",
                        "reliability": "TRADING_LOCKED",
                        "best_source": "WU/EGLC",
                        "weakest_link": "WU/archive settlement mismatch",
                        "trading_ok": "no",
                        "completeness_status": "COMPLETE",
                        "settlement_gate": "FAIL",
                        "next_action": "collect more WU closeouts",
                    }
                ],
            )
            write_rows(
                analysis / "source_preflight_matrix.csv",
                [
                    "source",
                    "status",
                    "can_connect",
                    "auth_status",
                    "latest_success_at",
                    "latest_error",
                    "latency_ms",
                    "freshness_age",
                    "usable_for_runtime",
                    "usable_for_settlement",
                    "usable_for_trading_evidence",
                    "notes",
                ],
                [
                    {
                        "source": "CheckWX fallback",
                        "status": "OK",
                        "can_connect": "true",
                        "auth_status": "present",
                        "latest_success_at": "2026-04-27T20:40:00Z",
                        "latest_error": "n/a",
                        "latency_ms": "200",
                        "freshness_age": "0s",
                        "usable_for_runtime": "true",
                        "usable_for_settlement": "false",
                        "usable_for_trading_evidence": "true",
                        "notes": "ok",
                    }
                ],
            )
            write_rows(
                analysis / "settlement_evidence_freshness_matrix.csv",
                [
                    "city_key",
                    "city",
                    "latest_settlement_evidence_date",
                    "settlement_sample_size",
                    "match_rate",
                    "latest_clob_snapshot_date",
                    "clob_sample_size",
                    "readiness_gate_status",
                    "notes",
                ],
                [
                    {
                        "city_key": "EGLC",
                        "city": "London",
                        "latest_settlement_evidence_date": "2026-04-24",
                        "settlement_sample_size": "30",
                        "match_rate": "16/30",
                        "latest_clob_snapshot_date": "2026-04-27",
                        "clob_sample_size": "8",
                        "readiness_gate_status": "FAIL",
                        "notes": "mismatch unresolved",
                    }
                ],
            )
            write_rows(
                analysis / "verification_learning_coverage.csv",
                [
                    "field",
                    "module_or_layer",
                    "rows_checked",
                    "non_null_rows",
                    "completeness_pct",
                    "coverage_status",
                    "learning_impact",
                ],
                [
                    {
                        "field": "peak_timing_error",
                        "module_or_layer": "nightly_verification",
                        "rows_checked": "10",
                        "non_null_rows": "2",
                        "completeness_pct": "20.0",
                        "coverage_status": "too_sparse",
                        "learning_impact": "timing weak",
                    }
                ],
            )
            write_rows(
                analysis / "clob_snapshot_integrity_matrix.csv",
                [
                    "city_key",
                    "city",
                    "source_file",
                    "unique_market_snapshots",
                    "bucket_rows",
                    "unique_closed_markets",
                    "unique_start_snapshots",
                    "unique_closeout_snapshots",
                    "latest_market_snapshot_date",
                    "gate_uses_unique_snapshots",
                    "integrity_status",
                    "notes",
                ],
                [
                    {
                        "city_key": "EGLC",
                        "city": "London",
                        "source_file": "test",
                        "unique_market_snapshots": "8",
                        "bucket_rows": "66",
                        "unique_closed_markets": "2",
                        "unique_start_snapshots": "0",
                        "unique_closeout_snapshots": "2",
                        "latest_market_snapshot_date": "2026-04-27",
                        "gate_uses_unique_snapshots": "yes",
                        "integrity_status": "PASS",
                        "notes": "ok",
                    }
                ],
            )

            result = pcl.run_product_control_layer(
                base,
                datetime(2026, 4, 27, 21, 0, tzinfo=timezone.utc),
            )

            self.assertGreater(result["backlog_items"], 0)
            self.assertTrue((analysis / "product_backlog_queue.csv").exists())
            self.assertTrue((analysis / "product_priorities_today.md").exists())
            self.assertTrue((analysis / "do_not_touch_registry.md").exists())

            backlog = (analysis / "product_backlog_queue.csv").read_text(encoding="utf-8")
            self.assertIn("London", backlog)
            self.assertIn("blocks_trading", backlog)

    def test_do_not_touch_registry_mentions_live_truth_and_autotrading(self) -> None:
        text = pcl.render_do_not_touch_registry(datetime(2026, 4, 27, 21, 0, tzinfo=timezone.utc))

        self.assertIn("live truth contract", text)
        self.assertIn("auto-trading", text)
        self.assertIn("no new execution path", text)


if __name__ == "__main__":
    unittest.main()
