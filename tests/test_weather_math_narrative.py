import unittest

from forecast.project_weather import compute_spread, round_half_up, should_use_taf_tx
from polymeteo_unified import resolve_station_day_for_user, rounding_risk_str, _extract_polymarket_odds, select_forecast_method
from forecast.project_forecast_engine import (
    assess_peak_lock,
    compute_cloud_adjustment,
    compute_clear_morning_upside,
    compute_intraday_growth_bias,
    compute_recent_temp_trend,
    compute_sea_breeze_adjustment,
    cap_temperature_growth,
    choose_predicted_max,
    compute_wind_adjustment,
    describe_precip_penalty,
)
from forecast.project_confidence import compute_forecast_confidence
from forecast.project_anomalies import compute_temperature_anomaly
from forecast.project_airport_live import summarize_airport_live_status
from forecast.project_airport_truth import build_taf_timeline, summarize_airport_observation, summarize_taf_airport_plan
from forecast.project_early_warning import compute_early_warning
from forecast.project_nowcast import compute_nowcast_risk
from forecast.project_upstream_metar import analyze_upstream_metar, angular_distance_deg, bearing_deg
from analysis.project_post_analysis import explain_boundary_day, explain_forecast_day, summarize_recent_boundary_days
from analysis.project_performance import summarize_network_performance, summarize_station_performance
from evidence.project_station_consensus import compute_station_consensus
from forecast.project_taf import parse_taf, parse_taf_precip_probability
from forecast.project_forecast_data import get_daily_forecast, get_forecast_at_local_hour, get_forecast_hour
from forecast.project_regimes import compute_weather_regime
from forecast.project_satellite import get_satellite_radiation_hour, summarize_satellite_heating
from forecast.project_temperature_trajectory import build_temperature_trajectory
from forecast.project_forecast_safety import audit_forecast_safety, format_safety_lines
from core.project_explanations import build_today_expert_lines, build_tomorrow_expert_lines, build_tomorrow_key_factors
from core.project_explanations import (
    build_compact_expert_signal,
    build_decision_screen_lines,
    build_decision_context_lines,
    build_growth_focus_lines,
    build_simple_anomaly_lines,
    build_simple_station_consensus_lines,
    build_tomorrow_decision_context_lines,
)


