import csv
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_backtest_operations import (  # noqa: E402
    build_backtest_lineage_rows,
    build_backtest_operations_outputs,
    build_closeout_accumulator_rows,
    build_promotion_criteria_rows,
    classify_closeout_accumulation,
    evaluate_promotion_criteria,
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


class BacktestOperationsTests(unittest.TestCase):
    def test_closeout_accumulator_marks_pending_snapshot_days(self):
        context = {
            "snapshot_rows": [
                {"icao": "LLBG", "city": "Tel Aviv", "localdate": "2026-04-20"},
                {"icao": "LLBG", "city": "Tel Aviv", "localdate": "2026-04-21"},
            ],
            "daily_rows": [
                {"icao": "LLBG", "city": "Tel Aviv", "localdate": "2026-04-20"},
            ],
            "station_day_rows": [
                {"icao": "LLBG", "city": "Tel Aviv", "localdate": "2026-04-20"},
            ],
            "guard_rows": [],
        }

        rows = build_closeout_accumulator_rows(context)

        self.assertEqual(rows[0]["pending_closeout_days"], 1)
        self.assertEqual(rows[0]["accumulation_status"], "waiting_closeout")
        self.assertIn("2026-04-21", rows[0]["pending_dates"])

    def test_closeout_classifier_can_be_walk_forward_ready(self):
        status, reason = classify_closeout_accumulation(
            matched_days=8,
            pending_days=0,
            latest_snapshot_date="2026-04-24",
            latest_closeout_date="2026-04-24",
        )

        self.assertEqual(status, "walk_forward_ready")
        self.assertIn("walk-forward", reason)

    def test_historical_gaps_do_not_look_like_current_closeout_wait(self):
        status, reason = classify_closeout_accumulation(
            matched_days=8,
            pending_days=2,
            latest_snapshot_date="2026-04-24",
            latest_closeout_date="2026-04-24",
            current_day_pending=False,
            historical_gap_days=2,
        )

        self.assertEqual(status, "walk_forward_ready_with_archival_gaps")
        self.assertIn("backfill old", reason)

    def test_promotion_is_blocked_by_global_gate_even_when_city_metrics_are_clean(self):
        row = evaluate_promotion_criteria(
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "station_day_n": "9",
                "mae": "0.20",
                "bias": "-0.10",
                "contract_hit_rate": "0.90",
                "overforecast_share": "0.40",
                "backtest_guard_status": "support_ready",
                "global_calibration_gate_status": "blocked",
            },
            {"icao": "LLBG", "pending_closeout_days": "0", "matched_closeout_days": "9"},
        )

        self.assertEqual(row["promotion_status"], "blocked_global_gate")
        self.assertIn("need global calibration gate unblocked", row["missing_evidence"])
        self.assertNotIn("need latest snapshot day closeout", row["missing_evidence"])

    def test_promotion_candidate_requires_all_city_and_global_checks(self):
        row = evaluate_promotion_criteria(
            {
                "icao": "UUWW",
                "city": "Moscow",
                "station_day_n": "9",
                "mae": "0.20",
                "bias": "-0.10",
                "contract_hit_rate": "0.80",
                "overforecast_share": "0.40",
                "backtest_guard_status": "support_ready",
                "global_calibration_gate_status": "candidate",
            },
            {"icao": "UUWW", "pending_closeout_days": "0", "matched_closeout_days": "9"},
        )

        self.assertEqual(row["promotion_status"], "promotion_candidate")
        self.assertEqual(row["allowed_next_step"], "controlled_shadow_candidate")

    def test_lineage_distinguishes_snapshot_daily_matched_and_walk_forward_n(self):
        rows = build_backtest_lineage_rows(
            {
                "dataset_summary": {
                    "snapshot_rows": 12,
                    "snapshot_station_days": 6,
                    "daily_rows": 4,
                    "daily_station_days": 4,
                    "matched_station_days": 3,
                },
                "intervention_rows": [
                    {"table": "variant_comparison", "variant": "baseline", "n": "34"},
                    {"table": "acceptance_gate", "variant": "confidence_cap", "accepted_candidate": "False"},
                ],
                "guard_rows": [{"icao": "LLBG"}],
            }
        )
        by_layer = {row["layer"]: row for row in rows}

        self.assertEqual(by_layer["intraday_snapshots"]["rows"], 12)
        self.assertEqual(by_layer["matched_station_days"]["station_days"], 3)
        self.assertEqual(by_layer["walk_forward_subset"]["rows"], 34)
        self.assertEqual(by_layer["acceptance_gate"]["rows"], 1)

    def test_build_outputs_writes_all_backtest_operation_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports" / "analysis" / "backtest_runtime_guard.csv",
                [
                    {
                        "icao": "LTAC",
                        "city": "Ankara",
                        "station_day_n": "5",
                        "mae": "0.50",
                        "bias": "-0.50",
                        "contract_hit_rate": "0.40",
                        "overforecast_share": "0.60",
                        "backtest_guard_status": "gate",
                        "global_calibration_gate_status": "blocked",
                    }
                ],
            )
            _write_csv(
                root / "reports" / "analysis" / "polymeteo_temperature_targeted_interventions.csv",
                [
                    {"table": "variant_comparison", "variant": "baseline", "n": "34"},
                    {"table": "acceptance_gate", "variant": "confidence_cap", "accepted_candidate": "False"},
                ],
            )

            outputs = build_backtest_operations_outputs(root)

            self.assertTrue(Path(outputs["report_path"]).exists())
            self.assertTrue(Path(outputs["lineage_csv_path"]).exists())
            self.assertTrue(Path(outputs["closeout_csv_path"]).exists())
            self.assertTrue(Path(outputs["promotion_csv_path"]).exists())
            self.assertTrue(Path(outputs["dashboard_csv_path"]).exists())
            self.assertTrue(Path(outputs["closeout_json_path"]).exists())
            self.assertEqual(outputs["promotion_rows"][0]["promotion_status"], "blocked_global_gate")


if __name__ == "__main__":
    unittest.main()
