import unittest

from evidence.project_source_verification import (
    build_model_level_verification_fields,
    build_closeout_truth_path_guard,
    build_historical_source_verification_row,
    build_runtime_source_verification_row,
    derive_issued_phase,
    grade_verification_quality,
    verification_row_usable_for_calibration,
)


class SourceVerificationTests(unittest.TestCase):
    def test_closeout_truth_path_guard_blocks_reset_below_market_reference(self):
        guard = build_closeout_truth_path_guard(
            day_max=10.0,
            last_signal={
                "market_reference_max_c": 18.0,
                "temperature_truth_max_c": 18.0,
                "wu_history_summary_max_c": 18.0,
            },
            truth_contract={"canonical_max_c": 18.0},
        )

        self.assertFalse(guard["allowed"])
        self.assertEqual(guard["status"], "blocked_truth_path_loss")
        self.assertEqual(guard["reference_max_c"], 18.0)
        self.assertEqual(guard["reference_delta_c"], 8.0)

    def test_closeout_truth_path_guard_allows_aligned_closeout(self):
        guard = build_closeout_truth_path_guard(
            day_max=17.5,
            last_signal={"market_reference_max_c": 18.0},
            truth_contract={},
        )

        self.assertTrue(guard["allowed"])
        self.assertEqual(guard["status"], "ok")

    def test_derive_issued_phase_prefers_explicit_phase_then_day_state(self):
        self.assertEqual(
            derive_issued_phase(issued_phase="closing_day", day_state="PEAK_LOCKED", local_time="18:30"),
            "closing_day",
        )
        self.assertEqual(
            derive_issued_phase(day_state="PEAK_LOCKED", local_time="18:30"),
            "closing_day",
        )

    def test_grade_verification_quality_drops_with_low_completeness(self):
        self.assertEqual(
            grade_verification_quality(
                source_quality_grade="A",
                verification_ready_flag=False,
                metar_age_at_issue=20,
                issued_display_tmax=20.0,
                actual_daymax=19.5,
                model_spread_at_issue=None,
                taf_present_at_issue=None,
                wu_age_at_issue=None,
                pws_age_at_issue=None,
                nearby_count_at_issue=None,
                actual_peak_local=None,
            ),
            "D",
        )

    def test_grade_verification_quality_returns_f_for_unusable_sparse_row(self):
        self.assertEqual(
            grade_verification_quality(
                source_quality_grade="C",
                verification_ready_flag=False,
                metar_age_at_issue=None,
                issued_display_tmax=20.0,
                actual_daymax=None,
                model_spread_at_issue=None,
                taf_present_at_issue=None,
                wu_age_at_issue=None,
                pws_age_at_issue=None,
                nearby_count_at_issue=None,
                actual_peak_local=None,
            ),
            "F",
        )
        self.assertFalse(verification_row_usable_for_calibration({"verification_quality_grade": "F"}))
        self.assertTrue(verification_row_usable_for_calibration({"verification_quality_grade": "C"}))

    def test_build_historical_source_verification_row_uses_closeout_fact_first(self):
        row = build_historical_source_verification_row(
            {
                "icao": "ZSPD",
                "localdate": "2026-04-19",
                "timestamp_utc": "2026-04-19T12:00:00+00:00",
                "local_time": "20:30",
                "daystate": "PEAK_LOCKED",
                "observed_daymax": 24.0,
                "forecast_finalmax": 25.4,
                "predictedmax": 25.0,
                "realmax": 24.0,
                "error": -1.0,
                "metar_age_min": 41,
                "metar_temp": 20.0,
                "consensusstatus": "mixed",
                "nowcaststatus": "high",
                "model_range": 2.4,
                "metar_phenomena": "RA",
                "confidence": 72,
            },
            peak_local=13,
        )
        self.assertEqual(row["issued_phase"], "closing_day")
        self.assertEqual(row["issued_display_tmax"], 24.0)
        self.assertTrue(row["closeout_mode_at_issue"])
        self.assertIn("forecast_above_daymax_after_peak", row["source_conflict_flags_at_issue"])

    def test_build_runtime_source_verification_row_uses_iso_issue_time_and_taf_support(self):
        row = build_runtime_source_verification_row(
            icao="ZSPD",
            cfg={"peak_local": 13},
            state_row={
                "last_signal_snapshot": {
                    "timestamp_utc": "18:00",
                    "timestamp_iso_utc": "2026-04-20T18:00:00+00:00",
                    "issue_local_time": "20:00",
                    "display_tmax": 24.0,
                    "forecast_max": 24.3,
                    "issued_peak_local": "13:40",
                    "peak_local_source": "dynamic_astro_lag",
                    "hours_to_peak": None,
                    "past_peak": True,
                    "closeout_mode": True,
                },
                "last_source_qc_info": {
                    "source_quality_grade": "B",
                    "verification_ready_flag": True,
                    "metar_age_min": 8,
                    "model_spread": 1.0,
                    "taf_present": True,
                    "wu_age_min": 5,
                    "pws_age_min": None,
                    "nearby_count": 0,
                    "wu_metar_delta": 0.3,
                    "source_conflict_flags": [],
                    "stale_flags": [],
                    "parse_flags": [],
                    "consensus_status": "soft_confirmed",
                },
                "last_source_reliability_info": {},
                "last_temperature_contract": {
                    "temperature_phase": "closing_day",
                    "display_tmax": 24.0,
                    "closeout_mode": True,
                    "confidence_reason": "peak already locked",
                    "conflict_flags": [],
                },
                "last_metar": {"phenomena": []},
                "last_nowcast_info": {"status": "low"},
                "day_max_time_local": "13:20",
                "peak_lock_first_local": "13:05",
            },
            log_entry={
                "date": "2026-04-20",
                "real_max": 24.0,
                "predicted_max": 24.3,
                "model_maxes": {
                    "GFS Seamless": 24.8,
                    "ecmwf-ifs025": 23.8,
                    "bad_model": None,
                },
                "actual_peak_local": "13:20",
                "actual_peak_last_uptick_local": "13:20",
                "actual_peak_closeout_local": "13:05",
                "nowcast_status": "low",
                "taf_tx": 24,
                "confidence": 68,
            },
            now_utc=None,
        )

        self.assertIn("T", row["issued_at_utc"])
        self.assertEqual(row["issued_at_utc"], "2026-04-20T18:00:00+00:00")
        self.assertEqual(row["issued_peak_local"], "13:40")
        self.assertEqual(row["issued_peak_source_at_issue"], "dynamic_astro_lag")
        self.assertEqual(row["actual_peak_last_uptick_local"], "13:20")
        self.assertEqual(row["actual_peak_closeout_local"], "13:05")
        self.assertTrue(row["taf_support_flag"])
        self.assertTrue(row["wu_supported_flag"])
        self.assertEqual(row["taf_support_state"], "supported")
        self.assertEqual(row["taf_tx_abs_error"], 0.0)
        self.assertEqual(row["nowcast_support_state"], "quiet_day_supported")
        self.assertEqual(row["verification_quality_grade"], "B")
        self.assertEqual(row["model_maxes"], {"gfs_seamless": 24.8, "ecmwf_ifs025": 23.8})
        self.assertEqual(row["model_errors"], {"gfs_seamless": 0.8, "ecmwf_ifs025": 0.2})
        self.assertEqual(
            row["models_performance"],
            {
                "gfs_seamless": {"max": 24.8, "err": 0.8, "weight_at_time": None},
                "ecmwf_ifs025": {"max": 23.8, "err": 0.2, "weight_at_time": None},
            },
        )
        self.assertEqual(row["model_error_count"], 2)
        self.assertEqual(row["model_error_basis"], "actual_daymax")

    def test_model_level_verification_fields_are_safe_without_actual_truth(self):
        fields = build_model_level_verification_fields(
            {
                "model_maxes": {
                    "ICON Seamless": 20.2,
                    "ecmwf-ifs025": "bad",
                    "": 19.0,
                }
            },
            actual_daymax=None,
        )

        self.assertEqual(fields["model_maxes"], {"icon_seamless": 20.2})
        self.assertEqual(fields["model_errors"], {})
        self.assertEqual(
            fields["models_performance"],
            {"icon_seamless": {"max": 20.2, "err": None, "weight_at_time": None}},
        )
        self.assertEqual(fields["model_error_count"], 0)
        self.assertEqual(fields["model_error_basis"], "missing_actual_daymax")

    def test_build_runtime_source_verification_row_derives_peak_from_issue_time_and_hours_left(self):
        row = build_runtime_source_verification_row(
            icao="UUWW",
            cfg={"peak_local": 14},
            state_row={
                "last_signal_snapshot": {
                    "timestamp_iso_utc": "2026-04-20T09:45:00+00:00",
                    "issue_local_time": "12:45",
                    "display_tmax": 18.0,
                    "forecast_max": 18.5,
                    "hours_to_peak": 2.5,
                    "past_peak": False,
                    "closeout_mode": False,
                },
                "last_source_qc_info": {
                    "source_quality_grade": "B",
                    "verification_ready_flag": True,
                    "metar_age_min": 9,
                    "model_spread": 1.2,
                    "taf_present": True,
                    "taf_parse_ok": True,
                    "taf_window_alignment_flag": True,
                    "wu_age_min": None,
                    "pws_age_min": None,
                    "nearby_count": 0,
                    "source_conflict_flags": [],
                    "stale_flags": [],
                    "parse_flags": [],
                    "consensus_status": "confirmed",
                },
                "last_source_reliability_info": {},
                "last_temperature_contract": {
                    "temperature_phase": "before_peak",
                    "display_tmax": 18.0,
                    "closeout_mode": False,
                    "confidence_reason": "still building",
                    "conflict_flags": [],
                },
                "last_metar": {"phenomena": []},
                "last_nowcast_info": {"status": "low"},
                "day_max_time_local": "15:10",
                "peak_lock_first_local": "14:55",
            },
            log_entry={
                "date": "2026-04-20",
                "real_max": 18.0,
                "predicted_max": 18.5,
                "actual_peak_local": "15:10",
                "actual_peak_last_uptick_local": "15:10",
                "actual_peak_closeout_local": "14:55",
                "nowcast_status": "low",
                "taf_tx": 18,
                "confidence": 61,
                "used_taf_tx": False,
            },
            now_utc=None,
        )

        self.assertEqual(row["issued_peak_local"], "15:15")
        self.assertEqual(row["issue_local_time_at_issue"], "12:45")
        self.assertEqual(row["actual_peak_closeout_local"], "14:55")

    def test_build_runtime_source_verification_row_explains_missing_taf_support(self):
        row = build_runtime_source_verification_row(
            icao="UUWW",
            cfg={"peak_local": 14},
            state_row={
                "last_signal_snapshot": {
                    "timestamp_utc": "2026-04-20T10:00:00+00:00",
                    "display_tmax": 18.0,
                    "forecast_max": 18.5,
                    "hours_to_peak": 2.0,
                    "past_peak": False,
                    "closeout_mode": False,
                },
                "last_source_qc_info": {
                    "source_quality_grade": "B",
                    "verification_ready_flag": True,
                    "metar_age_min": 9,
                    "model_spread": 1.2,
                    "taf_present": True,
                    "taf_parse_ok": False,
                    "taf_window_alignment_flag": False,
                    "wu_age_min": None,
                    "pws_age_min": None,
                    "nearby_count": 0,
                    "source_conflict_flags": [],
                    "stale_flags": [],
                    "parse_flags": ["taf_parse_failed"],
                    "consensus_status": "confirmed",
                },
                "last_source_reliability_info": {},
                "last_temperature_contract": {
                    "temperature_phase": "before_peak",
                    "display_tmax": 18.0,
                    "closeout_mode": False,
                    "confidence_reason": "TAF still weak",
                    "conflict_flags": [],
                },
                "last_metar": {"phenomena": ["RA"]},
                "last_nowcast_info": {"status": "medium", "signal": "convective_break"},
                "day_max_time_local": None,
            },
            log_entry={
                "date": "2026-04-20",
                "real_max": 17.5,
                "predicted_max": 18.5,
                "actual_peak_local": None,
                "nowcast_status": "medium",
                "taf_tx": None,
                "confidence": 61,
                "used_taf_tx": False,
            },
            now_utc=None,
        )

        self.assertIsNone(row["taf_support_flag"])
        self.assertEqual(row["taf_support_state"], "taf_parse_failed")
        self.assertIn("не дал пригодный parse", row["taf_support_reason"])
        self.assertEqual(row["nowcast_support_state"], "verified_hit")
        self.assertTrue(row["nowcast_expected_event_at_issue"])


if __name__ == "__main__":
    unittest.main()
