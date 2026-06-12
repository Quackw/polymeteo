from __future__ import annotations

from typing import Any, Dict, Optional

from core.telegram_card_primitives import _as_text, _fmt_clock, _to_float
from core.telegram_card_quant_primitives import (
    _boundary_risk_display_line,
    _bucket_probability_line,
    _display_probability_and_edge,
    _exact_bucket_probability,
    _exact_bucket_reliability_line,
    _first_present,
    _fmt_bucket_label,
    _fmt_bucket_label_bold,
    _fmt_card_prob,
    _fmt_card_temp,
    _fmt_card_temp_bold,
    _humanize_token,
    _meaningful_bias,
    _meaningful_gate_status,
    _meaningful_trading_status,
    _regime_memory_line,
    _scenario_center_line,
    _truth_status_display_line,
    _upside_bucket_warning_line,
)
from core.telegram_card_quant_support import (
    _anti_upper_neighbor_guard_line,
    _battle_summary_lines,
    _card_city_header,
    _compact_contract_compat_line,
    _compact_model_risk_line,
    _confidence_contract_compat_line,
    _current_weather_scene_line,
    _herbie_model_voice_line,
    _herbie_risk_filter_line,
    _market_leader_conflict_line,
    _monte_carlo_range_line,
    _monte_carlo_strike_line,
    _money_side_line,
    _physics_profile,
    _physics_taf_brief_lines,
    _raw_metar_touch_line,
    _truncate_card_line,
    _weather_core_pick,
    _weather_description,
)


def _sanity_gate_line(snapshot: Dict[str, Any]) -> str:
    gate = snapshot.get("source_sanity_gate") or {}
    wu = _first_present(snapshot, "wu_current_temp_c", "wu_temp", "temperature_c")
    noaa = _first_present(snapshot, "metar_current_temp_c", "noaa_metar_temp", "temperature_c")
    if gate.get("trade_blocked"):
        status = _meaningful_gate_status(str(gate.get("flag") or "🔴 BLOCKED"), gate_name="source")
    elif gate.get("active"):
        status = "🔴 заблокировано"
    else:
        status = _meaningful_gate_status(str(snapshot.get("sanity_status") or "🟢 PASS"), gate_name="source")
    return f"{status} (NOAA {_fmt_card_temp(noaa)} / WU {_fmt_card_temp(wu)})"


def _temporal_gate_status(snapshot: Dict[str, Any]) -> str:
    if snapshot.get("temporal_status"):
        return str(snapshot["temporal_status"])
    if snapshot.get("temporal_gate_closed") or snapshot.get("temporal_gate_blocked"):
        return "🔴 CLOSED"
    minutes_to_close = _to_float(snapshot.get("minutes_to_close"))
    if minutes_to_close is not None and minutes_to_close < 0:
        return "🔴 CLOSED"
    return "🟢 OPEN"


def _temporal_phase_notice(snapshot: Dict[str, Any], temporal_status: str) -> Optional[str]:
    if not str(temporal_status or "").startswith("🟡"):
        return None
    minutes = _to_float(snapshot.get("sniper_window_opens_in_min"))
    open_time = str(snapshot.get("sniper_window_open_time") or "").strip()
    if minutes is None:
        suffix = f"откроется в {open_time}" if open_time else "откроется позже"
    else:
        suffix = f"откроется через {max(0.0, minutes / 60.0):.1f} ч"
        if open_time:
            suffix += f" ({open_time} местного)"
    return f"[ 🟡 РАНО ДЛЯ ВХОДА: снайперское окно {suffix} ]"


