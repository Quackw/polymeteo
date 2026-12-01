import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_hourly_archive import (  # noqa: E402
    build_canonical_rows,
    build_llbg_hourly_archive_outputs,
    load_iem_records,
    load_noaa_records,
    parse_noaa_pressure,
    parse_noaa_temperature,
    parse_noaa_wind,
)


class LLBGHourlyArchiveTests(unittest.TestCase):
    def test_noaa_encoded_temperature_pressure_and_wind(self):
        self.assertEqual(parse_noaa_temperature("+0234,1"), 23.4)
        self.assertEqual(parse_noaa_pressure("10123,1"), 1012.3)
        direction, speed_kt = parse_noaa_wind("270,1,N,0051,1")
        self.assertEqual(direction, 270.0)
        self.assertAlmostEqual(speed_kt, 9.9, places=1)

    def test_merge_prefers_noaa_but_keeps_iem_raw_metar(self):
        noaa = {
            "2023-01-01T00:00:00Z": {
                "temperature_c": 12.0,
                "dew_point_c": 8.0,
                "pressure_hpa": 1015.0,
                "wind_speed_kt": 5.0,
                "wind_direction_deg": 270.0,
                "clouds": "CIG 2000m",
                "visibility_m": 10000.0,
                "source_name": "NOAA_ISD",
            }
        }
        iem = {
            "2023-01-01T00:00:00Z": {
                "temperature_c": 12.2,
                "dew_point_c": 8.1,
                "pressure_hpa": 1015.3,
                "wind_speed_kt": 6.0,
                "wind_direction_deg": 280.0,
                "clouds": "SCT030",
                "visibility_m": 10000.0,
                "source_name": "IEM_ASOS",
                "raw_observation": "LLBG 010000Z 27005KT 9999 SCT030 12/08 Q1015",
            }
        }

        rows, stats = build_canonical_rows(noaa, iem, start_date=date(2023, 1, 1), end_date=date(2023, 1, 1))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_name"], "NOAA_ISD+IEM_ASOS")
        self.assertEqual(rows[0]["temperature_c"], "12.0")
        self.assertEqual(rows[0]["clouds"], "SCT030")
        self.assertIn("LLBG", rows[0]["raw_observation"])
        self.assertEqual(stats["both_source_rows"], 1)

    def test_merge_marks_temperature_conflict(self):
        noaa = {"2023-01-01T00:00:00Z": {"temperature_c": 12.0}}
        iem = {"2023-01-01T00:00:00Z": {"temperature_c": 14.0}}

        rows, stats = build_canonical_rows(noaa, iem, start_date=date(2023, 1, 1), end_date=date(2023, 1, 1))

        self.assertEqual(rows[0]["source_quality"], "conflict_flagged")
        self.assertEqual(rows[0]["source_conflict"], "temperature_delta_gt_1c")
        self.assertEqual(stats["temperature_conflicts"], 1)

    def test_loaders_dedupe_and_keep_best_row(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            noaa_path = root / "noaa.json"
            noaa_path.write_text(
                json.dumps(
                    [
                        {"DATE": "2023-01-01T00:00:00", "TMP": "+0120,1"},
                        {"DATE": "2023-01-01T00:00:00", "TMP": "+0120,1", "DEW": "+0080,1", "WND": "270,1,N,0051,1"},
                    ]
                ),
                encoding="utf-8",
            )
            iem_path = root / "iem.csv"
            iem_path.write_text(
                "\n".join(
                    [
                        "station,valid,tmpf,dwpf,sknt,drct,skyc1,skyl1,metar",
                        "LLBG,2023-01-01 00:00,53.6,46.4,5,270,SCT,030,LLBG METAR A",
                        "LLBG,2023-01-01 00:00,53.6,46.4,5,270,SCT,030,LLBG METAR B",
                    ]
                ),
                encoding="utf-8",
            )

            noaa_rows, noaa_duplicates = load_noaa_records(noaa_path)
            iem_rows, iem_duplicates = load_iem_records(iem_path)

            self.assertEqual(len(noaa_rows), 1)
            self.assertEqual(noaa_duplicates, 1)
            self.assertEqual(len(iem_rows), 1)
            self.assertEqual(iem_duplicates, 1)

    def test_outputs_write_reports_from_local_raw(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            raw_dir = root / "data/llbg/raw"
            raw_dir.mkdir(parents=True)
            (raw_dir / "noaa_isd_history.csv").write_text(
                "USAF,WBAN,STATION NAME,ICAO,LAT,LON,ELEV(M)\n401800,99999,BEN GURION INTL,LLBG,32.0,34.9,41\n",
                encoding="utf-8",
            )
            (raw_dir / "llbg_noaa_global_hourly_2023-01-01_2023-01-01.json").write_text(
                json.dumps([{"DATE": "2023-01-01T00:00:00", "TMP": "+0120,1", "DEW": "+0080,1"}]),
                encoding="utf-8",
            )

            outputs = build_llbg_hourly_archive_outputs(
                root,
                start_date=date(2023, 1, 1),
                end_date=date(2023, 1, 1),
                skip_download=True,
            )

            self.assertEqual(outputs["rows"], 1)
            self.assertTrue(Path(outputs["csv_path"]).exists())
            self.assertTrue(Path(outputs["notes_path"]).exists())
            self.assertTrue(Path(outputs["source_map_path"]).exists())
            self.assertTrue(Path(outputs["quality_summary_path"]).exists())


if __name__ == "__main__":
    unittest.main()
