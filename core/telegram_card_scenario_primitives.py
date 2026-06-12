from __future__ import annotations

from typing import Any, Dict, Optional

from core.telegram_card_primitives import _to_float


def _derive_cloud_block_state(snapshot: Dict[str, Any]) -> str:
    cover = _to_float(snapshot.get("cloud_cover_pct"))
    low = _to_float(snapshot.get("cloud_low_pct"))
    if cover is None and low is None:
        return "unknown"
    if (low is not None and low >= 70) or (cover is not None and cover >= 85):
        return "material"
    if (low is not None and low >= 45) or (cover is not None and cover >= 65):
        return "moderate"
    if cover is not None and cover >= 30:
        return "light"
    return "open"


def _derive_wind_limit_state(snapshot: Dict[str, Any]) -> str:
    wind = _to_float(snapshot.get("wind_kt")) or 0.0
    gust = _to_float(snapshot.get("wind_gust_kt")) or wind
    sea_breeze = str(snapshot.get("sea_breeze_risk") or "").lower()
    if sea_breeze == "high" or wind >= 18 or gust >= 25:
        return "strong"
    if sea_breeze == "medium" or wind >= 12 or gust >= 20:
        return "moderate"
    return "light"


def _temperature_gap_to_ceiling(snapshot: Dict[str, Any]) -> Optional[float]:
    day_max = _to_float(snapshot.get("day_max_c"))
    forecast_max = _to_float(snapshot.get("forecast_max_c"))
    if day_max is None or forecast_max is None:
        return None
    return forecast_max - day_max


def _build_sensor_profile(snapshot: Dict[str, Any]) -> Dict[str, str]:
    quality = _to_float(snapshot.get("airport_quality_score"))
    consensus = str(snapshot.get("airport_consensus_status") or "")
    sea_breeze = str(snapshot.get("sea_breeze_risk") or "").lower()
    conflicts = {str(flag) for flag in (snapshot.get("source_conflict_flags") or [])}
    metar_age = _to_float(snapshot.get("metar_age_min"))

    status = "strong"
    summary = "Аэропорт выглядит репрезентативно."
    bias = ""
    guidance = "Как опора: хорошая."

    if sea_breeze == "high" or consensus == "local_cool_bias":
        status = "cool_bias"
        summary = "Есть риск локального занижения."
        bias = "Морской поток может держать аэропорт прохладнее города."
        guidance = "Как опора: осторожно."
    elif consensus == "local_hotspot":
        status = "hot_bias"
        summary = "Есть риск локального завышения."
        bias = "Аэропорт может греться быстрее окружения."
        guidance = "Как опора: только с подтверждением."
    elif consensus in {"mixed", "insufficient_data"} or (quality is not None and quality < 0.55):
        status = "weak"
        summary = "Датчик выглядит хрупко."
        bias = "Соседние опоры спорят или данных вокруг мало."
        guidance = "Как опора: слабая."
    elif "wu_metar_divergence" in conflicts or "pws_metar_divergence" in conflicts:
        status = "caution"
        summary = "Есть локальный конфликт с внешними опорами."
        bias = "Часть локальных источников расходится с аэропортовым METAR."
        guidance = "Как опора: осторожно."

    if metar_age is not None and metar_age >= 35:
        if status == "strong":
            status = "caution"
            summary = "Данные аэропорта уже стареют."
            bias = ""
        guidance = "Как опора: осторожно."

    return {
        "status": status,
        "summary": summary,
        "bias": bias,
        "suitability": guidance,
    }


def _regime_label(regime: str) -> str:
    return {
        "closeout": "день уходит в closeout",
        "uncertain": "сценарий пока хрупкий",
        "wet_suppressed": "осадки прижимают дневной ход",
        "cloud_suppressed": "облака держат день закрытым",
        "wind_limited": "ветер режет чистый прогрев",
        "clean_strong": "день открыт и рабочий для прогрева",
        "near_cap": "день уже близок к потолку",
        "mixed": "сценарий смешанный",
    }.get(regime, "сценарий смешанный")
