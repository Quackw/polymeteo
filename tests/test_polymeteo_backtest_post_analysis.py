import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import (  # noqa: E402
    compute_metrics,
    confidence_bucket,
    join_station_day_data,
    model_range_bucket,
    numeric_model_spread,
    outcome_label_for_temp,
    select_last_snapshot_by_station_day,
)


class BacktestPostAnalysisTests(unittest.TestCase):
    def test_outcome_label_for_temp_matches_internal_rounding(self):
        thresholds = [2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5]
        self.assertEqual(outcome_label_for_temp(1.6, thresholds), "≤2")
        self.assertEqual(outcome_label_for_temp(7.4, thresholds), "7")
        self.assertEqual(outcome_label_for_temp(11.6, thresholds), "≥12")

    def test_bucket_helpers_are_stable(self):
        self.assertEqual(confidence_bucket(None), "unknown")
        self.assertEqual(confidence_bucket(50), "<55")
        self.assertEqual(confidence_bucket(62), "55-64")
        self.assertEqual(confidence_bucket(70), "65-74")
        self.assertEqual(confidence_bucket(80), "75+")

        self.assertEqual(model_range_bucket(None), "unknown")
        self.assertEqual(model_range_bucket(0.8), "narrow_<=1.0")
        self.assertEqual(model_range_bucket(1.6), "medium_1.0_2.0")
        self.assertEqual(model_range_bucket(2.6), "wide_>2.0")
        self.assertAlmostEqual(numeric_model_spread([11.5, 14.2]), 2.7, places=6)

    def test_select_last_snapshot_by_station_day_keeps_latest_timestamp(self):
        rows = [
            {"icao": "UUWW", "localdate": "2026-04-17", "timestamp_utc": "2026-04-17T10:00:00+00:00"},
            {"icao": "UUWW", "localdate": "2026-04-17", "timestamp_utc": "2026-04-17T12:00:00+00:00"},
            {"icao": "RJTT", "localdate": "2026-04-17", "timestamp_utc": "2026-04-17T09:00:00+00:00"},
        ]
        latest = select_last_snapshot_by_station_day(rows)
        self.assertEqual(latest[("UUWW", "2026-04-17")]["timestamp_utc"], "2026-04-17T12:00:00+00:00")
        self.assertEqual(latest[("RJTT", "2026-04-17")]["timestamp_utc"], "2026-04-17T09:00:00+00:00")

    def test_join_station_day_data_uses_last_snapshot_and_daily_closeout(self):
        snapshots = [
            {
                "timestamp_utc": "2026-04-17T10:00:00+00:00",
                "localdate": "2026-04-17",
                "icao": "UUWW",
                "city": "Moscow",
                "metar_temp": 8.0,
                "metar_age_min": 10.0,
                "forecast_finalmax": 9.5,
                "confidence": 62.0,
                "locked": False,
                "safetystatus": "ok",
                "safetypriority": 0,
                "model_range": 0.9,
                "decision": "WAIT",
                "decisionreason": "ранний день",
                "decisionscore": 0.0,
                "edgepct": 0.03,
                "contractlabel": None,
                "consensusstatus": "soft_confirmed",
                "consensusscore": 0.8,
                "nowcaststatus": "low",
                "boundaryriskstatus": "low",
                "daystate": "BUILDING",
                "daystatebias": "neutral",
                "lastsignal": "{}",
                "bestsignal": "{}",
                "last_signal_contract": None,
                "last_signal_decision": "WAIT",
                "last_signal_edge_pct": 0.03,
                "best_signal_contract": None,
                "best_signal_decision": "WAIT",
                "best_signal_edge_pct": 0.03,
            },
            {
                "timestamp_utc": "2026-04-17T18:00:00+00:00",
                "localdate": "2026-04-17",
                "icao": "UUWW",
                "city": "Moscow",
                "metar_temp": 9.0,
                "metar_age_min": 12.0,
                "forecast_finalmax": 9.7,
                "confidence": 75.0,
                "locked": True,
                "safetystatus": "caution",
                "safetypriority": 1,
                "model_range": 0.7,
                "decision": "BUY",
                "decisionreason": "перевес на верхний контракт",
                "decisionscore": 0.22,
                "edgepct": 0.12,
                "contractlabel": "10",
                "consensusstatus": "soft_confirmed",
                "consensusscore": 0.9,
                "nowcaststatus": "low",
                "boundaryriskstatus": "low",
                "daystate": "PEAK_LOCKED",
                "daystatebias": "upside",
                "lastsignal": "{}",
                "bestsignal": "{}",
                "last_signal_contract": "10",
                "last_signal_decision": "BUY",
                "last_signal_edge_pct": 0.12,
                "best_signal_contract": "10",
                "best_signal_decision": "BUY",
                "best_signal_edge_pct": 0.14,
            },
        ]
        daily = [
            {
                "icao": "UUWW",
                "city": "Moscow",
                "localdate": "2026-04-17",
                "realmax": 10.0,
                "predictedmax": 9.7,
                "error": 0.3,
                "confidence_daily": 75.0,
                "model_range_daily": 0.7,
                "decision_final_log": None,
                "decision_reason": None,
                "decision_score_final_log": None,
                "edge_pct_final_log": None,
                "contract_label_final_log": None,
                "boundary_margin": 0.7,
                "boundary_risk_status_final": "low",
                "boundary_risk_score_final": 0.1,
                "boundary_risk_summary": "safe",
                "anomaly_rarity": None,
                "consensus_status_final": "soft_confirmed",
                "consensus_score_final": 0.9,
                "consensus_delta_final": 0.2,
                "nowcast_status_final": "low",
                "nowcast_score_final": 0.2,
                "day_state_final": "PEAK_LOCKED",
                "day_state_bias_final": "upside",
                "last_signal_contract_final": "10",
                "last_signal_decision_final": "BUY",
                "last_signal_edge_pct_final": 0.12,
                "last_signal_reason": "верхний хвост",
                "best_signal_contract_final": "10",
                "best_signal_decision_final": "BUY",
                "best_signal_edge_pct_final": 0.14,
                "best_signal_reason": "сильный верхний контракт",
                "cloud_cover": 20.0,
                "humidity": 55.0,
                "predicted_contract_actual_schema": "10",
                "actual_contract": "10",
                "verdict_final_log": None,
            }
        ]
        intraday_joined, station_days = join_station_day_data(snapshots, daily)
        self.assertEqual(len(intraday_joined), 2)
        self.assertEqual(len(station_days), 1)
        day = station_days[0]
        self.assertEqual(day["decision_final"], "BUY")
        self.assertEqual(day["decision_source"], "last_snapshot")
        self.assertTrue(day["contract_hit"])
        self.assertEqual(day["confidence_bucket"], "75+")
        self.assertEqual(day["verdict"], "good")

    def test_compute_metrics_returns_core_quality_numbers(self):
        rows = [
            {"error": 0.5, "contract_hit": True, "decision_final": "BUY", "verdict": "good"},
            {"error": -1.5, "contract_hit": False, "decision_final": "BUY", "verdict": "bad"},
            {"error": 0.0, "contract_hit": True, "decision_final": "NO_TRADE", "verdict": "good"},
        ]
        metrics = compute_metrics(rows)
        self.assertEqual(metrics["n"], 3)
        self.assertAlmostEqual(metrics["mae"], (0.5 + 1.5 + 0.0) / 3, places=6)
        self.assertAlmostEqual(metrics["bias"], (-1.0) / 3, places=6)
        self.assertAlmostEqual(metrics["contract_hit_rate"], 2 / 3, places=6)
        self.assertAlmostEqual(metrics["buy_accuracy"], 0.5, places=6)
        self.assertAlmostEqual(metrics["no_trade_accuracy"], 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
