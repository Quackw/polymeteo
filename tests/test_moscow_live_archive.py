import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from legacy.project_moscow_live_archive import (
    append_moscow_live_archive_row,
    build_moscow_live_archive_row,
    load_moscow_live_archive,
)


class MoscowLiveArchiveTests(unittest.TestCase):
    def _cfg(self):
        return {"icao": "UUWW", "name": "Moscow 🇷🇺", "tz": "Europe/Moscow"}

    def _state(self):
        return {
            "last_metar": {
                "raw": "UUWW 251000Z 23003MPS 9999 FEW020 08/02 Q1012 NOSIG",
                "source": "NOAA txt",
                "time_utc": "10:00Z",
                "obs_age_min": 18,
                "temp_c": 8,
                "dewpoint_c": 2,
                "qnh_hpa": 1012,
                "wind_dir": "230",
                "wind_kt": 6,
                "sky": ["FEW020"],
                "phenomena": [],
                "visibility_m": None,
                "cavok": False,
            },
            "last_metar_raw": "UUWW 251000Z 23003MPS 9999 FEW020 08/02 Q1012 NOSIG",
            "day_max": 8.0,
            "day_max_time_local": "13:00",
            "predicted_max": 8.5,
            "confidence": 62,
        }

    def test_build_row_keeps_airport_observation_fields(self):
        row = build_moscow_live_archive_row(
            cfg=self._cfg(),
            station_state=self._state(),
            now_utc=datetime(2026, 4, 25, 10, 18, tzinfo=timezone.utc),
        )

        self.assertIsNotNone(row)
        self.assertEqual(row["icao"], "UUWW")
        self.assertEqual(row["obs_time_utc"], "2026-04-25T10:00Z")
        self.assertEqual(row["temperature_c"], 8.0)
        self.assertEqual(row["dew_point_c"], 2.0)
        self.assertEqual(row["pressure_hpa"], 1012.0)
        self.assertEqual(row["source_quality"], "primary_live_partial")
        self.assertIn("row_key", row)

    def test_append_deduplicates_recent_observation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "moscow_live_archive.jsonl"
            first = append_moscow_live_archive_row(
                cfg=self._cfg(),
                station_state=self._state(),
                path=path,
                now_utc=datetime(2026, 4, 25, 10, 18, tzinfo=timezone.utc),
            )
            second = append_moscow_live_archive_row(
                cfg=self._cfg(),
                station_state=self._state(),
                path=path,
                now_utc=datetime(2026, 4, 25, 10, 19, tzinfo=timezone.utc),
            )

            self.assertEqual(first["status"], "appended")
            self.assertEqual(second["status"], "duplicate")
            self.assertEqual(len(load_moscow_live_archive(path)), 1)

    def test_non_moscow_station_is_skipped(self):
        row = build_moscow_live_archive_row(
            cfg={"icao": "LLBG", "name": "Tel Aviv"},
            station_state=self._state(),
            now_utc=datetime(2026, 4, 25, 10, 18, tzinfo=timezone.utc),
        )

        self.assertIsNone(row)

    def test_loader_ignores_bad_json_lines(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "rows.jsonl"
            path.write_text('{"icao":"UUWW"}\nnot-json\n', encoding="utf-8")

            self.assertEqual(load_moscow_live_archive(path), [{"icao": "UUWW"}])


if __name__ == "__main__":
    unittest.main()
