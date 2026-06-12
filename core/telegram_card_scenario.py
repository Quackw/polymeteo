from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.telegram_card_primitives import (
    _clock_to_hours,
    _fmt_temp,
    _sentence_start,
    _temp_feel,
    _to_float,
)
from core.telegram_card_scenario_primitives import (
    _build_sensor_profile,
    _derive_cloud_block_state,
    _derive_wind_limit_state,
    _regime_label,
)
from forecast.project_model_signal import build_model_signal_summary
from forecast.project_range_hint import build_range_hint


def _confidence_band(snapshot: Dict[str, Any]) -> str:
    confidence = _to_float(snapshot.get("confidence"))
    if confidence is None:
        return "unknown"
    if confidence >= 75:
        return "high"
    if confidence >= 60:
        return "medium"
    return "low"


def _confidence_band_label(band: str) -> str:
    return {
        "high": "высокая",
        "medium": "средняя",
        "low": "ограниченная",
    }.get(band, "неполная")


def _market_truth_mode(snapshot: Dict[str, Any]) -> str:
    ladder = str(snapshot.get("temperature_decision_ladder") or "").strip()
    alert_status = str(snapshot.get("temperature_alert_status") or "").strip()
    if ladder == "blocked_by_source_mismatch":
        return "source_mismatch"
    if alert_status == "pending_settlement_confirmation":
        return "pending_confirmation"
    if alert_status == "proxy_observation_only":
        return "proxy_only"
    if alert_status == "market_confirmed_max" or ladder == "market_confirmed":
        return "market_confirmed"
    return "not_applicable"


def _hours_until_solar_peak(snapshot: Dict[str, Any]) -> Optional[float]:
    local_hours = _clock_to_hours(snapshot.get("local_time"))
    peak_hours = _clock_to_hours(snapshot.get("solar_peak"))
    if local_hours is None or peak_hours is None:
        return None
    return peak_hours - local_hours


def _current_gap_to_ceiling(snapshot: Dict[str, Any]) -> Optional[float]:
    current_temp = _to_float(snapshot.get("temperature_c"))
    forecast_max = _to_float(snapshot.get("forecast_max_c"))
    if current_temp is None or forecast_max is None:
        return None
    return forecast_max - current_temp


def _current_vs_day_max_gap(snapshot: Dict[str, Any]) -> Optional[float]:
    current_temp = _to_float(snapshot.get("temperature_c"))
    day_max = _to_float(snapshot.get("day_max_c"))
    if current_temp is None or day_max is None:
        return None
    return day_max - current_temp


def _max_consistency_state(snapshot: Dict[str, Any], *, post_peak_flag: bool = False) -> str:
    if post_peak_flag:
        return "stable"
    current_gap = _current_vs_day_max_gap(snapshot)
    truth_mode = _market_truth_mode(snapshot)
    if current_gap is not None and current_gap >= 4.0 and truth_mode != "market_confirmed":
        return "mismatch"
    return "stable"


def _effective_confidence_band(snapshot: Dict[str, Any], *, post_peak_flag: bool = False) -> str:
    band = _confidence_band(snapshot)
    truth_mode = _market_truth_mode(snapshot)
    consistency = _max_consistency_state(snapshot, post_peak_flag=post_peak_flag)
    if truth_mode == "source_mismatch" or consistency == "mismatch":
        return "low"
    if truth_mode in {"proxy_only", "pending_confirmation"} and band == "high":
        band = "medium"
    return band


def _downgrade_confidence_band(band: str) -> str:
    return {
        "high": "medium",
        "medium": "low",
        "low": "low",
    }.get(str(band or "low"), "low")


def _conclusion_class_from_text(conclusion: str) -> str:
    text = str(conclusion or "").strip()
    if text == "Температура будет расти.":
        return "rise"
    if text == "Температура может слегка добрать, но сильного роста не видно.":
        return "weak_lift"
    if text == "Температура будет стоять на месте.":
        return "flat"
    return "unknown"


