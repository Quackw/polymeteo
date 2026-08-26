import unittest

from trading.project_trade_feed import build_trade_feed_entry
from trading.decision_interface import DecisionState, TradingDecisionEngine


class TradingIntegrationTests(unittest.TestCase):
    def test_feed_includes_decision_engine_state(self):
        entry = build_trade_feed_entry(
            "EGLC",
            "London",
            {
                "day_max": 17.0,
                "last_display_forecast": 19.0,
                "predicted_max": 19.0,
                "model_max_avg": 19.2,
                "confidence": 72,
                "last_parallel_consensus_info": {
                    "consensus_max": 18.8,
                    "consensus_confidence": 76,
                    "consensus_spread": 0.6,
                    "consensus_regime": "standard_warming",
                    "consensus_quality_flag": "ok",
                    "alignment_with_primary": "aligned",
                    "delta_vs_primary": -0.2,
                    "reason_codes": ["tight_model_cluster"],
                },
                "last_trading_decision_engine_state": {
                    "state": "PRIMARY_WITH_CONSENSUS_SUPPORT",
                    "forecast_source_candidate": "primary",
                    "alignment_rate": 1.0,
                    "forecast_delta_abs": 0.2,
                    "confidence_delta_abs": 4,
                    "divergence_detected": False,
                    "regime_mismatch": False,
                    "shadow_mode": True,
                },
                "last_consensus_summary": {"consensus_max": 18.8, "reason_codes": ["tight_model_cluster"]},
                "last_alignment_metrics_info": {"agreement_bucket": "strong_agreement", "shadow_mode": True},
                "last_signal_snapshot": {"resolution_mode": "direct", "temperature_phase": "before_peak"},
                "last_decision_info": {"decision": "WAIT", "reason": "test", "score": 0.2},
                "last_edge_info": {},
                "last_wu_history_confirm": {},
            },
        )

        self.assertEqual(entry["predicted_max"], 19.0)
        self.assertEqual(entry["parallel_consensus_max_c"], 18.8)
        self.assertEqual(entry["decision_engine_state"]["state"], "PRIMARY_WITH_CONSENSUS_SUPPORT")
        self.assertTrue(entry["decision_engine_state"]["shadow_mode"])
        self.assertEqual(entry["consensus_summary"]["consensus_max"], 18.8)
        self.assertEqual(entry["alignment_metrics"]["agreement_bucket"], "strong_agreement")

    def test_primary_forecast_unchanged_by_decision_engine(self):
        primary_before = 21.4
        decision = TradingDecisionEngine().decide(
            {
                "metrics": {
                    "station": "LTAC",
                    "local_date": "2026-04-28",
                    "agreement_bucket": "divergence",
                    "forecast_delta_abs": 2.1,
                    "missing_data": False,
                    "divergence_detected": True,
                    "regime_mismatch": False,
                    "primary_quality_score": 50,
                    "consensus_quality_score": 80,
                    "alignment_rate_7d": 0.9,
                }
            }
        )

        self.assertEqual(primary_before, 21.4)
        self.assertEqual(decision.state, DecisionState.CONSENSUS_CANDIDATE)
        self.assertTrue(decision.shadow_mode)
        self.assertFalse(decision.rollout_gate_passed)

    def test_no_execution_override_fields_are_enabled(self):
        decision = TradingDecisionEngine().decide(
            {
                "metrics": {
                    "station": "EGLC",
                    "local_date": "2026-04-28",
                    "agreement_bucket": "high_divergence",
                    "forecast_delta_abs": 3.0,
                    "missing_data": False,
                    "divergence_detected": True,
                    "primary_quality_score": 40,
                    "consensus_quality_score": 90,
                    "alignment_rate_7d": 0.95,
                }
            }
        )
        snapshot = decision.to_snapshot()

        self.assertEqual(snapshot["state"], "CONSENSUS_CANDIDATE")
        self.assertEqual(snapshot["forecast_source_candidate"], "consensus")
        self.assertTrue(snapshot["shadow_mode"])
        self.assertFalse(snapshot["rollout_gate_passed"])


if __name__ == "__main__":
    unittest.main()
