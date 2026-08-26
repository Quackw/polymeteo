# ARCH_TAG: parked
# ARCH_ROLE: semantic helper layer for the older city_reply stack; not the canonical renderer.

from dataclasses import dataclass, field
from typing import List, Optional

from core.city_reply_context import (
    CityReplyContextContract,
    build_station_compact_key_signal_fragment,
)
from core.text_formatters import format_human_reason_lines


@dataclass
class CityReplySemanticBlocks:
    normal_reason_lines: List[str] = field(default_factory=list)
    detailed_key_signal_lines: List[str] = field(default_factory=list)
    detailed_safety_lines: List[str] = field(default_factory=list)
    detailed_expert_lines: List[str] = field(default_factory=list)
    market_alignment_line: Optional[str] = None


def _squash_spaces(text: str) -> str:
    return " ".join(str(text).strip().split())


def _normalize_reason_line(text: str) -> str:
    line = _squash_spaces(text)
    replacements = {
        "airport update": "обновление аэропорта",
        "Airport update": "Обновление аэропорта",
        "MAX": "максимум дня",
        "runtime": "рабочий ответ",
        "publish": "публикация",
        "METAR": "аэропортовые наблюдения",
        "model": "модельный",
    }
    for source, target in replacements.items():
        line = line.replace(source, target)
    return line


def _normalize_detailed_line(text: str) -> str:
    line = _normalize_reason_line(text)
    detail_replacements = {
        "Итог: ожидаю максимум дня": "Итог: ожидаю максимум дня",
        "Итог: ожидаю MAX": "Итог: ожидаю максимум дня",
        "airport truth": "аэропортовая проверка",
    }
    for source, target in detail_replacements.items():
        line = line.replace(source, target)
    return line


def _normalize_market_line(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    line = _squash_spaces(text)
    line = line.replace("Рынок vs мы", "Рынок и наш сценарий")
    return line


def _dedupe(lines: List[str]) -> List[str]:
    cleaned: List[str] = []
    seen = set()
    for raw in lines:
        line = _squash_spaces(raw)
        if not line:
            continue
        key = line.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(line)
    return cleaned


def build_city_reply_semantic_blocks(
    *,
    context: CityReplyContextContract,
) -> CityReplySemanticBlocks:
    raw_key_signals = list(context.growth_context.key_signal_lines or [])
    if not raw_key_signals:
        raw_key_signals = build_station_compact_key_signal_fragment(
            growth_context=context.growth_context,
        )

    detailed_key_signal_lines = _dedupe(
        [_normalize_detailed_line(line) for line in raw_key_signals]
    )

    normal_reason_seed = detailed_key_signal_lines or list(context.growth_context.fallback_context_lines or [])
    normal_reason_lines = format_human_reason_lines(
        [_normalize_reason_line(line) for line in normal_reason_seed],
        max_items=4,
    )

    safety_lines = _dedupe(
        [_normalize_detailed_line(line) for line in (context.safety_context.safety_lines or [])]
    )

    expert_lines = _dedupe(
        [
            *[_normalize_detailed_line(line) for line in (context.expert_context.expert_lines or [])],
            *(
                [f"🛰 {_normalize_detailed_line(context.expert_context.satellite_expert_line)}"]
                if context.expert_context.satellite_expert_line
                else []
            ),
            *(
                [_normalize_detailed_line(context.expert_context.trajectory_detail_line)]
                if context.expert_context.trajectory_detail_line
                else []
            ),
        ]
    )

    return CityReplySemanticBlocks(
        normal_reason_lines=normal_reason_lines,
        detailed_key_signal_lines=detailed_key_signal_lines,
        detailed_safety_lines=safety_lines,
        detailed_expert_lines=expert_lines,
        market_alignment_line=_normalize_market_line(context.market_context.market_alignment_line),
    )
