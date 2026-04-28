import json
import tempfile
import unittest
from pathlib import Path

from scripts import ltac_operational_verification as ov
from scripts import ltac_scheduler_healthcheck as sh


class LtacOperationalReadinessTests(unittest.TestCase):
    def test_operational_verification_accepts_valid_canonical_surface(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            reports = root / "reports" / "operational"
            live = root / "data" / "live"
            processed = root / "data" / "processed"
            ops_dir = root / "ops" / "systemd"
            scripts_dir = root / "scripts"
            for path in [reports, live, processed, ops_dir, scripts_dir]:
                path.mkdir(parents=True, exist_ok=True)

            for script_name in [
                "ltac_forecast_cycle.py",
                "ltac_live_ingest.py",
                "ltac_operational_closeout.py",
                "ltac_operational_validation.py",
                "ltac_operational_verification.py",
                "ltac_run_with_venv.sh",
            ]:
                (scripts_dir / script_name).write_text("# stub\n", encoding="utf-8")

            canonical = {
                "station_id": "LTAC",
                "forecast_date": "2026-04-17",
                "status": "success",
                "publish_status": "published",
                "canonical_state": "fresh_published",
                "temperature_output_contract": {"predicted_daily_temperature": 20.6},
            }
            (live / "ltac_published_result.json").write_text(json.dumps(canonical), encoding="utf-8")
            for file_name in [
                "latest_forecast.md",
                "weekly_accuracy.md",
                "ltac_closeout_validation.md",
                "ltac_actuals_closeout.md",
                "ltac_ingest_health.md",
                "ltac_service_health.md",
            ]:
                (reports / file_name).write_text("ok\n", encoding="utf-8")
            for csv_name in [
                "ltac_publish_history.csv",
                "ltac_forecast_validation_log.csv",
                "daily_forecast_log.csv",
            ]:
                (reports / csv_name).write_text("h1\nv1\n", encoding="utf-8")
            (processed / "ltac_operational_actuals.csv").write_text("h1\nv1\n", encoding="utf-8")
            (live / "ltac_ingest_status.json").write_text(json.dumps({"today_data_status": "fresh_today_data"}), encoding="utf-8")
            for unit_name in [
                "ltac-nowcast.service",
                "ltac-nowcast.timer",
                "ltac-closeout.service",
                "ltac-closeout.timer",
                "ltac-healthcheck.service",
                "ltac-healthcheck.timer",
                "README.md",
            ]:
                (ops_dir / unit_name).write_text("ok\n", encoding="utf-8")
            (root / ".venv-ltac").mkdir()

            orig = {
                "ROOT": ov.ROOT,
                "ensure_runtime_dirs": ov.ensure_runtime_dirs,
                "LATEST_FORECAST_PATH": ov.LATEST_FORECAST_PATH,
                "LIVE_CANONICAL_RESULT_PATH": ov.LIVE_CANONICAL_RESULT_PATH,
                "LIVE_INGEST_STATUS_PATH": ov.LIVE_INGEST_STATUS_PATH,
                "OPERATIONAL_ACTUALS_PATH": ov.OPERATIONAL_ACTUALS_PATH,
                "OPERATIONAL_VERIFICATION_PATH": ov.OPERATIONAL_VERIFICATION_PATH,
                "OPS_SYSTEMD_DIR": ov.OPS_SYSTEMD_DIR,
                "PUBLISH_HISTORY_PATH": ov.PUBLISH_HISTORY_PATH,
                "VALIDATION_LOG_PATH": ov.VALIDATION_LOG_PATH,
                "VALIDATION_CLOSEOUT_PATH": ov.VALIDATION_CLOSEOUT_PATH,
                "WEEKLY_ACCURACY_PATH": ov.WEEKLY_ACCURACY_PATH,
                "ACTUALS_CLOSEOUT_PATH": ov.ACTUALS_CLOSEOUT_PATH,
                "INGEST_HEALTH_PATH": ov.INGEST_HEALTH_PATH,
                "SERVICE_HEALTH_PATH": ov.SERVICE_HEALTH_PATH,
                "FORECAST_LOG_PATH": ov.FORECAST_LOG_PATH,
            }
            try:
                ov.ROOT = root
                ov.ensure_runtime_dirs = lambda: None
                ov.LATEST_FORECAST_PATH = reports / "latest_forecast.md"
                ov.LIVE_CANONICAL_RESULT_PATH = live / "ltac_published_result.json"
                ov.LIVE_INGEST_STATUS_PATH = live / "ltac_ingest_status.json"
                ov.OPERATIONAL_ACTUALS_PATH = processed / "ltac_operational_actuals.csv"
                ov.OPERATIONAL_VERIFICATION_PATH = reports / "ltac_operational_verification.md"
                ov.OPS_SYSTEMD_DIR = ops_dir
                ov.PUBLISH_HISTORY_PATH = reports / "ltac_publish_history.csv"
                ov.VALIDATION_LOG_PATH = reports / "ltac_forecast_validation_log.csv"
                ov.VALIDATION_CLOSEOUT_PATH = reports / "ltac_closeout_validation.md"
                ov.WEEKLY_ACCURACY_PATH = reports / "weekly_accuracy.md"
                ov.ACTUALS_CLOSEOUT_PATH = reports / "ltac_actuals_closeout.md"
                ov.INGEST_HEALTH_PATH = reports / "ltac_ingest_health.md"
                ov.SERVICE_HEALTH_PATH = reports / "ltac_service_health.md"
                ov.FORECAST_LOG_PATH = reports / "daily_forecast_log.csv"

                payload = ov.run_verification()
            finally:
                for key, value in orig.items():
                    setattr(ov, key, value)

            self.assertEqual(payload["status"], "healthy")
            self.assertEqual(payload["errors"], [])

    def test_healthcheck_flags_blocked_publish_as_alert(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            reports = root / "reports" / "operational"
            live = root / "data" / "live"
            runtime = root / "runtime"
            for path in [reports, live, runtime]:
                path.mkdir(parents=True, exist_ok=True)

            (reports / "ltac_cycle_status.md").write_text("ok\n", encoding="utf-8")
            (reports / "latest_forecast.md").write_text("ok\n", encoding="utf-8")
            (reports / "ltac_publish_history.csv").write_text("h1\nv1\n", encoding="utf-8")
            (live / "ltac_ingest_status.json").write_text(
                json.dumps(
                    {
                        "delay_and_gaps": {"delay_minutes": 10},
                        "source_status": [{"name": "IEM_TR__ASOS", "status": "success", "detail": "ok"}],
                    }
                ),
                encoding="utf-8",
            )
            (live / "ltac_published_result.json").write_text(
                json.dumps(
                    {
                        "status": "model_unavailable",
                        "publish_status": "blocked",
                        "canonical_state": "status_only_published",
                        "error_reason": "checkpoint artifact missing",
                    }
                ),
                encoding="utf-8",
            )

            orig = {
                "ensure_runtime_dirs": sh.ensure_runtime_dirs,
                "SERVICE_STATUS_PATH": sh.SERVICE_STATUS_PATH,
                "LATEST_FORECAST_PATH": sh.LATEST_FORECAST_PATH,
                "LIVE_INGEST_STATUS_PATH": sh.LIVE_INGEST_STATUS_PATH,
                "LIVE_CANONICAL_RESULT_PATH": sh.LIVE_CANONICAL_RESULT_PATH,
                "PUBLISH_HISTORY_PATH": sh.PUBLISH_HISTORY_PATH,
                "SERVICE_HEALTH_PATH": sh.SERVICE_HEALTH_PATH,
                "OPERATIONAL_ALERT_LOG_PATH": sh.OPERATIONAL_ALERT_LOG_PATH,
            }
            try:
                sh.ensure_runtime_dirs = lambda: None
                sh.SERVICE_STATUS_PATH = reports / "ltac_cycle_status.md"
                sh.LATEST_FORECAST_PATH = reports / "latest_forecast.md"
                sh.LIVE_INGEST_STATUS_PATH = live / "ltac_ingest_status.json"
                sh.LIVE_CANONICAL_RESULT_PATH = live / "ltac_published_result.json"
                sh.PUBLISH_HISTORY_PATH = reports / "ltac_publish_history.csv"
                sh.SERVICE_HEALTH_PATH = reports / "ltac_service_health.md"
                sh.OPERATIONAL_ALERT_LOG_PATH = runtime / "ltac_operational_alerts.jsonl"

                payload = sh.run_healthcheck()
            finally:
                for key, value in orig.items():
                    setattr(sh, key, value)

            self.assertEqual(payload["status"], "alert")
            self.assertIn("canonical LTAC publish is blocked", " ".join(payload["errors"]))


if __name__ == "__main__":
    unittest.main()
