import unittest
from datetime import datetime

missing_optional_dependency = None

try:
    import pandas as pd
    from scripts import ltac_today_nowcast as nowcast
    from scripts.ltac_today_nowcast_operational_helpers import (
        confidence_label,
        live_adjustment,
        scenario_label,
    )
except ModuleNotFoundError as exc:
    missing_optional_dependency = exc.name
    pd = None
    nowcast = None
    confidence_label = None
    live_adjustment = None
    scenario_label = None


@unittest.skipIf(
    pd is None,
    f"optional LTAC dependency is not installed: {missing_optional_dependency}",
)
class LtacTodayNowcastOperationalHelpersTests(unittest.TestCase):
    def test_scenario_label_detects_cloudy_suppression(self):
        row = pd.Series(
            {
                "h12_day_type_label": "clear dry heating",
                "h12_cloud_fraction": 0.2,
                "h12_precip_flag": False,
                "morning_precip_flag": False,
            }
        )
        live_context = {"latest_obs_cloud_fraction": 0.5}

        self.assertEqual(scenario_label(row, live_context), "cloudy suppression")

    def test_confidence_label_thresholds_match_wrapper(self):
        self.assertEqual(confidence_label(2.4, "clear dry heating"), "high")
        self.assertEqual(confidence_label(3.6, "clear dry heating"), "medium")
        self.assertEqual(confidence_label(5.0, "clear dry heating"), "low")
        self.assertEqual(nowcast.confidence_label(3.6, "clear dry heating"), "medium")

    def test_live_adjustment_trims_upper_tail_when_warming_stalls(self):
        current_row = pd.Series({"h12_cloud_fraction": 0.1})
        live_context = {
            "latest_obs_temp_c": 24.0,
            "latest_post_checkpoint_temp_trend_60m_c": 0.2,
            "latest_obs_cloud_fraction": 0.1,
            "max_obs_since_checkpoint_c": 24.0,
        }

        forecast, interval, adjustments = live_adjustment(
            26.0,
            (23.0, 27.5),
            current_row,
            live_context,
            datetime(2026, 4, 17, 15, 30),
        )

        self.assertEqual(forecast, 24.8)
        self.assertEqual(interval, (23.8, 25.2))
        self.assertTrue(any("warming stalled after noon" in item for item in adjustments))


if __name__ == "__main__":
    unittest.main()
