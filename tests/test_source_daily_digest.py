import unittest

from evidence.project_source_daily_digest import (
    build_daily_source_report,
    build_city_watchlist_rows,
    build_source_alert_rows,
    select_operational_verification_by_city,
)


class SourceDailyDigestTests(unittest.TestCase):
    def test_select_operational_verification_prefers_live_row_over_later_backfill_same_day(self):
        selected = select_operational_verification_by_city(
            [
                {
                    "icao": "RJTT",
                    "date_local": "2026-04-22",
                    "row_id": "live:2026-04-22:RJTT",
                    "issued_at_utc": "2026-04-22T14:49:13+00:00",
                    "verification_quality_grade": "B",
                    "wu_supported_flag": True,
                },
                {
                    "icao": "RJTT",
                    "date_local": "2026-04-22",
                    "row_id": "backfill:2026-04-22:RJTT:2026-04-22T14:51:00+00:00",
                    "issued_at_utc": "2026-04-22T14:51:00+00:00",
                    "verification_quality_grade": "C",
                },
            ]
        )
        self.assertEqual(selected["RJTT"]["row_id"], "live:2026-04-22:RJTT")
        self.assertEqual(selected["RJTT"]["verification_quality_grade"], "B")

    def test_watchlist_and_alert_rows_cover_p0_cities(self):
        watchlist_rows = build_city_watchlist_rows(
            action_rows=[
                {
                    "icao": "RJTT",
                    "weak_source": "models",
                    "secondary_weak_source": "METAR",
                    "fix_first": "Downgrade spread-heavy closeout confidence.",
                }
            ],
            reliability_rows=[
                {"icao": "RJTT", "reliability_bucket": "low", "usable_verified_sample_size": 3}
            ],
            latest_verification_by_city={
                "RJTT": {"verification_quality_grade": "D", "model_spread_at_issue": 2.6, "row_id": "backfill:2026-04-20:RJTT:test"}
            },
            upgrade_rows=[
                {"icao": "RJTT", "additional_source_needed": "higher-frequency airport obs"}
            ],
            runtime_snapshot={
                "cities": {
                    "RJTT": {
                        "source_quality_grade": "C",
                        "metar_age_min": 35,
                    }
                }
            },
        )
        self.assertEqual(len(watchlist_rows), 8)
        rjtt = next(row for row in watchlist_rows if row["icao"] == "RJTT")
        self.assertEqual(rjtt["ops_tag"], "no-trade")
        self.assertEqual(rjtt["evidence_state"], "backfill_only")
        self.assertIn("не торговать", rjtt["decision_posture"])
        alerts = build_source_alert_rows(
            watchlist_rows=watchlist_rows,
            calibration_overconfident_rows=[
                {"segment_value": "RJTT", "overconfidence_rate_after": 0.5}
            ],
        )
        self.assertTrue(any(row["icao"] == "RJTT" for row in alerts))

    def test_daily_report_renders_v2_operator_brief_sections(self):
        report = build_daily_source_report(
            runtime_snapshot={},
            verification_rows=[
                {
                    "icao": "LLBG",
                    "date_local": "2026-04-24",
                    "row_id": "live:2026-04-24:LLBG",
                    "verification_quality_grade": "B",
                    "taf_support_flag": True,
                    "pws_supported_flag": False,
                },
                {
                    "icao": "LLBG",
                    "date_local": "2026-04-25",
                    "row_id": "live:2026-04-25:LLBG",
                    "verification_quality_grade": "C",
                    "taf_support_flag": False,
                    "pws_supported_flag": True,
                },
            ],
            completeness_rows=[
                {"field_name": "taf_support_flag"},
                {"field_name": "wu_supported_flag"},
                {"field_name": "pws_supported_flag"},
            ],
            calibration={},
            watchlist_rows=[
                {
                    "icao": "LLBG",
                    "ops_tag": "low-trust",
                    "source_cause": "pws_metar_divergence, consensus_local_hotspot",
                    "evidence_state": "live_row_no_positive_support_yet",
                    "recommended_immediate_fix": "Prioritize Tel Aviv PWS verification and nearby-consensus audit before using local heat support as evidence.",
                    "decision_posture": "использовать только осторожный brief, без агрессивного доверия к confidence",
                    "current_weak_sources": "PWS/nearby / TAF",
                    "current_spread_risk": "medium",
                    "latest_verification_quality": "C",
                    "stale_risk": "medium",
                    "pilot_status": "SPECI/AUTO pilot relevant",
                    "usable_verified_sample": 10,
                    "tomorrow_action": "Prioritize Tel Aviv PWS verification and nearby-consensus audit before using local heat support as evidence.",
                },
                {
                    "icao": "LTAC",
                    "ops_tag": "improving",
                    "source_cause": "nowcast_conflict",
                    "evidence_state": "live_support_seen",
                    "recommended_immediate_fix": "Add Ankara-specific nowcast verification and keep history-weighted mode from outrunning weak live-source confirmation.",
                    "decision_posture": "не включать uplift широко; ждать повторного support на новом closeout",
                    "current_weak_sources": "nowcast / WU",
                    "current_spread_risk": "low",
                    "latest_verification_quality": "C",
                    "stale_risk": "medium",
                    "pilot_status": "pilot candidate exists",
                    "usable_verified_sample": 12,
                    "tomorrow_action": "Add Ankara-specific nowcast verification and keep history-weighted mode from outrunning weak live-source confirmation.",
                },
                {
                    "icao": "UUWW",
                    "ops_tag": "no-trade",
                    "source_cause": "nowcast_conflict",
                    "evidence_state": "live_row_no_positive_support_yet",
                    "recommended_immediate_fix": "Verify nowcast alerts against realized weather and downgrade unsupported high-alert loops in Moscow.",
                    "decision_posture": "не торговать по source-driven edge до свежего подтверждения",
                    "current_weak_sources": "nowcast / METAR",
                    "current_spread_risk": "low",
                    "latest_verification_quality": "D",
                    "stale_risk": "high",
                    "pilot_status": "SPECI/AUTO pilot relevant",
                    "usable_verified_sample": 2,
                    "tomorrow_action": "Verify nowcast alerts against realized weather and downgrade unsupported high-alert loops in Moscow.",
                },
            ],
            action_rows=[],
            source_candidates=[],
        )
        self.assertIn("🎯 ФОКУС:", report)
        self.assertIn("LOW-TRUST / ACTION TODAY:", report)
        self.assertIn("WATCH:", report)
        self.assertIn("IMPROVING:", report)
        self.assertIn("→ exit condition:", report)
        self.assertIn("→ upgrade condition:", report)
        self.assertIn("GUARDS (не трогать):", report)


if __name__ == "__main__":
    unittest.main()
