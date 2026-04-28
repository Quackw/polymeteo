import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_decision_quality_dashboard import overall_decision  # noqa: E402
from scripts.polymeteo_stability_over_time import rolling_windows, summarize_stability  # noqa: E402


class DecisionQualityDashboardTests(unittest.TestCase):
    def test_overall_decision_holds_when_gate_failed(self):
        gate_row = {"accepted_candidate": "False", "gate_reason": "contract_hit_guard_failed"}
        rollout_rows = [{"rollout_bucket": "caution"}, {"rollout_bucket": "hold"}]
        self.assertEqual(overall_decision(gate_row, rollout_rows), "HOLD")

    def test_overall_decision_stages_only_after_gate_pass(self):
        gate_row = {"accepted_candidate": "True", "gate_reason": "ok"}
        rollout_rows = [{"rollout_bucket": "caution"}]
        self.assertEqual(overall_decision(gate_row, rollout_rows), "STAGE")

    def test_rolling_windows_respects_order(self):
        rows = [
            {"localdate": "2026-04-13"},
            {"localdate": "2026-04-14"},
            {"localdate": "2026-04-15"},
            {"localdate": "2026-04-16"},
        ]
        windows = rolling_windows(rows, window=3)
        self.assertEqual(len(windows), 2)
        self.assertEqual(windows[0][1], "2026-04-13")
        self.assertEqual(windows[0][2], "2026-04-15")

    def test_summarize_stability_detects_fragile_drift(self):
        daily_rows = [
            {"localdate": "2026-04-13", "mae": 0.1, "contract_hit_rate": 1.0, "avg_confidence": 55},
            {"localdate": "2026-04-14", "mae": 0.8, "contract_hit_rate": 0.5, "avg_confidence": 60},
            {"localdate": "2026-04-15", "mae": 1.2, "contract_hit_rate": 0.0, "avg_confidence": 75},
        ]
        summary = summarize_stability(daily_rows)
        self.assertEqual(summary["status"], "fragile")


if __name__ == "__main__":
    unittest.main()
