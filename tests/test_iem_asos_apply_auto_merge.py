import csv
import tempfile
import unittest
from pathlib import Path

from scripts.iem_asos_apply_auto_merge import apply_daily_rows, apply_hourly_rows


def _write_csv(path: Path, fields, rows) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path):
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class IemAsosApplyAutoMergeTests(unittest.TestCase):
    def test_apply_daily_rows_appends_and_fills_only_auto_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "daily.csv"
            fields = [
                "local_date",
                "daily_max_c",
                "daily_max_time_local",
                "observations",
                "covered_hours",
                "coverage_ratio",
                "quality_flag",
                "source_names",
            ]
            _write_csv(
                target,
                fields,
                [
                    {
                        "local_date": "2026-01-01",
                        "daily_max_c": "",
                        "daily_max_time_local": "",
                        "observations": "0",
                        "covered_hours": "0",
                        "coverage_ratio": "0.000",
                        "quality_flag": "missing_day",
                        "source_names": "",
                    }
                ],
            )
            daily = [
                {
                    "icao": "TEST",
                    "local_date": "2026-01-01",
                    "operation": "fill_daily_missing_tmax_and_add_hourly_support",
                    "approval_state": "auto_candidate",
                    "target_daily_path": str(target),
                    "daily_max_c": "12.0",
                    "daily_max_time_local": "2026-01-01T12:00+03:00",
                    "observation_count": "2",
                    "source_name": "IEM_ASOS_BACKFILL_SUPPORT",
                    "quality_flag": "backfill_shadow",
                },
                {
                    "icao": "TEST",
                    "local_date": "2026-01-02",
                    "operation": "append_daily_and_hourly",
                    "approval_state": "auto_candidate",
                    "target_daily_path": str(target),
                    "daily_max_c": "13.0",
                    "daily_max_time_local": "2026-01-02T12:00+03:00",
                    "observation_count": "2",
                    "source_name": "IEM_ASOS_BACKFILL_SUPPORT",
                    "quality_flag": "backfill_shadow",
                },
                {
                    "icao": "TEST",
                    "local_date": "2026-01-03",
                    "operation": "replace_low_coverage_daily_after_approval",
                    "approval_state": "manual_approval_required",
                    "target_daily_path": str(target),
                    "daily_max_c": "30.0",
                },
            ]
            hourly = [
                {"icao": "TEST", "local_date": "2026-01-01", "timestamp_local": "2026-01-01T12:00+03:00"},
                {"icao": "TEST", "local_date": "2026-01-01", "timestamp_local": "2026-01-01T13:00+03:00"},
                {"icao": "TEST", "local_date": "2026-01-02", "timestamp_local": "2026-01-02T12:00+03:00"},
            ]

            report = apply_daily_rows(daily, hourly)
            rows = _read_csv(target)

        self.assertEqual(report[0]["rows"], 2)
        self.assertEqual([row["local_date"] for row in rows], ["2026-01-01", "2026-01-02"])
        self.assertEqual(rows[0]["daily_max_c"], "12.0")
        self.assertEqual(rows[0]["covered_hours"], "2")
        self.assertEqual(rows[1]["daily_max_c"], "13.0")

    def test_apply_hourly_rows_appends_support_rows_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "hourly.csv"
            fields = [
                "timestamp_utc",
                "timestamp_local",
                "temperature_c",
                "dew_point_c",
                "pressure_hpa",
                "wind_speed",
                "wind_direction",
                "clouds",
                "visibility_m",
                "source_name",
                "source_quality",
                "source_conflict",
                "missing_fields",
                "raw_observation",
            ]
            _write_csv(
                target,
                fields,
                [
                    {
                        "timestamp_utc": "2026-01-01T00:00:00Z",
                        "timestamp_local": "2026-01-01T03:00:00+03:00",
                        "temperature_c": "1.0",
                        "source_name": "NOAA_ISD",
                    }
                ],
            )
            hourly = [
                {
                    "approval_state": "auto_candidate",
                    "target_hourly_path": str(target),
                    "timestamp_utc": "2026-01-01T00:00:00Z",
                    "timestamp_local": "2026-01-01T03:00:00+03:00",
                    "temperature_c": "1.0",
                    "source_name": "IEM_ASOS_BACKFILL_SUPPORT",
                    "source_quality": "backfill_support",
                }
            ]

            first = apply_hourly_rows(hourly)
            second = apply_hourly_rows(hourly)
            rows = _read_csv(target)

        self.assertEqual(first[0]["appended"], 1)
        self.assertEqual(second[0]["appended"], 0)
        self.assertEqual(len(rows), 2)


if __name__ == "__main__":
    unittest.main()
