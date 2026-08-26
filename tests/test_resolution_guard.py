import unittest

from gates.project_resolution_guard import build_resolution_guard, resolve_resolution_mode


class ResolutionGuardTests(unittest.TestCase):
    def test_detects_wu_daily_history_mode_from_source_url(self):
        mode = resolve_resolution_mode(
            {"source_url": "https://www.wunderground.com/history/daily/gb/london/EGLC"}
        )
        self.assertEqual(mode, "wu_daily_history_finalized")

    def test_blocks_fact_like_intraday_signal_for_wu_finalized_markets(self):
        guard = build_resolution_guard(
            {
                "source": "Weather Underground (EGLC)",
                "source_url": "https://www.wunderground.com/history/daily/gb/london/EGLC",
            },
            decision_source="new_day_max_alert",
            closeout_mode=True,
            locked=True,
            history_confirm={
                "confirm_status": "current_day_summary_open",
                "source_summary_max_c": 15.0,
                "target_local_date": "2026-04-22",
                "finalized": False,
            },
        )
        self.assertTrue(guard["action_blocked"])
        self.assertFalse(guard["alert_allowed"])
        self.assertEqual(guard["status"], "wu_history_open_day_unfinalized")
        self.assertEqual(guard["history_confirm_status"], "current_day_summary_open")
        self.assertEqual(guard["history_source_summary_max_c"], 15.0)

    def test_allows_model_only_signal_even_if_market_finalizes_on_wu_history(self):
        guard = build_resolution_guard(
            {
                "source": "Weather Underground (EHAM)",
                "source_url": "https://www.wunderground.com/history/daily/nl/schiphol/EHAM",
            },
            decision_source="MODEL_BLEND",
            closeout_mode=False,
            locked=False,
        )
        self.assertFalse(guard["action_blocked"])
        self.assertTrue(guard["alert_allowed"])
        self.assertEqual(guard["status"], "forecast_only_resolution_pending")

    def test_allows_fact_like_signal_when_wu_history_row_is_finalized(self):
        guard = build_resolution_guard(
            {
                "source": "Weather Underground (LFPG)",
                "source_url": "https://www.wunderground.com/history/daily/fr/paris/LFPG",
            },
            decision_source="ACTUAL_MAX",
            closeout_mode=True,
            locked=True,
            history_confirm={
                "confirm_status": "finalized_confirmed",
                "source_summary_max_c": 19.0,
                "target_local_date": "2026-04-21",
                "finalized": True,
            },
        )
        self.assertFalse(guard["action_blocked"])
        self.assertTrue(guard["alert_allowed"])
        self.assertEqual(guard["status"], "wu_history_finalized_confirmed")

    def test_keeps_direct_observation_markets_unblocked(self):
        guard = build_resolution_guard(
            {
                "source": "NOAA / weather.gov",
                "source_url": "https://www.weather.gov/wrh/timeseries?site=UUWW",
            },
            decision_source="new_day_max_alert",
            closeout_mode=True,
            locked=True,
        )
        self.assertFalse(guard["action_blocked"])
        self.assertTrue(guard["alert_allowed"])
        self.assertEqual(guard["status"], "direct_observation_resolution")


if __name__ == "__main__":
    unittest.main()
