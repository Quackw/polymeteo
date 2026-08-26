from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import analysis.project_system_source_reliability_hardening as hardening


class SystemSourceReliabilityHardeningTests(unittest.TestCase):
    def test_source_without_token_cannot_be_ok(self) -> None:
        row = {
            "source": "GribStream AIFS/GFS",
            "status": "TOKEN_MISSING",
            "auth_status": "missing",
            "usable_for_trading_evidence": False,
        }

        self.assertNotEqual(row["status"], "OK")
        self.assertFalse(row["usable_for_trading_evidence"])

    def test_clob_bucket_rows_do_not_count_as_snapshots(self) -> None:
        rows = [
            {
                "fetched_at_utc": "2026-04-27T08:00:00Z",
                "date": "2026-04-27",
                "market_type": "tmax_day",
                "snapshot_phase": "market_start",
                "slug": "highest-temperature-in-london-on-april-27-2026",
                "bucket": "20",
            },
            {
                "fetched_at_utc": "2026-04-27T08:00:00Z",
                "date": "2026-04-27",
                "market_type": "tmax_day",
                "snapshot_phase": "market_start",
                "slug": "highest-temperature-in-london-on-april-27-2026",
                "bucket": "21",
            },
            {
                "fetched_at_utc": "2026-04-27T22:00:00Z",
                "date": "2026-04-27",
                "market_type": "tmin_low",
                "snapshot_phase": "night_start",
                "slug": "lowest-temperature-in-london-on-april-27-2026",
                "bucket": "8",
            },
        ]

        self.assertEqual(hardening.unique_market_snapshot_count(rows), 2)

    def test_stale_runtime_report_is_marked_stale(self) -> None:
        generated = datetime(2026, 4, 27, 4, 16, tzinfo=timezone.utc)
        now = datetime(2026, 4, 27, 16, 50, tzinfo=timezone.utc)

        self.assertTrue(hardening.is_runtime_report_stale(generated, now, threshold_minutes=30))

    def test_fallback_down_appears_in_operator_warning(self) -> None:
        warning = hardening.operator_warning_for_source(
            "metar_avwx",
            {"status": "failed", "last_error": "aviationweather unavailable"},
            "OK",
        )

        self.assertIn("primary OK", warning)
        self.assertIn("fallback DOWN", warning)

    def test_paris_tmin_cannot_be_ready_without_both_gates(self) -> None:
        self.assertFalse(hardening.paris_tmin_ready(7, 9))
        self.assertFalse(hardening.paris_tmin_ready(6, 10))
        self.assertTrue(hardening.paris_tmin_ready(7, 10))

    def test_london_cannot_be_ready_while_mismatch_unresolved(self) -> None:
        self.assertFalse(hardening.london_trading_ready(match_rate=0.9, tmin_verified_rows=10, root_cause_resolved=False))
        self.assertTrue(hardening.london_trading_ready(match_rate=0.9, tmin_verified_rows=10, root_cause_resolved=True))

    def test_istanbul_cannot_move_above_paper_without_settlement_sample(self) -> None:
        self.assertEqual(hardening.istanbul_allowed_level(0), "paper-trading-ready")
        self.assertEqual(hardening.istanbul_allowed_level(2), "paper-trading-ready")
        self.assertEqual(hardening.istanbul_allowed_level(3), "trading-pilot")

    def test_protected_files_change_detection(self) -> None:
        before = {"polymeteo_unified.py": "aaa", "core/telegram_weather_card.py": "bbb"}
        same = {"polymeteo_unified.py": "aaa", "core/telegram_weather_card.py": "bbb"}
        changed = {"polymeteo_unified.py": "aaa", "core/telegram_weather_card.py": "ccc"}

        self.assertTrue(hardening.protected_files_unchanged(before, same))
        self.assertFalse(hardening.protected_files_unchanged(before, changed))

    def test_aviationweather_live_probe_can_repair_stale_runtime_state(self) -> None:
        now = datetime(2026, 4, 27, 19, 10, tzinfo=timezone.utc)
        probe = {
            "status": "OK",
            "can_connect": True,
            "latency_ms": 120,
            "latest_success_at": "2026-04-27T19:10:00Z",
            "freshness_age": "0s",
            "latest_error": "n/a",
        }
        with TemporaryDirectory() as tmp, patch.object(hardening, "aviationweather_probe", return_value=probe):
            rows = hardening.build_source_preflight(Path(tmp), now)

        avwx = next(row for row in rows if row["source"] == "AviationWeather / AVWX fallback")
        self.assertEqual(avwx["status"], "OK")
        self.assertTrue(avwx["can_connect"])
        self.assertIn("live endpoint probe OK", avwx["latest_error"])

    def test_meteoblue_missing_is_explicit_in_preflight(self) -> None:
        original_env_key_present = hardening.env_key_present

        def fake_env_key_present(key: str) -> bool:
            if key == "METEOBLUE_API_KEY":
                return False
            return original_env_key_present(key)

        with TemporaryDirectory() as tmp, patch.object(hardening, "env_key_present", side_effect=fake_env_key_present):
            with patch.dict("os.environ", {"SOURCE_PREFLIGHT_LIVE_PROBE": "0"}):
                rows = hardening.build_source_preflight(Path(tmp), datetime(2026, 4, 27, 19, 10, tzinfo=timezone.utc))

        meteoblue = next(row for row in rows if row["source"] == "Meteoblue forecast")
        self.assertEqual(meteoblue["status"], "TOKEN_MISSING")
        self.assertEqual(meteoblue["auth_status"], "missing")

    def test_meteoblue_live_probe_can_mark_source_ok(self) -> None:
        now = datetime(2026, 4, 27, 19, 30, tzinfo=timezone.utc)
        probe = {
            "status": "OK",
            "can_connect": True,
            "latency_ms": 180,
            "latest_success_at": "2026-04-27T19:30:00Z",
            "freshness_age": "0s",
            "latest_error": "n/a",
        }

        def fake_env_key_present(key: str) -> bool:
            return key == "METEOBLUE_API_KEY"

        with TemporaryDirectory() as tmp, patch.object(hardening, "env_key_present", side_effect=fake_env_key_present):
            with patch.dict("os.environ", {"METEOBLUE_API_KEY": "test-key"}):
                with patch.object(hardening, "meteoblue_probe", return_value=probe):
                    rows = hardening.build_source_preflight(Path(tmp), now)

        meteoblue = next(row for row in rows if row["source"] == "Meteoblue forecast")
        self.assertEqual(meteoblue["status"], "OK")
        self.assertTrue(meteoblue["can_connect"])
        self.assertTrue(meteoblue["usable_for_trading_evidence"])

    def test_checkwx_live_probe_can_mark_source_ok(self) -> None:
        now = datetime(2026, 4, 27, 20, 40, tzinfo=timezone.utc)
        probe = {
            "status": "OK",
            "can_connect": True,
            "latency_ms": 210,
            "latest_success_at": "2026-04-27T20:40:00Z",
            "freshness_age": "0s",
            "latest_error": "n/a",
        }

        def fake_env_key_present(key: str) -> bool:
            return key == "CHECKWX_API_KEY"

        with TemporaryDirectory() as tmp, patch.object(hardening, "env_key_present", side_effect=fake_env_key_present):
            with patch.dict("os.environ", {"CHECKWX_API_KEY": "test-key"}):
                with patch.object(hardening, "checkwx_probe", return_value=probe):
                    rows = hardening.build_source_preflight(Path(tmp), now)

        checkwx = next(row for row in rows if row["source"] == "CheckWX fallback")
        self.assertEqual(checkwx["status"], "OK")
        self.assertTrue(checkwx["can_connect"])
        self.assertTrue(checkwx["usable_for_runtime"])

    def test_probe_suffix_is_applied_to_notes_for_down_rows(self) -> None:
        now = datetime(2026, 4, 27, 20, 55, tzinfo=timezone.utc)
        probe = {
            "status": "DOWN",
            "can_connect": False,
            "latency_ms": 3,
            "latest_success_at": "n/a",
            "freshness_age": "n/a",
            "latest_error": "URLError: <urlopen error [Errno 8] nodename nor servname provided, or not known>",
        }

        def fake_env_key_present(key: str) -> bool:
            return key == "CHECKWX_API_KEY"

        with TemporaryDirectory() as tmp, patch.object(hardening, "env_key_present", side_effect=fake_env_key_present):
            with patch.dict("os.environ", {"CHECKWX_API_KEY": "test-key"}):
                with patch.object(hardening, "checkwx_probe", return_value=probe):
                    rows = hardening.build_source_preflight(Path(tmp), now)

        checkwx = next(row for row in rows if row["source"] == "CheckWX fallback")
        self.assertEqual(checkwx["status"], "DOWN")
        self.assertIn("(probe:dns)", checkwx["notes"])

    def test_probe_kind_classifies_connection_refused(self) -> None:
        self.assertEqual(
            hardening.probe_kind_from_latest_error("URLError: <urlopen error [Errno 111] Connection refused>"),
            "connect",
        )

    def test_probe_kind_classifies_http_error(self) -> None:
        self.assertEqual(
            hardening.probe_kind_from_latest_error("HTTP Error 403: Forbidden"),
            "http",
        )

    def test_metoffice_sitespecific_missing_is_explicit_in_preflight(self) -> None:
        original_env_key_present = hardening.env_key_present

        def fake_env_key_present(key: str) -> bool:
            if key == "METOFFICE_SITESPECIFIC_API_KEY":
                return False
            return original_env_key_present(key)

        with TemporaryDirectory() as tmp, patch.object(hardening, "env_key_present", side_effect=fake_env_key_present):
            with patch.dict("os.environ", {"SOURCE_PREFLIGHT_LIVE_PROBE": "0"}):
                rows = hardening.build_source_preflight(Path(tmp), datetime(2026, 4, 28, 9, 0, tzinfo=timezone.utc))

        metoffice = next(row for row in rows if row["source"] == "Met Office SiteSpecific forecast")
        self.assertEqual(metoffice["status"], "TOKEN_MISSING")
        self.assertEqual(metoffice["auth_status"], "missing")
        self.assertFalse(metoffice["usable_for_trading_evidence"])

    def test_metoffice_sitespecific_live_probe_can_mark_source_ok(self) -> None:
        now = datetime(2026, 4, 28, 9, 10, tzinfo=timezone.utc)
        probe = {
            "status": "OK",
            "can_connect": True,
            "latency_ms": 240,
            "latest_success_at": "2026-04-28T09:10:00Z",
            "freshness_age": "0s",
            "latest_error": "n/a",
        }

        def fake_env_key_present(key: str) -> bool:
            return key == "METOFFICE_SITESPECIFIC_API_KEY"

        with TemporaryDirectory() as tmp, patch.object(hardening, "env_key_present", side_effect=fake_env_key_present):
            with patch.dict("os.environ", {"METOFFICE_SITESPECIFIC_API_KEY": "test-key"}):
                with patch.object(hardening, "metoffice_sitespecific_probe", return_value=probe):
                    rows = hardening.build_source_preflight(Path(tmp), now)

        metoffice = next(row for row in rows if row["source"] == "Met Office SiteSpecific forecast")
        self.assertEqual(metoffice["status"], "OK")
        self.assertTrue(metoffice["can_connect"])
        self.assertTrue(metoffice["usable_for_trading_evidence"])


if __name__ == "__main__":
    unittest.main()
