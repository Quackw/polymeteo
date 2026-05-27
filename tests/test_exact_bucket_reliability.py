import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_exact_bucket_reliability import (  # noqa: E402
    bucket_delta,
    city_metric_map,
    exact_metrics,
    forecast_bucket_delta,
    is_resolved_exact,
    is_strict_truth,
    market_odds,
    model_bucket_delta,
    probability_band,
    round_half_up,
    run_exact_bucket_reliability,
    upper_neighbor_traps,
)


class ExactBucketReliabilityTests(unittest.TestCase):
    def test_probability_and_rounding_helpers_are_stable(self):
        self.assertEqual(probability_band(None), "unknown")
        self.assertEqual(probability_band(0.049), "<5%")
        self.assertEqual(probability_band(0.05), "5-20%")
        self.assertEqual(probability_band(0.40), "40-60%")
        self.assertEqual(probability_band(0.95), "95%+")

        self.assertEqual(round_half_up(26.4), 26)
        self.assertEqual(round_half_up(26.5), 27)
        self.assertEqual(round_half_up(26.6), 27)

    def test_strict_truth_and_market_odds_parsing(self):
        row = {
            "market_contract_operator": "exact",
            "contract_hit_int": 1,
            "truth_bucket": 25,
            "market_contract_bucket_c": 25,
            "truth_status": "direct_observation",
            "market_odds_json": '{"25":0.91,"26°C":0.08,"≥27":0.01}',
        }
        self.assertTrue(is_strict_truth(row))
        self.assertTrue(is_resolved_exact(row, strict_only=True))
        self.assertEqual(market_odds(row), {"25": 0.91, "26": 0.08, "≥27": 0.01})

        weak = dict(row)
        weak["truth_status"] = "proxy_only_open_day"
        weak["truth_contract_status"] = "display_only"
        weak["temperature_decision_ladder"] = "candidate"
        weak["resolution_status"] = "forecast_only_resolution_pending"
        self.assertFalse(is_resolved_exact(weak, strict_only=True))
        self.assertTrue(is_resolved_exact(weak, strict_only=False))

    def test_delta_and_trap_metrics(self):
        rows = [
            {
                "market_contract_operator": "exact",
                "contract_hit_int": 1,
                "truth_bucket": 25,
                "market_contract_bucket_c": 25,
                "market_predicted_contract_price": 0.9,
                "forecast_final_max_c": 25.2,
                "model_avg_c": 25.1,
            },
            {
                "market_contract_operator": "exact",
                "contract_hit_int": 0,
                "truth_bucket": 25,
                "market_contract_bucket_c": 26,
                "market_predicted_contract_price": 0.38,
                "forecast_final_max_c": 26.1,
                "model_avg_c": 26.2,
                "decision": "BUY",
            },
        ]
        self.assertEqual(bucket_delta(rows[1]), 1)
        self.assertEqual(forecast_bucket_delta(rows[1]), 1)
        self.assertEqual(model_bucket_delta(rows[1]), 1)
        metrics = exact_metrics(rows)
        self.assertEqual(metrics["n"], 2)
        self.assertAlmostEqual(metrics["hit_rate"], 0.5)
        self.assertAlmostEqual(metrics["upper_neighbor_trap_rate"], 0.5)
        self.assertAlmostEqual(metrics["tradable_upper_neighbor_trap_rate"], 0.5)
        self.assertEqual(metrics["buy_upper_trap_count"], 1)
        traps = upper_neighbor_traps(rows)
        self.assertEqual(len(traps), 1)
        self.assertEqual(traps[0]["upper_bucket"], 26.0)

    def test_run_writes_report_csv_and_json(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            input_path = tmp / "features.jsonl"
            input_path.write_text(
                "\n".join(
                    [
                        '{"market_contract_operator":"exact","contract_hit_int":1,"truth_bucket":25,"market_contract_bucket_c":25,"truth_status":"direct_observation","market_predicted_contract_price":0.9,"icao":"ZSPD"}',
                        '{"market_contract_operator":"exact","contract_hit_int":0,"truth_bucket":25,"market_contract_bucket_c":26,"truth_status":"direct_observation","market_predicted_contract_price":0.38,"icao":"ZSPD","decision":"BUY"}',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            result = run_exact_bucket_reliability(
                input_path=input_path,
                report_path=tmp / "report.md",
                csv_path=tmp / "metrics.csv",
                json_path=tmp / "latest.json",
            )
            self.assertEqual(result["strict_exact_rows"], 2)
            self.assertIn("ZSPD", result["strict_city_metrics"])
            self.assertEqual(result["strict_city_metrics"]["ZSPD"]["n"], 2)
            self.assertTrue((tmp / "report.md").exists())
            self.assertTrue((tmp / "metrics.csv").exists())
            self.assertTrue((tmp / "latest.json").exists())

    def test_city_metric_map_keeps_city_rows_only(self):
        rows = [
            {"scope": "strict", "segment": "overall", "segment_value": "all", "n": 10},
            {"scope": "strict", "segment": "city", "segment_value": "zspd", "n": 2, "hit_rate": 0.5},
            {"scope": "all_resolved", "segment": "city", "segment_value": "RJTT", "n": 3, "hit_rate": 0.66},
        ]
        self.assertEqual(city_metric_map(rows), {"ZSPD": {"n": 2, "hit_rate": 0.5, "avg_price": None, "upper_neighbor_trap_rate": None, "tradable_upper_neighbor_trap_rate": None, "forecast_above_truth_rate": None, "model_above_truth_rate": None, "buy_upper_trap_count": None}})
        self.assertEqual(city_metric_map(rows, scope="all_resolved")["RJTT"]["n"], 3)


if __name__ == "__main__":
    unittest.main()
