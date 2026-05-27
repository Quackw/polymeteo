import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from evidence.project_model_weighting_engine import (
    build_model_weights_artifact,
    inverse_error_weights_from_mae,
    recalculate_model_weights,
)


AS_OF = datetime(2026, 4, 30, 12, 0, tzinfo=timezone.utc)


def _iso(days_ago: int) -> str:
    return (AS_OF - timedelta(days=days_ago)).isoformat()


def _date(days_ago: int) -> str:
    return (AS_OF - timedelta(days=days_ago)).date().isoformat()


class ModelWeightingEngineTests(unittest.TestCase):
    def test_inverse_error_weighting_formula_uses_power_two(self):
        weights = inverse_error_weights_from_mae(
            {"ecmwf_ifs025": 1.0, "gfs_seamless": 2.0},
            power=2.0,
            mae_floor_c=0.35,
        )

        self.assertAlmostEqual(weights["ecmwf_ifs025"], 0.8, places=6)
        self.assertAlmostEqual(weights["gfs_seamless"], 0.2, places=6)
        self.assertAlmostEqual(sum(weights.values()), 1.0, places=6)

    def test_recalculate_model_weights_saves_json_artifact(self):
        rows = []
        for days_ago in range(10):
            rows.append(
                {
                    "icao": "LLBG",
                    "date_local": _date(days_ago),
                    "issued_at_utc": _iso(days_ago),
                    "model_errors": {
                        "ecmwf_ifs025": 0.7,
                        "gfs_seamless": 1.4,
                    },
                }
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "model_weights.json"

            artifact = recalculate_model_weights(rows, output_path=output_path, as_of=AS_OF)
            saved = json.loads(output_path.read_text(encoding="utf-8"))

        station = saved["stations"]["LLBG"]
        self.assertEqual(artifact["output_path"], str(output_path))
        self.assertEqual(saved["version"], "v1")
        self.assertEqual(saved["active_window_days"], 30)
        self.assertFalse(station["fallback_required"])
        self.assertAlmostEqual(sum(station["weights"].values()), 1.0, places=6)
        self.assertGreater(station["weights"]["ecmwf_ifs025"], station["weights"]["gfs_seamless"])

    def test_thirty_day_stable_model_dominates_one_day_newcomer(self):
        rows = []
        for days_ago in range(30):
            rows.append(
                {
                    "icao": "LTFM",
                    "date_local": _date(days_ago),
                    "issued_at_utc": _iso(days_ago),
                    "model_errors": {"stable_icon": 0.6},
                }
            )
        rows.append(
            {
                "icao": "LTFM",
                "date_local": _date(0),
                "issued_at_utc": _iso(0),
                "model_errors": {"new_perfect_model": 0.0},
            }
        )

        artifact = recalculate_model_weights(rows, as_of=AS_OF, write=False)
        station = artifact["stations"]["LTFM"]

        self.assertFalse(station["fallback_required"])
        self.assertGreater(station["weights"]["stable_icon"], 0.7)
        self.assertLess(station["weights"]["new_perfect_model"], 0.3)
        self.assertAlmostEqual(sum(station["weights"].values()), 1.0, places=6)

    def test_all_bad_model_statistics_mark_station_for_fallback(self):
        rows = []
        for days_ago in range(6):
            rows.append(
                {
                    "icao": "UUWW",
                    "date_local": _date(days_ago),
                    "issued_at_utc": _iso(days_ago),
                    "model_errors": {
                        "gfs_seamless": 8.0,
                        "icon_seamless": 7.0,
                    },
                }
            )

        artifact = recalculate_model_weights(rows, as_of=AS_OF, write=False)
        station = artifact["stations"]["UUWW"]

        self.assertTrue(station["fallback_required"])
        self.assertEqual(station["quality_flag"], "fallback_primary_backup")
        self.assertIn("all_models_bad_stats", station["reason_codes"])
        self.assertAlmostEqual(sum(station["weights"].values()), 1.0, places=6)

    def test_rows_without_model_history_create_empty_safe_artifact(self):
        rows = [
            {
                "icao": "LLBG",
                "date_local": _date(0),
                "issued_at_utc": _iso(0),
                "actual_daymax": 26.0,
                "issued_forecast_max": 27.0,
                "tmax_absolute_error": 1.0,
            }
        ]

        artifact = recalculate_model_weights(rows, as_of=AS_OF, write=False)

        self.assertEqual(artifact["station_count"], 0)
        self.assertEqual(artifact["stations"], {})

    def test_build_artifact_falls_back_to_available_window(self):
        summary = {
            "as_of_utc": AS_OF.isoformat(),
            "windows": {
                "14": {
                    "LLBG": {
                        "fallback_required": False,
                        "reason_codes": [],
                        "models": {
                            "gfs_seamless": {"smoothed_mae_c": 1.0},
                            "icon_seamless": {"smoothed_mae_c": 2.0},
                        },
                    }
                }
            },
        }

        artifact = build_model_weights_artifact(summary, active_window_days=30)
        station = artifact["stations"]["LLBG"]

        self.assertEqual(station["active_window_days"], 30)
        self.assertAlmostEqual(station["weights"]["gfs_seamless"], 0.8, places=6)
        self.assertAlmostEqual(station["weights"]["icon_seamless"], 0.2, places=6)


if __name__ == "__main__":
    unittest.main()
