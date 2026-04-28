from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts import build_london_archive_readiness as london


class LondonArchiveReadinessTests(unittest.TestCase):
    def test_patch_base_sets_london_paths_and_station(self) -> None:
        base = london._load_moscow_archive_base()
        base._render_quality_summary_original = base._render_quality_summary

        london._patch_base(base)

        self.assertEqual(base.STATION_ICAO, "EGLC")
        self.assertEqual(base.LOCAL_TZ_NAME, "Europe/London")
        self.assertEqual(str(base.HOURLY_ARCHIVE_PATH), "reports/analysis/london_hourly_archive.csv")
        self.assertIn("london_noaa_global_hourly", str(base._noaa_hourly_path(Path("raw"), london.DEFAULT_START_DATE, london.DEFAULT_END_DATE)))

    def test_market_readiness_stays_shadow_when_operator_blocks_london(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "reports/analysis").mkdir(parents=True)
            (root / "runtime").mkdir(parents=True)
            with (root / "reports/analysis/trading_console_city_matrix.csv").open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=[
                        "icao",
                        "truth_state",
                        "trading_actionability",
                        "settlement_risk",
                        "support_noise",
                        "edge_score",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "icao": "EGLC",
                        "truth_state": "pending_confirmation",
                        "trading_actionability": "do_not_touch",
                        "settlement_risk": "mismatch-prone city",
                        "support_noise": "block",
                        "edge_score": "0.0",
                    }
                )
            (root / "runtime/temperature_safety_dashboard.json").write_text(
                json.dumps({"cities": [{"icao": "EGLC", "safety_status": "manual_review", "risk_note": "proxy only"}]}),
                encoding="utf-8",
            )
            (root / "runtime/settlement_alignment.json").write_text(json.dumps({"cities": []}), encoding="utf-8")
            (root / "runtime/polytrade_signals.json").write_text(json.dumps({"cities": []}), encoding="utf-8")

            report = london._render_market_readiness(root, "READY", {})

        self.assertIn("Starting role: `SHADOW`", report)
        self.assertIn("do_not_touch", report)
        self.assertIn("not to authorize bets", report)


if __name__ == "__main__":
    unittest.main()
