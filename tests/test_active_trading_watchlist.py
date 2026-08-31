import csv
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from analysis.project_active_trading_watchlist import (
    ACTIVE_TRADING_ICAOS,
    apply_policy_gate,
    build_active_trading_rows,
    classify_active_trading_next_action,
    classify_core_trading_status,
    render_active_trading_action_plan,
    render_active_trading_alert_timing,
    render_active_trading_status,
    render_active_trading_support_noise,
    render_active_trading_watchlist,
    write_active_trading_action_plan_csv,
    summarize_active_trading_timing,
    write_active_trading_truth_alignment_csv,
)


class ActiveTradingWatchlistTests(unittest.TestCase):
    def test_status_assignment_covers_ready_watch_gate_shadow(self):
        ready = classify_core_trading_status(
            resolution_mode="weathergov_timeseries",
            truth_status="market_confirmed",
            settlement_state="verified_direct",
            divergence_status="aligned",
            alert_timing_severity="low",
            support_noise_severity="low",
        )
        watch = classify_core_trading_status(
            resolution_mode="wu_daily_history_finalized",
            truth_status="pending_confirmation",
            settlement_state="verified_open_day",
            divergence_status="aligned",
            alert_timing_severity="medium",
            support_noise_severity="medium",
        )
        gate = classify_core_trading_status(
            resolution_mode="wu_daily_history_finalized",
            truth_status="blocked_by_source_mismatch",
            settlement_state="mismatch_detected",
            divergence_status="proxy_above_settlement",
            alert_timing_severity="low",
            support_noise_severity="low",
        )
        shadow = apply_policy_gate(
            core_status="ready",
            core_reason="truth path clean",
            preview_allowed_mode="shadow",
            preview_blocking_gates=["shadow_only_policy"],
        )

        self.assertEqual(ready[0], "ready")
        self.assertEqual(watch[0], "watch")
        self.assertEqual(gate[0], "gate")
        self.assertEqual(shadow[0], "shadow_only")

    def test_next_action_separates_unblock_timing_and_gate(self):
        review = classify_active_trading_next_action(
            core_trading_status="ready",
            policy_gate_status="shadow_only_policy",
            settlement_state="verified_direct",
            truth_status="market_confirmed",
            divergence_status="aligned",
            alert_timing_severity="low",
            alert_timing_verdict="confirm_on_time",
            support_noise_severity="medium",
            preview_blocking_gates=["shadow_only_policy"],
        )
        timing = classify_active_trading_next_action(
            core_trading_status="watch",
            policy_gate_status="live_allowed",
            settlement_state="verified_direct",
            truth_status="market_confirmed",
            divergence_status="aligned",
            alert_timing_severity="high",
            alert_timing_verdict="no_prealert_gap",
            support_noise_severity="low",
            preview_blocking_gates=[],
        )
        gated = classify_active_trading_next_action(
            core_trading_status="gate",
            policy_gate_status="live_allowed",
            settlement_state="needs_verification",
            truth_status="display_only",
            divergence_status="aligned",
            alert_timing_severity="medium",
            alert_timing_verdict="confirmed_alert_missing",
            support_noise_severity="medium",
            preview_blocking_gates=[],
        )

        self.assertEqual(review["operator_next_action"], "policy_unblock_review")
        self.assertTrue(review["unblock_candidate"])
        self.assertEqual(review["support_noise_action"], "watch_support_only")
        self.assertIn("preview_policy_gate", review["unblock_blockers"])
        self.assertEqual(timing["operator_next_action"], "fix_alert_timing")
        self.assertTrue(timing["timing_fix_needed"])
        self.assertEqual(gated["operator_next_action"], "keep_gated")
        self.assertIn("settlement_needs_verification", gated["unblock_blockers"])

    def test_timing_summary_keeps_open_day_pending_distinct_from_confirmed(self):
        states = [
            {
                "timestamp": datetime(2026, 4, 24, 7, 0, tzinfo=timezone.utc),
                "truth_status": "",
                "decision_ladder": "",
                "alert_status": "",
                "pre_alert_state": "none",
            },
            {
                "timestamp": datetime(2026, 4, 24, 7, 15, tzinfo=timezone.utc),
                "truth_status": "pending_confirmation",
                "decision_ladder": "confirmed",
                "alert_status": "pending_settlement_confirmation",
                "pre_alert_state": "none",
            },
        ]
        summary = summarize_active_trading_timing(
            states=states,
            analysis=None,
            settlement_state="verified_open_day",
            truth_status="pending_confirmation",
            hot_tier="warm",
        )
        self.assertEqual(summary["confirmed_alert_utc"], "")
        self.assertEqual(summary["alert_timing_severity"], "medium")
        self.assertEqual(summary["alert_timing_recommendation"], "gate")
        self.assertEqual(summary["alert_timing_verdict"], "pending_open_day_without_prealert")

    def test_build_rows_and_artifacts_cover_all_active_cities(self):
        payload = {
            "cities": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv 🇮🇱",
                    "name": "Tel Aviv 🇮🇱",
                    "current_temp": 25.0,
                    "day_max": 26.0,
                    "predicted_max": 26.3,
                    "market_reference_max_c": 26.0,
                    "wu_history_summary_max_c": 26.0,
                    "resolution_mode": "weathergov_timeseries",
                    "temperature_truth_contract_status": "market_confirmed",
                    "temperature_alert_status": "market_confirmed_max",
                    "temperature_source_divergence_status": "aligned",
                    "temperature_phase": "near_peak",
                    "temperature_decision_ladder": "market_confirmed",
                    "confidence": 82,
                    "hot_market_tier": "warm",
                    "hot_market_threshold_pressure_band": "medium",
                    "preview_status": "ready",
                    "preview_allowed_mode": "live",
                    "preview_blocking_gates": [],
                    "preview_reason": "",
                    "odds_status": "live_quotes",
                    "model_maxes": {"gfs_seamless": 26.1, "ecmwf_ifs025": 26.2},
                    "model_max_avg": 26.2,
                    "model_range_low_c": 26.1,
                    "model_range_high_c": 26.2,
                    "next_level_target_c": 27.0,
                },
                {
                    "icao": "LTAC",
                    "city": "Ankara 🇹🇷",
                    "name": "Ankara 🇹🇷",
                    "current_temp": 12.0,
                    "day_max": 12.0,
                    "predicted_max": 12.6,
                    "market_reference_max_c": 12.0,
                    "wu_history_summary_max_c": 12.0,
                    "resolution_mode": "wu_daily_history_finalized",
                    "temperature_truth_contract_status": "pending_confirmation",
                    "temperature_alert_status": "pending_settlement_confirmation",
                    "temperature_source_divergence_status": "aligned",
                    "temperature_phase": "before_peak",
                    "temperature_decision_ladder": "confirmed",
                    "confidence": 68,
                    "hot_market_tier": "warm",
                    "hot_market_threshold_pressure_band": "medium",
                    "preview_status": "blocked",
                    "preview_allowed_mode": "shadow",
                    "preview_blocking_gates": ["shadow_only_policy"],
                    "preview_reason": "shadow_only_policy",
                    "odds_status": "cached_context_only",
                    "model_maxes": {"gfs_seamless": 12.4, "ecmwf_ifs025": 12.6},
                    "model_max_avg": 12.5,
                    "model_range_low_c": 12.4,
                    "model_range_high_c": 12.6,
                    "next_level_target_c": 13.0,
                    "wu_history_confirm_status": "current_day_summary_open",
                    "wu_history_finalized": False,
                },
                {
                    "icao": "UUWW",
                    "city": "Moscow 🇷🇺",
                    "name": "Moscow 🇷🇺",
                    "current_temp": 7.0,
                    "day_max": 7.0,
                    "predicted_max": 7.2,
                    "market_reference_max_c": 7.0,
                    "wu_history_summary_max_c": 7.0,
                    "resolution_mode": "weathergov_timeseries",
                    "temperature_truth_contract_status": "market_confirmed",
                    "temperature_alert_status": "market_confirmed_max",
                    "temperature_source_divergence_status": "aligned",
                    "temperature_phase": "past_peak",
                    "temperature_decision_ladder": "market_confirmed",
                    "confidence": 76,
                    "hot_market_tier": "normal",
                    "hot_market_threshold_pressure_band": "low",
                    "preview_status": "ready",
                    "preview_allowed_mode": "live",
                    "preview_blocking_gates": [],
                    "preview_reason": "",
                    "odds_status": "live_quotes",
                    "model_maxes": {"gfs_seamless": 7.1, "ecmwf_ifs025": 7.2},
                    "model_max_avg": 7.2,
                    "model_range_low_c": 7.1,
                    "model_range_high_c": 7.2,
                    "next_level_target_c": 8.0,
                },
                {
                    "icao": "LTFM",
                    "city": "Istanbul 🇹🇷",
                    "name": "Istanbul 🇹🇷",
                    "current_temp": 18.0,
                    "day_max": 18.0,
                    "predicted_max": 18.8,
                    "market_reference_max_c": 18.0,
                    "wu_history_summary_max_c": 18.0,
                    "resolution_mode": "weathergov_timeseries",
                    "temperature_truth_contract_status": "market_confirmed",
                    "temperature_alert_status": "market_confirmed_max",
                    "temperature_source_divergence_status": "aligned",
                    "temperature_phase": "before_peak",
                    "temperature_decision_ladder": "market_confirmed",
                    "confidence": 74,
                    "hot_market_tier": "hot",
                    "hot_market_threshold_pressure_band": "high",
                    "preview_status": "ready",
                    "preview_allowed_mode": "live",
                    "preview_blocking_gates": [],
                    "preview_reason": "",
                    "odds_status": "live_quotes",
                    "model_maxes": {"gfs_seamless": 18.6, "ecmwf_ifs025": 18.8},
                    "model_max_avg": 18.7,
                    "model_range_low_c": 18.6,
                    "model_range_high_c": 18.8,
                    "next_level_target_c": 19.0,
                },
            ]
        }
        verification_rows = [
            {"icao": icao, "date_local": "2026-04-24", "row_id": f"live:2026-04-24:{icao}", "issued_at_utc": "2026-04-24T07:00:00Z", "source_qc_snapshot": {}, "source_conflict_flags_at_issue": [], "verification_quality_grade": "B"}
            for icao in ACTIVE_TRADING_ICAOS
        ]
        support_maturity_rows = [
            {"scope": "city_evidence", "name": "LLBG", "maturity_label": "primary-ready"},
            {"scope": "city_evidence", "name": "LTAC", "maturity_label": "needs verification"},
            {"scope": "city_evidence", "name": "UUWW", "maturity_label": "primary-ready"},
            {"scope": "city_evidence", "name": "LTFM", "maturity_label": "support-only"},
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            rows = build_active_trading_rows(
                repo_root=Path(tmpdir),
                trade_feed_payload=payload,
                verification_rows=verification_rows,
                support_maturity_rows=support_maturity_rows,
            )
            path = Path(tmpdir) / "active_trading_truth_alignment.csv"
            write_active_trading_truth_alignment_csv(path, rows)
            action_path = Path(tmpdir) / "active_trading_action_plan.csv"
            write_active_trading_action_plan_csv(action_path, rows)
            with path.open("r", encoding="utf-8", newline="") as fh:
                parsed = list(csv.DictReader(fh))
            with action_path.open("r", encoding="utf-8", newline="") as fh:
                action_rows = list(csv.DictReader(fh))

        self.assertEqual({row["icao"] for row in parsed}, set(ACTIVE_TRADING_ICAOS))
        llbg = next(row for row in parsed if row["icao"] == "LLBG")
        ltac = next(row for row in parsed if row["icao"] == "LTAC")
        self.assertEqual(llbg["current_truth_status"], "market_confirmed")
        self.assertEqual(ltac["settlement_verification_state"], "verified_open_day")
        self.assertEqual(ltac["core_trading_status"], "watch")
        self.assertEqual(ltac["trading_status"], "shadow_only")
        self.assertTrue(all(row["operator_next_action"] for row in action_rows))
        self.assertIn("shadow_only", render_active_trading_watchlist(rows))
        self.assertIn("Core status", render_active_trading_watchlist(rows))
        self.assertIn("Next action", render_active_trading_watchlist(rows))
        self.assertIn("ready_monitor", render_active_trading_action_plan(rows))
        self.assertIn("Pending", render_active_trading_alert_timing(rows))
        self.assertIn("Noise", render_active_trading_support_noise(rows))
        self.assertIn("core", render_active_trading_status(rows))


if __name__ == "__main__":
    unittest.main()
