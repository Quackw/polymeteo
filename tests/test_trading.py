import unittest

from project_trading import (
    coerce_market_probability,
    compute_contract_edge,
    compute_late_day_boundary_risk,
    compute_trade_decision,
    compute_market_edge_signal,
    compute_temperature_market_opportunities,
    format_market_opportunity_lines,
    estimate_contract_yes_probability,
    parse_contract_key,
)


class TradingLogicTests(unittest.TestCase):
    def test_parse_contract_key_supports_exact_and_range_style_keys(self):
        self.assertEqual(parse_contract_key("≥24"), ("exceed", 24.0))
        self.assertEqual(parse_contract_key("≤18"), ("below", 18.0))
        self.assertEqual(parse_contract_key("21"), ("exact", 21.0))

    def test_coerce_market_probability_accepts_yes_price_and_decimal_odds(self):
        self.assertAlmostEqual(coerce_market_probability(0.42), 0.42)
        self.assertAlmostEqual(coerce_market_probability(2.0), 0.5)

    def test_estimate_contract_yes_probability_handles_exact_contract(self):
        prob = estimate_contract_yes_probability(
            predicted_temp=21.0,
            contract_key="21",
            confidence=82,
            model_spread=0.7,
            hours_to_peak=1.5,
        )
        self.assertGreater(prob, 0.2)

    def test_compute_market_edge_signal_prefers_buy_when_forecast_is_above_market(self):
        signal = compute_market_edge_signal(
            live_odds={"≥24": 0.39, "24": 0.18},
            predicted_temp=25.0,
            confidence=84,
            model_spread=0.8,
            hours_to_peak=1.0,
        )
        self.assertIsNotNone(signal)
        self.assertEqual(signal["action"], "BUY")
        self.assertEqual(signal["contract_label"], "≥24")
        self.assertGreater(signal["edge_pct"], 0.05)

    def test_compute_market_edge_signal_skips_exact_market_on_boundary(self):
        signal = compute_market_edge_signal(
            live_odds={"20": 0.74},
            predicted_temp=20.48,
            confidence=72,
            model_spread=0.9,
            hours_to_peak=2.0,
        )
        self.assertIsNone(signal)

    def test_temperature_market_opportunities_finds_underpriced_upper_tail(self):
        info = compute_temperature_market_opportunities(
            live_odds={"13": 0.08, "14": 0.48, "15": 0.40, "16": 0.04, "17": 0.01},
            predicted_temp=14.8,
            confidence=78,
            model_spread=1.2,
            hours_to_peak=2.0,
        )
        labels = [item["contract_label"] for item in info["items"]]
        self.assertIn("16", labels)
        item_16 = next(item for item in info["items"] if item["contract_label"] == "16")
        self.assertEqual(item_16["kind"], "upper_tail")
        self.assertGreater(item_16["edge_pct"], 0.05)
        self.assertTrue(format_market_opportunity_lines(info))

    def test_temperature_market_opportunities_respects_safety_red_flag(self):
        info = compute_temperature_market_opportunities(
            live_odds={"16": 0.04},
            predicted_temp=14.8,
            confidence=78,
            model_spread=1.2,
            hours_to_peak=2.0,
            safety_priority=3,
        )
        self.assertEqual(info["items"], [])

    def test_format_market_opportunity_lines_includes_signal_tier(self):
        info = {
            "items": [
                {
                    "contract_label": "10",
                    "kind": "lower_tail",
                    "label": "нижний хвост",
                    "market_prob": 0.01,
                    "our_prob": 0.10,
                    "edge_pct": 0.09,
                }
            ],
            "favorites": [],
            "summary": "есть недооценённые соседние исходы",
        }
        lines = format_market_opportunity_lines(info)
        self.assertTrue(any("AGGRESSIVE" in line for line in lines))

    def test_compute_contract_edge_returns_consistent_probabilities(self):
        edge = compute_contract_edge(
            contract_key="≥24",
            market_price=0.08,
            predicted_temp=25.2,
            confidence=83,
            model_spread=0.9,
            hours_to_peak=1.0,
            locked=False,
        )
        self.assertIsNotNone(edge)
        self.assertEqual(edge["action"], "BUY")
        self.assertGreater(edge["edge_pct"], 0.4)

    def test_compute_trade_decision_returns_buy_for_supported_edge(self):
        decision = compute_trade_decision(
            edge_info={"edge_pct": 0.14, "boundary_margin": 0.9, "action": "BUY"},
            confidence=86,
            anomaly_info={"rarity": "very_warm"},
            consensus_info={"status": "confirmed", "score": 0.9},
            factors={"rain_penalty": 0.0, "ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
        )
        self.assertEqual(decision["decision"], "BUY")

    def test_compute_trade_decision_returns_no_trade_for_fragile_setup(self):
        decision = compute_trade_decision(
            edge_info={"edge_pct": 0.08, "boundary_margin": 0.08, "action": "BUY"},
            confidence=68,
            anomaly_info={"rarity": "normal"},
            consensus_info={"status": "local_hotspot", "score": 0.3},
            nowcast_info={"status": "high"},
            factors={"rain_penalty": -0.8, "ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
        )
        self.assertEqual(decision["decision"], "NO_TRADE")

    def test_compute_trade_decision_applies_hard_veto_for_external_high_nowcast(self):
        decision = compute_trade_decision(
            edge_info={"edge_pct": 0.18, "boundary_margin": 0.9, "action": "BUY"},
            confidence=90,
            anomaly_info={"rarity": "very_warm"},
            consensus_info={"status": "confirmed", "score": 0.9},
            nowcast_info={
                "status": "high",
                "reasons": ["внешний источник фиксирует осадки уже сейчас"],
            },
            factors={"rain_penalty": 0.0, "ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
        )
        self.assertEqual(decision["decision"], "NO_TRADE")
        self.assertIn("внешний nowcast", decision["reason"])

    def test_compute_late_day_boundary_risk_flags_fragile_post_peak_bucket(self):
        risk = compute_late_day_boundary_risk(
            predicted_temp=3.0,
            current_temp=0.0,
            day_max=3.0,
            hours_to_peak=0.0,
            confidence=74,
            factors={"rain_penalty": -0.8, "ts_penalty": 0.0},
            edge_info={"boundary_margin": 0.2},
        )
        self.assertEqual(risk["status"], "high")
        self.assertIn("бакет", risk["summary"])

    def test_compute_trade_decision_downgrades_buy_on_high_boundary_risk(self):
        decision = compute_trade_decision(
            edge_info={"edge_pct": 0.14, "boundary_margin": 0.2, "action": "BUY"},
            confidence=88,
            anomaly_info={"rarity": "normal"},
            consensus_info={"status": "confirmed", "score": 0.85},
            nowcast_info={"status": "low"},
            factors={"rain_penalty": -0.8, "ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
            boundary_risk_info={
                "status": "high",
                "summary": "поздний пограничный сценарий: соседний верхний бакет всё ещё жив, лучше не входить агрессивно",
            },
        )
        self.assertEqual(decision["decision"], "WAIT")
        self.assertIn("пограничный", decision["reason"])


if __name__ == "__main__":
    unittest.main()
