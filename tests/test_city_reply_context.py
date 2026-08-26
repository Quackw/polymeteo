import unittest

from core.city_reply_context import build_city_reply_context_contract


class CityReplyContextTests(unittest.TestCase):
    def test_build_city_reply_context_contract_groups_contexts(self):
        context = build_city_reply_context_contract(
            confidence=81,
            day_state_info={"title": "устойчивый прогрев", "summary": "день читается довольно ровно"},
            trajectory_info={"risk": "low", "detail_line": "траектория держится в базовом канале"},
            consensus_info={"status": "confirmed"},
            nowcast_info={"status": "low"},
            early_warning_info={"status": "ok"},
            airport_live_info={"quality_score": 0.92},
            build_growth_focus_lines_fn=lambda **kwargs: ["сигнал роста 1", "сигнал роста 2"],
            build_decision_context_lines_fn=lambda **kwargs: ["контекст 1", "контекст 2"],
            build_today_expert_lines_fn=lambda **kwargs: ["Итог: ожидаю MAX 22.0°C."],
            growth_focus_kwargs={},
            decision_context_kwargs={},
            expert_context_kwargs={},
            detailed=True,
            safety_audit={"status": "ok"},
            format_safety_lines_fn=lambda audit, detailed=False: ["⚠️ safety line"],
            market_alignment_line="💹 рынок рядом",
            market_opportunity_info={"tier": "watch"},
            best_signal_snapshot={"decision": "WAIT"},
            decision_timeline=[{"decision": "WAIT"}],
            metar_age_min=9,
            airport_quality_score=0.92,
            airport_truth_line="airport truth",
            model_spread=0.8,
            model_count=3,
            stats_log=[{"predicted_max": 21.0, "real_max": 20.6, "error": 0.4}],
            explain_forecast_day_fn=lambda last_stat: ["день закрылся чуть ниже прогноза"],
            resolution_note="context contract note",
            source_url="https://example.com/source",
            satellite_expert_line="облачность не мешает",
            is_ltac=True,
        )

        self.assertEqual(context.growth_context.key_signal_lines, ["сигнал роста 1", "сигнал роста 2"])
        self.assertEqual(context.growth_context.fallback_context_lines, ["  контекст 1", "  контекст 2"])
        self.assertEqual(context.safety_context.safety_lines, ["⚠️ safety line"])
        self.assertEqual(context.market_context.market_alignment_line, "💹 рынок рядом")
        self.assertEqual(context.expert_context.expert_lines, ["Итог: ожидаю MAX 22.0°C."])
        self.assertEqual(context.history_context.yesterday_explanations, ["день закрылся чуть ниже прогноза"])
        self.assertTrue(context.ltac_context.is_ltac)


if __name__ == "__main__":
    unittest.main()
