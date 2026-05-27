import unittest

from market.polymarket_monitor import calculate_edge, parse_market_threshold
from forecast.project_weather import estimate_market_probability


class PolymarketMonitorTests(unittest.TestCase):
    def test_parse_exceed_threshold(self):
        self.assertEqual(
            parse_market_threshold("Will Moscow high exceed 15°C?"),
            ("exceed", 15.0),
        )

    def test_parse_range_threshold(self):
        self.assertEqual(
            parse_market_threshold("Will it be between 12 and 15?"),
            ("range", (12.0, 15.0)),
        )

    def test_calculate_edge_flags_material_gap(self):
        edge = calculate_edge(0.70, 0.55, 15.0)
        self.assertTrue(edge["has_edge"])
        self.assertAlmostEqual(edge["edge"], 0.15)

    def test_probability_for_range_market_is_supported(self):
        prob = estimate_market_probability(13.0, "range", (12.0, 15.0), uncertainty_c=1.0)
        self.assertGreater(prob, 0.2)
        self.assertLess(prob, 0.8)


if __name__ == "__main__":
    unittest.main()