def _range_relation_to_conclusion(range_state: str, conclusion: str) -> str:
    conclusion_class = _conclusion_class_from_text(conclusion)
    state = str(range_state or "")
    if conclusion_class == "unknown" or state in {"", "unknown"}:
        return "unknown"
    if conclusion_class == "rise":
        if state == "soft_rise":
            return "aligned"
        if state == "weak_lift":
            return "mild_caution"
        if state in {"flat", "neutral"}:
            return "caution"
    if conclusion_class == "weak_lift":
        if state == "weak_lift":
            return "aligned"
        if state == "soft_rise":
            return "mild_caution"
        if state in {"flat", "neutral"}:
            return "mild_caution"
    if conclusion_class == "flat":
        if state in {"flat", "neutral"}:
            return "aligned"
        if state == "weak_lift":
            return "mild_caution"
        if state == "soft_rise":
            return "caution"
    return "unknown"


def _derive_sun_state(snapshot: Dict[str, Any]) -> str:
    status = str(snapshot.get("sun_status") or "").strip().lower()
    efficiency = _to_float(snapshot.get("sun_efficiency"))
    shortwave = _to_float(snapshot.get("sun_shortwave_wm2"))
    cloud_block = _derive_cloud_block_state(snapshot)
    hours_until_peak = _hours_until_solar_peak(snapshot)
    if status in {"", "unknown", "unavailable", "missing", "none"} and efficiency is None and shortwave is None:
        return "unknown"

    if status == "blocked":
        if cloud_block in {"open", "light"} and hours_until_peak is not None and hours_until_peak > 3.0:
            return "weak"
        return "blocked"
    if efficiency is not None:
        if efficiency <= 0.2:
            return "blocked" if cloud_block in {"moderate", "material"} else "weak"
        if efficiency <= 0.45:
            return "weak"
        if efficiency < 0.78:
            return "moderate"
        return "strong"

    if shortwave is not None:
        if shortwave <= 140:
            if cloud_block in {"moderate", "material"} and not (hours_until_peak is not None and hours_until_peak > 3.0):
                return "blocked"
            return "weak"
        if shortwave <= 260:
            return "weak"
        if shortwave < 650:
            return "moderate"
        return "strong"

    if status == "weak":
        return "weak"
    if status == "moderate":
        return "moderate"
    return "strong" if status == "strong" else "unknown"


def _derive_phase_flags(snapshot: Dict[str, Any]) -> Tuple[bool, bool]:
    phase = str(snapshot.get("temperature_phase") or "")
    hours_to_peak = _to_float(snapshot.get("hours_to_peak"))
    gap_to_ceiling = _to_float(snapshot.get("forecast_max_c"))
    current_temp = _to_float(snapshot.get("temperature_c"))
    if gap_to_ceiling is not None and current_temp is not None:
        gap_to_ceiling -= current_temp
    else:
        gap_to_ceiling = None
    current_gap = _current_gap_to_ceiling(snapshot)
    current_vs_day_max = _current_vs_day_max_gap(snapshot)
    hours_until_solar_peak = _hours_until_solar_peak(snapshot)
    post_peak_flag = bool(
        snapshot.get("past_peak")
        or snapshot.get("peak_locked")
        or snapshot.get("closeout_mode")
        or phase in {"past_peak", "closing_day"}
    )
    if (
        post_peak_flag
        and current_vs_day_max is not None
        and current_vs_day_max >= 4.0
        and hours_until_solar_peak is not None
        and hours_until_solar_peak > 2.5
    ):
        post_peak_flag = False
    near_cap_flag = False
    if not post_peak_flag:
        near_cap_flag = bool(
            phase in {"near_peak"}
            or (hours_to_peak is not None and hours_to_peak <= 1.2)
            or (gap_to_ceiling is not None and gap_to_ceiling <= 0.6)
        )
        if current_gap is not None and current_gap > 2.5:
            near_cap_flag = False
        if hours_until_solar_peak is not None and hours_until_solar_peak > 2.5 and current_gap is not None and current_gap > 1.8:
            near_cap_flag = False
    return near_cap_flag, post_peak_flag