class WeatherMathNarrativeTests(unittest.TestCase):

    def test_explain_forecast_day_gives_human_reason_for_overforecast(self):
        lines = explain_forecast_day(
            {
                "predicted_max": 26.0,
                "real_max": 23.8,
                "error": -2.2,
                "cloud_cover": 82,
                "humidity": 74,
                "used_taf_tx": True,
                "model_range": [24.0, 26.0],
            }
        )
        self.assertTrue(any("холоднее прогноза" in x for x in lines))
        self.assertTrue(any("облачность" in x.lower() or "TAF" in x for x in lines))

    def test_explain_forecast_day_uses_enriched_consensus_and_nowcast_fields(self):
        lines = explain_forecast_day(
            {
                "predicted_max": 27.0,
                "real_max": 24.8,
                "error": -2.2,
                "consensus_status": "local_hotspot",
                "nowcast_status": "high",
                "cloud_cover": 40,
                "humidity": 55,
                "used_taf_tx": False,
            }
        )
        self.assertTrue(any("локальным" in x.lower() or "соседних станций" in x.lower() for x in lines))

    def test_explain_forecast_day_mentions_best_intraday_signal(self):
        lines = explain_forecast_day(
            {
                "predicted_max": 26.0,
                "real_max": 23.7,
                "error": -2.3,
                "best_signal_decision": "BUY",
                "best_signal_contract": "25°C",
                "best_signal_time_utc": "12:35",
            }
        )
        self.assertTrue(any("слишком агрессивным" in x.lower() for x in lines))

    def test_explain_boundary_day_mentions_late_day_fragility(self):
        lines = explain_boundary_day(
            {
                "predicted_max": 3.0,
                "real_max": 4.0,
                "error": 1.0,
                "decision": "BUY",
                "boundary_risk_status": "high",
                "boundary_risk_summary": "рынок был слишком близко к верхнему соседнему бакету",
                "best_signal_decision": "BUY",
                "best_signal_contract": "3°C",
                "decision_timeline": [
                    {"timestamp_utc": "14:00", "decision": "WAIT", "contract_label": "3°C"},
                    {"timestamp_utc": "15:00", "decision": "BUY", "contract_label": "3°C"},
                ],
            }
        )
        self.assertTrue(any("пограничный день" in x.lower() for x in lines))
        self.assertTrue(any("late-day risk" in x.lower() for x in lines))
        self.assertTrue(any("слишком хрупкий" in x.lower() for x in lines))

    def test_summarize_recent_boundary_days_keeps_latest_boundary_cases(self):
        lines = summarize_recent_boundary_days(
            [
                {
                    "date": "2026-04-08",
                    "predicted_max": 20.0,
                    "real_max": 20.2,
                    "error": 0.2,
                    "decision": "WAIT",
                },
                {
                    "date": "2026-04-09",
                    "predicted_max": 3.0,
                    "real_max": 4.0,
                    "error": 1.0,
                    "decision": "BUY",
                    "boundary_risk_status": "high",
                    "boundary_risk_summary": "верхний соседний бакет оставался жив",
                },
                {
                    "date": "2026-04-10",
                    "predicted_max": 21.0,
                    "real_max": 21.6,
                    "error": 0.6,
                    "decision": "WAIT",
                    "decision_timeline": [
                        {"timestamp_utc": "09:00", "decision": "WAIT", "contract_label": "21°C"},
                        {"timestamp_utc": "10:00", "decision": "BUY", "contract_label": "22°C"},
                    ],
                },
            ],
            limit=2,
        )
        self.assertEqual(len(lines), 4)
        self.assertIn("2026-04-09", lines[0])
        self.assertIn("2026-04-10", lines[2])

    def test_explain_boundary_day_ignores_plain_timeline_without_boundary_signals(self):
        lines = explain_boundary_day(
            {
                "date": "2026-04-10",
                "predicted_max": 20.0,
                "real_max": 21.4,
                "error": 1.4,
                "decision": "WAIT",
                "boundary_risk_status": "low",
                "boundary_margin": 2.0,
                "decision_timeline": [
                    {"timestamp_utc": "10:00", "decision": "WAIT", "contract_label": "20°C"},
                    {"timestamp_utc": "12:00", "decision": "WAIT", "contract_label": "21°C"},
                ],
            }
        )
        self.assertEqual(lines, [])

    def test_build_simple_anomaly_lines_mentions_station_climate(self):
        from core.project_explanations import build_simple_anomaly_lines

        lines = build_simple_anomaly_lines(
            27.5,
            {"mean": 21.8, "std": 1.2, "maxes": [21.0, 21.2, 21.4, 21.6, 21.8, 22.0, 22.2, 22.4]},
        )
        self.assertTrue(any("узкий разброс" in x.lower() for x in lines))
        self.assertTrue(any("робастной оценке" in x.lower() for x in lines))

    def test_summarize_station_performance_counts_decisions_and_failures(self):
        summary = summarize_station_performance(
            [
                {"error": 0.4, "decision": "BUY", "nowcast_status": "low", "consensus_status": "confirmed"},
                {"error": 1.6, "decision": "BUY", "nowcast_status": "high", "consensus_status": "mixed"},
                {"error": 1.8, "decision": "WAIT", "nowcast_status": "high", "consensus_status": "mixed"},
            ]
        )
        self.assertEqual(summary["decision_counts"]["BUY"], 2)
        self.assertEqual(summary["verdict_counts"]["BUY:good"], 1)
        self.assertEqual(summary["verdict_counts"]["BUY:bad"], 1)
        self.assertEqual(summary["top_nowcast_failure"][0], "high")

    def test_summarize_network_performance_aggregates_station_rows(self):
        summary = summarize_network_performance(
            {
                "LLBG": [
                    {"error": 0.3, "decision": "BUY", "nowcast_status": "low", "consensus_status": "confirmed"},
                    {"error": -0.4, "decision": "NO_TRADE", "edge_pct": 0.03, "nowcast_status": "low", "consensus_status": "confirmed"},
                ],
                "EGLC": [
                    {"error": 1.7, "decision": "BUY", "nowcast_status": "high", "consensus_status": "mixed"},
                    {"error": 1.5, "decision": "WAIT", "nowcast_status": "high", "consensus_status": "mixed"},
                ],
            }
        )
        self.assertEqual(summary["decision_counts"]["BUY"], 2)
        self.assertEqual(summary["verdict_counts"]["BUY:good"], 1)
        self.assertEqual(summary["verdict_counts"]["BUY:bad"], 1)
        self.assertEqual(summary["top_consensus_failure"][0], "mixed")
        self.assertEqual(summary["station_rows"][0]["station_code"], "LLBG")

    def test_summarize_station_performance_collects_strong_and_weak_patterns(self):
        summary = summarize_station_performance(
            [
                {
                    "error": 0.2,
                    "decision": "BUY",
                    "nowcast_status": "low",
                    "consensus_status": "confirmed",
                    "boundary_margin": 0.8,
                },
                {
                    "error": 1.9,
                    "decision": "BUY",
                    "nowcast_status": "high",
                    "consensus_status": "local_hotspot",
                    "boundary_margin": 0.05,
                },
            ]
        )
        strong_tags = dict(summary["top_strong_patterns"])
        weak_tags = dict(summary["top_weak_patterns"])
        self.assertIn("consensus:confirmed", strong_tags)
        self.assertIn("boundary:safe_boundary", strong_tags)
        self.assertIn("consensus:local_hotspot", weak_tags)
        self.assertIn("boundary:near_boundary", weak_tags)

    def test_summarize_station_performance_counts_external_nowcast_veto(self):
        summary = summarize_station_performance(
            [
                {"error": 0.4, "decision": "BUY", "nowcast_status": "low", "consensus_status": "confirmed"},
                {
                    "error": 1.2,
                    "decision": "NO_TRADE",
                    "decision_reason": "внешний nowcast подтверждает высокий риск поломки сценария",
                    "nowcast_status": "high",
                },
            ]
        )
        self.assertEqual(summary["external_nowcast_veto_count"], 1)

    def test_parse_taf_extracts_precip_and_thunderstorm_timing(self):
        raw = (
            "TAF LLBG 091130Z 0912/1018 23010KT 9999 SCT020 "
            "TEMPO 0915/0918 TSRA BKN025 "
            "FM091800 26012KT 5000 RA BKN018 "
            "TX26/0913Z TN17/1004Z"
        )
        parsed = parse_taf(raw, today_utc_day=9)
        self.assertEqual(parsed.get("tx"), 26)
        self.assertTrue(parsed.get("has_thunderstorm"))
        self.assertEqual(parsed.get("precip_start_utc"), (9, 15))
        self.assertEqual(parsed.get("ts_start_utc"), (9, 15))

    def test_parse_taf_skips_short_tempo_marker_without_crashing(self):
        raw = (
            "TAF TEST 281100Z 2812/2912 18008KT 9999 SCT020 "
            "TEMPO 28 TSRA BKN020 "
            "FM281800 24010KT 5000 RA BKN015"
        )
        parsed = parse_taf(raw, today_utc_day=28)
        self.assertEqual(parsed.get("precip_start_utc"), (28, 18))
        self.assertIsNone(parsed.get("ts_start_utc"))

    def test_parse_taf_precip_probability_reads_prob_markers(self):
        self.assertEqual(parse_taf_precip_probability("PROB40 TSRA"), 40)
        self.assertEqual(parse_taf_precip_probability("PROB30 RA"), 30)
        self.assertIsNone(parse_taf_precip_probability("NSW"))

    def test_forecast_data_helpers_extract_hourly_and_daily(self):
        forecast_full = {
            "hourly": {
                "time": ["2026-04-09T12:00", "2026-04-10T12:00"],
                "relative_humidity_2m": [50, 60],
                "dew_point_2m": [10, 11],
                "precipitation": [0.0, 0.5],
                "cloud_cover": [20, 80],
                "wind_speed_10m": [12, 14],
                "wind_direction_10m": [180, 270],
                "shortwave_radiation": [600, 300],
                "uv_index": [5, 2],
            },
            "daily": {
                "sunrise": ["2026-04-09T06:00", "2026-04-10T06:01"],
                "sunset": ["2026-04-09T18:00", "2026-04-10T18:02"],
                "uv_index_max": [6, 4],
                "precipitation_sum": [0.0, 2.0],
                "precipitation_probability_max": [10, 70],
                "temperature_2m_max": [22.0, 18.0],
                "temperature_2m_min": [12.0, 9.0],
            },
        }
        daily = get_daily_forecast(forecast_full, day=1)
        self.assertEqual(daily["tmax_model"], 18.0)
        self.assertEqual(daily["precip_prob"], 70)

        import forecast.project_forecast_data as project_forecast_data
        original_datetime = project_forecast_data.datetime

        class FakeDatetime:
            @staticmethod
            def now(tz=None):
                return __import__("datetime").datetime(2026, 4, 9, 12, 0, tzinfo=__import__("datetime").timezone.utc)

        project_forecast_data.datetime = FakeDatetime
        try:
            hour_now = get_forecast_hour(forecast_full, utc_offset=0, day=0)
            hour_tomorrow = get_forecast_hour(forecast_full, utc_offset=0, day=1)
            exact = get_forecast_at_local_hour(forecast_full, utc_offset=0, local_hour=12, day=1)
        finally:
            project_forecast_data.datetime = original_datetime

        self.assertEqual(hour_now["humidity"], 50)
        self.assertEqual(hour_tomorrow["humidity"], 60)
        self.assertEqual(exact["wind_dir"], 270)

    def test_tomorrow_explanation_helpers_return_structured_content(self):
        cfg = {
            "wind_south_range": (135, 225),
            "wind_cold_range": (315, 90),
            "wind_west_range": (255, 315),
        }
        fh = {
            "cloud_cover": 10,
            "wind_spd": 18,
            "wind_dir": 180,
            "dew_point": 8,
            "humidity": 35,
            "cape": 0,
            "lifted_index": 2,
            "soil_moisture": 0.15,
            "cloud_low": 0,
            "cloud_mid": 0,
            "cloud_high": 10,
        }
        fd = {"precip_prob": 10, "precip_sum": 0.0}
        factors, risks = build_tomorrow_key_factors(cfg, fh, fd, 24.0)
        self.assertTrue(any("ясно" in x for x in factors))
        self.assertTrue(any("облаков почти нет" in x for x in factors))
        self.assertTrue(any("южный ветер" in x for x in factors))

        exp = build_tomorrow_expert_lines(
            cfg=cfg,
            icao="TEST",
            fh=fh,
            fd=fd,
            models={"GFS": 24.0, "ECMWF": 24.2},
            tmax_ensemble=24.0,
            today_max=22.0,
            tmr_odds={"24": 0.2},
            get_outcome=lambda temp, icao: f"{round(temp)}°C",
            analyze_cape=lambda cape, li: ("LOW", 0, None),
            analyze_cloud_type=lambda low, mid, high, cover: ("☀️ Ясно", 0, "Ясное небо"),
            analyze_soil_moisture=lambda sm, pp: ("dry", 0, None),
            analyze_sea_breeze=lambda *args, **kwargs: (None, 0, None),
        )
        self.assertTrue(any("прогноз надёжный" in x for x in exp))
        self.assertTrue(any("потенциальный эдж" in x for x in exp))

    def test_today_explanation_helper_returns_core_lines(self):
        exp = build_today_expert_lines(
            icao="TEST",
            temp=22.0,
            d={"wind_dir": "180", "wind_kt": 10, "temp_c": 22, "dewpoint_c": 8},
            fh={"humidity": 35, "cape": 0, "lifted_index": 2, "soil_moisture": 0.1, "cloud_cover": 10, "cloud_low": 0, "cloud_mid": 0, "cloud_high": 0, "t850": 15},
            spread=14.0,
            factors={"wind_label": "🔥 Горячий ветер +1.2°C", "wind_bonus": 1.2, "rain_penalty": 0.0, "ts_penalty": 0.0, "has_inversion": False},
            st={"stats_log": []},
            fcst_val=24.0,
            method="MODEL_BASED",
            hours_to_peak=2.0,
            model_ref=24.5,
            model_range=(24.0, 24.6),
            day_max_observed=22.5,
            get_outcome=lambda temp, icao: f"{round(temp)}°C",
            analyze_cape=lambda cape, li: ("LOW", 0, None),
            analyze_cloud_type=lambda low, mid, high, cover: ("☀️ Ясно", 0, "Ясно"),
            analyze_soil_moisture=lambda sm, rp: ("dry", 0, None),
            analyze_sea_breeze=lambda *args, **kwargs: (None, 0, None),
            now_local_h=12,
        )
        self.assertTrue(any("южная адвекция" in x.lower() or "ветер 180" in x.lower() for x in exp))
        self.assertTrue(any("ожидаю MAX" in x for x in exp))

    def test_simple_anomaly_lines_translate_numbers_into_plain_language(self):
        lines = build_simple_anomaly_lines(
            25.4,
            {"mean": 21.8, "maxes": [20.0, 21.0, 22.0, 23.0, 24.5, 25.0]},
        )
        self.assertTrue(any("теплее обычного" in x for x in lines))
        self.assertTrue(any("тёпл" in x for x in lines))

    def test_simple_station_consensus_lines_flag_local_overheating(self):
        lines = build_simple_station_consensus_lines(
            27.0,
            [{"temp": 25.1}, {"temp": 25.4}, {"temp": 25.6}],
        )
        self.assertTrue(any("локальный перегрев" in x for x in lines))

    def test_decision_context_lines_summarize_day_signal_and_stability(self):
        lines = build_decision_context_lines(
            predicted_max=25.4,
            hist_stats={"mean": 21.8, "maxes": [20.0, 21.0, 22.0, 23.0, 24.5, 25.0]},
            primary_temp=25.3,
            nearby=[{"temp": 25.0}, {"temp": 25.4}, {"temp": 25.6}],
            wu_temp=25.2,
            pws_temp=25.4,
            confidence=82,
            hours_to_peak=1.5,
            factors={"past_peak": False, "peak_locked": False, "rain_penalty": 0.0, "ts_penalty": 0.0},
            regime_info={"title": "устойчивый прогрев", "summary": "день идёт ровно"},
        )
        self.assertTrue(any("теплее обычного" in x for x in lines))
        self.assertTrue(any("подтверждают" in x for x in lines))
        self.assertTrue(any("Режим дня" in x for x in lines))
        self.assertTrue(any("рабочий" in x or "устойчив" in x for x in lines))

    def test_decision_context_lines_do_not_repeat_post_peak_message(self):
        lines = build_decision_context_lines(
            predicted_max=22.0,
            hist_stats={},
            primary_temp=19.0,
            nearby=[],
            wu_temp=None,
            pws_temp=None,
            confidence=88,
            hours_to_peak=0.0,
            factors={"past_peak": True, "peak_locked": False},
            regime_info={"regime": "post_peak_lock", "title": "день после пика", "summary": "основной пик уже сформирован"},
        )
        self.assertTrue(any("Режим дня" in x for x in lines))
        self.assertFalse(any("Сценарий уже почти закрыт" in x for x in lines))

    def test_compute_weather_regime_detects_rain_limited_day(self):
        regime = compute_weather_regime(
            predicted_max=12.9,
            current_temp=12.0,
            confidence=74,
            hours_to_peak=4.5,
            factors={"rain_penalty": -2.0, "sea_breeze_penalty": 0.0},
            consensus_info={"status": "mixed"},
            nowcast_info={"status": "low"},
            boundary_risk_info={"status": "low"},
        )
        self.assertEqual(regime["regime"], "rain_limited")
        self.assertIn("осадки", regime["title"].lower() + " " + regime["summary"].lower())

    def test_compute_weather_regime_detects_boundary_day(self):
        regime = compute_weather_regime(
            predicted_max=4.1,
            current_temp=4.0,
            confidence=71,
            hours_to_peak=1.2,
            factors={},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
            boundary_risk_info={"status": "high"},
        )
        self.assertEqual(regime["regime"], "boundary_day")
        self.assertIn("границ", regime["summary"].lower())

    def test_compute_weather_regime_detects_moscow_boundary_trap(self):
        regime = compute_weather_regime(
            icao="UUWW",
            predicted_max=4.1,
            current_temp=3.9,
            confidence=72,
            hours_to_peak=1.5,
            factors={},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
            boundary_risk_info={"status": "high"},
        )
        self.assertEqual(regime["regime"], "continental_boundary_day")
        self.assertIn("погранич", regime["title"].lower() + " " + regime["summary"].lower())

    def test_compute_weather_regime_detects_shanghai_transition_day(self):
        regime = compute_weather_regime(
            icao="ZSPD",
            predicted_max=19.0,
            current_temp=17.4,
            confidence=76,
            hours_to_peak=2.8,
            factors={"cloud_penalty": -1.2, "rain_penalty": -0.4},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "medium"},
            boundary_risk_info={"status": "low"},
        )
        self.assertEqual(regime["regime"], "china_coastal_regime_switch")
        self.assertIn("china coast", regime["title"].lower())

    def test_compute_weather_regime_detects_coastal_station_trap(self):
        regime = compute_weather_regime(
            icao="LLBG",
            predicted_max=25.2,
            current_temp=23.8,
            confidence=73,
            hours_to_peak=2.4,
            factors={"sea_breeze_penalty": -1.1},
            consensus_info={"status": "local_hotspot"},
            nowcast_info={"status": "low"},
            boundary_risk_info={"status": "low"},
        )
        self.assertEqual(regime["regime"], "coastal_station_trap")
        self.assertIn("прибреж", regime["title"].lower() + " " + regime["summary"].lower())

    def test_decision_screen_lines_combine_edge_nowcast_consensus_and_boundary(self):
        lines = build_decision_screen_lines(
            edge_info={
                "action": "BUY",
                "contract_label": "≥27",
                "market_prob": 0.01,
                "our_prob": 0.64,
                "edge_pct": 0.63,
            },
            consensus_info={
                "status": "local_hotspot",
                "min_temp": 25.0,
                "max_temp": 25.8,
                "score": 0.35,
            },
            nowcast_info={"status": "high", "summary": "сценарий может быстро измениться"},
            boundary_risk_info={"status": "medium", "summary": "поздний пограничный сценарий остаётся хрупким"},
            decision_info={"decision": "WAIT", "reason": "нужно перепроверить", "score": 0.55},
        )
        self.assertTrue(any("Рынок" in x and "BUY" in x for x in lines))
        self.assertTrue(any("Соседи" in x and "перегрев" in x.lower() for x in lines))
        self.assertTrue(any("пика" in x.lower() for x in lines))
        self.assertTrue(any("Nowcast" in x and "высокий" in x.lower() for x in lines))
        self.assertTrue(any("Итог" in x and "WAIT" in x for x in lines))

    def test_tomorrow_decision_context_lines_are_simple_and_human(self):
        lines = build_tomorrow_decision_context_lines(
            tmax_ensemble=26.0,
            today_max=23.5,
            model_values=[25.8, 26.0, 26.2],
        )
        self.assertTrue(any("теплее сегодня" in x for x in lines))
        self.assertTrue(any("устойчив" in x or "согласованы" in x for x in lines))

    def test_compact_expert_signal_combines_anomaly_consensus_nowcast(self):
        lines = build_compact_expert_signal(
            predicted_max=26.0,
            hist_stats={"mean": 21.8, "maxes": [20.0, 21.0, 22.0, 23.0, 24.5, 25.0]},
            primary_temp=25.5,
            nearby=[{"temp": 25.1}, {"temp": 25.4}, {"temp": 25.6}],
            wu_temp=25.4,
            pws_temp=25.5,
            nowcast_info={"status": "medium"},
        )
        self.assertTrue(any("теплее обычного" in x for x in lines))
        self.assertTrue(any("станции" in x.lower() for x in lines))
        self.assertTrue(any("nowcast" in x.lower() for x in lines))


if __name__ == "__main__":
    unittest.main()
