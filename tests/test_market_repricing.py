from datetime import datetime, timezone
import unittest

from analysis import market_repricing_core
from analysis import project_market_repricing
from analysis.project_market_repricing import build_scenario_tags, classify_leadlag, market_key_signature


UTC = timezone.utc


class MarketRepricingTests(unittest.TestCase):
    def test_market_repricing_facade_reexports_core_helpers(self):
        self.assertIs(project_market_repricing.parse_utc, market_repricing_core.parse_utc)
        self.assertIs(project_market_repricing.safe_float, market_repricing_core.safe_float)
        self.assertIs(project_market_repricing.market_state_from_row, market_repricing_core.market_state_from_row)
        self.assertIs(project_market_repricing.DayAnalysis, market_repricing_core.DayAnalysis)
        self.assertIs(project_market_repricing.classify_leadlag, market_repricing_core.classify_leadlag)
        self.assertIs(project_market_repricing.build_scenario_tags, market_repricing_core.build_scenario_tags)

    def test_market_key_signature_sorts_keys(self):
        odds = {"5": 0.3, "≤2": 0.1, "4": 0.2}
        self.assertEqual(market_key_signature(odds), "4|5|≤2")

    def test_classify_leadlag_signal_led_when_signal_is_early(self):
        signal = datetime(2026, 4, 19, 1, 0, tzinfo=UTC)
        market = datetime(2026, 4, 19, 4, 0, tzinfo=UTC)
        fact = datetime(2026, 4, 19, 7, 0, tzinfo=UTC)
        verdict = classify_leadlag(
            signal_aligned_at=signal,
            market_aligned_at=market,
            fact_obvious_at=fact,
            signal_noise_score=2,
            market_noise_score=2,
            ambiguous_settlement=False,
        )
        self.assertEqual(verdict, "signal-led move")

    def test_classify_leadlag_market_led_when_market_is_early(self):
        signal = datetime(2026, 4, 16, 9, 0, tzinfo=UTC)
        market = datetime(2026, 4, 16, 7, 0, tzinfo=UTC)
        fact = datetime(2026, 4, 16, 11, 0, tzinfo=UTC)
        verdict = classify_leadlag(
            signal_aligned_at=signal,
            market_aligned_at=market,
            fact_obvious_at=fact,
            signal_noise_score=1,
            market_noise_score=1,
            ambiguous_settlement=False,
        )
        self.assertEqual(verdict, "market-led move")

    def test_build_scenario_tags_marks_boundary_and_late_day(self):
        tags = build_scenario_tags(
            first_signal_change_local_min=8 * 60,
            settlement_proxy_temp=4.0,
            open_forecast_max=6.5,
            boundary_shift=True,
            max_market_jump_c=1.7,
            late_reset_gap_c=1.5,
        )
        self.assertIn("morning cold", tags)
        self.assertIn("boundary-day shift", tags)
        self.assertIn("late-day correction", tags)
        self.assertIn("large reset", tags)
