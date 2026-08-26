import unittest
from datetime import datetime, timezone

from sources.project_wu_history_confirm import (
    build_market_reference_display,
    build_market_reference_point,
    build_wu_history_confirm_entry,
    build_wu_resolution_audit_rows,
    should_emit_wu_source_update_alert,
)


class WuHistoryConfirmTests(unittest.TestCase):
    def test_marks_current_day_row_as_open_not_finalized(self):
        entry = build_wu_history_confirm_entry(
            "EGLC",
            {
                "name": "London",
                "source_url": "https://www.wunderground.com/history/daily/gb/london/EGLC",
                "tz": "Europe/London",
                "utc_offset": 1,
            },
            {
                "validTimeLocal": ["2026-04-22T07:00:00+0100", "2026-04-21T07:00:00+0100"],
                "validTimeUtc": [1761116400, 1761030000],
                "temperatureMax": [15, 14],
                "temperatureMin": [None, 5],
            },
            target_local_date="2026-04-22",
            now_utc=datetime(2026, 4, 22, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(entry["confirm_status"], "current_day_summary_open")
        self.assertTrue(entry["source_confirmed_intraday"])
        self.assertFalse(entry["finalized"])
        self.assertEqual(entry["source_summary_max_c"], 15.0)

    def test_marks_previous_day_complete_row_as_finalized(self):
        entry = build_wu_history_confirm_entry(
            "EHAM",
            {
                "name": "Amsterdam",
                "source_url": "https://www.wunderground.com/history/daily/nl/schiphol/EHAM",
                "tz": "Europe/Amsterdam",
                "utc_offset": 2,
            },
            {
                "validTimeLocal": ["2026-04-21T07:00:00+0200"],
                "validTimeUtc": [1761026400],
                "temperatureMax": [16],
                "temperatureMin": [5],
            },
            target_local_date="2026-04-21",
            now_utc=datetime(2026, 4, 22, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(entry["confirm_status"], "finalized_confirmed")
        self.assertTrue(entry["source_confirmed_intraday"])
        self.assertTrue(entry["finalized"])
        self.assertEqual(entry["source_summary_bucket"], 16)

    def test_audit_rows_flag_bucket_mismatch(self):
        rows = build_wu_resolution_audit_rows(
            {
                "EGLC": {
                    "name": "London",
                    "source_url": "https://www.wunderground.com/history/daily/gb/london/EGLC",
                },
                "UUWW": {
                    "name": "Moscow",
                    "source_url": "https://www.weather.gov/wrh/timeseries?site=UUWW",
                },
            },
            {
                "cities": [
                    {
                        "icao": "EGLC",
                        "resolution_mode": "wu_daily_history_finalized",
                        "day_max": 16.0,
                        "resolution_guard_blocked": True,
                        "resolution_status": "wu_history_open_day_unfinalized",
                        "resolution_guard_reason": "guarded",
                    },
                    {
                        "icao": "UUWW",
                        "resolution_mode": "noaa_timeseries",
                        "day_max": 9.0,
                        "resolution_guard_blocked": False,
                        "resolution_status": "direct_observation_resolution",
                        "resolution_guard_reason": "",
                    },
                ]
            },
            confirm_cache={
                "EGLC": {
                    "target_local_date": "2026-04-22",
                    "source_summary_max_c": 15.0,
                    "confirm_status": "current_day_summary_open",
                    "finalized": False,
                    "source_confirmed_intraday": True,
                    "confirm_reason": "open-day source row",
                }
            },
            target_date_by_icao={"EGLC": "2026-04-22", "UUWW": "2026-04-22"},
        )
        eglc = next(row for row in rows if row["icao"] == "EGLC")
        uuww = next(row for row in rows if row["icao"] == "UUWW")
        self.assertTrue(eglc["bucket_mismatch"])
        self.assertEqual(eglc["bot_bucket"], 16)
        self.assertEqual(eglc["wu_bucket"], 15)
        self.assertFalse(uuww["bucket_mismatch"])

    def test_build_market_reference_prefers_wu_summary_for_wu_markets(self):
        reference = build_market_reference_point(
            {
                "day_max": 13.0,
                "last_wu_history_confirm": {
                    "source_confirmed_intraday": True,
                    "source_summary_max_c": 16.0,
                    "finalized": False,
                },
            },
            resolution_mode="wu_daily_history_finalized",
        )
        self.assertEqual(reference["market_reference_max_c"], 16.0)
        self.assertEqual(reference["market_reference_bucket"], 16)
        self.assertEqual(reference["market_reference_source"], "wu_daily_history_summary")
        self.assertEqual(reference["market_reference_status"], "wu_source_open_day")

    def test_build_market_reference_display_marks_open_day_as_market_aligned_not_final(self):
        display = build_market_reference_display(
            market_reference_max_c=16.0,
            market_reference_bucket=16,
            market_reference_source="wu_daily_history_summary",
            market_reference_status="wu_source_open_day",
            market_reference_finalized=False,
            proxy_day_max_c=15.0,
        )
        self.assertIsNotNone(display)
        self.assertIn("WU daily summary", display["summary"])
        self.assertIn("market-aligned", display["status_line"])
        self.assertIn("+1.0°C", display["detail"])

    def test_should_emit_wu_source_update_alert_only_after_seed_state(self):
        confirm = {
            "source_confirmed_intraday": True,
            "confirm_status": "current_day_summary_open",
            "source_summary_bucket": 16,
        }
        self.assertFalse(should_emit_wu_source_update_alert(None, None, confirm))
        self.assertFalse(should_emit_wu_source_update_alert(16, "current_day_summary_open", confirm))
        self.assertTrue(should_emit_wu_source_update_alert(15, "current_day_summary_open", confirm))


if __name__ == "__main__":
    unittest.main()
