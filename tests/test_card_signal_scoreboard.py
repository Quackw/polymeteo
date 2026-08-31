import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.card_signal_scoreboard import run_card_signal_scoreboard


class CardSignalScoreboardTests(unittest.TestCase):
    def write_snapshot_file(self, root: Path, rows):
        snapshot_dir = root / "snapshots"
        snapshot_dir.mkdir()
        path = snapshot_dir / "2026-05-07.jsonl"
        path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
        return snapshot_dir

    def test_scoreboard_summarizes_core_market_and_problem_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot_dir = self.write_snapshot_file(
                root,
                [
                    {
                        "timestamp_utc": "2026-05-07T12:00:00+00:00",
                        "local_date": "2026-05-07",
                        "local_time": "15:00",
                        "icao": "ZSPD",
                        "city": "Shanghai",
                        "observed": {
                            "temperature_truth_bucket": 29,
                            "temperature_truth_status": "wu_source_open_day",
                        },
                        "forecast": {"final_max": 30.0},
                        "market": {
                            "predicted_contract": "29",
                            "market_leader": {"label": "30", "bucket": 30, "probability": 0.96},
                        },
                        "signals": {
                            "day_state": "PEAK_LOCKED",
                            "boundary_risk_status": "high",
                        },
                        "raw_metar_touch": {"active": True},
                        "weather_core": {
                            "corrected_forecast_bucket": 30,
                            "scenario_center_bucket": 30,
                            "truth": {"bucket": 29, "status": "wu_source_open_day"},
                        },
                    }
                ],
            )

            result = run_card_signal_scoreboard(
                snapshot_dir=snapshot_dir,
                report_path=root / "report.md",
                json_path=root / "latest.json",
                csv_path=root / "rows.csv",
            )

            payload = json.loads((root / "latest.json").read_text(encoding="utf-8"))
            city = payload["cities"][0]
            self.assertEqual(result["problem_city_count"], 1)
            self.assertIn("core_overheat", city["problem_flags"])
            self.assertIn("market_upper_trap", city["problem_flags"])
            self.assertIn("raw_metar_watch", city["problem_flags"])
            self.assertIn("ZSPD", (root / "report.md").read_text(encoding="utf-8"))
            self.assertIn("problem_flags", (root / "rows.csv").read_text(encoding="utf-8"))

    def test_night_runner_card_signal_scoreboard_is_fail_open(self):
        with patch(
            "scripts.card_signal_scoreboard.run_card_signal_scoreboard",
            return_value={"date": "2026-05-07", "city_count": 13, "problem_city_count": 2},
        ), patch("legacy.night_runner.log_event"):
            self.assertTrue(night_runner.run_card_signal_scoreboard_maintenance())

        with patch(
            "scripts.card_signal_scoreboard.run_card_signal_scoreboard",
            side_effect=RuntimeError("boom"),
        ), patch("legacy.night_runner.log_event"):
            self.assertFalse(night_runner.run_card_signal_scoreboard_maintenance())


if __name__ == "__main__":
    unittest.main()
