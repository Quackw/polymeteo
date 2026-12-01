import csv
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_backtest_runtime_guard import (  # noqa: E402
    build_backtest_runtime_guard_outputs,
    build_backtest_runtime_guard_rows,
    evaluate_targeted_calibration_gate,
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


class BacktestRuntimeGuardTests(unittest.TestCase):
    def test_blocks_runtime_calibration_when_all_variants_fail_gate(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports" / "analysis" / "polymeteo_temperature_targeted_interventions.csv",
                [
                    {"table": "acceptance_gate", "variant": "baseline"},
                    {
                        "table": "acceptance_gate",
                        "variant": "anti_overforecast_penalty",
                        "accepted_candidate": "False",
                        "gate_reason": "contract_hit_guard_failed",
                    },
                    {
                        "table": "acceptance_gate",
                        "variant": "confidence_cap",
                        "accepted_candidate": "False",
                        "gate_reason": "critical_station_regression",
                    },
                ],
            )

            gate = evaluate_targeted_calibration_gate(root)

            self.assertEqual(gate["runtime_calibration_status"], "blocked")
            self.assertFalse(gate["runtime_calibration_allowed"])
            self.assertEqual(gate["rejected_variants"], ["anti_overforecast_penalty", "confidence_cap"])

    def test_classifies_miscalibrated_green_city_as_watch_not_live_calibration(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports" / "analysis" / "polymeteo_city_quality_summary.csv",
                [
                    {
                        "icao": "LLBG",
                        "city": "Tel Aviv",
                        "station_day_n": "5",
                        "mae": "0.24",
                        "bias": "-0.24",
                        "contract_hit_rate": "1.0",
                        "overforecast_share": "0.8",
                        "confidence_status": "miscalibrated",
                        "promotability_status": "needs_gating",
                        "stability_status": "unstable",
                    }
                ],
            )
            gate = {"runtime_calibration_allowed": False, "runtime_calibration_status": "blocked"}

            rows = build_backtest_runtime_guard_rows(root, calibration_gate=gate)

            self.assertEqual(rows[0]["backtest_guard_status"], "watch_support")
            self.assertEqual(rows[0]["runtime_calibration_allowed"], "False")
            self.assertIn("confidence_miscalibrated", rows[0]["reason"])
            self.assertIn("truth_path_allowed", rows[0]["allowed_use"])

    def test_classifies_weak_station_as_gate_and_blocks_promotion(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports" / "analysis" / "polymeteo_city_quality_summary.csv",
                [
                    {
                        "icao": "LTAC",
                        "city": "Ankara",
                        "station_day_n": "5",
                        "mae": "0.50",
                        "bias": "-0.50",
                        "contract_hit_rate": "0.40",
                        "overforecast_share": "0.60",
                        "confidence_status": "insufficient_data",
                        "promotability_status": "needs_gating",
                        "stability_status": "unstable",
                    }
                ],
            )

            rows = build_backtest_runtime_guard_rows(
                root,
                calibration_gate={"runtime_calibration_allowed": False, "runtime_calibration_status": "blocked"},
            )

            self.assertEqual(rows[0]["backtest_guard_status"], "gate")
            self.assertIn("city_promotion_from_backtest", rows[0]["blocked_actions"])
            self.assertIn("contract_hit_rate_below_50pct", rows[0]["reason"])

    def test_small_sample_gets_insufficient_history(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports" / "analysis" / "polymeteo_city_quality_summary.csv",
                [
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "station_day_n": "2",
                        "mae": "0.15",
                        "bias": "-0.15",
                        "contract_hit_rate": "1.0",
                        "overforecast_share": "0.5",
                    }
                ],
            )

            rows = build_backtest_runtime_guard_rows(
                root,
                calibration_gate={"runtime_calibration_allowed": False, "runtime_calibration_status": "blocked"},
            )

            self.assertEqual(rows[0]["backtest_guard_status"], "insufficient_history")
            self.assertIn("no_backtest_promotion", rows[0]["allowed_use"])

    def test_build_outputs_writes_report_csv_and_runtime_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_csv(
                root / "reports" / "analysis" / "polymeteo_temperature_targeted_interventions.csv",
                [
                    {"table": "acceptance_gate", "variant": "baseline"},
                    {"table": "acceptance_gate", "variant": "confidence_cap", "accepted_candidate": "False"},
                ],
            )
            _write_csv(
                root / "reports" / "analysis" / "polymeteo_city_quality_summary.csv",
                [
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "station_day_n": "5",
                        "mae": "0.20",
                        "bias": "-0.20",
                        "contract_hit_rate": "0.60",
                        "overforecast_share": "0.40",
                        "confidence_status": "insufficient_data",
                        "promotability_status": "needs_gating",
                        "stability_status": "unstable",
                    }
                ],
            )

            outputs = build_backtest_runtime_guard_outputs(root)

            self.assertTrue(Path(outputs["report_path"]).exists())
            self.assertTrue(Path(outputs["csv_path"]).exists())
            self.assertTrue(Path(outputs["json_path"]).exists())
            self.assertEqual(outputs["calibration_gate"]["runtime_calibration_status"], "blocked")


if __name__ == "__main__":
    unittest.main()
