import unittest

from analysis.project_market_edge_study import _direction_from_delta, _monetizable_window_label
from analysis.project_market_repricing import DayAnalysis


class MarketEdgeStudyTests(unittest.TestCase):
    def test_direction_from_delta(self):
        self.assertEqual(_direction_from_delta(1.2), "higher")
        self.assertEqual(_direction_from_delta(-0.8), "lower")
        self.assertIsNone(_direction_from_delta(0.0))

    def test_monetizable_window_label_prefers_open_window(self):
        analysis = DayAnalysis(
            icao="UUWW",
            local_date="2026-04-19",
            settlement_proxy_temp=4.0,
            settlement_proxy_label=4,
            first_signal_aligned_at=None,
            first_market_aligned_at=None,
            fact_obvious_at=None,
            leadlag_verdict="signal-led move",
            scenario_tags=tuple(),
            open_forecast_max=5.0,
            open_market_implied_temp=4.0,
            open_market_favorite="4",
            close_forecast_max=4.0,
            close_market_implied_temp=4.0,
            close_market_favorite="4",
            first_forecast_change_at=None,
            first_market_move_at=None,
            first_obs_move_at=None,
            boundary_shift=False,
            late_reset_gap_c=0.0,
            max_market_jump_c=None,
            forecast_change_count=1,
            market_move_count=1,
            notes=tuple(),
        )
        self.assertEqual(_monetizable_window_label(analysis, 25.0), "open_window")
        self.assertEqual(_monetizable_window_label(analysis, 5.0), "micro_window_only")
