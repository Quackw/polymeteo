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


class WeatherMathTests(unittest.TestCase):
    def test_airport_observation_detects_speci(self):
        info = summarize_airport_observation("SPECI RJTT 120330Z 18012KT 9999 FEW020 20/10 Q1012", 4, source="AviationWX")
        self.assertEqual(info["type"], "SPECI")
        self.assertEqual(info["risk"], "change")
        self.assertIn("внеплановое", info["line"])

    def test_airport_observation_uses_human_fresh_wording(self):
        info = summarize_airport_observation("METAR ZSPD 120330Z 18012KT 9999 FEW020 20/10 Q1012", 10, source="AviationWX")
        self.assertEqual(info["risk"], "normal")
        self.assertIn("свежее airport update", info["line"])

    def test_airport_observation_uses_human_recent_wording(self):
        info = summarize_airport_observation("METAR EGLC 120330Z 18012KT 9999 FEW020 20/10 Q1012", 25, source="AviationWX")
        self.assertEqual(info["risk"], "normal")
        self.assertIn("ещё рабочее", info["line"])

    def test_taf_airport_plan_extracts_target_day_weather(self):
        raw = (
            "TAF RJTT 120000Z 1200/1306 18012KT 9999 FEW020 "
            "TEMPO 1206/1210 SHRA BKN015 "
            "BECMG 1212/1214 22020G30KT"
        )
        lines = summarize_taf_airport_plan(raw, target_day=12, label="сегодня")
        self.assertTrue(any("ливневый дождь" in line for line in lines))
        self.assertTrue(any("порывы" in line for line in lines))

    def test_taf_timeline_prioritizes_peak_window(self):
        raw = (
            "TAF RJTT 120000Z 1200/1306 18012KT 9999 FEW020 "
            "TEMPO 1206/1210 SHRA BKN015 "
            "BECMG 1212/1214 22020G30KT"
        )
        lines = build_taf_timeline(raw, target_day=12, peak_hour_utc=13, label="сегодня")
        self.assertTrue(lines)
        self.assertIn("около пика", lines[0])
        self.assertIn("ветер", lines[0])

    def test_taf_timeline_returns_calm_line_when_no_peak_risk(self):
        raw = "TAF RJTT 120000Z 1200/1306 18008KT 9999 FEW020"
        lines = build_taf_timeline(raw, target_day=12, peak_hour_utc=13, label="сегодня")
        self.assertTrue(any("спокойный" in line for line in lines))

    def test_temperature_trajectory_flags_behind_with_weak_satellite(self):
        info = build_temperature_trajectory(
            current_temp=18.0,
            predicted_max=23.0,
            day_max=18.2,
            hours_to_peak=2.0,
            past_peak=False,
            temp_history=[("10:00", 17.8), ("10:30", 18.0), ("11:00", 18.1), ("11:30", 18.2)],
            satellite_info={"status": "weak"},
            nowcast_info={"status": "low"},
        )
        self.assertEqual(info["status"], "behind")
        self.assertEqual(info["risk"], "high")
        self.assertIn("отстаёт", info["line"])

    def test_temperature_trajectory_confirms_on_track(self):
        info = build_temperature_trajectory(
            current_temp=20.0,
            predicted_max=22.0,
            day_max=20.0,
            hours_to_peak=2.0,
            past_peak=False,
            temp_history=[("10:00", 18.0), ("10:30", 18.6), ("11:00", 19.3), ("11:30", 20.0)],
            satellite_info={"status": "strong"},
            nowcast_info={"status": "low"},
        )
        self.assertEqual(info["status"], "on_track")
        self.assertEqual(info["risk"], "low")
        self.assertIn("по плану", info["line"])

    def test_temperature_trajectory_handles_unknown_hours_to_peak(self):
        info = build_temperature_trajectory(
            current_temp=11.0,
            predicted_max=15.0,
            day_max=11.0,
            hours_to_peak=None,
            past_peak=False,
            temp_history=[("10:00", 10.6), ("10:30", 10.9), ("11:00", 11.0)],
            satellite_info={"status": "neutral"},
            nowcast_info={"status": "low"},
        )
        self.assertEqual(info["status"], "hours_to_peak_unknown")
        self.assertEqual(info["risk"], "medium")
        self.assertIn("не подтверждено", info["line"])

    def test_growth_focus_lines_use_late_day_not_solar_wording_after_peak(self):
        lines = build_growth_focus_lines(
            current_temp=12.0,
            predicted_max=16.0,
            hours_to_peak=0.0,
            past_peak=True,
            factors={"peak_locked": True},
            trajectory_info={},
            consensus_info={},
            nowcast_info={},
            day_state_info={"state": "PEAK_LOCKED"},
        )
        joined = " ".join(lines).lower()
        self.assertIn("после пика", joined)
        self.assertNotIn("дальше всё решат солнце", joined)

    def test_growth_focus_lines_use_pre_sunrise_wording_before_day_starts(self):
        lines = build_growth_focus_lines(
            current_temp=16.0,
            predicted_max=19.0,
            hours_to_peak=9.0,
            past_peak=False,
            factors={"cloud_penalty": -0.9},
            trajectory_info={},
            consensus_info={},
            nowcast_info={},
            day_state_info={"state": "PRE_SUNRISE"},
        )
        joined = " ".join(lines).lower()
        self.assertIn("после рассвета", joined)
        self.assertNotIn("главный стоп-фактор: облачность", joined)

    def test_satellite_heating_summarizes_clear_sky_efficiency(self):
        info = summarize_satellite_heating(
            {"shortwave": 720, "clear_sky": 900, "direct": 520, "diffuse": 120}
        )
        self.assertEqual(info["status"], "strong")
        self.assertAlmostEqual(info["efficiency"], 0.8)
        self.assertIn("80%", info["line"])

    def test_satellite_hour_uses_local_target_date_and_nearest_hour(self):
        data = {
            "hourly": {
                "time": ["2026-04-12T12:00", "2026-04-12T13:00", "2026-04-12T14:00"],
                "shortwave_radiation": [500, 650, 700],
                "shortwave_radiation_clear_sky": [800, 850, 900],
                "direct_radiation": [300, 430, 500],
                "diffuse_radiation": [200, 220, 200],
                "terrestrial_radiation": [1000, 1050, 1100],
            }
        }
        snap = get_satellite_radiation_hour(
            data,
            utc_offset=9,
            local_hour=13,
            day=0,
            now_utc=__import__("datetime").datetime(2026, 4, 11, 20, 0, tzinfo=__import__("datetime").timezone.utc),
        )
        self.assertEqual(snap["time"], "2026-04-12T13:00")
        self.assertEqual(snap["shortwave"], 650)

    def test_round_half_up_handles_contract_boundary(self):
        self.assertEqual(round_half_up(20.5), 21)
        self.assertEqual(round_half_up(20.4), 20)

    def test_compute_spread_keeps_zero_values(self):
        self.assertEqual(compute_spread(0.0, -2.0), 2.0)
        self.assertEqual(compute_spread(0.0, 0.0), 0.0)
        self.assertIsNone(compute_spread(None, 0.0))

    def test_should_use_taf_tx_rejects_large_model_divergence(self):
        self.assertFalse(should_use_taf_tx(20.0, 24.0, model_avg=20.5, hrs_left=2.0))

    def test_should_use_taf_tx_accepts_reasonable_anchor(self):
        self.assertTrue(should_use_taf_tx(20.0, 21.5, model_avg=21.0, hrs_left=2.0))

    def test_rounding_risk_str_matches_half_up_rounding(self):
        text = rounding_risk_str(20.5, [20.5, 21.5, 22.5])
        self.assertIn("21°C", text)

    def test_resolve_station_day_for_user_maps_tokyo_tomorrow_to_local_today(self):
        from datetime import datetime, timezone

        ctx = resolve_station_day_for_user(
            "RJTT",
            user_day_shift=1,
            now_utc=datetime(2026, 4, 9, 20, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(ctx["station_day_index"], 0)
        self.assertEqual(str(ctx["target_user_date"]), "2026-04-10")

    def test_compute_wind_adjustment_for_cold_wind(self):
        bonus, label = compute_wind_adjustment("010", 15, (120, 220), (250, 310), cold_wind=True)
        self.assertLess(bonus, 0)
        self.assertIn("Холодный ветер", label)

    def test_describe_precip_penalty_skips_precip_after_peak(self):
        penalty, label = describe_precip_penalty(
            False,
            40,
            (9, 18),
            hrs_left=1.0,
            now_utc=__import__("datetime").datetime(2026, 4, 9, 10, 0, tzinfo=__import__("datetime").timezone.utc),
        )
        self.assertEqual(penalty, 0.0)
        self.assertIsNone(label)

    def test_cap_temperature_growth_limits_unrealistic_jump(self):
        self.assertEqual(cap_temperature_growth(20.0, 23.0, 0.5), 20.5)

    def test_clear_morning_upside_opens_ceiling_when_airport_catches_model_early(self):
        upside = compute_clear_morning_upside(
            current_temp=8.0,
            day_max=8.0,
            model_avg=7.7,
            hours_to_peak=4.0,
            cloud_cover=5,
            cloud_low=0,
            shortwave_radiation=680,
            precip=0.0,
            has_phenomena=False,
            wind_kt=6,
        )
        self.assertIsNotNone(upside["candidate"])
        self.assertGreaterEqual(upside["candidate"], 11.0)
        self.assertLessEqual(upside["candidate"], 12.0)

    def test_clear_morning_upside_blocked_by_low_cloud_or_precip(self):
        cloudy = compute_clear_morning_upside(
            current_temp=7.0,
            day_max=7.0,
            model_avg=7.7,
            hours_to_peak=4.0,
            cloud_cover=90,
            cloud_low=80,
            shortwave_radiation=180,
            precip=0.0,
            has_phenomena=False,
            wind_kt=6,
        )
        rainy = compute_clear_morning_upside(
            current_temp=7.0,
            day_max=7.0,
            model_avg=7.7,
            hours_to_peak=4.0,
            cloud_cover=5,
            cloud_low=0,
            shortwave_radiation=680,
            precip=0.4,
            has_phenomena=False,
            wind_kt=6,
        )
        self.assertIsNone(cloudy["candidate"])
        self.assertIsNone(rainy["candidate"])

    def test_forecast_safety_lifts_dangerous_underforecast_before_peak(self):
        audit = audit_forecast_safety(
            icao="EFHK",
            current_temp=8.0,
            day_max=8.0,
            forecast=8.5,
            model_ref=7.7,
            model_range=(7.0, 9.9),
            hours_to_peak=3.5,
            past_peak=False,
            confidence=85,
            factors={},
            metar_age_min=8,
        )
        self.assertEqual(audit["status"], "danger")
        self.assertGreaterEqual(audit["adjusted_forecast"], 10.0)
        self.assertLessEqual(audit["confidence"], 55)

    def test_forecast_safety_caps_unexplained_upside(self):
        audit = audit_forecast_safety(
            icao="EPWA",
            current_temp=9.0,
            day_max=10.0,
            forecast=19.0,
            model_ref=13.8,
            model_range=(12.6, 14.3),
            hours_to_peak=3.0,
            past_peak=False,
            confidence=80,
            factors={},
            metar_age_min=6,
        )
        self.assertEqual(audit["status"], "danger")
        self.assertLessEqual(audit["adjusted_forecast"], 17.3)

    def test_forecast_safety_flags_cross_component_mismatch(self):
        audit = audit_forecast_safety(
            icao="LLBG",
            current_temp=22.0,
            day_max=22.0,
            forecast=22.0,
            model_ref=21.6,
            model_range=(21.1, 21.9),
            hours_to_peak=2.2,
            past_peak=False,
            confidence=85,
            factors={},
            metar_age_min=7,
            context_forecast=27.6,
        )
        lines = format_safety_lines(audit)
        self.assertIn("разные части бота", " ".join(lines))
        self.assertLessEqual(audit["confidence"], 55)

    def test_forecast_safety_caps_rebound_after_drop_from_day_max(self):
        audit = audit_forecast_safety(
            icao="LEMD",
            current_temp=13.0,
            day_max=16.0,
            forecast=18.0,
            model_ref=14.2,
            model_range=(13.4, 14.7),
            hours_to_peak=2.0,
            past_peak=False,
            confidence=78,
            factors={"temp_trend_rate": 0.0},
            metar_age_min=12,
        )
        self.assertEqual(audit["status"], "watch")
        self.assertLessEqual(audit["adjusted_forecast"], 16.5)
        self.assertLessEqual(audit["confidence"], 62)

    def test_forecast_safety_caps_forecast_when_max_was_overnight(self):
        audit = audit_forecast_safety(
            icao="LEMD",
            current_temp=13.0,
            day_max=16.0,
            forecast=18.0,
            model_ref=14.2,
            model_range=(13.4, 14.7),
            hours_to_peak=2.0,
            past_peak=False,
            confidence=78,
            factors={"temp_trend_rate": 0.0},
            metar_age_min=12,
            day_max_local_hour=2.0,
        )
        self.assertEqual(audit["status"], "watch")
        self.assertEqual(audit["adjusted_forecast"], 16.0)
        self.assertLessEqual(audit["confidence"], 60)

    def test_forecast_safety_does_not_cap_overnight_max_far_before_peak(self):
        audit = audit_forecast_safety(
            icao="RJTT",
            current_temp=16.0,
            day_max=17.0,
            forecast=22.6,
            model_ref=22.8,
            model_range=(21.0, 23.0),
            hours_to_peak=10.5,
            past_peak=False,
            confidence=75,
            factors={"temp_trend_rate": None},
            metar_age_min=12,
            day_max_local_hour=1.0,
        )
        self.assertEqual(audit["status"], "caution")
        self.assertEqual(audit["adjusted_forecast"], 22.6)
        self.assertLessEqual(audit["confidence"], 72)

    def test_forecast_safety_caps_when_saved_max_time_is_unknown(self):
        audit = audit_forecast_safety(
            icao="EFHK",
            current_temp=10.0,
            day_max=11.0,
            forecast=14.0,
            model_ref=7.7,
            model_range=(7.0, 9.9),
            hours_to_peak=2.5,
            past_peak=False,
            confidence=78,
            factors={},
            metar_age_min=8,
            day_max_time_unknown=True,
        )
        self.assertEqual(audit["status"], "watch")
        self.assertLessEqual(audit["adjusted_forecast"], 11.5)

    def test_compute_cloud_adjustment_penalizes_low_cloud(self):
        penalty, label = compute_cloud_adjustment(90, cloud_low=80, cloud_mid=20, cloud_high=10, shortwave_radiation=250)
        self.assertLess(penalty, -2.0)
        self.assertIn("низкая", label)

    def test_compute_sea_breeze_adjustment_detects_high_risk_onshore_flow(self):
        risk, penalty, label = compute_sea_breeze_adjustment(
            "LLBG",
            temp=28.0,
            wind_dir="270",
            wind_kt=10,
            local_hour=15,
            fh={"humidity": 62, "cloud_cover": 20, "shortwave": 720, "cloud_low": 10},
        )
        self.assertIn("ВЫСОКИЙ", risk)
        self.assertLess(penalty, -2.0)
        self.assertIn("бриз", label.lower())

    def test_compute_sea_breeze_adjustment_skips_when_low_cloud_blocks_heating(self):
        risk, penalty, label = compute_sea_breeze_adjustment(
            "EGLC",
            temp=24.0,
            wind_dir="220",
            wind_kt=8,
            local_hour=15,
            fh={"humidity": 70, "cloud_cover": 90, "shortwave": 200, "cloud_low": 85},
        )
        self.assertIsNone(risk)
        self.assertEqual(penalty, 0.0)
        self.assertIsNone(label)

    def test_choose_predicted_max_uses_taf_anchor_when_enabled(self):
        pred = choose_predicted_max(20.0, 20.3, 22.0, True, -0.5, 0.4, False, 21.0)
        self.assertAlmostEqual(pred, 21.9)

    def test_choose_predicted_max_keeps_observed_day_max_after_peak(self):
        pred = choose_predicted_max(22.0, 25.0, None, False, -2.0, 0.0, True, 24.0)
        self.assertEqual(pred, 25.0)

    def test_select_forecast_method_uses_hybrid_when_airport_reaches_model_too_early(self):
        choice = select_forecast_method(
            hours_to_peak=4.0,
            model_avg=7.2,
            trend_forecast=9.4,
            temp_current=7.0,
            icao="EFHK",
            past_peak=False,
            day_max=7.1,
        )
        self.assertEqual(choice["method"], "MODEL_BASED")
        self.assertGreater(choice["forecast"], 7.2)
        self.assertTrue(any("hybrid" in reason for reason in choice["reasoning"]))

    def test_compute_recent_temp_trend_detects_cooling(self):
        hist = [("14:00", 25.4), ("14:01", 25.3), ("14:02", 25.1), ("14:03", 24.9)]
        trend = compute_recent_temp_trend(hist)
        self.assertLess(trend, -4.0)

    def test_compute_recent_temp_trend_uses_real_elapsed_time(self):
        hist = [("10:00", 20.0), ("10:30", 21.0)]
        trend = compute_recent_temp_trend(hist)
        self.assertAlmostEqual(trend, 2.0, places=1)

    def test_compute_recent_temp_trend_handles_midnight_wrap(self):
        hist = [("23:50", 5.0), ("00:10", 5.4)]
        trend = compute_recent_temp_trend(hist)
        self.assertAlmostEqual(trend, 1.2, places=1)

    def test_compute_intraday_growth_bias_penalizes_stalled_heating(self):
        hist = [("11:00", 21.0), ("11:20", 21.1), ("11:40", 21.0), ("12:00", 20.9)]
        info = compute_intraday_growth_bias(hist, hours_to_peak=1.2, current_temp=20.9, day_max=21.1)
        self.assertLess(info["bias"], 0.0)
        self.assertIn("маловероятен", info["label"])

    def test_compute_intraday_growth_bias_rewards_fast_heating(self):
        hist = [("09:00", 16.0), ("09:20", 16.6), ("09:40", 17.3), ("10:00", 18.0)]
        info = compute_intraday_growth_bias(hist, hours_to_peak=2.5, current_temp=18.0, day_max=19.0)
        self.assertGreater(info["bias"], 0.0)
        self.assertIn("быстрый", info["label"])

    def test_assess_peak_lock_locks_when_temp_is_falling_near_peak(self):
        hist = [("13:45", 25.7), ("13:46", 25.7), ("13:47", 25.6), ("13:48", 25.4), ("13:49", 25.2)]
        locked, reason, trend = assess_peak_lock(
            day_max=25.7,
            current_temp=25.2,
            hours_to_peak=0.4,
            past_peak=False,
            temp_history=hist,
        )
        self.assertTrue(locked)
        self.assertIn("ниже дневного MAX", reason)
        self.assertLess(trend, -1.0)

    def test_extract_polymarket_odds_parses_exact_and_range_contracts(self):
        events = [{
            "markets": [
                {
                    "groupItemTitle": "4°C",
                    "outcomes": "[\"Yes\", \"No\"]",
                    "outcomePrices": "[0.028, 0.972]",
                },
                {
                    "groupItemTitle": "3°C or below",
                    "outcomes": "[\"Yes\", \"No\"]",
                    "outcomePrices": "[0.41, 0.59]",
                },
                {
                    "groupItemTitle": "5°C or higher",
                    "outcomes": "[\"Yes\", \"No\"]",
                    "outcomePrices": "[0.19, 0.81]",
                },
            ]
        }]
        odds = _extract_polymarket_odds(events)
        self.assertEqual(odds["4"], 0.028)
        self.assertEqual(odds["≤3"], 0.41)
        self.assertEqual(odds["≥5"], 0.19)

    def test_confidence_drops_for_stale_and_stormy_setup(self):
        conf = compute_forecast_confidence(
            model_spread=2.8,
            factors={
                "past_peak": False,
                "use_taf_tx": False,
                "taf_rejected": True,
                "ts_penalty": -3.0,
                "rain_penalty": -1.5,
                "visibility_penalty": -1.0,
                "has_inversion": True,
                "bl_correction": 0.3,
                "bias": 2.1,
            },
            metar_age_min=70,
            has_metar=True,
        )
        self.assertLess(conf, 40)

    def test_confidence_is_high_for_tight_models_after_peak(self):
        conf = compute_forecast_confidence(
            model_spread=0.5,
            factors={
                "past_peak": True,
                "use_taf_tx": True,
                "taf_rejected": False,
                "ts_penalty": 0.0,
                "rain_penalty": 0.0,
                "visibility_penalty": 0.0,
                "has_inversion": False,
                "bl_correction": 0.0,
                "bias": 0.2,
            },
            metar_age_min=5,
            has_metar=True,
        )
        self.assertGreaterEqual(conf, 90)

    def test_compute_temperature_anomaly_returns_structured_rarity(self):
        anomaly = compute_temperature_anomaly(
            25.4,
            {"mean": 21.8, "std": 1.5, "maxes": [20.0, 21.0, 22.0, 23.0, 24.5, 25.0]},
        )
        self.assertEqual(anomaly["category"], "warmer")
        self.assertEqual(anomaly["rarity"], "very_warm")
        self.assertEqual(anomaly["percentile"], 100)
        self.assertEqual(anomaly["station_climate"], "wide")
        self.assertGreater(anomaly["robust_z"], 1.0)

    def test_compute_temperature_anomaly_flags_tight_station_climate(self):
        anomaly = compute_temperature_anomaly(
            27.5,
            {"mean": 21.8, "std": 1.2, "maxes": [21.0, 21.2, 21.4, 21.6, 21.8, 22.0, 22.2, 22.4]},
        )
        self.assertEqual(anomaly["station_climate"], "tight")
        self.assertEqual(anomaly["intensity"], "extreme")

    def test_compute_station_consensus_detects_confirmed_signal(self):
        consensus = compute_station_consensus(
            primary_temp=25.3,
            nearby=[
                {"temp": 25.0, "dist_km": 5},
                {"temp": 25.4, "dist_km": 12},
                {"temp": 25.6, "dist_km": 18},
            ],
            wu_temp=25.2,
            pws_temp=25.4,
        )
        self.assertEqual(consensus["status"], "confirmed")
        self.assertGreaterEqual(consensus["score"], 0.8)
        self.assertLess(consensus["weighted_spread"], 0.7)

    def test_compute_station_consensus_detects_local_hotspot(self):
        consensus = compute_station_consensus(
            primary_temp=27.0,
            nearby=[
                {"temp": 25.1, "dist_km": 6},
                {"temp": 25.4, "dist_km": 10},
                {"temp": 25.6, "dist_km": 14},
            ],
            wu_temp=None,
            pws_temp=None,
        )
        self.assertEqual(consensus["status"], "local_hotspot")
        self.assertLessEqual(consensus["score"], 0.4)

    def test_compute_station_consensus_downweights_far_neighbors(self):
        consensus = compute_station_consensus(
            primary_temp=27.0,
            nearby=[
                {"temp": 26.8, "dist_km": 4},
                {"temp": 26.9, "dist_km": 8},
                {"temp": 24.0, "dist_km": 80},
            ],
            wu_temp=None,
            pws_temp=None,
        )
        self.assertEqual(consensus["status"], "confirmed")
        self.assertLess(consensus["weighted_spread"], consensus["spread"])

    def test_airport_live_status_flags_live_confirmed_signal(self):
        info = summarize_airport_live_status(
            metar_age_min=6,
            temp_history=[("10:00", 18.0), ("10:20", 18.5), ("10:40", 19.0), ("11:00", 19.5)],
            consensus_info={"status": "confirmed"},
            wu_temp=19.0,
            metar_temp=19.2,
        )
        self.assertEqual(info["freshness"], "live")
        self.assertGreaterEqual(info["quality_score"], 0.8)
        self.assertTrue(any("свежие" in line for line in info["lines"]))

    def test_airport_live_status_penalizes_local_hotspot(self):
        info = summarize_airport_live_status(
            metar_age_min=8,
            temp_history=[("12:00", 24.0), ("12:20", 24.2), ("12:40", 24.1), ("13:00", 24.0)],
            consensus_info={"status": "local_hotspot"},
            wu_temp=24.9,
            metar_temp=24.0,
        )
        self.assertLess(info["quality_score"], 0.8)
        self.assertTrue(any("локальный перегрев" in line for line in info["lines"]))

    def test_early_warning_detects_strengthening_scenario(self):
        warning = compute_early_warning(
            hours_to_peak=2.0,
            past_peak=False,
            factors={"growth_trend_rate": 1.1, "growth_bias": 0.4, "past_peak": False},
            nowcast_info={"status": "low", "signal": "stable_heating"},
            consensus_info={"status": "confirmed"},
            airport_live_info={"quality_score": 0.9},
        )
        self.assertEqual(warning["status"], "strengthening")
        self.assertIn("рынок", warning["summary"])

    def test_early_warning_detects_break_risk(self):
        warning = compute_early_warning(
            hours_to_peak=1.5,
            past_peak=False,
            factors={"growth_trend_rate": -0.4, "growth_bias": -0.3, "past_peak": False},
            nowcast_info={"status": "medium", "signal": "wind_shift_break"},
            consensus_info={"status": "soft_confirmed"},
            airport_live_info={"quality_score": 0.7},
        )
        self.assertEqual(warning["status"], "break_risk")
        self.assertIn("ветер", warning["summary"])

    def test_upstream_metar_selects_windward_sector(self):
        info = analyze_upstream_metar(
            airport_lat=0.0,
            airport_lon=0.0,
            airport_temp=20.0,
            wind_dir="270",
            wind_kt=20,
            nearby=[
                {"icao": "WEST", "lat": 0.0, "lon": -0.5, "temp": 18.0, "dist_km": 55.0},
                {"icao": "EAST", "lat": 0.0, "lon": 0.5, "temp": 25.0, "dist_km": 55.0},
            ],
        )
        self.assertEqual(info["status"], "risk")
        self.assertEqual(info["signal"], "cooler_upstream")
        self.assertEqual(info["upstream_count"], 1)

    def test_upstream_metar_supports_warmer_flow(self):
        info = analyze_upstream_metar(
            airport_lat=0.0,
            airport_lon=0.0,
            airport_temp=20.0,
            wind_dir="180",
            wind_kt=15,
            nearby=[
                {"icao": "SOUTH", "lat": -0.4, "lon": 0.0, "temp": 22.0, "dist_km": 44.0},
                {"icao": "NORTH", "lat": 0.4, "lon": 0.0, "temp": 17.0, "dist_km": 44.0},
            ],
        )
        self.assertEqual(info["status"], "supportive")
        self.assertEqual(info["signal"], "warmer_upstream")

    def test_bearing_and_angular_distance_handle_wraparound(self):
        self.assertAlmostEqual(bearing_deg(0.0, 0.0, 0.0, -1.0), 270.0, delta=0.1)
        self.assertEqual(angular_distance_deg(350, 10), 20)

    def test_compute_nowcast_risk_detects_high_instability(self):
        nowcast = compute_nowcast_risk(
            fh={"precip": 0.4, "cape": 1400, "lifted_index": -2, "cloud_low": 75, "cloud_cover": 90, "shortwave": 220},
            fd={"precip_prob": 70},
            pressure_history=[(0, 1014.0), (1, 1012.2)],
            temp_history=[("13:50", 26.0), ("13:51", 25.8), ("13:52", 25.6), ("13:53", 25.3)],
            factors={"ts_penalty": -3.0, "sea_breeze_penalty": -1.4},
        )
        self.assertEqual(nowcast["status"], "high")
        self.assertGreaterEqual(nowcast["score"], 6)
        self.assertIn(nowcast["signal"], ("reversal", "convective_break", "marine_turn"))

    def test_compute_nowcast_risk_stays_low_for_stable_setup(self):
        nowcast = compute_nowcast_risk(
            fh={"precip": 0.0, "cape": 50, "lifted_index": 2, "cloud_low": 5, "cloud_cover": 10, "shortwave": 700},
            fd={"precip_prob": 5},
            pressure_history=[(0, 1014.0), (1, 1014.1)],
            temp_history=[("11:00", 21.0), ("11:01", 21.1), ("11:02", 21.2), ("11:03", 21.2)],
            factors={"ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
        )
        self.assertEqual(nowcast["status"], "low")
        self.assertIn(nowcast["summary"], ("прямо сейчас признаков резкой поломки сценария мало", "прогрев пока держится уверенно, явных признаков поломки мало"))

    def test_compute_nowcast_risk_rewards_clear_and_accelerating_heating(self):
        nowcast = compute_nowcast_risk(
            fh={"precip": 0.0, "cape": 120, "lifted_index": 1, "cloud_low": 0, "cloud_cover": 8, "shortwave": 760},
            fd={"precip_prob": 0},
            pressure_history=[(0, 1013.5), (1, 1014.2)],
            temp_history=[("11:00", 20.0), ("11:01", 20.3), ("11:02", 20.7), ("11:03", 21.2), ("11:04", 21.8)],
            factors={"ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
        )
        self.assertEqual(nowcast["status"], "low")
        self.assertLessEqual(nowcast["score"], 1)
        self.assertEqual(nowcast["signal"], "stable_heating")
        self.assertIn("прогрев пока уверенно продолжается", nowcast["reasons"])

    def test_compute_nowcast_risk_detects_marine_turn(self):
        nowcast = compute_nowcast_risk(
            fh={"precip": 0.0, "cape": 80, "lifted_index": 1, "cloud_low": 25, "cloud_cover": 45, "shortwave": 520},
            fd={"precip_prob": 10},
            pressure_history=[(0, 1013.0), (1, 1012.8)],
            temp_history=[("12:00", 24.8), ("12:01", 24.7), ("12:02", 24.5), ("12:03", 24.2), ("12:04", 23.9)],
            factors={"ts_penalty": 0.0, "sea_breeze_penalty": -1.2},
        )
        self.assertIn(nowcast["status"], ("medium", "high"))
        self.assertEqual(nowcast["signal"], "marine_turn")
        self.assertIn("морск", nowcast["summary"].lower())

    def test_compute_nowcast_risk_detects_wind_shift_break(self):
        nowcast = compute_nowcast_risk(
            fh={"precip": 0.0, "cape": 60, "lifted_index": 1, "cloud_low": 20, "cloud_cover": 35, "shortwave": 500},
            fd={"precip_prob": 5},
            pressure_history=[(0, 1013.2), (1, 1013.0)],
            temp_history=[("12:00", 21.8), ("12:20", 21.8), ("12:40", 21.7), ("13:00", 21.6)],
            factors={"ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
            station_obs={"temp": 21.6, "sky": ["SCT020"], "phenomena": [], "wind_dir": "280", "wind_kt": 14},
            wind_history=[(0, "180", 8), (1, "280", 14)],
        )
        self.assertIn(nowcast["status"], ("medium", "high"))
        self.assertEqual(nowcast["signal"], "wind_shift_break")
        self.assertTrue(any("ветер" in reason for reason in nowcast["reasons"]))

    def test_compute_nowcast_risk_uses_external_obs_signal(self):
        nowcast = compute_nowcast_risk(
            fh={"precip": 0.0, "cape": 50, "lifted_index": 2, "cloud_low": 10, "cloud_cover": 20, "shortwave": 650},
            fd={"precip_prob": 5},
            pressure_history=[(0, 1012.5), (1, 1012.4)],
            temp_history=[("11:00", 24.0), ("11:01", 24.1), ("11:02", 24.1), ("11:03", 24.0)],
            factors={"ts_penalty": 0.0, "sea_breeze_penalty": 0.0},
            external_obs={"precip_rate": 0.4, "rh": 92, "temp": 24, "dewpt": 23},
        )
        self.assertIn(nowcast["status"], ("medium", "high"))
        self.assertTrue(any("внешний источник" in x.lower() for x in nowcast["reasons"]))


if __name__ == "__main__":
    unittest.main()
