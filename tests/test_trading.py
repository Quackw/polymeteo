import unittest

from forecast.project_day_state import (
    compute_day_state,
    compute_time_of_day_phase,
    is_peak_lock_allowed_by_local_time,
)
from trading.project_trading import (
    contract_anchor_temperature,
    classify_contract_position,
    coerce_market_probability,
    compute_contract_edge,
    compute_late_day_boundary_risk,
    compute_trade_decision,
    compute_market_edge_signal,
    compute_temperature_market_opportunities,
    format_market_opportunity_lines,
    estimate_contract_yes_probability,
    parse_contract_key,
    summarize_market_alignment,
)


class TradingLogicTests(unittest.TestCase):
    def test_parse_contract_key_supports_exact_and_range_style_keys(self):
        self.assertEqual(parse_contract_key("≥24"), ("exceed", 24.0))
        self.assertEqual(parse_contract_key("≤18"), ("below", 18.0))
        self.assertEqual(parse_contract_key("21"), ("exact", 21.0))

    def test_contract_anchor_temperature_uses_half_degree_for_tail_contracts(self):
        self.assertEqual(contract_anchor_temperature("21"), 21.0)
        self.assertEqual(contract_anchor_temperature("≥24"), 24.5)
        self.assertEqual(contract_anchor_temperature("≤18"), 17.5)

    def test_classify_contract_position_detects_upper_tail(self):
        self.assertEqual(classify_contract_position("≥24", predicted_temp=22.4), "upper_tail")
        self.assertEqual(classify_contract_position("21", predicted_temp=21.1), "core")
        self.assertEqual(classify_contract_position("19", predicted_temp=21.0), "lower_tail")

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

    def test_summarize_market_alignment_reports_market_below_us(self):
        summary = summarize_market_alignment(
            live_odds={"17": 0.55, "18": 0.25, "19": 0.10},
            predicted_temp=18.8,
            predicted_outcome="19",
        )
        self.assertIsNotNone(summary)
        self.assertEqual(summary["favorite_label"], "17")
        self.assertEqual(summary["relation"], "we_higher")
        self.assertGreater(summary["diff_c"], 1.0)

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

    def test_compute_day_state_detects_accelerating_day(self):
        state = compute_day_state(
            current_temp=19.0,
            predicted_max=22.0,
            day_max=19.0,
            hours_to_peak=2.5,
            past_peak=False,
            factors={"rain_penalty": 0.0, "cloud_penalty": 0.0, "sea_breeze_penalty": 0.0},
            trajectory_info={"status": "on_track", "risk": "low", "trend_rate": 1.2, "required_rate": 1.1},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
        )
        self.assertEqual(state["state"], "ACCELERATING")
        self.assertEqual(state["trading_bias"], "support_upper_tail")

    def test_compute_day_state_detects_pre_sunrise_day(self):
        state = compute_day_state(
            current_temp=16.0,
            predicted_max=19.0,
            day_max=16.0,
            hours_to_peak=9.0,
            past_peak=False,
            local_hour=4.17,
            sunrise_hour=5.32,
            sunset_hour=18.38,
            factors={"cloud_penalty": -0.9, "rain_penalty": 0.0, "sea_breeze_penalty": 0.0},
            trajectory_info={"status": "behind", "risk": "medium", "trend_rate": 0.0, "required_rate": 0.35},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
        )
        self.assertEqual(state["state"], "PRE_SUNRISE")
        self.assertEqual(state["trading_bias"], "wait")

    def test_compute_day_state_suppresses_morning_stalling_before_ten_local(self):
        state = compute_day_state(
            current_temp=12.0,
            predicted_max=20.0,
            day_max=12.0,
            hours_to_peak=6.0,
            past_peak=False,
            local_hour=7.72,
            sunrise_hour=5.30,
            sunset_hour=20.15,
            factors={"cloud_penalty": 0.0, "rain_penalty": 0.0, "sea_breeze_penalty": 0.0},
            trajectory_info={"status": "behind", "risk": "medium", "trend_rate": 0.0, "required_rate": 1.2},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
            time_of_day_phase="morning",
        )

        self.assertEqual(state["state"], "BUILDING")
        self.assertTrue(state["stalling_suppressed"])
        self.assertEqual(state["trading_bias"], "wait")

    def test_compute_time_of_day_phase_uses_sunrise_and_peak(self):
        phase = compute_time_of_day_phase(
            local_hour=4.17,
            sunrise_hour=5.32,
            sunset_hour=18.38,
            peak_local_hour=14.0,
        )
        self.assertEqual(phase["phase"], "night")

        phase = compute_time_of_day_phase(
            local_hour=12.4,
            sunrise_hour=5.32,
            sunset_hour=18.38,
            peak_local_hour=13.5,
        )
        self.assertEqual(phase["phase"], "midday")

    def test_compute_day_state_detects_peak_locked_day(self):
        state = compute_day_state(
            current_temp=21.8,
            predicted_max=22.0,
            day_max=21.8,
            hours_to_peak=0.4,
            past_peak=False,
            factors={"peak_locked": True},
            trajectory_info={"status": "already_near_target", "risk": "low"},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
        )
        self.assertEqual(state["state"], "PEAK_LOCKED")
        self.assertEqual(state["trading_bias"], "avoid_upper_tail")

    def test_peak_lock_is_suppressed_while_meaningful_gain_remains(self):
        state = compute_day_state(
            current_temp=28.1,
            predicted_max=29.0,
            day_max=28.1,
            hours_to_peak=1.0,
            past_peak=False,
            local_hour=19.0,
            sunset_hour=18.0,
            factors={"peak_locked": True},
            trajectory_info={"status": "already_near_target", "risk": "low"},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
        )
        self.assertNotEqual(state["state"], "PEAK_LOCKED")
        self.assertFalse(state["closeout_mode"])

    def test_peak_lock_is_suppressed_on_fresh_observed_max(self):
        state = compute_day_state(
            current_temp=29.0,
            predicted_max=29.2,
            day_max=28.7,
            hours_to_peak=0.5,
            past_peak=False,
            local_hour=19.0,
            sunset_hour=18.0,
            factors={"peak_locked": True},
            trajectory_info={"status": "already_near_target", "risk": "low"},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
        )
        self.assertNotEqual(state["state"], "PEAK_LOCKED")
        self.assertFalse(state["closeout_mode"])

    def test_compute_day_state_keeps_morning_near_target_open(self):
        state = compute_day_state(
            current_temp=19.0,
            predicted_max=19.2,
            day_max=19.0,
            hours_to_peak=5.3,
            past_peak=False,
            local_hour=9.67,
            sunrise_hour=6.2,
            sunset_hour=20.1,
            factors={"peak_locked": False},
            trajectory_info={"status": "already_near_target", "risk": "low"},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
            time_of_day_phase="morning",
        )
        self.assertFalse(state["closeout_mode"])
        self.assertNotEqual(state["state"], "PEAK_LOCKED")
        self.assertEqual(state["time_of_day_phase"], "morning")

    def test_compute_day_state_does_not_peak_lock_before_local_sunset(self):
        state = compute_day_state(
            current_temp=24.1,
            predicted_max=25.2,
            day_max=24.3,
            hours_to_peak=0.0,
            past_peak=True,
            local_hour=14.35,
            sunrise_hour=4.9,
            sunset_hour=18.55,
            factors={"peak_locked": True},
            trajectory_info={"status": "already_near_target", "risk": "low"},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
            time_of_day_phase="midday",
        )

        self.assertNotEqual(state["state"], "PEAK_LOCKED")
        self.assertFalse(state["closeout_mode"])
        self.assertEqual(state["time_of_day_phase"], "midday")

    def test_peak_lock_local_time_gate_opens_after_sunset(self):
        self.assertFalse(is_peak_lock_allowed_by_local_time(14.35, 18.55))
        self.assertTrue(is_peak_lock_allowed_by_local_time(19.05, 18.55))

    def test_compute_trade_decision_blocks_upper_tail_when_day_is_peak_locked(self):
        decision = compute_trade_decision(
            edge_info={"edge_pct": 0.18, "boundary_margin": 0.9, "action": "BUY", "contract_label": "≥24"},
            confidence=90,
            predicted_temp=22.8,
            anomaly_info={"rarity": "very_warm"},
            consensus_info={"status": "confirmed", "score": 0.9},
            nowcast_info={"status": "low"},
            factors={"rain_penalty": 0.0, "ts_penalty": 0.0, "sea_breeze_penalty": 0.0, "peak_locked": True},
            day_state_info={"state": "PEAK_LOCKED", "trading_bias": "avoid_upper_tail"},
        )
        self.assertEqual(decision["decision"], "NO_TRADE")
        self.assertIn("верхний хвост", decision["reason"])

    def test_compute_trade_decision_supports_upper_tail_when_day_accelerates(self):
        decision = compute_trade_decision(
            edge_info={"edge_pct": 0.09, "boundary_margin": 1.1, "action": "BUY", "contract_label": "≥24"},
            confidence=78,
            predicted_temp=23.1,
            anomaly_info={"rarity": "normal"},
            consensus_info={"status": "confirmed", "score": 0.82},
            nowcast_info={"status": "low"},
            factors={"rain_penalty": 0.0, "ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
            day_state_info={"state": "ACCELERATING", "trading_bias": "support_upper_tail"},
        )
        self.assertEqual(decision["decision"], "BUY")
        self.assertEqual(decision["day_state"], "ACCELERATING")

    def test_compute_trade_decision_hard_blocks_stalling_upper_neighbor(self):
        decision = compute_trade_decision(
            edge_info={"edge_pct": 0.16, "boundary_margin": 0.4, "action": "BUY", "contract_label": "25"},
            confidence=86,
            predicted_temp=24.2,
            anomaly_info={"rarity": "normal"},
            consensus_info={"status": "confirmed", "score": 0.85},
            nowcast_info={"status": "low"},
            factors={"rain_penalty": 0.0, "ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
            boundary_risk_info={"status": "high"},
            day_state_info={"state": "STALLING", "trading_bias": "avoid_upper_tail"},
        )

        self.assertEqual(decision["decision"], "NO_TRADE")
        self.assertTrue(decision["anti_upper_neighbor_guard_active"])
        self.assertEqual(decision["anti_upper_neighbor_guard_level"], "hard")
        self.assertIn("верхний сосед", decision["reason"])


if __name__ == "__main__":
    unittest.main()
