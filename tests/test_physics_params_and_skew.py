"""Tests for config/physics_params.json, multi-city sea breeze, and asymmetric bucket surfaces."""
from __future__ import annotations

import unittest

from forecast.bucket_probability_surface import (
    build_asymmetric_ensemble_surface,
    build_normal_ensemble_surface,
    two_piece_normal_cdf,
)
from forecast.project_forecast_engine import (
    compute_sea_breeze_adjustment,
    load_physics_params,
)


class PhysicsParamsAndSkewTests(unittest.TestCase):
    def test_physics_params_config_loads_coastal_cities(self):
        params = load_physics_params()
        cities = params.get("sea_breeze_cities") or {}
        for icao in ("EGLC", "LLBG", "LTFM", "RJTT", "ZSPD", "KMIA"):
            self.assertIn(icao, cities)

    def test_sea_breeze_works_for_expanded_coastal_cities(self):
        risk, penalty, desc = compute_sea_breeze_adjustment(
            icao="LTFM",
            temp=26.0,
            wind_dir=45,
            wind_kt=10,
            local_hour=14,
            fh={"humidity": 65, "cloud_cover": 20, "shortwave": 600, "cloud_low": 10},
        )
        self.assertEqual(risk, "🔴 ВЫСОКИЙ")
        self.assertEqual(penalty, -2.6)
        self.assertIn("Чёрное море", desc)

    def test_two_piece_normal_cdf_matches_normal_when_symmetric(self):
        self.assertAlmostEqual(two_piece_normal_cdf(20.0, 20.0, 1.0, 1.0), 0.5, places=6)

    def test_asymmetric_surface_shifts_mass_down_on_sea_breeze(self):
        common = dict(
            station="LLBG",
            forecast_tmax_c=25.0,
            calibration_mean_error_c=0.0,
            calibration_std_error_c=1.2,
            calibration_sample_size=30,
            calibration_method="run_matched",
        )
        sym = build_normal_ensemble_surface(**common)
        breeze = build_asymmetric_ensemble_surface(**common, regime="sea_breeze")
        upside = build_asymmetric_ensemble_surface(**common, regime="clear_morning_upside")

        total_breeze = sum(breeze.probabilities.values()) + breeze.lower_tail_probability + breeze.upper_tail_probability
        self.assertAlmostEqual(total_breeze, 1.0, places=5)

        lower_mass_sym = sum(p for b, p in sym.probabilities.items() if b < 25)
        lower_mass_breeze = sum(p for b, p in breeze.probabilities.items() if b < 25)
        upper_mass_sym = sum(p for b, p in sym.probabilities.items() if b > 25)
        upper_mass_upside = sum(p for b, p in upside.probabilities.items() if b > 25)

        self.assertGreater(lower_mass_breeze, lower_mass_sym)
        self.assertGreater(upper_mass_upside, upper_mass_sym)


if __name__ == "__main__":
    unittest.main()
