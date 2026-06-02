import unittest
import copy
import json
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from unittest.mock import patch

import polymeteo_unified as pm
import project_runtime as pr


class RuntimeHealthTests(unittest.TestCase):
    def setUp(self):
        self.orig_network_health = dict(pr._network_health)
        self.orig_last_log = dict(pr._last_log_by_key)
        self.orig_recent_update_ids = deque(pm.bot_state.get("recent_update_ids", deque()), maxlen=500)
        self.orig_recent_update_id_set = set(pm.bot_state.get("recent_update_id_set", set()))
        self.orig_recent_callback_ids = deque(pm.bot_state.get("recent_callback_ids", deque()), maxlen=500)
        self.orig_recent_callback_id_set = set(pm.bot_state.get("recent_callback_id_set", set()))
        self.orig_recent_callback_actions = dict(pm.bot_state.get("recent_callback_actions", {}))
        self.station_icao = "EHAM"
        self.orig_station_state = {
            "day_max": pm.state[self.station_icao].get("day_max"),
            "day_max_time_local": pm.state[self.station_icao].get("day_max_time_local"),
            "day_max_hour_local": pm.state[self.station_icao].get("day_max_hour_local"),
            "day_max_time_unknown": pm.state[self.station_icao].get("day_max_time_unknown"),
            "day_state_date": pm.state[self.station_icao].get("day_state_date"),
            "predicted_max": pm.state[self.station_icao].get("predicted_max"),
            "forecast_decision": copy.deepcopy(pm.state[self.station_icao].get("forecast_decision")),
            "confidence": pm.state[self.station_icao].get("confidence"),
            "last_taf_info": copy.deepcopy(pm.state[self.station_icao].get("last_taf_info")),
            "last_source_qc_info": copy.deepcopy(pm.state[self.station_icao].get("last_source_qc_info")),
            "last_source_reliability_info": copy.deepcopy(pm.state[self.station_icao].get("last_source_reliability_info")),
            "model_max_avg": pm.state[self.station_icao].get("model_max_avg"),
            "model_max_range": copy.deepcopy(pm.state[self.station_icao].get("model_max_range")),
            "model_maxes": copy.deepcopy(pm.state[self.station_icao].get("model_maxes")),
            "model_maxes_tomorrow": copy.deepcopy(pm.state[self.station_icao].get("model_maxes_tomorrow")),
            "model_maxes_by_day": copy.deepcopy(pm.state[self.station_icao].get("model_maxes_by_day")),
            "model_cycle_updated_at": pm.state[self.station_icao].get("model_cycle_updated_at"),
            "last_temperature_contract": copy.deepcopy(pm.state[self.station_icao].get("last_temperature_contract")),
            "last_metar": copy.deepcopy(pm.state[self.station_icao].get("last_metar")),
            "stats_log": copy.deepcopy(pm.state[self.station_icao].get("stats_log")),
            "verification_counters": copy.deepcopy(pm.state[self.station_icao].get("verification_counters")),
            "last_verification_row_id": pm.state[self.station_icao].get("last_verification_row_id"),
            "last_verification_date": pm.state[self.station_icao].get("last_verification_date"),
            "alerted": set(pm.state[self.station_icao].get("alerted", set())),
            "_last_used_taf_tx": pm.state[self.station_icao].get("_last_used_taf_tx"),
            "last_boundary_risk_info": pm.state[self.station_icao].get("last_boundary_risk_info"),
            "last_signal_snapshot": pm.state[self.station_icao].get("last_signal_snapshot"),
            "best_signal_snapshot": pm.state[self.station_icao].get("best_signal_snapshot"),
            "decision_timeline": list(pm.state[self.station_icao].get("decision_timeline", [])),
        }
        try:
            self.orig_offset_file = pm.TELEGRAM_OFFSET_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_offset_file = None
        try:
            self.orig_day_state_file = pm.DAY_STATE_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_day_state_file = None
        try:
            self.orig_day_state_floor_file = pm.DAY_STATE_FLOOR_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_day_state_floor_file = None
        try:
            self.orig_day_state_regression_audit_file = pm.DAY_STATE_REGRESSION_AUDIT_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_day_state_regression_audit_file = None
        pr._network_health.clear()
        pr._last_log_by_key.clear()
        pm.bot_state["recent_update_ids"] = deque(maxlen=500)
        pm.bot_state["recent_update_id_set"] = set()
        pm.bot_state["recent_callback_ids"] = deque(maxlen=500)
        pm.bot_state["recent_callback_id_set"] = set()
        pm.bot_state["recent_callback_actions"] = {}

    def tearDown(self):
        pr._network_health.clear()
        pr._network_health.update(self.orig_network_health)
        pr._last_log_by_key.clear()
        pr._last_log_by_key.update(self.orig_last_log)
        pm.bot_state["recent_update_ids"] = deque(self.orig_recent_update_ids, maxlen=500)
        pm.bot_state["recent_update_id_set"] = set(self.orig_recent_update_id_set)
        pm.bot_state["recent_callback_ids"] = deque(self.orig_recent_callback_ids, maxlen=500)
        pm.bot_state["recent_callback_id_set"] = set(self.orig_recent_callback_id_set)
        pm.bot_state["recent_callback_actions"] = dict(self.orig_recent_callback_actions)
        for key, value in self.orig_station_state.items():
            if key == "alerted":
                pm.state[self.station_icao][key] = set(value)
            elif key == "decision_timeline":
                pm.state[self.station_icao][key] = list(value)
            else:
                pm.state[self.station_icao][key] = value
        if self.orig_offset_file is None:
            try:
                pm.TELEGRAM_OFFSET_FILE.unlink()
            except Exception:
                pass
        else:
            pm.TELEGRAM_OFFSET_FILE.write_text(self.orig_offset_file, encoding="utf-8")
        if self.orig_day_state_file is None:
            try:
                pm.DAY_STATE_FILE.unlink()
            except Exception:
                pass
        else:
            pm.DAY_STATE_FILE.write_text(self.orig_day_state_file, encoding="utf-8")
        if self.orig_day_state_floor_file is None:
            try:
                pm.DAY_STATE_FLOOR_FILE.unlink()
            except Exception:
                pass
        else:
            pm.DAY_STATE_FLOOR_FILE.write_text(self.orig_day_state_floor_file, encoding="utf-8")
        if self.orig_day_state_regression_audit_file is None:
            try:
                pm.DAY_STATE_REGRESSION_AUDIT_FILE.unlink()
            except Exception:
                pass
        else:
            pm.DAY_STATE_REGRESSION_AUDIT_FILE.write_text(self.orig_day_state_regression_audit_file, encoding="utf-8")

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

    def test_poll_station_rebuilds_snapshot_when_metar_unchanged_but_signal_missing(self):
        icao = self.station_icao
        st = pm.state[icao]
        keys = [
            "last_metar_raw",
            "last_metar",
            "last_signal_snapshot",
            "runtime_last_published_at",
            "runtime_publish_status",
            "runtime_publish_eligible",
            "last_taf_raw",
            "wu_temp",
            "last_wu_obs",
            "temp_history",
            "wind_history",
            "pressure_history",
            "day_max",
            "day_max_time_local",
            "day_max_hour_local",
            "day_max_time_unknown",
            "prev_wind_label",
            "prev_has_rain",
            "metar_fail_count",
            "last_factors",
            "_last_used_taf_tx",
        ]
        backup = {key: copy.deepcopy(st.get(key)) for key in keys}
        raw = "EHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG"
        metar = {
            "raw": raw,
            "obs_age_min": 5,
            "time_utc": "11:20",
            "temp_c": 12,
            "temp_c_precise": 12.0,
            "dewpoint_c": 6,
            "dewpoint_c_precise": 6.0,
            "wind_dir": 90,
            "wind_kt": 10,
            "wind_gust": None,
            "phenomena": "",
            "visibility_m": 9999,
            "sky": "SKC",
            "cavok": True,
        }
        st.update(
            {
                "last_metar_raw": raw,
                "last_metar": None,
                "last_signal_snapshot": None,
                "runtime_last_published_at": None,
                "runtime_publish_status": "unknown",
                "runtime_publish_eligible": False,
                "last_taf_raw": "",
                "wu_temp": None,
                "last_wu_obs": None,
                "temp_history": [],
                "wind_history": [],
                "pressure_history": [],
                "day_max": None,
                "day_max_time_local": None,
                "day_max_hour_local": None,
                "day_max_time_unknown": False,
                "prev_wind_label": None,
                "prev_has_rain": None,
                "metar_fail_count": 0,
                "last_factors": {},
                "_last_used_taf_tx": False,
            }
        )

        calls = {"refresh": 0}

        def fake_refresh(*_args, **_kwargs):
            calls["refresh"] += 1
            st["last_signal_snapshot"] = {"timestamp_utc": "13:00", "source": "poll"}
            return {"timestamp_utc": "13:00", "source": "poll"}

        try:
            with patch.object(pm, "fetch", return_value=None), \
                 patch.object(pm, "fetch_avwx", return_value=metar), \
                 patch.object(pm, "parse_taf", return_value={}), \
                 patch.object(pm, "get_temp", return_value=(12.0, True)), \
                 patch.object(pm, "predict_max", return_value=(12.5, {"wind_label": "другой", "peak_locked": False, "past_peak": False})), \
                 patch.object(pm, "get_forecast_hour", return_value={}), \
                 patch.object(pm, "refresh_trade_snapshot", side_effect=fake_refresh), \
                 patch.object(pm, "_update_source_quality_state", return_value=({}, {})), \
                 patch.object(pm, "get_nearby_for_card", return_value=[]), \
                 patch.object(pm, "check_alerts", return_value=None), \
                 patch.object(pm, "save_day_state", return_value=None), \
                 patch.object(pm, "send_tg", return_value=None):
                result = pm.poll_station(icao)

            self.assertEqual(calls["refresh"], 1)
            self.assertEqual(result["reason"], "updated")
            self.assertEqual(st["runtime_publish_status"], "updated")
            self.assertTrue(st["runtime_publish_eligible"])
        finally:
            for key, value in backup.items():
                st[key] = value

    def test_poll_station_keeps_unchanged_metar_publish_ready_when_signal_exists(self):
        icao = self.station_icao
        st = pm.state[icao]
        keys = [
            "last_metar_raw",
            "last_metar",
            "last_signal_snapshot",
            "runtime_last_published_at",
            "runtime_publish_status",
            "runtime_publish_eligible",
            "metar_age_min",
            "metar_time_utc",
            "metar_fail_count",
            "wu_temp",
            "wu_time_utc",
            "last_wu_obs",
        ]
        backup = {key: copy.deepcopy(st.get(key)) for key in keys}
        raw = "EHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG"
        metar = {
            "raw": raw,
            "obs_age_min": 7,
            "time_utc": "11:20",
            "temp_c": 12,
            "wind_dir": 90,
            "wind_kt": 10,
            "wind_gust": None,
            "phenomena": "",
            "visibility_m": 9999,
            "sky": "SKC",
            "cavok": True,
        }
        st.update(
            {
                "last_metar_raw": raw,
                "last_metar": {"raw": raw},
                "last_signal_snapshot": {"timestamp_utc": "12:58", "source": "poll"},
                "runtime_last_published_at": "2026-04-17T12:58:00+00:00",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "metar_age_min": 3,
                "metar_time_utc": "11:10",
                "metar_fail_count": 0,
                "wu_temp": 12,
                "wu_time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "last_wu_obs": {"obs_epoch": int(datetime.now(timezone.utc).timestamp()), "temp": 12},
            }
        )

        try:
            with patch.object(pm, "fetch", return_value=None), \
                 patch.object(pm, "fetch_avwx", return_value=metar), \
                 patch.object(pm, "refresh_trade_snapshot", side_effect=AssertionError("refresh_trade_snapshot should not run for publish-ready unchanged METAR")):
                result = pm.poll_station(icao)

            self.assertEqual(result["reason"], "metar_unchanged")
            self.assertEqual(st["runtime_publish_status"], "unchanged")
            self.assertTrue(st["runtime_publish_eligible"])
            self.assertEqual(st["metar_age_min"], 7)
            self.assertEqual(st["metar_time_utc"], "11:20")
        finally:
            for key, value in backup.items():
                st[key] = value

    def test_poll_station_uses_cached_last_good_metar_when_live_sources_fail(self):
        icao = self.station_icao
        st = pm.state[icao]
        keys = [
            "last_metar_raw",
            "last_metar",
            "last_good_metar_raw",
            "last_good_metar",
            "last_good_metar_source",
            "last_good_metar_at",
            "last_signal_snapshot",
            "runtime_last_published_at",
            "runtime_publish_status",
            "runtime_publish_eligible",
            "runtime_status",
            "metar_age_min",
            "metar_time_utc",
            "metar_fail_count",
            "last_taf_raw",
            "temp_history",
            "wind_history",
            "pressure_history",
            "day_max",
            "day_max_time_local",
            "day_max_hour_local",
            "day_max_time_unknown",
            "prev_wind_label",
            "prev_has_rain",
            "last_factors",
            "_last_used_taf_tx",
        ]
        backup = {key: copy.deepcopy(st.get(key)) for key in keys}
        cached_metar = {
            "raw": "EHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG",
            "obs_age_min": 12,
            "time_utc": "11:20",
            "temp_c": 12,
            "temp_c_precise": 12.0,
            "dewpoint_c": 6,
            "dewpoint_c_precise": 6.0,
            "wind_dir": 90,
            "wind_kt": 10,
            "wind_gust": None,
            "phenomena": "",
            "visibility_m": 9999,
            "sky": "SKC",
            "cavok": True,
            "source": "AviationWX",
        }
        st.update(
            {
                "last_metar_raw": cached_metar["raw"],
                "last_metar": copy.deepcopy(cached_metar),
                "last_good_metar_raw": cached_metar["raw"],
                "last_good_metar": copy.deepcopy(cached_metar),
                "last_good_metar_source": "metar_avwx",
                "last_good_metar_at": "2026-04-17T11:20:00+00:00",
                "last_signal_snapshot": {"timestamp_utc": "12:58", "source": "poll"},
                "runtime_last_published_at": "2026-04-17T12:58:00+00:00",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_status": "fresh",
                "metar_age_min": 12,
                "metar_time_utc": "11:20",
                "metar_fail_count": 0,
                "last_taf_raw": "",
                "temp_history": [],
                "wind_history": [],
                "pressure_history": [],
                "day_max": None,
                "day_max_time_local": None,
                "day_max_hour_local": None,
                "day_max_time_unknown": False,
                "prev_wind_label": None,
                "prev_has_rain": None,
                "last_factors": {},
                "_last_used_taf_tx": False,
            }
        )

        try:
            with patch.object(pm, "fetch", return_value=None), \
                 patch.object(pm, "fetch_avwx", return_value=None), \
                 patch.object(pm, "parse_taf", return_value={}), \
                 patch.object(pm, "get_temp", return_value=(12.0, True)), \
                 patch.object(pm, "predict_max", return_value=(12.5, {"wind_label": "другой", "peak_locked": False, "past_peak": False, "use_taf_tx": False})), \
                 patch.object(pm, "get_forecast_hour", return_value={}), \
                 patch.object(pm, "refresh_trade_snapshot", return_value={"timestamp_utc": "13:00", "source": "poll"}), \
                 patch.object(pm, "_update_source_quality_state", return_value=({}, {})), \
                 patch.object(pm, "get_nearby_for_card", return_value=[]), \
                 patch.object(pm, "check_alerts", return_value=None), \
                 patch.object(pm, "save_day_state", return_value=None), \
                 patch.object(pm, "send_tg", return_value=None):
                result = pm.poll_station(icao)

            self.assertEqual(result["reason"], "metar_cached_fallback")
            self.assertEqual(st["runtime_status"], "partial")
            self.assertEqual(st["runtime_publish_status"], "degraded")
            self.assertIn("/ cache", st["last_metar"]["source"])
            self.assertEqual(st["metar_fail_count"], 1)
        finally:
            for key, value in backup.items():
                st[key] = value

    def test_poll_station_uses_noaa_fallback_when_aviationweather_unavailable(self):
        icao = self.station_icao
        st = pm.state[icao]
        keys = [
            "last_metar_raw",
            "last_metar",
            "last_good_metar_raw",
            "last_good_metar",
            "last_good_metar_source",
            "last_good_metar_at",
            "last_signal_snapshot",
            "runtime_last_published_at",
            "runtime_publish_status",
            "runtime_publish_eligible",
            "runtime_status",
            "metar_age_min",
            "metar_time_utc",
            "metar_fail_count",
            "last_taf_raw",
            "temp_history",
            "wind_history",
            "pressure_history",
            "day_max",
            "day_max_time_local",
            "day_max_hour_local",
            "day_max_time_unknown",
            "prev_wind_label",
            "prev_has_rain",
            "last_factors",
            "_last_used_taf_tx",
        ]
        backup = {key: copy.deepcopy(st.get(key)) for key in keys}
        noaa_metar = {
            "raw": "EHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG",
            "obs_age_min": 4,
            "time_utc": "11:20",
            "temp_c": 12,
            "dewpoint_c": 6,
            "wind_dir": 90,
            "wind_kt": 10,
            "wind_gust": None,
            "phenomena": "",
            "visibility_m": 9999,
            "sky": "SKC",
            "cavok": True,
            "source": "NOAA txt",
        }
        st.update(
            {
                "last_metar_raw": "",
                "last_metar": None,
                "last_good_metar_raw": "",
                "last_good_metar": None,
                "last_good_metar_source": None,
                "last_good_metar_at": None,
                "last_signal_snapshot": {"timestamp_utc": "12:58", "source": "poll"},
                "runtime_last_published_at": "2026-04-17T12:58:00+00:00",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_status": "fresh",
                "metar_age_min": None,
                "metar_time_utc": None,
                "metar_fail_count": 0,
                "last_taf_raw": "",
                "temp_history": [],
                "wind_history": [],
                "pressure_history": [],
                "day_max": None,
                "day_max_time_local": None,
                "day_max_hour_local": None,
                "day_max_time_unknown": False,
                "prev_wind_label": None,
                "prev_has_rain": None,
                "last_factors": {},
                "_last_used_taf_tx": False,
            }
        )

        try:
            with patch.object(pm, "fetch", return_value="2026/04/17 11:20\nEHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG\n"), \
                 patch.object(pm, "fetch_avwx", return_value=None), \
                 patch.object(pm, "parse_metar", return_value=noaa_metar), \
                 patch.object(pm, "parse_taf", return_value={}), \
                 patch.object(pm, "get_temp", return_value=(12.0, False)), \
                 patch.object(pm, "predict_max", return_value=(12.5, {"wind_label": "другой", "peak_locked": False, "past_peak": False, "use_taf_tx": False})), \
                 patch.object(pm, "get_forecast_hour", return_value={}), \
                 patch.object(pm, "refresh_trade_snapshot", return_value={"timestamp_utc": "13:00", "source": "poll"}), \
                 patch.object(pm, "_update_source_quality_state", return_value=({}, {})), \
                 patch.object(pm, "get_nearby_for_card", return_value=[]), \
                 patch.object(pm, "check_alerts", return_value=None), \
                 patch.object(pm, "save_day_state", return_value=None), \
                 patch.object(pm, "send_tg", return_value=None):
                result = pm.poll_station(icao)

            self.assertEqual(result["reason"], "updated")
            self.assertEqual(st["runtime_status"], "fresh")
            self.assertEqual(st["last_good_metar_source"], "metar_noaa")
            self.assertEqual(st["last_metar"]["source"], "NOAA txt")
        finally:
            for key, value in backup.items():
                st[key] = value

    def test_poll_station_prefers_noaa_primary_before_other_live_sources(self):
        icao = self.station_icao
        st = pm.state[icao]
        keys = [
            "last_metar_raw",
            "last_metar",
            "last_good_metar_raw",
            "last_good_metar",
            "last_good_metar_source",
            "last_good_metar_at",
            "last_signal_snapshot",
            "runtime_last_published_at",
            "runtime_publish_status",
            "runtime_publish_eligible",
            "runtime_status",
            "metar_age_min",
            "metar_time_utc",
            "metar_fail_count",
            "last_taf_raw",
            "temp_history",
            "wind_history",
            "pressure_history",
            "day_max",
            "day_max_time_local",
            "day_max_hour_local",
            "day_max_time_unknown",
            "prev_wind_label",
            "prev_has_rain",
            "last_factors",
            "_last_used_taf_tx",
        ]
        backup = {key: copy.deepcopy(st.get(key)) for key in keys}
        noaa_metar = {
            "raw": "EHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG",
            "_source_raw": "EHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG",
            "obs_age_min": 4,
            "time_utc": "11:20",
            "temp_c": 12,
            "dewpoint_c": 6,
            "wind_dir": 90,
            "wind_kt": 10,
            "wind_gust": None,
            "phenomena": "",
            "visibility_m": 9999,
            "sky": "SKC",
            "cavok": True,
            "source": "NOAA txt",
        }
        st.update(
            {
                "last_metar_raw": "",
                "last_metar": None,
                "last_good_metar_raw": "",
                "last_good_metar": None,
                "last_good_metar_source": None,
                "last_good_metar_at": None,
                "last_signal_snapshot": {"timestamp_utc": "12:58", "source": "poll"},
                "runtime_last_published_at": "2026-04-17T12:58:00+00:00",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_status": "fresh",
                "metar_age_min": None,
                "metar_time_utc": None,
                "metar_fail_count": 0,
                "last_taf_raw": "",
                "temp_history": [],
                "wind_history": [],
                "pressure_history": [],
                "day_max": None,
                "day_max_time_local": None,
                "day_max_hour_local": None,
                "day_max_time_unknown": False,
                "prev_wind_label": None,
                "prev_has_rain": None,
                "last_factors": {},
                "_last_used_taf_tx": False,
            }
        )

        try:
            with patch.object(pm, "fetch", return_value="2026/04/17 11:20\nEHAM 171120Z 09010KT CAVOK 12/06 Q1013 NOSIG\n"), \
                 patch.object(pm, "fetch_noaa_metar", return_value=noaa_metar), \
                 patch.object(pm, "fetch_aviationweather_metar", side_effect=AssertionError("AviationWeather should not run when NOAA primary succeeds")), \
                 patch.object(pm, "parse_taf", return_value={}), \
                 patch.object(pm, "get_temp", return_value=(12.0, False)), \
                 patch.object(pm, "predict_max", return_value=(12.5, {"wind_label": "другой", "peak_locked": False, "past_peak": False, "use_taf_tx": False})), \
                 patch.object(pm, "get_forecast_hour", return_value={}), \
                 patch.object(pm, "refresh_trade_snapshot", return_value={"timestamp_utc": "13:00", "source": "poll"}), \
                 patch.object(pm, "_update_source_quality_state", return_value=({}, {})), \
                 patch.object(pm, "get_nearby_for_card", return_value=[]), \
                 patch.object(pm, "check_alerts", return_value=None), \
                 patch.object(pm, "save_day_state", return_value=None), \
                 patch.object(pm, "send_tg", return_value=None):
                result = pm.poll_station(icao)

            self.assertEqual(result["reason"], "updated")
            self.assertEqual(st["last_good_metar_source"], "metar_noaa")
            self.assertEqual(st["last_metar"]["source"], "NOAA txt")
        finally:
            for key, value in backup.items():
                st[key] = value

    def test_poll_station_uses_checkwx_secondary_when_primary_and_fallback_fail(self):
        icao = self.station_icao
        st = pm.state[icao]
        keys = [
            "last_metar_raw",
            "last_metar",
            "last_good_metar_raw",
            "last_good_metar",
            "last_good_metar_source",
            "last_good_metar_at",
            "last_signal_snapshot",
            "runtime_last_published_at",
            "runtime_publish_status",
            "runtime_publish_eligible",
            "runtime_status",
            "metar_age_min",
            "metar_time_utc",
            "metar_fail_count",
            "last_taf_raw",
            "temp_history",
            "wind_history",
            "pressure_history",
            "day_max",
            "day_max_time_local",
            "day_max_hour_local",
            "day_max_time_unknown",
            "prev_wind_label",
            "prev_has_rain",
            "last_factors",
            "_last_used_taf_tx",
        ]
        backup = {key: copy.deepcopy(st.get(key)) for key in keys}
        checkwx_metar = {
            "raw": "EHAM 171130Z 09010KT CAVOK 13/06 Q1014 NOSIG",
            "obs_age_min": 5,
            "time_utc": "11:30",
            "temp_c": 13,
            "temp_c_precise": 13.0,
            "dewpoint_c": 6,
            "dewpoint_c_precise": 6.0,
            "wind_dir": 90,
            "wind_kt": 10,
            "wind_gust": None,
            "phenomena": "",
            "visibility_m": 9999,
            "sky": "SKC",
            "cavok": True,
            "source": "CheckWX",
        }
        st.update(
            {
                "last_metar_raw": "",
                "last_metar": None,
                "last_good_metar_raw": "",
                "last_good_metar": None,
                "last_good_metar_source": None,
                "last_good_metar_at": None,
                "last_signal_snapshot": {"timestamp_utc": "12:58", "source": "poll"},
                "runtime_last_published_at": "2026-04-17T12:58:00+00:00",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_status": "fresh",
                "metar_age_min": None,
                "metar_time_utc": None,
                "metar_fail_count": 0,
                "last_taf_raw": "",
                "temp_history": [],
                "wind_history": [],
                "pressure_history": [],
                "day_max": None,
                "day_max_time_local": None,
                "day_max_hour_local": None,
                "day_max_time_unknown": False,
                "prev_wind_label": None,
                "prev_has_rain": None,
                "last_factors": {},
                "_last_used_taf_tx": False,
            }
        )

        try:
            with patch.object(pm, "CHECKWX_API_KEY", "demo"), \
                 patch.object(pm, "fetch", return_value=None), \
                 patch.object(pm, "fetch_noaa_metar", return_value=None), \
                 patch.object(pm, "fetch_aviationweather_metar", return_value=None), \
                 patch.object(pm, "fetch_checkwx_metar", return_value=checkwx_metar), \
                 patch.object(pm, "parse_taf", return_value={}), \
                 patch.object(pm, "get_temp", return_value=(13.0, True)), \
                 patch.object(pm, "predict_max", return_value=(13.5, {"wind_label": "другой", "peak_locked": False, "past_peak": False, "use_taf_tx": False})), \
                 patch.object(pm, "get_forecast_hour", return_value={}), \
                 patch.object(pm, "refresh_trade_snapshot", return_value={"timestamp_utc": "13:00", "source": "poll"}), \
                 patch.object(pm, "_update_source_quality_state", return_value=({}, {})), \
                 patch.object(pm, "get_nearby_for_card", return_value=[]), \
                 patch.object(pm, "check_alerts", return_value=None), \
                 patch.object(pm, "save_day_state", return_value=None), \
                 patch.object(pm, "send_tg", return_value=None):
                result = pm.poll_station(icao)

            self.assertEqual(result["reason"], "updated")
            self.assertEqual(st["last_good_metar_source"], "metar_checkwx")
            self.assertEqual(st["last_metar"]["source"], "CheckWX")
        finally:
            for key, value in backup.items():
                st[key] = value

    def test_poll_station_resets_fail_counter_after_live_source_recovers(self):
        icao = self.station_icao
        st = pm.state[icao]
        keys = [
            "last_metar_raw",
            "last_metar",
            "last_good_metar_raw",
            "last_good_metar",
            "last_good_metar_source",
            "last_good_metar_at",
            "last_signal_snapshot",
            "runtime_last_published_at",
            "runtime_publish_status",
            "runtime_publish_eligible",
            "runtime_status",
            "metar_age_min",
            "metar_time_utc",
            "metar_fail_count",
            "last_taf_raw",
            "temp_history",
            "wind_history",
            "pressure_history",
            "day_max",
            "day_max_time_local",
            "day_max_hour_local",
            "day_max_time_unknown",
            "prev_wind_label",
            "prev_has_rain",
            "last_factors",
            "_last_used_taf_tx",
        ]
        backup = {key: copy.deepcopy(st.get(key)) for key in keys}
        live_metar = {
            "raw": "EHAM 171220Z 09010KT CAVOK 13/06 Q1013 NOSIG",
            "obs_age_min": 2,
            "time_utc": "12:20",
            "temp_c": 13,
            "temp_c_precise": 13.1,
            "dewpoint_c": 6,
            "dewpoint_c_precise": 6.2,
            "wind_dir": 90,
            "wind_kt": 10,
            "wind_gust": None,
            "phenomena": "",
            "visibility_m": 9999,
            "sky": "SKC",
            "cavok": True,
            "source": "AviationWX",
        }
        st.update(
            {
                "last_metar_raw": "OLD",
                "last_metar": None,
                "last_good_metar_raw": "OLD",
                "last_good_metar": None,
                "last_good_metar_source": "metar_cache",
                "last_good_metar_at": "2026-04-17T11:20:00+00:00",
                "last_signal_snapshot": {"timestamp_utc": "12:58", "source": "poll"},
                "runtime_last_published_at": "2026-04-17T12:58:00+00:00",
                "runtime_publish_status": "degraded",
                "runtime_publish_eligible": False,
                "runtime_status": "partial",
                "metar_age_min": 12,
                "metar_time_utc": "11:20",
                "metar_fail_count": 3,
                "last_taf_raw": "",
                "temp_history": [],
                "wind_history": [],
                "pressure_history": [],
                "day_max": None,
                "day_max_time_local": None,
                "day_max_hour_local": None,
                "day_max_time_unknown": False,
                "prev_wind_label": None,
                "prev_has_rain": None,
                "last_factors": {},
                "_last_used_taf_tx": False,
            }
        )

        try:
            with patch.object(pm, "fetch", return_value=None), \
                 patch.object(pm, "fetch_avwx", return_value=live_metar), \
                 patch.object(pm, "parse_taf", return_value={}), \
                 patch.object(pm, "get_temp", return_value=(13.1, True)), \
                 patch.object(pm, "predict_max", return_value=(13.8, {"wind_label": "другой", "peak_locked": False, "past_peak": False, "use_taf_tx": False})), \
                 patch.object(pm, "get_forecast_hour", return_value={}), \
                 patch.object(pm, "refresh_trade_snapshot", return_value={"timestamp_utc": "13:00", "source": "poll"}), \
                 patch.object(pm, "_update_source_quality_state", return_value=({}, {})), \
                 patch.object(pm, "get_nearby_for_card", return_value=[]), \
                 patch.object(pm, "check_alerts", return_value=None), \
                 patch.object(pm, "save_day_state", return_value=None), \
                 patch.object(pm, "send_tg", return_value=None):
                result = pm.poll_station(icao)

            self.assertEqual(result["reason"], "updated")
            self.assertEqual(st["runtime_status"], "fresh")
            self.assertEqual(st["metar_fail_count"], 0)
            self.assertEqual(st["last_good_metar_source"], "metar_avwx")
        finally:
            for key, value in backup.items():
                st[key] = value

    def test_build_full_summary_survives_station_processing_error(self):
        with patch.object(pm, "iter_ui_icaos", return_value=[self.station_icao]), \
             patch.object(pm, "_analysis_station_snapshot", side_effect=NameError("modelavg")), \
             patch.object(pm, "log_event", return_value=None):
            msg = pm.build_full_summary()

        self.assertIn("АНАЛИЗ СЕЙЧАС", msg)
        self.assertIn("Данные ещё собираются", msg)


if __name__ == "__main__":
    unittest.main()
