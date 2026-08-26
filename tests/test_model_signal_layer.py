import unittest

from forecast.project_model_signal import (
    build_model_signal_rows,
    build_model_signal_summary,
    shape_confidence_band_with_model_signal,
)
from evidence.project_temperature_truth import build_temperature_truth_contract_from_parts


class ModelSignalLayerTests(unittest.TestCase):
    def test_agreement_summary_stays_short_and_clear(self):
        summary = build_model_signal_summary(
            {"ecmwf_ifs025": 16.1, "gfs_seamless": 16.4, "icon_seamless": 16.2},
        )

        self.assertEqual(summary["model_agreement"], "agreement")
        self.assertEqual(summary["model_divergence"], "low")
        self.assertEqual(summary["summary_line"], "Модели: в целом согласны.")
        self.assertAlmostEqual(summary["model_spread_c"], 0.3)

    def test_notable_divergence_softens_confidence(self):
        summary = build_model_signal_summary(
            {"ecmwf_ifs025": 15.0, "gfs_seamless": 17.4, "icon_seamless": 18.1},
        )

        self.assertEqual(summary["model_agreement"], "notable_divergence")
        self.assertEqual(summary["summary_line"], "Модели: заметное расхождение, вывод осторожный.")
        self.assertEqual(shape_confidence_band_with_model_signal("high", summary), "medium")
        self.assertEqual(shape_confidence_band_with_model_signal("medium", summary), "low")

    def test_insufficient_models_do_not_force_confidence_drop(self):
        summary = build_model_signal_summary({"ecmwf_ifs025": 15.3})

        self.assertEqual(summary["model_agreement"], "insufficient")
        self.assertEqual(summary["summary_line"], "Модели: данных недостаточно.")
        self.assertEqual(shape_confidence_band_with_model_signal("high", summary), "high")

    def test_non_interference_with_settlement_truth(self):
        before = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=17.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="wu_source_open_day",
            settlement_source_finalized=False,
            current_temp_c=14.0,
            confidence=78,
        )
        _ = build_model_signal_summary(
            {"ecmwf_ifs025": 15.5, "gfs_seamless": 17.8, "icon_seamless": 18.0},
        )
        after = build_temperature_truth_contract_from_parts(
            resolution_mode="wu_daily_history_finalized",
            proxy_max_c=17.0,
            settlement_source_max_c=16.0,
            settlement_source_source="wu_daily_history_summary",
            settlement_source_status="wu_source_open_day",
            settlement_source_finalized=False,
            current_temp_c=14.0,
            confidence=78,
        )

        self.assertEqual(before, after)
        self.assertEqual(after["truth_status"], "blocked_by_source_mismatch")
        self.assertFalse(after["hard_max_alert_allowed"])

    def test_rows_builder_uses_trade_feed_models(self):
        payload = {
            "cities": [
                {
                    "icao": "LLBG",
                    "name": "Tel Aviv",
                    "model_maxes": {"ecmwf_ifs025": 30.1, "gfs_seamless": 29.8, "icon_seamless": 30.0},
                    "model_max_avg": 30.0,
                    "model_range_low_c": 29.8,
                    "model_range_high_c": 30.1,
                    "temperature_truth_contract_status": "market_confirmed",
                    "temperature_truth_status": "settlement_finalized",
                    "temperature_alert_status": "market_confirmed_max",
                    "market_reference_max_c": 30.0,
                    "temperature_truth_max_c": 30.0,
                    "confidence": 78,
                }
            ]
        }

        rows = build_model_signal_rows(payload)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model_agreement"], "agreement")
        self.assertEqual(rows[0]["summary_line"], "Модели: в целом согласны.")


if __name__ == "__main__":
    unittest.main()
