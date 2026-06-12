from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: Card Narrator for canonical user-facing Telegram weather cards in the live contour.

import copy
import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core.telegram_card_primitives import (
    _as_text,
    _clock_to_hours,
    _cloud_base_ft_from_sky,
    _cloud_meaning,
    _confidence_meaning,
    _dew_gap_meaning,
    _display_city_name,
    _fmt_clock,
    _fmt_delta,
    _fmt_hpa,
    _fmt_pct,
    _fmt_temp,
    _fmt_visibility,
    _fmt_wind_dir,
    _has_precip_signal,
    _humidity_meaning,
    _pressure_meaning,
    _precip_meaning,
    _sentence_start,
    _sky_label,
    _sun_meaning,
    _sun_value,
    _temp_feel,
    _temperature_meaning,
    _to_float,
    _to_int,
    _trend_meaning,
    _wind_meaning,
)
from core.telegram_card_scenario_primitives import _temperature_gap_to_ceiling
from core.telegram_card_scenario import (
    _confidence_band_label,
    build_canonical_scenario,
)
from core.telegram_card_standard_hints import (
    build_historical_hint,
    build_model_signal_line,
    build_range_hint_line,
    build_reasoning_line,
    historical_hint_visible,
    model_signal_visible,
    range_hint_visible,
)
from core.telegram_card_standard_render import render_standard_card_from_card
from core.telegram_card_quant_primitives import (
    _bold_temperature_text,
    _boundary_risk_display_line,
    _bucket_probability_line,
    _display_probability_and_edge,
    _exact_bucket_probability,
    _exact_bucket_reliability_line,
    _first_present,
    _fmt_bucket_label,
    _fmt_bucket_label_bold,
    _fmt_card_edge,
    _fmt_card_prob,
    _fmt_card_temp,
    _fmt_card_temp_bold,
    _fmt_card_units,
    _fmt_card_usd,
    _humanize_token,
    _meaningful_bias,
    _meaningful_gate_status,
    _meaningful_grade,
    _meaningful_rr_status,
    _meaningful_trading_status,
    _regime_memory_line,
    _scenario_center_line,
    _truth_status_display_line,
    _upside_bucket_warning_line,
)
from core.telegram_card_quant_support import (
    _anchor_source_label,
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
    _open_meteo_anchor_line,
    _physics_profile,
    _physics_taf_brief_lines,
    _raw_metar_touch_line,
    _truncate_card_line,
    _weather_core_pick,
    _weather_description,
)
from core.telegram_card_quant_render import (
    render_structured_quant_weather_card,
    render_structured_quant_weather_card_compact,
)
from core.telegram_card_standard_fields import (
    _build_cloud_field_simple,
    _build_dew_gap_field_simple,
    _build_humidity_field_simple,
    _build_precip_field_simple,
    _build_settlement_field_simple,
    _build_sun_field_simple,
    _build_temperature_field_simple,
    _build_wind_field_simple,
    _field,
)
from core.telegram_card_standard_assembly import (
    _build_market_reference_context,
)
from forecast.project_scene_markers import build_today_scene_marker
from core.telegram_card_contract import (
    get_example_weather_card_snapshots,
    get_telegram_weather_card_schema_json,
)
from forecast.project_weather_scene_narrative import build_weather_scene_narrative


def _format_offset(offset_value: Any) -> str:
    offset = _to_float(offset_value)
    if offset is None:
        return "UTC"
    if abs(offset - round(offset)) < 0.01:
        return f"UTC{int(round(offset)):+d}"
    return f"UTC{offset:+.1f}"


def _format_time_to_close(snapshot: Dict[str, Any]) -> str:
    close_minutes = _to_float(snapshot.get("minutes_to_close"))
    close_hours = _to_float(snapshot.get("hours_to_close"))
    if close_minutes is None and close_hours is not None:
        close_minutes = round(close_hours * 60)
    if close_minutes is not None:
        total = max(0, int(round(close_minutes)))
        h_left = total // 60
        m_left = total % 60
        return f"⏰ До закрытия: {h_left}ч {m_left}мин"
    close_str = str(snapshot.get("close_str") or "").strip()
    if close_str:
        return close_str.replace("<b>", "").replace("</b>", "")
    return "⏰ До закрытия: —"


