# ARCH_TAG: parked
# ARCH_ROLE: legacy presentation layer that now mostly feeds helpers/context into weather_snapshot rendering.

import re
from typing import Any, Dict, Iterable, Optional

from city_reply_context import CityReplyContextContract
from city_reply_payload import (
    build_city_reply_payload,
)
from city_reply_semantic_adapter import CityReplySemanticBlocks, build_city_reply_semantic_blocks
from text_formatters import (
    format_human_airport_truth_line,
    format_human_freshness_line,
    format_human_model_agreement_line,
    format_human_reason_lines,
    format_human_runtime_risk_line,
    format_human_safety_risk_line,
    format_human_status_label,
    format_human_trust_line,
)

_LATE_DAY_DUPLICATE_HINTS = (
    "день почти закрыт",
    "рост почти закончился",
    "пик, похоже, уже сформирован",
    "пик уже был",
    "максимум почти выбран",
    "сильный добор сверху",
    "потенциал почти выбран",
    "до пика",
)

_EARLY_DAY_DUPLICATE_HINTS = (
    "день ещё не начался",
    "день только формируется",
    "до активного прогрева",
    "основной дневной ход",
    "после рассвета",
    "ранний этап дня",
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _is_late_day_mode(*, context: CityReplyContextContract, past_peak_flag: bool, peak_locked: bool) -> bool:
    day_state = str((context.growth_context.day_state_info or {}).get("state") or "")
    return bool(past_peak_flag or peak_locked or day_state == "PEAK_LOCKED")


def _is_early_day_mode(*, context: CityReplyContextContract) -> bool:
    day_state = str((context.growth_context.day_state_info or {}).get("state") or "")
    return day_state in {"PRE_SUNRISE", "BUILDING"}


def _time_of_day_phase(context: CityReplyContextContract) -> str:
    phase = str((context.growth_context.time_of_day_info or {}).get("phase") or "")
    if phase:
        return phase
    day_state = str((context.growth_context.day_state_info or {}).get("state") or "")
    if day_state == "PRE_SUNRISE":
        return "dawn"
    if day_state == "BUILDING":
        return "morning"
    if day_state == "PEAK_LOCKED":
        return "evening"
    return "unknown"


def _build_temperature_phase(
    *,
    context: CityReplyContextContract,
    current_temp: float,
    forecast_value: float,
    day_max_observed: Optional[float],
    hours_to_peak: Optional[float],
    past_peak_flag: bool,
    peak_locked: bool,
) -> Dict[str, Any]:
    day_state_info = context.growth_context.day_state_info or {}
    contract_phase = str(day_state_info.get("temperature_phase") or "")
    if contract_phase:
        sanitized_hours = None if contract_phase in {"past_peak", "closing_day"} else hours_to_peak
        display_value = day_max_observed if contract_phase in {"past_peak", "closing_day"} and day_max_observed is not None else forecast_value
        observed_ref = day_max_observed if day_max_observed is not None else current_temp
        return {
            "state": contract_phase,
            "display_tmax": display_value,
            "hours_to_peak": None if sanitized_hours is None else max(0.0, float(sanitized_hours)),
            "remaining_gain": max(0.0, float(forecast_value) - float(observed_ref)),
            "nearly_chosen": abs(float(display_value) - float(observed_ref)) <= 0.3,
        }

    phase = _time_of_day_phase(context)
    raw_hours = None
    if hours_to_peak is not None:
        try:
            raw_hours = max(0.0, float(hours_to_peak))
        except Exception:
            raw_hours = None

    observed_ref = day_max_observed if day_max_observed is not None else current_temp
    remaining_gain = max(0.0, float(forecast_value) - float(observed_ref))
    nearly_chosen = remaining_gain <= 0.3

    if past_peak_flag:
        return {
            "state": "past_peak",
            "display_tmax": day_max_observed if day_max_observed is not None else forecast_value,
            "hours_to_peak": None,
            "remaining_gain": 0.0,
        }

    if peak_locked or str((context.growth_context.day_state_info or {}).get("state") or "") == "PEAK_LOCKED":
        return {
            "state": "closing_day",
            "display_tmax": day_max_observed if day_max_observed is not None else forecast_value,
            "hours_to_peak": None,
            "remaining_gain": remaining_gain,
        }

    if raw_hours is not None and raw_hours <= 1.0:
        return {
            "state": "near_peak",
            "display_tmax": forecast_value,
            "hours_to_peak": raw_hours,
            "remaining_gain": remaining_gain,
            "nearly_chosen": nearly_chosen,
        }

    if phase in {"late_night", "night", "dawn", "morning"}:
        return {
            "state": "morning_build",
            "display_tmax": forecast_value,
            "hours_to_peak": raw_hours,
            "remaining_gain": remaining_gain,
        }

    if phase in {"midday", "afternoon"}:
        return {
            "state": "afternoon_build",
            "display_tmax": forecast_value,
            "hours_to_peak": raw_hours,
            "remaining_gain": remaining_gain,
        }

    return {
        "state": "before_peak",
        "display_tmax": forecast_value,
        "hours_to_peak": raw_hours,
        "remaining_gain": remaining_gain,
    }


def _looks_like_late_day_duplicate(line: str) -> bool:
    normalized = str(line or "").strip().lower()
    return any(fragment in normalized for fragment in _LATE_DAY_DUPLICATE_HINTS)


def _looks_like_early_day_duplicate(line: str) -> bool:
    normalized = str(line or "").strip().lower()
    return any(fragment in normalized for fragment in _EARLY_DAY_DUPLICATE_HINTS)


def _late_day_close_line(*, forecast_value: float, day_max_observed: Optional[float]) -> str:
    if day_max_observed is not None and abs(float(day_max_observed) - float(forecast_value)) <= 0.3:
        return f"📉 Базовый сценарий: день, скорее всего, закроется текущим максимумом <b>{day_max_observed:.1f}°C</b>."
    return f"📉 Базовый сценарий: день, скорее всего, закроется около <b>{forecast_value:.1f}°C</b> без заметного добора сверху."


def _strip_html(text: Optional[str]) -> str:
    return _HTML_TAG_RE.sub("", str(text or "")).strip()


def _clean_fragment(text: Optional[str]) -> Optional[str]:
    cleaned = _strip_html(text).strip()
    if not cleaned:
        return None
    return cleaned.rstrip(".")


def _extract_market_bias(alignment_line: Optional[str]) -> str:
    plain = _strip_html(alignment_line).lower()
    if "мы выше на" in plain:
        return "bullish"
    if "рынок выше нас" in plain:
        return "bearish"
    return "neutral"


def _build_live_driver_line(
    *,
    conditions_line: str,
    spread: Optional[float],
    context: CityReplyContextContract,
    early_day_mode: bool,
    late_day_mode: bool,
) -> str:
    conditions_plain = _strip_html(conditions_line).lower()
    early_warning = context.growth_context.early_warning_info or {}
    support = None
    stop = None

    if late_day_mode:
        support = "день уже закрывается, поэтому основной максимум близок к финальному"
        stop = "главный стоп-фактор — новый максимум выше текущего"
    elif early_day_mode:
        support = "основной дневной прогрев ещё впереди"
        stop = "до первых дневных апдейтов рынок легко переоценить"
    elif early_warning.get("status") == "strengthening":
        support = _clean_fragment(early_warning.get("summary"))
    elif spread is not None and spread >= 12:
        support = "сухой воздух оставляет место для добора"
    elif "ясно" in conditions_plain or "небольшая облачность" in conditions_plain:
        support = "облака пока не мешают прогреву"

    if not late_day_mode:
        if "значительная облачность" in conditions_plain or "сплошная облачность" in conditions_plain:
            stop = "главный стоп-фактор — облачность"
        elif "дожд" in conditions_plain or "лив" in conditions_plain or "гроза" in conditions_plain:
            stop = "главный стоп-фактор — осадки"
        elif "туман" in conditions_plain:
            stop = "главный стоп-фактор — туман"
        elif spread is not None and spread <= 4:
            stop = "главный стоп-фактор — влажный воздух"
        elif early_warning.get("status") in {"break_risk", "upstream_risk", "fragile", "stalling"}:
            stop = _clean_fragment(early_warning.get("summary"))

    if support and stop:
        return f"{support}; {stop}."
    if stop:
        return f"{stop}."
    if support:
        return f"{support}."
    return "Следим за следующим обновлением аэропорта: именно оно сейчас сильнее всего двинет сценарий."


def _build_models_taf_line(
    *,
    model_agreement_line: Optional[str],
    forecast_value: float,
    taf_tx: Optional[float],
) -> Optional[str]:
    parts = []
    model_fragment = _clean_fragment(model_agreement_line)
    if model_fragment:
        parts.append(model_fragment)
    if taf_tx is not None:
        diff = float(forecast_value) - float(taf_tx)
        if abs(diff) <= 0.7:
            parts.append(f"TAF рядом: TX {taf_tx:.1f}°C")
        else:
            parts.append(f"TAF {taf_tx:.1f}°C, расхождение {diff:+.1f}°C")
    if not parts:
        return None
    return "; ".join(parts) + "."


def _build_market_line(
    *,
    context: CityReplyContextContract,
    semantic_blocks: CityReplySemanticBlocks,
) -> str:
    alignment_line = semantic_blocks.market_alignment_line or context.market_context.market_alignment_line
    alignment_plain = _clean_fragment(alignment_line)
    opportunity_info = context.market_context.market_opportunity_info or {}
    items = list(opportunity_info.get("items") or [])
    top_item = next((item for item in items if float(item.get("edge_pct") or 0.0) > 0.0), None)

    if top_item:
        edge_pct = int(round(float(top_item.get("edge_pct") or 0.0) * 100))
        market_pct = int(round(float(top_item.get("market_prob") or 0.0) * 100))
        our_pct = int(round(float(top_item.get("our_prob") or 0.0) * 100))
        edge_line = (
            f"край {top_item['contract_label']}°C рынок {market_pct}%, наш риск {our_pct}% "
            f"(edge {edge_pct:+d}%)"
        )
        if alignment_plain:
            return f"{alignment_plain}; {edge_line}."
        return edge_line + "."

    summary = _clean_fragment(opportunity_info.get("summary"))
    if alignment_plain and summary:
        return f"{alignment_plain}; {summary}."
    if alignment_plain:
        return f"{alignment_plain}; явного value по краям сейчас нет."
    if summary:
        return summary + "."
    return "Рынок сейчас без явного edge: котировки не дают чистого перевеса против нашей базы."


def _build_reliability_reason_line(
    *,
    context: CityReplyContextContract,
    trust_label: str,
    freshness_label: str,
    early_day_mode: bool,
    late_day_mode: bool,
) -> str:
    safety_context = context.safety_context
    freshness_context = context.freshness_context
    safety_status = (safety_context.safety_audit or {}).get("status")
    early_warning = context.growth_context.early_warning_info or {}

    if safety_context.runtime_status in {"failed", "blocked", "partial"}:
        runtime_risk = format_human_runtime_risk_line(
            safety_context.runtime_last_error_stage,
            safety_context.runtime_last_error,
        )
        if runtime_risk:
            return _clean_fragment(runtime_risk) + "."
    if safety_status in {"danger", "watch", "caution"}:
        safety_risk = format_human_safety_risk_line(safety_context.safety_audit)
        if safety_risk:
            return _clean_fragment(safety_risk) + "."
    if freshness_context.model_spread is not None and freshness_context.model_spread >= 2.5:
        return f"Надёжность ниже: модели спорят на {float(freshness_context.model_spread):.1f}°C."
    if freshness_context.metar_age_min is not None and float(freshness_context.metar_age_min) >= 35:
        return f"Надёжность ниже: обновление аэропорта уже стареет, {int(float(freshness_context.metar_age_min))} мин без новой сводки."
    if early_day_mode:
        return "Надёжность средняя: это ранний дневной режим, и максимум ещё только формируется."
    if late_day_mode:
        return "Надёжность средняя: день уже закрывается, но финальный максимум лучше подтвердить ещё одним обновлением аэропорта."
    if early_warning.get("status") in {"break_risk", "upstream_risk", "fragile", "stalling"}:
        summary = _clean_fragment(early_warning.get("summary"))
        if summary:
            return f"Надёжность ниже: {summary}."
    trust_plain = _clean_fragment(trust_label)
    freshness_plain = _clean_fragment(freshness_label)
    if trust_plain and freshness_plain:
        return f"{trust_plain}; {freshness_plain.lower()}."
    if trust_plain:
        return trust_plain + "."
    return (freshness_plain or "Надёжность без явного запаса.") + "."


def _build_conflict_flags(
    *,
    temperature_phase: str,
    forecast_value: float,
    day_max_observed: Optional[float],
    metar_age_min: Optional[float],
    taf_tx: Optional[float],
    model_spread: Optional[float],
    nowcast_status: Optional[str],
) -> list[str]:
    flags = []
    if temperature_phase in {"past_peak", "closing_day"}:
        flags.append("closeout_mode")
    if metar_age_min is not None and float(metar_age_min) >= 35:
        flags.append("stale_metar")
    if (
        temperature_phase in {"past_peak", "closing_day"}
        and day_max_observed is not None
        and float(forecast_value) > float(day_max_observed) + 0.3
    ):
        flags.append("forecast_above_daymax_after_peak")
    if taf_tx is not None and abs(float(forecast_value) - float(taf_tx)) >= 1.5:
        flags.append("taf_conflict")
    if nowcast_status in {"medium", "high"}:
        flags.append("nowcast_conflict")
    if model_spread is not None and float(model_spread) >= 2.5:
        flags.append("model_spread_high")
    return flags


def _pick_confidence_reason(
    *,
    conflict_flags: Iterable[str],
    temperature_phase: str,
    display_tmax: float,
    day_max_observed: Optional[float],
    metar_age_min: Optional[float],
    model_spread: Optional[float],
) -> Optional[str]:
    flags = list(conflict_flags or [])
    if "forecast_above_daymax_after_peak" in flags and day_max_observed is not None:
        return (
            f"Надёжность ниже: после пика прогноз всё ещё выше факта, поэтому держим closeout-базу по уже наблюдённому максимуму {float(day_max_observed):.1f}°C."
        )
    if "stale_metar" in flags and metar_age_min is not None:
        return f"Надёжность ниже: наблюдения уже старые, {int(float(metar_age_min))} мин без новой сводки."
    if temperature_phase in {"past_peak", "closing_day"} and day_max_observed is not None:
        return f"Надёжность выше: пик уже зафиксирован фактом, и база держится около {float(display_tmax):.1f}°C."
    if model_spread is not None and float(model_spread) >= 2.5:
        return f"Надёжность ниже: модели спорят уже на {float(model_spread):.1f}°C."
    return None


def _apply_phrase_guardrail(text: Optional[str], *, temperature_phase: str, time_of_day_phase: str) -> Optional[str]:
    if not text:
        return text
    guarded = str(text)
    if temperature_phase in {"past_peak", "closing_day"}:
        guarded = guarded.replace("до пика ещё", "день уже закрывается, поэтому до пика больше не считаем")
        guarded = guarded.replace("ещё можем", "без нового факта уже не ждём")
        guarded = guarded.replace("добор ещё возможен", "заметный добор уже маловероятен")
        guarded = guarded.replace("пик уже близко", "пик уже был")
        guarded = guarded.replace("следующий METAR подтвердит рост", "следующий METAR только подтвердит, что closeout остаётся в силе")
        guarded = guarded.replace("перепишем максимум", "увидим новый факт выше текущего максимума")
    if time_of_day_phase in {"night", "late_night", "dawn"}:
        guarded = guarded.replace("середина дня", "ранняя часть дня")
        guarded = guarded.replace("пик уже рядом", "до дневного пика ещё далеко")
    return guarded


def _build_review_trigger_line(
    *,
    context: CityReplyContextContract,
    forecast_value: float,
    day_max_observed: Optional[float],
    early_day_mode: bool,
    late_day_mode: bool,
) -> str:
    early_warning = context.growth_context.early_warning_info or {}
    day_state_info = context.growth_context.day_state_info or {}

    if late_day_mode:
        if day_max_observed is not None:
            return (
                f"Пересмотрим вверх только если аэропорт перепишет текущий максимум {float(day_max_observed):.1f}°C; "
                "без нового максимума день, скорее всего, останется у текущей базы."
            )
        return (
            f"Пересмотрим вверх только при новом максимуме по аэропорту; без него день, скорее всего, останется около {float(forecast_value):.1f}°C."
        )
    if early_day_mode:
        return "Следующий ключевой апдейт — после рассвета: если airport не запустит добор, верхний сценарий быстро сузится."

    if early_warning.get("status") in {"break_risk", "upstream_risk", "fragile", "stalling", "strengthening"}:
        summary = _clean_fragment(early_warning.get("summary"))
        if summary:
            return f"Триггер пересмотра: {summary}."

    state = str(day_state_info.get("state") or "")
    if state == "ACCELERATING":
        return "Подтвердит сценарий ещё одно сильное обновление аэропорта по темпу добора; без него верхний хвост быстро сожмётся."
    if state == "UNSTABLE":
        return "Пересмотрим сценарий сразу, если следующее обновление аэропорта покажет разворот или новый погодный слом."
    return "Следующий пересмотр — по новому обновлению аэропорта и темпу добора к базовому максимуму."


def _market_relation_summary(alignment_line: Optional[str]) -> str:
    plain = _strip_html(alignment_line)
    if not plain:
        return "рынок сейчас без явного температурного перевеса"
    for pattern in (
        r"рынок выше нас на\s*([+\-]?\d+(?:\.\d+)?)°c",
        r"мы выше на\s*([+\-]?\d+(?:\.\d+)?)°c",
    ):
        match = re.search(pattern, plain, re.IGNORECASE)
        if match:
            delta = match.group(1)
            if "рынок выше нас" in match.group(0).lower():
                return f"рынок выше нас на +{abs(float(delta)):.1f}°C"
            return f"рынок ниже нас на +{abs(float(delta)):.1f}°C"
    if "совпадаем" in plain.lower():
        return "мы примерно на уровне рынка"
    return _clean_fragment(plain) or "рынок сейчас без явного температурного перевеса"


def _build_low_confidence_clause(
    *,
    context: CityReplyContextContract,
    confidence: float,
    spread: Optional[float],
) -> Optional[str]:
    try:
        conf = float(confidence)
    except Exception:
        conf = None
    safety_status = (context.safety_context.safety_audit or {}).get("status")
    early_warning = context.growth_context.early_warning_info or {}
    freshness_context = context.freshness_context

    if context.safety_context.runtime_status in {"failed", "blocked", "partial"}:
        return "Уверенность ниже: последний цикл данных прошёл не полностью."
    if safety_status in {"danger", "watch", "caution"}:
        return "Уверенность ниже: safety-check уже видит красный или жёлтый флаг."
    if freshness_context.metar_age_min is not None and float(freshness_context.metar_age_min) >= 35:
        return f"Уверенность ниже: METAR уже стареет, {int(float(freshness_context.metar_age_min))} мин без новой сводки."
    if spread is not None and spread <= 4:
        return "Уверенность ниже: воздух влажный, и дальнейший прогрев читается хуже."
    if freshness_context.model_spread is not None and freshness_context.model_spread >= 2.5:
        return f"Уверенность ниже: модели спорят на {float(freshness_context.model_spread):.1f}°C."
    if early_warning.get("status") in {"break_risk", "upstream_risk", "fragile", "stalling"}:
        summary = _clean_fragment(early_warning.get("summary"))
        if summary:
            return f"Уверенность ниже: {summary}."
    if conf is not None and conf < 70:
        return "Уверенность ниже: сценарий пока не получил достаточно чистого подтверждения."
    return None


def _build_now_lines(
    *,
    temperature_phase: str,
    current_temp: float,
    day_max_observed: Optional[float],
    metar_age_min: Optional[float],
    spread: Optional[float],
    trajectory_info: Dict[str, Any],
    conditions_line: str,
) -> list[str]:
    age_text = "METAR age неизвестен"
    if metar_age_min is not None:
        age_text = f"METAR {int(float(metar_age_min))} мин"

    current_line = f"{age_text} | сейчас {float(current_temp):.1f}°C"
    if day_max_observed is not None:
        current_line += f" | максимум дня уже {float(day_max_observed):.1f}°C"
    trend_rate = trajectory_info.get("trend_rate")
    if trend_rate is not None:
        current_line += f" | темп {float(trend_rate):+.1f}°C/ч"

    conditions_plain = _clean_fragment(conditions_line)
    if temperature_phase in {"past_peak", "closing_day"}:
        if spread is not None and spread >= 12:
            spread_line = f"Spread {float(spread):.1f}°C — воздух сухой, но день уже идёт к закрытию"
        elif spread is not None and spread <= 4:
            spread_line = f"Spread {float(spread):.1f}°C — воздух влажный, и новый рост уже тем более маловероятен"
        elif spread is not None:
            spread_line = f"Spread {float(spread):.1f}°C — воздух нейтральный, день уже близок к закрытию"
        else:
            spread_line = "Спред сейчас не виден, но день уже близок к закрытию"
    elif temperature_phase == "near_peak":
        if spread is not None and spread >= 12:
            spread_line = f"Spread {float(spread):.1f}°C — воздух сухой, но окно добора уже короткое"
        elif spread is not None and spread <= 4:
            spread_line = f"Spread {float(spread):.1f}°C — воздух влажный, и запас на рост быстро тает"
        elif spread is not None:
            spread_line = f"Spread {float(spread):.1f}°C — воздух нейтральный, главный вопрос решится в ближайший час"
        else:
            spread_line = "Спред сейчас не виден, поэтому добор к пику читается хуже"
    elif spread is not None and spread >= 12:
        spread_line = f"Spread {float(spread):.1f}°C — воздух сухой, добор ещё возможен"
    elif spread is not None and spread <= 4:
        spread_line = f"Spread {float(spread):.1f}°C — воздух влажный, прогрев идёт тяжелее"
    elif spread is not None:
        spread_line = f"Spread {float(spread):.1f}°C — воздух нейтральный по прогреву"
    else:
        spread_line = "Спред сейчас не виден, поэтому потенциал прогрева читается хуже"
    lines = [current_line + ".", spread_line + "."]
    if conditions_plain:
        lines.append(conditions_plain + ".")
    return lines


def _build_weather_outlook_clause(
    *,
    precip_prob: Optional[float],
    ts_label: Optional[str],
    cape_risk: Optional[str],
    cloud_cover: Optional[float],
    late_day_mode: bool,
) -> str:
    if late_day_mode:
        return "День уже идёт к закрытию, и сильный новый прогрев маловероятен"
    if ts_label:
        return "Окно грозы есть, поэтому Tmax держится только пока конвекция не зашла в город"
    if cape_risk and "ВЫСОКИЙ" in str(cape_risk):
        return "Есть окно конвекции, и это главный риск для Tmax"
    if precip_prob is not None and float(precip_prob) >= 60:
        return "Дождь уже выглядит рабочим сценарием, поэтому Tmax может быстро срезаться"
    if precip_prob is not None and float(precip_prob) >= 30:
        return "Окно дождя есть, но это пока не базовый слом сценария"
    if cloud_cover is not None and float(cloud_cover) >= 75:
        return "Плотная облачность уже ограничивает прогрев"
    if cloud_cover is not None and float(cloud_cover) <= 35:
        return "Ближайшие часы выглядят сухими и без жёсткой облачной шапки"
    return "Явного погодного слома пока нет, но сценарий держится только на следующем блоке наблюдений"


def _build_tmax_lines(
    *,
    temperature_phase: str,
    forecast_value: float,
    display_tmax: float,
    risk_value: Optional[float],
    peak_time_label: Optional[str],
    hours_to_peak: Optional[float],
    day_max_observed: Optional[float],
    model_agreement_line: Optional[str],
    taf_tx: Optional[float],
    context: CityReplyContextContract,
    market_alignment_line: Optional[str],
) -> list[str]:
    if temperature_phase in {"past_peak", "closing_day"}:
        if day_max_observed is not None and abs(float(day_max_observed) - float(display_tmax)) <= 0.3:
            base_line = f"База: день, скорее всего, закроется текущим максимумом <b>{day_max_observed:.1f}°C</b>."
        else:
            base_line = f"База: закрытие дня около <b>{display_tmax:.1f}°C</b>."
    elif temperature_phase == "near_peak":
        base_line = f"База: <b>{display_tmax:.1f}°C</b> | пик уже рядом"
        if day_max_observed is not None:
            gain_left = max(0.0, float(display_tmax) - float(day_max_observed))
            if gain_left <= 0.3:
                base_line += " | максимум почти выбран"
            else:
                base_line += f" | запас на рост около <b>{gain_left:.1f}°C</b>"
        base_line += "."
    else:
        base_line = f"База: <b>{display_tmax:.1f}°C</b>"
        if risk_value is not None and risk_value > float(forecast_value) + 0.4:
            base_line += f" | риск-сценарий: <b>{risk_value:.1f}°C</b>"
        if peak_time_label and hours_to_peak is not None and float(hours_to_peak) < 999:
            base_line += f" | пик около <b>{peak_time_label}</b>"
        base_line += "."

    lines = [base_line]

    model_line = _build_models_taf_line(
        model_agreement_line=model_agreement_line,
        forecast_value=forecast_value,
        taf_tx=taf_tx,
    )
    if model_line:
        lines.append(model_line)

    if context.ltac_context.is_ltac:
        history_hint = next(
            (
                _clean_fragment(line)
                for line in (
                    context.history_context.yesterday_explanations
                    or context.growth_context.fallback_context_lines
                )
                if line
            ),
            None,
        )
        if history_hint:
            lines.append(f"Для Анкары важен исторический контекст: {history_hint.lower()}.")

    market_hint = _clean_fragment(market_alignment_line)
    if market_hint and (
        "рынок выше нас" in market_hint.lower()
        or "мы выше на" in market_hint.lower()
        or "совпадаем" in market_hint.lower()
    ):
        lines.append(f"Рынок: {market_hint}.")

    return lines[:3]


def _build_near_term_timing_line(
    *,
    temperature_phase: str,
    phase: str,
    hours_to_peak: Optional[float],
    peak_time_label: Optional[str],
) -> str:
    if temperature_phase in {"past_peak", "closing_day"}:
        return "В ближайшие 1–2 часа день, скорее всего, просто пойдёт к закрытию без нового серьёзного добора."
    if phase in {"late_night", "night"}:
        return "До рассвета сильного роста обычно не бывает: главный вопрос начнётся после первых дневных наблюдений."
    if phase == "dawn":
        return "Ближайший час нужен, чтобы понять, запускается ли нормальный утренний прогрев после рассвета."
    if temperature_phase == "near_peak":
        return "Следующий час решит, добираем ли ещё вверх или максимум уже почти выбран."
    if hours_to_peak is None or float(hours_to_peak) >= 999:
        return "Точное окно пика пока не читается, поэтому главный триггер — следующий METAR."
    if float(hours_to_peak) <= 1.0:
        return "Пик уже близко: в ближайший час станет ясно, добираем ли ещё вверх или максимум почти выбран."
    if float(hours_to_peak) <= 3.0:
        return f"Главное окно добора — ближайшие 2–3 часа, пик ориентиром около {peak_time_label or 'локального пика'}."
    return "До пика ещё есть время, поэтому день пока читается как развивающийся сценарий, а не как финальная оценка."


def _build_risk_lines(
    *,
    context: CityReplyContextContract,
    temperature_phase: str,
    forecast_value: float,
    hours_to_peak: Optional[float],
    day_max_observed: Optional[float],
    early_day_mode: bool,
    spread: Optional[float],
    factors: Optional[Dict[str, Any]],
    trust_label: str,
    forecast_conflict_reason: Optional[str] = None,
) -> list[str]:
    nowcast_info = context.growth_context.nowcast_info or {}
    risk_lines = _build_change_lines(
        context=context,
        temperature_phase=temperature_phase,
        forecast_value=forecast_value,
        hours_to_peak=hours_to_peak,
        day_max_observed=day_max_observed,
        early_day_mode=early_day_mode,
        spread=spread,
        factors=factors,
        forecast_conflict_reason=forecast_conflict_reason,
    )
    nowcast_summary = _clean_fragment(nowcast_info.get("summary"))
    if nowcast_info.get("status") in {"medium", "high"} and nowcast_summary:
        risk_lines.insert(0, f"Ближайший риск: {nowcast_summary.lower()}.")
    trust_plain = _clean_fragment(trust_label)
    if trust_plain:
        risk_lines.append(trust_plain + ".")
    return risk_lines[:3]


def _build_peak_line(
    *,
    peak_time_label: Optional[str],
    hours_to_peak: Optional[float],
    late_day_mode: bool,
    peak_locked: bool,
    day_max_observed: Optional[float],
) -> str:
    if late_day_mode or peak_locked:
        if day_max_observed is not None:
            return (
                f"Пик, скорее всего, уже был; текущий максимум {float(day_max_observed):.1f}°C "
                "пока выглядит финальным ориентиром дня."
            )
        return "Пик, скорее всего, уже был; без нового максимума день просто пойдёт к закрытию."
    if hours_to_peak is None or float(hours_to_peak) >= 999:
        return "Пик Tmax пока не читается по времени, нужно следующее обновление аэропорта."
    if float(hours_to_peak) <= 1.0:
        if peak_time_label:
            return f"Пик Tmax в ближайший час, ориентир около {peak_time_label} местного."
        return "Пик Tmax в ближайший час."
    if peak_time_label:
        return f"Пик Tmax ориентиром около {peak_time_label} местного, до него ~{float(hours_to_peak):.1f}ч."
    return f"До пика ещё около {float(hours_to_peak):.1f}ч."


def _build_precip_timing_line(
    *,
    precip_prob: Optional[float],
    precip_label: Optional[str],
    ts_label: Optional[str],
    cape_risk: Optional[str],
    cloud_cover: Optional[float],
    taf_timeline_lines: Optional[Iterable[str]],
) -> str:
    taf_line = next(
        (
            _clean_fragment(line)
            for line in (taf_timeline_lines or [])
            if line and "опасных изменений" not in str(line).lower()
        ),
        None,
    )
    if ts_label:
        return f"Есть окно грозы: {_clean_fragment(ts_label) or 'TAF держит конвективный риск'}."
    if cape_risk and "ВЫСОКИЙ" in str(cape_risk):
        return "Окно грозы есть: конвекция уже не нулевая и может быстро срезать Tmax."
    if precip_prob is not None and float(precip_prob) >= 60:
        if precip_label:
            return f"Дождь выглядит реальным сценарием: {_clean_fragment(precip_label)}."
        return f"Дождь выглядит реальным сценарием: вероятность осадков около {int(float(precip_prob))}%."
    if precip_prob is not None and float(precip_prob) >= 30:
        if precip_label:
            return f"Окно осадков есть: {_clean_fragment(precip_label)}."
        return f"Окно осадков есть: вероятность около {int(float(precip_prob))}%."
    if taf_line:
        return f"TAF/nowcast: {taf_line}."
    if cloud_cover is not None and float(cloud_cover) <= 35:
        return "Ближайшие часы выглядят сухими: явного окна дождя пока нет."
    return "TAF/nowcast пока не показывают жёсткий погодный слом в ближайшие часы."


def _build_why_line(
    *,
    temperature_phase: str,
    spread: Optional[float],
    factors: Optional[Dict[str, Any]],
    cloud_cover: Optional[float],
    model_agreement_line: Optional[str],
    primary_driver: Optional[str] = None,
    secondary_driver: Optional[str] = None,
    main_limiter: Optional[str] = None,
) -> str:
    factors = factors or {}
    if primary_driver and main_limiter:
        return f"{str(primary_driver).capitalize()}, но {str(main_limiter)}."
    if main_limiter:
        return f"Главный ограничитель — {str(main_limiter)}."
    if primary_driver and secondary_driver:
        return f"{str(primary_driver).capitalize()}; дополнительно помогает {str(secondary_driver)}."
    if primary_driver:
        return f"Главный драйвер — {str(primary_driver)}."
    drivers = []
    drags = []

    if temperature_phase in {"past_peak", "closing_day"}:
        if float(factors.get("rain_penalty") or 0.0) <= -0.5:
            return "После пика главный риск — только если осадки резко перепишут уже выбранный максимум."
        return "Пик уже выбран или почти выбран: без нового факта день обычно не переписывает максимум."

    if temperature_phase == "near_peak":
        if float(factors.get("cloud_penalty") or 0.0) <= -0.8 or (cloud_cover is not None and float(cloud_cover) >= 70):
            return "Окно на добор короткое: облака могут быстро закрыть оставшийся рост."
        if spread is not None and spread <= 4:
            return "Окно на добор короткое: влажный воздух быстро сжимает запас на рост."
        return "Окно на добор короткое: следующий час решит, перепишем ли максимум."

    if spread is not None and spread >= 12:
        drivers.append("сухой воздух даёт месту для прогрева")
    elif spread is not None and spread <= 4:
        drags.append("влажный воздух тормозит прогрев")

    if float(factors.get("wind_bonus") or 0.0) >= 0.5:
        drivers.append("ветер сейчас помогает добору")
    if float(factors.get("cloud_penalty") or 0.0) <= -0.8 or (cloud_cover is not None and float(cloud_cover) >= 70):
        drags.append("облака режут солнце")
    if float(factors.get("rain_penalty") or 0.0) <= -0.5:
        drags.append("осадки уже давят на Tmax")
    if float(factors.get("ts_penalty") or 0.0) <= -1.0:
        drags.append("гроза может быстро обрушить максимум")
    if float(factors.get("sea_breeze_penalty") or 0.0) <= -0.8:
        drags.append("смена ветра может охладить станцию")

    if not drivers and not drags and model_agreement_line:
        return _clean_fragment(model_agreement_line) + "."
    if drivers and drags:
        return f"{drivers[0].capitalize()}, но {drags[0]}."
    if drags:
        return f"Главный ограничитель — {drags[0]}."
    if drivers:
        return f"Главный драйвер — {drivers[0]}."
    return "Пока нет одного доминирующего погодного драйвера: Tmax держится на сумме солнца, облаков и следующего METAR."


def _build_change_lines(
    *,
    context: CityReplyContextContract,
    temperature_phase: str,
    forecast_value: float,
    hours_to_peak: Optional[float],
    day_max_observed: Optional[float],
    early_day_mode: bool,
    spread: Optional[float],
    factors: Optional[Dict[str, Any]],
    forecast_conflict_reason: Optional[str] = None,
) -> list[str]:
    factors = factors or {}
    trajectory_info = context.growth_context.trajectory_info or {}
    early_warning = context.growth_context.early_warning_info or {}
    required_rate = trajectory_info.get("required_rate")

    if temperature_phase in {"past_peak", "closing_day"}:
        upper_trigger = (
            f"Пересмотрим вверх только если аэропорт перепишет текущий максимум {float(day_max_observed):.1f}°C."
            if day_max_observed is not None
            else "Пересмотрим вверх только при новом максимуме по аэропорту."
        )
        lines = [
            upper_trigger,
            f"Без нового максимума день, скорее всего, закроется около {float(forecast_value):.1f}°C.",
        ]
        if forecast_conflict_reason:
            return [forecast_conflict_reason, *lines]
        return lines

    drop_reasons = []
    if float(factors.get("cloud_penalty") or 0.0) <= -0.8:
        drop_reasons.append("уплотнятся облака")
    if float(factors.get("rain_penalty") or 0.0) <= -0.5:
        drop_reasons.append("пойдёт дождь")
    if float(factors.get("ts_penalty") or 0.0) <= -1.0:
        drop_reasons.append("зайдёт гроза")
    if float(factors.get("sea_breeze_penalty") or 0.0) <= -0.8:
        drop_reasons.append("ветер сменится в охлаждающий")
    if spread is not None and spread <= 4:
        drop_reasons.append("спред ещё сильнее схлопнется")
    if not drop_reasons and early_warning.get("status") in {"break_risk", "upstream_risk", "fragile", "stalling"}:
        summary = _clean_fragment(early_warning.get("summary"))
        if summary:
            drop_reasons.append(summary.lower())
    drop_line = "Срежем Tmax, если " + (", ".join(drop_reasons[:2]) if drop_reasons else "следующий METAR покажет явный погодный слом") + "."

    if temperature_phase == "near_peak":
        confirm_line = "Подтвердит базу следующий METAR без нового резкого ускорения температуры."
    elif early_day_mode:
        confirm_line = "Подтвердит базу первый рост после рассвета и ещё один более тёплый METAR."
    elif required_rate is not None and hours_to_peak is not None and float(hours_to_peak) > 0:
        confirm_line = f"Подтвердит базу следующий METAR, если темп добора удержится около {float(required_rate):.1f}°C/ч."
    else:
        confirm_line = "Подтвердит базу следующий METAR без разворота температуры и без нового погодного риска."
    if forecast_conflict_reason:
        return [forecast_conflict_reason, drop_line, confirm_line]
    return [drop_line, confirm_line]


def _build_human_conclusion_line(
    *,
    phase: str,
    temperature_phase: str,
    forecast_value: float,
    display_tmax: float,
    risk_value: Optional[float],
    day_max_observed: Optional[float],
    peak_time_label: Optional[str],
    hours_to_peak: Optional[float],
    precip_prob: Optional[float],
    ts_label: Optional[str],
) -> str:
    if temperature_phase in {"past_peak", "closing_day"}:
        if day_max_observed is not None and abs(float(day_max_observed) - float(forecast_value)) <= 0.3:
            return f"День уже закрывается: текущий максимум {day_max_observed:.1f}°C пока выглядит финальным."
        return f"День уже закрывается: база около {display_tmax:.1f}°C, сильный добор сверху уже маловероятен."

    if temperature_phase == "near_peak":
        return (
            f"Пик уже рядом: база {display_tmax:.1f}°C, и следующий METAR быстро покажет, "
            "есть ли ещё небольшой добор."
        )

    if phase in {"late_night", "night"}:
        return f"Это пока ночной ориентир: до рассвета сценарий {forecast_value:.1f}°C ещё может сдвинуться."

    if phase == "dawn":
        return (
            f"Это пока ранний ориентир: после рассвета быстро увидим, запускается ли нормальный прогрев; "
            f"пока база дня {forecast_value:.1f}°C."
        )

    if ts_label:
        return f"База {forecast_value:.1f}°C держится, пока в город не заходит гроза."

    if precip_prob is not None and float(precip_prob) >= 60:
        return f"База {forecast_value:.1f}°C держится, пока дождь не приходит раньше пика."

    if peak_time_label and hours_to_peak is not None and float(hours_to_peak) <= 1.0:
        return f"Пик уже близко: если следующий METAR не ускорится, день останется около {forecast_value:.1f}°C."

    if risk_value is not None and risk_value > float(forecast_value) + 0.4:
        return (
            f"База {forecast_value:.1f}°C, верхний риск до {risk_value:.1f}°C, "
            "если облака и влага не срежут прогрев."
        )

    return (
        f"Пока день идёт к {forecast_value:.1f}°C; решающими остаются облака, влажность "
        "и следующее обновление аэропорта."
    )


def build_city_reply_presentation_payload(
    *,
    mode: str,
    icao: str,
    city_name: str,
    user_time: str,
    local_time: str,
    offset_str: str,
    close_str: str,
    sunlight_line: Optional[str],
    current_temp: float,
    current_outcome: str,
    day_max_observed: Optional[float],
    conditions_line: str,
    forecast_value: float,
    forecast_outcome: str,
    confidence: float,
    context: CityReplyContextContract,
    spread: Optional[float],
    past_peak_flag: bool,
    peak_locked: bool,
    hours_to_peak: Optional[float] = None,
    peak_time_label: Optional[str] = None,
    base_upside: float = 0.0,
    aggressive_ceiling: Optional[float] = None,
    taf_tx: Optional[float] = None,
    taf_timeline_lines: Optional[Iterable[str]] = None,
    precip_prob: Optional[float] = None,
    precip_label: Optional[str] = None,
    ts_label: Optional[str] = None,
    cape_risk: Optional[str] = None,
    cloud_cover: Optional[float] = None,
    factors: Optional[Dict[str, Any]] = None,
    semantic_blocks: Optional[CityReplySemanticBlocks] = None,
    display_tmax: Optional[float] = None,
    temperature_phase: Optional[str] = None,
    time_of_day_phase: Optional[str] = None,
    confidence_reason: Optional[str] = None,
    conflict_flags: Optional[Iterable[str]] = None,
    primary_driver: Optional[str] = None,
    secondary_driver: Optional[str] = None,
    main_limiter: Optional[str] = None,
    forecast_conflict_reason: Optional[str] = None,
    closeout_mode: Optional[bool] = None,
    source_qc_info: Optional[dict] = None,
    source_reliability_info: Optional[dict] = None,
    weather_snapshot: Optional[dict] = None,
):
    freshness_context = context.freshness_context
    safety_context = context.safety_context
    growth_context = context.growth_context
    semantic_blocks = semantic_blocks or build_city_reply_semantic_blocks(context=context)
    early_day_mode = _is_early_day_mode(context=context)
    phase = time_of_day_phase or _time_of_day_phase(context)
    temperature_phase_info = {}
    if (
        temperature_phase is None
        or display_tmax is None
        or (hours_to_peak is None and not closeout_mode)
    ):
        temperature_phase_info = _build_temperature_phase(
            context=context,
            current_temp=current_temp,
            forecast_value=forecast_value,
            day_max_observed=day_max_observed,
            hours_to_peak=hours_to_peak,
            past_peak_flag=past_peak_flag,
            peak_locked=peak_locked,
        )
    if temperature_phase is None:
        temperature_phase = str(temperature_phase_info["state"])
    if display_tmax is None:
        display_tmax = float(temperature_phase_info["display_tmax"])
    late_day_mode = bool(closeout_mode) if closeout_mode is not None else temperature_phase in {"past_peak", "closing_day"}
    display_hours_to_peak = None if late_day_mode else (
        hours_to_peak if hours_to_peak is not None else temperature_phase_info.get("hours_to_peak")
    )
    source_qc_info = dict(source_qc_info or {})
    source_reliability_info = dict(source_reliability_info or {})
    conflict_flags = list(conflict_flags or [])
    source_conflict_flags = list(source_qc_info.get("source_conflict_flags") or [])
    if source_conflict_flags:
        conflict_flags = list(dict.fromkeys([*conflict_flags, *source_conflict_flags]))
    if not conflict_flags:
        conflict_flags = _build_conflict_flags(
            temperature_phase=temperature_phase,
            forecast_value=forecast_value,
            day_max_observed=day_max_observed,
            metar_age_min=freshness_context.metar_age_min,
            taf_tx=taf_tx,
            model_spread=freshness_context.model_spread,
            nowcast_status=(growth_context.nowcast_info or {}).get("status"),
        )
    confidence_reason = confidence_reason or _pick_confidence_reason(
        conflict_flags=conflict_flags,
        temperature_phase=temperature_phase,
        display_tmax=display_tmax,
        day_max_observed=day_max_observed,
        metar_age_min=freshness_context.metar_age_min,
        model_spread=freshness_context.model_spread,
    )
    if not confidence_reason:
        if "stale_metar" in set(source_qc_info.get("stale_flags") or []):
            confidence_reason = f"Надёжность ниже: {source_qc_info.get('quality_summary') or 'наблюдения уже стареют'}."
        elif source_reliability_info.get("reliability_bucket") == "low":
            confidence_reason = "Надёжность ниже: у этого города пока хрупкий профиль по качеству источников."

    source_quality_risk = None
    if "wu_metar_divergence" in set(source_conflict_flags):
        delta = source_qc_info.get("wu_metar_delta")
        if delta is not None:
            source_quality_risk = f"WU расходится с airport METAR на {float(delta):+.1f}°C."
    elif "pws_metar_divergence" in set(source_conflict_flags):
        delta = source_qc_info.get("pws_metar_delta")
        if delta is not None:
            source_quality_risk = f"PWS расходится с airport METAR на {float(delta):+.1f}°C."
    elif str(source_qc_info.get("consensus_status") or "") in {"mixed", "local_hotspot", "local_cool_bias"}:
        source_quality_risk = f"Nearby support сейчас слабый: {source_qc_info.get('quality_summary') or 'соседние станции спорят'}."
    elif "taf_conflict" in set(source_conflict_flags):
        source_quality_risk = "TAF support сейчас слабый: текстовый план не подтверждает основной температурный сценарий."

    trust_label = format_human_trust_line(
        confidence,
        airport_quality_score=freshness_context.airport_quality_score,
        runtime_status=safety_context.runtime_status,
        runtime_publish_status=safety_context.runtime_publish_status,
        safety_status=(safety_context.safety_audit or {}).get("status"),
        model_spread=freshness_context.model_spread,
        early_day_mode=early_day_mode,
        late_day_mode=late_day_mode,
    )
    freshness_label = format_human_freshness_line(
        freshness_context.metar_age_min,
        runtime_status=safety_context.runtime_status,
        runtime_publish_status=safety_context.runtime_publish_status,
    )
    model_agreement_line = format_human_model_agreement_line(
        freshness_context.model_spread,
        model_count=freshness_context.model_count,
    )

    day_state_title = (growth_context.day_state_info or {}).get("title") or "день пока не читается"
    day_state_summary = (growth_context.day_state_info or {}).get("summary") or "нужно ещё одно обновление, чтобы понять сценарий"

    if temperature_phase in {"past_peak", "closing_day"}:
        reason_lines = [
            "🧭 Сценарий дня: день уже закрывается, и текущий максимум, скорее всего, близок к финальному.",
            _late_day_close_line(
                forecast_value=display_tmax,
                day_max_observed=day_max_observed,
            ),
        ]
    elif temperature_phase == "near_peak":
        remaining_gain = max(0.0, float(display_tmax) - float(day_max_observed if day_max_observed is not None else current_temp))
        gain_text = "запас почти выбран" if remaining_gain <= 0.3 else f"добор ещё около +{remaining_gain:.1f}°C"
        reason_lines = [
            f"🧭 Сценарий дня: пик уже рядом, и следующий час решит, добираем ли ещё вверх; сейчас {gain_text}.",
        ]
    elif early_day_mode:
        if (growth_context.day_state_info or {}).get("state") == "PRE_SUNRISE":
            reason_lines = [
                "🧭 Сценарий дня: активный дневной прогрев ещё не начался, поэтому это пока ранний ориентир, а не финальная картина дня.",
            ]
        else:
            reason_lines = [
                "🧭 Сценарий дня: день ещё только формируется, поэтому максимум пока лучше читать как ранний рабочий сценарий.",
            ]
    else:
        reason_lines = [
            f"🧭 Сценарий дня: <b>{day_state_title}</b> — {day_state_summary}.",
        ]

    key_signal_lines = [line for line in (semantic_blocks.detailed_key_signal_lines or []) if line]
    if late_day_mode:
        supporting_key_lines = [
            line
            for line in key_signal_lines
            if not _looks_like_late_day_duplicate(line)
        ]
        if supporting_key_lines:
            reason_lines.extend(supporting_key_lines[:1])
    elif early_day_mode:
        supporting_key_lines = [
            line
            for line in key_signal_lines
            if not _looks_like_early_day_duplicate(line)
        ]
        if supporting_key_lines:
            reason_lines.extend(supporting_key_lines[:2])
    elif key_signal_lines:
        reason_lines.extend(key_signal_lines[:2])

    if spread is not None and not late_day_mode and not early_day_mode:
        if spread >= 12:
            reason_lines.append("💧 Воздух довольно сухой, поэтому солнцу легче продолжать прогрев.")
        elif spread <= 4:
            reason_lines.append("💧 Воздух влажный, поэтому дальнейший прогрев идёт тяжелее.")
    if model_agreement_line and not any("модел" in str(line).lower() for line in reason_lines):
        reason_lines.append(f"📡 {model_agreement_line}")
    semantic_reason_lines = list(semantic_blocks.normal_reason_lines or [])
    if late_day_mode:
        semantic_reason_lines = [
            line
            for line in semantic_reason_lines
            if not _looks_like_late_day_duplicate(line)
        ]
    elif early_day_mode:
        semantic_reason_lines = [
            line
            for line in semantic_reason_lines
            if not _looks_like_early_day_duplicate(line)
        ]

    normalized_reason_lines = format_human_reason_lines(
        [*reason_lines, *semantic_reason_lines],
        max_items=4,
    )

    risk_line = None
    if safety_context.runtime_status in {"failed", "blocked", "partial"}:
        risk_line = format_human_runtime_risk_line(
            safety_context.runtime_last_error_stage,
            safety_context.runtime_last_error,
        )
    elif (safety_context.safety_audit or {}).get("status") in {"danger", "watch", "caution"}:
        risk_line = format_human_safety_risk_line(safety_context.safety_audit)
    elif late_day_mode:
        risk_line = "📉 Пространство для дальнейшего роста уже небольшое, поэтому заметный добор сверху маловероятен."
    elif base_upside < 0.3:
        risk_line = "📉 Почти весь дневной потенциал уже выбран."

    subheadline = f"🕐 Твоё: <b>{user_time}</b> | Местное: <b>{local_time}</b> ({offset_str}) | {close_str}"
    if sunlight_line:
        subheadline += f"\n☀️ {sunlight_line}"

    current_summary = (
        f"🌡 Сейчас <b>{current_temp:.1f}°C</b> | максимум дня уже <b>{day_max_observed:.1f}°C</b> → {current_outcome}"
        if day_max_observed is not None
        else f"🌡 Сейчас <b>{current_temp:.1f}°C</b> → {current_outcome}"
    )
    airport_truth_line = format_human_airport_truth_line(freshness_context.airport_truth_line)
    alignment_line = semantic_blocks.market_alignment_line or context.market_context.market_alignment_line

    if temperature_phase in {"past_peak", "closing_day"}:
        scenario_state = "день уже закрывается"
    elif temperature_phase == "near_peak":
        scenario_state = "пик уже рядом"
    elif phase in {"late_night", "night", "dawn"}:
        scenario_state = "день только формируется"
    elif (growth_context.day_state_info or {}).get("state") == "UNSTABLE":
        scenario_state = "сценарий хрупкий"
    elif (growth_context.day_state_info or {}).get("state") == "STALLING":
        scenario_state = "прогрев без большого запаса"
    else:
        scenario_state = "сценарий пока держится"

    risk_value = None
    if aggressive_ceiling is not None and float(aggressive_ceiling) > float(forecast_value) + 0.5:
        risk_value = float(aggressive_ceiling)
    elif base_upside >= 0.5:
        risk_value = float(forecast_value) + float(base_upside)

    conclusion_line = _build_human_conclusion_line(
        phase=phase,
        temperature_phase=temperature_phase,
        forecast_value=forecast_value,
        display_tmax=display_tmax,
        risk_value=risk_value,
        day_max_observed=day_max_observed,
        peak_time_label=peak_time_label,
        hours_to_peak=display_hours_to_peak,
        precip_prob=precip_prob,
        ts_label=ts_label,
    )

    verdict_parts = [f"База дня: <b>{forecast_value:.1f}°C</b>"]
    if temperature_phase in {"past_peak", "closing_day"}:
        verdict_parts = [f"База дня: <b>{display_tmax:.1f}°C</b>"]
    if risk_value is not None and risk_value > float(forecast_value) + 0.4:
        if temperature_phase not in {"past_peak", "closing_day"}:
            verdict_parts.append(f"риск-сценарий <b>{risk_value:.1f}°C</b>")
    verdict_text = ", ".join(verdict_parts) + "."
    weather_outlook = _build_weather_outlook_clause(
        precip_prob=precip_prob,
        ts_label=ts_label,
        cape_risk=cape_risk,
        cloud_cover=cloud_cover,
        late_day_mode=late_day_mode,
    )
    verdict_text += f" {scenario_state.capitalize()}; {weather_outlook.lower()}."
    low_confidence_clause = _build_low_confidence_clause(
        context=context,
        confidence=confidence,
        spread=spread,
    )
    if low_confidence_clause and not confidence_reason:
        verdict_text += f" {low_confidence_clause}"
    if confidence_reason and confidence_reason not in verdict_text:
        verdict_text += f" {_clean_fragment(confidence_reason)}."
    verdict_line = verdict_text

    tmax_lines = _build_tmax_lines(
        temperature_phase=temperature_phase,
        forecast_value=forecast_value,
        display_tmax=display_tmax,
        risk_value=risk_value,
        peak_time_label=peak_time_label,
        hours_to_peak=display_hours_to_peak,
        day_max_observed=day_max_observed,
        model_agreement_line=model_agreement_line,
        taf_tx=taf_tx,
        context=context,
        market_alignment_line=alignment_line,
    )

    now_lines = _build_now_lines(
        temperature_phase=temperature_phase,
        current_temp=current_temp,
        day_max_observed=day_max_observed,
        metar_age_min=freshness_context.metar_age_min,
        spread=spread,
        trajectory_info=growth_context.trajectory_info or {},
        conditions_line=conditions_line,
    )

    timing_lines = [
        _build_near_term_timing_line(
            temperature_phase=temperature_phase,
            phase=phase,
            hours_to_peak=display_hours_to_peak,
            peak_time_label=peak_time_label,
        ),
        _build_precip_timing_line(
            precip_prob=precip_prob,
            precip_label=precip_label,
            ts_label=ts_label,
            cape_risk=cape_risk,
            cloud_cover=cloud_cover,
            taf_timeline_lines=taf_timeline_lines,
        ),
    ]

    why_lines = [
        _build_why_line(
            temperature_phase=temperature_phase,
            spread=spread,
            factors=factors,
            cloud_cover=cloud_cover,
            model_agreement_line=model_agreement_line,
            primary_driver=primary_driver,
            secondary_driver=secondary_driver,
            main_limiter=main_limiter,
        )
    ]

    risk_lines = _build_risk_lines(
        context=context,
        temperature_phase=temperature_phase,
        forecast_value=display_tmax,
        hours_to_peak=display_hours_to_peak,
        day_max_observed=day_max_observed,
        early_day_mode=early_day_mode,
        spread=spread,
        factors=factors,
        trust_label=trust_label,
        forecast_conflict_reason=forecast_conflict_reason,
    )
    if confidence_reason:
        risk_lines = [confidence_reason, *risk_lines]
    if source_quality_risk and source_quality_risk not in risk_lines:
        insert_at = 1 if confidence_reason else 0
        risk_lines = [*risk_lines[:insert_at], source_quality_risk, *risk_lines[insert_at:]]

    verdict_line = _apply_phrase_guardrail(verdict_line, temperature_phase=temperature_phase, time_of_day_phase=phase)
    now_lines = [
        _apply_phrase_guardrail(line, temperature_phase=temperature_phase, time_of_day_phase=phase)
        for line in now_lines
    ]
    tmax_lines = [
        _apply_phrase_guardrail(line, temperature_phase=temperature_phase, time_of_day_phase=phase)
        for line in tmax_lines
    ]
    timing_lines = [
        _apply_phrase_guardrail(line, temperature_phase=temperature_phase, time_of_day_phase=phase)
        for line in timing_lines
    ]
    why_lines = [
        _apply_phrase_guardrail(line, temperature_phase=temperature_phase, time_of_day_phase=phase)
        for line in why_lines
    ]
    risk_lines = [
        _apply_phrase_guardrail(line, temperature_phase=temperature_phase, time_of_day_phase=phase)
        for line in risk_lines
    ]
    conclusion_line = _apply_phrase_guardrail(
        conclusion_line,
        temperature_phase=temperature_phase,
        time_of_day_phase=phase,
    )

    return build_city_reply_payload(
        headline=f"<b>{city_name} ({icao})</b>",
        subheadline=subheadline,
        status_label=format_human_status_label(
            runtime_status=safety_context.runtime_status,
            runtime_publish_status=safety_context.runtime_publish_status,
            is_ltac=context.ltac_context.is_ltac,
        ),
        card_kind="today",
        verdict_line=verdict_line,
        now_lines=[_strip_html(line) for line in now_lines],
        tmax_lines=[_strip_html(line) for line in tmax_lines],
        timing_lines=[_strip_html(line) for line in timing_lines],
        why_lines=[_strip_html(line) for line in why_lines],
        risk_lines=[_strip_html(line) for line in risk_lines],
        change_lines=[_strip_html(line) for line in risk_lines],
        current_summary=current_summary,
        current_details=[
            airport_truth_line if freshness_context.airport_truth_line else None,
            conditions_line,
        ],
        forecast_summary=f"🎯 <b>Максимум за день ожидаю около {forecast_value:.1f}°C → {forecast_outcome}</b>",
        trust_label=trust_label,
        freshness_label=freshness_label,
        reason_lines=normalized_reason_lines,
        risk_line=risk_line,
        conclusion_line=conclusion_line,
        detailed_lines=semantic_blocks.detailed_key_signal_lines if mode == "detailed" else [],
        time_of_day_phase=phase,
        temperature_phase=temperature_phase,
        display_tmax=display_tmax,
        forecast_max=forecast_value,
        daymax=day_max_observed,
        hours_to_peak=display_hours_to_peak,
        past_peak=bool(past_peak_flag),
        peak_locked=bool(peak_locked),
        closeout_mode=late_day_mode,
        rain_window=_strip_html(timing_lines[1]) if timing_lines else None,
        thunder_window=_strip_html(ts_label) if ts_label else None,
        confidence_reason=confidence_reason,
        primary_driver=primary_driver,
        secondary_driver=secondary_driver,
        main_limiter=main_limiter,
        forecast_conflict_reason=forecast_conflict_reason,
        conflict_flags=conflict_flags,
        metadata={
            "mode": mode,
            "icao": icao,
            "city_name": city_name,
            "daily_outcome": forecast_outcome,
            "day_state_title": day_state_title,
            "time_of_day_phase": phase,
            "temperature_phase": temperature_phase,
            "closeout_mode": late_day_mode,
            "runtime_status": safety_context.runtime_status,
            "runtime_publish_status": safety_context.runtime_publish_status,
            "is_ltac": context.ltac_context.is_ltac,
            "model_agreement_line": model_agreement_line,
            "source_qc_info": source_qc_info,
            "source_reliability_info": source_reliability_info,
            "telegram_weather_card_snapshot": dict(weather_snapshot or {}),
        },
    )
