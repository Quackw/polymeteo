import unittest

from forecast import project_weather_nuance_pack
from forecast import weather_nuance_factors
from forecast.project_weather_nuance_pack import (
    calibrate_confidence_bucket,
    build_system_hardening_matrix,
    city_profile_for,
    classify_alert_timing_state,
    classify_day_wind_role,
    classify_history_signal,
    classify_moisture_gate,
    classify_night_wind_role,
    dewpoint_deficit,
    should_allow_confirmed_alert,
)


class WeatherNuancePackTests(unittest.TestCase):
    def test_weather_factor_helpers_are_reexported_from_canonical_module(self):
        self.assertIs(project_weather_nuance_pack.city_profile_for, weather_nuance_factors.city_profile_for)
        self.assertIs(project_weather_nuance_pack.classify_day_wind_role, weather_nuance_factors.classify_day_wind_role)
        self.assertIs(project_weather_nuance_pack.classify_night_wind_role, weather_nuance_factors.classify_night_wind_role)
        self.assertIs(project_weather_nuance_pack.classify_moisture_gate, weather_nuance_factors.classify_moisture_gate)
        self.assertIs(project_weather_nuance_pack.dewpoint_deficit, weather_nuance_factors.dewpoint_deficit)

    def test_day_wind_strong_suppresses_tmax(self):
        result = classify_day_wind_role(wind_mps=8.8)

        self.assertEqual(result["role"], "wind_suppresses_tmax")
        self.assertEqual(result["effect"], "suppresses_tmax")

    def test_tel_aviv_onshore_wind_caps_tmax(self):
        result = classify_day_wind_role(
            wind_mps=4.0,
            wind_dir_deg=280,
            city_profile=city_profile_for("LLBG"),
        )

        self.assertEqual(result["role"], "sea_breeze_cap")
        self.assertEqual(result["effect"], "caps_tmax")

    def test_night_calm_supports_lower_tmin(self):
        result = classify_night_wind_role(wind_mps=1.0)

        self.assertEqual(result["role"], "calm_radiative_cooling")
        self.assertEqual(result["effect"], "supports_lower_tmin")

    def test_night_wind_mixing_blocks_cooling(self):
        result = classify_night_wind_role(wind_mps=5.5)

        self.assertEqual(result["role"], "night_mixing_blocks_cooling")
        self.assertEqual(result["effect"], "keeps_tmin_higher")

    def test_dewpoint_deficit_and_dry_tmax_gate(self):
        self.assertEqual(dewpoint_deficit(25.0, 10.0), 15.0)
        result = classify_moisture_gate(temp_c=25.0, dewpoint_c=10.0, humidity_pct=38.0, market="tmax")

        self.assertEqual(result["role"], "dry_air_supports_heating")
        self.assertEqual(result["effect"], "supports_tmax")

    def test_dewpoint_floor_limits_tmin(self):
        result = classify_moisture_gate(temp_c=8.0, dewpoint_c=7.0, humidity_pct=92.0, market="tmin")

        self.assertEqual(result["role"], "dewpoint_floor_limits_tmin")
        self.assertEqual(result["effect"], "keeps_tmin_higher")

    def test_history_signal_insufficient_when_sample_small(self):
        result = classify_history_signal(sample_size=4, hit_rate=0.9, conflict_rate=0.0)

        self.assertEqual(result["history_status"], "insufficient_history")
        self.assertEqual(result["allowed_use"], "shadow_only")

    def test_history_signal_noisy_hold_when_conflict_high(self):
        result = classify_history_signal(sample_size=20, hit_rate=0.8, conflict_rate=0.3)

        self.assertEqual(result["history_status"], "noisy_history_hold")
        self.assertEqual(result["allowed_use"], "audit_only")

    def test_alert_timing_separates_prealert_from_confirmed(self):
        prealert = classify_alert_timing_state(has_pre_signal=True)
        confirmed = classify_alert_timing_state(truth_confirmed=True)

        self.assertEqual(prealert["alert_state"], "pre_alert")
        self.assertEqual(confirmed["alert_state"], "market_confirmed")

    def test_confirmed_alert_requires_settlement_pass_and_no_duplicate(self):
        self.assertTrue(should_allow_confirmed_alert(settlement_status="pass", truth_confirmed=True))
        self.assertFalse(should_allow_confirmed_alert(settlement_status="watch", truth_confirmed=True))
        self.assertFalse(should_allow_confirmed_alert(settlement_status="pass", truth_confirmed=True, already_sent=True))

    def test_confidence_is_capped_on_truth_mismatch(self):
        result = calibrate_confidence_bucket(
            source_alignment="mismatch",
            settlement_status="fail",
            model_agreement="agree",
            support_noise="low",
            history_maturity="usable_support",
        )

        self.assertEqual(result["confidence_bucket"], "caution")
        self.assertLessEqual(result["confidence_score"], 35)
        self.assertIn("truth/settlement conflict", result["cap_reason"])

    def test_city_profiles_are_city_specific(self):
        llbg = city_profile_for("LLBG")
        ltac = city_profile_for("LTAC")
        eglc = city_profile_for("EGLC")

        self.assertEqual(llbg["profile_type"], "coastal_mediterranean_airport")
        self.assertEqual(ltac["profile_type"], "elevated_continental_airport")
        self.assertEqual(eglc["profile_type"], "maritime_urban_airport")

    def test_system_hardening_matrix_covers_ten_blocks(self):
        rows = build_system_hardening_matrix()

        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0]["task"], "truth_state_hardening_recovery")
        self.assertEqual(rows[-1]["task"], "confidence_honesty_calibration")
        self.assertTrue(all(row["status"] == "done" for row in rows))


if __name__ == "__main__":
    unittest.main()
