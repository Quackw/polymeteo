import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import core.bot_minute_runtime as mr
from minute_runtime_health_source_policy_base import MinuteRuntimeHealthSourcePolicyTestBase


class MinuteRuntimeHealthSourcePolicyFollowupTests(MinuteRuntimeHealthSourcePolicyTestBase, unittest.TestCase):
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

    def test_build_snapshot_uses_runtime_trade_feed_when_city_state_lags(self):
        bot_state = {
            "runtime_sources": {
                "odds": {
                    "status": "stale",
                    "last_attempt_at": "2026-04-17T09:10:00+00:00",
                    "last_success_at": "2026-04-17T09:10:00+00:00",
                    "last_error": None,
                    "last_detail": "updated=13",
                    "consecutive_failures": 0,
                    "stale_after_sec": 1800,
                    "successful_cities": [],
                    "failed_cities": [],
                    "current_mode": "live_quotes",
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
        trade_feed_path = Path(self.id()).with_suffix(".json")
        trade_feed_path.write_text(
            """{
  "cities": [
    {
      "icao": "LTAC",
      "odds_status": "live_quotes",
      "odds_last_checked_at": "2026-04-17T09:49:35+00:00",
      "odds_updated_at": "2026-04-17T09:49:35+00:00"
    },
    {
      "icao": "LFPG",
      "odds_status": "live_quotes",
      "odds_last_checked_at": "2026-04-17T09:49:40+00:00",
      "odds_updated_at": "2026-04-17T09:49:40+00:00"
    }
  ]
}""",
            encoding="utf-8",
        )
        self.addCleanup(lambda: trade_feed_path.unlink(missing_ok=True))

        with patch.object(
            mr,
            "TRADE_FEED_RUNTIME_FILE",
            trade_feed_path,
        ), patch.object(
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

        self.assertEqual(snapshot["sources"]["odds"]["status"], "fresh")
        self.assertEqual(snapshot["sources"]["odds"]["mode_detail"], "derived_from_trade_feed")
        self.assertEqual(snapshot["sources"]["odds"]["last_success_at"], "2026-04-17T09:49:40+00:00")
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

    def test_hko_metar_unavailable_publish_block_is_info_when_it_is_the_only_runtime_alert(self):
        snapshot = {
            "issues": {
                "startup_warming_up": False,
                "cycle_missing": False,
                "listener_stale": False,
                "failed_sources": [],
                "stale_sources": [],
                "partial_sources": [],
                "publish_blocked_sources": [],
                "publish_blocked_cities": ["HKO"],
                "failed_cities": [],
                "stale_cities": [],
            },
            "cycle": {"cycle_status": "fresh"},
            "sources": {},
            "cities": {
                "HKO": {
                    "publish_status": "failed",
                    "last_error": "metar_unavailable",
                }
            },
        }

        incidents = mr.build_watchdog_incidents(snapshot, {"status": "ok", "degraded_lines": []})
        city_incident = next(item for item in incidents if item["key"] == "city_publish:HKO")
        self.assertEqual(city_incident["severity"], "info")
        self.assertEqual(city_incident["payload"]["city"]["last_error"], "metar_unavailable")

    def test_brief_telegram_listener_stale_is_info(self):
        snapshot = {
            "issues": {
                "startup_warming_up": False,
                "cycle_missing": False,
                "listener_stale": True,
                "failed_sources": [],
                "stale_sources": [],
                "partial_sources": [],
                "publish_blocked_sources": [],
                "publish_blocked_cities": [],
            },
            "cycle": {"cycle_status": "fresh"},
            "sources": {
                "telegram_listener": {
                    "status": "stale",
                    "age_seconds": 92,
                    "stale_after_sec": 90,
                }
            },
            "cities": {},
        }

        incidents = mr.build_watchdog_incidents(snapshot, {"status": "ok", "degraded_lines": []})
        listener_incident = next(item for item in incidents if item["key"] == "source:telegram_listener")
        self.assertEqual(listener_incident["severity"], "info")
        self.assertEqual(listener_incident["repeat_sec"], 3600)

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
