import json
import tempfile
import unittest
from pathlib import Path

from scripts.operator_daily_market_report import run_operator_daily_market_report


class OperatorDailyMarketReportTests(unittest.TestCase):
    def test_report_builds_weather_and_market_chronology(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            snapshot_dir = root / "snapshots"
            snapshot_dir.mkdir()
            rows = [
                {
                    "timestamp_utc": "2026-05-07T08:00:00+00:00",
                    "local_date": "2026-05-07",
                    "local_time": "10:00",
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "metar": {"temp": 24.0, "raw_temp": 24.0},
                    "observed": {"day_max": 24.0, "temperature_truth_bucket": 24, "temperature_truth_status": "proxy_only_open_day"},
                    "market": {"odds": {"24": 0.40, "25": 0.35}},
                    "signals": {"day_state": "GROWING"},
                    "weather_core": {"corrected_forecast_max_c": 25.0, "boundary_risk_status": "medium"},
                },
                {
                    "timestamp_utc": "2026-05-07T09:00:00+00:00",
                    "local_date": "2026-05-07",
                    "local_time": "11:00",
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "metar": {"temp": 25.0, "raw_temp": 25.0},
                    "observed": {"day_max": 25.0, "temperature_truth_bucket": 25, "temperature_truth_status": "proxy_only_open_day"},
                    "market": {"odds": {"24": 0.20, "25": 0.70}},
                    "raw_metar_touch": {"active": True},
                    "signals": {"day_state": "NEAR_PEAK"},
                    "weather_core": {"corrected_forecast_max_c": 25.0, "boundary_risk_status": "high"},
                },
            ]
            (snapshot_dir / "2026-05-07.jsonl").write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )

            result = run_operator_daily_market_report(
                snapshot_dir=snapshot_dir,
                report_path=root / "report.md",
                json_path=root / "latest.json",
                date="2026-05-07",
            )
            report = (root / "report.md").read_text(encoding="utf-8")
            payload = json.loads((root / "latest.json").read_text(encoding="utf-8"))

        self.assertEqual(result["city_count"], 1)
        self.assertEqual(payload["cities"][0]["raw_metar_touch_count"], 1)
        self.assertIn("Хронология погоды", report)
        self.assertIn("лидер `25` `70%`", report)
        self.assertIn("raw METAR touch", report)


if __name__ == "__main__":
    unittest.main()
