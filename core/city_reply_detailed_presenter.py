# ARCH_TAG: parked
# ARCH_ROLE: legacy detailed presenter for city_reply outputs; retained only as helper/research code.

from typing import Any, Dict, Iterable, Optional, Tuple

from core.card_renderers import render_station_current_lines, render_station_forecast_intro_lines
from core.city_reply_context import (
    CityReplyContextContract,
    HistoryContext,
    MarketContext,
)
from core.city_reply_payload import (
    CityDetailedPresentationPayload,
    CityReplyPresentationPayload,
)
from core.city_reply_semantic_adapter import (
    CityReplySemanticBlocks,
    build_city_reply_semantic_blocks,
)
from core.text_formatters import format_human_airport_truth_line, format_models_line


def build_station_detailed_current_section(
    *,
    observed_time_utc: Optional[str],
    age_suffix: str,
    airport_truth_line: Optional[str],
    temperature_sources_line: Optional[str],
    conditions_line: str,
    spread_line: Optional[str],
    satellite_line: Optional[str] = None,
    detailed: bool,
    pws_temp: Optional[float] = None,
    current_temp: Optional[float] = None,
    pws_id: str = "PWS",
    current_precip: Optional[float] = None,
    precip_prob: Optional[float] = None,
    precip_sum: Optional[float] = None,
    pressure_change: Optional[float] = None,
    inversion_temp: Optional[float] = None,
    inversion_penalty: Optional[float] = None,
    fog_desc: Optional[str] = None,
    cape_risk: Optional[str] = None,
    cape_desc: Optional[str] = None,
    cloud_type: Optional[str] = None,
    cloud_desc: Optional[str] = None,
    sea_breeze_risk: Optional[str] = None,
    sea_breeze_desc: Optional[str] = None,
    ) -> Tuple[list[str], list[str]]:
    airport_truth_line = format_human_airport_truth_line(airport_truth_line)
    current_block_lines = render_station_current_lines(
        observed_time_utc,
        age_suffix,
        airport_truth_line,
        temperature_sources_line,
        conditions_line,
        spread_line,
        satellite_line=satellite_line,
    )
    current_extra_lines = []

    if (
        detailed
        and pws_temp is not None
        and current_temp is not None
        and abs(pws_temp - current_temp) >= 0.5
    ):
        current_extra_lines.append(
            f"  📡 PWS {pws_id}: <b>{pws_temp:.1f}°C</b> (Δ{pws_temp-current_temp:+.1f}°C)"
        )

    if current_precip is not None and current_precip > 0:
        current_extra_lines.append(f"  🌧 <b>Осадки сейчас: {current_precip:.1f} мм/ч</b>")
    elif detailed and precip_prob is not None and precip_prob >= 30:
        sum_str = f", {precip_sum:.1f} мм" if precip_sum else ""
        current_extra_lines.append(f"  🌧 Осадки сегодня: вероятность <b>{precip_prob:.0f}%</b>{sum_str}")

    if detailed and pressure_change is not None and abs(pressure_change) >= 1.5:
        emoji = "📉" if pressure_change < 0 else "📈"
        direction = "падает" if pressure_change < 0 else "растёт"
        current_extra_lines.append(f"  {emoji} Давление резко {direction}: Δ{pressure_change:+.1f} hPa")

    if detailed and inversion_temp is not None and inversion_penalty is not None:
        current_extra_lines.append(
            f"  ⚠️ <b>ИНВЕРСИЯ</b> T850={inversion_temp:.1f}°C → потолок прогрева (-{abs(inversion_penalty):.1f}°C)"
        )

    if detailed and fog_desc:
        current_extra_lines.append(f"  {fog_desc}")

    if detailed and cape_risk and "ВЫСОКИЙ" in cape_risk and cape_desc:
        current_extra_lines.append(f"  ⚡ <b>CAPE {cape_risk}</b>: {cape_desc}")

    if detailed and cloud_type and "Stratus" in cloud_type and cloud_desc:
        current_extra_lines.append(f"  {cloud_desc}")

    if sea_breeze_risk and (detailed or "ВЫСОКИЙ" in str(sea_breeze_risk)) and sea_breeze_desc:
        current_extra_lines.append(f"  🌊 <b>Морской бриз {sea_breeze_risk}</b>: {sea_breeze_desc}")

    return current_block_lines, current_extra_lines

