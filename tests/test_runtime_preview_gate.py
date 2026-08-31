import csv
import tempfile
import unittest
from pathlib import Path

from gates.project_runtime_preview_gate import (
    CURRENT_FIELDNAMES,
    HISTORY_FIELDNAMES,
    _append_preview_gate_history,
    render_preview_gate_stats,
    write_runtime_preview_gate_outputs,
)


class RuntimePreviewGateTests(unittest.TestCase):
    def test_write_runtime_preview_gate_outputs_allows_preview_when_gates_align(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)

            (analysis_dir / "current_positioning_matrix.csv").write_text(
                "icao,city,nightly_zone,decision,confidence,freshness_band,edge_profile,signal_led_days,market_led_days,five_minute_reprice_windows,late_day_bias,day_state,live_window_status,timing_status,peak_timing_error_h,ops_tag,evidence_state,latest_verification_quality,market_window_band\n"
                "EGLC,London,amber,WAIT,78,fresh,signal_led_candidate,2,1,4,open,MORNING_BUILD,open_now,stable,2.5,watch,verified,B,open\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,zone,actionability,latest_market_verdict,ops_tag,evidence_state,latest_verification_quality,timing_status\n"
                "EGLC,London,amber,watch_only,signal-led move,watch,verified,B,stable\n",
                encoding="utf-8",
            )
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n"
                "blocked,stage_verdict,False,guarded_live,blocked,all criteria must pass\n"
                "blocked,stage_verdict,False,broader_live,blocked,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "source_city_reliability.csv").write_text(
                "icao,weak_sample_flag\nEGLC,False\n",
                encoding="utf-8",
            )
            (runtime_dir / "polymeteo_minute_state.json").write_text(
                """
                {
                  "sources": {
                    "metar_pipeline": {"status": "fresh", "health_state": "healthy", "current_mode": "noaa_primary"},
                    "odds": {"status": "failed", "health_state": "down"}
                  },
                  "issues": {
                    "listener_stale": false,
                    "stale_sources": [],
                    "stale_cities": []
                  }
                }
                """,
                encoding="utf-8",
            )

            result = write_runtime_preview_gate_outputs(
                stations={"EGLC": {"name": "London"}},
                state={
                    "EGLC": {
                        "confidence": 78,
                        "last_decision_info": {"decision": "WAIT", "reason": "monitor"},
                        "last_edge_info": {"contract_label": ">=18", "edge_pct": 0.08},
                        "last_signal_snapshot": {"timestamp_utc": "09:42", "decision": "WAIT", "confidence": 78},
                    }
                },
                repo_root=repo_root,
            )

            row = result["rows_by_icao"]["EGLC"]
            self.assertEqual(row["preview_verdict"], "allow_preview")
            self.assertEqual(row["preview_status"], "preview_candidate")
            self.assertEqual(row["preview_cycles_in_state"], 1)
            self.assertEqual(row["confidence_threshold"], 68.0)
            self.assertTrue(Path(result["log_path"]).exists())
            self.assertTrue(Path(result["history_path"]).exists())
            self.assertTrue(Path(result["timeline_path"]).exists())
            self.assertTrue(Path(result["timeline_report_path"]).exists())
            self.assertTrue(Path(result["stats_path"]).exists())
            self.assertTrue(Path(result["subset_csv_path"]).exists())
            self.assertTrue(Path(result["subset_report_path"]).exists())
            self.assertTrue(Path(result["report_path"]).exists())

    def test_write_runtime_preview_gate_outputs_blocks_without_policy_rows(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "reports" / "analysis").mkdir(parents=True)
            (repo_root / "runtime").mkdir(parents=True)
            result = write_runtime_preview_gate_outputs(
                stations={"UUWW": {"name": "Moscow"}},
                state={
                    "UUWW": {
                        "last_decision_info": {"decision": "BUY", "reason": "edge"},
                        "last_edge_info": {"contract_label": ">=12", "edge_pct": 0.14},
                        "last_signal_snapshot": {"timestamp_utc": "07:15", "decision": "BUY", "confidence": 83},
                    }
                },
                repo_root=repo_root,
            )
            row = result["rows_by_icao"]["UUWW"]
            self.assertEqual(row["preview_verdict"], "block_preview")
            self.assertIn("policy rows are missing", row["blocking_reason"])

    def test_write_runtime_preview_gate_does_not_overwrite_with_empty_startup_state(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            analysis_dir.mkdir(parents=True)
            with (analysis_dir / "preview_gate_log.csv").open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=CURRENT_FIELDNAMES)
                writer.writeheader()
                writer.writerow(
                    {
                        "icao": "UUWW",
                        "city": "Moscow",
                        "decision": "BUY",
                        "preview_verdict": "block_preview",
                        "preview_status": "blocked",
                        "blocking_gates": "policy_missing",
                        "blocking_reason": "preview gate blocked: nightly policy rows are missing for this city",
                    }
                )

            result = write_runtime_preview_gate_outputs(
                stations={"UUWW": {"name": "Moscow"}},
                state={},
                repo_root=repo_root,
            )

            self.assertTrue(result["recovered_from_previous_non_empty_rows"])
            self.assertEqual(result["rows_by_icao"]["UUWW"]["preview_verdict"], "block_preview")
            rows = list(csv.DictReader((analysis_dir / "preview_gate_log.csv").open()))
            self.assertEqual([row["icao"] for row in rows], ["UUWW"])

    def test_write_runtime_preview_gate_outputs_uses_maturity_when_policy_rows_lag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n"
                "blocked,stage_verdict,False,guarded_live,blocked,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_promotion_review.csv").write_text(
                "icao,city,decision,maturity_stage,trade_readiness,remaining_forward_days\n"
                "KLGA,NYC / LaGuardia,PROMOTION_REVIEW,shadow_collecting_forward,not_for_live_yet,0\n"
                "KSEA,Seattle,HOLD_FORWARD,shadow_collecting_forward,not_for_live_yet,1\n",
                encoding="utf-8",
            )

            result = write_runtime_preview_gate_outputs(
                stations={"KLGA": {"name": "NYC / LaGuardia"}, "KSEA": {"name": "Seattle"}},
                state={
                    "KLGA": {
                        "last_decision_info": {"decision": "NO_TRADE", "reason": "no edge"},
                        "last_signal_snapshot": {"decision": "NO_TRADE", "confidence": 75},
                    },
                    "KSEA": {
                        "last_decision_info": {"decision": "NO_TRADE", "reason": "no edge"},
                        "last_signal_snapshot": {"decision": "NO_TRADE", "confidence": 62},
                    },
                },
                repo_root=repo_root,
            )

            klga = result["rows_by_icao"]["KLGA"]
            self.assertEqual(klga["preview_verdict"], "needs_review")
            self.assertIn("promotion review", klga["blocking_reason"])
            self.assertNotIn("policy rows are missing", klga["blocking_reason"])

            ksea = result["rows_by_icao"]["KSEA"]
            self.assertEqual(ksea["preview_verdict"], "block_preview")
            self.assertIn("forward snapshot", ksea["blocking_reason"])
            self.assertNotIn("policy rows are missing", ksea["blocking_reason"])

    def test_write_runtime_preview_gate_merges_partial_promotion_with_maturity_rows(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_promotion_review.csv").write_text(
                "icao,city,decision,maturity_stage,trade_readiness,remaining_forward_days\n"
                "KLGA,NYC / LaGuardia,PROMOTION_REVIEW,shadow_collecting_forward,not_for_live_yet,0\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_maturity_report.csv").write_text(
                "icao,city,decision,maturity_stage,trade_readiness,remaining_forward_days\n"
                "WMKK,Kuala Lumpur,,shadow_collecting_forward,not_for_live_yet,3\n",
                encoding="utf-8",
            )

            result = write_runtime_preview_gate_outputs(
                stations={"KLGA": {"name": "NYC / LaGuardia"}, "WMKK": {"name": "Kuala Lumpur"}},
                state={
                    "KLGA": {
                        "last_decision_info": {"decision": "NO_TRADE", "reason": "no edge"},
                        "last_signal_snapshot": {"decision": "NO_TRADE", "confidence": 75},
                    },
                    "WMKK": {
                        "last_decision_info": {"decision": "WAIT", "reason": "shadow city"},
                        "last_signal_snapshot": {"decision": "WAIT", "confidence": 64},
                    },
                },
                repo_root=repo_root,
            )

            klga = result["rows_by_icao"]["KLGA"]
            self.assertEqual(klga["preview_verdict"], "needs_review")
            self.assertIn("promotion review", klga["blocking_reason"])

            wmkk = result["rows_by_icao"]["WMKK"]
            self.assertEqual(wmkk["preview_verdict"], "block_preview")
            self.assertIn("forward snapshot", wmkk["blocking_reason"])
            self.assertNotIn("policy rows are missing", wmkk["blocking_reason"])

    def test_maturity_base_config_error_is_not_reported_as_missing_policy(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_maturity_report.csv").write_text(
                "icao,city,maturity_stage,trade_readiness,remaining_forward_days,base_status,blocking_reason\n"
                "KBKF,Denver,blocked_or_unknown,blocked,5,BASE_CONFIG_ERROR,missing_hourly_archive|missing_daily_archive\n",
                encoding="utf-8",
            )

            result = write_runtime_preview_gate_outputs(
                stations={"KBKF": {"name": "Denver"}},
                state={
                    "KBKF": {
                        "last_decision_info": {"decision": "NO_TRADE", "reason": "fragile"},
                        "last_signal_snapshot": {"decision": "NO_TRADE", "confidence": 52},
                    },
                },
                repo_root=repo_root,
            )

            kbkf = result["rows_by_icao"]["KBKF"]
            self.assertEqual(kbkf["preview_verdict"], "block_preview")
            self.assertEqual(kbkf["blocking_gates"], "base_config_error")
            self.assertIn("base/config/data contract", kbkf["blocking_reason"])
            self.assertIn("missing_hourly_archive", kbkf["blocking_reason"])
            self.assertNotIn("policy rows are missing", kbkf["blocking_reason"])

    def test_live_micro_base_without_action_is_not_reported_as_shadow_only_policy(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)
            (analysis_dir / "current_positioning_matrix.csv").write_text(
                "icao,city,nightly_zone,decision,confidence,freshness_band,edge_profile,signal_led_days,market_led_days,five_minute_reprice_windows,late_day_bias,day_state,live_window_status,timing_status,peak_timing_error_h,ops_tag,evidence_state,latest_verification_quality,market_window_band\n"
                "LLBG,Tel Aviv,,NO_TRADE,72,fresh,market_faster,0,0,0,open,STALLING,tight_execution_window,stable,1.4,watch,verified,B,open\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,zone,actionability,latest_market_verdict,ops_tag,evidence_state,latest_verification_quality,timing_status\n"
                "LLBG,Tel Aviv,,,simultaneous move,watch,verified,B,stable\n",
                encoding="utf-8",
            )
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "source_city_reliability.csv").write_text(
                "icao,weak_sample_flag\nLLBG,False\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_promotion_review.csv").write_text(
                "icao,city,decision,maturity_stage,trade_readiness,remaining_forward_days\n"
                "LLBG,Tel Aviv,KEEP_LIVE_BASE,trade_base_ready,live_micro_allowed_by_current_guardrails,0\n",
                encoding="utf-8",
            )
            (runtime_dir / "polymeteo_minute_state.json").write_text(
                """
                {
                  "sources": {
                    "metar_pipeline": {"status": "fresh", "health_state": "healthy", "current_mode": "noaa_primary"},
                    "odds": {"status": "fresh", "health_state": "healthy"}
                  },
                  "issues": {"listener_stale": false, "stale_sources": [], "stale_cities": []}
                }
                """,
                encoding="utf-8",
            )

            result = write_runtime_preview_gate_outputs(
                stations={"LLBG": {"name": "Tel Aviv"}},
                state={
                    "LLBG": {
                        "last_decision_info": {"decision": "NO_TRADE", "reason": "no edge"},
                        "last_signal_snapshot": {"decision": "NO_TRADE", "confidence": 72},
                    }
                },
                repo_root=repo_root,
            )

            row = result["rows_by_icao"]["LLBG"]
            self.assertEqual(row["preview_verdict"], "block_preview")
            self.assertEqual(row["blocking_gates"], "no_current_action_signal")
            self.assertIn("live-micro eligible", row["blocking_reason"])
            self.assertNotIn("shadow-only", row["blocking_reason"])

    def test_preview_gate_history_migrates_old_schema(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            history_path = Path(tmpdir) / "preview_gate_history.csv"
            old_fields = [
                field
                for field in HISTORY_FIELDNAMES
                if field not in {"signal_confidence", "gate_confidence"}
            ]
            with history_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=old_fields)
                writer.writeheader()
                writer.writerow(
                    {
                        "cycle_at_utc": "2026-04-28T08:00:00Z",
                        "icao": "EGLC",
                        "city": "London",
                        "preview_verdict": "block_preview",
                        "state_fingerprint": "old",
                    }
                )

            _append_preview_gate_history(
                history_path=history_path,
                rows=[
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "confidence": 88,
                        "signal_confidence": 88,
                        "gate_confidence": 56,
                        "preview_verdict": "block_preview",
                        "state_fingerprint": "new",
                    }
                ],
                cycle_at_utc="2026-04-28T09:00:00Z",
            )

            with history_path.open(encoding="utf-8", newline="") as handle:
                reader = csv.reader(handle)
                header = next(reader)
            self.assertEqual(header, HISTORY_FIELDNAMES)

            with history_path.open(encoding="utf-8", newline="") as handle:
                migrated_rows = list(csv.DictReader(handle))
            self.assertEqual(migrated_rows[-1]["signal_confidence"], "88")
            self.assertEqual(migrated_rows[-1]["gate_confidence"], "56")

    def test_preview_gate_history_tracks_streaks_and_timeline_segments(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)

            (analysis_dir / "current_positioning_matrix.csv").write_text(
                "icao,city,nightly_zone,decision,confidence,freshness_band,edge_profile,signal_led_days,market_led_days,five_minute_reprice_windows,late_day_bias,day_state,live_window_status,timing_status,peak_timing_error_h,ops_tag,evidence_state,latest_verification_quality,market_window_band\n"
                "UUWW,Moscow,red,BUY,83,fresh,signal_led_candidate,3,1,2,open,MORNING_BUILD,open_now,stable,1.0,watch,verified,B,open\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,zone,actionability,latest_market_verdict,ops_tag,evidence_state,latest_verification_quality,timing_status\n"
                "UUWW,Moscow,red,watch_only,signal-led move,watch,verified,B,stable\n",
                encoding="utf-8",
            )
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n"
                "blocked,stage_verdict,False,guarded_live,blocked,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "source_city_reliability.csv").write_text(
                "icao,weak_sample_flag\nUUWW,False\n",
                encoding="utf-8",
            )
            (runtime_dir / "polymeteo_minute_state.json").write_text(
                """
                {
                  "sources": {
                    "metar_pipeline": {"status": "fresh", "health_state": "healthy", "current_mode": "noaa_primary"}
                  },
                  "issues": {
                    "listener_stale": false,
                    "stale_sources": [],
                    "stale_cities": []
                  }
                }
                """,
                encoding="utf-8",
            )

            state = {
                "UUWW": {
                    "confidence": 83,
                    "last_decision_info": {"decision": "BUY", "reason": "edge confirmed"},
                    "last_edge_info": {"contract_label": ">=12", "edge_pct": 0.13},
                    "last_signal_snapshot": {"timestamp_utc": "07:15", "decision": "BUY", "confidence": 83},
                }
            }

            first = write_runtime_preview_gate_outputs(
                stations={"UUWW": {"name": "Moscow"}},
                state=state,
                repo_root=repo_root,
            )
            second = write_runtime_preview_gate_outputs(
                stations={"UUWW": {"name": "Moscow"}},
                state=state,
                repo_root=repo_root,
            )

            self.assertEqual(second["rows_by_icao"]["UUWW"]["preview_cycles_in_state"], 2)

            state["UUWW"]["last_decision_info"] = {"decision": "WAIT", "reason": "edge fading"}
            third = write_runtime_preview_gate_outputs(
                stations={"UUWW": {"name": "Moscow"}},
                state=state,
                repo_root=repo_root,
            )

            self.assertEqual(third["rows_by_icao"]["UUWW"]["preview_cycles_in_state"], 1)
            timeline_text = Path(third["timeline_path"]).read_text(encoding="utf-8")
            self.assertIn("segment_index", timeline_text)
            self.assertIn("UUWW", timeline_text)

    def test_preview_gate_stats_detects_structural_pressure(self):
        rows = [
            {
                "icao": "UUWW",
                "preview_verdict": "block_preview",
                "blocking_gates": "lead_lag_gate,market_sanity_gate",
                "blocking_reason": "market faster than signal",
                "confidence": 74,
                "confidence_threshold": 68,
            },
            {
                "icao": "LTFM",
                "preview_verdict": "block_preview",
                "blocking_gates": "lead_lag_gate,regime_gate",
                "blocking_reason": "regime unstable",
                "confidence": 72,
                "confidence_threshold": 68,
            },
        ]
        history_rows = [
            {"icao": "UUWW", "cycle_at_utc": "2026-04-22T10:00:00Z"},
            {"icao": "LTFM", "cycle_at_utc": "2026-04-22T10:00:00Z"},
        ]
        current_streaks = {
            "UUWW": {
                "icao": "UUWW",
                "preview_verdict": "block_preview",
                "cycles_in_state": 12,
                "blocking_gates": "lead_lag_gate,market_sanity_gate",
                "blocking_reason": "market faster than signal",
            },
            "LTFM": {
                "icao": "LTFM",
                "preview_verdict": "block_preview",
                "cycles_in_state": 9,
                "blocking_gates": "lead_lag_gate,regime_gate",
                "blocking_reason": "regime unstable",
            },
        }

        text = render_preview_gate_stats(rows, history_rows, current_streaks)

        self.assertIn("structural_pressure", text)
        self.assertIn("Persistent blocked cities", text)
        self.assertIn("UUWW", text)

    def test_write_runtime_preview_gate_outputs_marks_preview_subset_candidate(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            runtime_dir = repo_root / "runtime"
            analysis_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)

            (analysis_dir / "current_positioning_matrix.csv").write_text(
                "icao,city,nightly_zone,decision,confidence,freshness_band,edge_profile,signal_led_days,market_led_days,five_minute_reprice_windows,late_day_bias,day_state,live_window_status,timing_status,peak_timing_error_h,ops_tag,evidence_state,latest_verification_quality,market_window_band\n"
                "LTAC,Ankara,amber,WAIT,82,fresh,signal_led_candidate,3,2,3,closed,MORNING_BUILD,open_now,caution,1.0,watch,verified,B,tight\n",
                encoding="utf-8",
            )
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city,zone,actionability,latest_market_verdict,ops_tag,evidence_state,latest_verification_quality,timing_status\n"
                "LTAC,Ankara,amber,watch_only,signal-led move,watch,verified,B,caution\n",
                encoding="utf-8",
            )
            (analysis_dir / "confidence_activation_readiness.csv").write_text(
                "current_value,metric_name,passes,rollout_stage,status,threshold_value\n"
                "ready,stage_verdict,True,preview,ready,all criteria must pass\n"
                "blocked,stage_verdict,False,guarded_live,blocked,all criteria must pass\n",
                encoding="utf-8",
            )
            (analysis_dir / "source_city_reliability.csv").write_text(
                "icao,weak_sample_flag\nLTAC,False\n",
                encoding="utf-8",
            )
            (runtime_dir / "polymeteo_minute_state.json").write_text(
                """
                {
                  "sources": {
                    "metar_pipeline": {"status": "fresh", "health_state": "healthy", "current_mode": "noaa_primary"}
                  },
                  "issues": {
                    "listener_stale": false,
                    "stale_sources": [],
                    "stale_cities": []
                  }
                }
                """,
                encoding="utf-8",
            )

            result = write_runtime_preview_gate_outputs(
                stations={"LTAC": {"name": "Ankara"}},
                state={
                    "LTAC": {
                        "confidence": 82,
                        "last_decision_info": {"decision": "WAIT", "reason": "edge still open"},
                        "last_edge_info": {"contract_label": ">=17", "edge_pct": 0.11},
                        "last_signal_snapshot": {"timestamp_utc": "09:42", "decision": "WAIT", "confidence": 82},
                    }
                },
                repo_root=repo_root,
            )

            row = result["rows_by_icao"]["LTAC"]
            self.assertEqual(row["preview_pressure_class"], "late_day_regime_lock")
            self.assertEqual(row["preview_subset_candidate"], "true")
            self.assertIn("tightening into regime lock", row["preview_subset_reason"])
            subset_report = Path(result["subset_report_path"]).read_text(encoding="utf-8")
            self.assertIn("LTAC", subset_report)


if __name__ == "__main__":
    unittest.main()
