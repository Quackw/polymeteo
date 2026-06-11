import sys
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_temperature_calibration_backtest import (  # noqa: E402
    CalibrationProfile,
    apply_confidence_variant,
    apply_temperature_variant,
    build_acceptance_gate,
    build_intervention_specs,
    build_walk_forward_splits,
    fit_station_bias_corrections,
    format_percent,
    row_risk_score,
    select_signal_for_variant,
)


class TemperatureCalibrationBacktestTests(unittest.TestCase):
    def test_fit_station_bias_corrections_requires_history_and_negative_bias(self):
        rows = [
            {"icao": "LTAC", "forecast_error": -0.6, "error": -0.6},
            {"icao": "LTAC", "forecast_error": -0.4, "error": -0.4},
            {"icao": "LTAC", "forecast_error": -0.5, "error": -0.5},
            {"icao": "RJTT", "forecast_error": -0.8, "error": -0.8},
            {"icao": "RJTT", "forecast_error": 0.1, "error": 0.1},
        ]
        corrections = fit_station_bias_corrections(rows)
        self.assertIn("LTAC", corrections)
        self.assertGreater(corrections["LTAC"], 0.0)
        self.assertNotIn("RJTT", corrections)

    def test_confidence_cap_only_hits_miscalibrated_high_confidence(self):
        profile = CalibrationProfile(
            overall_bias=-0.4,
            station_corrections={},
            high_confidence_miscalibrated=True,
            train_rows=10,
            train_days=3,
        )
        risky_row = {
            "confidence": 82,
            "forecast_vs_model_avg": 1.2,
            "boundary_risk_status": "high",
            "nowcast_status": "high",
            "consensus_status": "local_hotspot",
            "freshness_bucket": "aging",
            "peak_regime": "past_peak_or_locked",
        }
        adjusted, bucket = apply_confidence_variant(risky_row, "confidence_cap", profile)
        self.assertEqual(adjusted, 64.0)
        self.assertEqual(bucket, "55-64")

        safe_row = dict(risky_row, confidence=62, boundary_risk_status="low", nowcast_status="low", freshness_bucket="fresh")
        adjusted_safe, bucket_safe = apply_confidence_variant(safe_row, "confidence_cap", profile)
        self.assertEqual(adjusted_safe, 62.0)
        self.assertEqual(bucket_safe, "55-64")

    def test_anti_overforecast_penalty_lowers_risky_prediction_but_respects_floor(self):
        profile = CalibrationProfile(
            overall_bias=-0.5,
            station_corrections={},
            high_confidence_miscalibrated=False,
            train_rows=12,
            train_days=4,
        )
        row = {
            "predictedmax": 24.5,
            "confidence": 80,
            "forecast_vs_model_avg": 1.4,
            "boundary_risk_status": "high",
            "nowcast_status": "high",
            "consensus_status": "local_hotspot",
            "freshness_bucket": "aging",
            "peak_regime": "past_peak_or_locked",
            "observed_floor": 24.1,
            "forecast_headroom": 2.3,
            "model_avg": 23.1,
            "metar_temp": 24.0,
        }
        adjusted = apply_temperature_variant(row, "anti_overforecast_penalty", profile)
        self.assertLess(adjusted, 24.5)
        self.assertGreaterEqual(adjusted, 24.1)
        self.assertGreaterEqual(row_risk_score(row), 2)

    def test_baseline_variant_does_not_apply_floor_clamp(self):
        profile = CalibrationProfile(
            overall_bias=-0.4,
            station_corrections={},
            high_confidence_miscalibrated=False,
            train_rows=8,
            train_days=2,
        )
        row = {
            "predictedmax": 19.8,
            "observed_floor": 20.4,
            "forecast_vs_model_avg": 0.1,
            "boundary_risk_status": "low",
            "nowcast_status": "low",
            "consensus_status": "soft_confirmed",
            "freshness_bucket": "fresh",
            "peak_regime": "pre_peak",
        }
        self.assertEqual(apply_temperature_variant(row, "baseline", profile), 19.8)

    def test_best_to_last_prefers_last_contract(self):
        row = {
            "best_signal_contract": "24",
            "best_signal_edge_pct": 0.14,
            "last_signal_contract": "23",
            "last_signal_edge_pct": 0.08,
        }
        contract, edge, source = select_signal_for_variant(row, "best_to_last")
        self.assertEqual(contract, "23")
        self.assertAlmostEqual(edge, 0.08, places=6)
        self.assertEqual(source, "last")

    def test_walk_forward_uses_only_prior_dates(self):
        rows = [
            {"localdate": "2026-04-13", "icao": "LTAC"},
            {"localdate": "2026-04-14", "icao": "LTAC"},
            {"localdate": "2026-04-15", "icao": "LTAC"},
            {"localdate": "2026-04-16", "icao": "LTAC"},
        ]
        splits = build_walk_forward_splits(rows, min_train_days=2)
        self.assertEqual(len(splits), 2)
        train_rows, eval_rows, eval_date = splits[0]
        self.assertEqual(eval_date, "2026-04-15")
        self.assertEqual({row["localdate"] for row in train_rows}, {"2026-04-13", "2026-04-14"})
        self.assertEqual({row["localdate"] for row in eval_rows}, {"2026-04-15"})

    def test_acceptance_gate_fails_when_contract_hit_guard_breaks(self):
        baseline_rows = [
            {
                "icao": "LTAC",
                "forecast_error": -0.4,
                "error": -0.4,
                "contract_hit": True,
                "confidence_bucket_adjusted": "75+",
                "selected_signal_hit": False,
                "selected_signal_edge_pct": 0.05,
            },
            {
                "icao": "LTAC",
                "forecast_error": 0.1,
                "error": 0.1,
                "contract_hit": True,
                "confidence_bucket_adjusted": "55-64",
                "selected_signal_hit": True,
                "selected_signal_edge_pct": 0.06,
            },
            {
                "icao": "LTFM",
                "forecast_error": -0.2,
                "error": -0.2,
                "contract_hit": True,
                "confidence_bucket_adjusted": "55-64",
                "selected_signal_hit": False,
                "selected_signal_edge_pct": 0.04,
            },
        ]
        variant_rows = [
            {
                "icao": "LTAC",
                "forecast_error": -0.2,
                "error": -0.2,
                "contract_hit": False,
                "confidence_bucket_adjusted": "75+",
                "selected_signal_hit": False,
                "selected_signal_edge_pct": 0.05,
            },
            {
                "icao": "LTAC",
                "forecast_error": 0.0,
                "error": 0.0,
                "contract_hit": False,
                "confidence_bucket_adjusted": "55-64",
                "selected_signal_hit": True,
                "selected_signal_edge_pct": 0.06,
            },
            {
                "icao": "LTFM",
                "forecast_error": -0.1,
                "error": -0.1,
                "contract_hit": False,
                "confidence_bucket_adjusted": "55-64",
                "selected_signal_hit": False,
                "selected_signal_edge_pct": 0.04,
            },
        ]
        gate = build_acceptance_gate(
            variant="anti_overforecast_penalty",
            baseline_metrics={"bias": -0.2, "overforecast_share": 2 / 3, "contract_hit_rate": 1.0},
            variant_metrics={"bias": -0.1, "overforecast_share": 1 / 3, "contract_hit_rate": 0.0},
            baseline_rows=baseline_rows,
            variant_rows=variant_rows,
        )
        self.assertFalse(gate["accepted_candidate"])
        self.assertFalse(gate["contract_hit_guard"])
        self.assertIn("contract_hit_guard_failed", gate["gate_reason"])

    def test_report_helpers_remain_available_from_backtest_module(self):
        specs = build_intervention_specs()
        self.assertTrue(specs)
        self.assertEqual(specs[0]["variant"], "anti_overforecast_penalty")
        self.assertEqual(format_percent(0.125), "12.5")


if __name__ == "__main__":
    unittest.main()
