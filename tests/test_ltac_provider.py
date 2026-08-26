import json
import os
import tempfile
import unittest
from pathlib import Path

import core.ltac_provider as provider
from core.card_renderers import render_ltac_model_report
from core.ltac_provider import read_ltac_model_snapshot


class LtacProviderTests(unittest.TestCase):
    def setUp(self):
        self.original_source_path = os.environ.get("LTAC_PROVIDER_SOURCE_PATH")
        self.original_canonical_published_path = provider.LTAC_CANONICAL_PUBLISHED_PATH
        self.original_published_input_path = provider.LTAC_PUBLISHED_INPUT_PATH
        self.original_current_dir = provider.LTAC_CURRENT_DIR

    def tearDown(self):
        if self.original_source_path is None:
            os.environ.pop("LTAC_PROVIDER_SOURCE_PATH", None)
        else:
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = self.original_source_path
        provider.LTAC_CANONICAL_PUBLISHED_PATH = self.original_canonical_published_path
        provider.LTAC_PUBLISHED_INPUT_PATH = self.original_published_input_path
        provider.LTAC_CURRENT_DIR = self.original_current_dir

    def test_provider_reads_success_snapshot_from_canonical_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            payload_path = Path(tmpdir) / "ltac_today_nowcast_2026-04-17.json"
            provider.LTAC_CANONICAL_PUBLISHED_PATH = Path(tmpdir) / "missing_canonical_surface.json"
            provider.LTAC_PUBLISHED_INPUT_PATH = Path(tmpdir) / "missing_legacy_published.json"
            payload = {
                "live_data_status": "fresh_today_data",
                "inference_status": "success",
                "current_temperature_nowcast": 18.0,
                "predicted_daily_temperature": 20.6,
                "daily_target_name": "daily_tmax",
                "forecast_date": "2026-04-17",
                "fallback_used": False,
                "model_name": "ridge",
                "model_version": "ridge__ckpt_1200__sha256_test",
                "artifact_hash": "abc123",
                "model_artifact_path": "/tmp/ltac_model_12.pkl",
                "temperature_output_contract": {
                    "prediction_timestamp": "2026-04-17T12:52:16+03:00",
                    "input_observation_cutoff": "2026-04-17T12:00:00+03:00",
                    "input_latest_observation_used": "2026-04-17T11:20:00+03:00",
                    "confidence": "medium",
                },
            }
            payload_path.write_text(json.dumps(payload), encoding="utf-8")
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = str(payload_path)

            snapshot = read_ltac_model_snapshot()

            self.assertEqual(snapshot["status"], "success")
            self.assertEqual(snapshot["daily_target_name"], "daily_tmax")
            self.assertEqual(snapshot["predicted_daily_temperature"], 20.6)
            self.assertEqual(snapshot["current_temperature_nowcast"], 18.0)
            self.assertEqual(snapshot["model_version"], "ridge__ckpt_1200__sha256_test")
            self.assertEqual(snapshot["artifact_hash"], "abc123")

    def test_provider_returns_invalid_latest_missing_when_file_absent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = "/tmp/does_not_exist_ltac.json"
            provider.LTAC_CANONICAL_PUBLISHED_PATH = Path(tmpdir) / "does_not_exist_ltac_canonical_surface.json"
            provider.LTAC_PUBLISHED_INPUT_PATH = Path(tmpdir) / "does_not_exist_ltac_published.json"
            provider.LTAC_CURRENT_DIR = Path(tmpdir) / "empty_current"
            provider.LTAC_CURRENT_DIR.mkdir(parents=True, exist_ok=True)

            snapshot = read_ltac_model_snapshot()

            self.assertEqual(snapshot["status"], "invalid/latest_missing")
            self.assertIsNone(snapshot["predicted_daily_temperature"])
            self.assertEqual(snapshot["error_reason"], "latest_missing")

    def test_provider_prefers_canonical_published_surface(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            canonical_surface_path = Path(tmpdir) / "ltac_published_result.json"
            canonical_surface = {
                "forecast_date": "2026-04-17",
                "status": "success",
                "live_data_status": "fresh_today_data",
                "inference_status": "success",
                "publish_status": "published",
                "current_temperature_nowcast": 18.0,
                "predicted_daily_temperature": 20.6,
                "daily_target_name": "daily_tmax",
                "model_name": "ridge",
                "model_version": "ridge__canonical_test",
                "artifact_hash": "cafebabe",
                "model_artifact_path": "/tmp/ltac_model_12.pkl",
                "temperature_output_contract": {
                    "prediction_timestamp": "2026-04-17T12:52:16+03:00",
                    "input_observation_cutoff": "2026-04-17T12:00:00+03:00",
                    "input_latest_observation_used": "2026-04-17T11:20:00+03:00",
                    "confidence": "medium",
                },
            }
            canonical_surface_path.write_text(json.dumps(canonical_surface), encoding="utf-8")
            provider.LTAC_CANONICAL_PUBLISHED_PATH = canonical_surface_path
            provider.LTAC_PUBLISHED_INPUT_PATH = Path(tmpdir) / "missing_legacy_published.json"
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = str(Path(tmpdir) / "missing_direct_today.json")

            snapshot = read_ltac_model_snapshot(target_date=provider.date(2026, 4, 17))

            self.assertEqual(snapshot["source_kind"], "canonical_published_surface")
            self.assertEqual(snapshot["status"], "success")
            self.assertEqual(snapshot["predicted_daily_temperature"], 20.6)
            self.assertEqual(snapshot["model_version"], "ridge__canonical_test")

    def test_provider_falls_back_to_latest_available_surface_as_stale_when_today_is_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            canonical_surface_path = Path(tmpdir) / "ltac_published_result.json"
            canonical_surface = {
                "forecast_date": "2026-04-17",
                "status": "success",
                "live_data_status": "fresh_today_data",
                "inference_status": "success",
                "publish_status": "published",
                "current_temperature_nowcast": 18.0,
                "predicted_daily_temperature": 20.6,
                "daily_target_name": "daily_tmax",
                "model_name": "ridge",
                "model_version": "ridge__canonical_test",
                "temperature_output_contract": {
                    "prediction_timestamp": "2026-04-17T12:52:16+03:00",
                },
            }
            canonical_surface_path.write_text(json.dumps(canonical_surface), encoding="utf-8")
            provider.LTAC_CANONICAL_PUBLISHED_PATH = canonical_surface_path
            provider.LTAC_PUBLISHED_INPUT_PATH = Path(tmpdir) / "missing_legacy_published.json"
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = str(Path(tmpdir) / "missing_direct_today.json")

            snapshot = read_ltac_model_snapshot(target_date=provider.date(2026, 4, 22))

            self.assertEqual(snapshot["source_kind"], "canonical_published_surface")
            self.assertEqual(snapshot["status"], "stale")
            self.assertEqual(snapshot["forecast_date"], "2026-04-17")
            self.assertEqual(snapshot["status_context"]["requested_forecast_date"], "2026-04-22")
            self.assertEqual(snapshot["status_context"]["available_forecast_date"], "2026-04-17")
            self.assertIn("forecast_date_mismatch", snapshot["error_reason"])

    def test_provider_falls_back_to_published_payload_and_marks_dns_unavailable(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            published_path = Path(tmpdir) / "latest_forecast_input.json"
            provider.LTAC_CANONICAL_PUBLISHED_PATH = Path(tmpdir) / "missing_canonical_surface.json"
            published_payload = {
                "forecast_date": "2026-04-17",
                "live_data_status": "dns_unavailable",
                "publish_status": "blocked",
                "publish_block_reason": "live_data_status:dns_unavailable",
                "fetch_failure_kind": "dns_failure",
                "fallback_used": False,
                "daily_target_name": "daily_tmax",
                "validation_reasons": [],
            }
            published_path.write_text(json.dumps(published_payload), encoding="utf-8")
            provider.LTAC_PUBLISHED_INPUT_PATH = published_path
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = str(Path(tmpdir) / "missing_canonical.json")

            snapshot = read_ltac_model_snapshot(target_date=provider.date(2026, 4, 17))

            self.assertEqual(snapshot["source_kind"], "legacy_published_latest_forecast_input")
            self.assertEqual(snapshot["status"], "dns_unavailable")
            self.assertEqual(snapshot["status_severity"], "error")
            self.assertEqual(snapshot["publish_status"], "blocked")
            self.assertEqual(snapshot["fetch_failure_kind"], "dns_failure")

    def test_provider_marks_source_unavailable_when_fetch_failed_after_dns(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            payload_path = Path(tmpdir) / "ltac_today_nowcast_2026-04-17.json"
            provider.LTAC_CANONICAL_PUBLISHED_PATH = Path(tmpdir) / "missing_canonical_surface.json"
            provider.LTAC_PUBLISHED_INPUT_PATH = Path(tmpdir) / "missing_legacy_published.json"
            payload = {
                "forecast_date": "2026-04-17",
                "live_data_status": "no_live_data_today",
                "publish_status": "blocked",
                "publish_block_reason": "upstream_source_error",
                "fetch_failure_kind": "source_failure",
                "fallback_used": False,
            }
            payload_path.write_text(json.dumps(payload), encoding="utf-8")
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = str(payload_path)

            snapshot = read_ltac_model_snapshot(target_date=provider.date(2026, 4, 17))

            self.assertEqual(snapshot["status"], "source_unavailable")
            self.assertEqual(snapshot["error_reason"], "upstream_source_error")
            self.assertEqual(snapshot["status_severity"], "warning")

    def test_provider_marks_validation_failed_when_required_fields_are_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            payload_path = Path(tmpdir) / "ltac_today_nowcast_2026-04-17.json"
            provider.LTAC_CANONICAL_PUBLISHED_PATH = Path(tmpdir) / "missing_canonical_surface.json"
            provider.LTAC_PUBLISHED_INPUT_PATH = Path(tmpdir) / "missing_legacy_published.json"
            payload = {
                "forecast_date": "2026-04-17",
                "live_data_status": "partial_today_data",
                "publish_status": "blocked",
                "publish_block_reason": "live_data_status:partial_today_data",
                "validation_reasons": [
                    "missing_required_fields_on_latest_today_row:pressure_reference_hpa"
                ],
                "fallback_used": False,
            }
            payload_path.write_text(json.dumps(payload), encoding="utf-8")
            os.environ["LTAC_PROVIDER_SOURCE_PATH"] = str(payload_path)

            snapshot = read_ltac_model_snapshot(target_date=provider.date(2026, 4, 17))

            self.assertEqual(snapshot["status"], "validation_failed")
            self.assertIn("missing_required_fields_on_latest_today_row", snapshot["error_reason"])
            self.assertEqual(snapshot["status_severity"], "error")

    def test_failure_render_does_not_present_current_observation_as_daily_forecast(self):
        text = render_ltac_model_report(
            {
                "status": "stale",
                "current_temperature_nowcast": 18.0,
                "predicted_daily_temperature": None,
                "daily_target_name": "daily_tmax",
                "fallback_used": False,
                "model_name": "ridge",
                "model_version": "ridge__ckpt_0900__sha",
                "artifact_path": "/tmp/ltac_model_09.pkl",
                "artifact_hash": "deadbeef",
                "prediction_timestamp": "2026-04-17T11:20:00+03:00",
                "error_reason": "stale_today_data",
            }
        )

        self.assertIn("Сейчас: последнее известное <b>18.0°C</b>", text)
        self.assertIn("Сегодня максимум: <b>недоступен</b>", text)
        self.assertIn("model-driven forecast сейчас недоступен", text)


if __name__ == "__main__":
    unittest.main()
