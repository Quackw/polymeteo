from __future__ import annotations

from typing import Any, Dict, Optional

from core.telegram_card_primitives import (
    _fmt_pct,
    _fmt_temp,
    _fmt_wind_dir,
    _has_precip_signal,
    _sky_label,
    _sun_value,
    _temp_feel,
    _to_float,
)


def _field(label: str, value: str, meaning: str) -> Dict[str, str]:
    return {
        "label": label,
        "value": value,
        "meaning": meaning,
    }


def _missing_value_fallback(text: str, fallback: str) -> str:
    cleaned = str(text or "").strip()
    return fallback if not cleaned or cleaned == "—" else cleaned


def _format_temperature_value(snapshot: Dict[str, Any]) -> str:
    return _missing_value_fallback(_fmt_temp(snapshot.get("temperature_c")), "не подтверждена")


def _format_wind_value(snapshot: Dict[str, Any]) -> str:
    speed = _to_float(snapshot.get("wind_kt"))
    gust = _to_float(snapshot.get("wind_gust_kt"))
    if speed is None:
        return "данных недостаточно"
    direction = snapshot.get("wind_dir_text") or _fmt_wind_dir(snapshot.get("wind_dir_deg"))
    text = f"{direction} {int(round(speed))} kt"
    if gust is not None:
        text += f", порывы {int(round(gust))} kt"
    return text


def _format_humidity_value(snapshot: Dict[str, Any]) -> str:
    return _missing_value_fallback(_fmt_pct(snapshot.get("humidity_pct")), "данных недостаточно")


def _format_dew_gap_value(snapshot: Dict[str, Any]) -> str:
    dew = _fmt_temp(snapshot.get("dew_point_c"))
    gap = _fmt_temp(snapshot.get("dewpoint_gap_c"))
    if dew != "—" and gap != "—":
        return f"{dew} / {gap}"
    if dew != "—":
        return f"точка росы {dew}"
    if gap != "—":
        return f"дефицит {gap}"
    return "данных недостаточно"


def _build_temperature_field_simple(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, str]:
    temp_text = _format_temperature_value(snapshot)
    if temp_text != "не подтверждена":
        temp_text = f"📍 {temp_text}"
    meaning = _temp_feel(snapshot.get("temperature_c"))
    if scenario.get("growth_state") == "uncertain":
        meaning = f"{meaning}, но ход пока лучше читать осторожно"
    return _field("Температура", temp_text, meaning)


def _build_wind_field_simple(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, str]:
    state = scenario.get("wind_limit_state")
    if _to_float(snapshot.get("wind_kt")) is None:
        return _field("Ветер", "данных недостаточно", "влияние неясно")
    if state == "strong":
        meaning = "мешает прогреву"
    elif state == "moderate":
        meaning = "слегка мешает"
    else:
        meaning = "почти не влияет"
    return _field("Ветер", _format_wind_value(snapshot), meaning)


def _build_cloud_field_simple(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, str]:
    cover = _to_float(snapshot.get("cloud_cover_pct"))
    if cover is None:
        return _field("Облака", "данных недостаточно", "влияние неясно")
    value = _sky_label(snapshot.get("sky_codes") or [], snapshot.get("cloud_cover_pct"))
    state = scenario.get("cloud_block_state")
    if state == "material":
        meaning = "мешают прогреву"
    elif state == "moderate":
        meaning = "слегка мешают"
    else:
        meaning = "почти не мешают"
    return _field("Облака", value, meaning)


def _build_humidity_field_simple(snapshot: Dict[str, Any]) -> Dict[str, str]:
    humidity = _to_float(snapshot.get("humidity_pct"))
    gap = _to_float(snapshot.get("dewpoint_gap_c"))
    if humidity is None:
        return _field("Влажность", "данных недостаточно", "влияние неясно")
    if humidity >= 75 or (gap is not None and gap < 3):
        meaning = "мешает"
    elif humidity >= 60 or (gap is not None and gap < 6):
        meaning = "слегка мешает"
    else:
        meaning = "почти не влияет"
    return _field("Влажность", _format_humidity_value(snapshot), meaning)


def _build_dew_gap_field_simple(snapshot: Dict[str, Any]) -> Dict[str, str]:
    gap = _to_float(snapshot.get("dewpoint_gap_c"))
    if _to_float(snapshot.get("dew_point_c")) is None and gap is None:
        return _field("Точка росы / дефицит", "данных недостаточно", "влага неясна")
    if gap is None:
        meaning = "влага неясна"
    elif gap >= 6:
        meaning = "воздух сухой, это помогает"
    elif gap >= 3:
        meaning = "влага уже заметна"
    else:
        meaning = "воздух почти насыщен"
    return _field("Точка росы / дефицит", _format_dew_gap_value(snapshot), meaning)


def _build_precip_field_simple(snapshot: Dict[str, Any]) -> Dict[str, str]:
    precip_prob = _to_float(snapshot.get("precip_prob_pct"))
    if _has_precip_signal(snapshot):
        return _field("Осадки", "есть", "мешают прогреву")
    if precip_prob is not None and precip_prob >= 60:
        return _field("Осадки", "пока нет", "риск уже есть")
    return _field("Осадки", "нет", "не мешают")


def _build_sun_field_simple(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, str]:
    state = scenario.get("sun_state")
    value = _sun_value(
        state,
        snapshot.get("sun_efficiency"),
        snapshot.get("sun_shortwave_wm2"),
    )
    if state == "strong":
        meaning = "помогает прогреву"
    elif state == "moderate":
        meaning = "поддерживает рост"
    elif state == "weak":
        meaning = "помогает слабо"
    elif state == "blocked":
        meaning = "почти не помогает"
    else:
        meaning = "данных недостаточно"
    return _field("Солнце", value, meaning)


def _build_settlement_field_simple(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Optional[Dict[str, str]]:
    resolution_mode = str(snapshot.get("resolution_mode") or "")
    if resolution_mode != "wu_daily_history_finalized":
        return None
    market_max = _to_float(snapshot.get("market_reference_max_c"))
    truth_mode = str(scenario.get("market_truth_mode") or "not_applicable")
    if market_max is None:
        return _field("Рыночный ориентир", "данных недостаточно", "settlement source пока не подтвердил")
    value = f"🧭 {_fmt_temp(market_max)}"
    if truth_mode == "market_confirmed":
        meaning = "финальный рыночный максимум"
    elif truth_mode == "pending_confirmation":
        meaning = "рынок уже смотрит на этот уровень"
    elif truth_mode == "source_mismatch":
        meaning = "расходится с proxy"
    else:
        meaning = "settlement-aware ориентир"
    return _field("Рыночный ориентир", value, meaning)
