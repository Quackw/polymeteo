import tempfile
import unittest
from pathlib import Path

from gates.project_shadow_action_guardrails import (
    build_guardrail_outputs,
    evaluate_city_guardrails,
    market_sanity_gate,
)


class ShadowActionGuardrailsTests(unittest.TestCase):
    def test_market_sanity_caps_to_preview_without_live_market_feed(self):
        mode, reason = market_sanity_gate(
            source_statuses={"odds": {"status": "failed", "health_state": "down"}},
            market_window_band="open",
            latest_market_verdict="signal-led move",
            five_minute_windows=4,
        )
        self.assertEqual(mode, "preview")
        self.assertIn("preview", reason)

    def test_evaluate_city_guardrails_respects_promotion_ceiling(self):
        row = evaluate_city_guardrails(
            positioning_row={
                "icao": "EGLC",
                "city": "London",
                "nightly_zone": "green",
                "decision": "BUY",
                "confidence": "84",
                "freshness_band": "fresh",
                "edge_profile": "signal_led_candidate",
                "signal_led_days": "3",
                "market_led_days": "1",
                "five_minute_reprice_windows": "4",
                "late_day_bias": "open",
                "day_state": "MORNING_BUILD",
                "live_window_status": "open_now",
                "timing_status": "stable",
                "peak_timing_error_h": "2.0",
                "ops_tag": "improving",
                "evidence_state": "live_support_seen",
                "latest_verification_quality": "B",
                "market_window_band": "open",
            },
            city_row={
                "icao": "EGLC",
                "city": "London",
                "zone": "green",
                "actionability": "manual_candidate",
                "latest_market_verdict": "signal-led move",
                "ops_tag": "improving",
                "evidence_state": "live_support_seen",
                "latest_verification_quality": "B",
                "timing_status": "stable",
            },
            weak_sample=False,
            readiness_rows=[
                {"rollout_stage": "preview", "metric_name": "stage_verdict", "current_value": "ready"},
                {"rollout_stage": "guarded_live", "metric_name": "stage_verdict", "current_value": "blocked"},
                {"rollout_stage": "broader_live", "metric_name": "stage_verdict", "current_value": "blocked"},
            ],
            source_statuses={
                "metar_pipeline": {"status": "fresh", "health_state": "healthy", "current_mode": "noaa_primary"},
                "odds": {"status": "failed", "health_state": "down"},
            },
            runtime_issues={"listener_stale": False, "stale_sources": [], "stale_cities": []},
        )
        self.assertEqual(row["requested_mode"], "canary")
        self.assertEqual(row["allowed_mode"], "preview")
        self.assertTrue(row["blocked"])
        self.assertIn("promotion_ceiling", row["blocking_gates"])

    def test_stale_cascade_beats_signal_enthusiasm(self):
        row = evaluate_city_guardrails(
            positioning_row={
                "icao": "EPWA",
                "city": "Warsaw",
                "nightly_zone": "amber",
                "decision": "WAIT",
                "confidence": "82",
                "freshness_band": "fresh",
                "edge_profile": "signal_led_candidate",
                "signal_led_days": "4",
                "market_led_days": "1",
                "five_minute_reprice_windows": "5",
                "late_day_bias": "open",
                "day_state": "MIDDAY_BUILD",
                "live_window_status": "open_now",
                "timing_status": "stable",
                "peak_timing_error_h": "2.0",
                "ops_tag": "watch",
                "evidence_state": "verified",
                "latest_verification_quality": "B",
                "market_window_band": "open",
            },
            city_row={
                "icao": "EPWA",
                "city": "Warsaw",
                "zone": "amber",
                "actionability": "watch_only",
                "latest_market_verdict": "signal-led move",
                "ops_tag": "watch",
                "evidence_state": "verified",
                "latest_verification_quality": "B",
                "timing_status": "stable",
            },
            weak_sample=False,
            readiness_rows=[
                {"rollout_stage": "preview", "metric_name": "stage_verdict", "current_value": "ready"},
                {"rollout_stage": "guarded_live", "metric_name": "stage_verdict", "current_value": "ready"},
                {"rollout_stage": "broader_live", "metric_name": "stage_verdict", "current_value": "blocked"},
            ],
            source_statuses={
                "metar_pipeline": {"status": "fresh", "health_state": "healthy", "current_mode": "noaa_primary"},
                "odds": {"status": "fresh", "health_state": "healthy"},
            },
            runtime_issues={"listener_stale": False, "stale_sources": ["metar_noaa"], "stale_cities": []},
        )
        self.assertEqual(row["allowed_mode"], "shadow")
        self.assertIn("stale_cascade_gate", row["blocking_gates"])

    def test_build_guardrail_outputs_writes_deliverables(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)

            (analysis_dir / "current_positioning_matrix.csv").write_text(
                "icao,city,nightly_zone,decision,confidence,freshness_band,edge_profile,signal_led_days,market_led_days,five_minute_reprice_windows,late_day_bias,day_state,live_window_status,timing_status,peak_timing_error_h,ops_tag,evidence_state,latest_verification_quality,market_window_band\n"
                "EGLC,London,green,BUY,84,fresh,signal_led_candidate,3,1,4,open,MORNING_BUILD,open_now,stable,2.0,improving,live_support_seen,B,open\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,zone,actionability,latest_market_verdict,ops_tag,evidence_state,latest_verification_quality,timing_status\n"
                "EGLC,London,green,manual_candidate,signal-led move,improving,live_support_seen,B,stable\n",
                encoding="utf-8",
            )
            (analysis_dir / "source_city_reliability.csv").write_text(
                "icao,weak_sample_flag\nEGLC,False\n",
                encoding="utf-8",
            )
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n"
                "blocked,stage_verdict,False,shadow,blocked,all criteria must pass\n"
                "blocked,stage_verdict,False,guarded_live,blocked,all criteria must pass\n"
                "blocked,stage_verdict,False,broader_live,blocked,all criteria must pass\n",
                encoding="utf-8",
            )
            (runtime_dir / "polymeteo_minute_state.json").write_text(
                """
                {
                  "sources": {
                    "metar_pipeline": {"status": "fresh", "health_state": "healthy", "current_mode": "noaa_primary"},
                    "odds": {"status": "failed", "health_state": "down"}
                  },
                  "issues": {
                    "listener_stale": false,
                    "stale_sources": [],
                    "stale_cities": []
                  }
                }
                """,
                encoding="utf-8",
            )

            result = build_guardrail_outputs(repo_root)
            self.assertEqual(result["promotion_ceiling_mode"], "preview")
            self.assertTrue(Path(result["guardrails_path"]).exists())
            self.assertTrue(Path(result["decision_gate_path"]).exists())
            self.assertTrue(Path(result["promotion_criteria_path"]).exists())
            self.assertTrue(Path(result["shadow_mode_policy_path"]).exists())
            self.assertTrue(Path(result["canary_entry_conditions_path"]).exists())
            self.assertTrue(Path(result["blocked_action_log_path"]).exists())
            self.assertEqual(len(result["blocked_rows"]), 1)


if __name__ == "__main__":
    unittest.main()
