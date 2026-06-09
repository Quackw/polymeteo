import csv
import tempfile
import unittest
from pathlib import Path

import scripts.quant_memory_core as qmc


def test_qingdao_profile_is_available_for_simulation():
    profile = qmc.STATION_PROFILES["ZSQD"]

    assert profile.city == "Qingdao"
    assert profile.hourly_path.name == "ZSQD_hourly_archive.csv"
    assert profile.daily_path.name == "ZSQD_daily_max_series.csv"


class QuantMemoryRegimeFilterTests(unittest.TestCase):
    def _install_profile(self, root: Path):
        hourly = root / "hourly.csv"
        daily = root / "daily.csv"
        with hourly.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "timestamp_local",
                    "temp_c",
                    "wind_speed_kt",
                    "cloud_cover_category",
                    "shortwave_radiation",
                ],
            )
            writer.writeheader()
            writer.writerows(
                [
                    {
                        "timestamp_local": "2024-05-10T11:00:00",
                        "temp_c": "15.0",
                        "wind_speed_kt": "5",
                        "cloud_cover_category": "CAVOK",
                        "shortwave_radiation": "700",
                    },
                    {
                        "timestamp_local": "2024-05-11T11:00:00",
                        "temp_c": "15.1",
                        "wind_speed_kt": "18",
                        "cloud_cover_category": "OVC",
                        "shortwave_radiation": "120",
                    },
                    {
                        "timestamp_local": "2024-05-12T11:00:00",
                        "temp_c": "18.0",
                        "wind_speed_kt": "4",
                        "cloud_cover_category": "CAVOK",
                        "shortwave_radiation": "720",
                    },
                ]
            )
        with daily.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["local_date", "daily_max_c", "anchor_tmax_c"])
            writer.writeheader()
            writer.writerows(
                [
                    {"local_date": "2024-05-10", "daily_max_c": "22.0", "anchor_tmax_c": "21.5"},
                    {"local_date": "2024-05-11", "daily_max_c": "18.0", "anchor_tmax_c": "21.2"},
                    {"local_date": "2024-05-12", "daily_max_c": "24.0", "anchor_tmax_c": "22.0"},
                ]
            )
        qmc.STATION_PROFILES["TEST"] = qmc.StationProfile(
            station_id="TEST",
            city="Test City",
            hourly_path=hourly,
            daily_path=daily,
            hourly_time_column="timestamp_local",
            hourly_temp_column="temp_c",
            daily_date_column="local_date",
            daily_tmax_column="daily_max_c",
        )

    def test_regime_strictness_filters_windy_cloudy_analogues(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                basic = qmc.get_tmax_probability(
                    "TEST",
                    current_month=5,
                    current_hour=11,
                    current_temp=15.0,
                    target_strike=20.0,
                    temp_tolerance=0.5,
                    current_wind_speed_kmh=9.0,
                    current_cloud_cover_pct=0.0,
                    regime_strictness=False,
                )
                strict = qmc.get_tmax_probability(
                    "TEST",
                    current_month=5,
                    current_hour=11,
                    current_temp=15.0,
                    target_strike=20.0,
                    temp_tolerance=0.5,
                    current_wind_speed_kmh=9.0,
                    wind_tolerance_kmh=5.0,
                    current_cloud_cover_pct=0.0,
                    cloud_tolerance_pct=25.0,
                    current_shortwave_radiation=700.0,
                    shortwave_tolerance_wm2=100.0,
                    regime_strictness=True,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertEqual(basic["total_similar_days"], 2)
        self.assertEqual(basic["probability_pct"], 50.0)
        self.assertEqual(strict["temperature_only_similar_days"], 2)
        self.assertEqual(strict["regime_filtered_out_days"], 1)
        self.assertEqual(strict["total_similar_days"], 1)
        self.assertEqual(strict["probability_pct"], 100.0)
        self.assertEqual(strict["sample_matches"][0]["cloud_cover_pct"], 0.0)
        self.assertAlmostEqual(strict["sample_matches"][0]["wind_speed_kmh"], 9.3)

    def test_regime_strictness_falls_back_to_temperature_hour_when_empty(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                result = qmc.get_tmax_probability(
                    "TEST",
                    current_month=5,
                    current_hour=11,
                    current_temp=15.0,
                    target_strike=20.0,
                    temp_tolerance=0.5,
                    current_wind_speed_kmh=80.0,
                    wind_tolerance_kmh=1.0,
                    current_cloud_cover_pct=100.0,
                    cloud_tolerance_pct=1.0,
                    regime_strictness=True,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertTrue(result["regime_fallback_used"])
        self.assertEqual(result["strict_regime_similar_days"], 0)
        self.assertEqual(result["temperature_only_similar_days"], 2)
        self.assertEqual(result["regime_filtered_out_days"], 2)
        self.assertEqual(result["total_similar_days"], 2)
        self.assertEqual(result["probability_pct"], 50.0)

    def test_anchor_delta_counts_exact_strike_boundary(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                result = qmc.get_tmax_probability(
                    "TEST",
                    current_month=5,
                    current_hour=11,
                    current_temp=15.0,
                    target_strike=22.0,
                    temp_tolerance=0.5,
                    anchor_tmax=21.8,
                    regime_strictness=False,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertEqual(result["total_similar_days"], 2)
        self.assertEqual(result["exceeding_strike_days"], 1)
        self.assertEqual(result["probability_pct"], 50.0)
        self.assertFalse(result["forecast_error_memory_used"])
        self.assertEqual(result["forecast_error_memory_status"], "sparse_historical_anchor_matches")
        self.assertTrue(result["delta_samples"][0]["hit_required_delta"])

    def test_forecast_error_memory_becomes_primary_with_enough_anchor_rows(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                result = qmc.get_tmax_probability(
                    "TEST",
                    current_month=5,
                    current_hour=11,
                    current_temp=15.0,
                    target_strike=22.0,
                    temp_tolerance=0.5,
                    anchor_tmax=21.8,
                    anchor_tolerance=1.0,
                    forecast_error_min_base_days=2,
                    regime_strictness=False,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertEqual(result["method"], "forecast_error_memory")
        self.assertTrue(result["forecast_error_memory_used"])
        self.assertEqual(result["total_similar_days"], 3)
        self.assertEqual(result["exceeding_strike_days"], 2)
        self.assertEqual(result["probability_pct"], 66.67)
        self.assertEqual(result["required_delta_c"], 0.2)
        self.assertEqual(result["sample_matches"][0]["forecast_error_c"], 0.5)

    def test_empty_exact_hour_falls_back_to_adjacent_hour(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                result = qmc.get_tmax_probability(
                    "TEST",
                    current_month=5,
                    current_hour=12,
                    current_temp=15.0,
                    target_strike=20.0,
                    temp_tolerance=0.5,
                    regime_strictness=False,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertTrue(result["hour_fallback_used"])
        self.assertEqual(result["hour_fallback_hours"], [11])
        self.assertEqual(result["total_similar_days"], 2)
        self.assertEqual(result["probability_pct"], 50.0)

    def test_empty_exact_temp_falls_back_to_wide_temperature_band(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                result = qmc.get_tmax_probability(
                    "TEST",
                    current_month=5,
                    current_hour=11,
                    current_temp=13.2,
                    target_strike=20.0,
                    temp_tolerance=0.5,
                    regime_strictness=False,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertTrue(result["wide_temp_fallback_used"])
        self.assertEqual(result["inputs"]["effective_temp_tolerance"], 2.0)
        self.assertEqual(result["total_similar_days"], 2)


if __name__ == "__main__":
    unittest.main()
