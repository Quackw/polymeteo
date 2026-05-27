import csv
import tempfile
import unittest
from pathlib import Path

from scripts.iem_asos_shadow_compare import (
    build_merge_candidates,
    compare_shadow_daily,
    summarize_actions,
)
from scripts.quant_memory_core import StationProfile


class IemAsosShadowCompareTests(unittest.TestCase):
    def _write_daily(self, path: Path, rows) -> None:
        fields = ["local_date", "daily_max_c", "daily_max_time_local", "observations", "source_names"]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def test_compare_classifies_append_match_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = root / "daily.csv"
            hourly = root / "hourly.csv"
            self._write_daily(
                daily,
                [
                    {
                        "local_date": "2026-01-01",
                        "daily_max_c": "19.0",
                        "daily_max_time_local": "2026-01-01T13:00+02:00",
                        "observations": "48",
                        "source_names": "NOAA_ISD",
                    },
                    {
                        "local_date": "2026-01-02",
                        "daily_max_c": "16.0",
                        "daily_max_time_local": "2026-01-02T13:00+02:00",
                        "observations": "48",
                        "source_names": "NOAA_ISD",
                    },
                    {
                        "local_date": "2026-01-05",
                        "daily_max_c": "16.0",
                        "daily_max_time_local": "2026-01-05T00:20+02:00",
                        "observations": "4",
                        "source_names": "NOAA_ISD",
                    },
                ],
            )
            profile = StationProfile(
                station_id="TEST",
                city="Test",
                hourly_path=hourly,
                daily_path=daily,
                hourly_time_column="timestamp_local",
                hourly_temp_column="temperature_c",
                daily_date_column="local_date",
                daily_tmax_column="daily_max_c",
            )
            rows = compare_shadow_daily(
                [
                    {
                        "icao": "TEST",
                        "local_date": "2026-01-01",
                        "daily_max_c": "19.1",
                        "daily_max_time_local": "2026-01-01T13:20+02:00",
                        "observation_count": "48",
                        "source_name": "IEM_ASOS_SHADOW",
                    },
                    {
                        "icao": "TEST",
                        "local_date": "2026-01-02",
                        "daily_max_c": "17.0",
                        "daily_max_time_local": "2026-01-02T13:20+02:00",
                        "observation_count": "48",
                        "source_name": "IEM_ASOS_SHADOW",
                    },
                    {
                        "icao": "TEST",
                        "local_date": "2026-01-03",
                        "daily_max_c": "18.0",
                        "daily_max_time_local": "2026-01-03T13:20+02:00",
                        "observation_count": "48",
                        "source_name": "IEM_ASOS_SHADOW",
                    },
                    {
                        "icao": "TEST",
                        "local_date": "2026-01-04",
                        "daily_max_c": "18.0",
                        "daily_max_time_local": "2026-01-04T13:20+02:00",
                        "observation_count": "4",
                        "source_name": "IEM_ASOS_SHADOW",
                    },
                    {
                        "icao": "TEST",
                        "local_date": "2026-01-05",
                        "daily_max_c": "29.0",
                        "daily_max_time_local": "2026-01-05T13:20+02:00",
                        "observation_count": "48",
                        "source_name": "IEM_ASOS_SHADOW",
                    },
                ],
                {"TEST": profile},
            )

        by_date = {row["local_date"]: row["merge_action"] for row in rows}
        self.assertEqual(by_date["2026-01-01"], "match")
        self.assertEqual(by_date["2026-01-02"], "conflict_review")
        self.assertEqual(by_date["2026-01-03"], "append_candidate")
        self.assertEqual(by_date["2026-01-04"], "append_candidate_low_coverage_review")
        self.assertEqual(by_date["2026-01-05"], "replace_low_coverage_existing_review")

        candidates = build_merge_candidates(rows)
        self.assertEqual([row["local_date"] for row in candidates], ["2026-01-03"])

    def test_summarize_actions_counts_by_station(self):
        rows = [
            {"icao": "AAA", "merge_action": "append_candidate"},
            {"icao": "AAA", "merge_action": "append_candidate"},
            {"icao": "AAA", "merge_action": "conflict_review"},
            {"icao": "AAA", "merge_action": "replace_low_coverage_existing_review"},
            {"icao": "BBB", "merge_action": "match"},
        ]

        summary = summarize_actions(rows)

        self.assertEqual(summary[0]["icao"], "AAA")
        self.assertEqual(summary[0]["append_candidates"], 2)
        self.assertEqual(summary[0]["conflict_reviews"], 1)
        self.assertEqual(summary[0]["replace_low_coverage_reviews"], 1)
        self.assertEqual(summary[1]["matches"], 1)


if __name__ == "__main__":
    unittest.main()
