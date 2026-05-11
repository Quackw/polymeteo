import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from scripts.iem_asos_backfill_audit import (
    IemStationConfig,
    build_backfill_plan,
    build_iem_url,
    summarize_station,
)


class IemAsosBackfillAuditTests(unittest.TestCase):
    def _write_rows(self, path: Path, fields, rows) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(fields))
            writer.writeheader()
            writer.writerows(rows)

    def test_summarize_station_counts_archive_support_and_daily_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hourly = root / "hourly.csv"
            daily = root / "daily.csv"
            self._write_rows(
                hourly,
                ["timestamp_local", "temperature_c", "source_name"],
                [
                    {
                        "timestamp_local": "2024-05-01T09:00:00",
                        "temperature_c": "14.5",
                        "source_name": "NOAA_ISD+IEM_ASOS",
                    },
                    {
                        "timestamp_local": "2024-05-01T10:00:00",
                        "temperature_c": "15.2",
                        "source_name": "NOAA_ISD+IEM_ASOS",
                    },
                    {
                        "timestamp_local": "2024-05-02T10:00:00",
                        "temperature_c": "",
                        "source_name": "NOAA_ISD",
                    },
                ],
            )
            self._write_rows(
                daily,
                ["local_date", "daily_max_c", "anchor_tmax_c", "forecast_error_c"],
                [
                    {
                        "local_date": "2024-05-01",
                        "daily_max_c": "16.1",
                        "anchor_tmax_c": "15.8",
                        "forecast_error_c": "0.3",
                    },
                    {
                        "local_date": "2024-05-02",
                        "daily_max_c": "17.0",
                        "anchor_tmax_c": "",
                        "forecast_error_c": "",
                    },
                ],
            )
            row = summarize_station(
                IemStationConfig(
                    "TEST",
                    "Test City",
                    "TEST",
                    ("ZZ__ASOS",),
                    hourly,
                    daily,
                ),
                as_of_date=date(2024, 5, 3),
            )

        self.assertEqual(row["hourly_rows"], 3)
        self.assertEqual(row["temperature_rows"], 2)
        self.assertEqual(row["iem_rows"], 2)
        self.assertEqual(row["daily_tmax_rows"], 2)
        self.assertEqual(row["daily_anchor_rows"], 1)
        self.assertEqual(row["daily_forecast_error_rows"], 1)
        self.assertEqual(row["first_date"], "2024-05-01")
        self.assertEqual(row["last_date"], "2024-05-02")
        self.assertEqual(row["expected_days"], 2)
        self.assertEqual(row["expected_days_to_as_of"], 3)
        self.assertEqual(row["freshness_gap_days"], 1)
        self.assertEqual(row["daily_tmax_coverage"], 1.0)
        self.assertEqual(row["daily_tmax_coverage_to_as_of"], 0.6667)
        self.assertEqual(row["archive_status"], "weak")

    def test_build_iem_url_uses_repeated_data_parameters(self):
        config = IemStationConfig(
            "LTFM",
            "Istanbul",
            "LTFM",
            ("TR__ASOS",),
            Path("hourly.csv"),
            Path("daily.csv"),
        )
        url = build_iem_url(config, "TR__ASOS", date(2024, 1, 1), date(2024, 2, 1))
        parsed = parse_qs(urlparse(url).query)

        self.assertEqual(parsed["station"], ["LTFM"])
        self.assertEqual(parsed["network"], ["TR__ASOS"])
        self.assertIn("tmpc", parsed["data"])
        self.assertIn("metar", parsed["data"])
        self.assertEqual(parsed["year1"], ["2024"])
        self.assertEqual(parsed["month2"], ["2"])
        self.assertEqual(parsed["report_type"], ["1", "2"])

    def test_build_backfill_plan_expands_months_and_network_candidates(self):
        config = IemStationConfig(
            "EGLC",
            "London",
            "EGLC",
            ("GB__ASOS", "GB_ASOS"),
            Path("hourly.csv"),
            Path("daily.csv"),
        )
        rows = build_backfill_plan(
            [config],
            start_date=date(2024, 1, 15),
            end_date=date(2024, 3, 2),
        )

        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0]["start_date"], "2024-01-01")
        self.assertEqual(rows[0]["end_date_exclusive"], "2024-02-01")
        self.assertEqual(rows[-1]["start_date"], "2024-03-01")
        self.assertEqual(rows[-1]["end_date_exclusive"], "2024-03-02")
        self.assertEqual({row["network"] for row in rows}, {"GB__ASOS", "GB_ASOS"})


if __name__ == "__main__":
    unittest.main()
