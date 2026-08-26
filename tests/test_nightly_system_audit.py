import csv
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from analysis.project_nightly_system_audit import (
    classify_alert_timing_issue,
    classify_divergence_issue,
    classify_latency_issue,
    classify_support_noise,
    render_nightly_system_summary,
    write_nightly_cases_csv,
)


UTC = timezone.utc


class NightlySystemAuditTests(unittest.TestCase):
    def test_latency_missing_detection_is_critical_for_focus_hot_city(self):
        severity, recommendation, verdict = classify_latency_issue(
            lag_to_detection_min=None,
            lag_to_alert_min=None,
            has_truth_shift=True,
            has_detection=False,
            has_alert=False,
            hot_tier="hot",
            focus_case=True,
        )
        self.assertEqual(severity, "critical")
        self.assertEqual(recommendation, "fix next")
        self.assertEqual(verdict, "detection_missing")

    def test_divergence_mismatch_is_gated(self):
        severity, recommendation, verdict = classify_divergence_issue(
            settlement_state="mismatch_detected",
            divergence_status="proxy_above_settlement",
            divergence_c=1.5,
            truth_status="blocked_by_source_mismatch",
            focus_case=True,
        )
        self.assertEqual(severity, "critical")
        self.assertEqual(recommendation, "gate")
        self.assertEqual(verdict, "active_truth_mismatch")

    def test_support_noise_prefers_shadow_when_noise_is_support_only(self):
        score, severity, recommendation, verdict = classify_support_noise(
            model_agreement="notable_divergence",
            range_state="soft_rise",
            truth_status="display_only",
            historical_quality="insufficient",
            historical_relation="insufficient",
            historical_show_in_card=False,
            conflict_flags=["consensus_sparse_support", "nowcast_conflict"],
            stale_flags=[],
            maturity_label="needs verification",
            odds_status="live_quotes",
            focus_case=False,
        )
        self.assertGreaterEqual(score, 6)
        self.assertEqual(severity, "high")
        self.assertEqual(recommendation, "shadow")
        self.assertIn("heavy_noise", verdict)

    def test_support_noise_gates_when_live_exposed_history_is_weak(self):
        score, severity, recommendation, verdict = classify_support_noise(
            model_agreement="slight_divergence",
            range_state="weak_lift",
            truth_status="pending_confirmation",
            historical_quality="insufficient",
            historical_relation="conflicts",
            historical_show_in_card=True,
            conflict_flags=["consensus_sparse_support"],
            stale_flags=["stale_metar"],
            maturity_label="needs verification",
            odds_status="cached_context_only",
            focus_case=True,
        )
        self.assertGreaterEqual(score, 6)
        self.assertEqual(severity, "critical")
        self.assertEqual(recommendation, "fix next")
        self.assertIn("heavy_noise", verdict)

    def test_alert_timing_keeps_blocked_mismatch_low(self):
        truth_shift = datetime(2026, 4, 23, 12, 0, tzinfo=UTC)
        confirmed = datetime(2026, 4, 23, 12, 30, tzinfo=UTC)
        severity, recommendation, verdict = classify_alert_timing_issue(
            pre_alert_at=None,
            pending_alert_at=None,
            confirmed_alert_at=confirmed,
            truth_shift_at=truth_shift,
            hot_tier="hot",
            truth_status="blocked_by_source_mismatch",
            settlement_state="mismatch_detected",
            focus_case=True,
        )
        self.assertEqual(severity, "low")
        self.assertEqual(recommendation, "do not touch")
        self.assertEqual(verdict, "blocked_correctly")

    def test_alert_timing_flags_late_confirm_without_prealert(self):
        truth_shift = datetime(2026, 4, 23, 12, 0, tzinfo=UTC)
        confirmed = datetime(2026, 4, 23, 13, 5, tzinfo=UTC)
        severity, recommendation, verdict = classify_alert_timing_issue(
            pre_alert_at=None,
            pending_alert_at=None,
            confirmed_alert_at=confirmed,
            truth_shift_at=truth_shift,
            hot_tier="warm",
            truth_status="pending_confirmation",
            settlement_state="verified_open_day",
            focus_case=True,
        )
        self.assertEqual(severity, "critical")
        self.assertEqual(recommendation, "fix next")
        self.assertEqual(verdict, "late_confirm_without_prealert")

    def test_alert_timing_treats_open_day_pending_as_gate_not_missing_confirm(self):
        truth_shift = datetime(2026, 4, 23, 12, 0, tzinfo=UTC)
        pending = datetime(2026, 4, 23, 12, 18, tzinfo=UTC)
        severity, recommendation, verdict = classify_alert_timing_issue(
            pre_alert_at=None,
            pending_alert_at=pending,
            confirmed_alert_at=None,
            truth_shift_at=truth_shift,
            hot_tier="warm",
            truth_status="pending_confirmation",
            settlement_state="verified_open_day",
            focus_case=True,
        )
        self.assertEqual(severity, "medium")
        self.assertEqual(recommendation, "gate")
        self.assertEqual(verdict, "pending_open_day_without_prealert")

    def test_summary_renderer_mentions_high_priority_case(self):
        text = render_nightly_system_summary(
            [
                {
                    "focus_case": True,
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "current_source_state": "mismatch_detected",
                    "divergence_status": "proxy_above_settlement",
                    "support_noise_score": 6,
                    "overall_severity": "critical",
                    "overall_recommendation": "gate",
                    "final_audit_verdict": "truth=active_truth_mismatch",
                }
            ]
        )
        self.assertIn("Highest-priority cases", text)
        self.assertIn("Amsterdam", text)
        self.assertIn("critical", text)

    def test_write_nightly_cases_csv_outputs_expected_headers(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "nightly_cases.csv"
            write_nightly_cases_csv(
                path,
                [
                    {
                        "focus_case": True,
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "local_date": "2026-04-23",
                        "first_truth_shift_utc": "2026-04-23T12:00:00+00:00",
                        "detection_utc": "2026-04-23T12:10:00+00:00",
                        "pre_alert_utc": "",
                        "pending_alert_utc": "",
                        "confirmed_alert_utc": "2026-04-23T12:20:00+00:00",
                        "alert_utc": "2026-04-23T12:20:00+00:00",
                        "lag_to_detection_min": 10.0,
                        "lag_to_alert_min": 20.0,
                        "current_source_state": "verified_direct",
                        "current_truth_status": "market_confirmed",
                        "current_alert_status": "market_confirmed_max",
                        "divergence_status": "aligned",
                        "proxy_max_c": 10.0,
                        "market_reference_max_c": 10.0,
                        "settlement_source_max_c": 10.0,
                        "support_noise_score": 1,
                        "hot_market_tier": "warm",
                        "threshold_pressure_band": "medium",
                        "confidence": 62.0,
                        "confidence_band": "medium",
                        "model_agreement": "slight_divergence",
                        "range_state": "soft_rise",
                        "historical_quality": "insufficient",
                        "historical_relation": "insufficient",
                        "latest_verification_grade": "C",
                        "settlement_verification_label": "primary-ready",
                        "support_maturity_label": "needs verification",
                        "latency_severity": "medium",
                        "latency_recommendation": "monitor",
                        "latency_verdict": "moderate_lag",
                        "divergence_severity": "low",
                        "divergence_recommendation": "do not touch",
                        "divergence_verdict": "aligned_truth",
                        "support_severity": "low",
                        "support_recommendation": "do not touch",
                        "support_verdict": "stable_support",
                        "alert_timing_severity": "medium",
                        "alert_timing_recommendation": "monitor",
                        "alert_timing_verdict": "no_prealert_minor_gap",
                        "overall_severity": "medium",
                        "overall_recommendation": "monitor",
                        "final_audit_verdict": "latency=moderate_lag",
                    }
                ],
            )
            with path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["icao"], "LTFM")
        self.assertEqual(rows[0]["overall_severity"], "medium")


if __name__ == "__main__":
    unittest.main()
