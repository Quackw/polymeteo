import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from monitoring import project_monitoring as monitoring
from monitoring.project_monitoring import (
    write_live_monitoring_outputs,
    write_nightly_monitoring_outputs,
)


class MonitoringTests(unittest.TestCase):
    def test_write_live_monitoring_outputs_writes_status_and_summary(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "degraded",
                        "cycle": {
                            "cycle_status": "success",
                            "last_successful_cycle_at": "2026-04-22T11:30:00+00:00",
                            "updated_cities": ["UUWW", "LFPG"],
                            "startup_warming_up": False,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-04-22T11:30:00+00:00",
                            }
                        },
                        "issues": {
                            "listener_stale": False,
                            "failed_sources": ["ltac_published_surface"],
                            "stale_sources": [],
                            "stale_cities": [],
                        },
                    }
                ),
                encoding="utf-8",
            )
            (repo_root / "logs" / "runtime.log").write_text(
                "[2026-04-22 11:31:00 UTC] [Example] [ERROR] something happened\n",
                encoding="utf-8",
            )

            outputs = write_live_monitoring_outputs(
                repo_root=repo_root,
                preview_rows=[
                    {"preview_verdict": "allow_preview"},
                    {"preview_verdict": "block_preview"},
                    {"preview_verdict": "block_preview"},
                ],
                trade_feed_payload={"city_count": 2},
            )

            payload = outputs["payload"]
            self.assertEqual(payload["status"], "degraded")
            self.assertEqual(payload["generated_at"], payload["generated_at_utc"])
            self.assertEqual(payload["updated_at"], payload["generated_at_utc"])
            self.assertEqual(payload["preview_block_count"], 2)
            self.assertTrue(Path(outputs["json_path"]).exists())
            self.assertTrue(Path(outputs["csv_path"]).exists())
            self.assertTrue(Path(outputs["summary_path"]).exists())

    def test_write_nightly_monitoring_outputs_marks_partial_when_modules_fail(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            analysis_dir = repo_root / "reports" / "analysis"
            analysis_dir.mkdir(parents=True)
            (analysis_dir / "city_status_matrix.csv").write_text(
                "icao,city\nUUWW,Moscow\nLFPG,Paris\n",
                encoding="utf-8",
            )

            outputs = write_nightly_monitoring_outputs(
                repo_root=repo_root,
                module_status_rows=[
                    {"block_name": "project_source_health", "status": "ok"},
                    {"block_name": "decision_lab", "status": "failed"},
                ],
                integrity_rows=[
                    {"artifact_name": "a", "status": "ok"},
                    {"artifact_name": "b", "status": "missing"},
                ],
                summary_status="incomplete",
            )

            payload = outputs["payload"]
            self.assertEqual(payload["status"], "partial")
            self.assertEqual(payload["module_failed_count"], 1)
            self.assertEqual(payload["covered_city_count"], 2)
            self.assertTrue(Path(outputs["json_path"]).exists())
            self.assertTrue(Path(outputs["csv_path"]).exists())
            self.assertTrue(Path(outputs["summary_path"]).exists())

    def test_write_live_monitoring_outputs_ignores_non_critical_stale_source_for_top_level_status(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "healthy",
                        "cycle": {
                            "cycle_status": "success",
                            "last_successful_cycle_at": "2026-04-22T11:30:00+00:00",
                            "updated_cities": ["UUWW", "LFPG"],
                            "startup_warming_up": False,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-04-22T11:30:00+00:00",
                            },
                            "odds": {
                                "status": "stale",
                                "health_state": "degraded",
                                "last_success_at": "2026-04-22T10:30:00+00:00",
                            },
                        },
                        "issues": {
                            "listener_stale": False,
                            "failed_sources": [],
                            "stale_sources": [],
                            "non_critical_source_issues": ["odds"],
                            "stale_cities": [],
                        },
                    }
                ),
                encoding="utf-8",
            )

            outputs = write_live_monitoring_outputs(repo_root=repo_root)

            payload = outputs["payload"]
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["stale_sources_count"], 0)
            self.assertEqual(payload["non_critical_source_issues_count"], 1)
            self.assertEqual(payload["non_critical_source_issues"], ["odds"])
            self.assertIn("non_critical_source_issues=odds", payload["reasons"])

    def test_write_live_monitoring_outputs_normalizes_degraded_runtime_status_when_only_non_critical_issues_remain(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "degraded",
                        "cycle": {
                            "cycle_status": "running",
                            "last_successful_cycle_at": "2026-06-16T13:46:19+00:00",
                            "updated_cities": ["KBKF", "VILK"],
                            "startup_warming_up": False,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-06-16T13:46:19+00:00",
                            }
                        },
                        "issues": {
                            "listener_stale": False,
                            "failed_sources": [],
                            "stale_sources": [],
                            "stale_cities": [],
                            "non_critical_source_issues": ["satellite"],
                        },
                    }
                ),
                encoding="utf-8",
            )

            outputs = write_live_monitoring_outputs(repo_root=repo_root)

            payload = outputs["payload"]
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["overall_status"], "ok")
            self.assertEqual(payload["runtime_overall_status_raw"], "degraded")
            self.assertEqual(payload["non_critical_source_issues"], ["satellite"])
            self.assertIn("non_critical_source_issues=satellite", payload["reasons"])
            self.assertEqual(payload["error_lines_today"], payload["today_error_lines"])
            self.assertEqual(payload["warning_lines_today"], payload["today_warning_lines"])
            self.assertEqual(payload["tracebacks_60m"], payload["traceback_count_60m"])
            self.assertEqual(payload["nameerrors_60m"], payload["nameerror_count_60m"])

    def test_write_live_monitoring_outputs_uses_trade_feed_for_odds_when_runtime_snapshot_lags(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "healthy",
                        "cycle": {
                            "cycle_status": "success",
                            "last_successful_cycle_at": "2026-04-23T14:31:46+00:00",
                            "updated_cities": ["UUWW", "LLBG", "LTFM"],
                            "startup_warming_up": False,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-04-23T14:31:46+00:00",
                            },
                            "odds": {
                                "status": "blocked",
                                "health_state": "degraded",
                                "last_success_at": None,
                                "current_mode": None,
                            },
                        },
                        "issues": {
                            "listener_stale": False,
                            "failed_sources": [],
                            "stale_sources": [],
                            "stale_cities": [],
                        },
                    }
                ),
                encoding="utf-8",
            )

            outputs = write_live_monitoring_outputs(
                repo_root=repo_root,
                trade_feed_payload={
                    "city_count": 3,
                    "cities": [
                        {
                            "icao": "UUWW",
                            "odds_status": "live_quotes",
                            "odds_last_checked_at": "2026-04-23T14:31:41+00:00",
                        },
                        {
                            "icao": "LLBG",
                            "odds_status": "live_quotes",
                            "odds_last_checked_at": "2026-04-23T14:31:42+00:00",
                        },
                    ],
                },
            )

            payload = outputs["payload"]
            self.assertEqual(payload["sources"]["odds"]["status"], "fresh")
            self.assertEqual(payload["sources"]["odds"]["health_state"], "healthy")
            self.assertEqual(payload["sources"]["odds"]["current_mode"], "live_quotes")
            self.assertEqual(payload["sources"]["odds"]["last_success_at"], "2026-04-23T14:31:42+00:00")
            self.assertEqual(payload["odds_source"]["status"], "fresh")
            self.assertEqual(payload["odds_source"]["current_mode"], "live_quotes")
            self.assertEqual(payload["non_critical_source_issues"], [])
            self.assertNotIn("non_critical_source_issues=odds", payload["reasons"])

    def test_write_live_monitoring_outputs_uses_fresh_trade_feed_when_runtime_odds_are_stale(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "healthy",
                        "cycle": {
                            "cycle_status": "success",
                            "last_successful_cycle_at": "2026-04-23T14:31:46+00:00",
                            "updated_cities": ["UUWW", "LLBG", "LTFM"],
                            "startup_warming_up": False,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-04-23T14:31:46+00:00",
                            },
                            "odds": {
                                "status": "stale",
                                "health_state": "degraded",
                                "last_success_at": "2026-04-20T10:30:00+00:00",
                                "current_mode": "live_quotes",
                            },
                        },
                        "issues": {
                            "listener_stale": False,
                            "failed_sources": [],
                            "stale_sources": [],
                            "non_critical_source_issues": ["odds"],
                            "stale_cities": [],
                        },
                    }
                ),
                encoding="utf-8",
            )

            outputs = write_live_monitoring_outputs(
                repo_root=repo_root,
                trade_feed_payload={
                    "city_count": 3,
                    "cities": [
                        {
                            "icao": "UUWW",
                            "odds_status": "live_quotes",
                            "odds_last_checked_at": "2026-04-23T14:31:41+00:00",
                        },
                        {
                            "icao": "LLBG",
                            "odds_status": "live_quotes",
                            "odds_last_checked_at": "2026-04-23T14:31:42+00:00",
                        },
                    ],
                },
            )

            payload = outputs["payload"]
            self.assertEqual(payload["sources"]["odds"]["status"], "fresh")
            self.assertEqual(payload["sources"]["odds"]["health_state"], "healthy")
            self.assertEqual(payload["sources"]["odds"]["current_mode"], "live_quotes")
            self.assertEqual(payload["sources"]["odds"]["last_success_at"], "2026-04-23T14:31:42+00:00")
            self.assertEqual(payload["odds_source"]["status"], "fresh")
            self.assertEqual(payload["odds_source"]["last_success_at"], "2026-04-23T14:31:42+00:00")

    def test_write_live_monitoring_outputs_graces_listener_stale_during_startup_warmup(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "healthy",
                        "cycle": {
                            "cycle_status": "warming_up",
                            "last_successful_cycle_at": None,
                            "updated_cities": [],
                            "startup_warming_up": True,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-04-23T14:31:46+00:00",
                            }
                        },
                        "issues": {
                            "listener_stale": True,
                            "failed_sources": [],
                            "stale_sources": [],
                            "stale_cities": [],
                            "non_critical_source_issues": [],
                        },
                    }
                ),
                encoding="utf-8",
            )

            outputs = write_live_monitoring_outputs(repo_root=repo_root, trade_feed_payload={"city_count": 47})

            payload = outputs["payload"]
            self.assertEqual(payload["status"], "degraded")
            self.assertTrue(payload["startup_warming_up"])
            self.assertEqual(payload["reasons"], ["startup warmup"])

    def test_write_live_monitoring_outputs_suppresses_recovered_watchdog_source_error_reason(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "healthy",
                        "cycle": {
                            "cycle_status": "running",
                            "last_successful_cycle_at": "2026-06-16T17:09:26+00:00",
                            "updated_cities": ["KSEA", "KBKF"],
                            "startup_warming_up": False,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-06-16T17:09:26+00:00",
                            }
                        },
                        "issues": {
                            "listener_stale": False,
                            "failed_sources": [],
                            "stale_sources": [],
                            "stale_cities": [],
                            "non_critical_source_issues": [],
                        },
                    }
                ),
                encoding="utf-8",
            )
            (repo_root / "logs" / "runtime.log").write_text(
                "\n".join(
                    [
                        "[2026-06-16 16:59:28 UTC] [MinuteRuntime] [ERROR] WATCHDOG ERROR: taf_fetch failed for 28s (source)",
                        "[2026-06-16 17:00:28 UTC] [MinuteRuntime] [INFO] WATCHDOG RECOVERED: taf_fetch failed after 1m",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            class FrozenDateTime(datetime):
                @classmethod
                def now(cls, tz=None):
                    frozen = datetime(2026, 6, 16, 17, 1, 0, tzinfo=timezone.utc)
                    return frozen if tz is not None else frozen.replace(tzinfo=None)

            original_datetime = monitoring.datetime
            try:
                monitoring.datetime = FrozenDateTime
                outputs = write_live_monitoring_outputs(repo_root=repo_root)
            finally:
                monitoring.datetime = original_datetime

            payload = outputs["payload"]
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["overall_status"], "ok")
            self.assertEqual(payload["error_lines_15m"], 1)
            self.assertEqual(payload["last_error_line"], "[2026-06-16 16:59:28 UTC] [MinuteRuntime] [ERROR] WATCHDOG ERROR: taf_fetch failed for 28s (source)")
            self.assertEqual(payload["reasons"], [])

    def test_write_live_monitoring_outputs_suppresses_transient_warning_noise_when_runtime_is_healthy(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_root = Path(tmpdir)
            (repo_root / "runtime").mkdir(parents=True)
            (repo_root / "logs").mkdir(parents=True)
            (repo_root / "runtime" / "polymeteo_minute_state.json").write_text(
                json.dumps(
                    {
                        "overall_status": "healthy",
                        "cycle": {
                            "cycle_status": "running",
                            "last_successful_cycle_at": "2026-06-16T20:01:46+00:00",
                            "updated_cities": ["KSFO", "NZWN"],
                            "startup_warming_up": False,
                        },
                        "sources": {
                            "metar_pipeline": {
                                "status": "fresh",
                                "health_state": "healthy",
                                "current_mode": "noaa_primary",
                                "last_success_at": "2026-06-16T20:01:46+00:00",
                            },
                            "ltac_published_surface": {
                                "status": "standby",
                                "health_state": None,
                                "current_mode": "inactive_stale_day",
                                "last_success_at": "2026-04-22T16:20:00+03:00",
                            },
                        },
                        "issues": {
                            "listener_stale": False,
                            "failed_sources": [],
                            "stale_sources": [],
                            "stale_cities": [],
                            "non_critical_source_issues": [],
                        },
                    }
                ),
                encoding="utf-8",
            )
            (repo_root / "logs" / "runtime.log").write_text(
                "\n".join(
                    [
                        "[2026-06-16 08:45:38 UTC] [MinuteRuntime] [WARNING] WATCHDOG WARNING: HKO publish failed because metar_unavailable",
                        "[2026-06-16 09:28:56 UTC] [MinuteRuntime] [WARNING] WATCHDOG WARNING: telegram listener stale for 1m, bot loop alive",
                        "[2026-06-16 19:55:44 UTC] [MinuteRuntime] [WARNING] WATCHDOG WARNING: network degraded for noaa, last success about 44.6s ago",
                        "[2026-06-16 19:56:45 UTC] [MinuteRuntime] [INFO] WATCHDOG RECOVERED: telegram/network degraded: noaa after 1m",
                        "[2026-06-16 19:58:45 UTC] [MinuteRuntime] [WARNING] WATCHDOG WARNING: metar_pipeline partial for 7s (source)",
                        "[2026-06-16 20:01:55 UTC] [MinuteRuntime] [WARNING] WATCHDOG WARNING: station data issues active: LTFM:stale(32m), ZGSZ:stale(52m)",
                        "[2026-06-16 19:29:40 UTC] [LTACProvider] [WARNING] event=ltac_read station=LTAC status=stale publish_status=published source_kind=canonical_published_surface legacy_fallback_used=false model_version=x fallback_used=false error_reason=forecast_date_mismatch:2026-04-22->2026-06-16",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            class FrozenDateTime(datetime):
                @classmethod
                def now(cls, tz=None):
                    frozen = datetime(2026, 6, 16, 20, 2, 46, tzinfo=timezone.utc)
                    return frozen if tz is not None else frozen.replace(tzinfo=None)

            original_datetime = monitoring.datetime
            try:
                monitoring.datetime = FrozenDateTime
                outputs = write_live_monitoring_outputs(repo_root=repo_root)
            finally:
                monitoring.datetime = original_datetime

            payload = outputs["payload"]
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["warning_lines_today_raw"], 6)
            self.assertEqual(payload["warning_lines_15m_raw"], 3)
            self.assertEqual(payload["warning_lines_today"], 0)
            self.assertEqual(payload["warning_lines_15m"], 0)
            self.assertEqual(payload["today_warning_lines"], 0)


if __name__ == "__main__":
    unittest.main()
