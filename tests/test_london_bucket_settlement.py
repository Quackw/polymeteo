from __future__ import annotations

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from scripts import build_london_bucket_settlement as london


LONDON_TZ = ZoneInfo("Europe/London")


def _row(local_time: str, temp: float):
    local_dt = datetime.fromisoformat(local_time).replace(tzinfo=LONDON_TZ)
    return {
        "timestamp_utc": local_dt.astimezone(timezone.utc),
        "timestamp_local": local_dt,
        "local_date": local_dt.date().isoformat(),
        "local_hour": local_dt.replace(minute=0, second=0, microsecond=0).isoformat(),
        "temperature_c": temp,
        "source_name": "IEM_ASOS",
        "source_conflict": "",
    }


class LondonBucketSettlementTests(unittest.TestCase):
    def test_last_valid_loses_intra_hour_peak_while_max_policies_preserve_it(self) -> None:
        rows = [
            _row("2026-04-22T10:20:00", 20.0),
            _row("2026-04-22T10:50:00", 19.0),
            _row("2026-04-22T11:50:00", 18.0),
        ]

        reconstruction = london.build_daily_reconstruction_rows(rows)
        day = reconstruction[0]

        self.assertEqual(day["raw_max_c"], "20.0")
        self.assertEqual(day["max_preserving_max_c"], "20.0")
        self.assertEqual(day["hybrid_max_c"], "20.0")
        self.assertEqual(day["last_valid_max_c"], "19.0")
        self.assertTrue(day["last_valid_lost_daily_max"])
        self.assertTrue(day["bucket_policy_sensitive"])

    def test_crosscheck_blocks_when_runtime_is_below_archive_and_wu(self) -> None:
        verdict = london._crosscheck_verdict(
            archive_max=18.0,
            runtime_actual=10.0,
            closeout_day_max=10.0,
            wu_max=18.0,
            wu_status="finalized_confirmed",
        )

        self.assertEqual(verdict, "runtime_closeout_below_archive_wu_supported")
        self.assertEqual(london._market_action(verdict), "keep_gated_fix_truth_path")

    def test_crosscheck_blocks_when_wu_and_archive_diverge(self) -> None:
        verdict = london._crosscheck_verdict(
            archive_max=16.0,
            runtime_actual=18.0,
            closeout_day_max=None,
            wu_max=18.0,
            wu_status="finalized_confirmed",
        )

        self.assertEqual(verdict, "wu_archive_divergent")
        self.assertEqual(london._market_action(verdict), "keep_gated_fix_truth_path")


if __name__ == "__main__":
    unittest.main()
