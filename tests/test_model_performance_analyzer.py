import unittest
from datetime import datetime, timedelta, timezone

from evidence.project_model_performance_analyzer import (
    analyze_model_performance,
    extract_model_error_observations,
)


AS_OF = datetime(2026, 4, 30, 12, 0, tzinfo=timezone.utc)


def _iso(days_ago: int) -> str:
    return (AS_OF - timedelta(days=days_ago)).isoformat()


def _date(days_ago: int) -> str:
    return (AS_OF - timedelta(days=days_ago)).date().isoformat()


class ModelPerformanceAnalyzerTests(unittest.TestCase):
    def test_extracts_errors_from_model_predictions(self):
        row = {
            "icao": "LLBG",
            "date_local": "2026-04-30",
            "issued_at_utc": AS_OF.isoformat(),
            "actual_daymax": 21.0,
            "model_predictions": {
                "GFS Seamless": 20.0,
                "ecmwf-ifs025": 21.5,
            },
        }

        observations = extract_model_error_observations(row)
        by_model = {obs.model_family: obs for obs in observations}

        self.assertEqual(set(by_model), {"gfs_seamless", "ecmwf_ifs025"})
        self.assertEqual(by_model["gfs_seamless"].abs_error_c, 1.0)
        self.assertEqual(by_model["ecmwf_ifs025"].abs_error_c, 0.5)

    def test_extracts_errors_from_models_performance_rows(self):
        row = {
            "icao": "LLBG",
            "date_local": "2026-04-30",
            "issued_at_utc": AS_OF.isoformat(),
            "actual_daymax": 21.0,
            "models_performance": {
                "ECMWF": {"max": 21.5, "err": 0.5, "weight_at_time": None},
                "ICON Seamless": {"max": 21.0, "err": 0.0, "weight_at_time": None},
                "bad_model": {"max": None, "err": None, "weight_at_time": None},
            },
        }

        observations = extract_model_error_observations(row)
        by_model = {obs.model_family: obs for obs in observations}

        self.assertEqual(set(by_model), {"ecmwf", "icon_seamless"})
        self.assertEqual(by_model["ecmwf"].abs_error_c, 0.5)
        self.assertEqual(by_model["ecmwf"].forecast_max_c, 21.5)
        self.assertEqual(by_model["icon_seamless"].abs_error_c, 0.0)
        self.assertEqual(by_model["icon_seamless"].forecast_max_c, 21.0)

    def test_skips_rows_without_model_level_history(self):
        row = {
            "icao": "LLBG",
            "date_local": "2026-04-30",
            "issued_at_utc": AS_OF.isoformat(),
            "actual_daymax": 21.0,
            "issued_forecast_max": 22.0,
            "tmax_absolute_error": 1.0,
        }

        self.assertEqual(extract_model_error_observations(row), [])

    def test_recency_weighted_mae_prefers_recent_errors(self):
        rows = [
            {
                "icao": "LLBG",
                "date_local": _date(13),
                "issued_at_utc": _iso(13),
                "model_errors": {"gfs_seamless": 4.0},
            },
            {
                "icao": "LLBG",
                "date_local": _date(0),
                "issued_at_utc": _iso(0),
                "model_errors": {"gfs_seamless": 0.5},
            },
        ]

        summary = analyze_model_performance(rows, as_of=AS_OF, windows_days=(14,))
        metric = summary["windows"]["14"]["LLBG"]["models"]["gfs_seamless"]

        self.assertAlmostEqual(metric["mae_c"], 2.25, places=6)
        self.assertLess(metric["recency_weighted_mae_c"], metric["mae_c"])
        self.assertLess(metric["recency_weighted_mae_c"], 1.5)

    def test_one_day_perfect_history_stays_close_to_prior_weight(self):
        rows = [
            {
                "icao": "LLBG",
                "date_local": _date(0),
                "issued_at_utc": _iso(0),
                "model_errors": {
                    "new_perfect_model": 0.0,
                    "prior_like_model": 2.0,
                },
            }
        ]

        summary = analyze_model_performance(rows, as_of=AS_OF, windows_days=(14,))
        city = summary["windows"]["14"]["LLBG"]
        new_metric = city["models"]["new_perfect_model"]
        weights = city["preview_weights"]

        self.assertGreater(new_metric["smoothed_mae_c"], 1.5)
        self.assertLess(weights["new_perfect_model"], 0.7)
        self.assertGreater(weights["new_perfect_model"], weights["prior_like_model"])
        self.assertIn("contains_low_sample_models", city["reason_codes"])

    def test_thirty_day_stable_history_dominates_newcomer(self):
        rows = []
        for days_ago in range(30):
            rows.append(
                {
                    "icao": "LLBG",
                    "date_local": _date(days_ago),
                    "issued_at_utc": _iso(days_ago),
                    "model_errors": {"stable_ecmwf": 0.6},
                }
            )
        rows.append(
            {
                "icao": "LLBG",
                "date_local": _date(0),
                "issued_at_utc": _iso(0),
                "model_errors": {"new_perfect_model": 0.0},
            }
        )

        summary = analyze_model_performance(rows, as_of=AS_OF, windows_days=(30,))
        city = summary["windows"]["30"]["LLBG"]
        weights = city["preview_weights"]

        self.assertFalse(city["fallback_required"])
        self.assertGreater(city["models"]["stable_ecmwf"]["effective_sample_size"], 10.0)
        self.assertGreater(weights["stable_ecmwf"], 0.7)
        self.assertLess(weights["new_perfect_model"], 0.3)

    def test_all_models_bad_stats_marks_fallback_required(self):
        rows = []
        for days_ago in range(5):
            rows.append(
                {
                    "icao": "UUWW",
                    "date_local": _date(days_ago),
                    "issued_at_utc": _iso(days_ago),
                    "model_errors": {
                        "gfs_seamless": 8.0,
                        "icon_seamless": 7.5,
                    },
                }
            )

        summary = analyze_model_performance(rows, as_of=AS_OF, windows_days=(14,))
        city = summary["windows"]["14"]["UUWW"]

        self.assertTrue(city["fallback_required"])
        self.assertEqual(city["quality_flag"], "fallback_primary_backup")
        self.assertIn("all_models_bad_stats", city["reason_codes"])
        self.assertAlmostEqual(sum(city["preview_weights"].values()), 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