def render_structured_quant_weather_card_compact(snapshot: Dict[str, Any]) -> str:
    local_time = _fmt_clock(snapshot.get("local_time"))
    target_strike = _first_present(snapshot, "target_strike", "next_level_target_c")
    history_matches = _first_present(snapshot, "history_matches", "total_similar_days", "quant_memory_base")
    history_matches_num = _to_float(history_matches)
    market_implied = (
        _fmt_card_prob(snapshot.get("market_implied_prob"))
        if snapshot.get("market_implied_prob") is not None
        else "рынок не найден"
    )
    bot_true_prob, display_edge, _prob_mode = _display_probability_and_edge(
        snapshot,
        target_strike,
        quant_has_base=history_matches_num is not None and history_matches_num > 0,
    )

    pick = _weather_core_pick(snapshot)
    current = _first_present(snapshot, "temperature_c", "live_temp", "current_temp_c")
    day_max = _first_present(snapshot, "wu_daily_max_c", "day_max_c", "market_reference_max_c")
    base = _first_present(snapshot, "projected_tmax", "forecast_max_c", "predicted_max")
    leader_bucket = _to_float(snapshot.get("market_leader_bucket"))
    leader_probability = _to_float(snapshot.get("market_leader_probability"))
    leader_text = (
        f"; лидер {_fmt_bucket_label_bold(leader_bucket)} {_fmt_card_prob(leader_probability)}"
        if leader_bucket is not None and leader_probability is not None
        else ""
    )
    temporal_status = _temporal_gate_status(snapshot)
    temporal_status_display = _meaningful_gate_status(temporal_status, gate_name="time")
    current_scene = _current_weather_scene_line(snapshot).replace("• Сейчас: ", "")
    weather_description = _weather_description(snapshot)
    if weather_description and weather_description != "данные погоды неполные":
        current_scene = f"{weather_description}; {current_scene}"

    lines = [
        _card_city_header(snapshot),
        f"📅 {_as_text(str(_first_present(snapshot, 'target_local_date', 'local_date') or 'дата недоступна'))} · ⏳ {local_time}",
        "",
        "⚡ ВЫВОД",
        _truncate_card_line(
            f"• Погода: {_fmt_bucket_label_bold(pick)}; сейчас {_fmt_card_temp_bold(current)}, max {_fmt_card_temp_bold(day_max)}, база ~{_fmt_card_temp_bold(base)}",
            170,
        ),
        _truncate_card_line(
            f"• Рынок: цель {_fmt_bucket_label_bold(target_strike)} = {_as_text(market_implied)}{leader_text}; наша оценка {_as_text(bot_true_prob)}",
            170,
        ),
        _truncate_card_line(_money_side_line(snapshot, display_edge), 170),
        _truncate_card_line(f"• Сейчас: {current_scene}", 180),
        _compact_contract_compat_line(snapshot),
        _compact_model_risk_line(snapshot, target_strike),
        _truncate_card_line(
            f"• Проверка: {_as_text(temporal_status_display)}; источники: {_sanity_gate_line(snapshot)}",
            170,
        ),
    ]
    phase_notice = _temporal_phase_notice(snapshot, temporal_status)
    if phase_notice:
        lines.insert(1, _truncate_card_line(phase_notice, 170))
    return "\n".join(lines)


