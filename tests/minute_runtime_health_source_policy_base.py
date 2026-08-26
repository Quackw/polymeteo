import unittest
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from unittest.mock import patch

import core.bot_minute_runtime as mr


class MinuteRuntimeHealthSourcePolicyTestBase:
    def setUp(self):
        self._original_telegram_listener_enabled = mr.TELEGRAM_LISTENER_ENABLED
        self._original_trade_feed_runtime_file = mr.TRADE_FEED_RUNTIME_FILE
        self._tmpdir = tempfile.TemporaryDirectory()
        mr.TRADE_FEED_RUNTIME_FILE = Path(self._tmpdir.name) / "polytrade_signals.json"
        # Runtime health tests describe the listener contract itself. Keep them
        # independent from the developer's local .env, where the listener may be
        # disabled while comparing local/server deployments.
        mr.TELEGRAM_LISTENER_ENABLED = True

    def tearDown(self):
        mr.TELEGRAM_LISTENER_ENABLED = self._original_telegram_listener_enabled
        mr.TRADE_FEED_RUNTIME_FILE = self._original_trade_feed_runtime_file
        self._tmpdir.cleanup()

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
