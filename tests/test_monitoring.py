import json
import tempfile
import unittest
from pathlib import Path

from project_monitoring import (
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


if __name__ == "__main__":
    unittest.main()