def render_structured_quant_weather_card(snapshot: Dict[str, Any]) -> str:
    icao = str(snapshot.get("icao") or "").upper()
    local_time = _fmt_clock(snapshot.get("local_time"))
    temporal_status = _temporal_gate_status(snapshot)
    if temporal_status.startswith("🔴") and snapshot.get("manual_full_card") is not True:
        city_name = str(_first_present(snapshot, "city_name", "city") or icao or "CITY").upper()
        return f"[ 🔴 {_as_text(city_name)}: торговое окно закрыто (местное время {local_time}) ]"

    gate = snapshot.get("source_sanity_gate") or {}
    blocked = bool(gate.get("trade_blocked") or gate.get("active"))

    target_strike = _first_present(snapshot, "target_strike", "next_level_target_c")
    target_strike_display = _first_present(snapshot, "target_strike_display", "target_strike_label")
    if target_strike_display is None:
        target_strike_display = _fmt_card_temp(target_strike)
    quant_prob = _first_present(snapshot, "quant_memory_probability_pct", "quant_prob", "bot_true_prob")
    history_matches = _first_present(snapshot, "history_matches", "total_similar_days", "quant_memory_base")
    history_matches_text = "0" if history_matches is None else str(history_matches)
    history_matches_num = _to_float(history_matches)
    quant_has_base = history_matches_num is not None and history_matches_num > 0
    exact_bucket_prob = _exact_bucket_probability(snapshot, target_strike)
    if quant_has_base and exact_bucket_prob is not None:
        quant_prob_display = f"{_fmt_card_prob(quant_prob)} для ≥{_fmt_bucket_label(target_strike)}"
    else:
        quant_prob_display = _fmt_card_prob(quant_prob) if quant_has_base else "нет похожей базы"
    trading_status = _meaningful_trading_status(
        _first_present(snapshot, "trading_status", "temperature_phase") or "ожидание данных",
        blocked=blocked,
    )
    bias = _meaningful_bias(_first_present(snapshot, "bias", "trading_bias", "day_state_bias") or "ожидание данных")
    confidence = _fmt_card_prob(snapshot.get("confidence"))
    consensus = _humanize_token(_first_present(snapshot, "consensus_string", "airport_consensus_summary", "airport_consensus_status") or "ожидание подтверждения")
    market_implied = _fmt_card_prob(snapshot.get("market_implied_prob")) if snapshot.get("market_implied_prob") is not None else "рынок не найден"
    bot_true_prob, display_edge, prob_mode = _display_probability_and_edge(
        snapshot,
        target_strike,
        quant_has_base=quant_has_base,
    )
    temporal_status_display = _meaningful_gate_status(temporal_status, gate_name="time")
    monte_carlo_range = _monte_carlo_range_line(snapshot)
    monte_carlo_strike = _monte_carlo_strike_line(snapshot, target_strike)
    truth_status_line = _truth_status_display_line(snapshot)
    bucket_probability_line = _bucket_probability_line(snapshot)
    boundary_risk_line = _boundary_risk_display_line(snapshot)
    scenario_center_line = _scenario_center_line(snapshot)
    regime_memory_line = _regime_memory_line(snapshot)
    exact_reliability_line = _exact_bucket_reliability_line(snapshot)
    upside_warning_line = _upside_bucket_warning_line(snapshot, target_strike)
    market_leader_conflict_line = _market_leader_conflict_line(snapshot)
    raw_metar_touch_line = _raw_metar_touch_line(snapshot)
    anti_upper_neighbor_guard_line = _anti_upper_neighbor_guard_line(snapshot)
    herbie_model_voice_line = _herbie_model_voice_line(snapshot)
    herbie_risk_filter_line = _herbie_risk_filter_line(snapshot)
    bot_probability_label = "Наша вероятность бакета" if prob_mode == "exact" else "Наша вероятность"

    lines = [
        _card_city_header(snapshot),
        f"📅 Локальная дата: {_as_text(str(_first_present(snapshot, 'target_local_date', 'local_date') or 'дата недоступна'))}",
        f"⏳ Наблюдение: {local_time} (METAR {_fmt_clock(_first_present(snapshot, 'metar_time', 'metar_time_utc', 'observation_time_utc'))})",
        "",
        *_battle_summary_lines(
            snapshot,
            target_strike=target_strike,
            market_implied=market_implied,
            bot_true_prob=bot_true_prob,
            display_edge=display_edge,
        ),
        "🌦 СЕЙЧАС",
        f"• Сейчас: {_weather_description(snapshot)}; {_current_weather_scene_line(snapshot).replace('• Сейчас: ', '')}",
        _compact_contract_compat_line(snapshot),
        _confidence_contract_compat_line(snapshot),
    ]
    physics = _physics_profile(snapshot)
    if physics and physics != "нейтральный профиль":
        lines.append(f"• Физика: {physics}")
    physics_taf_brief = _physics_taf_brief_lines(snapshot)
    if physics_taf_brief:
        lines.extend(["", "🧪 ФИЗИКА ДНЯ / TAF"])
        lines.extend(f"• {line}" for line in physics_taf_brief)
    if scenario_center_line:
        lines.append(scenario_center_line)
    if truth_status_line:
        lines.append(truth_status_line)
    lines.extend([
        "",
        "🧠 ПАМЯТЬ",
        f"• История: {quant_prob_display} (n={_as_text(history_matches_text)})",
    ])
    if regime_memory_line:
        lines.append(regime_memory_line)
    if exact_reliability_line:
        lines.append(exact_reliability_line)
    if monte_carlo_range:
        lines.append(monte_carlo_range)
    if herbie_model_voice_line:
        lines.append(herbie_model_voice_line)
    if herbie_risk_filter_line:
        lines.append(herbie_risk_filter_line)
    lines.extend([
        "",
        "🎯 ДЕТАЛИ РЫНКА",
    ])
    if bucket_probability_line:
        lines.append(bucket_probability_line)
    if raw_metar_touch_line:
        lines.append(raw_metar_touch_line)
    if market_leader_conflict_line:
        lines.append(market_leader_conflict_line)
    if anti_upper_neighbor_guard_line:
        lines.append(anti_upper_neighbor_guard_line)
    if upside_warning_line:
        lines.append(upside_warning_line)
    if boundary_risk_line:
        lines.append(boundary_risk_line)
    if monte_carlo_strike:
        lines.append(monte_carlo_strike)
    lines.extend([
        f"• 🎯 Преимущество: {display_edge}",
        "",
        "✅ ПРОВЕРКИ",
        f"• Статус: {trading_status}; направление: {_as_text(bias)}; уверенность {confidence}",
        f"• Время: {_as_text(temporal_status_display)}; источники: {_sanity_gate_line(snapshot)}",
    ])
    phase_notice = _temporal_phase_notice(snapshot, temporal_status)
    if phase_notice:
        lines.insert(1, phase_notice)
    return "\n".join(lines)
