import unittest
from datetime import datetime
from unittest import mock

from scripts import gamma_anchor, signal_alerter
from core.telegram_weather_card import render_telegram_weather_card


def _base_snapshot(**overrides):
    snapshot = {
        "city_name": "Madrid 🇪🇸",
        "icao": "LEMD",
        "target_local_date": "2026-05-03",
        "local_time": "12:00",
        "observation_time_utc": "2026-05-03T10:00:00Z",
        "weather_description": "Ясно, без осадков",
        "physics_profile": "Dry-run chaos profile",
        "temperature_c": 18.0,
        "wu_daily_max_c": 18.0,
        "forecast_max_c": 20.0,
        "anchor_tmax_c": 19.0,
        "trading_status": "🟢 OPEN",
        "trading_bias": "target_heating",
        "base_upside_c": 2.0,
        "confidence": 70,
        "target_strike": 20.0,
        "market_implied_prob": 0.45,
        "bot_true_prob": 62.0,
        "quant_memory_probability_pct": 62.0,
        "history_matches": 21,
        "edge_pct": 17.0,
        "source_sanity_gate": {"active": False},
        "wu_current_temp_c": 18.0,
        "metar_current_temp_c": 18.0,
        "consensus_string": "chaos test fixture",
    }
    snapshot.update(overrides)
    return snapshot


class ChaosResilienceTests(unittest.TestCase):
    def test_wu_missing_fails_closed_and_ui_does_not_type_error(self):
        with mock.patch("scripts.signal_alerter.fetch_noaa_awc_metar_temp") as noaa_fetch:
            event = signal_alerter._source_disagreement_event(
                "LEMD",
                {"wu_temp": None},
                noaa_timeout_sec=0.1,
            )

        noaa_fetch.assert_not_called()
        self.assertTrue(event["trade_blocked"])
        self.assertEqual(event["risk_grade"], "D")
        self.assertIn("WU LIVE FEED MISSING", event["flag"])

        text = render_telegram_weather_card(
            _base_snapshot(
                source_sanity_gate={"active": True, **event},
                wu_current_temp_c=None,
                metar_current_temp_c=18.0,
                market_implied_prob=None,
                bot_true_prob=None,
                edge_pct=None,
            ),
            mode="standard",
        )

        self.assertIn("Статус: 🔴 вход запрещён: источники ненадёжны", text)
        self.assertNotIn("Рекомендуемая ставка:", text)
        self.assertIn("источники:", text)
        self.assertIn("WU", text)

    def test_noaa_timeout_fails_closed_without_crashing_source_gate(self):
        with mock.patch(
            "scripts.signal_alerter.fetch_noaa_awc_metar_temp",
            side_effect=TimeoutError("NOAA socket stalled"),
        ):
            event = signal_alerter._source_disagreement_event(
                "LEMD",
                {"wu_temp": 18.0},
                noaa_timeout_sec=0.1,
            )

        self.assertTrue(event["trade_blocked"])
        self.assertEqual(event["basis"], "noaa_metar_missing")
        self.assertEqual(event["risk_grade"], "D")
        self.assertIsNone(event["metar_temp_c"])
        self.assertIn("NOAA", str(event["noaa"]))

        text = render_telegram_weather_card(
            _base_snapshot(
                source_sanity_gate={"active": True, **event},
                metar_current_temp_c=None,
                market_implied_prob=None,
                bot_true_prob=None,
                edge_pct=None,
            ),
            mode="standard",
        )

        self.assertIn("Статус: 🔴 вход запрещён: источники ненадёжны", text)
        self.assertNotIn("Рекомендуемая ставка:", text)

    def test_open_meteo_anchor_failure_marks_anchor_blocked_but_max_engine_renders(self):
        with mock.patch(
            "scripts.gamma_anchor.urllib.request.urlopen",
            side_effect=TimeoutError("open-meteo timeout"),
        ), mock.patch("scripts.gamma_anchor.time.sleep"):
            anchor = gamma_anchor.fetch_open_meteo_anchor(
                latitude=40.47,
                longitude=-3.56,
                timezone_name="Europe/Madrid",
                target_date="2026-05-03",
                timeout_sec=0.01,
                max_retries=1,
            )

        self.assertTrue(anchor["trade_blocked"])
        self.assertEqual(anchor["risk_grade"], "D")
        self.assertEqual(anchor["anchor_status"], "critical_anchor_failure")

        text = render_telegram_weather_card(
            _base_snapshot(
                gamma_anchor=anchor,
                anchor_tmax_c=None,
            ),
            mode="standard",
        )

        # Card should render even when anchor fetch fails closed.
        self.assertIn("⚡ БЫСТРЫЙ ВЫВОД", text)
        self.assertIn("Деньги: <b>WAIT</b>", text)

    def test_empty_polymarket_book_keeps_quant_memory_and_only_edge_missing(self):
        import polymeteo_unified as runtime

        mocked_quant = {
            "station": "LEMD",
            "method": "mocked_quant_memory",
            "probability_pct": 42.0,
            "total_similar_days": 12,
            "history_matches": 12,
            "regime_fallback_used": False,
        }
        with mock.patch("polymeteo_unified.fetch_live_odds", return_value={}) as odds_fetch, mock.patch(
            "polymeteo_unified.get_quant_memory_tmax_probability",
            return_value=mocked_quant,
        ):
            odds = runtime.fetch_live_odds("LEMD", force=True)
            quant = runtime._quant_memory_context(
                "LEMD",
                current_temp=18.0,
                target_strike=20.0,
                local_now=datetime(2026, 5, 3, 12, 0),
                anchor_tmax=19.0,
                wind_speed_kmh=12.0,
                cloud_cover_pct=25.0,
                regime_strictness=True,
            )

        odds_fetch.assert_called_once()
        self.assertEqual(odds, {})
        self.assertEqual(quant["probability_pct"], 42.0)
        self.assertEqual(quant["total_similar_days"], 12)

        text = render_telegram_weather_card(
            _base_snapshot(
                market_implied_prob=None,
                bot_true_prob=quant["probability_pct"],
                quant_memory_probability_pct=quant["probability_pct"],
                history_matches=quant["total_similar_days"],
                edge_pct=None,
            ),
            mode="standard",
        )

        self.assertIn("рынок не найден", text)
        self.assertIn("наша оценка 42%", text)
        self.assertIn("История: 42% (n=12)", text)
        self.assertIn("Преимущество: рынок не дал цену", text)


if __name__ == "__main__":
    unittest.main()
