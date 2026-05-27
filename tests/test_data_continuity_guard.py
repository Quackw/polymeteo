import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from monitoring.data_continuity_guard import ContinuityThresholds, DataContinuityGuard


class DataContinuityGuardTests(unittest.TestCase):
    def _thresholds(self, **overrides):
        values = {
            "live_state_max_age_minutes": 999999,
            "runtime_export_max_age_minutes": 999999,
            "healthcheck_max_age_minutes": 999999,
            "source_verification_max_age_hours": 999999,
            "previous_backtest_min_rows": 1,
        }
        values.update(overrides)
        return ContinuityThresholds(**values)

    def _write_json(self, path: Path, payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def _append_jsonl(self, path: Path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")

    def _healthy_tree(self, root: Path):
        forecast = {"timestamp": "2026-04-29T08:00:00+00:00", "stations": {"EGLC": {"max": 17}}}
        day_state = {"date": "2026-04-29", "market_open": True}
        self._write_json(root / "forecast_history.json", forecast)
        self._write_json(root / "data/day_state.json", day_state)
        self._append_jsonl(root / "data/forecasts/forecast_history.jsonl", [forecast])
        self._append_jsonl(root / "data/state/day_state.jsonl", [day_state])
        self._append_jsonl(
            root / "data/source_verification.jsonl",
            [
                {"date_local": "2026-04-28", "icao": "EGLC"},
                {"date_local": "2026-04-28", "icao": "UUWW"},
            ],
        )
        self._append_jsonl(root / "data/backtest_snapshots/2026-04-28.jsonl", [{"row": 1}, {"row": 2}])
        self._write_json(root / "data/contract_health_dashboard.json", {"status": "HEALTHY", "overall_health_score": 1.0})
        self._write_json(root / "runtime/settlement_alignment.json", {"timestamp": "2026-04-29T08:00:00+00:00"})
        self._write_json(root / "runtime/polytrade_signals.json", {"timestamp": "2026-04-29T08:00:00+00:00"})
        (root / "runtime").mkdir(parents=True, exist_ok=True)
        (root / "runtime/polymeteo_healthcheck.txt").write_text("ok\n", encoding="utf-8")

    def test_healthy_tree_is_ready(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._healthy_tree(root)
            guard = DataContinuityGuard(
                base_dir=root,
                thresholds=self._thresholds(),
            )

            result = guard.run(now=datetime(2026, 4, 29, 8, 5, tzinfo=timezone.utc), write_outputs=False)

            self.assertEqual(result["overall_status"], "HEALTHY")
            self.assertTrue(result["live_data_safe"])
            self.assertTrue(result["consumer_migration_ready"])
            self.assertTrue(result["manual_trading_data_ready"])

    def test_shadow_mismatch_blocks_migration_without_live_failure(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._healthy_tree(root)
            self._append_jsonl(
                root / "data/forecasts/forecast_history.jsonl",
                [{"timestamp": "2026-04-29T07:00:00+00:00", "stations": {"EGLC": {"max": 15}}}],
            )
            guard = DataContinuityGuard(
                base_dir=root,
                thresholds=self._thresholds(shadow_lag_warn_hours=0),
            )

            result = guard.run(now=datetime(2026, 4, 29, 8, 5, tzinfo=timezone.utc), write_outputs=False)

            self.assertEqual(result["overall_status"], "WATCH")
            self.assertTrue(result["live_data_safe"])
            self.assertFalse(result["consumer_migration_ready"])
            self.assertFalse(result["manual_trading_data_ready"])
            forecast_check = [c for c in result["checks"] if c["name"] == "forecast_history_shadow_consistency"][0]
            self.assertEqual(forecast_check["status"], "WARN")

    def test_refresh_shadow_snapshots_restores_readiness(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._healthy_tree(root)
            stale_forecast = {"timestamp": "2026-04-29T07:00:00+00:00", "stations": {"EGLC": {"max": 15}}}
            (root / "data/forecasts/forecast_history.jsonl").write_text(
                json.dumps(stale_forecast) + "\n",
                encoding="utf-8",
            )
            guard = DataContinuityGuard(
                base_dir=root,
                thresholds=self._thresholds(shadow_lag_warn_hours=0),
            )

            before = guard.run(now=datetime(2026, 4, 29, 8, 5, tzinfo=timezone.utc), write_outputs=False)
            after = guard.run(
                now=datetime(2026, 4, 29, 8, 6, tzinfo=timezone.utc),
                write_outputs=False,
                refresh_shadow=True,
            )

            self.assertEqual(before["overall_status"], "WATCH")
            self.assertEqual(after["overall_status"], "HEALTHY")
            self.assertEqual(after["shadow_refresh"]["files_applied"], 1)
            self.assertTrue(after["consumer_migration_ready"])

    def test_missing_live_state_is_critical(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._healthy_tree(root)
            (root / "forecast_history.json").unlink()
            guard = DataContinuityGuard(
                base_dir=root,
                thresholds=self._thresholds(),
            )

            result = guard.run(now=datetime(2026, 4, 29, 8, 5, tzinfo=timezone.utc), write_outputs=False)

            self.assertEqual(result["overall_status"], "CRITICAL")
            self.assertFalse(result["live_data_safe"])
            self.assertFalse(result["consumer_migration_ready"])

    def test_invalid_source_verification_row_blocks_trading(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._healthy_tree(root)
            with open(root / "data/source_verification.jsonl", "a", encoding="utf-8") as fh:
                fh.write("{bad json\n")
            guard = DataContinuityGuard(
                base_dir=root,
                thresholds=self._thresholds(),
            )

            result = guard.run(now=datetime(2026, 4, 29, 8, 5, tzinfo=timezone.utc), write_outputs=False)

            self.assertEqual(result["overall_status"], "CRITICAL")
            source_check = [c for c in result["checks"] if c["name"] == "source_verification_history"][0]
            self.assertEqual(source_check["status"], "FAIL")
            self.assertTrue(source_check["blocks_trading"])

    def test_writes_status_and_markdown_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._healthy_tree(root)
            guard = DataContinuityGuard(
                base_dir=root,
                thresholds=self._thresholds(),
            )

            guard.run(now=datetime(2026, 4, 29, 8, 5, tzinfo=timezone.utc), write_outputs=True)

            self.assertTrue((root / "runtime/data_continuity_guard.json").exists())
            self.assertTrue((root / "reports/analysis/data_continuity_guard.md").exists())


if __name__ == "__main__":
    unittest.main()
