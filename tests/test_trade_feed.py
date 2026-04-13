import unittest

from project_trade_feed import build_trade_feed_entry, top_trade_candidates


class TradeFeedTests(unittest.TestCase):
    def test_build_trade_feed_entry_prefers_latest_signal_fields(self):
        entry = build_trade_feed_entry(
            "LTFM",
            "Istanbul",
            {
                "day_max": 14.1,
                "model_max_avg": 15.8,
                "confidence": 82,
                "last_decision_info": {"decision": "BUY", "reason": "edge confirmed", "score": 0.71},
                "last_edge_info": {
                    "contract_label": "≥15",
                    "edge_pct": 0.14,
                    "market_prob": 0.34,
                    "our_prob": 0.48,
                    "boundary_margin": 0.8,
                },
                "last_signal_snapshot": {"timestamp_utc": "10:30"},
                "best_signal_snapshot": {"timestamp_utc": "10:30", "decision": "BUY", "edge_pct": 0.14},
            },
        )
        self.assertEqual(entry["icao"], "LTFM")
        self.assertEqual(entry["decision"], "BUY")
        self.assertEqual(entry["contract_label"], "≥15")
        self.assertAlmostEqual(entry["edge_pct"], 0.14)

    def test_top_trade_candidates_prefers_buy_with_larger_edge(self):
        ranked = top_trade_candidates(
            {
                "cities": [
                    {"icao": "UUWW", "decision": "WAIT", "edge_pct": 0.11, "decision_score": 0.6},
                    {"icao": "LLBG", "decision": "BUY", "edge_pct": 0.09, "decision_score": 0.5},
                    {"icao": "LTFM", "decision": "BUY", "edge_pct": 0.17, "decision_score": 0.8},
                ]
            }
        )
        self.assertEqual(ranked[0]["icao"], "LTFM")
        self.assertEqual(ranked[1]["icao"], "LLBG")


if __name__ == "__main__":
    unittest.main()
