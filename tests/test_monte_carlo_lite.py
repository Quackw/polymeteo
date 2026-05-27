import csv
import tempfile
import unittest
from pathlib import Path

from scripts import monte_carlo_lite as mcl
from scripts import quant_memory_core as qmc


class MonteCarloLiteTests(unittest.TestCase):
    def _install_profile(self, root: Path):
        hourly = root / "hourly.csv"
        daily = root / "daily.csv"
        with hourly.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["timestamp_local", "temp_c"])
            writer.writeheader()
            writer.writerow({"timestamp_local": "2024-05-10T11:00:00", "temp_c": "15.0"})
        with daily.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "local_date",
                    "daily_max_c",
                    "anchor_tmax_c",
                    "avg_cloud_cover_pct",
                    "avg_wind_speed_kmh",
                ],
            )
            writer.writeheader()
            for idx, tmax in enumerate([19.0, 20.0, 20.5, 21.0, 18.5, 20.2, 19.8, 21.4, 20.7, 19.5], start=1):
                writer.writerow(
                    {
                        "local_date": f"2024-05-{idx:02d}",
                        "daily_max_c": tmax,
                        "anchor_tmax_c": "19.5",
                        "avg_cloud_cover_pct": "50",
                        "avg_wind_speed_kmh": "10",
                    }
                )
        qmc.STATION_PROFILES["MCLT"] = qmc.StationProfile(
            station_id="MCLT",
            city="Monte Carlo Test",
            hourly_path=hourly,
            daily_path=daily,
            hourly_time_column="timestamp_local",
            hourly_temp_column="temp_c",
            daily_date_column="local_date",
            daily_tmax_column="daily_max_c",
        )

    def test_simulation_returns_range_and_strike_probability(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                result = mcl.simulate_tmax_distribution(
                    station_id="MCLT",
                    current_month=5,
                    current_hour=11,
                    current_temp=18.0,
                    day_max=18.0,
                    anchor_tmax=19.5,
                    target_strikes=[20.0],
                    current_wind_speed_kmh=10.0,
                    current_cloud_cover_pct=50.0,
                    simulations=1000,
                    min_base_days=8,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertTrue(result["available"])
        self.assertEqual(result["base_days"], 10)
        self.assertEqual(result["simulations"], 1000)
        self.assertIn("20.0", result["strike_probabilities"])
        self.assertIsNotNone(result["p50_tmax_c"])
        self.assertLessEqual(result["p50_tmax_c"], result["p95_tmax_c"])

    def test_simulation_fails_closed_when_base_is_sparse(self):
        original = dict(qmc.STATION_PROFILES)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self._install_profile(Path(tmp))
                result = mcl.simulate_tmax_distribution(
                    station_id="MCLT",
                    current_month=5,
                    current_hour=11,
                    current_temp=18.0,
                    day_max=18.0,
                    anchor_tmax=19.5,
                    target_strikes=[20.0],
                    simulations=1000,
                    min_base_days=20,
                )
        finally:
            qmc.STATION_PROFILES.clear()
            qmc.STATION_PROFILES.update(original)

        self.assertFalse(result["available"])
        self.assertEqual(result["reason"], "sparse_forecast_error_base")


if __name__ == "__main__":
    unittest.main()
