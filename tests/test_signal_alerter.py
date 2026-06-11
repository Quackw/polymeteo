import json
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import signal_alerter

sys.path.append(str(Path(__file__).resolve().parent))

from signal_alerter_test_base import SignalAlerterTestBase, _station_payload


class SignalAlerterThermalBreakoutTests(SignalAlerterTestBase, unittest.TestCase):
    def test_raw_thermal_breakout_is_info_without_market_edge(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 300950Z AUTO 09010KT 9999 NCD 10/05 Q1022",
                            temp=10.0,
                        )
                    }
                ),
                encoding="utf-8",
            )

            first = signal_alerter.check_once(args)
            self.assertEqual(first["thermal_breakouts"], [])

            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 301020Z AUTO 09010KT 9999 NCD 11/05 Q1022",
                            temp=11.0,
                        )
                    }
                ),
                encoding="utf-8",
            )
            second = signal_alerter.check_once(args)

            self.assertEqual(second["alerts_sent"], 0)
            self.assertEqual(second["temperature_steps"], [])
            self.assertEqual(len(second["skipped_temperature_steps"]), 1)
            self.assertEqual(
                second["skipped_temperature_steps"][0]["suppression_reason"],
                "telegram_temperature_step_alerts_disabled",
            )
            self.assertEqual(len(second["thermal_breakouts"]), 1)
            self.assertEqual(second["thermal_watches"], [])
            event = second["thermal_breakouts"][0]
            self.assertEqual(event["icao"], "EGLC")
            self.assertAlmostEqual(event["delta_t"], 1.0)
            self.assertAlmostEqual(event["minutes"], 30.0)
            self.assertAlmostEqual(event["temp_velocity"], 2.0)
            self.assertFalse(event["sent"])
            self.assertEqual(event["alert_level"], signal_alerter.ALERT_LEVEL_INFO)
            self.assertEqual(event["suppression_reason"], "thermal_watch_conditions_not_met")

            third = signal_alerter.check_once(args)
            self.assertEqual(third["thermal_breakouts"], [])

    def test_thermal_breakout_watch_requires_market_edge_and_live_strike(self):
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {
            "passed": True,
            "status": "OPEN",
            "phase": "SNIPER_WINDOW",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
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
                            "day_max": 10.0,
                            "target_strike": 12.0,
                            "live_odds": {">= 12°C": 0.35},
                            "bot_true_prob": 60.0,
                        }
                    }
                ),
                encoding="utf-8",
            )
            first = signal_alerter.check_once(args)
            self.assertEqual(first["thermal_watches"], [])

            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": {
                            **_station_payload(
                                raw="EGLC 301020Z AUTO 09010KT 9999 NCD 11/05 Q1022",
                                temp=11.0,
                            ),
                            "day_max": 11.0,
                            "target_strike": 12.0,
                            "live_odds": {">= 12°C": 0.35},
                            "bot_true_prob": 60.0,
                        }
                    }
                ),
                encoding="utf-8",
            )
            second = signal_alerter.check_once(args)

            self.assertEqual(second["alerts_sent"], 1)
            self.assertEqual(len(second["thermal_watches"]), 1)
            watch = second["thermal_watches"][0]
            self.assertEqual(watch["watch_type"], "THERMAL_BREAKOUT_WATCH")
            self.assertEqual(watch["alert_level"], signal_alerter.ALERT_LEVEL_WATCH)
            self.assertAlmostEqual(watch["market_implied_prob"], 35.0)
            self.assertAlmostEqual(watch["bot_true_prob"], 60.0)
            self.assertAlmostEqual(watch["edge_pct"], 25.0)
            message = signal_alerter._thermal_breakout_watch_message(watch)
            self.assertIn("THERMAL WATCH", message)
            self.assertIn("проверить YES вручную", message)
            self.assertNotIn("EDGE ALERT", message)
            self.assertNotIn("ТЕРМАЛЬНЫЙ ПРОБОЙ", message)

            third = signal_alerter.check_once(args)
            self.assertEqual(third["thermal_watches"], [])

    def test_thermal_breakout_watch_blocks_breached_strike_and_low_edge(self):
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {
            "passed": True,
            "status": "OPEN",
            "phase": "SNIPER_WINDOW",
        }
        payload = {
            **_station_payload(
                raw="EGLC 301020Z AUTO 09010KT 9999 NCD 12/05 Q1022",
                temp=12.0,
            ),
            "day_max": 12.0,
            "target_strike": 12.0,
            "live_odds": {">= 12°C": 0.50},
            "bot_true_prob": 60.0,
        }
        breakout = {
            "icao": "EGLC",
            "delta_t": 1.0,
            "minutes": 30.0,
            "temp_velocity": 2.0,
            "current_observation": {"temp": 12.0, "key": "k", "timestamp": "2026-04-30T10:20:00+00:00"},
        }

        self.assertIsNone(
            signal_alerter._thermal_breakout_watch(
                "EGLC",
                payload,
                breakout,
                temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
                last_thermal_watch_alerts={},
                last_city_alerts={},
            )
        )

        payload["day_max"] = 11.0
        payload["target_strike"] = 13.0
        payload["live_odds"] = {">= 13°C": 0.50}
        payload["bot_true_prob"] = 60.0
        self.assertIsNone(
            signal_alerter._thermal_breakout_watch(
                "EGLC",
                payload,
                {**breakout, "current_observation": {**breakout["current_observation"], "temp": 12.0}},
                temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
                last_thermal_watch_alerts={},
                last_city_alerts={},
            )
        )

    def test_signal_context_file_supplies_market_edge_for_thermal_watch(self):
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {
            "passed": True,
            "status": "OPEN",
            "phase": "SNIPER_WINDOW",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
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
                            "day_max": 10.0,
                        }
                    }
                ),
                encoding="utf-8",
            )
            args.signals_file.write_text(
                json.dumps(
                    {
                        "cities": [
                            {
                                "icao": "EGLC",
                                "contract_label": "12",
                                "next_level_target_c": 12.0,
                                "market_prob": 0.35,
                                "our_prob": 0.60,
                                "edge_pct": 0.25,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            signal_alerter.check_once(args)

            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": {
                            **_station_payload(
                                raw="EGLC 301020Z AUTO 09010KT 9999 NCD 11/05 Q1022",
                                temp=11.0,
                            ),
                            "day_max": 11.0,
                        }
                    }
                ),
                encoding="utf-8",
            )
            result = signal_alerter.check_once(args)

            self.assertEqual(result["alerts_sent"], 1)
            self.assertEqual(len(result["thermal_watches"]), 1)
            self.assertAlmostEqual(result["thermal_watches"][0]["edge_pct"], 25.0)

    def test_signal_context_keeps_market_probability_tied_to_contract_label(self):
        merged = signal_alerter._merge_station_and_signal_context(
            {"day_max": 18.0},
            {
                "icao": "EHAM",
                "contract_label": "≥22",
                "next_level_target_c": 19.0,
                "market_prob": 0.01,
                "our_prob": 0.168,
                "edge_pct": 0.158,
            },
        )

        self.assertEqual(merged["target_strike"], 22.0)
        self.assertEqual(merged["live_odds"], {"≥22°C": 0.01})

    def test_signal_context_preserves_fahrenheit_contract_label(self):
        merged = signal_alerter._merge_station_and_signal_context(
            {"day_max": 18.0},
            {
                "icao": "KSEA",
                "contract_label": "≥58°F",
                "market_prob": 0.96,
                "our_prob": 0.91,
            },
        )

        self.assertEqual(merged["target_strike"], 58.0)
        self.assertEqual(merged["live_odds"], {"≥58°F": 0.96})

    def test_exact_bucket_watch_surfaces_entered_bucket_when_upper_is_capped(self):
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {
            "passed": True,
            "status": "OPEN",
            "phase": "SNIPER_WINDOW",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.icaos = ["RJTT"]
            args.day_state.write_text(
                json.dumps(
                    {
                        "RJTT": {
                            **_station_payload(
                                raw="RJTT 050320Z 17008KT 9999 FEW030 21/14 Q1012",
                                temp=20.6,
                                phase="midday",
                                wind_kt=8.0,
                                cloud="FEW",
                            ),
                            "day_max": 20.6,
                            "target_strike": 21.0,
                            "last_day_state_info": {
                                "state": "STALLING",
                                "time_of_day_phase": "midday",
                                "remaining_gain": 0.2,
                            },
                            "live_odds": {"21°C": 0.34, "22°C": 0.18},
                            "bot_true_prob": 58.0,
                        }
                    }
                ),
                encoding="utf-8",
            )

            first = signal_alerter.check_once(args)
            second = signal_alerter.check_once(args)

        self.assertEqual(first["alerts_sent"], 1)
        self.assertEqual(len(first["exact_bucket_watches"]), 1)
        event = first["exact_bucket_watches"][0]
        self.assertEqual(event["watch_type"], "EXACT_BUCKET_WATCH")
        self.assertEqual(event["target_strike"], 21.0)
        self.assertEqual(event["observed_bucket"], 21.0)
        self.assertEqual(event["expected_bucket"], 21.0)
        self.assertEqual(second["exact_bucket_watches"], [])
        message = signal_alerter._exact_bucket_watch_message(event)
        self.assertIn("EXACT_BUCKET_WATCH", message)
        self.assertIn("удержание exact bucket", message)
        self.assertIn("WU/NOAA", message)

    def test_exact_bucket_watch_blocks_upper_bucket_risk_and_tail_labels(self):
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {
            "passed": True,
            "status": "OPEN",
            "phase": "SNIPER_WINDOW",
        }
        payload = {
            **_station_payload(
                raw="RJTT 050320Z 17008KT 9999 FEW030 21/14 Q1012",
                temp=20.6,
                phase="midday",
            ),
            "day_max": 20.6,
            "target_strike": 21.0,
            "last_day_state_info": {
                "state": "STALLING",
                "time_of_day_phase": "midday",
                "remaining_gain": 1.0,
            },
            "live_odds": {"21°C": 0.34, "22°C": 0.18},
        }

        self.assertIsNone(
            signal_alerter._exact_bucket_opportunity_watch(
                "RJTT",
                payload,
                temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
                last_exact_bucket_watch_alerts={},
                last_city_alerts={},
            )
        )

        payload["last_day_state_info"]["remaining_gain"] = 0.2
        payload["signal_context"] = {"predicted_max": 21.6}
        self.assertIsNone(
            signal_alerter._exact_bucket_opportunity_watch(
                "RJTT",
                payload,
                temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
                last_exact_bucket_watch_alerts={},
                last_city_alerts={},
            )
        )

        payload.pop("signal_context")
        payload["live_odds"] = {"≥21°C": 0.34}
        self.assertIsNone(
            signal_alerter._exact_bucket_opportunity_watch(
                "RJTT",
                payload,
                temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
                last_exact_bucket_watch_alerts={},
                last_city_alerts={},
            )
        )

    def test_amsterdam_style_watch_survives_noaa_dns_failure_with_clean_cached_qc(self):
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {
            "passed": True,
            "status": "OPEN",
            "phase": "SNIPER_WINDOW",
        }
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        original_fetch = signal_alerter.fetch_noaa_awc_metar_temp
        signal_alerter.fetch_noaa_awc_metar_temp = lambda *_args, **_kwargs: {
            "ok": False,
            "error": "DNS failure",
            "temp_c": None,
        }
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                root = Path(tmpdir)
                args = self._args(root)
                args.icaos = ["EHAM"]
                args.day_state.write_text(
                    json.dumps(
                        {
                            "EHAM": {
                                **_station_payload(
                                    raw="EHAM 041000Z 22003KT 9999 FEW009 16/12 Q1013",
                                    temp=16.0,
                                ),
                                "day_max": 16.0,
                                "last_source_qc_info": {
                                    "wu_present": True,
                                    "metar_parse_ok": True,
                                    "wu_metar_delta": 0.0,
                                    "metar_age_min": 4,
                                    "wu_age_min": 4,
                                    "source_quality_grade": "C",
                                    "wu_observation_key": "1777890000|16.0",
                                },
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                args.signals_file.write_text(
                    json.dumps(
                        {
                            "cities": [
                                {
                                    "icao": "EHAM",
                                    "contract_label": "18",
                                    "market_prob": 0.35,
                                    "our_prob": 0.62,
                                    "edge_pct": 0.27,
                                }
                            ]
                        }
                    ),
                    encoding="utf-8",
                )
                signal_alerter.check_once(args)

                args.day_state.write_text(
                    json.dumps(
                        {
                            "EHAM": {
                                **_station_payload(
                                    raw="EHAM 041030Z 22003KT 9999 FEW009 SCT014 17/12 Q1013",
                                    temp=17.0,
                                ),
                                "day_max": 17.0,
                                "last_source_qc_info": {
                                    "wu_present": True,
                                    "metar_parse_ok": True,
                                    "wu_metar_delta": 0.0,
                                    "metar_age_min": 3,
                                    "wu_age_min": 3,
                                    "source_quality_grade": "C",
                                    "wu_observation_key": "1777891800|17.0",
                                },
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                result = signal_alerter.check_once(args)
        finally:
            signal_alerter.fetch_noaa_awc_metar_temp = original_fetch

        self.assertEqual(result["source_blocks"], [])
        self.assertEqual(result["alerts_sent"], 1)
        self.assertEqual(len(result["thermal_watches"]), 1)
        self.assertEqual(result["thermal_watches"][0]["icao"], "EHAM")
        self.assertAlmostEqual(result["thermal_watches"][0]["edge_pct"], 27.0)

    def test_thermal_watch_dedupe_and_city_cooldown_prevent_repeat_spam(self):
        payload = {
            **_station_payload(
                raw="EHAM 041030Z 22003KT 9999 FEW009 SCT014 17/12 Q1013",
                temp=17.0,
            ),
            "day_max": 17.0,
            "target_strike": 18.0,
            "live_odds": {"18°C": 0.35},
            "bot_true_prob": 62.0,
        }
        breakout = {
            "icao": "EHAM",
            "phase": "midday",
            "delta_t": 1.0,
            "minutes": 30.0,
            "temp_velocity": 2.0,
            "current_observation": {
                "temp": 17.0,
                "timestamp": "2026-05-04T10:30:00+00:00",
                "key": "EHAM 041030Z 22003KT 9999 FEW009 SCT014 17/12 Q1013",
            },
        }
        first = signal_alerter._thermal_breakout_watch(
            "EHAM",
            payload,
            breakout,
            temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
            last_thermal_watch_alerts={},
            last_city_alerts={},
        )
        self.assertIsNotNone(first)

        deduped = signal_alerter._thermal_breakout_watch(
            "EHAM",
            payload,
            breakout,
            temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
            last_thermal_watch_alerts={first["dedupe_key"]: "2026-05-04T10:31:00+00:00"},
            last_city_alerts={},
        )
        self.assertIsNone(deduped)

        cooled_down = signal_alerter._thermal_breakout_watch(
            "EHAM",
            {**payload, "target_strike": 19.0, "live_odds": {"19°C": 0.30}, "bot_true_prob": 60.0},
            breakout,
            temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
            last_thermal_watch_alerts={},
            last_city_alerts={"EHAM": signal_alerter._utc_now_iso()},
        )
        self.assertIsNone(cooled_down)

    def test_madrid_profile_low_edge_is_weather_noise_not_watch(self):
        payload = {
            **_station_payload(
                raw="LEMD 041130Z 25013KT 220V290 9999 SCT055 19/04 Q1012 NOSIG",
                temp=19.0,
                phase="midday",
                wind_kt=13.0,
                dew_point=4.0,
                cloud="SCT",
            ),
            "day_max": 19.0,
            "target_strike": 21.0,
            "live_odds": {"21°C": 0.55},
            "bot_true_prob": 60.0,
        }
        breakout = {
            "icao": "LEMD",
            "phase": "midday",
            "delta_t": 1.0,
            "minutes": 30.0,
            "temp_velocity": 2.0,
            "current_observation": {
                "temp": 19.0,
                "timestamp": "2026-05-04T11:30:00+00:00",
                "key": "LEMD 041130Z 25013KT 220V290 9999 SCT055 19/04 Q1012 NOSIG",
            },
        }

        event = signal_alerter._thermal_breakout_watch(
            "LEMD",
            payload,
            breakout,
            temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
            last_thermal_watch_alerts={},
            last_city_alerts={},
        )

        self.assertIsNone(event)

    def test_helsinki_profile_rain_and_low_clouds_block_bullish_watch(self):
        payload = {
            **_station_payload(
                raw="EFHK 041220Z VRB02KT 9999 -RA BKN008 12/07 Q1001 TEMPO SCT008",
                temp=12.0,
                phase="midday",
                wind_kt=2.0,
                dew_point=7.0,
                cloud="BKN",
            ),
            "day_max": 12.0,
            "target_strike": 13.0,
            "live_odds": {"13°C": 0.30},
            "bot_true_prob": 65.0,
        }
        breakout = {
            "icao": "EFHK",
            "phase": "midday",
            "delta_t": 1.0,
            "minutes": 30.0,
            "temp_velocity": 2.0,
            "current_observation": {
                "temp": 12.0,
                "cloud_category": "BKN",
                "timestamp": "2026-05-04T12:20:00+00:00",
                "key": "EFHK 041220Z VRB02KT 9999 -RA BKN008 12/07 Q1001 TEMPO SCT008",
            },
        }

        event = signal_alerter._thermal_breakout_watch(
            "EFHK",
            payload,
            breakout,
            temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
            last_thermal_watch_alerts={},
            last_city_alerts={},
        )

        self.assertIsNone(event)

    def test_warsaw_profile_breached_strike_is_dead_market_not_watch(self):
        payload = {
            **_station_payload(
                raw="EPWA 041230Z 24009KT 210V270 CAVOK 26/05 Q1012 NOSIG",
                temp=26.0,
                phase="midday",
                wind_kt=9.0,
                dew_point=5.0,
                cloud="CAVOK",
            ),
            "day_max": 26.0,
            "target_strike": 26.0,
            "live_odds": {"26°C": 0.20},
            "bot_true_prob": 80.0,
        }
        breakout = {
            "icao": "EPWA",
            "phase": "midday",
            "delta_t": 1.0,
            "minutes": 30.0,
            "temp_velocity": 2.0,
            "current_observation": {
                "temp": 26.0,
                "timestamp": "2026-05-04T12:30:00+00:00",
                "key": "EPWA 041230Z 24009KT 210V270 CAVOK 26/05 Q1012 NOSIG",
            },
        }

        event = signal_alerter._thermal_breakout_watch(
            "EPWA",
            payload,
            breakout,
            temporal_gate={"passed": True, "phase": "SNIPER_WINDOW"},
            last_thermal_watch_alerts={},
            last_city_alerts={},
        )

        self.assertIsNone(event)

    def test_all_13_city_smoke_payloads_do_not_crash_or_spam(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.icaos = list(signal_alerter.DEFAULT_ICAOS)
            args.signals_file.write_text(json.dumps({"cities": []}), encoding="utf-8")
            args.day_state.write_text(
                json.dumps(
                    {
                        icao: {
                            **_station_payload(
                                raw=f"{icao} 041000Z 09005KT CAVOK 12/05 Q1013",
                                temp=12.0,
                                phase="midday",
                                wind_kt=5.0,
                                dew_point=5.0,
                                cloud="CAVOK",
                            ),
                            "day_max": 12.0,
                        }
                        for icao in signal_alerter.DEFAULT_ICAOS
                    }
                ),
                encoding="utf-8",
            )

            result = signal_alerter.check_once(args)

        self.assertEqual(result["checked"], len(signal_alerter.DEFAULT_ICAOS))
        self.assertEqual(result["alerts_sent"], 0)
        self.assertEqual(result["source_blocks"], [])
        self.assertEqual(result["thermal_watches"], [])

    def test_sniper_window_gate_suppresses_auto_alerts_before_open(self):
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {
            "passed": False,
            "status": "WATCH",
            "phase": "PRE_MARKET",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 300950Z AUTO 09010KT 9999 NCD 10/05 Q1022",
                            temp=10.0,
                        )
                    }
                ),
                encoding="utf-8",
            )
            signal_alerter.check_once(args)
            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 301020Z AUTO 09010KT 9999 NCD 11/05 Q1022",
                            temp=11.0,
                        )
                    }
                ),
                encoding="utf-8",
            )

            result = signal_alerter.check_once(args)

        self.assertEqual(result["alerts_sent"], 0)
        self.assertEqual(result["thermal_breakouts"], [])
        self.assertEqual(result["temperature_steps"], [])

    def test_thermal_breakout_ignores_evening_phase(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            args = self._args(root)
            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 300950Z AUTO 09010KT 9999 NCD 10/05 Q1022",
                            temp=10.0,
                            phase="evening",
                        )
                    }
                ),
                encoding="utf-8",
            )
            signal_alerter.check_once(args)

            args.day_state.write_text(
                json.dumps(
                    {
                        "EGLC": _station_payload(
                            raw="EGLC 301020Z AUTO 09010KT 9999 NCD 12/05 Q1022",
                            temp=12.0,
                            phase="evening",
                        )
                    }
                ),
                encoding="utf-8",
            )
            result = signal_alerter.check_once(args)

            self.assertEqual(result["alerts_sent"], 0)
            self.assertEqual(result["temperature_steps"], [])
            self.assertEqual(len(result["skipped_temperature_steps"]), 1)
            self.assertEqual(result["thermal_breakouts"], [])
