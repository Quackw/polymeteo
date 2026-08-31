import unittest
from datetime import date, datetime, timezone

from zoneinfo import ZoneInfo

missing_optional_dependency = None

try:
    import pandas as pd
    from scripts.ltac_tmax_daily_features import (
        aggregate_daily_features,
        compute_correlation_table,
        quality_summary,
    )
except ModuleNotFoundError as exc:
    missing_optional_dependency = exc.name
    pd = None
    aggregate_daily_features = None
    compute_correlation_table = None
    quality_summary = None


LOCAL_TZ = ZoneInfo("Europe/Istanbul")


def _obs_row(hour_local: int, temp_c: float, cloud_fraction: float, weather: str = ""):
    # Midnight in Istanbul is on the previous UTC day, never hour -03.
    local_time = datetime(2026, 4, 17, hour_local, tzinfo=LOCAL_TZ)
    timestamp_utc = local_time.astimezone(timezone.utc).isoformat()
    timestamp_local = local_time.isoformat()
    return {
        "timestamp_utc": timestamp_utc,
        "timestamp_local": timestamp_local,
        "date_local": "2026-04-17",
        "hour_local": hour_local,
        "air_temperature_c": temp_c,
        "dew_point_c": temp_c - 5.0,
        "dew_point_depression_c": 5.0,
        "pressure_reference_hpa": 1012.0 + hour_local / 10.0,
        "wind_direction_deg": 45.0 + hour_local,
        "wind_sector": "NE",
        "wind_speed_kt": 6.0,
        "visibility_km": 10.0,
        "cloud_fraction": cloud_fraction,
        "ceiling_ft": 12000.0,
        "temp_trend_60m_c": 0.4,
        "temp_trend_120m_c": 0.8,
        "pressure_trend_60m_hpa": 0.1,
        "present_weather_codes": weather,
        "raw_metar": "METAR LTAC",
        "sunrise_local_str": "2026-04-17 06:00:00+0300",
        "sunset_local_str": "2026-04-17 19:30:00+0300",
        "sea_level_pressure_hpa": 1012.0,
        "gust_kt": 8.0,
    }


@unittest.skipIf(
    pd is None,
    f"optional LTAC dependency is not installed: {missing_optional_dependency}",
)
class LtacTmaxDailyFeaturesTests(unittest.TestCase):
    def test_midnight_fixture_retains_exact_timezone_identity(self):
        row = _obs_row(0, 10.0, 0.05)
        self.assertEqual(row["timestamp_utc"], "2026-04-16T21:00:00+00:00")
        self.assertEqual(
            datetime.fromisoformat(row["timestamp_utc"]),
            datetime.fromisoformat(row["timestamp_local"]),
        )

    def test_aggregate_daily_features_builds_valid_day_and_flags(self):
        observations = pd.DataFrame(
            [_obs_row(hour, 10.0 + hour / 2.0, 0.05 if hour < 12 else 0.25) for hour in range(0, 24)]
        )

        daily = aggregate_daily_features(observations, local_tz=LOCAL_TZ)

        self.assertEqual(len(daily), 1)
        row = daily.iloc[0]
        self.assertEqual(row["date_local"], date(2026, 4, 17))
        self.assertTrue(bool(row["valid_tmax_day"]))
        self.assertTrue(bool(row["has_afternoon_observation"]))
        self.assertEqual(row["tmax_time_local"], "23:00")
        self.assertTrue(bool(row["clear_sky_morning_flag"]))
        self.assertFalse(bool(row["morning_precip_flag"]))

    def test_compute_correlation_table_returns_sorted_numeric_features(self):
        daily = pd.DataFrame(
            [
                {
                    "valid_tmax_day": True,
                    "tmax_c": 20.0 + idx,
                    "feature_a": 10.0 + idx,
                    "feature_b": 50.0 - idx,
                }
                for idx in range(40)
            ]
        )

        corr = compute_correlation_table(daily)

        self.assertFalse(corr.empty)
        self.assertIn("feature_a", set(corr["feature"]))
        self.assertIn("feature_b", set(corr["feature"]))
        self.assertGreaterEqual(float(corr.iloc[0]["abs_pearson_r"]), float(corr.iloc[-1]["abs_pearson_r"]))

    def test_quality_summary_counts_rows_and_coverage(self):
        observations = pd.DataFrame(
            [
                _obs_row(6, 12.0, 0.1),
                _obs_row(9, 15.0, 0.2),
                _obs_row(12, 18.0, 0.3),
            ]
        )
        daily = pd.DataFrame(
            [
                {"date_local": date(2026, 4, 17), "valid_tmax_day": True},
            ]
        )

        summary = quality_summary(observations, daily)

        self.assertEqual(summary["observation_rows"], 3)
        self.assertEqual(summary["daily_rows"], 1)
        self.assertEqual(summary["valid_tmax_days"], 1)
        self.assertIn("air_temperature_c", summary["missing_share"])
        self.assertGreaterEqual(summary["iem_metar_coverage"], 1.0)


if __name__ == "__main__":
    unittest.main()
