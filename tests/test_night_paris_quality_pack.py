import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_night_paris_quality_pack import (  # noqa: E402
    build_delta_summary,
    build_night_paris_quality_gates,
    build_night_paris_quality_pack_outputs,
    night_paris_recommendation,
)


class NightParisQualityPackTests(unittest.TestCase):
    def test_gates_keep_short_sample_and_missing_settlement_in_shadow(self):
        gates = build_night_paris_quality_gates(
            {
                "sample_days": 13,
                "good_coverage_rate": 0.846,
                "correlation_sample_days": 13,
                "settlement_low_reference_status": "missing",
            }
        )
        recommendation, risk_level, operator_action = night_paris_recommendation(gates)

        self.assertEqual(gates["sample_size_gate"]["status"], "caution")
        self.assertEqual(gates["coverage_gate"]["status"], "pass")
        self.assertEqual(gates["settlement_low_reference_gate"]["status"], "needs_reference")
        self.assertEqual(gates["correlation_discipline_gate"]["status"], "caution")
        self.assertEqual(recommendation, "shadow_only_caution")
        self.assertEqual(risk_level, "medium")
        self.assertIn("settlement source", operator_action)

    def test_delta_summary_reports_gate_changes(self):
        current = {
            "recommendation": "shadow_only_caution",
            "risk_level": "medium",
            "metrics": {"sample_days": 14, "good_coverage_rate": 0.9, "low_max_correlation": 0.25},
            "gates": {"sample_size_gate": {"status": "caution"}},
        }
        previous = {
            "recommendation": "hold",
            "risk_level": "high",
            "metrics": {"sample_days": 13, "good_coverage_rate": 0.7, "low_max_correlation": 0.2},
            "gates": {"sample_size_gate": {"status": "fail"}},
        }

        delta = build_delta_summary(current, previous)

        self.assertEqual(delta["drift_status"], "meaningful_change")
        self.assertTrue(any("recommendation changed" in item for item in delta["changes"]))
        self.assertTrue(any("sample_size_gate changed" in item for item in delta["changes"]))

    def test_build_outputs_write_shadow_artifacts_from_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshots = root / "data" / "backtest_snapshots"
            snapshots.mkdir(parents=True)
            rows = [
                self._row("2026-04-24", "00:20", 7.0),
                self._row("2026-04-24", "06:10", 6.0),
                self._row("2026-04-24", "12:30", 20.0),
                self._row("2026-04-24", "23:10", 11.0),
                self._row("2026-04-25", "00:20", 8.0),
                self._row("2026-04-25", "06:10", 5.0),
                self._row("2026-04-25", "12:30", 21.0),
                self._row("2026-04-25", "23:10", 12.0),
            ]
            (snapshots / "fixture.jsonl").write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )

            outputs = build_night_paris_quality_pack_outputs(root)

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
            self.assertEqual(status["metrics"]["sample_days"], 2)
            self.assertEqual(status["gates"]["coverage_gate"]["status"], "pass")
            self.assertEqual(status["gates"]["settlement_low_reference_gate"]["status"], "needs_reference")

    @staticmethod
    def _row(local_date, local_time, temp):
        return {
            "icao": "LFPG",
            "local_date": local_date,
            "local_time": local_time,
            "timestamp_utc": f"{local_date}T{local_time}:00+00:00",
            "metar": {"temp": temp, "dewpoint": temp - 2.0, "wind_kt": 4, "source": "AviationWX"},
            "forecast": {"humidity": 70, "cloud_cover": 20, "precip": 0, "pressure": 1015},
        }


if __name__ == "__main__":
    unittest.main()
