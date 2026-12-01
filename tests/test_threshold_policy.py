import tempfile
import unittest
from pathlib import Path

from analysis.project_threshold_policy import (
    build_threshold_positioning_outputs,
    confidence_band,
    determine_decision,
    freshness_band,
    late_day_bias_band,
    market_window_band,
    spread_band,
    temporal_trading_window_open,
)


class ThresholdPolicyTests(unittest.TestCase):
    def test_band_helpers_follow_expected_boundaries(self):
        self.assertEqual(confidence_band(82.0), "strong")
        self.assertEqual(confidence_band(70.0), "workable")
        self.assertEqual(confidence_band(60.0), "weak")
        self.assertEqual(spread_band(1.4), "low")
        self.assertEqual(spread_band(2.0), "medium")
        self.assertEqual(spread_band(2.6), "high")
        self.assertEqual(freshness_band(8.0), "fresh")
        self.assertEqual(freshness_band(16.0), "aging")
        self.assertEqual(freshness_band(25.0), "stale")

    def test_late_day_bias_marks_closeout_as_closed(self):
        self.assertEqual(
            late_day_bias_band(
                {
                    "state": "PEAK_LOCKED",
                    "closeout_mode": True,
                    "temperature_phase": "past_peak",
                }
            ),
            "closed",
        )
        self.assertEqual(
            late_day_bias_band(
                {
                    "state": "MORNING_BUILD",
                    "closeout_mode": False,
                    "temperature_phase": "morning_build",
                    "hours_to_peak": 3.5,
                }
            ),
            "open",
        )
        self.assertEqual(
            late_day_bias_band(
                {
                    "state": "STALLING",
                    "closeout_mode": False,
                    "temperature_phase": "morning_build",
                    "hours_to_peak": 5.3,
                }
            ),
            "open",
        )

    def test_market_window_band_closes_tight_market_faster_case(self):
        self.assertEqual(
            market_window_band(
                signal_led_days=1,
                market_led_days=3,
                five_minute_windows=12,
                edge_profile="market_faster",
            ),
            "closed",
        )
        self.assertEqual(
            market_window_band(
                signal_led_days=3,
                market_led_days=1,
                five_minute_windows=4,
                edge_profile="signal_led_candidate",
            ),
            "open",
        )

    def test_temporal_window_keeps_morning_stalling_open(self):
        self.assertTrue(
            temporal_trading_window_open(
                {
                    "state": "STALLING",
                    "closeout_mode": False,
                    "temperature_phase": "morning_build",
                    "time_of_day_phase": "morning",
                }
            )
        )

    def test_determine_decision_allows_buy_only_for_strong_clean_case(self):
        decision, mode, execution_mode, reasons = determine_decision(
            confidence=84.0,
            model_spread=1.1,
            metar_age_min=6.0,
            timing_status="stable",
            peak_timing_error_h=2.0,
            late_day_bias="open",
            ops_tag="improving",
            evidence_state="live_support_seen",
            latest_grade="B",
            edge_profile="signal_led_candidate",
            signal_led_days=3,
            market_led_days=1,
            five_minute_windows=4,
        )
        self.assertEqual(decision, "BUY")
        self.assertEqual(mode, "guarded")
        self.assertEqual(execution_mode, "manual_only")
        self.assertGreaterEqual(len(reasons), 7)

    def test_determine_decision_rejects_hard_lockout(self):
        decision, mode, execution_mode, reasons = determine_decision(
            confidence=62.0,
            model_spread=2.8,
            metar_age_min=26.0,
            timing_status="severe_drift",
            peak_timing_error_h=7.2,
            late_day_bias="closed",
            ops_tag="no-trade",
            evidence_state="backfill_only",
            latest_grade="D",
            edge_profile="market_faster",
            signal_led_days=1,
            market_led_days=3,
            five_minute_windows=13,
        )
        self.assertEqual(decision, "NO TRADE")
        self.assertEqual(mode, "strict")
        self.assertEqual(execution_mode, "reject")
        self.assertTrue(any("backfill_only" in reason for reason in reasons))

    def test_build_outputs_writes_expected_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            analysis_dir.mkdir(parents=True)
            (repo_root / "day_state.json").write_text(
                """
                {
                  "TEST": {
                    "last_day_state_info": {
                      "state": "MORNING_BUILD",
                      "closeout_mode": false,
                      "temperature_phase": "morning_build",
                      "hours_to_peak": 4,
                      "confidence": 0.84
                    },
                    "last_source_qc_info": {
                      "model_spread": 1.1,
                      "metar_age_min": 6
                    }
                  }
                }
                """,
                encoding="utf-8",
            )
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "blocked,stage_verdict,False,shadow,blocked,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,ops_tag,evidence_state,latest_verification_quality,timing_status,latest_peak_timing_error,edge_profile\n"
                "TEST,Test City,improving,live_support_seen,B,stable,2.0,signal_led_candidate\n",
                encoding="utf-8",
            )
            (analysis_dir / "market_edge_city_regime_matrix.csv").write_text(
                "icao,signal_led_days,market_led_days,five_minute_reprice_windows\n"
                "TEST,3,1,4\n",
                encoding="utf-8",
            )
            result = build_threshold_positioning_outputs(repo_root)
            self.assertEqual(result["activation_state"], "preview_only")
            self.assertTrue(Path(result["policy_path"]).exists())
            self.assertTrue(Path(result["threshold_matrix_path"]).exists())
            self.assertTrue(Path(result["current_positioning_path"]).exists())
            self.assertTrue(Path(result["conservative_mode_path"]).exists())


if __name__ == "__main__":
    unittest.main()