def _metar_utc_clock_to_local(value: Any, utc_offset: Any) -> str:
    text = str(value or "").strip().upper()
    if not text:
        return ""
    cleaned = text.replace("Z", "").replace(":", "")
    if len(cleaned) < 4 or not cleaned[:4].isdigit():
        return ""
    offset = _to_int(utc_offset) or 0
    hour = (int(cleaned[:2]) + offset) % 24
    minute = int(cleaned[2:4])
    return f"{hour:02d}:{minute:02d}"


def _format_observation_line(snapshot: Dict[str, Any]) -> str:
    obs_utc = str(
        snapshot.get("observation_time_utc")
        or snapshot.get("metar_time_utc")
        or ""
    ).strip()
    age = _to_float(snapshot.get("observation_age_min") or snapshot.get("metar_age_min"))
    if not obs_utc and age is None:
        return ""

    local_obs = _metar_utc_clock_to_local(obs_utc, snapshot.get("utc_offset"))
    if local_obs:
        detail_parts = []
        if obs_utc:
            detail_parts.append(f"METAR {obs_utc.upper()}")
        if age is not None:
            detail_parts.append(f"{int(round(age))}м назад")
        detail = f" ({', '.join(detail_parts)})" if detail_parts else ""
        return f"🛰️ Наблюдение: {local_obs} местное{detail}"

    parts: List[str] = []
    if local_obs:
        parts.append(f"{local_obs} местное")
    if obs_utc:
        parts.append(f"METAR {obs_utc.upper()}")
    if age is not None:
        parts.append(f"{int(round(age))}м назад")
    return "🛰️ Наблюдение: " + ", ".join(parts) if parts else ""


def _build_header_lines(snapshot: Dict[str, Any]) -> List[str]:
    sunrise = _fmt_clock(snapshot.get("sunrise"))
    sunset = _fmt_clock(snapshot.get("sunset"))
    solar_peak = _fmt_clock(snapshot.get("solar_peak"))
    sun_parts: List[str] = []
    if sunrise != "—":
        sun_parts.append(f"🌅 рассвет {sunrise}")
    if sunset != "—":
        sun_parts.append(f"🌇 закат {sunset}")
    if solar_peak != "—":
        sun_parts.append(f"☀️ пик солнца {solar_peak}")
    lines = [
        (
            f"🕐 Твоё: {_fmt_clock(snapshot.get('user_time'))} | "
            f"Местное: {_fmt_clock(snapshot.get('local_time'))} "
            f"({_format_offset(snapshot.get('utc_offset'))}) | "
            f"{_format_time_to_close(snapshot)}"
        ),
        ("☀️ " + " | ".join(sun_parts)) if sun_parts else "☀️ Дневной ход солнца: данные уточняются",
    ]
    observation_line = _format_observation_line(snapshot)
    if observation_line:
        lines.append(observation_line)
    return lines

def _format_pressure_value(snapshot: Dict[str, Any]) -> str:
    pressure = _fmt_hpa(snapshot.get("pressure_hpa"))
    change = _to_float(snapshot.get("pressure_change_hpa_3h"))
    if pressure == "—":
        return "данных недостаточно"
    if change is not None:
        return f"{pressure}, {_fmt_delta(change, ' hPa')}"
    return pressure

def _format_trend_value(snapshot: Dict[str, Any]) -> str:
    t1 = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    t3 = _to_float(snapshot.get("temperature_trend_3h_c_per_h"))
    parts: List[str] = []
    if t1 is not None:
        parts.append(f"{_fmt_delta(t1, '°C/ч')} за 1ч")
    if t3 is not None:
        parts.append(f"{_fmt_delta(t3, '°C/ч')} за 3ч")
    if not parts:
        return "данных недостаточно"
    return " | ".join(parts)


def _clean_confidence_reason(reason: Any, *, band: str) -> str:
    text = str(reason or "").strip()
    for prefix in (
        "Надёжность высокая:",
        "Надежность высокая:",
        "Надёжность выше:",
        "Надежность выше:",
        "Надёжность рабочая:",
        "Надежность рабочая:",
        "Надёжность средняя:",
        "Надежность средняя:",
        "Надёжность ограниченная:",
        "Надежность ограниченная:",
        "Надёжность ниже:",
        "Надежность ниже:",
    ):
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    text = text.rstrip(".")
    if text:
        return _sentence_start(text)
    if band == "high":
        return "Источники и локальный сценарий в целом согласованы"
    if band == "medium":
        return "Сценарий читается спокойно, но не без оговорок"
    return "Сценарий пока хрупкий и просит свежего подтверждения"


