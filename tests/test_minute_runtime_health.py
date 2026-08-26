import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import core.bot_minute_runtime as mr


class RuntimeMemoryHealthTests(unittest.TestCase):
    def test_memory_high_is_alert(self):
        values = {
            "memory.current": str(3_000_000_000),
            "memory.high": str(2_500_000_000),
            "memory.max": str(4_000_000_000),
            "memory.swap.current": str(500_000_000),
            "memory.swap.max": str(512_000_000),
            "memory.events": "high 42\nmax 0\noom 0\noom_kill 0\n",
        }
        with patch.object(mr, "_read_cgroup_value", side_effect=values.get):
            health = mr.runtime_memory_health()

        self.assertEqual(health["status"], "alert")
        self.assertEqual(health["reason"], "memory_high_exceeded_or_swap_exhausted")
        self.assertGreater(health["high_ratio"], 1.0)
        self.assertEqual(health["events"]["high"], 42)

    def test_memory_margin_low_is_degraded(self):
        values = {
            "memory.current": str(2_300_000_000),
            "memory.high": str(2_500_000_000),
            "memory.max": str(4_000_000_000),
            "memory.swap.current": "0",
            "memory.swap.max": str(512_000_000),
            "memory.events": "high 0\n",
        }
        with patch.object(mr, "_read_cgroup_value", side_effect=values.get):
            health = mr.runtime_memory_health()

        self.assertEqual(health["status"], "degraded")
        self.assertEqual(health["reason"], "memory_pressure_margin_low")

    def test_missing_cgroup_is_explicitly_unavailable(self):
        with patch.object(mr, "_read_cgroup_value", return_value=None):
            health = mr.runtime_memory_health()

        self.assertEqual(health["status"], "unavailable")
        self.assertIsNone(health["current_bytes"])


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

    def test_satellite_no_hourly_coverage_stays_out_of_non_critical_issue_noise(self):
        bot_state = {
            "runtime_sources": {
                "satellite": {
                    "status": "partial",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "loaded=34 retained=0 failed=13 invalid_payloads=0 no_hourly_coverage=13",
                    "successful_cities": ["LLBG"],
                    "failed_cities": ["KLAX"],
                    "stale_after_sec": 1800,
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

        self.assertEqual(snapshot["issues"]["non_critical_source_issues"], [])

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

    def test_running_startup_cycle_clears_warmup_after_real_progress_and_fresh_core_sources(self):
        stations = {f"T{i:02d}": {"name": f"Test {i:02d}"} for i in range(47)}
        state = self._fresh_state_for(stations)
        bot_state = {
            "startup_ts": datetime(2026, 4, 17, 9, 8, 0, tzinfo=timezone.utc).timestamp(),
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
                    "last_detail": "T06:metar_noaa_primary",
                    "consecutive_failures": 0,
                    "stale_after_sec": 300,
                    "successful_cities": [f"T{i:02d}" for i in range(7)],
                    "failed_cities": [],
                },
                "models": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:09:50+00:00",
                    "last_success_at": "2026-04-17T09:09:55+00:00",
                    "last_error": None,
                    "last_detail": "loaded=47",
                    "consecutive_failures": 0,
                    "stale_after_sec": 3600,
                    "successful_cities": [f"T{i:02d}" for i in range(12)],
                    "failed_cities": [],
                },
                "forecast": {
                    "status": "fresh",
                    "last_attempt_at": "2026-04-17T09:09:55+00:00",
                    "last_success_at": "2026-04-17T09:09:58+00:00",
                    "last_error": None,
                    "last_detail": "loaded=47",
                    "consecutive_failures": 0,
                    "stale_after_sec": 7200,
                    "successful_cities": [f"T{i:02d}" for i in range(12)],
                    "failed_cities": [],
                },
            },
            "runtime_cycle": {
                "cycle_name": "station_poll",
                "started_at": "2026-04-17T09:10:00+00:00",
                "finished_at": None,
                "duration_sec": None,
                "status": "running",
                "updated_cities": [f"T{i:02d}" for i in range(7)],
                "partial_cities": [],
                "failed_cities": [],
            },
            "last_successful_cycle_at": None,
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
                stations=stations,
                state=state,
                bot_state=bot_state,
                network_health={"status": "ok", "degraded_lines": []},
                poll_interval=60,
            )

        self.assertEqual(snapshot["overall_status"], "healthy")
        self.assertEqual(snapshot["cycle"]["cycle_status"], "running")
        self.assertFalse(snapshot["issues"]["startup_warming_up"])

if __name__ == "__main__":
    unittest.main()
