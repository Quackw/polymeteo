import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parent))

from runtime_health_test_base import RuntimeHealthTestBase, pm, pr


class RuntimeHealthTests(RuntimeHealthTestBase, unittest.TestCase):
    def test_classify_endpoint_maps_known_hosts(self):
        self.assertEqual(pr._classify_endpoint("https://gamma-api.polymarket.com/events"), "polymarket")
        self.assertEqual(pr._classify_endpoint("https://api.telegram.org/bot123/getUpdates"), "telegram")
        self.assertEqual(pr._classify_endpoint("https://aviationweather.gov/api/data/metar"), "aviationweather")
        self.assertEqual(pr._classify_endpoint("https://api.checkwx.com/metar/LLBG/decoded"), "checkwx")

    def test_network_snapshot_marks_endpoint_degraded_after_repeated_failures(self):
        for _ in range(3):
            pr.record_network_failure("telegram", "dns failed")

        snapshot = pr.get_network_health_snapshot()

        self.assertIn("telegram", snapshot["degraded"])
        self.assertEqual(snapshot["endpoints"]["telegram"]["consecutive_failures"], 3)

    def test_network_success_resets_degraded_state(self):
        for _ in range(3):
            pr.record_network_failure("telegram", "dns failed")
        pr.record_network_success("telegram")

        snapshot = pr.get_network_health_snapshot()

        self.assertNotIn("telegram", snapshot["degraded"])
        self.assertEqual(snapshot["endpoints"]["telegram"]["consecutive_failures"], 0)

    def test_runtime_alert_text_is_human_friendly(self):
        text = pm.build_runtime_degraded_alert(
            {
                "degraded_lines": [
                    {
                        "endpoint": "telegram",
                        "failures": 258,
                        "last_error": "dns failed",
                        "last_success_age_sec": 1107,
                        "last_failure_age_sec": 5,
                    }
                ]
            }
        )
        self.assertIn("Проблема со связью", text)
        self.assertIn("Telegram", text)
        self.assertIn("нет ответа уже примерно", text)
        self.assertNotIn("258 сбоев подряд", text)

    def test_format_watchdog_source_alert_uses_age_for_stale_and_keeps_detail_separate(self):
        text = pm.format_watchdog_source_alert(
            "model ensemble",
            {
                "status": "stale",
                "age_seconds": 3720,
                "last_error": None,
                "last_detail": "loaded=13",
            },
        )

        self.assertIn("WATCHDOG | model ensemble", text)
        self.assertIn("Статус minute pipeline: <b>stale</b>", text)
        self.assertIn("Последний успешный апдейт был", text)
        self.assertIn("1h 02m", text)
        self.assertIn("Последний batch: <code>loaded=13</code>", text)
        self.assertNotIn("Причина: <code>loaded=13</code>", text)

    def test_format_watchdog_source_alert_keeps_real_error_for_failed_source(self):
        text = pm.format_watchdog_source_alert(
            "Open-Meteo forecast",
            {
                "status": "failed",
                "age_seconds": 5400,
                "last_error": "timeout",
                "last_detail": "loaded=13",
            },
        )

        self.assertIn("Причина: <code>timeout</code>", text)
        self.assertIn("Без успешного апдейта уже", text)
        self.assertIn("Последний batch: <code>loaded=13</code>", text)

    def test_watchdog_source_labels_are_human_readable(self):
        self.assertEqual(pm.WATCHDOG_SOURCE_LABELS["models"], "модели")
        self.assertEqual(pm.WATCHDOG_SOURCE_LABELS["forecast"], "прогноз Open-Meteo")
        self.assertEqual(pm.WATCHDOG_SOURCE_LABELS["satellite"], "спутниковый слой")
        self.assertEqual(pm.WATCHDOG_SOURCE_LABELS["pws"], "частные станции (PWS)")

    def test_parse_satellite_radiation_payload_treats_nan_metadata_only_as_no_coverage(self):
        payload = pm._parse_satellite_radiation_payload(
            '{"latitude": nan, "longitude": nan, "generationtime_ms": 0.01, '
            '"utc_offset_seconds": -25200, "timezone": "America/Los_Angeles"}'
        )

        self.assertEqual(payload["status"], "missing")
        self.assertEqual(payload["reason"], "no_hourly_coverage")

    def test_parse_satellite_radiation_payload_keeps_real_json_damage_as_invalid(self):
        payload = pm._parse_satellite_radiation_payload('{"latitude": ')

        self.assertEqual(payload["status"], "invalid_payload")
        self.assertIn("json_decode_error", payload["reason"])

    def test_looks_like_satellite_no_hourly_coverage_reclassifies_invalid_metadata_preview(self):
        self.assertTrue(
            pm._looks_like_satellite_no_hourly_coverage(
                {
                    "status": "invalid_payload",
                    "raw_preview": '{"latitude":nan,"longitude":nan,"timezone":"America/Los_Angeles"}',
                }
            )
        )

    def test_telegram_offset_roundtrip(self):
        self.assertTrue(pm.save_telegram_offset(123456))
        self.assertEqual(pm.load_telegram_offset(), 123456)

    def test_should_process_telegram_update_blocks_duplicate_update_ids(self):
        self.assertTrue(pm.should_process_telegram_update(1001))
        self.assertFalse(pm.should_process_telegram_update(1001))
        self.assertTrue(pm.should_process_telegram_update(1002))

    def test_should_process_callback_event_blocks_fast_duplicate_button(self):
        self.assertTrue(pm.should_process_callback_event("cb1", "chat1", "tomorrow_mad"))
        self.assertFalse(pm.should_process_callback_event("cb2", "chat1", "tomorrow_mad"))
        self.assertTrue(pm.should_process_callback_event("cb3", "chat1", "tomorrow_par"))

    def test_reset_station_day_tracking_clears_stale_peak_fields(self):
        pm.state[self.station_icao]["day_max"] = 15.0
        pm.state[self.station_icao]["day_max_time_local"] = "17:00"
        pm.state[self.station_icao]["day_max_hour_local"] = 17.0
        pm.state[self.station_icao]["day_state_date"] = "2026-04-14"
        pm.state[self.station_icao]["decision_timeline"] = [{"decision": "BUY"}]

        pm.reset_station_day_tracking(self.station_icao, local_today="2026-04-15", persist=False)

        self.assertIsNone(pm.state[self.station_icao]["day_max"])
        self.assertIsNone(pm.state[self.station_icao]["day_max_time_local"])
        self.assertIsNone(pm.state[self.station_icao]["day_max_hour_local"])
        self.assertEqual(pm.state[self.station_icao]["day_state_date"], "2026-04-15")
        self.assertEqual(pm.state[self.station_icao]["decision_timeline"], [])

    def test_ensure_station_day_state_current_resets_previous_day_max(self):
        pm.state[self.station_icao]["day_max"] = 15.0
        pm.state[self.station_icao]["day_max_time_local"] = "17:00"
        pm.state[self.station_icao]["day_max_hour_local"] = 17.0
        pm.state[self.station_icao]["day_state_date"] = "2026-04-14"
        pm.state[self.station_icao]["forecast_decision"] = {"final_max": 15.0}

        with patch.object(pm, "append_source_verification_row", return_value="test-row"), \
             patch.object(pm, "append_closeout_audit_row", return_value="audit-row"), \
             patch.object(pm, "save_stats_log", return_value=True), \
             patch.object(pm, "save_day_state", return_value=None):
            changed = pm.ensure_station_day_state_current(
                self.station_icao,
                now_utc=datetime(2026, 4, 15, 8, 0, tzinfo=timezone.utc),
            )

        self.assertTrue(changed)
        self.assertIsNone(pm.state[self.station_icao]["day_max"])
        self.assertIsNone(pm.state[self.station_icao]["day_max_time_local"])
        self.assertEqual(pm.state[self.station_icao]["day_state_date"], "2026-04-15")

    def test_ensure_station_day_state_current_writes_live_verification_before_reset(self):
        pm.state[self.station_icao]["day_max"] = 15.0
        pm.state[self.station_icao]["day_max_time_local"] = "17:00"
        pm.state[self.station_icao]["day_max_hour_local"] = 17.0
        pm.state[self.station_icao]["day_state_date"] = "2026-04-14"
        pm.state[self.station_icao]["forecast_decision"] = {"final_max": 14.5}
        pm.state[self.station_icao]["confidence"] = 64
        pm.state[self.station_icao]["last_taf_info"] = {"tx": 16}
        pm.state[self.station_icao]["last_source_qc_info"] = {
            "source_quality_grade": "B",
            "verification_ready_flag": True,
            "metar_age_min": 10,
            "model_spread": 1.1,
            "taf_present": True,
            "wu_age_min": None,
            "pws_age_min": None,
            "nearby_count": 0,
            "source_conflict_flags": [],
            "stale_flags": [],
            "parse_flags": [],
        }
        pm.state[self.station_icao]["last_source_reliability_info"] = {}
        pm.state[self.station_icao]["last_temperature_contract"] = {
            "display_tmax": 15.0,
            "closeout_mode": True,
            "confidence_reason": "peak already locked",
            "conflict_flags": [],
        }
        pm.state[self.station_icao]["last_signal_snapshot"] = {
            "timestamp_utc": "2026-04-14T16:50:00+00:00",
            "display_tmax": 15.0,
            "forecast_max": 14.5,
            "past_peak": True,
            "closeout_mode": True,
            "hours_to_peak": None,
        }
        pm.state[self.station_icao]["last_metar"] = {"phenomena": []}
        pm.state[self.station_icao]["stats_log"] = []
        pm.state[self.station_icao]["verification_counters"] = {}

        captured_rows = []

        def _fake_append(row, path=None):
            payload = dict(row)
            payload["row_id"] = row.get("row_id") or "live:2026-04-14:EHAM"
            captured_rows.append(payload)
            return payload["row_id"]

        with patch.object(pm, "append_source_verification_row", side_effect=_fake_append), \
             patch.object(pm, "append_closeout_audit_row", return_value="audit-row"), \
             patch.object(pm, "save_stats_log", return_value=True), \
             patch.object(pm, "save_day_state", return_value=None):
            changed = pm.ensure_station_day_state_current(
                self.station_icao,
                now_utc=datetime(2026, 4, 15, 8, 0, tzinfo=timezone.utc),
            )

        self.assertTrue(changed)
        self.assertEqual(len(captured_rows), 1)
        self.assertEqual(captured_rows[0]["date_local"], "2026-04-14")
        self.assertEqual(captured_rows[0]["taf_tx_at_issue"], 16)
        self.assertEqual(pm.state[self.station_icao]["last_verification_date"], "2026-04-14")
        self.assertEqual(pm.state[self.station_icao]["last_verification_row_id"], "live:2026-04-14:EHAM")
        self.assertIsNone(pm.state[self.station_icao]["day_max"])
        self.assertEqual(pm.state[self.station_icao]["day_state_date"], "2026-04-15")

    def test_save_day_state_preserves_higher_same_day_floor(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            day_state = Path(tmpdir) / "day_state.json"
            day_floor = Path(tmpdir) / "day_state_floor.json"
            audit_file = Path(tmpdir) / "day_max_regression_audit.jsonl"
            day_state.write_text(
                json.dumps(
                    {
                        self.station_icao: {
                            "date": "2026-04-15",
                            "day_max": 18.0,
                            "day_max_time_local": "14:20",
                            "day_max_hour_local": 14.333,
                            "day_max_time_unknown": False,
                        }
                    }
                ),
                encoding="utf-8",
            )

            pm.state[self.station_icao]["day_state_date"] = "2026-04-15"
            pm.state[self.station_icao]["day_max"] = 12.0
            pm.state[self.station_icao]["day_max_time_local"] = "21:00"
            pm.state[self.station_icao]["day_max_hour_local"] = 21.0

            with patch.object(pm, "DAY_STATE_FILE", day_state), \
                 patch.object(pm, "DAY_STATE_FLOOR_FILE", day_floor), \
                 patch.object(pm, "DAY_STATE_REGRESSION_AUDIT_FILE", audit_file):
                pm.save_day_state()

            saved = json.loads(day_state.read_text(encoding="utf-8"))[self.station_icao]
            self.assertEqual(saved["day_max"], 18.0)
            self.assertEqual(saved["day_max_time_local"], "14:20")
            audit = json.loads(audit_file.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(audit["event"], "prevented_regression")
            self.assertEqual(audit["source"], "save_day_state")
            self.assertEqual(audit["candidate_max"], 12.0)
            self.assertEqual(audit["saved_max"], 18.0)

    def test_save_day_state_persists_model_snapshot(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            day_state = Path(tmpdir) / "day_state.json"
            day_floor = Path(tmpdir) / "day_state_floor.json"
            audit_file = Path(tmpdir) / "day_max_regression_audit.jsonl"
            day_state.write_text("{}", encoding="utf-8")

            pm.state[self.station_icao]["day_state_date"] = "2026-04-15"
            pm.state[self.station_icao]["day_max"] = 12.0
            pm.state[self.station_icao]["model_max_avg"] = 15.4
            pm.state[self.station_icao]["model_max_range"] = (14.8, 16.2)
            pm.state[self.station_icao]["model_maxes"] = {"gfs_seamless": 15.0, "ecmwf_ifs025": 15.8}
            pm.state[self.station_icao]["model_maxes_tomorrow"] = {"gfs_seamless": 16.0}
            pm.state[self.station_icao]["model_maxes_by_day"] = {0: {"gfs_seamless": 15.0}, 1: {"gfs_seamless": 16.0}}
            pm.state[self.station_icao]["model_cycle_updated_at"] = "2026-04-15T06:00:00+00:00"

            with patch.object(pm, "DAY_STATE_FILE", day_state), \
                 patch.object(pm, "DAY_STATE_FLOOR_FILE", day_floor), \
                 patch.object(pm, "DAY_STATE_REGRESSION_AUDIT_FILE", audit_file):
                pm.save_day_state()

            saved = json.loads(day_state.read_text(encoding="utf-8"))[self.station_icao]
            self.assertEqual(saved["model_max_avg"], 15.4)
            self.assertEqual(saved["model_max_range"], [14.8, 16.2])
            self.assertEqual(saved["model_maxes"], {"gfs_seamless": 15.0, "ecmwf_ifs025": 15.8})
            self.assertEqual(saved["model_maxes_tomorrow"], {"gfs_seamless": 16.0})
            self.assertEqual(saved["model_cycle_updated_at"], "2026-04-15T06:00:00+00:00")

    def test_save_day_state_serializes_nested_datetimes_atomically(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            day_state = Path(tmpdir) / "day_state.json"
            day_floor = Path(tmpdir) / "day_state_floor.json"
            audit_file = Path(tmpdir) / "day_max_regression_audit.jsonl"
            day_state.write_text("{}", encoding="utf-8")

            observed_at = datetime(2026, 4, 15, 9, 0, tzinfo=timezone.utc)
            pm.state[self.station_icao]["day_state_date"] = "2026-04-15"
            pm.state[self.station_icao]["day_max"] = 12.0
            pm.state[self.station_icao]["last_good_metar"] = {
                "raw": "TEST",
                "obs_dt": observed_at,
            }
            pm.state[self.station_icao]["odds_updated_at"] = observed_at

            with patch.object(pm, "DAY_STATE_FILE", day_state), \
                 patch.object(pm, "DAY_STATE_FLOOR_FILE", day_floor), \
                 patch.object(pm, "DAY_STATE_REGRESSION_AUDIT_FILE", audit_file):
                pm.save_day_state()

            saved = json.loads(day_state.read_text(encoding="utf-8"))[self.station_icao]
            self.assertEqual(saved["last_good_metar"]["obs_dt"], "2026-04-15T09:00:00+00:00")
            self.assertEqual(saved["date"], "2026-04-15")
            self.assertFalse(day_state.with_suffix(".json.tmp").exists())

    def test_apply_saved_day_max_floor_lifts_in_memory_state(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            day_state = Path(tmpdir) / "day_state.json"
            day_floor = Path(tmpdir) / "day_state_floor.json"
            audit_file = Path(tmpdir) / "day_max_regression_audit.jsonl"
            day_state.write_text("{}", encoding="utf-8")
            day_floor.write_text(
                json.dumps(
                    {
                        self.station_icao: {
                            "date": "2026-04-15",
                            "day_max": 16.5,
                            "day_max_time_local": "15:10",
                            "day_max_hour_local": 15.166,
                            "day_max_time_unknown": False,
                        }
                    }
                ),
                encoding="utf-8",
            )
            pm.state[self.station_icao]["day_state_date"] = "2026-04-15"
            pm.state[self.station_icao]["day_max"] = 11.0
            pm.state[self.station_icao]["day_max_time_local"] = "20:00"

            with patch.object(pm, "DAY_STATE_FILE", day_state), \
                 patch.object(pm, "DAY_STATE_FLOOR_FILE", day_floor), \
                 patch.object(pm, "DAY_STATE_REGRESSION_AUDIT_FILE", audit_file):
                lifted = pm._apply_saved_day_max_floor_to_state(self.station_icao, "2026-04-15")

            self.assertTrue(lifted)
            self.assertEqual(pm.state[self.station_icao]["day_max"], 16.5)
            self.assertEqual(pm.state[self.station_icao]["day_max_time_local"], "15:10")
            audit = json.loads(audit_file.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(audit["source"], "in_memory_state_floor")
            self.assertEqual(audit["candidate_max"], 11.0)

    def test_day_max_floor_accepts_new_higher_same_day_max(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            day_state = Path(tmpdir) / "day_state.json"
            day_floor = Path(tmpdir) / "day_state_floor.json"
            audit_file = Path(tmpdir) / "day_max_regression_audit.jsonl"
            day_state.write_text(
                json.dumps({self.station_icao: {"date": "2026-04-15", "day_max": 18.0}}),
                encoding="utf-8",
            )
            day_floor.write_text("{}", encoding="utf-8")
            pm.state[self.station_icao]["day_state_date"] = "2026-04-15"
            pm.state[self.station_icao]["day_max"] = 19.0
            pm.state[self.station_icao]["day_max_time_local"] = "16:00"
            pm.state[self.station_icao]["day_max_hour_local"] = 16.0

            with patch.object(pm, "DAY_STATE_FILE", day_state), \
                 patch.object(pm, "DAY_STATE_FLOOR_FILE", day_floor), \
                 patch.object(pm, "DAY_STATE_REGRESSION_AUDIT_FILE", audit_file):
                pm.save_day_state()

            saved = json.loads(day_state.read_text(encoding="utf-8"))[self.station_icao]
            floor = json.loads(day_floor.read_text(encoding="utf-8"))[self.station_icao]
            self.assertEqual(saved["day_max"], 19.0)
            self.assertEqual(floor["day_max"], 19.0)
            self.assertFalse(audit_file.exists())

    def test_check_bot_health_returns_false_when_minute_runtime_alerted(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            healthcheck = Path(tmpdir) / "healthcheck.txt"
            pid_file = Path(tmpdir) / "polymeteo.pid"
            pid_file.write_text("12345", encoding="utf-8")
            healthcheck.write_text(
                f"{datetime.now(timezone.utc).isoformat()}\nstatus=alert\n",
                encoding="utf-8",
            )

            orig_healthcheck = pm.HEALTHCHECK_FILE
            orig_pid_file = pm.PROCESS_PID_FILE
            orig_kill = pm.os.kill
            try:
                pm.HEALTHCHECK_FILE = healthcheck
                pm.PROCESS_PID_FILE = pid_file
                pm.os.kill = lambda *_args, **_kwargs: None
                self.assertFalse(pm.check_bot_health())
            finally:
                pm.HEALTHCHECK_FILE = orig_healthcheck
                pm.PROCESS_PID_FILE = orig_pid_file
                pm.os.kill = orig_kill
