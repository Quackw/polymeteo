import unittest

from core.city_reply_context import build_city_reply_context_contract
from core.city_reply_semantic_adapter import build_city_reply_semantic_blocks


class CityReplySemanticAdapterTests(unittest.TestCase):
    def test_semantic_blocks_humanize_legacy_signal_outputs(self):
        context = build_city_reply_context_contract(
            confidence=74,
            day_state_info={},
            trajectory_info={"detail_line": "trajectory detail"},
            consensus_info={},
            nowcast_info={},
            early_warning_info={},
            airport_live_info={"quality_score": 0.72},
            build_growth_focus_lines_fn=lambda **kwargs: [
                "🟡 День замедляется: дальше всё решит следующий airport update.",
                "☀️ Локальный model-сценарий пока держится.",
            ],
            build_decision_context_lines_fn=lambda **kwargs: ["fallback airport update"],
            build_today_expert_lines_fn=lambda **kwargs: ["Итог: ожидаю MAX 22.0°C."],
            growth_focus_kwargs={},
            decision_context_kwargs={},
            expert_context_kwargs={},
            detailed=True,
            safety_audit={},
            format_safety_lines_fn=lambda audit, detailed=False: ["⚠️ publish path ждёт подтверждения"],
            market_alignment_line="💹 Рынок vs мы: рынок пока ниже",
            metar_age_min=8,
            airport_quality_score=0.72,
            airport_truth_line=None,
            model_spread=1.1,
            model_count=2,
            satellite_expert_line="airport truth stable",
        )

        blocks = build_city_reply_semantic_blocks(context=context)

        self.assertIn("обновление аэропорта", " ".join(blocks.normal_reason_lines))
        self.assertIn("максимум дня", " ".join(blocks.detailed_expert_lines))
        self.assertIn("публикация", " ".join(blocks.detailed_safety_lines))
        self.assertIn("Рынок и наш сценарий", blocks.market_alignment_line)


if __name__ == "__main__":
    unittest.main()
