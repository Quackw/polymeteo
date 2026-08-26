import unittest

from core.city_reply_context import build_city_reply_context_contract
from core.city_reply_presenter import build_city_reply_presentation_payload


class CityReplyPresenterTests(unittest.TestCase):
    def _context(self, **overrides):
        params = {
            "confidence": 55,
            "day_state_info": {
                "title": "день замедляется",
                "summary": "без нового импульса сильный добор сверху уже не выглядит надёжным",
            },
            "trajectory_info": {},
            "consensus_info": {},
            "nowcast_info": {},
            "early_warning_info": {},
            "airport_live_info": {"quality_score": 0.7},
            "build_growth_focus_lines_fn": lambda **kwargs: [
                "🟡 День замедляется: без нового импульса добрать +1.5°C за ~2.2ч будет непросто.",
                "☀️ Фон нейтральный: дальше всё решат солнце, ветер и следующий airport update.",
            ],
            "build_decision_context_lines_fn": lambda **kwargs: ["контекст 1", "контекст 2"],
            "build_today_expert_lines_fn": lambda **kwargs: ["Итог: ожидаю MAX 23.5°C."],
            "growth_focus_kwargs": {},
            "decision_context_kwargs": {},
            "expert_context_kwargs": {},
            "detailed": False,
            "safety_audit": {
                "status": "danger",
                "issues": [{"message": "разные части бота дают разные MAX (22.0 vs 27.6)"}],
            },
            "format_safety_lines_fn": lambda audit, detailed=False: ["⚠️ риск ещё не снят"],
            "runtime_status": "fresh",
            "runtime_publish_status": "updated",
            "runtime_last_error_stage": None,
            "runtime_last_error": None,
            "market_alignment_line": None,
            "market_opportunity_info": None,
            "best_signal_snapshot": None,
            "decision_timeline": None,
            "metar_age_min": 27,
            "airport_quality_score": 0.7,
            "airport_truth_line": "Airport source: AviationWeather / METAR — airport update стареет, 27 мин без новой сводки.",
            "model_spread": 0.8,
            "model_count": 3,
            "stats_log": None,
            "explain_forecast_day_fn": None,
            "resolution_note": None,
            "source_url": None,
            "satellite_expert_line": None,
            "is_ltac": False,
        }
        params.update(overrides)
        return build_city_reply_context_contract(**params)

    def test_build_city_reply_presentation_payload_normal_mode(self):
        payload = build_city_reply_presentation_payload(
            mode="normal",
            icao="LFPG",
            city_name="Paris 🇫🇷",
            user_time="21:00",
            local_time="11:49",
            offset_str="UTC+2",
            close_str="⏰ До закрытия: 3ч 58мин",
            sunlight_line=None,
            current_temp=22.0,
            current_outcome="22°C",
            day_max_observed=22.0,
            conditions_line="💨 юго-западный, 20 км/ч | небольшая облачность | 💦 51%",
            forecast_value=23.5,
            forecast_outcome="≥23°C",
            confidence=55,
            context=self._context(),
            spread=12.0,
            past_peak_flag=False,
            peak_locked=False,
            base_upside=1.5,
        )

        self.assertEqual(payload.metadata["mode"], "normal")
        self.assertIsNone(payload.status_label)
        self.assertIn("Надёжность: низкая", payload.trust_label)
        self.assertIn("Свежесть: данные всё ещё пригодны", payload.freshness_label)
        self.assertIn("следующее обновление аэропорта", " ".join(payload.reason_lines))
        self.assertIn("сигналы внутри системы пока расходятся", payload.risk_line)
        self.assertIn("База дня", payload.verdict_line)
        self.assertIn("Уверенность ниже", payload.verdict_line)
        self.assertGreaterEqual(len(payload.now_lines), 2)
        self.assertGreaterEqual(len(payload.tmax_lines), 1)
        self.assertGreaterEqual(len(payload.timing_lines), 1)
        self.assertEqual(len(payload.why_lines), 1)
        self.assertGreaterEqual(len(payload.risk_lines), 2)
        self.assertEqual(payload.card_kind, "today")
        self.assertEqual(payload.temperature_phase, "before_peak")
        self.assertEqual(payload.forecast_max, 23.5)
        self.assertEqual(payload.display_tmax, 23.5)

    def test_build_city_reply_presentation_payload_late_day_uses_closeout_language(self):
        payload = build_city_reply_presentation_payload(
            mode="normal",
            icao="EGLC",
            city_name="London 🇬🇧",
            user_time="22:46",
            local_time="20:46",
            offset_str="UTC+1",
            close_str="⏰ До закрытия: 3ч 13мин",
            sunlight_line="🌅 рассвет 05:55 | 🌇 закат 20:02 | ☀️ пик солнца 12:58",
            current_temp=12.0,
            current_outcome="12°C",
            day_max_observed=16.0,
            conditions_line="💨 северо-восточный, 11 км/ч | ясно ☀️ | 💦 42%",
            forecast_value=16.0,
            forecast_outcome="16°C",
            confidence=72,
            context=self._context(
                confidence=72,
                day_state_info={
                    "state": "PEAK_LOCKED",
                    "title": "день почти закрыт",
                    "summary": "пик уже был или основной максимум почти выбран",
                },
                build_growth_focus_lines_fn=lambda **kwargs: [
                    "📉 День почти закрыт: пик уже был или максимум почти выбран.",
                    "🌥 После пика дальше всё решат ветер, инерция прогрева и следующий airport update.",
                    "📡 Модели в целом согласны между собой: разброс всего 1.1°C.",
                ],
                safety_audit={"status": "ok", "issues": []},
                metar_age_min=25,
                airport_truth_line="Airport source: AviationWeather / METAR — airport update ещё рабочий, 25 мин назад.",
                model_spread=1.1,
                model_count=3,
            ),
            spread=12.0,
            past_peak_flag=True,
            peak_locked=True,
            hours_to_peak=0.0,
            peak_time_label=None,
            base_upside=0.1,
            cloud_cover=5.0,
        )

        self.assertIn("день уже закрывается", payload.reason_lines[0].lower())
        self.assertIn("день, скорее всего, закроется текущим максимумом", " ".join(payload.reason_lines).lower())
        self.assertNotIn("до пика ещё нужен контроль", payload.trust_label)
        self.assertIn("основной максимум, похоже, уже выбран", payload.trust_label)
        self.assertIn("данные ещё рабочие, обновление аэропорта было 25 мин назад", payload.freshness_label)
        self.assertNotIn("солнце", " ".join(payload.reason_lines).lower())
        self.assertIn("день уже закрывается", payload.conclusion_line.lower())
        self.assertIn("текущий максимум 16.0", payload.conclusion_line.lower())
        self.assertIn("день уже закрывается", payload.verdict_line.lower())
        self.assertIn("закроется текущим максимумом", " ".join(payload.tmax_lines).lower())
        self.assertIn("в ближайшие 1–2 часа", " ".join(payload.timing_lines).lower())
        self.assertIn("пересмотрим вверх только", " ".join(payload.risk_lines).lower())
        self.assertEqual(payload.temperature_phase, "past_peak")
        self.assertEqual(payload.display_tmax, 16.0)
        self.assertIsNone(payload.hours_to_peak)
        self.assertIn("closeout_mode", payload.conflict_flags)

    def test_build_city_reply_presentation_payload_pre_sunrise_uses_early_day_language(self):
        payload = build_city_reply_presentation_payload(
            mode="normal",
            icao="ZSPD",
            city_name="Shanghai 🇨🇳",
            user_time="23:10",
            local_time="04:10",
            offset_str="UTC+8",
            close_str="⏰ До закрытия: 19ч 49мин",
            sunlight_line="🌅 рассвет 05:19 | 🌇 закат 18:23 | ☀️ пик солнца 11:51",
            current_temp=16.0,
            current_outcome="16°C",
            day_max_observed=16.0,
            conditions_line="💨 переменный, 4 км/ч | значительная облачность | 💦 94%",
            forecast_value=19.0,
            forecast_outcome="19°C",
            confidence=72,
            context=self._context(
                confidence=72,
                day_state_info={
                    "state": "PRE_SUNRISE",
                    "title": "день ещё не начался",
                    "summary": "до активного прогрева ещё далеко, и основной дневной ход начнётся после рассвета",
                },
                build_growth_focus_lines_fn=lambda **kwargs: [
                    "🌅 До активного прогрева ещё далеко: после рассвета дню ещё предстоит добрать около +3.0°C за ~9.0ч.",
                    "🌙 До рассвета главный сигнал дадут первые дневные обновления аэропорта и старт прогрева.",
                ],
                safety_audit={"status": "ok", "issues": []},
                metar_age_min=10,
                airport_truth_line="Airport source: AviationWeather / METAR — свежее airport update, 10 мин назад.",
                model_spread=1.4,
                model_count=3,
            ),
            spread=4.0,
            past_peak_flag=False,
            peak_locked=False,
            hours_to_peak=9.0,
            peak_time_label="13:10",
            base_upside=3.0,
            cloud_cover=85.0,
        )

        self.assertIn("активный дневной прогрев ещё не начался", payload.reason_lines[0].lower())
        self.assertNotIn("день замедляется", " ".join(payload.reason_lines).lower())
        self.assertNotIn("до пика ещё нужен контроль", payload.trust_label)
        self.assertIn("день ещё формируется", payload.trust_label)
        self.assertNotIn("влажный", " ".join(payload.reason_lines).lower())
        self.assertIn("ранний ориентир", payload.conclusion_line.lower())
        self.assertIn("день только формируется", payload.verdict_line.lower())
        self.assertIn("после рассвета", " ".join(payload.risk_lines).lower())
        self.assertIn("после рассвета", " ".join(payload.timing_lines).lower())
        self.assertIn("пик около", " ".join(payload.tmax_lines).lower())
        self.assertEqual(payload.time_of_day_phase, "dawn")
        self.assertEqual(payload.temperature_phase, "morning_build")

    def test_build_city_reply_presentation_payload_near_peak_uses_near_peak_language(self):
        payload = build_city_reply_presentation_payload(
            mode="normal",
            icao="LEMD",
            city_name="Madrid 🇪🇸",
            user_time="15:00",
            local_time="15:00",
            offset_str="UTC+2",
            close_str="⏰ До закрытия: 9ч 00мин",
            sunlight_line=None,
            current_temp=27.0,
            current_outcome="27°C",
            day_max_observed=27.2,
            conditions_line="💨 слабый ветер | ясно | 💦 35%",
            forecast_value=27.8,
            forecast_outcome="28°C",
            confidence=79,
            context=self._context(
                confidence=79,
                day_state_info={
                    "state": "ACCELERATING",
                    "title": "день ещё разгоняется",
                    "summary": "темп роста пока позволяет добирать верхние бакеты",
                },
                safety_audit={"status": "ok", "issues": []},
                model_spread=0.6,
                model_count=3,
            ),
            spread=10.0,
            past_peak_flag=False,
            peak_locked=False,
            hours_to_peak=0.6,
            peak_time_label="15:36",
            base_upside=0.8,
            cloud_cover=5.0,
        )

        joined_tmax = " ".join(payload.tmax_lines).lower()
        joined_timing = " ".join(payload.timing_lines).lower()
        self.assertIn("пик уже рядом", payload.verdict_line.lower())
        self.assertIn("пик уже рядом", joined_tmax)
        self.assertIn("следующий час решит", joined_timing)
        self.assertIn("запас на рост", joined_tmax)

    def test_build_city_reply_presentation_payload_prefers_explicit_contract_fields(self):
        payload = build_city_reply_presentation_payload(
            mode="normal",
            icao="ZSPD",
            city_name="Shanghai 🇨🇳",
            user_time="23:00",
            local_time="23:00",
            offset_str="UTC+8",
            close_str="⏰ До закрытия: 1ч 00мин",
            sunlight_line=None,
            current_temp=18.0,
            current_outcome="18°C",
            day_max_observed=20.8,
            conditions_line="💨 слабый ветер | облачно | 💦 71%",
            forecast_value=22.0,
            forecast_outcome="22°C",
            confidence=74,
            context=self._context(
                confidence=74,
                day_state_info={
                    "state": "PEAK_LOCKED",
                    "title": "день почти закрыт",
                    "summary": "пик уже был или основной максимум почти выбран",
                },
                safety_audit={"status": "ok", "issues": []},
                metar_age_min=42,
                model_spread=2.7,
                model_count=3,
            ),
            spread=3.5,
            past_peak_flag=True,
            peak_locked=True,
            hours_to_peak=None,
            display_tmax=20.8,
            temperature_phase="past_peak",
            time_of_day_phase="evening",
            confidence_reason="Надёжность ниже: наблюдения уже старые, 42 мин без новой сводки.",
            conflict_flags=["closeout_mode", "stale_metar", "forecast_above_daymax_after_peak"],
            primary_driver="пик уже подтверждён фактом",
            secondary_driver="текущий daymax 20.8°C держит базу дня",
            main_limiter="наблюдения уже стареют",
            forecast_conflict_reason="После пика forecast всё ещё выше daymax на +1.2°C, поэтому этот upside считаем шумом.",
        )

        self.assertEqual(payload.display_tmax, 20.8)
        self.assertTrue(payload.past_peak)
        self.assertTrue(payload.peak_locked)
        self.assertTrue(payload.closeout_mode)
        self.assertIn("пик уже подтверждён фактом", payload.why_lines[0].lower())
        self.assertIn("наблюдения уже стареют", payload.why_lines[0].lower())
        self.assertIn("после пика forecast всё ещё выше daymax", " ".join(payload.risk_lines).lower())
        self.assertIn("наблюдения уже старые", payload.verdict_line.lower())
        self.assertIn("forecast_above_daymax_after_peak", payload.conflict_flags)

    def test_build_city_reply_presentation_payload_detailed_mode_keeps_detailed_lines(self):
        payload = build_city_reply_presentation_payload(
            mode="detailed",
            icao="RJTT",
            city_name="Tokyo 🇯🇵",
            user_time="21:00",
            local_time="11:49",
            offset_str="UTC+9",
            close_str="⏰ До закрытия: 1ч 58мин",
            sunlight_line="день длинный",
            current_temp=19.0,
            current_outcome="19°C",
            day_max_observed=None,
            conditions_line="💨 слабый ветер | ясно",
            forecast_value=22.0,
            forecast_outcome="22°C",
            confidence=82,
            context=self._context(
                confidence=82,
                day_state_info={"title": "устойчивый прогрев", "summary": "день читается довольно ровно"},
                build_growth_focus_lines_fn=lambda **kwargs: ["Техническая строка 1", "Техническая строка 2"],
                safety_audit={"status": "ok", "issues": []},
                runtime_status="fresh",
                runtime_publish_status="updated",
                metar_age_min=8,
                airport_quality_score=0.9,
                airport_truth_line=None,
                model_spread=0.9,
                detailed=True,
            ),
            spread=8.0,
            past_peak_flag=False,
            peak_locked=False,
            hours_to_peak=2.0,
            peak_time_label="13:49",
            base_upside=3.0,
            cloud_cover=10.0,
        )

        self.assertEqual(payload.metadata["mode"], "detailed")
        self.assertEqual(payload.detailed_lines, ["Техническая строка 1", "Техническая строка 2"])
        self.assertIn("Модели в целом согласны", payload.metadata["model_agreement_line"])
        self.assertIn("База дня", payload.verdict_line)
        self.assertIn("13:49", " ".join(payload.tmax_lines))

    def test_build_city_reply_presentation_payload_ltac_degraded_path(self):
        payload = build_city_reply_presentation_payload(
            mode="normal",
            icao="LTAC",
            city_name="Ankara 🇹🇷",
            user_time="21:00",
            local_time="11:49",
            offset_str="UTC+3",
            close_str="⏰ До закрытия: 2ч 58мин",
            sunlight_line=None,
            current_temp=22.0,
            current_outcome="22°C",
            day_max_observed=22.0,
            conditions_line="💨 юго-западный, 20 км/ч | небольшая облачность | 💦 51%",
            forecast_value=23.5,
            forecast_outcome="24°C",
            confidence=55,
            context=self._context(
                runtime_status="partial",
                runtime_publish_status="blocked",
                runtime_last_error_stage="publish",
                runtime_last_error="trade_snapshot_not_ready",
                safety_audit={"status": "danger", "issues": []},
                build_growth_focus_lines_fn=lambda **kwargs: [
                    "🟡 День замедляется: без нового импульса добрать +1.5°C за ~2.2ч будет непросто."
                ],
                is_ltac=True,
            ),
            spread=12.0,
            past_peak_flag=False,
            peak_locked=False,
            hours_to_peak=2.2,
            peak_time_label="14:00",
            base_upside=1.5,
            cloud_cover=15.0,
        )

        self.assertIn("LTAC сейчас в режиме с ограничениями", payload.status_label)
        self.assertIn("Надёжность: низкая", payload.trust_label)
        self.assertIn("данные обновились частично", payload.freshness_label)
        self.assertNotIn("trade_snapshot_not_ready", payload.risk_line)
        self.assertIn("финальный ответ собрался не полностью", payload.risk_line)
        self.assertIn("Уверенность ниже", payload.verdict_line)
        self.assertTrue(payload.risk_lines)

    def test_build_city_reply_presentation_payload_surfaces_source_quality_risk(self):
        payload = build_city_reply_presentation_payload(
            mode="normal",
            icao="EGLC",
            city_name="London 🇬🇧",
            user_time="15:00",
            local_time="13:00",
            offset_str="UTC+1",
            close_str="⏰ До закрытия: 9ч 0мин",
            sunlight_line=None,
            current_temp=18.0,
            current_outcome="18°C",
            day_max_observed=18.0,
            conditions_line="💨 западный, 14 км/ч | переменная облачность | 💦 61%",
            forecast_value=20.0,
            forecast_outcome="20°C",
            confidence=64,
            context=self._context(
                confidence=64,
                safety_audit={"status": "ok", "issues": []},
                metar_age_min=12,
                airport_truth_line="Airport source: AviationWeather / METAR — данные свежие, 12 мин назад.",
                model_spread=0.9,
                model_count=3,
            ),
            spread=6.0,
            past_peak_flag=False,
            peak_locked=False,
            hours_to_peak=2.0,
            peak_time_label="15:00",
            source_qc_info={
                "source_conflict_flags": ["wu_metar_divergence"],
                "wu_metar_delta": 1.6,
                "quality_summary": "WU и airport METAR сейчас спорят",
            },
            source_reliability_info={"reliability_bucket": "medium"},
        )

        self.assertTrue(any("WU расходится" in line for line in payload.risk_lines))


if __name__ == "__main__":
    unittest.main()
