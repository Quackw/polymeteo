import tempfile
import unittest
from pathlib import Path

from evidence.project_parallel_consensus import (
    append_parallel_consensus_history,
    build_parallel_consensus,
    build_parallel_consensus_verification_summary,
    load_parallel_consensus_history,
)


class ParallelConsensusTests(unittest.TestCase):
    def test_tight_model_cluster_has_high_confidence(self):
        info = build_parallel_consensus(
            station="EGLC",
            primary_max=25.1,
            primary_confidence=72,
            model_maxes={
                "ecmwf_ifs025": 25.0,
                "gfs_seamless": 25.2,
                "icon_seamless": 24.9,
            },
        )

        self.assertAlmostEqual(info["consensus_max"], 25.0, places=1)
        self.assertGreaterEqual(info["consensus_confidence"], 80)
        self.assertEqual(info["alignment_with_primary"], "aligned")
        self.assertIn("tight_model_cluster", info["reason_codes"])

    def test_wide_model_spread_lowers_confidence_and_marks_conflict(self):
        info = build_parallel_consensus(
            station="LTFM",
            primary_max=25.0,
            primary_confidence=70,
            model_maxes={
                "ecmwf_ifs025": 22.0,
                "gfs_seamless": 25.0,
                "icon_seamless": 28.0,
            },
        )

        self.assertEqual(info["consensus_quality_flag"], "conflict")
        self.assertLess(info["consensus_confidence"], 70)
        self.assertIn("wide_model_spread", info["reason_codes"])

    def test_observed_day_max_is_a_monotonic_floor(self):
        info = build_parallel_consensus(
            station="LLBG",
            primary_max=22.0,
            model_maxes={
                "ecmwf_ifs025": 20.0,
                "gfs_seamless": 20.2,
                "icon_seamless": 20.1,
            },
            factors={"past_peak": True},
            current_temp=21.0,
            day_max=23.0,
        )

        self.assertEqual(info["consensus_max"], 23.0)
        self.assertIn("actual_max_floor_active", info["reason_codes"])

    def test_dynamic_weights_are_exposed_as_advisory_without_overriding_consensus(self):
        info = build_parallel_consensus(
            station="LLBG",
            primary_max=25.0,
            model_maxes={
                "ecmwf_ifs025": 24.0,
                "gfs_seamless": 28.0,
                "icon_seamless": 24.0,
            },
            model_weights_artifact={
                "stations": {
                    "LLBG": {
                        "weights": {"ecmwf_ifs025": 0.8, "gfs_seamless": 0.1, "icon_seamless": 0.1},
                        "fallback_required": False,
                        "quality_flag": "weighted_consensus_candidate",
                    }
                }
            },
        )

        self.assertIn("dynamic_model_weights_advisory", info["reason_codes"])
        self.assertTrue(info["dynamic_model_weights"]["available"])
        self.assertAlmostEqual(info["dynamic_model_weights"]["dynamic_weighted_consensus"], 24.4, places=1)
        self.assertNotEqual(info["raw_model_consensus"], info["dynamic_model_weights"]["dynamic_weighted_consensus"])

    def test_regime_profile_splits_final_and_intraday_tasks(self):
        info = build_parallel_consensus(
            station="LLBG",
            primary_max=23.0,
            model_maxes={"ecmwf_ifs025": 22.8, "gfs_seamless": 23.0, "icon_seamless": 23.1},
            factors={"past_peak": True, "peak_locked": True},
            day_state_info={"state": "PEAK_LOCKED"},
            current_temp=23.0,
            day_max=23.0,
        )

        tasks = info["forecast_tasks"]
        self.assertLess(tasks["final_max_ensemble"]["confidence"], 99)
        self.assertGreater(tasks["intraday_thermal_ensemble"]["thermal_weight"], 0.5)
        self.assertIn("post_peak_upper_NO", tasks["intraday_thermal_ensemble"]["enabled_shadow_labels"])
        self.assertTrue(info["trade_gate_inputs"]["actual_temp_freshness_required"])

    def test_source_passport_is_exposed_as_advisory_consensus(self):
        info = build_parallel_consensus(
            station="LFPB",
            primary_max=20.0,
            model_maxes={
                "ecmwf_ifs025": 20.0,
                "gfs_seamless": 21.0,
                "arome_france": 20.2,
            },
            factors={"past_peak": True},
        )

        self.assertIn("source_passport_advisory", info["reason_codes"])
        self.assertEqual(info["source_passport"]["region"], "europe")
        self.assertIn("LFPB official station/METAR", info["source_passport_consensus"]["actual_sources"])
        self.assertIsNotNone(info["source_passport_consensus"]["source_passport_weighted_consensus"])
        self.assertEqual(info["trade_gate_inputs"]["actual_source_policy"], "actual_first_then_model_then_market")

    def test_history_append_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "consensus.jsonl"
            row_id = append_parallel_consensus_history(
                {
                    "station": "EGLC",
                    "local_date": "2026-04-28",
                    "forecast_timestamp_utc": "2026-04-28T08:00:00+00:00",
                    "primary_predicted_max": 19.0,
                    "consensus_predicted_max": 18.5,
                    "reason_codes": ["tight_model_cluster"],
                },
                path=path,
            )
            rows = load_parallel_consensus_history(path=path)

        self.assertIn("EGLC", row_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reason_codes"], ["tight_model_cluster"])

    def test_verification_summary_compares_primary_and_consensus(self):
        history_rows = [
            {
                "station": "EGLC",
                "local_date": "2026-04-27",
                "forecast_timestamp_utc": "2026-04-27T08:00:00+00:00",
                "primary_predicted_max": 22.0,
                "consensus_predicted_max": 20.0,
                "consensus_regime": "cloud_limited",
                "consensus_spread": 1.2,
            },
            {
                "station": "EGLC",
                "local_date": "2026-04-28",
                "forecast_timestamp_utc": "2026-04-28T08:00:00+00:00",
                "primary_predicted_max": 18.0,
                "consensus_predicted_max": 20.0,
                "consensus_regime": "standard_warming",
                "consensus_spread": 0.5,
            },
        ]
        source_rows = [
            {"icao": "EGLC", "date_local": "2026-04-27", "actual_daymax": 20.2},
            {"icao": "EGLC", "date_local": "2026-04-28", "actual_daymax": 18.1},
        ]

        summary = build_parallel_consensus_verification_summary(
            history_rows=history_rows,
            source_rows=source_rows,
        )

        self.assertEqual(summary["overall"]["sample_size"], 2)
        self.assertEqual(summary["overall"]["consensus_win_rate"], 0.5)
        self.assertEqual(summary["overall"]["primary_win_rate"], 0.5)
        self.assertIn("EGLC", summary["by_station"])


if __name__ == "__main__":
    unittest.main()