def _dedupe_factor_pairs(pairs: List[Tuple[str, str]], limit: int) -> List[Tuple[str, str]]:
    deduped: List[Tuple[str, str]] = []
    seen = set()
    for key, text in pairs:
        if key in seen:
            continue
        seen.add(key)
        deduped.append((key, text))
    return deduped[:limit]


def _build_factor_pairs(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]]]:
    gap = _to_float(snapshot.get("dewpoint_gap_c"))
    humidity = _to_float(snapshot.get("humidity_pct"))
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
    visibility = _to_float(snapshot.get("visibility_m"))
    cover = _to_float(snapshot.get("cloud_cover_pct"))
    low = _to_float(snapshot.get("cloud_low_pct"))
    supports: List[Tuple[str, str]] = []
    limits: List[Tuple[str, str]] = []

    if scenario.get("max_consistency_state") == "mismatch":
        limits.append(("max_mismatch", "текущая температура и записанный максимум пока плохо стыкуются"))
    elif scenario["post_peak_flag"]:
        limits.append(("post_peak", "метео-драйверы уже вторичны, день уходит в closeout"))
    elif scenario["near_cap_flag"]:
        limits.append(("near_cap", "сильных погодных тормозов почти нет; ограничение сейчас скорее по запасу вверх"))

    if scenario["sun_state"] in {"strong", "moderate"} and scenario["cloud_block_state"] in {"open", "light"}:
        supports.append(("sun_open", "солнце и облачность оставляют дню рабочее окно"))
    elif scenario["sun_state"] in {"strong", "moderate"}:
        supports.append(("sun_help", "солнце всё ещё помогает дню"))

    if gap is not None and gap >= 6 and (humidity is None or humidity < 70):
        supports.append(("dry_air", "сухой воздух не душит прогрев"))
    if not (precip_now is not None and precip_now > 0):
        supports.append(("no_precip", "осадочного тормоза сейчас нет"))
    if trend is not None and trend >= 0.4 and not scenario["near_cap_flag"] and not scenario["post_peak_flag"]:
        supports.append(("trend_live", "локальный рост ещё держится"))
    if scenario["wind_limit_state"] == "light":
        supports.append(("wind_ok", "ветер не ломает дневной ход"))

    if precip_now is not None and precip_now > 0:
        limits.append(("precip", "осадки уже режут прогрев"))
    if visibility is not None and visibility < 3000:
        limits.append(("visibility", "дымка или туман добавляют тормоз"))
    if low is not None and low >= 60:
        limits.append(("low_cloud", "низкая облачность держит аэропорт прохладнее"))
    elif cover is not None and cover >= 75:
        limits.append(("cloud_block", "плотная облачность режет день"))
    if scenario["sun_state"] in {"weak", "blocked"} and scenario["cloud_block_state"] in {"moderate", "material"}:
        limits.append(("weak_sun", "солнце работает слишком слабо"))
    if scenario["wind_limit_state"] == "strong":
        limits.append(("wind", "ветер уже съедает часть прогрева"))
    if humidity is not None and humidity >= 70:
        limits.append(("humidity", "влажный воздух держит день тяжелее"))
    elif gap is not None and gap < 3:
        limits.append(("humidity", "воздух почти насыщен"))
    if trend is not None and trend <= 0.1 and not scenario["near_cap_flag"] and not scenario["post_peak_flag"]:
        limits.append(("weak_trend", "темп прогрева слабый"))

    return _dedupe_factor_pairs(supports, 4), _dedupe_factor_pairs(limits, 3)


