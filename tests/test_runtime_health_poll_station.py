import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parent))

from runtime_health_test_base import RuntimeHealthTestBase, pm, pr


class RuntimeHealthPollStationTests(RuntimeHealthTestBase, unittest.TestCase):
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
