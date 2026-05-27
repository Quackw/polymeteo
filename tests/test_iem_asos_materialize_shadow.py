import csv
import tempfile
import unittest
from pathlib import Path

from scripts.iem_asos_materialize_shadow import build_daily_preview, parse_raw_file, run_materialize


class IemAsosMaterializeShadowTests(unittest.TestCase):
    def _write_raw(self, path: Path, rows) -> None:
        fields = [
            "station",
            "valid",
            "lon",
            "lat",
            "elevation",
            "tmpc",
            "dwpc",
            "mslp",
            "sknt",
            "drct",
            "vsby",
            "skyc1",
            "skyc2",
            "skyc3",
            "metar",
        ]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def test_parse_raw_file_converts_utc_to_station_local_time_and_counts_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "llbg_IL__ASOS_2026_01.csv"
            self._write_raw(
                path,
                [
                    {
                        "station": "LLBG",
                        "valid": "2026-01-01 00:20",
                        "tmpc": "14.0",
                        "dwpc": "5.0",
                        "sknt": "10",
                        "drct": "180",
                        "vsby": "6.21",
                        "skyc1": "",
                        "metar": "LLBG 010020Z 18010KT CAVOK 14/05 Q1011",
                    },
                    {
                        "station": "LLBG",
                        "valid": "2026-01-01 00:20",
                        "tmpc": "14.0",
                        "dwpc": "5.0",
                        "sknt": "10",
                        "drct": "180",
                        "vsby": "6.21",
                        "skyc1": "",
                        "metar": "duplicate",
                    },
                    {
                        "station": "LLBG",
                        "valid": "2026-01-01 01:20",
                        "tmpc": "",
                    },
                    {
                        "station": "LLBG",
                        "valid": "bad",
                        "tmpc": "15.0",
                    },
                ],
            )
            summary, hourly = parse_raw_file(path)

        self.assertEqual(summary.rows, 4)
        self.assertEqual(summary.usable_rows, 1)
        self.assertEqual(summary.duplicate_rows, 1)
        self.assertEqual(summary.missing_temp_rows, 1)
        self.assertEqual(summary.invalid_time_rows, 1)
        self.assertEqual(summary.status, "partial")
        self.assertEqual(hourly[0]["timestamp_utc"], "2026-01-01T00:20:00Z")
        self.assertTrue(hourly[0]["timestamp_local"].startswith("2026-01-01T02:20"))
        self.assertEqual(hourly[0]["cloud_cover_category"], "CAVOK")

    def test_build_daily_preview_selects_local_daily_max(self):
        daily = build_daily_preview(
            [
                {
                    "icao": "UUWW",
                    "local_date": "2026-01-01",
                    "temp_c": "-9.0",
                    "timestamp_local": "2026-01-01T03:00+03:00",
                },
                {
                    "icao": "UUWW",
                    "local_date": "2026-01-01",
                    "temp_c": "-4.0",
                    "timestamp_local": "2026-01-01T15:00+03:00",
                },
            ]
        )

        self.assertEqual(len(daily), 1)
        self.assertEqual(daily[0]["daily_max_c"], "-4.0")
        self.assertEqual(daily[0]["observation_count"], 2)

    def test_run_materialize_summarizes_raw_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw_dir = Path(tmp)
            self._write_raw(
                raw_dir / "uuww_RU__ASOS_2026_01.csv",
                [
                    {"station": "UUWW", "valid": "2026-01-01 00:00", "tmpc": "-9.0", "skyc1": "OVC"},
                    {"station": "UUWW", "valid": "2026-01-01 12:00", "tmpc": "-4.0", "skyc1": "BKN"},
                ],
            )
            result = run_materialize(raw_dir, write=False)

        self.assertEqual(result["raw_files"], 1)
        self.assertEqual(result["hourly_rows"], 2)
        self.assertEqual(result["daily_rows"], 1)
        self.assertEqual(result["station_summaries"][0]["icao"], "UUWW")


if __name__ == "__main__":
    unittest.main()