def _main_limit_text(limit_pairs: List[Tuple[str, str]], scenario: Dict[str, Any]) -> str:
    if not limit_pairs:
        return "явного одного тормоза не видно"
    key, fallback = limit_pairs[0]
    mapping = {
        "post_peak": "пик уже позади",
        "near_cap": "запас вверх почти выбран",
        "max_mismatch": "текущий MAX пока хрупкий",
        "precip": "осадки",
        "visibility": "дымка или плохая видимость",
        "low_cloud": "низкая облачность",
        "cloud_block": "плотная облачность",
        "weak_sun": "слабое солнце",
        "wind": "ветер",
        "humidity": "влажный воздух",
        "weak_trend": "слабый темп прогрева",
    }
    return mapping.get(key, fallback)


def _derive_growth_state(snapshot: Dict[str, Any], scenario: Dict[str, Any], support_pairs: List[Tuple[str, str]], limit_pairs: List[Tuple[str, str]]) -> str:
    base_upside = _to_float(snapshot.get("base_upside_c")) or 0.0
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h")) or 0.0
    if scenario["post_peak_flag"]:
        return "post_peak"
    if scenario.get("max_consistency_state") == "mismatch":
        return "uncertain"
    if scenario["near_cap_flag"]:
        return "near_cap"
    if any(key in {"precip", "cloud_block", "low_cloud", "weak_sun"} for key, _ in limit_pairs):
        return "suppressed"
    if scenario["wind_limit_state"] == "strong" and trend <= 0.3:
        return "suppressed"
    if base_upside >= 0.8 and trend >= 0.4 and scenario["sun_state"] in {"strong", "moderate"} and scenario["confidence_band"] != "low":
        return "working"
    if support_pairs and limit_pairs:
        return "mixed"
    if base_upside >= 0.4 and trend >= 0.1:
        return "possible"
    return "flat"


def _derive_day_regime(snapshot: Dict[str, Any], scenario: Dict[str, Any], support_pairs: List[Tuple[str, str]], limit_pairs: List[Tuple[str, str]]) -> str:
    precip_now = _to_float(snapshot.get("precip_now_mm_h")) or 0.0
    if scenario["post_peak_flag"]:
        return "closeout"
    if scenario["growth_state"] == "uncertain":
        return "uncertain"
    if precip_now > 0:
        return "wet_suppressed"
    if scenario["cloud_block_state"] == "material" and scenario["sun_state"] in {"weak", "blocked"}:
        return "cloud_suppressed"
    if scenario["wind_limit_state"] == "strong" and limit_pairs:
        return "wind_limited"
    if scenario["growth_state"] == "working" and not limit_pairs:
        return "clean_strong"
    if support_pairs and limit_pairs:
        return "mixed"
    if scenario["near_cap_flag"]:
        return "near_cap"
    return "mixed"


