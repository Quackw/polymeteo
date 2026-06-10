import tempfile
import unittest
from pathlib import Path

from evidence import operational_maturity_activation
from evidence import operational_maturity_markdown, operational_maturity_scenarios
import evidence.project_operational_maturity as operational_maturity
from evidence.project_operational_maturity import (
    build_confidence_activation_readiness,
    build_nightly_artifact_integrity_rows,
    build_p0_decision_rows,
    build_stage_progress_rows,
    build_trade_eligibility_rules,
    build_verification_scenario_rows,
)


class OperationalMaturityTests(unittest.TestCase):
    def test_activation_readiness_is_reexported_from_canonical_module(self):
        self.assertIs(
            operational_maturity.build_confidence_activation_readiness,
            operational_maturity_activation.build_confidence_activation_readiness,
        )
        self.assertIs(operational_maturity._live_rows, operational_maturity_activation._live_rows)
        self.assertIs(operational_maturity._usable_live_rows, operational_maturity_activation._usable_live_rows)
        self.assertIs(operational_maturity._positive_support_rows, operational_maturity_activation._positive_support_rows)

    def test_reporting_helpers_are_reexported_from_canonical_modules(self):
        self.assertIs(operational_maturity.render_table, operational_maturity_markdown.render_table)
        self.assertIs(operational_maturity._pct, operational_maturity_markdown._pct)
        self.assertIs(operational_maturity._metric, operational_maturity_markdown._metric)
        self.assertIs(
            operational_maturity.build_verification_scenario_rows,
            operational_maturity_scenarios.build_verification_scenario_rows,
        )
        self.assertIs(
            operational_maturity.render_verification_scenario_library,
            operational_maturity_scenarios.render_verification_scenario_library,
        )
        self.assertIs(operational_maturity.build_source_stress_rows, operational_maturity_scenarios.build_source_stress_rows)
        self.assertIs(operational_maturity.render_source_stress_report, operational_maturity_scenarios.render_source_stress_report)

    def test_activation_readiness_stays_preview_without_live_rows(self):
        readiness = build_confidence_activation_readiness(
            verification_rows=[
                {
                    "row_id": "backfill:2026-04-20:RJTT:test",
                    "icao": "RJTT",
                    "issued_phase": "past_peak",
                    "verification_quality_grade": "C",
                }
            ],
            calibration_result={"overall": {"overconfidence_rate_after": 0.0, "underconfidence_rate_after": 0.2}},
            city_reliability_rows=[{"icao": "RJTT", "reliability_bucket": "low"}],
        )
        self.assertEqual(readiness["overall_verdict"], "preview_only")
        stage_row = next(
            row
            for row in readiness["readiness_rows"]
            if row["rollout_stage"] == "shadow" and row["metric_name"] == "stage_verdict"
        )
        self.assertEqual(stage_row["status"], "blocked")

    def test_scenario_rows_surface_no_trade_and_pilot_pending_cases(self):
        rows = build_verification_scenario_rows(
            verification_rows=[
                {
                    "row_id": "backfill:2026-04-20:RJTT:test",
                    "icao": "RJTT",
                    "metar_age_at_issue": 45,
                    "taf_present_at_issue": True,
                    "taf_support_flag": None,
                    "model_spread_at_issue": 2.8,
                    "source_conflict_flags_at_issue": ["forecast_above_daymax_after_peak"],
                    "false_upside_after_closeout_flag": True,
                    "past_peak_at_issue": True,
                }
            ],
            watchlist_rows=[
                {
                    "icao": "RJTT",
                    "ops_tag": "no-trade",
                    "current_weak_sources": "models / nearby",
                    "stale_risk": "high",
                    "current_spread_risk": "high",
                    "evidence_state": "backfill_only",
                }
            ],
            speci_auto_rows=[
                {
                    "icao": "RJTT",
                    "recommendation": "pilot",
                    "after_verified_uplift_state": "pending_live_verified_rows",
                    "uplift_verdict": "source-fit is real, but verified uplift is not proven yet",
                }
            ],
        )
        names = {row["scenario_name"]: row for row in rows}
        self.assertEqual(names["stale observation day"]["current_signal"], "active")
        self.assertEqual(names["no-trade regime"]["current_signal"], "active")
        self.assertEqual(names["pilot source available but not verified"]["current_signal"], "active")

    def test_trade_rules_and_stage_progress_remain_guarded(self):
        readiness = {
            "overall_verdict": "preview_only",
            "city_rows": [{"icao": "RJTT", "live_sample": 0, "positive_support_live_rows": 0}],
        }
        trade_rules = build_trade_eligibility_rules(
            watchlist_rows=[{"icao": "RJTT", "ops_tag": "no-trade", "evidence_state": "backfill_only"}],
            readiness=readiness,
        )
        reject_rules = [row for row in trade_rules if row["trade_eligibility"] == "reject"]
        self.assertTrue(reject_rules)

        stage_rows = build_stage_progress_rows(
            readiness=readiness,
            verification_rows=[{"row_id": "backfill:2026-04-20:RJTT:test", "verification_quality_grade": "C"}],
        )
        current = next(row for row in stage_rows if row["status"] == "current")
        self.assertEqual(current["stage_id"], "stage_1_backfill_heavy")

    def test_p0_decision_rows_include_live_readiness_and_next_fix(self):
        rows = build_p0_decision_rows(
            watchlist_rows=[
                {
                    "icao": "RJTT",
                    "ops_tag": "low-trust",
                    "current_weak_sources": "models / nearby",
                    "evidence_state": "live_row_no_positive_support_yet",
                    "tomorrow_action": "Downgrade spread-heavy closeout confidence.",
                    "decision_posture": "use only cautious brief",
                    "latest_verification_quality": "C",
                    "runtime_source_quality_grade": "C",
                    "usable_verified_sample": 2,
                    "source_cause": "high_spread",
                }
            ],
            city_reliability_rows=[{"icao": "RJTT", "reliability_bucket": "low"}],
            speci_auto_rows=[{"icao": "RJTT", "recommendation": "pilot"}],
            readiness={"city_rows": [{"icao": "RJTT", "live_sample": 1, "positive_support_live_rows": 0, "sample_caution": "weak"}]},
        )
        rjtt = next(row for row in rows if row["icao"] == "RJTT")
        self.assertEqual(rjtt["live_evidence_readiness"], "weak")
        self.assertEqual(rjtt["likely_next_fixes"], "Downgrade spread-heavy closeout confidence.")

    def test_artifact_integrity_rows_flag_missing_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            ok_path = tmp_path / "ok.md"
            ok_path.write_text("ok", encoding="utf-8")
            rows = build_nightly_artifact_integrity_rows(
                {
                    "ok_artifact": ok_path,
                    "missing_artifact": tmp_path / "missing.md",
                }
            )
        by_name = {row["artifact_name"]: row for row in rows}
        self.assertEqual(by_name["ok_artifact"]["status"], "ok")
        self.assertEqual(by_name["missing_artifact"]["status"], "missing")


if __name__ == "__main__":
    unittest.main()
