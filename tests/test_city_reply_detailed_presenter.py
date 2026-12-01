import unittest

from core.city_reply_context import build_city_reply_context_contract, build_station_compact_key_signal_fragment
from analysis.city_reply_detailed_presenter import (
    build_city_reply_detailed_presentation_payload,
    build_station_detailed_expert_fragment,
    build_station_detailed_current_section,
    build_station_detailed_forecast_section,
    build_station_detailed_history_footer,
    build_station_detailed_opportunity_fragment,
)
from core.city_reply_payload import build_city_reply_payload
from core.city_reply_semantic_adapter import build_city_reply_semantic_blocks


class CityReplyDetailedPresenterTests(unittest.TestCase):
    def test_build_station_detailed_current_section_collects_human_blocks(self):
        current_block_lines, current_extra_lines = build_station_detailed_current_section(
            observed_time_utc="08:20Z",
            age_suffix=" (27м назад)",
            airport_truth_line="По данным аэропорта: обновление уже не очень свежее.",
            temperature_sources_line="  📡 METAR: <b>22.0°C</b>",
            conditions_line="  💨 юго-западный, 20 км/ч | небольшая облачность | 💦 51%",
            spread_line="  💧 Спред T–Td: <b>12.0°C</b>",
            satellite_line="облачность держится восточнее",
            detailed=True,
            pws_temp=23.0,
            current_temp=22.0,
            pws_id="TEST",
            current_precip=None,
            precip_prob=40,
            precip_sum=0.8,
            pressure_change=-2.1,
            inversion_temp=9.0,
            inversion_penalty=-1.2,
            fog_desc="🌫 Туман уже рассеивается",
            cape_risk="ВЫСОКИЙ",
            cape_desc="конвекция ещё может вмешаться",
            cloud_type="Stratus",
            cloud_desc="☁️ Плоская облачность ещё держится",
            sea_breeze_risk="ВЫСОКИЙ",
            sea_breeze_desc="морской бриз может сдерживать прогрев",
        )

        self.assertIn("🔵 <b>СЕЙЧАС</b>", "\n".join(current_block_lines))
        joined = "\n".join(current_extra_lines)
        self.assertIn("PWS TEST", joined)
        self.assertIn("Осадки сегодня", joined)
        self.assertIn("Давление резко падает", joined)
        self.assertIn("ИНВЕРСИЯ", joined)
        self.assertIn("CAPE ВЫСОКИЙ", joined)
        self.assertIn("Морской бриз ВЫСОКИЙ", joined)

    def test_build_station_detailed_forecast_section_groups_rich_forecast_context(self):
        context = build_city_reply_context_contract(
            confidence=72,
            day_state_info={},
            trajectory_info={},
            consensus_info={},
            nowcast_info={},
            early_warning_info={},
            airport_live_info={},
            build_growth_focus_lines_fn=lambda **kwargs: [],
            build_decision_context_lines_fn=lambda **kwargs: [],
            build_today_expert_lines_fn=lambda **kwargs: [],
            growth_focus_kwargs={},
            decision_context_kwargs={},
            expert_context_kwargs={},
            detailed=True,
            safety_audit={},
            format_safety_lines_fn=lambda audit, detailed=False: ["⚠️ Есть риск позднего добора"],
            market_alignment_line="💹 Рынок пока ниже нашего сценария",
            metar_age_min=8,
            airport_quality_score=0.9,
            airport_truth_line=None,
            model_spread=0.7,
            model_count=2,
        )
        forecast_block_lines, forecast_extra_lines = build_station_detailed_forecast_section(
            local_date_str="17.04.2026",
            method="MODEL_BLEND",
            hours_to_peak=2.2,
            past_peak_flag=False,
            forecast_value=23.5,
            outcome="≥23°C",
            confidence=72,
            peak_lock_reason=None,
            peak_locked=False,
            detailed=True,
            reliable_forecast=22.0,
            model_parts={"GFS": 23.0, "ECMWF": 23.7},
            rain_penalty=-0.8,
            precip_label="осадки",
            ts_label="есть",
            ts_penalty=-1.1,
            visibility_penalty=-0.7,
            taf_tx=22,
            taf_timeline_lines=["TAF держит облачность до пика"],
            safety_lines=None,
            market_alignment_line=None,
            base_upside=1.5,
            aggressive_upside=2.5,
            aggressive_ceiling=24.5,
            context=context,
        )

        self.assertIn("📊 <b>ПРОГНОЗ СЕГОДНЯ", "\n".join(forecast_block_lines))
        joined = "\n".join(forecast_extra_lines)
        self.assertIn("Потенциал до конца дня", joined)
        self.assertIn("Верхний риск-сценарий", joined)
        self.assertIn("📡 Модели:", joined)
        self.assertIn("TAF TX=22°C", joined)
        self.assertIn("Есть риск позднего добора", joined)
        self.assertIn("Рынок пока ниже нашего сценария", joined)

    def test_build_station_detailed_expert_and_opportunity_fragments(self):
        context = build_city_reply_context_contract(
            confidence=72,
            day_state_info={},
            trajectory_info={"detail_line": "траектория пока держится в базовом канале"},
            consensus_info={},
            nowcast_info={},
            early_warning_info={},
            airport_live_info={},
            build_growth_focus_lines_fn=lambda **kwargs: [],
            build_decision_context_lines_fn=lambda **kwargs: [],
            build_today_expert_lines_fn=lambda **kwargs: ["Итог: ожидаю MAX 22.0°C."],
            growth_focus_kwargs={},
            decision_context_kwargs={},
            expert_context_kwargs={},
            detailed=True,
            safety_audit={},
            format_safety_lines_fn=lambda audit, detailed=False: [],
            market_opportunity_info={"dummy": True},
            metar_age_min=8,
            airport_quality_score=0.9,
            airport_truth_line=None,
            model_spread=0.7,
            model_count=2,
            satellite_expert_line="облачность уже не усиливается",
        )
        semantic_blocks = build_city_reply_semantic_blocks(context=context)
        expert_lines = build_station_detailed_expert_fragment(
            semantic_blocks=semantic_blocks,
        )
        opportunity_lines = build_station_detailed_opportunity_fragment(
            market_context=context.market_context,
            detailed=True,
            format_market_opportunity_lines_fn=lambda info, detailed: ["Value сейчас нет", None],
        )

        self.assertEqual(expert_lines[0], "Итог: ожидаю максимум дня 22.0°C.")
        self.assertIn("🛰 облачность уже не усиливается", expert_lines)
        self.assertIn("траектория пока держится", "\n".join(expert_lines))
        self.assertEqual(opportunity_lines, ["Value сейчас нет"])

    def test_build_station_compact_key_signal_fragment_humanizes_fallback(self):
        context = build_city_reply_context_contract(
            confidence=78,
            day_state_info={},
            trajectory_info={"risk": "medium", "line": "⏱ Темп к прогнозу ещё не подтверждён"},
            consensus_info={"status": "mixed"},
            nowcast_info={"status": "medium"},
            early_warning_info={"status": "fragile", "summary": "есть ранний риск"},
            airport_live_info={
                "quality_score": 0.65,
                "lines": ["Свежесть станции: обновление уже стареет"],
            },
            build_growth_focus_lines_fn=lambda **kwargs: [],
            build_decision_context_lines_fn=lambda **kwargs: ["тестовый fallback"],
            build_today_expert_lines_fn=lambda **kwargs: [],
            growth_focus_kwargs={},
            decision_context_kwargs={},
            expert_context_kwargs={},
            detailed=True,
            safety_audit={},
            format_safety_lines_fn=lambda audit, detailed=False: [],
            metar_age_min=8,
            airport_quality_score=0.65,
            airport_truth_line=None,
            model_spread=0.7,
            model_count=2,
        )
        lines = build_station_compact_key_signal_fragment(
            growth_context=context.growth_context,
        )

        joined = "\n".join(lines)
        self.assertIn("Надёжность: средняя", joined)
        self.assertIn("Свежесть данных", joined)
        self.assertIn("следующего обновления аэропорта", joined)

    def test_build_detailed_payload_keeps_ltac_status_and_history(self):
        base_payload = build_city_reply_payload(
            headline="<b>Ankara 🇹🇷 (LTAC)</b>",
            subheadline="🕐 Местное: <b>11:49</b>",
            status_label="⚠️ <b>LTAC сейчас в режиме с ограничениями.</b>",
            current_summary="🌡 Сейчас <b>18.0°C</b>",
            forecast_summary="🎯 <b>Максимум за день ожидаю около 20.6°C</b>",
            trust_label="Надёжность: низкая",
            freshness_label="Свежесть: данные обновились частично",
            reason_lines=["Сигналы дня ещё собираются"],
            detailed_lines=["Технический сигнал"],
            metadata={"model_agreement_line": "Модели расходятся умеренно."},
        )
        context = build_city_reply_context_contract(
            confidence=55,
            day_state_info={},
            trajectory_info={"detail_line": "траектория пока держится в базовом канале"},
            consensus_info={},
            nowcast_info={},
            early_warning_info={},
            airport_live_info={},
            build_growth_focus_lines_fn=lambda **kwargs: ["Технический сигнал"],
            build_decision_context_lines_fn=lambda **kwargs: [],
            build_today_expert_lines_fn=lambda **kwargs: ["Итог: ожидаю MAX 20.6°C."],
            growth_focus_kwargs={},
            decision_context_kwargs={},
            expert_context_kwargs={},
            detailed=True,
            safety_audit={},
            format_safety_lines_fn=lambda audit, detailed=False: [],
            market_opportunity_info={"dummy": True},
            best_signal_snapshot={
                "decision": "WAIT",
                "contract_label": "21°C",
                "timestamp_utc": "08:20",
                "edge_pct": 0.04,
                "decision_reason": "рынок и модель пока слишком близко",
            },
            decision_timeline=[
                {"timestamp_utc": "07:00", "decision": "WAIT", "contract_label": "20°C"},
                {"timestamp_utc": "08:00", "decision": "WAIT", "contract_label": "21°C"},
            ],
            metar_age_min=8,
            airport_quality_score=0.9,
            airport_truth_line=None,
            model_spread=1.2,
            model_count=2,
            stats_log=[{"predicted_max": 21.0, "real_max": 20.4, "error": 0.6}],
            explain_forecast_day_fn=lambda last_stat: ["день ушёл чуть ниже ожиданий"],
            resolution_note="LTAC uses canonical published surface.",
            source_url="https://example.com/ltac",
            satellite_expert_line="облачность уже не усиливается",
            is_ltac=True,
        )

        payload = build_city_reply_detailed_presentation_payload(
            base_payload=base_payload,
            context=context,
            current_block_lines=["\n━━━━━━━━━━━━━━━━━━━━━━━━", "🔵 <b>СЕЙЧАС</b>"],
            forecast_block_lines=["\n━━━━━━━━━━━━━━━━━━━━━━━━", "📊 <b>ПРОГНОЗ СЕГОДНЯ</b>"],
            format_market_opportunity_lines_fn=lambda info, detailed: ["Value сейчас нет"],
        )

        self.assertEqual(payload.base_payload.status_label, "⚠️ <b>LTAC сейчас в режиме с ограничениями.</b>")
        self.assertIn("Надёжность: низкая", payload.trust_lines)
        self.assertIn("Модели расходятся умеренно.", payload.trust_lines)
        self.assertIn("Лучший сигнал дня", "\n".join(payload.decision_meta_lines))
        self.assertIn("📊 Вчера:", "\n".join(payload.yesterday_lines))
        self.assertIn("canonical published surface", "\n".join(payload.footer_lines))


if __name__ == "__main__":
    unittest.main()