def _build_synopsis_from_scenario(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    temp_feel = _temp_feel(snapshot.get("temperature_c"))
    if scenario["market_truth_mode"] == "source_mismatch":
        tail = "данные по максимуму пока спорят"
    elif scenario["post_peak_flag"]:
        tail = "день уже закрывается"
    elif scenario["near_cap_flag"]:
        tail = "запас вверх уже небольшой"
    elif scenario["growth_state"] == "working":
        tail = "рост ещё возможен"
    elif scenario["growth_state"] == "suppressed":
        tail = "рост идёт тяжело"
    elif scenario["growth_state"] == "uncertain":
        tail = "сценарий пока хрупкий"
    else:
        tail = "день идёт спокойно"

    if scenario["wind_limit_state"] == "strong" and not scenario["post_peak_flag"]:
        factor = "ветер мешает"
    elif scenario["cloud_block_state"] == "material" and scenario["sun_state"] in {"weak", "blocked"}:
        factor = "облака мешают"
    elif scenario["sun_state"] == "strong":
        factor = "солнце помогает"
    elif scenario["sun_state"] == "moderate":
        factor = "солнце работает"
    else:
        factor = ""

    parts = [temp_feel]
    humidity = _to_float(snapshot.get("humidity_pct"))
    if humidity is not None:
        if humidity < 40:
            parts.append("сухо")
        elif humidity > 75:
            parts.append("влажно")
    if factor:
        parts.append(factor)
    parts.append(tail)
    return "Сейчас: " + ", ".join(parts[:3]) + "."


def _build_outlook_from_scenario(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    confidence_band = scenario["confidence_band"]
    truth_mode = str(scenario.get("market_truth_mode") or "not_applicable")

    if truth_mode == "source_mismatch":
        base = "Proxy и settlement source по максимуму сейчас расходятся."
    elif scenario.get("max_consistency_state") == "mismatch":
        base = "Текущая температура и уже записанный максимум пока плохо стыкуются."
    elif scenario["post_peak_flag"]:
        base = "Пик, похоже, уже позади, и день идёт к закрытию."
    elif scenario["near_cap_flag"]:
        base = "Станция уже близко к своей вершине, так что вверх обычно остаётся только небольшой хвост."
    elif scenario["growth_state"] == "working":
        base = "До дневного ориентира ещё есть запас, и текущий ход пока держится."
    elif scenario["growth_state"] == "suppressed":
        base = "Условия сейчас тяжёлые, поэтому быстрый рост без улучшения фона не виден."
    elif scenario["growth_state"] in {"mixed", "possible"}:
        base = "Небольшой запас вверх ещё есть, но сигнал не выглядит чистым."
    else:
        base = "Чистого импульса вверх пока не видно."

    if truth_mode == "pending_confirmation":
        tail = "Рынок уже видит этот уровень, но день ещё не закрыт."
    elif truth_mode == "proxy_only":
        tail = "Settlement source максимум пока не подтвердил."
    elif confidence_band == "high":
        tail = "Сценарий выглядит согласованным."
    elif confidence_band == "medium":
        tail = "Сценарий в целом понятен, но финал дня ещё не закрыт."
    else:
        tail = "Сценарий пока хрупкий."

    return f"{base} {tail}"


def _build_actionability_from_scenario(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    if scenario["post_peak_flag"]:
        return "теперь это только хвост риска"
    if scenario["growth_state"] == "uncertain":
        return "нужен подтверждающий апдейт"
    if scenario["near_cap_flag"]:
        return "нужен очень точный следующий апдейт"
    if scenario["growth_state"] == "suppressed":
        return "нужен явный разворот условий"
    if scenario["growth_state"] == "working":
        if scenario["confidence_band"] == "high":
            return "окно ещё живое"
        return "нужен следующий апдейт"
    if scenario["growth_state"] == "mixed":
        return "окно хрупкое"
    if scenario["growth_state"] == "possible":
        return "шанс ещё есть"
    return "чистого сигнала пока нет"


def _build_chance_label(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    if scenario["post_peak_flag"]:
        return "низкий"
    if scenario["growth_state"] == "uncertain":
        return "низкий"
    if scenario["near_cap_flag"]:
        return "низкий" if scenario["confidence_band"] == "low" else "умеренный"
    if scenario["growth_state"] == "working":
        return "рабочий" if scenario["confidence_band"] == "high" else "умеренный"
    if scenario["growth_state"] == "possible":
        return "умеренный"
    return "низкий"


def _build_conclusion_from_scenario(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "not_applicable")

    if truth_mode == "source_mismatch" or scenario["growth_state"] == "uncertain":
        verdict = "Температура будет стоять на месте."
    elif scenario["post_peak_flag"]:
        verdict = "Температура будет стоять на месте."
    elif scenario["growth_state"] == "working" and not scenario["near_cap_flag"]:
        verdict = "Температура будет расти."
    elif scenario["near_cap_flag"] or scenario["growth_state"] in {"mixed", "possible"}:
        verdict = "Температура может слегка добрать, но сильного роста не видно."
    else:
        verdict = "Температура будет стоять на месте."

    if scenario.get("confidence_band") == "low" and verdict == "Температура будет расти.":
        verdict = "Температура может слегка добрать, но сильного роста не видно."

    return verdict


def _build_support_diagnostics(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, Any]:
    model_summary = build_model_signal_summary(
        snapshot.get("model_maxes"),
        model_avg=snapshot.get("model_max_avg"),
        model_range=snapshot.get("model_max_range"),
    )
    range_shadow = build_range_hint(
        proxy_max_c=snapshot.get("day_max_c"),
        forecast_max_c=snapshot.get("forecast_max_c"),
        market_reference_max_c=snapshot.get("market_reference_max_c"),
        next_level_c=snapshot.get("next_level_target_c"),
        truth_status=snapshot.get("temperature_truth_contract_status") or snapshot.get("temperature_truth_status"),
        alert_status=snapshot.get("temperature_alert_status"),
        decision_ladder=snapshot.get("temperature_decision_ladder"),
        confidence=snapshot.get("confidence"),
        temperature_phase=snapshot.get("temperature_phase"),
    )
    range_relation = _range_relation_to_conclusion(
        str(range_shadow.get("range_state") or ""),
        str(scenario.get("conclusion") or ""),
    )
    return {
        "model_summary": model_summary,
        "range_shadow": range_shadow,
        "range_relation": range_relation,
    }


def _calibrate_confidence_band(
    snapshot: Dict[str, Any],
    scenario: Dict[str, Any],
    diagnostics: Dict[str, Any],
) -> Tuple[str, List[str]]:
    band = str(scenario.get("confidence_band") or "low")
    notes: List[str] = []
    truth_mode = str(scenario.get("market_truth_mode") or "")
    model_summary = diagnostics.get("model_summary") or {}
    model_divergence = str(model_summary.get("model_divergence") or "")
    range_relation = str(diagnostics.get("range_relation") or "")

    if truth_mode == "source_mismatch" or scenario.get("max_consistency_state") == "mismatch":
        return "low", ["source_mismatch"]

    if truth_mode in {"proxy_only", "pending_confirmation"} and band == "high":
        band = "medium"
        notes.append("awaiting_settlement_confirmation")

    if scenario.get("sensor_reliability") in {"weak", "caution"} and truth_mode != "market_confirmed" and band == "high":
        band = _downgrade_confidence_band(band)
        notes.append("sensor_caution")

    if bool(scenario.get("near_cap_flag")) and truth_mode != "market_confirmed" and band == "high":
        band = _downgrade_confidence_band(band)
        notes.append("near_cap_open_day")
    elif bool(scenario.get("post_peak_flag")) and truth_mode != "market_confirmed" and band == "high":
        band = _downgrade_confidence_band(band)
        notes.append("closeout_tail")

    if model_divergence == "notable":
        band = _downgrade_confidence_band(band)
        notes.append("model_divergence_notable")
    elif model_divergence == "slight" and band == "high":
        band = _downgrade_confidence_band(band)
        notes.append("model_divergence_slight")

    if range_relation == "caution":
        band = _downgrade_confidence_band(band)
        notes.append("range_hint_tension")
    elif range_relation == "mild_caution" and band == "high":
        band = _downgrade_confidence_band(band)
        notes.append("range_hint_soft_tension")

    if scenario.get("day_regime") in {"mixed", "wind_limited"} and band == "high":
        band = _downgrade_confidence_band(band)
        notes.append("mixed_day_structure")

    if scenario.get("growth_state") == "uncertain":
        band = "low"
        if "uncertain_live_state" not in notes:
            notes.append("uncertain_live_state")

    return band, notes


def build_canonical_scenario(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    near_cap_flag, post_peak_flag = _derive_phase_flags(snapshot)
    confidence_band = _effective_confidence_band(snapshot, post_peak_flag=post_peak_flag)
    sensor = _build_sensor_profile(snapshot)
    max_consistency_state = _max_consistency_state(snapshot, post_peak_flag=post_peak_flag)

    scenario: Dict[str, Any] = {
        "day_regime": "mixed",
        "current_state": "",
        "main_support": "",
        "main_limit": "",
        "near_cap_flag": near_cap_flag,
        "post_peak_flag": post_peak_flag,
        "growth_state": "flat",
        "sun_state": _derive_sun_state(snapshot),
        "cloud_block_state": _derive_cloud_block_state(snapshot),
        "wind_limit_state": _derive_wind_limit_state(snapshot),
        "confidence_band": confidence_band,
        "raw_confidence_band": _confidence_band(snapshot),
        "sensor_reliability": sensor["status"],
        "market_truth_mode": _market_truth_mode(snapshot),
        "market_truth_watchlist": bool(snapshot.get("temperature_truth_watchlist")),
        "market_truth_status": str(
            snapshot.get("temperature_truth_contract_status")
            or snapshot.get("temperature_truth_status")
            or ""
        ),
        "market_truth_alert_status": str(snapshot.get("temperature_alert_status") or ""),
        "market_truth_ladder": str(snapshot.get("temperature_decision_ladder") or ""),
        "max_consistency_state": max_consistency_state,
        "current_gap_to_ceiling_c": _current_gap_to_ceiling(snapshot),
        "next_step_outlook": "",
        "actionability": "",
        "chance_label": "низкий",
        "airport_sensor": sensor,
        "support_pairs": [],
        "limit_pairs": [],
        "main_support_key": "none",
        "main_limit_key": "none",
        "support_diagnostics": {},
        "confidence_notes": [],
    }

    support_pairs, limit_pairs = _build_factor_pairs(snapshot, scenario)
    scenario["support_pairs"] = support_pairs
    scenario["limit_pairs"] = limit_pairs
    scenario["main_support_key"] = support_pairs[0][0] if support_pairs else "none"
    scenario["main_limit_key"] = limit_pairs[0][0] if limit_pairs else "none"
    scenario["main_support"] = support_pairs[0][1] if support_pairs else "явного драйвера сейчас мало"
    scenario["main_limit"] = _main_limit_text(limit_pairs, scenario)
    scenario["growth_state"] = _derive_growth_state(snapshot, scenario, support_pairs, limit_pairs)
    scenario["day_regime"] = _derive_day_regime(snapshot, scenario, support_pairs, limit_pairs)
    scenario["conclusion"] = _build_conclusion_from_scenario(snapshot, scenario)
    diagnostics = _build_support_diagnostics(snapshot, scenario)
    calibrated_band, confidence_notes = _calibrate_confidence_band(snapshot, scenario, diagnostics)
    scenario["confidence_band"] = calibrated_band
    scenario["confidence_notes"] = confidence_notes
    scenario["conclusion"] = _build_conclusion_from_scenario(snapshot, scenario)
    diagnostics = _build_support_diagnostics(snapshot, scenario)
    calibrated_band, confidence_notes = _calibrate_confidence_band(snapshot, scenario, diagnostics)
    scenario["confidence_band"] = calibrated_band
    scenario["confidence_notes"] = confidence_notes
    scenario["conclusion"] = _build_conclusion_from_scenario(snapshot, scenario)
    scenario["support_diagnostics"] = _build_support_diagnostics(snapshot, scenario)
    scenario["current_state"] = _build_synopsis_from_scenario(snapshot, scenario)
    scenario["next_step_outlook"] = _build_outlook_from_scenario(snapshot, scenario)
    scenario["actionability"] = _build_actionability_from_scenario(snapshot, scenario)
    scenario["chance_label"] = _build_chance_label(snapshot, scenario)
    scenario["regime_label"] = _regime_label(scenario["day_regime"])
    scenario["main_limiter_line"] = _sentence_start(scenario["main_limit"]) + "."
    scenario["helps"] = [text for _, text in support_pairs] or ["Явных драйверов сильного прогрева сейчас почти нет."]
    secondary_limits = [text for _, text in limit_pairs[1:]]
    if secondary_limits:
        scenario["hurts"] = secondary_limits
    elif limit_pairs:
        if scenario["post_peak_flag"] or scenario["near_cap_flag"]:
            scenario["hurts"] = ["Дополнительных погодных тормозов почти нет."]
        else:
            scenario["hurts"] = ["Сильных дополнительных тормозов сейчас нет."]
    else:
        scenario["hurts"] = ["Явных тормозов для прогрева сейчас не видно."]
    return scenario