def build_station_detailed_forecast_section(
    *,
    local_date_str: str,
    method: str,
    hours_to_peak,
    past_peak_flag: bool,
    forecast_value,
    outcome: str,
    confidence: int,
    peak_lock_reason: Optional[str] = None,
    peak_locked: bool = False,
    detailed: bool,
    reliable_forecast: Optional[float] = None,
    model_parts: Optional[Dict[str, float]] = None,
    rain_penalty: float = 0.0,
    precip_label: Optional[str] = None,
    ts_label: Optional[str] = None,
    ts_penalty: float = 0.0,
    visibility_penalty: float = 0.0,
    taf_tx: Optional[float] = None,
    taf_timeline_lines: Optional[Iterable[str]] = None,
    safety_lines: Optional[Iterable[str]] = None,
    market_alignment_line: Optional[str] = None,
    base_upside: float = 0.0,
    aggressive_upside: float = 0.0,
    aggressive_ceiling: Optional[float] = None,
    context: Optional[CityReplyContextContract] = None,
    semantic_blocks: Optional[CityReplySemanticBlocks] = None,
) -> Tuple[list[str], list[str]]:
    forecast_block_lines = render_station_forecast_intro_lines(
        local_date_str,
        method,
        hours_to_peak,
        past_peak_flag,
        forecast_value,
        outcome,
        confidence,
        peak_lock_reason=peak_lock_reason,
    )
    forecast_extra_lines = []

    if (
        method == "ACTUAL_MAX"
        and reliable_forecast is not None
        and forecast_value is not None
        and forecast_value > reliable_forecast + 0.5
    ):
        forecast_extra_lines.append(
            f"  ⚠️ Модели давали {reliable_forecast:.1f}°C — реальность выше на {forecast_value - reliable_forecast:.1f}°C"
        )

    if detailed:
        forecast_extra_lines.append("  📈 <b>Потенциал до конца дня</b>")
        if past_peak_flag or peak_locked:
            forecast_extra_lines.append("  • День уже близок к финальному максимуму — сильный добор сверху маловероятен.")
        else:
            if base_upside < 0.3:
                forecast_extra_lines.append("  • Базовый сценарий: день уже почти выбрал свой максимум.")
            else:
                forecast_extra_lines.append(
                    f"  • Базовый сценарий: реально ещё добрать <b>+{base_upside:.1f}°C</b> (до ~{forecast_value:.1f}°C)."
                )

            if (
                aggressive_ceiling is not None
                and forecast_value is not None
                and aggressive_upside >= base_upside + 0.7
            ):
                forecast_extra_lines.append(
                    f"  • Верхний риск-сценарий: до <b>{aggressive_ceiling:.1f}°C</b> при более сильном прогреве. Это не основной прогноз дня."
                )

    models_line = format_models_line(model_parts or {})
    if models_line:
        forecast_extra_lines.append(f"  {models_line}")

    if detailed:
        if rain_penalty < -0.5:
            forecast_extra_lines.append(
                f"  🌧 {(precip_label or 'Осадки').capitalize()} -{abs(rain_penalty):.1f}°C к прогнозу"
            )
        if ts_label:
            forecast_extra_lines.append(f"  ⛈ Гроза в TAF -{abs(ts_penalty):.1f}°C")
        if visibility_penalty < -0.5:
            forecast_extra_lines.append(f"  🌫 Туман -{abs(visibility_penalty):.1f}°C")

    if taf_tx is not None and forecast_value is not None:
        diff_taf = forecast_value - taf_tx
        taf_mark = "✅" if abs(diff_taf) <= 1 else f"⚠️ расходимся на {abs(diff_taf):.1f}°C"
        forecast_extra_lines.append(f"  📋 TAF TX={taf_tx}°C {taf_mark}")

    if detailed:
        for taf_line in list(taf_timeline_lines or [])[:2]:
            if "явных опасных изменений" not in taf_line:
                forecast_extra_lines.append(f"  {taf_line}")

        for safety_line in (
            (semantic_blocks.detailed_safety_lines if semantic_blocks else None)
            or (context.safety_context.safety_lines if context else None)
            or safety_lines
            or []
        ):
            forecast_extra_lines.append(f"  {safety_line}")

    market_alignment = (
        semantic_blocks.market_alignment_line
        if semantic_blocks and semantic_blocks.market_alignment_line
        else (
            context.market_context.market_alignment_line
            if context and context.market_context.market_alignment_line
            else market_alignment_line
        )
    )
    if market_alignment:
        forecast_extra_lines.append(f"  {market_alignment}")

    return forecast_block_lines, forecast_extra_lines


def build_station_detailed_history_footer(
    *,
    history_context: HistoryContext,
) -> Tuple[list[str], list[str]]:
    yesterday_lines = []
    last_stat = history_context.last_stat
    if last_stat:
        pred_max = last_stat.get("predicted_max")
        real_max = last_stat.get("real_max")
        error = last_stat.get("error")
        if pred_max is not None and real_max is not None and error is not None:
            acc_e = "✅" if abs(error) <= 0.5 else "⚠️" if abs(error) <= 1.5 else "❌"
            error_str = f"{error:+.1f}°C"
            yesterday_lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
            yesterday_lines.append(
                f"📊 Вчера: прогноз <b>{pred_max:.1f}</b> → факт <b>{real_max:.1f}°C</b> (ошибка {error_str}) {acc_e}"
            )
            for expl in list(history_context.yesterday_explanations or [])[:2]:
                yesterday_lines.append(f"  {expl}")
    else:
        yesterday_lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        yesterday_lines.append("📊 Вчера: ⏳ данные накапливаются")

    footer_lines = []
    if history_context.resolution_note:
        footer_lines.append(f"\n{history_context.resolution_note}")
    if history_context.source_url:
        footer_lines.append(f"🔗 {history_context.source_url}")
    return yesterday_lines, footer_lines


