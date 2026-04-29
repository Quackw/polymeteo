import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from analysis import nothing_happens_report as nhr


class NothingHappensReportTests(unittest.TestCase):
    def test_contract_anchor_temp(self):
        self.assertEqual(nhr.contract_anchor_temp("15"), 15.0)
        self.assertEqual(nhr.contract_anchor_temp("≤10"), 9.5)
        self.assertEqual(nhr.contract_anchor_temp("≥20"), 20.5)

    def test_market_implied_temp(self):
        odds = {"14": 0.2, "15": 0.6, "16": 0.2}
        self.assertAlmostEqual(nhr.market_implied_temp(odds), 15.0, places=2)

    def test_score_candidate_flags_calm_overpriced_day(self):
        row = {
            "timestamp_utc": "2026-04-14T08:00:00+00:00",
            "local_date": "2026-04-14",
            "local_time": "11:00",
            "icao": "TEST",
            "city": "Test City",
            "metar": {"temp": 10.0},
            "forecast": {"final_max": 10.6},
            "market": {"odds": {"11": 0.2, "12": 0.5, "13": 0.3}},
        }
        item = nhr.score_nothing_happens_candidate(row, final_max=10.4)
        self.assertIsNotNone(item)
        self.assertGreater(item["market_overpricing"], 0.8)

    def test_write_history_creates_summary_file(self):
        report = {
            "scanned_snapshots": 10,
            "candidate_days": 1,
            "resolved_candidate_days": 1,
            "resolved_hits": 1,
            "provisional_hits": 0,
            "per_city_hits": {"TEST": 1},
            "history": [
                {
                    "local_date": "2026-04-14",
                    "icao": "TEST",
                    "city": "Test City",
                    "timestamp_utc": "2026-04-14T08:00:00+00:00",
                    "local_time": "11:00",
                    "current_temp": 10.0,
                    "our_forecast": 10.6,
                    "market_implied_temp": 12.1,
                    "final_max": 10.4,
                    "market_overpricing": 1.7,
                    "favorite_label": "12",
                    "favorite_prob": 0.55,
                    "score": 2.1,
                    "hit": True,
                    "classification": "hit",
                    "provisional": False,
                    "final_source": "forecast_history",
                }
            ],
            "top_candidates": [],
        }
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            saved = nhr.write_history(report, path)
            self.assertEqual(saved, path)
            self.assertTrue(path.exists())
            text = path.read_text(encoding="utf-8")
            self.assertIn('"hit_rate": 1.0', text)
            self.assertIn('"city": "Test City"', text)


if __name__ == "__main__":
    unittest.main()
