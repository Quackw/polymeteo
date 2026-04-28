import tempfile
import unittest
from pathlib import Path

from monitoring.alignment_metrics import AlignmentMonitor
from trading.decision_interface import (
    DecisionState,
    ForecastSource,
    TradingDecisionEngine,
    build_trading_consensus_dashboard,
)


class TradingDecisionEngineTests(unittest.TestCase):
    def test_primary_lock(self):
        engine = TradingDecisionEngine()
        decision = engine.decide(
            {
                "metrics": {
                    "station": "EGLC",
                    "local_date": "2026-04-28",
                    "agreement_bucket": "moderate_agreement",
                    "forecast_delta_abs": 1.0,
                    "missing_data": False,
                    "divergence_detected": False,
                    "regime_mismatch": False,
                    "primary_quality_score": 80,
                    "consensus_quality_score": 65,
                }
            }
        )

        self.assertEqual(decision.state, DecisionState.PRIMARY_LOCK)
        self.assertEqual(decision.forecast_source_candidate, ForecastSource.PRIMARY)
        self.assertTrue(decision.shadow_mode)

    def test_support_mode(self):
        engine = TradingDecisionEngine()
        decision = engine.decide(
            {
                "metrics": {
                    "station": "LLBG",
                    "local_date": "2026-04-28",
                    "agreement_bucket": "strong_agreement",
                    "forecast_delta_abs": 0.3,
                    "missing_data": False,
                    "divergence_detected": False,
                    "regime_mismatch": False,
                    "primary_quality_score": 75,
                    "consensus_quality_score": 78,
                }
            }
        )

        self.assertEqual(decision.state, DecisionState.PRIMARY_WITH_CONSENSUS_SUPPORT)
        self.assertIn("consensus_supports_primary", decision.reason_codes)

    def test_divergence_monitor(self):
        engine = TradingDecisionEngine()
        decision = engine.decide(
            {
                "metrics": {
                    "station": "LTFM",
                    "local_date": "2026-04-28",
                    "agreement_bucket": "divergence",
                    "forecast_delta_abs": 2.0,
                    "missing_data": False,
                    "divergence_detected": True,
                    "regime_mismatch": False,
                    "primary_quality_score": 75,
                    "consensus_quality_score": 80,
                    "alignment_rate_7d": 0.6,
                }
            }
        )

        self.assertEqual(decision.state, DecisionState.DIVERGENCE_MONITOR)
        self.assertEqual(decision.forecast_source_candidate, ForecastSource.PRIMARY)

    def test_consensus_candidate(self):
        engine = TradingDecisionEngine()
        decision = engine.decide(
            {
                "metrics": {
                    "station": "LTAC",
                    "local_date": "2026-04-28",
                    "agreement_bucket": "divergence",
                    "forecast_delta_abs": 2.0,
                    "missing_data": False,
                    "divergence_detected": True,
                    "regime_mismatch": False,
                    "primary_quality_score": 55,
                    "consensus_quality_score": 78,
                    "alignment_rate_7d": 0.85,
                }
            }
        )

        self.assertEqual(decision.state, DecisionState.CONSENSUS_CANDIDATE)
        self.assertEqual(decision.forecast_source_candidate, ForecastSource.CONSENSUS)
        self.assertFalse(decision.rollout_gate_passed)

    def test_breakdown_state(self):
        engine = TradingDecisionEngine()
        decision = engine.decide(
            {
                "metrics": {
                    "station": "UUWW",
                    "local_date": "2026-04-28",
                    "agreement_bucket": "missing_data",
                    "missing_data": True,
                }
            }
        )

        self.assertEqual(decision.state, DecisionState.BREAKDOWN_STATE)
        self.assertEqual(decision.forecast_source_candidate, ForecastSource.NONE)

    def test_threshold_boundary_conditions(self):
        monitor = AlignmentMonitor()
        strong = monitor.compute(
            {"forecast": 20.0},
            {"consensus_max": 20.7},
            station="EGLC",
            local_date="2026-04-28",
            metrics_history=[],
        )
        moderate = monitor.compute(
            {"forecast": 20.0},
            {"consensus_max": 21.5},
            station="EGLC",
            local_date="2026-04-28",
            metrics_history=[],
        )

        self.assertEqual(strong.agreement_bucket, "strong_agreement")
        self.assertEqual(moderate.agreement_bucket, "moderate_agreement")

    def test_log_decision_and_dashboard(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            monitor = AlignmentMonitor(
                hourly_path=Path(tmpdir) / "hourly.jsonl",
                daily_path=Path(tmpdir) / "daily.jsonl",
            )
            engine = TradingDecisionEngine(alignment_monitor=monitor)
            metrics = monitor.compute(
                {"forecast": 20.0, "confidence": 70},
                {"consensus_max": 20.2, "consensus_confidence": 72},
                station="EGLC",
                local_date="2026-04-28",
                metrics_history=[],
            )
            decision = engine.decide({"metrics": metrics})
            decision_path = Path(tmpdir) / "decisions.jsonl"
            shadow_path = Path(tmpdir) / "shadow.jsonl"
            engine.log_decision(decision, metrics, decision_path=decision_path, shadow_verification_path=shadow_path)
            dashboard = build_trading_consensus_dashboard(
                current_metrics=metrics,
                current_decision=decision,
                alignment_history=[metrics.to_dict()],
                decision_history=[decision.to_dict()],
                alignment_monitor=monitor,
            )

            self.assertTrue(decision_path.exists())
            self.assertTrue(shadow_path.exists())
            self.assertTrue(dashboard["shadow_mode"])
            self.assertIn("rollout_gate_status", dashboard)


if __name__ == "__main__":
    unittest.main()
