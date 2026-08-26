# ARCH_TAG: parked
# ARCH_ROLE: legacy presentation layer that now mostly feeds helpers/context into weather_snapshot rendering.

from typing import Any, Dict, Iterable, Optional

from core.city_reply_context import CityReplyContextContract
from core.city_reply_payload import (
    build_city_reply_payload,
)
from core.city_reply_presenter_primitives import (
    _apply_phrase_guardrail,
    _build_human_conclusion_line,
    _build_low_confidence_clause,
    _build_models_taf_line,
    _build_near_term_timing_line,
    _build_now_lines,
    _build_peak_line,
    _build_precip_timing_line,
    _build_tmax_lines,
    _build_weather_outlook_clause,
    _build_why_line,
    _clean_fragment,
    _late_day_close_line,
    _looks_like_early_day_duplicate,
    _looks_like_late_day_duplicate,
    _market_relation_summary,
    _strip_html,
)
from core.city_reply_risk_primitives import (
    _build_conflict_flags,
    _build_risk_lines,
    _pick_confidence_reason,
)
from core.city_reply_semantic_adapter import (
    CityReplySemanticBlocks,
    build_city_reply_semantic_blocks,
)
from core.text_formatters import (
    format_human_airport_truth_line,
    format_human_freshness_line,
    format_human_model_agreement_line,
    format_human_reason_lines,
    format_human_runtime_risk_line,
    format_human_safety_risk_line,
    format_human_status_label,
    format_human_trust_line,
)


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
