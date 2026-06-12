from __future__ import annotations

from typing import Any, Dict

from core.telegram_card_primitives import _as_text
from core.telegram_card_standard_hints import airport_sensor_line


def render_standard_card_from_card(card: Dict[str, Any], *, mode: str) -> str:
    city = _as_text(card["city"])
    synopsis = _as_text(card["synopsis"])
    narrative = card.get("narrative") or {}
    conclusion = _as_text(card["conclusion"])
    reasoning = _as_text(str(card.get("reasoning") or "Сценарий дня пока читается неполно."))
    range_hint = _as_text(str(card.get("range_hint") or "Диапазон: данных пока мало, сценарий нейтральный."))
    model_signal = _as_text(str(card.get("model_signal") or "Модели: данных недостаточно."))
    historical_hint = _as_text(str(card.get("historical_hint") or "🟦 данных недостаточно."))
    range_hint_visible = bool(card.get("range_hint_visible"))
    model_signal_visible = bool(card.get("model_signal_visible"))
    historical_hint_visible = bool(card.get("historical_hint_visible"))

    if mode == "short":
        return "\n".join(
            [
                f"<b>{city}</b>",
                synopsis,
                f"<b>Вывод:</b> {conclusion}",
            ]
        )

    lines = [f"<b>{city}</b>"]
    for header_line in card.get("header_lines") or []:
        lines.append(_as_text(header_line))
    if card.get("scene_marker"):
        lines.append(f"🎬 <b>СЦЕНА СЕГОДНЯ:</b> {_as_text(card['scene_marker'])}")
    lines.extend(["", synopsis])
    if card.get("user_takeaway"):
        lines.append(f"<b>Главное:</b> {_as_text(card['user_takeaway'])}")
    if card.get("temperature_plain"):
        lines.append(_as_text(card["temperature_plain"]))
    if card.get("growth_condition"):
        lines.append(f"<b>Что должно измениться:</b> {_as_text(card['growth_condition'])}")
    lines.append("")
    lines.append(f"<b>Сцена:</b> {_as_text(narrative.get('scene') or 'Сценарий дня пока читается неполно.')}")
    lines.append(f"<b>Движение:</b> {_as_text(narrative.get('motion') or 'Движение дня пока не подтверждено.')}")
    lines.append("<b>Силы дня:</b>")
    lines.append(_as_text(narrative.get("driver") or "Главный двигатель пока не выражен."))
    lines.append(_as_text(narrative.get("tension") or "Главное напряжение пока не подтверждено."))
    lines.append(f"<b>Траектория:</b> {_as_text(narrative.get('trajectory') or 'Нужен следующий апдейт.')}")
    lines.append(f"<b>Смысл для max:</b> {_as_text(narrative.get('meaning') or 'Максимум читаем через текущий truth state.')}")
    lines.append("")

    lines.append("<b>Основа</b>")
    for field in card["fields"]:
        lines.append(
            f"<b>{_as_text(field['label'])}:</b> {_as_text(field['value'])} — {_as_text(field['meaning'])}"
        )

    lines.append("")
    lines.append(f"<b>Почему:</b> {reasoning}")
    if range_hint_visible:
        lines.append("")
        lines.append(f"<b>Диапазон:</b> {range_hint.replace('Диапазон: ', '', 1)}")
    if model_signal_visible:
        lines.append("")
        lines.append(f"<b>Модели:</b> {model_signal.replace('Модели: ', '', 1)}")
    if historical_hint_visible:
        lines.append("")
        lines.append(f"<b>Исторический хвост:</b> {historical_hint}")
    lines.append("")
    lines.append("<b>Вывод</b>")
    lines.append(conclusion)
    lines.append("")
    lines.append(f"<b>Аэропорт:</b> {_as_text(airport_sensor_line(card['airport_sensor']))}.")
    return "\n".join(lines)
