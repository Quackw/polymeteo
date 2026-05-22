import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import bot_minute_runtime as mr


class MinuteRuntimeHealthTests(unittest.TestCase):
    def setUp(self):
        self._original_telegram_listener_enabled = mr.TELEGRAM_LISTENER_ENABLED
        # Runtime health tests describe the listener contract itself. Keep them
        # independent from the developer's local .env, where the listener may be
        # disabled while comparing local/server deployments.
        mr.TELEGRAM_LISTENER_ENABLED = True

    def tearDown(self):
        mr.TELEGRAM_LISTENER_ENABLED = self._original_telegram_listener_enabled

    def _stations(self):
        return {
            "LTAC": {"name": "Ankara"},
            "LFPG": {"name": "Paris"},
        }

    def _state(self):
        return {
            "LTAC": {
                "last_metar": {"raw": "LTAC"},
                "last_metar_raw": "LTAC 171120Z",
                "metar_age_min": 8,
                "model_max_avg": 20.6,
                "runtime_last_attempt_at": "2026-04-17T09:00:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:00:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:00:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:00:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            },
            "LFPG": {
                "last_metar": {"raw": "LFPG"},
                "last_metar_raw": "LFPG 171120Z",
                "metar_age_min": 40,
                "model_max_avg": None,
                "runtime_last_attempt_at": "2026-04-17T08:55:00+00:00",
                "runtime_last_success_at": "2026-04-17T08:55:00+00:00",
                "runtime_last_processed_at": "2026-04-17T08:55:05+00:00",
                "runtime_last_published_at": None,
                "runtime_status": "partial",
                "runtime_publish_status": "blocked",
                "runtime_publish_eligible": False,
                "runtime_last_error": "trade_snapshot_not_ready",
                "runtime_last_error_stage": "publish",
                "runtime_updated_sources": ["metar_noaa"],
            },
        }

    def _fresh_state_for(self, stations, *, last_success_at="2026-04-17T09:00:00+00:00"):
        return {
            icao: {
                "last_metar": {"raw": icao},
                "last_metar_raw": f"{icao} 170900Z",
                "metar_age_min": 8,
                "model_max_avg": 20.6,
                "runtime_last_attempt_at": last_success_at,
                "runtime_last_success_at": last_success_at,
                "runtime_last_processed_at": last_success_at,
                "runtime_last_published_at": last_success_at,
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_noaa"],
            }
            for icao in stations
        }

    def test_snapshot_flags_cycle_missing_and_publish_block(self):
        bot_state = {
            "runtime_sources": {
                "telegram_listener": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:00:00+00:00",
                    "last_success_at": "2026-04-17T09:00:00+00:00",
                    "last_error": None,
                    "last_detail": "updates=0",
                    "consecutive_failures": 0,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                },
                "metar_avwx": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:00:00+00:00",
                    "last_success_at": "2026-04-17T09:00:00+00:00",
                    "last_error": None,
                    "last_detail": "LTAC:primary",
                    "consecutive_failures": 0,
                    "stale_after_sec": 180,
                    "successful_cities": ["LTAC"],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T08:55:00+00:00",
                "finished_at": "2026-04-17T08:55:20+00:00",
                "duration_sec": 20.0,
                "status": "partial",
                "updated_cities": ["LTAC"],
                "partial_cities": ["LFPG"],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T08:55:20+00:00",
        }
        network_health = {"status": "ok", "degraded_lines": []}

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:00:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(mr, "_now_ts", return_value=1_776_418_200.0), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:10:00+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=self._state(),
                bot_state=bot_state,
                network_health=network_health,
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "alert")
        self.assertTrue(snapshot["issues"]["cycle_missing"])
        self.assertIn("LFPG", snapshot["issues"]["publish_blocked_cities"])
        self.assertEqual(snapshot["cities"]["LFPG"]["publish_status"], "blocked")

    def test_large_station_set_gets_scaled_cycle_stale_window(self):
        stations = {f"T{i:02d}": {"name": f"Test {i:02d}"} for i in range(13)}
        state = self._fresh_state_for(stations)
        bot_state = {
            "runtime_sources": {},
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:04:00+00:00",
                "finished_at": None,
                "duration_sec": None,
                "status": "running",
                "updated_cities": [],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:00:00+00:00",
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "stale",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:00:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
                "forecast_date": "2026-04-17",
                "status_context": {
                    "requested_forecast_date": "2026-04-22",
                    "available_forecast_date": "2026-04-17",
                },
                "error_reason": "forecast_date_mismatch:2026-04-17->2026-04-22",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 4, 0, tzinfo=timezone.utc).timestamp(),
        ), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:04:00+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=stations,
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["cycle"]["cycle_stale_after_sec"], 650)
        self.assertFalse(snapshot["issues"]["cycle_missing"])
        self.assertEqual(snapshot["issues"]["stale_cities"], [])

    def test_running_startup_cycle_is_not_missing_inside_scaled_window(self):
        stations = {f"T{i:02d}": {"name": f"Test {i:02d}"} for i in range(13)}
        state = self._fresh_state_for(stations)
        bot_state = {
            "startup_ts": datetime(2026, 4, 17, 8, 58, 0, tzinfo=timezone.utc).timestamp(),
            "runtime_sources": {},
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:00:00+00:00",
                "finished_at": None,
                "duration_sec": None,
                "status": "running",
                "updated_cities": [],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": None,
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "stale",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:00:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
                "forecast_date": "2026-04-17",
                "status_context": {
                    "requested_forecast_date": "2026-04-22",
                    "available_forecast_date": "2026-04-17",
                },
                "error_reason": "forecast_date_mismatch:2026-04-17->2026-04-22",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 6, 0, tzinfo=timezone.utc).timestamp(),
        ), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:06:00+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=stations,
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["cycle"]["cycle_stale_after_sec"], 650)
        self.assertEqual(snapshot["cycle"]["cycle_running_age_seconds"], 360)
        self.assertFalse(snapshot["issues"]["cycle_missing"])
        self.assertEqual(snapshot["overall_status"], "healthy")

    def test_large_station_set_still_flags_truly_stuck_cycle(self):
        stations = {f"T{i:02d}": {"name": f"Test {i:02d}"} for i in range(13)}
        state = self._fresh_state_for(stations)
        bot_state = {
            "runtime_sources": {},
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:00:00+00:00",
                "finished_at": None,
                "duration_sec": None,
                "status": "running",
                "updated_cities": [],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:00:00+00:00",
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "stale",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:00:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
                "forecast_date": "2026-04-17",
                "status_context": {
                    "requested_forecast_date": "2026-04-22",
                    "available_forecast_date": "2026-04-17",
                },
                "error_reason": "forecast_date_mismatch:2026-04-17->2026-04-22",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 12, 0, tzinfo=timezone.utc).timestamp(),
        ), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:12:00+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=stations,
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["cycle"]["cycle_stale_after_sec"], 650)
        self.assertTrue(snapshot["issues"]["cycle_missing"])

    def test_mark_cycle_start_resets_source_city_lists_between_cycles(self):
        bot_state = {
            "runtime_sources": {
                "odds": {"successful_cities": ["LLBG"], "failed_cities": ["LTFM"]},
                "metar_pipeline": {"successful_cities": ["UUWW"], "failed_cities": ["LFPG"]},
            }
        }

        with patch.object(mr, "_now_iso", return_value="2026-04-17T09:10:00+00:00"):
            mr.mark_cycle_start(bot_state)

        self.assertEqual(bot_state["runtime_sources"]["odds"]["successful_cities"], [])
        self.assertEqual(bot_state["runtime_sources"]["odds"]["failed_cities"], [])
        self.assertEqual(bot_state["runtime_sources"]["metar_pipeline"]["successful_cities"], [])
        self.assertEqual(bot_state["runtime_sources"]["metar_pipeline"]["failed_cities"], [])
        self.assertEqual(bot_state["runtime_cycle"]["started_at"], "2026-04-17T09:10:00+00:00")

    def test_mark_source_partial_counts_recent_context_only_run_as_fresh_partial(self):
        bot_state = {"runtime_sources": {}}

        with patch.object(mr, "_now_iso", return_value="2026-04-17T09:10:00+00:00"):
            mr.mark_source_attempt(bot_state, "odds", detail="fetch_all_live_odds")
            mr.mark_source_partial(bot_state, "odds", detail="context_only=3 inactive_market=0")

        source = bot_state["runtime_sources"]["odds"]
        self.assertEqual(source["status"], "partial")
        self.assertEqual(source["last_success_at"], "2026-04-17T09:10:00+00:00")
        self.assertEqual(source["successful_cities"], [])
        self.assertEqual(source["failed_cities"], [])

    def test_ltac_source_reflects_blocked_publish(self):
        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "model_unavailable",
                "publish_status": "blocked",
                "prediction_timestamp": "2026-04-17T09:00:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
                "error_reason": "checkpoint artifact missing",
                "publish_block_reason": "checkpoint artifact missing",
            },
        ), patch.object(mr, "_now_ts", return_value=1_776_418_200.0):
            source = mr._ltac_runtime_source()

        self.assertEqual(source["status"], "blocked")
        self.assertFalse(source["publish_eligible"])
        self.assertEqual(source["last_error"], "checkpoint artifact missing")

    def test_ltac_source_maps_stale_day_mismatch_to_standby(self):
        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "stale",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:00:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
                "forecast_date": "2026-04-17",
                "status_context": {
                    "requested_forecast_date": "2026-04-22",
                    "available_forecast_date": "2026-04-17",
                },
                "error_reason": "forecast_date_mismatch:2026-04-17->2026-04-22",
            },
        ), patch.object(mr, "_now_ts", return_value=1_776_418_200.0):
            source = mr._ltac_runtime_source()

        self.assertEqual(source["status"], "standby")
        self.assertFalse(source["publish_eligible"])
        self.assertEqual(source["current_mode"], "inactive_stale_day")
        self.assertEqual(source["last_success_at"], "2026-04-17T09:00:00+00:00")
        self.assertEqual(source["failed_cities"], [])

    def test_startup_grace_marks_runtime_as_warming_up_not_alert(self):
        bot_state = {
            "startup_ts": 1_776_418_140.0,
            "runtime_sources": {
                "telegram_listener": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updates=0",
                    "consecutive_failures": 0,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {},
        }
        network_health = {"status": "ok", "degraded_lines": []}

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(mr, "_now_ts", return_value=1_776_418_200.0), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:10:00+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=self._state(),
                bot_state=bot_state,
                network_health=network_health,
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "degraded")
        self.assertTrue(snapshot["issues"]["startup_warming_up"])
        self.assertFalse(snapshot["issues"]["cycle_missing"])
        self.assertEqual(snapshot["cycle"]["cycle_status"], "warming_up")

    def test_ltac_source_issue_is_degraded_but_not_global_alert(self):
        bot_state = {
            "startup_ts": 1_776_418_140.0,
            "runtime_sources": {
                "telegram_listener": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updates=0",
                    "consecutive_failures": 0,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:10:00+00:00",
                "finished_at": "2026-04-17T09:10:18+00:00",
                "duration_sec": 18.0,
                "status": "fresh",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:10:18+00:00",
        }
        network_health = {"status": "ok", "degraded_lines": []}
        state = self._state()
        state["LTAC"].update(
            {
                "runtime_last_attempt_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:49:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:49:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )
        state["LFPG"].update(
            {
                "metar_age_min": 7,
                "runtime_last_attempt_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:49:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:49:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "model_unavailable",
                "publish_status": "blocked",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
                "error_reason": "checkpoint artifact missing",
                "publish_block_reason": "checkpoint artifact missing",
            },
        ), patch.object(mr, "_now_ts", return_value=1_776_417_040.0), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:10:40+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health=network_health,
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertNotIn("ltac_published_surface", snapshot["issues"]["publish_blocked_sources"])
        self.assertIn("ltac_published_surface", snapshot["issues"]["non_critical_source_issues"])

    def test_runtime_turns_healthy_after_first_successful_cycle(self):
        startup_ts = datetime(2026, 4, 17, 9, 9, 20, tzinfo=timezone.utc).timestamp()
        now_ts = datetime(2026, 4, 17, 9, 10, 20, tzinfo=timezone.utc).timestamp()
        state = self._state()
        state["LTAC"].update(
            {
                "runtime_last_attempt_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:10:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:10:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )
        state["LFPG"].update(
            {
                "metar_age_min": 7,
                "runtime_last_attempt_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:10:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:10:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )
        bot_state = {
            "startup_ts": startup_ts,
            "runtime_sources": {
                "telegram_listener": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updates=0",
                    "consecutive_failures": 0,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:10:00+00:00",
                "finished_at": "2026-04-17T09:10:18+00:00",
                "duration_sec": 18.0,
                "status": "fresh",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:10:18+00:00",
        }
        network_health = {"status": "ok", "degraded_lines": []}

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(mr, "_now_ts", return_value=now_ts), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:10:20+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health=network_health,
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertFalse(snapshot["issues"]["cycle_missing"])
        self.assertFalse(snapshot["issues"]["startup_warming_up"])
        self.assertEqual(snapshot["cycle"]["cycle_status"], "fresh")

    def test_disabled_telegram_listener_is_not_reported_as_stale(self):
        state = self._state()
        state["LFPG"].update(
            {
                "metar_age_min": 7,
                "runtime_last_attempt_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:10:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:10:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )
        bot_state = {
            "runtime_sources": {
                "telegram_listener": {
                    "status": "failed",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": None,
                    "last_error": "HTTP 409",
                    "last_detail": "getUpdates",
                    "consecutive_failures": 4,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                }
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:10:00+00:00",
                "finished_at": "2026-04-17T09:10:18+00:00",
                "duration_sec": 18.0,
                "status": "fresh",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:10:18+00:00",
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(mr, "_now_ts", return_value=datetime(2026, 4, 17, 9, 10, 20, tzinfo=timezone.utc).timestamp()), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:10:20+00:00",
        ), patch.object(mr, "TELEGRAM_LISTENER_ENABLED", False):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertFalse(snapshot["issues"]["listener_stale"])
        self.assertNotIn("telegram_listener", snapshot["sources"])

    def test_recent_telegram_listener_failure_is_treated_as_transient(self):
        state = self._state()
        for icao in ("LTAC", "LFPG"):
            state[icao].update(
                {
                    "metar_age_min": 7,
                    "runtime_last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "runtime_last_success_at": "2026-04-17T09:10:00+00:00",
                    "runtime_last_processed_at": "2026-04-17T09:10:10+00:00",
                    "runtime_last_published_at": "2026-04-17T09:10:10+00:00",
                    "runtime_status": "fresh",
                    "runtime_publish_status": "updated",
                    "runtime_publish_eligible": True,
                    "runtime_last_error": None,
                    "runtime_last_error_stage": None,
                    "runtime_updated_sources": ["metar_noaa"],
                }
            )
        bot_state = {
            "runtime_sources": {
                "telegram_listener": {
                    "status": "failed",
                    "last_attempt_at": "2026-04-17T09:10:20+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": "Connection reset by peer",
                    "last_detail": "getUpdates",
                    "consecutive_failures": 1,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:10:00+00:00",
                "finished_at": "2026-04-17T09:10:18+00:00",
                "duration_sec": 18.0,
                "status": "success",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:10:18+00:00",
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 10, 20, tzinfo=timezone.utc).timestamp(),
        ), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:10:20+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertFalse(snapshot["issues"]["listener_stale"])
        self.assertNotIn("telegram_listener", snapshot["issues"]["failed_sources"])
        self.assertEqual(snapshot["sources"]["telegram_listener"]["status"], "fresh")
        self.assertTrue(snapshot["sources"]["telegram_listener"]["transient_failure_graced"])

    def test_telegram_listener_failure_after_grace_is_reported(self):
        state = self._state()
        for icao in ("LTAC", "LFPG"):
            state[icao].update(
                {
                    "metar_age_min": 7,
                    "runtime_last_attempt_at": "2026-04-17T09:13:00+00:00",
                    "runtime_last_success_at": "2026-04-17T09:13:00+00:00",
                    "runtime_last_processed_at": "2026-04-17T09:13:10+00:00",
                    "runtime_last_published_at": "2026-04-17T09:13:10+00:00",
                    "runtime_status": "fresh",
                    "runtime_publish_status": "updated",
                    "runtime_publish_eligible": True,
                    "runtime_last_error": None,
                    "runtime_last_error_stage": None,
                    "runtime_updated_sources": ["metar_noaa"],
                }
            )
        bot_state = {
            "runtime_sources": {
                "telegram_listener": {
                    "status": "failed",
                    "last_attempt_at": "2026-04-17T09:13:30+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": "Connection reset by peer",
                    "last_detail": "getUpdates",
                    "consecutive_failures": 4,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:13:00+00:00",
                "finished_at": "2026-04-17T09:13:18+00:00",
                "duration_sec": 18.0,
                "status": "success",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:13:18+00:00",
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:13:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 13, 30, tzinfo=timezone.utc).timestamp(),
        ), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:13:30+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "alert")
        self.assertTrue(snapshot["issues"]["listener_stale"])
        self.assertIn("telegram_listener", snapshot["issues"]["failed_sources"])
        self.assertFalse(snapshot["sources"]["telegram_listener"]["transient_failure_graced"])

    def test_metar_leg_failure_is_non_critical_when_metar_pipeline_is_fresh(self):
        state = self._state()
        state["LTAC"].update(
            {
                "metar_age_min": 7,
                "runtime_last_attempt_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:10:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:10:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )
        state["LFPG"].update(
            {
                "metar_age_min": 7,
                "runtime_last_attempt_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:10:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:10:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:10:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )
        bot_state = {
            "runtime_sources": {
                "telegram_listener": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updates=0",
                    "consecutive_failures": 0,
                    "stale_after_sec": 90,
                    "successful_cities": [],
                    "failed_cities": [],
                },
                "metar_pipeline": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "LFPG:metar_avwx_primary",
                    "current_mode": "aviationweather_fallback",
                    "consecutive_failures": 0,
                    "stale_after_sec": 300,
                    "successful_cities": ["LFPG"],
                    "failed_cities": [],
                },
                "metar_noaa": {
                    "status": "failed",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T08:10:00+00:00",
                    "last_error": "noaa metar unavailable",
                    "last_detail": "LFPG:fallback",
                    "current_mode": "down",
                    "consecutive_failures": 12,
                    "stale_after_sec": 300,
                    "successful_cities": ["LFPG"],
                    "failed_cities": ["LFPG"],
                },
                "metar_checkwx": {
                    "status": "failed",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": None,
                    "last_error": "checkwx unavailable",
                    "last_detail": "LFPG:secondary",
                    "current_mode": "down",
                    "consecutive_failures": 3,
                    "stale_after_sec": 300,
                    "successful_cities": [],
                    "failed_cities": ["LFPG"],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:10:00+00:00",
                "finished_at": "2026-04-17T09:10:18+00:00",
                "duration_sec": 18.0,
                "status": "fresh",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:10:18+00:00",
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(mr, "_now_ts", return_value=datetime(2026, 4, 17, 9, 10, 20, tzinfo=timezone.utc).timestamp()), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:10:20+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertNotIn("metar_noaa", snapshot["issues"]["failed_sources"])
        self.assertNotIn("metar_checkwx", snapshot["issues"]["failed_sources"])
        self.assertNotIn("metar_noaa", snapshot["issues"]["non_critical_source_issues"])
        self.assertEqual(snapshot["sources"]["metar_pipeline"]["health_state"], "healthy")
        self.assertEqual(snapshot["sources"]["metar_pipeline"]["current_mode"], "aviationweather_fallback")
        self.assertNotIn("telegram_listener", snapshot["issues"]["failed_sources"])
        self.assertNotIn("telegram_listener", snapshot["issues"]["stale_sources"])

    def test_repeated_degraded_state_does_not_spam_logs(self):
        bot_state = {}
        calls = []
        incidents = [
            {
                "key": "source:telegram_listener",
                "severity": "warning",
                "summary": "telegram listener stale",
                "message": "WATCHDOG WARNING: telegram listener stale for 8m, bot loop alive",
                "payload": {"source": {"name": "telegram_listener"}},
            }
        ]

        with patch.object(mr, "_now_ts", side_effect=[1000.0, 1005.0]):
            first = mr.emit_watchdog_incidents(bot_state, incidents, log_fn=lambda level, message, payload=None: calls.append((level, message)))
            second = mr.emit_watchdog_incidents(bot_state, incidents, log_fn=lambda level, message, payload=None: calls.append((level, message)))

        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        self.assertEqual(len(calls), 1)

    def test_state_transition_logs_escalation_and_recovery_once(self):
        bot_state = {}
        calls = []
        warning_incident = [
            {
                "key": "source:models",
                "severity": "warning",
                "summary": "models stale",
                "message": "WATCHDOG WARNING: models stale for 8m (source)",
                "payload": {},
            }
        ]
        error_incident = [
            {
                "key": "source:models",
                "severity": "error",
                "summary": "models failed",
                "message": "WATCHDOG ERROR: models failed for 9m (source)",
                "payload": {},
            }
        ]

        with patch.object(mr, "_now_ts", side_effect=[1000.0, 1010.0, 1020.0, 1030.0]):
            mr.emit_watchdog_incidents(bot_state, warning_incident, log_fn=lambda level, message, payload=None: calls.append((level, message)))
            mr.emit_watchdog_incidents(bot_state, error_incident, log_fn=lambda level, message, payload=None: calls.append((level, message)))
            recovered = mr.emit_watchdog_incidents(bot_state, [], log_fn=lambda level, message, payload=None: calls.append((level, message)))
            second_recovery = mr.emit_watchdog_incidents(bot_state, [], log_fn=lambda level, message, payload=None: calls.append((level, message)))

        self.assertEqual(calls[0][0], "warning")
        self.assertEqual(calls[1][0], "error")
        self.assertEqual(calls[2][0], "info")
        self.assertIn("WATCHDOG RECOVERED", calls[2][1])
        self.assertEqual(recovered[0]["severity"], "recovered")
        self.assertEqual(second_recovery, [])
        self.assertEqual(len(calls), 3)

    def test_non_critical_source_is_info_not_error(self):
        snapshot = {
            "issues": {
                "failed_sources": [],
                "stale_sources": ["ltac_published_surface"],
                "partial_sources": [],
                "publish_blocked_sources": ["ltac_published_surface"],
                "publish_blocked_cities": [],
                "startup_warming_up": False,
                "cycle_missing": False,
                "listener_stale": False,
            },
            "cycle": {"cycle_status": "fresh"},
            "sources": {
                "ltac_published_surface": {
                    "status": "blocked",
                    "age_seconds": 2040,
                    "last_error": "checkpoint artifact missing",
                }
            },
            "cities": {},
        }

        incidents = mr.build_watchdog_incidents(snapshot, {"status": "ok", "degraded_lines": []})
        ltac_incident = next(item for item in incidents if item["key"] == "source:ltac_published_surface")
        self.assertEqual(ltac_incident["severity"], "info")
        self.assertIn("non-critical", ltac_incident["message"])

    def test_non_critical_stale_source_does_not_degrade_overall_status(self):
        bot_state = {
            "runtime_sources": {
                "odds": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updated=13",
                    "consecutive_failures": 0,
                    "stale_after_sec": 1800,
                    "successful_cities": ["UUWW"],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:49:00+00:00",
                "finished_at": "2026-04-17T09:49:18+00:00",
                "duration_sec": 18.0,
                "status": "success",
                "updated_cities": ["LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:49:18+00:00",
        }
        state = self._state()
        state["LTAC"].update(
            {
                "runtime_last_attempt_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:49:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:49:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )
        state["LFPG"].update(
            {
                "metar_age_min": 7,
                "runtime_last_attempt_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_success_at": "2026-04-17T09:49:00+00:00",
                "runtime_last_processed_at": "2026-04-17T09:49:10+00:00",
                "runtime_last_published_at": "2026-04-17T09:49:10+00:00",
                "runtime_status": "fresh",
                "runtime_publish_status": "updated",
                "runtime_publish_eligible": True,
                "runtime_last_error": None,
                "runtime_last_error_stage": None,
                "runtime_updated_sources": ["taf", "metar_avwx"],
            }
        )

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 50, 20, tzinfo=timezone.utc).timestamp(),
        ), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:50:20+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertEqual(snapshot["sources"]["odds"]["status"], "stale")
        self.assertNotIn("odds", snapshot["issues"]["stale_sources"])
        self.assertIn("odds", snapshot["issues"]["non_critical_source_issues"])

    def test_city_level_live_odds_refresh_repairs_lagging_batch_source_status(self):
        bot_state = {
            "runtime_sources": {
                "odds": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updated=13",
                    "consecutive_failures": 0,
                    "stale_after_sec": 1800,
                    "successful_cities": [],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:49:00+00:00",
                "finished_at": "2026-04-17T09:49:18+00:00",
                "duration_sec": 18.0,
                "status": "success",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:49:18+00:00",
        }
        state = self._fresh_state_for(self._stations(), last_success_at="2026-04-17T09:49:00+00:00")
        state["LTAC"].update(
            {
                "odds_status": "live_quotes",
                "odds_context_status": "live",
                "odds_last_checked_at": "2026-04-17T09:49:10+00:00",
                "odds_updated_at": "2026-04-17T09:49:10+00:00",
            }
        )
        state["LFPG"].update(
            {
                "odds_status": "live_quotes",
                "odds_context_status": "live",
                "odds_last_checked_at": "2026-04-17T09:49:20+00:00",
                "odds_updated_at": "2026-04-17T09:49:20+00:00",
            }
        )

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 50, 20, tzinfo=timezone.utc).timestamp(),
        ), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:50:20+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertEqual(snapshot["sources"]["odds"]["status"], "fresh")
        self.assertEqual(snapshot["sources"]["odds"]["health_state"], "healthy")
        self.assertEqual(snapshot["sources"]["odds"]["current_mode"], "live_quotes")
        self.assertEqual(snapshot["sources"]["odds"]["last_success_at"], "2026-04-17T09:49:20+00:00")
        self.assertNotIn("odds", snapshot["issues"]["non_critical_source_issues"])

    def test_trade_feed_live_odds_sync_repairs_lagging_batch_source_status(self):
        bot_state = {
            "runtime_sources": {
                "odds": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updated=13",
                    "consecutive_failures": 0,
                    "stale_after_sec": 1800,
                    "successful_cities": [],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:49:00+00:00",
                "finished_at": "2026-04-17T09:49:18+00:00",
                "duration_sec": 18.0,
                "status": "success",
                "updated_cities": ["LTAC", "LFPG"],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": "2026-04-17T09:49:18+00:00",
        }
        trade_feed_payload = {
            "cities": [
                {
                    "icao": "LTAC",
                    "odds_status": "live_quotes",
                    "odds_last_checked_at": "2026-04-17T09:49:30+00:00",
                    "odds_updated_at": "2026-04-17T09:49:30+00:00",
                },
                {
                    "icao": "LFPG",
                    "odds_status": "unknown",
                    "updated_at_utc": "2026-04-17T09:49:35Z",
                },
            ]
        }

        source = mr.sync_odds_source_from_trade_feed(bot_state, trade_feed_payload)

        self.assertIsNotNone(source)
        self.assertEqual(bot_state["runtime_sources"]["odds"]["status"], "fresh")
        self.assertEqual(bot_state["runtime_sources"]["odds"]["last_success_at"], "2026-04-17T09:49:30+00:00")
        self.assertEqual(bot_state["runtime_sources"]["odds"]["current_mode"], "live_quotes")
        self.assertEqual(bot_state["runtime_sources"]["odds"]["successful_cities"], ["LTAC"])
        self.assertEqual(bot_state["runtime_sources"]["odds"]["failed_cities"], ["LFPG"])

        state = self._fresh_state_for(self._stations(), last_success_at="2026-04-17T09:49:00+00:00")
        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(
            mr,
            "_now_ts",
            return_value=datetime(2026, 4, 17, 9, 50, 20, tzinfo=timezone.utc).timestamp(),
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=self._stations(),
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["sources"]["odds"]["status"], "fresh")
        self.assertEqual(snapshot["sources"]["odds"]["mode_detail"], "derived_from_trade_feed")
        self.assertNotIn("odds", snapshot["issues"]["non_critical_source_issues"])

    def test_critical_source_failure_stays_error(self):
        snapshot = {
            "issues": {
                "failed_sources": ["models"],
                "stale_sources": [],
                "partial_sources": [],
                "publish_blocked_sources": [],
                "publish_blocked_cities": [],
                "startup_warming_up": False,
                "cycle_missing": False,
                "listener_stale": False,
            },
            "cycle": {"cycle_status": "fresh"},
            "sources": {
                "models": {
                    "status": "failed",
                    "age_seconds": 4200,
                    "last_error": "open-meteo unavailable",
                }
            },
            "cities": {},
        }

        incidents = mr.build_watchdog_incidents(snapshot, {"status": "ok", "degraded_lines": []})
        models_incident = next(item for item in incidents if item["key"] == "source:models")
        self.assertEqual(models_incident["severity"], "error")

    def test_startup_warmup_incident_does_not_repeat_immediately(self):
        bot_state = {}
        calls = []
        snapshot = {
            "issues": {
                "startup_warming_up": True,
                "cycle_missing": False,
                "listener_stale": False,
                "failed_sources": [],
                "stale_sources": [],
                "partial_sources": [],
                "publish_blocked_sources": [],
                "publish_blocked_cities": [],
            },
            "cycle": {"cycle_status": "warming_up", "startup_age_seconds": 45},
            "sources": {},
            "cities": {},
        }
        incidents = mr.build_watchdog_incidents(snapshot, {"status": "ok", "degraded_lines": []})
        warmup_incident = next(item for item in incidents if item["key"] == "runtime:start_warming_up")
        self.assertEqual(warmup_incident["severity"], "info")

        with patch.object(mr, "_now_ts", side_effect=[1000.0, 1020.0]):
            first = mr.emit_watchdog_incidents(bot_state, incidents, log_fn=lambda level, message, payload=None: calls.append((level, message)))
            second = mr.emit_watchdog_incidents(bot_state, incidents, log_fn=lambda level, message, payload=None: calls.append((level, message)))

        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        self.assertEqual(len(calls), 1)

    def test_trade_snapshot_not_ready_warmup_is_info(self):
        snapshot = {
            "issues": {
                "startup_warming_up": False,
                "cycle_missing": False,
                "listener_stale": False,
                "failed_sources": [],
                "stale_sources": [],
                "partial_sources": [],
                "publish_blocked_sources": [],
                "publish_blocked_cities": ["LFPG"],
            },
            "cycle": {"cycle_status": "warming_up"},
            "sources": {},
            "cities": {
                "LFPG": {
                    "publish_status": "blocked",
                    "last_error": "trade_snapshot_not_ready",
                }
            },
        }

        incidents = mr.build_watchdog_incidents(snapshot, {"status": "ok", "degraded_lines": []})
        city_incident = next(item for item in incidents if item["key"] == "city_publish:LFPG")
        self.assertEqual(city_incident["severity"], "info")

    def test_satellite_partial_is_non_critical(self):
        stations = self._stations()
        bot_state = {
            "startup_ts": 1_776_418_000.0,
            "last_successful_cycle_at": "2026-04-17T09:30:00+00:00",
            "runtime_cycle": {
                "status": "success",
                "started_at": "2026-04-17T09:29:30+00:00",
                "finished_at": "2026-04-17T09:30:00+00:00",
                "duration_sec": 30.0,
                "updated_cities": list(stations),
                "partial_cities": [],
                "failed_cities": [],
            },
            "runtime_sources": {
                "satellite": {
                    "status": "partial",
                    "last_attempt_at": "2026-04-17T09:30:00+00:00",
                    "last_success_at": "2026-04-17T09:25:00+00:00",
                    "last_error": "satellite radiation missing for some stations",
                    "last_detail": "loaded=1",
                    "consecutive_failures": 0,
                    "stale_after_sec": 1800,
                    "successful_cities": ["LTAC"],
                    "failed_cities": ["LFPG"],
                }
            },
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(mr, "_now_ts", return_value=1_776_418_200.0), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:30:00+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=stations,
                state=self._fresh_state_for(stations, last_success_at="2026-04-17T09:30:00+00:00"),
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertEqual(snapshot["issues"]["partial_sources"], [])
        self.assertIn("satellite", snapshot["issues"]["non_critical_source_issues"])

    def test_full_forecast_partial_is_non_critical_context(self):
        stations = self._stations()
        bot_state = {
            "startup_ts": 1_776_418_000.0,
            "last_successful_cycle_at": "2026-04-17T09:30:00+00:00",
            "runtime_cycle": {
                "status": "success",
                "started_at": "2026-04-17T09:29:30+00:00",
                "finished_at": "2026-04-17T09:30:00+00:00",
                "duration_sec": 30.0,
                "updated_cities": list(stations),
                "partial_cities": [],
                "failed_cities": [],
            },
            "runtime_sources": {
                "forecast": {
                    "status": "partial",
                    "last_attempt_at": "2026-04-17T09:30:00+00:00",
                    "last_success_at": "2026-04-17T09:25:00+00:00",
                    "last_error": None,
                    "last_detail": "loaded=22 failed=2",
                    "consecutive_failures": 2,
                    "stale_after_sec": 7200,
                    "successful_cities": ["LTAC"],
                    "failed_cities": ["LFPG"],
                }
            },
        }

        with patch.object(
            mr,
            "read_ltac_model_snapshot",
            return_value={
                "status": "success",
                "publish_status": "published",
                "prediction_timestamp": "2026-04-17T09:10:00+00:00",
                "fallback_used": False,
                "source_kind": "canonical_published_surface",
            },
        ), patch.object(mr, "_now_ts", return_value=1_776_418_200.0), patch.object(
            mr,
            "_now_iso",
            return_value="2026-04-17T09:30:00+00:00",
        ):
            snapshot = mr.build_minute_runtime_snapshot(
                stations=stations,
                state=self._fresh_state_for(stations, last_success_at="2026-04-17T09:30:00+00:00"),
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertEqual(snapshot["issues"]["partial_sources"], [])
        self.assertIn("forecast", snapshot["issues"]["non_critical_source_issues"])

    def test_recovery_logged_once_for_non_critical_ltac(self):
        bot_state = {}
        calls = []
        incidents = [
            {
                "key": "source:ltac_published_surface",
                "severity": "info",
                "summary": "ltac_published_surface blocked",
                "message": "WATCHDOG INFO: ltac_published_surface blocked for 34m (non-critical)",
                "payload": {},
                "repeat_sec": 3600,
            }
        ]

        with patch.object(mr, "_now_ts", side_effect=[1000.0, 1010.0, 1020.0]):
            mr.emit_watchdog_incidents(bot_state, incidents, log_fn=lambda level, message, payload=None: calls.append((level, message)))
            recovered = mr.emit_watchdog_incidents(bot_state, [], log_fn=lambda level, message, payload=None: calls.append((level, message)))
            second_recovery = mr.emit_watchdog_incidents(bot_state, [], log_fn=lambda level, message, payload=None: calls.append((level, message)))

        self.assertEqual(recovered[0]["severity"], "recovered")
        self.assertEqual(second_recovery, [])
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
