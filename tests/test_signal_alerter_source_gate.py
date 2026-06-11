import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import signal_alerter

sys.path.append(str(Path(__file__).resolve().parent))

from signal_alerter_test_base import SignalAlerterTestBase, _station_payload


class SignalAlerterSourceGateTests(SignalAlerterTestBase, unittest.TestCase):
    def test_false_cap_dry_mixing_only_alerts_for_coastal_roster(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.icaos = ["EFHK", "LTFM"]
            args.day_state.write_text(
                json.dumps(
                    {
                        "EFHK": _station_payload(
                            raw="EFHK 300950Z 17009KT CAVOK 20/07 Q1010",
                            temp=20.0,
                            dew_point=7.0,
                            wind_kt=9.0,
                            cloud="CAVOK",
                            phase="afternoon",
                        ),
                        "LTFM": _station_payload(
                            raw="LTFM 300950Z 17009KT CAVOK 20/07 Q1010",
                            temp=20.0,
                            dew_point=7.0,
                            wind_kt=9.0,
                            cloud="CAVOK",
                            phase="afternoon",
                        ),
                    }
                ),
                encoding="utf-8",
            )
            signal_alerter.check_once(args)

            args.day_state.write_text(
                json.dumps(
                    {
                        "EFHK": _station_payload(
                            raw="EFHK 301020Z 20013KT CAVOK 20/04 Q1008",
                            temp=20.0,
                            dew_point=4.0,
                            wind_kt=13.0,
                            cloud="CAVOK",
                            phase="afternoon",
                        ),
                        "LTFM": _station_payload(
                            raw="LTFM 301020Z 20013KT CAVOK 20/04 Q1008",
                            temp=20.0,
                            dew_point=4.0,
                            wind_kt=13.0,
                            cloud="CAVOK",
                            phase="afternoon",
                        ),
                    }
                ),
                encoding="utf-8",
            )
            result = signal_alerter.check_once(args)

            self.assertEqual(len(result["false_caps"]), 1)
            self.assertEqual(result["false_caps"][0]["icao"], "EFHK")
            self.assertEqual(result["alerts_sent"], 1)

    def test_morning_momentum_loss_alert_is_suppressed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.state_file.write_text(
                json.dumps(
                    {
                        "previous_states": {"EGLC": "ACCELERATING"},
                        "last_alerts": {},
                        "previous_observations": {},
                        "last_breakout_alerts": {},
                    }
                ),
                encoding="utf-8",
            )
            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 300720Z AUTO 09010KT 9999 NCD 12/05 Q1022",
                            temp=12.0,
                            phase="morning",
                        )
                    }
                ),
                encoding="utf-8",
            )

            result = signal_alerter.check_once(args)

            self.assertEqual(result["alerts_sent"], 0)
            self.assertEqual(result["transitions"], [])

    def test_temperature_velocity_is_safe_for_missing_or_zero_time_samples(self):
        self.assertIsNone(signal_alerter.compute_temperature_velocity(None, None))
        self.assertIsNone(
            signal_alerter.compute_temperature_velocity(
                {"temp": 10.0, "timestamp": "2026-04-30T10:00:00+00:00"},
                {"temp": 11.0, "timestamp": "2026-04-30T10:00:00+00:00"},
            )
        )

        metrics = signal_alerter.compute_temperature_velocity(
            {"temp": 10.0, "timestamp": "2026-04-30T10:00:00+00:00"},
            {"temp": 11.0, "timestamp": "2026-04-30T10:30:00+00:00"},
        )

        self.assertIsNotNone(metrics)
        self.assertAlmostEqual(metrics["delta_t"], 1.0)
        self.assertAlmostEqual(metrics["minutes"], 30.0)
        self.assertAlmostEqual(metrics["temp_velocity"], 2.0)

    def test_noaa_awc_metar_fetch_parses_official_json_temp_without_key(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'[{"icaoId":"EGLC","temp":16.0,"rawOb":"EGLC 301900Z 09010KT 9999 NCD 16/05 Q1022"}]'

        original_urlopen = signal_alerter.urllib.request.urlopen
        seen_urls = []
        try:
            signal_alerter.urllib.request.urlopen = lambda request, timeout=0: seen_urls.append(request.full_url) or FakeResponse()
            result = signal_alerter.fetch_noaa_awc_metar_temp("EGLC", timeout_sec=0.1)
        finally:
            signal_alerter.urllib.request.urlopen = original_urlopen

        self.assertTrue(result["ok"])
        self.assertEqual(result["temp_c"], 16.0)
        self.assertIn("https://aviationweather.gov/api/data/metar?ids=EGLC&format=json", seen_urls[0])

    def test_temperature_step_alerts_without_market_and_hides_empty_edge(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 301800Z AUTO 09010KT 9999 NCD 15/05 Q1022",
                            temp=15.0,
                            phase="evening",
                        )
                    }
                ),
                encoding="utf-8",
            )

            first = signal_alerter.check_once(args)
            self.assertEqual(first["temperature_steps"], [])

            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 301900Z AUTO 09010KT 9999 NCD 16/05 Q1022",
                            temp=16.0,
                            phase="evening",
                        )
                    }
                ),
                encoding="utf-8",
            )
            second = signal_alerter.check_once(args)

            self.assertEqual(second["alerts_sent"], 0)
            self.assertEqual(second["temperature_steps"], [])
            self.assertEqual(len(second["skipped_temperature_steps"]), 1)
            event = second["skipped_temperature_steps"][0]
            self.assertAlmostEqual(event["delta_t"], 1.0)
            self.assertEqual(event["suppression_reason"], "telegram_temperature_step_alerts_disabled")
            message = signal_alerter._temperature_step_message(event, _station_payload(raw="", temp=16.0))
            self.assertIn("[Лондон] Температура изменилась", message)
            self.assertIn("Шаг +1°C", message)
            self.assertNotIn("EDGE", message)
            self.assertNotIn("Цель рынка", message)

    def test_temperature_step_message_includes_market_when_available(self):
        payload = {
            "last_good_metar": {"temp_c": 16.0, "raw": "EGLC 301900Z AUTO 09010KT 9999 NCD 16/05 Q1022"},
            "last_good_metar_at": "2026-04-30T19:00:00+00:00",
            "day_max": 18.0,
            "last_day_state_info": {"remaining_gain": 2.0},
            "live_odds": {">= 19°C": 0.82},
        }
        message = signal_alerter._temperature_step_message(
            {"icao": "EGLC", "current_temp": 16.0, "delta_t": 1.0},
            payload,
        )

        self.assertIn("🎯 Цель рынка", message)
        self.assertIn("💰 EDGE", message)
        self.assertIn("+1.0°C", message)

    def test_source_disagreement_freezes_edge_alerts_and_suppresses_temp_spam(self):
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        original_fetch = signal_alerter.fetch_noaa_awc_metar_temp
        signal_alerter.fetch_noaa_awc_metar_temp = lambda *_args, **_kwargs: {
            "ok": True,
            "temp_c": 10.0,
            "source": "NOAA_AWC",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                root = Path(tmpdir)
                args = self._args(root)
                args.day_state.write_text(
                    json.dumps(
                        {
                            "EGLC": {
                                **_station_payload(
                                    raw="EGLC 300950Z AUTO 09010KT 9999 NCD 10/05 Q1022",
                                    temp=10.0,
                                ),
                                "wu_temp": 12.0,
                                "last_source_qc_info": {"wu_metar_delta": 2.0},
                            }
                        }
                    ),
                    encoding="utf-8",
                )

                first = signal_alerter.check_once(args)
                self.assertEqual(len(first["source_blocks"]), 1)
                self.assertEqual(first["thermal_breakouts"], [])

                args.day_state.write_text(
                    json.dumps(
                        {
                            "EGLC": {
                                **_station_payload(
                                    raw="EGLC 301020Z AUTO 09010KT 9999 NCD 11/05 Q1022",
                                    temp=11.0,
                                ),
                                "wu_temp": 13.0,
                                "last_source_qc_info": {"wu_metar_delta": 2.0},
                                "live_odds": {">= 12°C": 0.40},
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                second = signal_alerter.check_once(args)
            finally:
                signal_alerter.fetch_noaa_awc_metar_temp = original_fetch

            self.assertEqual(len(second["source_blocks"]), 1)
            self.assertEqual(second["thermal_breakouts"], [])
            self.assertEqual(second["false_caps"], [])
        self.assertEqual(second["temperature_steps"], [])
        self.assertEqual(len(second["skipped_temperature_steps"]), 1)
        self.assertTrue(second["skipped_temperature_steps"][0]["suppression_reason"])

    def test_temperature_step_suppressed_when_wu_metar_delta_is_noisy(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": {
                            **_station_payload(
                                raw="EGLC 300950Z AUTO 09010KT 9999 NCD 14/05 Q1022",
                                temp=14.0,
                            ),
                            "last_source_qc_info": {
                                "wu_present": True,
                                "metar_parse_ok": True,
                                "wu_metar_delta": 0.0,
                                "source_quality_grade": "B",
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            first = signal_alerter.check_once(args)
            self.assertEqual(first["temperature_steps"], [])

            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": {
                            **_station_payload(
                                raw="EGLC 301020Z AUTO 09010KT 9999 NCD 15/05 Q1022",
                                temp=15.0,
                            ),
                            "last_source_qc_info": {
                                "wu_present": True,
                                "metar_parse_ok": True,
                                "wu_metar_delta": 1.0,
                                "source_quality_grade": "C",
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            second = signal_alerter.check_once(args)

            self.assertEqual(second["temperature_steps"], [])
            self.assertEqual(len(second["skipped_temperature_steps"]), 1)
            self.assertEqual(second["skipped_temperature_steps"][0]["suppression_reason"], "wu_metar_delta_1.0")

    def test_source_disagreement_fails_closed_when_wu_missing(self):
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        block = signal_alerter._source_disagreement_event(
            "EGLC",
            _station_payload(
                raw="EGLC 301020Z AUTO 09010KT 9999 NCD 11/05 Q1022",
                temp=11.0,
            ),
        )

        self.assertIsNotNone(block)
        self.assertTrue(block["trade_blocked"])
        self.assertEqual(block["risk_grade"], "D")
        self.assertEqual(block["flag"], "[⚠️ SOURCE DISAGREEMENT: WU LIVE FEED MISSING]")

    def test_source_gate_uses_qc_wu_observation_when_top_level_wu_temp_missing(self):
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        original_fetch = signal_alerter.fetch_noaa_awc_metar_temp
        signal_alerter.fetch_noaa_awc_metar_temp = lambda *_args, **_kwargs: {
            "ok": True,
            "temp_c": 13.0,
            "source": "NOAA_AWC",
        }
        try:
            block = signal_alerter._source_disagreement_event(
                "EGLC",
                {
                    **_station_payload(
                        raw="EGLC 301020Z AUTO 09010KT 9999 NCD 13/05 Q1022",
                        temp=13.0,
                    ),
                    "last_source_qc_info": {
                        "wu_present": True,
                        "wu_observation_key": "1777873114|13.0",
                        "wu_metar_delta": 0.0,
                    },
                },
            )
        finally:
            signal_alerter.fetch_noaa_awc_metar_temp = original_fetch

        self.assertIsNone(block)

    def test_source_gate_passes_with_fresh_cached_qc_when_noaa_endpoint_fails(self):
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        original_fetch = signal_alerter.fetch_noaa_awc_metar_temp
        signal_alerter.fetch_noaa_awc_metar_temp = lambda *_args, **_kwargs: {
            "ok": False,
            "error": "DNS failure",
            "temp_c": None,
        }
        try:
            block = signal_alerter._source_disagreement_event(
                "EHAM",
                {
                    **_station_payload(
                        raw="EHAM 041025Z 22003KT 9999 FEW009 17/12 Q1013",
                        temp=17.0,
                    ),
                    "last_source_qc_info": {
                        "wu_present": True,
                        "metar_parse_ok": True,
                        "wu_metar_delta": 0.0,
                        "metar_age_min": 4,
                        "wu_age_min": 5,
                        "source_quality_grade": "B",
                        "wu_observation_key": "1777890000|17.0",
                        "metar_observation_key": "10:25Z|17.0",
                    },
                },
            )
        finally:
            signal_alerter.fetch_noaa_awc_metar_temp = original_fetch

        self.assertIsNone(block)

    def test_source_gate_still_blocks_when_cached_qc_is_stale_or_noisy(self):
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        original_fetch = signal_alerter.fetch_noaa_awc_metar_temp
        signal_alerter.fetch_noaa_awc_metar_temp = lambda *_args, **_kwargs: {
            "ok": False,
            "error": "DNS failure",
            "temp_c": None,
        }
        try:
            stale_block = signal_alerter._source_disagreement_event(
                "EHAM",
                {
                    **_station_payload(
                        raw="EHAM 041025Z 22003KT 9999 FEW009 17/12 Q1013",
                        temp=17.0,
                    ),
                    "last_source_qc_info": {
                        "wu_present": True,
                        "metar_parse_ok": True,
                        "wu_metar_delta": 0.0,
                        "metar_age_min": 45,
                        "wu_age_min": 5,
                        "source_quality_grade": "B",
                        "wu_observation_key": "1777890000|17.0",
                    },
                },
            )
            noisy_block = signal_alerter._source_disagreement_event(
                "EHAM",
                {
                    **_station_payload(
                        raw="EHAM 041025Z 22003KT 9999 FEW009 17/12 Q1013",
                        temp=17.0,
                    ),
                    "last_source_qc_info": {
                        "wu_present": True,
                        "metar_parse_ok": True,
                        "wu_metar_delta": 1.4,
                        "metar_age_min": 4,
                        "wu_age_min": 5,
                        "source_quality_grade": "B",
                        "wu_observation_key": "1777890000|18.4",
                    },
                },
            )
        finally:
            signal_alerter.fetch_noaa_awc_metar_temp = original_fetch

        self.assertIsNotNone(stale_block)
        self.assertEqual(stale_block["basis"], "noaa_metar_missing")
        self.assertIsNotNone(noisy_block)
        self.assertEqual(noisy_block["basis"], "noaa_metar_missing")

    def test_source_gate_allows_grade_c_only_when_cached_sources_are_identical(self):
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        original_fetch = signal_alerter.fetch_noaa_awc_metar_temp
        signal_alerter.fetch_noaa_awc_metar_temp = lambda *_args, **_kwargs: {
            "ok": False,
            "error": "DNS failure",
            "temp_c": None,
        }
        try:
            clean_c_block = signal_alerter._source_disagreement_event(
                "RJTT",
                {
                    **_station_payload(
                        raw="RJTT 041200Z 35021KT 9999 FEW020 20/07 Q1005",
                        temp=20.0,
                    ),
                    "last_source_qc_info": {
                        "wu_present": True,
                        "metar_parse_ok": True,
                        "wu_metar_delta": 0.0,
                        "metar_age_min": 8,
                        "wu_age_min": 4,
                        "source_quality_grade": "C",
                        "wu_observation_key": "1777890000|20.0",
                    },
                },
            )
            noisy_c_block = signal_alerter._source_disagreement_event(
                "EFHK",
                {
                    **_station_payload(
                        raw="EFHK 041220Z VRB02KT 9999 -RA BKN008 09/07 Q1001",
                        temp=9.0,
                    ),
                    "last_source_qc_info": {
                        "wu_present": True,
                        "metar_parse_ok": True,
                        "wu_metar_delta": -1.0,
                        "metar_age_min": 2,
                        "wu_age_min": 4,
                        "source_quality_grade": "C",
                        "wu_observation_key": "1777890000|8.0",
                    },
                },
            )
        finally:
            signal_alerter.fetch_noaa_awc_metar_temp = original_fetch

        self.assertIsNone(clean_c_block)
        self.assertIsNotNone(noisy_c_block)
        self.assertEqual(noisy_c_block["basis"], "noaa_metar_missing")

    def test_source_gate_diagnostic_splits_missing_wu_from_passed_qc_rows(self):
        original_fetch = signal_alerter.fetch_noaa_awc_metar_temp
        signal_alerter.fetch_noaa_awc_metar_temp = lambda *_args, **_kwargs: {
            "ok": True,
            "temp_c": 13.0,
            "source": "NOAA_AWC",
        }
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                root = Path(tmpdir)
                day_state = root / "day_state.json"
                day_state.write_text(
                    json.dumps(
                        {
                            "EGLC": {
                                **_station_payload(
                                    raw="EGLC 301020Z AUTO 09010KT 9999 NCD 13/05 Q1022",
                                    temp=13.0,
                                ),
                                "last_source_qc_info": {
                                    "wu_present": True,
                                    "wu_observation_key": "1777873114|13.0",
                                    "wu_metar_delta": 0.0,
                                },
                            },
                            "UUWW": _station_payload(
                                raw="UUWW 301020Z 09002MPS CAVOK 13/05 Q1022",
                                temp=13.0,
                            ),
                        }
                    ),
                    encoding="utf-8",
                )
                report = signal_alerter.diagnose_source_gate(
                    argparse.Namespace(
                        day_state=day_state,
                        icaos=["EGLC", "UUWW"],
                        noaa_timeout_sec=0.0,
                    )
                )
        finally:
            signal_alerter.fetch_noaa_awc_metar_temp = original_fetch

        self.assertEqual(report["counts"]["pass"], 1)
        self.assertEqual(report["counts"]["wu_live_missing"], 1)
        rendered = signal_alerter.render_source_gate_diagnostics(report)
        self.assertIn("SOURCE GATE DIAGNOSTIC", rendered)
        self.assertIn("source_qc.wu_observation_key", rendered)

    def test_buy_the_dip_watch_uses_cold_wu_disagreement_as_manual_signal(self):
        source_block = {
            "flag": signal_alerter.SOURCE_DISAGREEMENT_FLAG,
            "signed_delta_c": -2.0,
            "delta_c": 2.0,
            "wu_temp_c": 20.0,
            "metar_temp_c": 22.0,
            "trade_blocked": True,
        }
        payload = {
            **_station_payload(
                raw="RJTT 030320Z 17008KT 9999 FEW030 22/14 Q1012",
                temp=22.0,
                phase="midday",
                wind_kt=8.0,
                cloud="FEW",
            ),
            "day_max": 21.0,
            "last_day_state_info": {"state": "STALLING", "time_of_day_phase": "midday", "remaining_gain": 2.4},
            "live_odds": {"23°C": 0.49},
        }

        event = signal_alerter._buy_the_dip_watch("RJTT", payload, source_block)
        message = signal_alerter._buy_the_dip_watch_message(event)

        self.assertIsNotNone(event)
        self.assertEqual(event["watch_type"], "BUY_THE_DIP_WATCH")
        self.assertEqual(event["market_target_c"], 23.0)
        self.assertIn("BUY_THE_DIP_WATCH", message)
        self.assertIn("Авто-вход заблокирован Sanity Gate", message)
        self.assertIn("BUY YES", message)

    def test_alert_messages_use_human_city_names_with_icao_fallback(self):
        payload = {
            "last_day_state_info": {
                "state": "STALLING",
                "remaining_gain": 1.2,
            },
            "day_max": 18.0,
        }

        lost = signal_alerter._alert_message("EDDM", payload, lost_from="ACCELERATING")
        fallback = signal_alerter._alert_message("KXYZ", payload, lost_from="ACCELERATING")
        entry = signal_alerter._alert_message(
            "EGLC",
            {"last_day_state_info": {"state": "ACCELERATING"}},
        )
        breakout = signal_alerter._thermal_breakout_message(
            {"icao": "RJTT", "delta_t": 1.0, "minutes": 30.0, "temp_velocity": 2.0}
        )
        false_cap = signal_alerter._false_cap_message({"icao": "EFHK"})

        self.assertIn("[Мюнхен] Темп роста ослаб", lost)
        self.assertIn("[KXYZ] Темп роста ослаб", fallback)
        self.assertIn("[Лондон] Сигнал усилился", entry)
        self.assertNotIn("EDGE: —", entry)
        self.assertIn("📍 Токио", breakout)
        self.assertIn("FALSE CAP DETECTED (EFHK)", false_cap)
        self.assertIn("Marine shield failing", false_cap)


if __name__ == "__main__":
    unittest.main()
