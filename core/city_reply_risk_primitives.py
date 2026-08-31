from typing import Any, Dict, Iterable, Optional

from core.city_reply_context import CityReplyContextContract
from core.city_reply_presenter_primitives import _clean_fragment
from core.text_formatters import (
    format_human_runtime_risk_line,
    format_human_safety_risk_line,
)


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
