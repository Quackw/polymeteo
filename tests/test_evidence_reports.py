import unittest

from evidence.project_evidence_reports import (
    build_closeout_audit_summary_rows,
    build_local_source_conflict_rows,
    build_p0_nowcast_focus_rows,
    build_peak_timing_focus_rows,
    render_closeout_audit_report,
)


class EvidenceReportsTests(unittest.TestCase):
    def test_build_closeout_audit_summary_rows_focuses_on_rjtt_and_zspd(self):
        rows = [
            {
                "timestamp_utc": "2026-04-21T00:01:00+00:00",
                "icao": "RJTT",
                "date_local": "2026-04-21",
                "audit_status": "skip_missing_payload",
                "reason": "midnight_resetter",
                "skip_reason": "no_closeout_payload",
                "taf_state": "taf_missing",
                "nowcast_state": "high",
                "temperature_phase": "closing_day",
                "verification_quality_grade": None,
            },
            {
                "timestamp_utc": "2026-04-21T00:02:00+00:00",
                "icao": "ZSPD",
                "date_local": "2026-04-21",
                "audit_status": "finalized",
                "reason": "ensure_station_day_state_current",
                "verification_row_id": "live:2026-04-21:ZSPD",
                "verification_quality_grade": "B",
                "taf_state": "taf_ready",
                "nowcast_state": "medium",
                "temperature_phase": "closing_day",
            },
        ]
        summary = build_closeout_audit_summary_rows(rows)
        self.assertEqual(len(summary), 2)
        zspd = next(row for row in summary if row["icao"] == "ZSPD")
        self.assertEqual(zspd["latest_status"], "finalized")
        report = render_closeout_audit_report(rows)
        self.assertIn("ZSPD", report)

    def test_build_p0_nowcast_focus_rows_summarizes_hits_and_false_alarms(self):
        rows = [
            {
                "icao": "ZSPD",
                "row_id": "live:1",
                "verification_quality_grade": "B",
                "nowcast_hit_flag": True,
                "nowcast_false_alarm_flag": False,
                "nowcast_support_state": "verified_hit",
                "nowcast_support_reason": "Nowcast заранее увидел реализовавшийся погодный риск.",
                "nowcast_signal_at_issue": "convective_break",
                "nowcast_status_at_issue": "high",
            },
            {
                "icao": "ZSPD",
                "row_id": "live:2",
                "verification_quality_grade": "B",
                "nowcast_hit_flag": False,
                "nowcast_false_alarm_flag": True,
                "nowcast_support_state": "false_alarm",
                "nowcast_support_reason": "Nowcast поднял риск, но событие не реализовалось.",
                "nowcast_signal_at_issue": "marine_turn",
                "nowcast_status_at_issue": "medium",
            },
        ]
        summary = build_p0_nowcast_focus_rows(rows)
        zspd = next(row for row in summary if row["icao"] == "ZSPD")
        self.assertEqual(zspd["live_rows"], 2)
        self.assertAlmostEqual(zspd["false_alarm_rate"], 0.5)

    def test_build_local_source_conflict_rows_flags_llbg_noise_risk(self):
        rows = [
            {
                "icao": "LLBG",
                "verification_quality_grade": "B",
                "pws_supported_flag": False,
                "nearby_supported_flag": False,
                "source_conflict_flags_at_issue": ["pws_metar_divergence", "consensus_mixed"],
                "source_qc_snapshot": {
                    "consensus_status": "mixed",
                    "pws_metar_delta": 2.4,
                    "wu_metar_delta": 0.4,
                },
            },
            {
                "icao": "LLBG",
                "verification_quality_grade": "B",
                "pws_supported_flag": False,
                "nearby_supported_flag": True,
                "source_conflict_flags_at_issue": ["pws_metar_divergence"],
                "source_qc_snapshot": {
                    "consensus_status": "soft_confirmed",
                    "pws_metar_delta": 2.0,
                    "wu_metar_delta": 0.3,
                },
            },
        ]
        summary = build_local_source_conflict_rows(rows)
        llbg = next(row for row in summary if row["icao"] == "LLBG")
        self.assertEqual(llbg["verdict"], "noise_risk")
        self.assertIn("PWS", llbg["recommended_action"])

    def test_build_peak_timing_focus_rows_surfaces_missing_live_peak_time(self):
        rows = [
            {
                "icao": "RJTT",
                "row_id": "backfill:1",
                "verification_quality_grade": "C",
                "peak_timing_error": None,
                "actual_peak_local": None,
                "issued_peak_local": "14:00",
                "issued_phase": "closing_day",
            },
            {
                "icao": "EFHK",
                "row_id": "live:1",
                "verification_quality_grade": "B",
                "peak_timing_error": 0.5,
                "actual_peak_local": "13:20",
                "issued_peak_local": "13:00",
                "issued_phase": "near_peak",
            },
        ]
        summary = build_peak_timing_focus_rows(rows, focus_cities=["RJTT", "EFHK"])
        rjtt = next(row for row in summary if row["icao"] == "RJTT")
        efhk = next(row for row in summary if row["icao"] == "EFHK")
        self.assertEqual(rjtt["recommended_action"], "ждать первый live closeout и писать actual peak time")
        self.assertEqual(efhk["live_peak_timing_mae"], 0.5)


if __name__ == "__main__":
    unittest.main()