def _confidence_field_meaning(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    notes = list(scenario.get("confidence_notes") or [])
    diagnostics = scenario.get("support_diagnostics") or {}
    model_summary = diagnostics.get("model_summary") or {}

    if truth_mode == "source_mismatch":
        parts = ["Источники по максимуму сейчас расходятся."]
    elif scenario.get("max_consistency_state") == "mismatch":
        parts = ["Живой ход и записанный максимум пока не стыкуются."]
    elif truth_mode in {"proxy_only", "pending_confirmation"}:
        parts = ["Рыночный источник максимум ещё не подтвердил этот уровень."]
    elif scenario["confidence_band"] == "high":
        parts = ["Сигналы в целом сходятся, сценарий читается чисто."]
    elif scenario["confidence_band"] == "medium":
        parts = ["Сценарий в целом понятен, но без полного запаса по подтверждениям."]
    else:
        parts = ["Сценарий пока хрупкий, без лишнего запаса по данным."]

    if "model_divergence_notable" in notes:
        parts.append("Модели заметно расходятся.")
    elif "model_divergence_slight" in notes:
        parts.append("У моделей есть небольшой разброс.")
    elif "range_hint_tension" in notes:
        parts.append("Поддерживающие сигналы не дают чистого усиления.")
    elif "range_hint_soft_tension" in notes:
        parts.append("Диапазон дня пока не усиливает вывод.")
    elif "sensor_caution" in notes:
        parts.append("Локальная опора по станции не идеально чистая.")
    elif "mixed_day_structure" in notes:
        parts.append("Фон дня остаётся смешанным.")
    elif not parts:
        parts.append(_clean_confidence_reason(snapshot.get("confidence_reason"), band=scenario["confidence_band"]))

    deduped: List[str] = []
    seen = set()
    for part in parts:
        cleaned = _sentence_start(str(part or "").strip().rstrip(".")) + "."
        key = cleaned.casefold()
        if not cleaned or key in seen:
            continue
        seen.add(key)
        deduped.append(cleaned)
    return " ".join(deduped[:2]).strip()


def _trend_meaning_from_scenario(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    t1 = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    t3 = _to_float(snapshot.get("temperature_trend_3h_c_per_h"))
    if t1 is None and t3 is None:
        return "темп пока не подтверждён"
    focus = t1 if t1 is not None else t3
    if scenario.get("max_consistency_state") == "mismatch":
        if focus is not None and focus > 0.2:
            return "локальный ход есть, но максимум пока лучше читать осторожно"
        return "темп сам по себе не даёт чистого вывода по максимуму"
    if scenario["post_peak_flag"]:
        return "локальный недавний ход был, но день уже ушёл в closeout"
    if scenario["near_cap_flag"]:
        if focus is not None and focus > 0.2:
            return "локальный недавний рост был, но дальше всё зависит от нового импульса"
        return "нового разгона уже почти не видно"
    if focus is None:
        return "темп пока не подтверждён"
    if focus >= 1.2:
        return "локальный темп сильный, но его ещё должен подтвердить следующий апдейт"
    if focus >= 0.5:
        return "ход температуры подтверждается"
    if focus >= 0.1:
        return "рост есть, но без ускорения"
    if focus > -0.3:
        return "ход почти плоский"
    return "станция уже перестала греться"


def _truth_symbol(scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    if truth_mode == "market_confirmed":
        return "✅"
    if truth_mode == "pending_confirmation":
        return "🔒"
    if truth_mode == "source_mismatch":
        return "⛔"
    if truth_mode == "proxy_only":
        return "🟦"
    if scenario.get("growth_state") == "working":
        return "🔥"
    return ""


def _should_show_forecast_max_arrow(
    snapshot: Dict[str, Any],
    scenario: Dict[str, Any],
    *,
    anchor_max: Optional[float],
    forecast_max: Optional[float],
) -> bool:
    if anchor_max is None or forecast_max is None:
        return False
    forecast_gap = float(forecast_max) - float(anchor_max)
    if forecast_gap < 0.8:
        return False
    if scenario.get("post_peak_flag"):
        return False

    growth_state = str(scenario.get("growth_state") or "")
    confidence_band = str(scenario.get("confidence_band") or "")
    phase = str(snapshot.get("temperature_phase") or "")
    hours_to_peak = _to_float(snapshot.get("hours_to_peak"))
    conflict_flags = {str(flag) for flag in (snapshot.get("source_conflict_flags") or [])}

    if phase in {"near_peak", "past_peak", "closing_day"} and growth_state != "working":
        return False
    if hours_to_peak is not None and hours_to_peak <= 1.2 and growth_state != "working":
        return False
    if growth_state in {"flat", "suppressed", "uncertain", "near_cap", "post_peak"}:
        return False
    if growth_state in {"mixed", "possible"} and forecast_gap > 1.4:
        return False
    if confidence_band == "low":
        return False
    if (
        conflict_flags
        & {
            "pws_metar_divergence",
            "consensus_local_hotspot",
            "consensus_local_bias_detected",
            "consensus_mixed",
            "nowcast_conflict",
        }
        and growth_state != "working"
    ):
        return False
    return True


def _forecast_ceiling_hidden_meaning(
    *,
    forecast_max: Optional[float],
    anchor_max: Optional[float],
    confirmed: bool,
) -> Optional[str]:
    if forecast_max is None or anchor_max is None or (float(forecast_max) - float(anchor_max)) < 0.8:
        return None
    prefix = "текущий максимум уже подтверждён" if confirmed else "текущая вершина уже есть"
    return f"{prefix}; модельный верх {_fmt_temp(forecast_max)} пока не подтверждён текущим ходом дня"


def _market_anchor_max(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Optional[float]:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    if truth_mode == "market_confirmed":
        return (
            _to_float(snapshot.get("market_reference_max_c"))
            or _to_float(snapshot.get("temperature_truth_max_c"))
            or _to_float(snapshot.get("day_max_c"))
        )
    if truth_mode == "source_mismatch":
        return _to_float(snapshot.get("market_reference_max_c")) or _to_float(snapshot.get("day_max_c"))
    return _to_float(snapshot.get("day_max_c")) or _to_float(snapshot.get("temperature_c"))


def _plain_ceiling_for_live_path(
    snapshot: Dict[str, Any],
    scenario: Dict[str, Any],
    *,
    anchor_max: Optional[float],
    forecast_max: Optional[float],
) -> Optional[float]:
    if anchor_max is None:
        return None

    growth_state = str(scenario.get("growth_state") or "")
    base_upside = max(0.0, _to_float(snapshot.get("base_upside_c")) or 0.0)
    truth_mode = str(scenario.get("market_truth_mode") or "")

    if truth_mode == "source_mismatch" or scenario.get("post_peak_flag"):
        cap = anchor_max
    elif growth_state == "working":
        if _should_show_forecast_max_arrow(
            snapshot,
            scenario,
            anchor_max=anchor_max,
            forecast_max=forecast_max,
        ):
            cap = forecast_max if forecast_max is not None else anchor_max + max(base_upside, 0.8)
        else:
            cap = anchor_max + max(min(base_upside, 1.4), 0.8)
    elif growth_state in {"mixed", "possible"}:
        cap = anchor_max + max(min(base_upside, 1.0), 0.5)
    elif growth_state == "near_cap" or scenario.get("near_cap_flag"):
        cap = anchor_max + max(min(base_upside, 0.7), 0.3)
    elif growth_state == "suppressed":
        cap = anchor_max + max(min(base_upside, 0.6), 0.2)
    else:
        cap = anchor_max + min(base_upside, 0.4)

    if forecast_max is not None:
        cap = min(cap, forecast_max)
    return max(anchor_max, cap)


def _plain_temp_range(low: Optional[float], high: Optional[float]) -> str:
    if low is None and high is None:
        return "неясно"
    if low is None:
        return f"до {_fmt_temp(high)}"
    if high is None:
        return f"около {_fmt_temp(low)}"
    low_value = min(float(low), float(high))
    high_value = max(float(low), float(high))
    if high_value - low_value < 0.45:
        return f"около {int(round(high_value))}°C"
    low_bucket = int(math.floor(low_value))
    high_bucket = int(math.floor(high_value))
    if high_value - high_bucket >= 0.45:
        high_bucket += 1
    if high_bucket <= low_bucket:
        return f"около {low_bucket}°C"
    return f"{low_bucket}–{high_bucket}°C"


def _upper_risk_band(likely_high: Optional[float], forecast_max: Optional[float]) -> str:
    if likely_high is None or forecast_max is None or forecast_max - likely_high < 0.8:
        return ""
    start = int(math.floor(likely_high)) + 1
    end = int(math.floor(forecast_max))
    if end < start:
        return _fmt_temp(forecast_max)
    if start == end:
        return f"{start}°C"
    return f"{start}–{end}°C"


def _build_plain_temperature_outlook(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    current = _to_float(snapshot.get("temperature_c"))
    day_max = _to_float(snapshot.get("day_max_c"))
    forecast_max = _to_float(snapshot.get("forecast_max_c"))
    anchor = _market_anchor_max(snapshot, scenario)
    likely_high = _plain_ceiling_for_live_path(
        snapshot,
        scenario,
        anchor_max=anchor,
        forecast_max=forecast_max,
    )
    truth_mode = str(scenario.get("market_truth_mode") or "")

    parts: List[str] = []
    if current is not None:
        parts.append(f"сейчас {_fmt_temp(current)}")
    if day_max is not None:
        parts.append(f"максимум уже {_fmt_temp(day_max)}")
    if not parts:
        return "🌡️ Простыми словами: температура и максимум пока не подтверждены."

    if truth_mode == "source_mismatch":
        market = _to_float(snapshot.get("market_reference_max_c"))
        market_text = f", рыночная опора {_fmt_temp(market)}" if market is not None else ""
        return (
            f"🌡️ Простыми словами: {', '.join(parts)}{market_text}. "
            "Источники спорят, поэтому верх не считаем чистым фактом."
        )

    base_text = _plain_temp_range(anchor, likely_high)
    sentence = f"🌡️ Простыми словами: {', '.join(parts)}. Ожидание по текущему ходу: {base_text}"

    next_level = _to_float(snapshot.get("next_level_target_c"))
    next_level_needs_update = (
        next_level is not None
        and likely_high is not None
        and next_level > likely_high + 0.45
        and str(scenario.get("growth_state") or "") != "working"
    )
    if next_level_needs_update:
        sentence += f"; для {_fmt_temp(next_level)} нужно новое тёплое наблюдение"

    risk_floor = likely_high
    if next_level_needs_update and next_level is not None:
        risk_floor = max(risk_floor or next_level, next_level)
    upper_risk = _upper_risk_band(risk_floor, forecast_max)
    if upper_risk:
        sentence += f"; {upper_risk} — верхний риск, не основной сценарий"
    elif str(scenario.get("growth_state") or "") == "working" and forecast_max is not None:
        sentence += f"; {_fmt_temp(forecast_max)} остаётся рабочей целью"

    return sentence + "."


def _build_user_takeaway(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    conclusion = str(scenario.get("conclusion") or "")
    truth_mode = str(scenario.get("market_truth_mode") or "")
    growth = str(scenario.get("growth_state") or "")

    if truth_mode == "source_mismatch":
        return "источники спорят, поэтому верх не считаем подтверждённым."
    if conclusion == "Температура будет расти.":
        return "день ещё живой и может добрать, но следующий тёплый апдейт должен это подтвердить."
    if conclusion == "Температура может слегка добрать, но сильного роста не видно.":
        return "день ещё может чуть добрать, но сильный рывок сейчас не основной сценарий."
    if growth == "post_peak":
        return "день выдыхается: пик, похоже, уже позади, дальше скорее удержание."
    return "день стоит тяжело: сильного роста сейчас не видно, верхние уровни нужно подтверждать заново."


def _build_growth_condition_line(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    growth = str(scenario.get("growth_state") or "")
    next_level = _to_float(snapshot.get("next_level_target_c"))
    main_limit = str(scenario.get("main_limit") or "").strip()

    if truth_mode == "source_mismatch":
        return "сначала нужно, чтобы аэропорт и рыночная опора перестали расходиться."
    if growth == "working":
        if next_level is not None:
            return f"следующее наблюдение должно подтвердить движение к {_fmt_temp(next_level)}."
        return "следующее наблюдение должно подтвердить, что рост продолжается."
    if scenario.get("post_peak_flag"):
        return "для нового максимума нужен неожиданный поздний тёплый апдейт."
    if next_level is not None:
        return f"смотрим на ближайшее наблюдение: если оно не поднимет максимум к {_fmt_temp(next_level)}, верх остаётся риском, а не базой."
    if main_limit and "не видно" not in main_limit:
        return f"должен ослабнуть главный тормоз: {main_limit}."
    return "нужно увидеть новый тёплый апдейт, иначе текущий максимум остаётся базой."

def _build_max_field_simple(
    snapshot: Dict[str, Any],
    scenario: Dict[str, Any],
    market_reference: Optional[Dict[str, str]],
    truth_note: Optional[Dict[str, str]],
) -> Dict[str, str]:
    proxy_max = _to_float(snapshot.get("day_max_c"))
    forecast_max = _to_float(snapshot.get("forecast_max_c"))
    market_max = _to_float(snapshot.get("market_reference_max_c"))
    truth_mode = str(scenario.get("market_truth_mode") or "not_applicable")
    truth_symbol = _truth_symbol(scenario)

    if truth_mode == "source_mismatch":
        value = f"📍 {_fmt_temp(proxy_max)}"
        if market_max is not None:
            value += f" | 🧭 {_fmt_temp(market_max)}"
        meaning = f"{truth_symbol} источники расходятся; максимум не считаем подтверждённым"
        return _field("Максимум дня", value, meaning)

    if truth_mode == "market_confirmed":
        confirmed_max = market_max if market_max is not None else _to_float(snapshot.get("temperature_truth_max_c"))
        value = f"{truth_symbol} {_fmt_temp(confirmed_max)}"
        if (
            _should_show_forecast_max_arrow(
                snapshot,
                scenario,
                anchor_max=confirmed_max,
                forecast_max=forecast_max,
            )
        ):
            value += f" ➜ {_fmt_temp(forecast_max)}"
            meaning = "текущий максимум подтверждён; верх выше остаётся прогнозным рабочим сценарием"
        else:
            meaning = _forecast_ceiling_hidden_meaning(
                forecast_max=forecast_max,
                anchor_max=confirmed_max,
                confirmed=True,
            ) or "рыночный максимум подтверждён"
        return _field("Максимум дня", value, meaning)

    if truth_mode == "pending_confirmation":
        value = f"📍 {_fmt_temp(proxy_max)}"
        if market_max is not None:
            value += f" | 🧭 {_fmt_temp(market_max)}"
        meaning = f"{truth_symbol} рынок уже смотрит на этот уровень, но день ещё не закрыт"
        return _field("Максимум дня", value, meaning)

    if truth_mode == "proxy_only":
        value = f"{truth_symbol} {_fmt_temp(proxy_max)}" if proxy_max is not None else "🟦 не подтверждён"
        if (
            _should_show_forecast_max_arrow(
                snapshot,
                scenario,
                anchor_max=proxy_max,
                forecast_max=forecast_max,
            )
        ):
            value += f" ➜ {_fmt_temp(forecast_max)}"
        if "➜" in value:
            meaning = "это наблюдение плюс прогнозный добор; рыночного подтверждения ещё нет"
        else:
            meaning = _forecast_ceiling_hidden_meaning(
                forecast_max=forecast_max,
                anchor_max=proxy_max,
                confirmed=False,
            ) or "это пока только наблюдение, без рыночного подтверждения"
        return _field("Максимум дня", value, meaning)

    if proxy_max is None:
        return _field("Максимум дня", "не подтверждён", "максимум дня пока не подтверждён")

    value = _fmt_temp(proxy_max)
    if (
        _should_show_forecast_max_arrow(
            snapshot,
            scenario,
            anchor_max=proxy_max,
            forecast_max=forecast_max,
        )
    ):
        value += f" ➜ {_fmt_temp(forecast_max)}"

    if scenario["post_peak_flag"]:
        meaning = "похоже, это уже финальная вершина дня"
    elif scenario["near_cap_flag"]:
        meaning = "запас вверх уже небольшой"
    elif forecast_max is not None and proxy_max is not None and (forecast_max - proxy_max) >= 0.8:
        hidden_meaning = _forecast_ceiling_hidden_meaning(
            forecast_max=forecast_max,
            anchor_max=proxy_max,
            confirmed=False,
        )
        if hidden_meaning and "➜" not in value:
            meaning = hidden_meaning
        else:
            meaning = "рабочий добор возможен, но это прогноз, не факт"
    else:
        meaning = "это текущая вершина дня"

    if forecast_max is not None and proxy_max is not None and (forecast_max - proxy_max) >= 0.8 and "➜" in value:
        meaning = "рабочий добор возможен, но это прогноз, не факт"

    if market_reference and truth_note and truth_mode == "not_applicable":
        detail = str(market_reference.get("detail") or "").strip()
        if detail:
            meaning = detail.rstrip(".")
    return _field("Максимум дня", value, meaning)


def _build_confidence_field_simple(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, str]:
    confidence_value = _to_float(snapshot.get("confidence"))
    band_label = _confidence_band_label(scenario["confidence_band"])
    if confidence_value is None:
        value = band_label
    else:
        value = f"{band_label} ({int(round(confidence_value))}%)"
    return _field(
        "Уверенность",
        value,
        _confidence_field_meaning(snapshot, scenario),
    )

def build_telegram_weather_card(snapshot: Dict[str, Any], mode: str = "standard") -> Dict[str, Any]:
    scenario = build_canonical_scenario(snapshot)
    helps = list(scenario["helps"])
    hurts = list(scenario["hurts"])
    sensor = dict(scenario["airport_sensor"])
    outlook = str(scenario["next_step_outlook"])
    reasoning = build_reasoning_line(snapshot, scenario)
    narrative = build_weather_scene_narrative(snapshot, scenario)
    scene_marker = build_today_scene_marker(snapshot, scenario)
    range_hint = build_range_hint_line(snapshot)
    model_signal = build_model_signal_line(snapshot)
    historical_hint = build_historical_hint(snapshot, scenario)
    range_hint_is_visible = range_hint_visible(scenario, range_hint)
    historical_hint_is_visible = historical_hint_visible(snapshot, historical_hint)
    model_signal_is_visible = model_signal_visible(model_signal)
    main_limiter_line = str(scenario["main_limiter_line"])
    conclusion = str(scenario["conclusion"])
    market_reference, truth_note = _build_market_reference_context(snapshot)

    fields = [
        _build_temperature_field_simple(snapshot, scenario),
        _build_wind_field_simple(snapshot, scenario),
        _build_cloud_field_simple(snapshot, scenario),
        _build_humidity_field_simple(snapshot),
        _build_dew_gap_field_simple(snapshot),
        _build_precip_field_simple(snapshot),
        _build_sun_field_simple(snapshot, scenario),
        _build_max_field_simple(snapshot, scenario, market_reference, truth_note),
    ]
    settlement_field = _build_settlement_field_simple(snapshot, scenario)
    if settlement_field is not None:
        fields.append(settlement_field)
    if mode == "full":
        fields.append(_build_confidence_field_simple(snapshot, scenario))
    elif mode == "short":
        fields = []

    return {
        "schema_version": 1,
        "mode": mode,
        "city": _display_city_name(snapshot),
        "icao": str(snapshot.get("icao") or ""),
        "header_lines": _build_header_lines(snapshot),
        "scene_marker": scene_marker,
        "user_takeaway": _build_user_takeaway(snapshot, scenario),
        "temperature_plain": _build_plain_temperature_outlook(snapshot, scenario),
        "growth_condition": _build_growth_condition_line(snapshot, scenario),
        "synopsis": scenario["current_state"],
        "narrative": narrative,
        "fields": fields,
        "reasoning": reasoning,
        "range_hint": range_hint,
        "range_hint_visible": range_hint_is_visible,
        "model_signal": model_signal,
        "model_signal_visible": model_signal_is_visible,
        "historical_hint": historical_hint,
        "historical_hint_visible": historical_hint_is_visible,
        "helps": helps,
        "hurts": hurts,
        "outlook": outlook,
        "main_limiter_line": main_limiter_line,
        "airport_sensor": sensor,
        "market_reference": market_reference,
        "conclusion": conclusion,
        "scenario": copy.deepcopy(scenario),
        "raw_snapshot": copy.deepcopy(snapshot),
    }


def render_telegram_weather_card(snapshot: Dict[str, Any], mode: str = "standard") -> str:
    if mode == "compact":
        return render_structured_quant_weather_card_compact(snapshot)
    if mode != "short":
        return render_structured_quant_weather_card(snapshot)

    card = build_telegram_weather_card(snapshot, mode=mode)
    return render_standard_card_from_card(card, mode=mode)
