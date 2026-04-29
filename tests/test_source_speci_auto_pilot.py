import unittest
from pathlib import Path

from project_paths import BASE_DIR
from evidence.project_source_speci_auto_pilot import build_speci_auto_pilot_rows


class SourceSpeciAutoPilotTests(unittest.TestCase):
    def test_pilot_rows_surface_official_source_and_city_verdicts(self):
        rows = build_speci_auto_pilot_rows(
            runtime_snapshot={
                "cities": {
                    "EGLC": {"temperature_text": "METAR EGLC 201420Z AUTO 07009KT 9999 SCT043 12/02 Q1023"},
                    "LTAC": {"temperature_text": "METAR LTAC 201420Z 13003KT 9999 SCT040 14/M01 Q1012"},
                }
            },
            alerts_path=Path("/tmp/does-not-exist.jsonl"),
            watchlist_rows=[
                {
                    "icao": "EGLC",
                    "current_weak_sources": "PWS/nearby / nowcast",
                    "latest_verification_quality": "C",
                },
                {
                    "icao": "LTAC",
                    "current_weak_sources": "nowcast / WU",
                    "latest_verification_quality": "C",
                },
            ],
            city_reliability_rows=[
                {
                    "icao": "EGLC",
                    "stale_metar_rate": 0.4,
                    "false_upside_after_closeout_rate": 0.2,
                },
                {
                    "icao": "LTAC",
                    "stale_metar_rate": 0.3,
                    "false_upside_after_closeout_rate": 0.1,
                },
            ],
            ltac_speci_archive_path=BASE_DIR
            / "data/ltac/raw/ltac_noaa_global_hourly_2023-04-16_2026-04-15.json",
        )
        eglc = next(row for row in rows if row["icao"] == "EGLC")
        self.assertIn("AviationWeather", eglc["official_source"])
        self.assertTrue(eglc["runtime_auto_available_now"])
        self.assertIn(eglc["recommendation"], {"adopt", "pilot", "defer"})
        self.assertIn("uplift", eglc["uplift_verdict"])


if __name__ == "__main__":
    unittest.main()
