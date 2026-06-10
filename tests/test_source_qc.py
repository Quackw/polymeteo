import unittest
from datetime import datetime, timezone

from evidence import project_source_qc, source_qc_reliability, source_qc_utils
from forecast.project_confidence import compute_forecast_confidence
from forecast.project_confidence import apply_source_quality_confidence_adjustment
from evidence.project_source_qc import (
    build_source_qc_contract,
    build_source_reliability_profile,
    update_source_qc_history,
    update_verification_counters,
)


class SourceQCTests(unittest.TestCase):
    def test_source_qc_facade_reexports_canonical_helpers(self):
        self.assertIs(project_source_qc._safe_float, source_qc_utils._safe_float)
        self.assertIs(project_source_qc._parse_timestamp_to_age_minutes, source_qc_utils._parse_timestamp_to_age_minutes)
        self.assertIs(project_source_qc._quality_grade, source_qc_utils._quality_grade)
        self.assertIs(project_source_qc.update_verification_counters, source_qc_reliability.update_verification_counters)
        self.assertIs(project_source_qc.build_source_reliability_profile, source_qc_reliability.build_source_reliability_profile)

    def test_build_source_qc_contract_flags_stale_and_divergent_inputs(self):
        contract = build_source_qc_contract(
            cycle_utc="2026-04-20T09:10:00+00:00",
            icao="EGLC",
            state_row={
                "metar_age_min": 42,
                "forecast_full": {"hourly": {}},
                "forecast_loaded_at": "2026-04-20T05:00:00+00:00",
                "model_cycle_updated_at": "2026-04-20T06:30:00+00:00",
                "last_wu_obs": {"obs_epoch": 1_776_600_000},
                "wu_temp": 20.0,
                "pws_temp": 20.4,
                "pws_time": "2026-04-20T08:30:00+00:00",
                "model_max_range": (18.0, 21.0),
            },
            metar={
                "source": "AviationWX",
                "raw": "SPECI EGLC 200910Z AUTO 18012KT 9999 SCT020 17/11 Q1013",
                "temp_c_precise": 17.4,
                "dewpoint_c_precise": 11.0,
                "wind_dir": "180",
                "wind_kt": 12,
            },
            taf_raw="TAF EGLC 200900Z 2010/2018 18010KT 9999 SCT020 TX19/2014Z",
            taf_parsed={"tx": 19, "_meta": {"parse_ok": True}},
            nearby=[
                {"temp": 17.0, "dist_km": 10, "obs_age_min": 8},
                {"temp": 16.8, "dist_km": 18, "obs_age_min": 25},
            ],
            consensus_info={"status": "mixed", "score": 0.45, "neighbor_count": 2, "support_count": 4, "weighted_spread": 1.4},
            nowcast_info={"status": "medium"},
            day_state_info={"state": "PEAK_LOCKED"},
            temperature_contract={"closeout_mode": True, "conflict_flags": ["forecast_above_daymax_after_peak", "taf_conflict"]},
        )

        self.assertEqual(contract["icao"], "EGLC")
        self.assertEqual(contract["metar_report_type"], "SPECI")
        self.assertTrue(contract["metar_special_flag"])
        self.assertTrue(contract["metar_auto_flag"])
        self.assertIn("stale_metar", contract["stale_flags"])
        self.assertIn("wu_metar_divergence", contract["source_conflict_flags"])
        self.assertIn("taf_conflict", contract["source_conflict_flags"])
        self.assertIn("forecast_above_daymax_after_peak", contract["source_conflict_flags"])
        self.assertLess(contract["freshness_score"], 0.8)
        self.assertLess(contract["source_consistency_score"], 0.8)
        self.assertTrue(contract["forecast_semantic_stale_flag"])
        self.assertEqual(contract["source_quality_grade"], "D")
        self.assertFalse(contract["verification_ready_flag"])

    def test_ensemble_loaded_counts_as_forecast_without_primary_age(self):
        contract = build_source_qc_contract(
            cycle_utc="2026-04-20T09:10:00+00:00",
            icao="RJTT",
            state_row={
                "metar_age_min": 8,
                "model_cycle_updated_at": "2026-04-20T09:05:00+00:00",
                "model_maxes": {
                    "gfs_seamless": 20.8,
                    "ecmwf_ifs025": 21.0,
                    "icon_seamless": 21.8,
                },
                "model_max_avg": 21.1,
            },
            metar={
                "source": "NOAA txt",
                "raw": "RJTT 200900Z 18008KT 9999 FEW030 20/13 Q1012",
                "temp_c": 20.0,
                "dewpoint_c": 13.0,
                "wind_dir": "180",
                "wind_kt": 8,
            },
            taf_raw="",
            taf_parsed={},
            temperature_contract={"display_tmax": 21.0},
            now_utc=datetime(2026, 4, 20, 9, 10, tzinfo=timezone.utc),
        )

        self.assertTrue(contract["forecast_loaded"])
        self.assertFalse(contract["primary_forecast_loaded"])
        self.assertTrue(contract["ensemble_loaded"])
        self.assertEqual(contract["model_count"], 3)
        self.assertEqual(contract["model_names"], ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"])
        self.assertEqual(contract["forecast_age_min"], None)
        self.assertEqual(contract["model_cycle_age_min"], 5)
        self.assertEqual(contract["model_spread"], 1.0)
        self.assertNotIn("forecast_age_unknown", contract["stale_flags"])
        self.assertTrue(contract["verification_ready_flag"])

    def test_advisory_weather_flags_do_not_degrade_clean_source_to_d(self):
        contract = build_source_qc_contract(
            cycle_utc="2026-06-01T18:35:00+00:00",
            icao="OPKC",
            state_row={
                "metar_age_min": 5,
                "forecast_full": {"hourly": {}},
                "forecast_loaded_at": "2026-06-01T17:35:00+00:00",
                "model_cycle_updated_at": "2026-06-01T18:20:00+00:00",
                "model_maxes": {
                    "gfs_seamless": 36.0,
                    "ecmwf_ifs025": 37.0,
                    "icon_seamless": 38.0,
                },
            },
            metar={
                "source": "NOAA txt",
                "raw": "OPKC 011830Z 26018KT 9999 SCT030 30/25 Q1005",
                "temp_c": 30.0,
                "dewpoint_c": 25.0,
                "wind_dir": "260",
                "wind_kt": 18,
            },
            taf_raw="TAF OPKC 011700Z 0118/0218 26015KT 9999 SCT030",
            taf_parsed={"_meta": {"parse_ok": True}},
            nowcast_info={"status": "medium"},
            temperature_contract={
                "closeout_mode": True,
                "conflict_flags": ["forecast_above_daymax_after_peak"],
            },
            now_utc=datetime(2026, 6, 1, 18, 35, tzinfo=timezone.utc),
        )

        self.assertIn("nowcast_conflict", contract["source_conflict_flags"])
        self.assertIn("forecast_above_daymax_after_peak", contract["source_conflict_flags"])
        self.assertIn("closeout_mode", contract["source_conflict_flags"])
        self.assertNotEqual(contract["source_quality_grade"], "D")

    def test_reliability_profile_aggregates_verification_counters(self):
        counters = {}
        counters = update_verification_counters(
            counters,
            {
                "verification_quality_grade": "B",
                "taf_support_flag": True,
                "nearby_supported_flag": True,
                "nowcast_hit_flag": True,
                "nowcast_false_alarm_flag": False,
                "false_upside_after_closeout_flag": False,
                "source_qc_snapshot": {
                    "stale_flags": ["stale_metar"],
                    "source_conflict_flags": ["wu_metar_divergence"],
                    "consensus_status": "mixed",
                },
            },
        )
        counters = update_verification_counters(
            counters,
            {
                "verification_quality_grade": "F",
                "taf_support_flag": False,
                "nearby_supported_flag": False,
                "nowcast_hit_flag": False,
                "nowcast_false_alarm_flag": True,
                "false_upside_after_closeout_flag": True,
                "source_qc_snapshot": {
                    "stale_flags": [],
                    "source_conflict_flags": [],
                    "consensus_status": "confirmed",
                },
            },
        )

        history = update_source_qc_history([], {"cycle_utc": "1", "freshness_score": 0.9, "source_consistency_score": 0.8, "observation_trust_score": 0.8})
        history = update_source_qc_history(history, {"cycle_utc": "2", "freshness_score": 0.5, "source_consistency_score": 0.6, "observation_trust_score": 0.5})
        profile = build_source_reliability_profile(
            stats_log=[{"tmax_absolute_error": 0.4}, {"tmax_absolute_error": 1.2}],
            source_qc_history=history,
            verification_counters=counters,
        )

        self.assertEqual(profile["sample_size"], 2)
        self.assertEqual(profile["usable_verified_sample_size"], 1)
        self.assertAlmostEqual(profile["taf_support_rate"], 1.0)
        self.assertAlmostEqual(profile["stale_metar_rate"], 1.0)
        self.assertAlmostEqual(profile["wu_metar_divergence_rate"], 1.0)
        self.assertAlmostEqual(profile["parse_failure_rate"], 0.0)
        self.assertAlmostEqual(profile["nearby_support_rate"], 1.0)
        self.assertIsNotNone(profile["reliability_score"])

    def test_confidence_drops_when_source_quality_is_weak(self):
        clean = compute_forecast_confidence(
            model_spread=1.0,
            factors={"past_peak": False, "use_taf_tx": True},
            metar_age_min=8,
            has_metar=True,
        )
        weak = compute_forecast_confidence(
            model_spread=1.0,
            factors={"past_peak": False, "use_taf_tx": True},
            metar_age_min=8,
            has_metar=True,
            source_qc={
                "freshness_score": 0.32,
                "source_consistency_score": 0.40,
                "observation_trust_score": 0.35,
                "source_conflict_flags": ["wu_metar_divergence", "forecast_above_daymax_after_peak"],
                "stale_flags": ["stale_metar"],
                "parse_flags": ["metar_dewpoint_missing"],
            },
            source_reliability={"reliability_score": 0.42},
        )

        self.assertLess(weak, clean)

    def test_weak_sample_blocks_positive_verified_uplift(self):
        adjusted = apply_source_quality_confidence_adjustment(
            70,
            source_qc={"source_quality_grade": "A"},
            source_reliability={
                "reliability_score": 0.9,
                "wu_support_rate": 1.0,
                "weak_sample_flag": True,
                "usable_verified_sample_size": 2,
            },
            verified_support={"wu_supported_flag": True},
        )
        self.assertLessEqual(adjusted, 72)

    def test_nearby_supported_closeout_can_receive_bounded_positive_uplift(self):
        adjusted = apply_source_quality_confidence_adjustment(
            68,
            source_qc={
                "source_quality_grade": "B",
                "model_spread": 1.0,
            },
            source_reliability={
                "reliability_score": 0.82,
                "nearby_support_rate": 0.9,
                "weak_sample_flag": False,
                "usable_verified_sample_size": 7,
            },
            regime="closing_day",
            verified_support={"nearby_supported_flag": True},
        )
        self.assertGreater(adjusted, 68)


if __name__ == "__main__":
    unittest.main()