def build_station_detailed_expert_fragment(
    *,
    semantic_blocks: Optional[CityReplySemanticBlocks] = None,
) -> list[str]:
    if not semantic_blocks:
        return []
    return [line for line in (semantic_blocks.detailed_expert_lines or []) if line]


def build_station_detailed_opportunity_fragment(
    *,
    market_context: MarketContext,
    detailed: bool,
    format_market_opportunity_lines_fn,
) -> list[str]:
    if not format_market_opportunity_lines_fn:
        return []
    return [
        line
        for line in (
            format_market_opportunity_lines_fn(
                market_context.market_opportunity_info,
                detailed=detailed,
            )
            or []
        )
        if line
    ]


def build_city_reply_detailed_presentation_payload(
    *,
    base_payload: CityReplyPresentationPayload,
    context: CityReplyContextContract,
    current_block_lines,
    current_extra_lines=None,
    forecast_block_lines=None,
    forecast_extra_lines=None,
    detailed: bool = True,
    format_market_opportunity_lines_fn=None,
    semantic_blocks: Optional[CityReplySemanticBlocks] = None,
) -> CityDetailedPresentationPayload:
    semantic_blocks = semantic_blocks or build_city_reply_semantic_blocks(context=context)
    trust_lines = [base_payload.trust_label, base_payload.freshness_label]
    model_agreement_line = base_payload.metadata.get("model_agreement_line")
    if model_agreement_line:
        trust_lines.append(model_agreement_line)

    expert_lines = build_station_detailed_expert_fragment(
        semantic_blocks=semantic_blocks,
    )
    opportunity_lines = build_station_detailed_opportunity_fragment(
        market_context=context.market_context,
        detailed=detailed,
        format_market_opportunity_lines_fn=format_market_opportunity_lines_fn,
    )
    yesterday_lines, footer_lines = build_station_detailed_history_footer(
        history_context=context.history_context,
    )

    decision_meta_lines = []
    best_signal_snapshot = context.market_context.best_signal_snapshot
    if best_signal_snapshot and best_signal_snapshot.get("decision") in ("BUY", "WAIT", "REDUCE"):
        signal_parts = [best_signal_snapshot["decision"]]
        if best_signal_snapshot.get("contract_label"):
            signal_parts.append(best_signal_snapshot["contract_label"])
        if best_signal_snapshot.get("timestamp_utc"):
            signal_parts.append(f"{best_signal_snapshot['timestamp_utc']} UTC")
        if best_signal_snapshot.get("edge_pct") is not None:
            signal_parts.append(f"edge {int(round(float(best_signal_snapshot['edge_pct']) * 100)):+d}%")
        decision_meta_lines.append(f"🧠 Лучший сигнал дня: <b>{' | '.join(signal_parts)}</b>")
        if best_signal_snapshot.get("decision_reason"):
            decision_meta_lines.append(f"   {best_signal_snapshot['decision_reason']}")

    timeline = context.market_context.decision_timeline or []
    if len(timeline) >= 2:
        short_timeline = []
        for entry in timeline[-3:]:
            point = f"{entry.get('timestamp_utc') or '--'} {entry.get('decision') or '?'}"
            if entry.get("contract_label"):
                point += f" {entry['contract_label']}"
            short_timeline.append(point)
        if short_timeline:
            decision_meta_lines.append(f"🕘 Последние смены мнения: <b>{'  →  '.join(short_timeline)}</b>")

    return CityDetailedPresentationPayload(
        base_payload=base_payload,
        current_block_lines=[line for line in (current_block_lines or []) if line],
        current_extra_lines=[line for line in (current_extra_lines or []) if line],
        forecast_block_lines=[line for line in (forecast_block_lines or []) if line],
        forecast_extra_lines=[line for line in (forecast_extra_lines or []) if line],
        key_signal_lines=list(semantic_blocks.detailed_key_signal_lines or base_payload.detailed_lines or []),
        trust_lines=trust_lines,
        expert_lines=[line for line in (expert_lines or []) if line],
        opportunity_lines=[line for line in (opportunity_lines or []) if line],
        decision_meta_lines=decision_meta_lines,
        yesterday_lines=[line for line in (yesterday_lines or []) if line],
        footer_lines=[line for line in (footer_lines or []) if line],
    )
