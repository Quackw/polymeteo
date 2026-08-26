import unittest

from analysis.project_nightly_decision import classify_edge_profile, classify_timing_status, combine_zone


class NightlyDecisionTests(unittest.TestCase):
    def test_classify_timing_status_marks_blind_without_live_rows(self):
        row = {"live_rows": "0", "latest_peak_timing_error": "", "peak_timing_non_null_rate": "0.0"}
        self.assertEqual(classify_timing_status(row), "blind")

    def test_classify_timing_status_marks_severe_drift(self):
        row = {"live_rows": "1", "latest_peak_timing_error": "7.2", "peak_timing_non_null_rate": "1.0"}
        self.assertEqual(classify_timing_status(row), "severe_drift")

    def test_classify_edge_profile_prefers_signal_led_candidate(self):
        counts = {"signal-led move": 3, "market-led move": 1, "false positive signal": 1}
        self.assertEqual(classify_edge_profile(counts), "signal_led_candidate")

    def test_combine_zone_keeps_preview_green_as_manual_candidate(self):
        zone, posture, actionability = combine_zone(
            ops_tag="watch",
            reliability_bucket="medium",
            evidence_state="live_support_seen",
            timing_status="stable",
            edge_profile="signal_led_candidate",
            latest_grade="B",
            weak_sample=False,
        )
        self.assertEqual(zone, "green")
        self.assertEqual(posture, "candidate_manual_action_only")
        self.assertEqual(actionability, "manual_candidate")

    def test_combine_zone_does_not_promote_weak_sample_to_green(self):
        zone, posture, actionability = combine_zone(
            ops_tag="watch",
            reliability_bucket="high",
            evidence_state="live_support_seen",
            timing_status="stable",
            edge_profile="signal_led_candidate",
            latest_grade="B",
            weak_sample=True,
        )
        self.assertEqual(zone, "amber")
        self.assertEqual(actionability, "watch_only")

    def test_combine_zone_marks_red_on_backfill_no_trade(self):
        zone, posture, actionability = combine_zone(
            ops_tag="no-trade",
            reliability_bucket="low",
            evidence_state="backfill_only",
            timing_status="blind",
            edge_profile="signal_led_candidate",
            latest_grade="D",
            weak_sample=True,
        )
        self.assertEqual(zone, "red")
        self.assertEqual(actionability, "reject")
