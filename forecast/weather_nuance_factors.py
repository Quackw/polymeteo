from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple


CITY_WEATHER_PROFILES: Dict[str, Dict[str, Any]] = {
    "LLBG": {
        "city": "Tel Aviv",
        "profile_type": "coastal_mediterranean_airport",
        "primary_risks": "sea_breeze_cap, airport_vs_city_drift, small_wind_shift",
        "onshore_wind_bands": [(240, 340)],
        "tmax_bias_watch": "dry inland-looking models can overstate airport Tmax when breeze arrives",
        "tmin_bias_watch": "marine layer and humidity can hold the night warmer than a dry radiative setup",
        "narrative_bias": "day can look clean but the coast often softens the final peak",
    },
    "LTFM": {
        "city": "Istanbul",
        "profile_type": "marine_mixed_airport",
        "primary_risks": "marine_flow, wind_switch, broken_cloud_timing",
        "onshore_wind_bands": [(10, 90), (260, 340)],
        "tmax_bias_watch": "wind and sea influence often cap otherwise plausible warm spikes",
        "tmin_bias_watch": "mixed marine air can block deep cooling even under partial clearing",
        "narrative_bias": "never treat a clean model spike as clean until wind direction agrees",
    },
    "UUWW": {
        "city": "Moscow",
        "profile_type": "continental_airport",
        "primary_risks": "seasonal_inertia, cloud_cap, late_transition",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "spring and autumn can look warmer in models than the air mass allows",
        "tmin_bias_watch": "clear calm nights can fall hard, but cloud holds winter/spring cold pools unevenly",
        "narrative_bias": "slow, inertial days should not sound like coastal quick flips",
    },
    "LTAC": {
        "city": "Ankara",
        "profile_type": "elevated_continental_airport",
        "primary_risks": "dry_jump, wind_cut, late_cloud_cap",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "dry elevation can jump fast, but wind/cloud can chop the top",
        "tmin_bias_watch": "radiative cooling can be sharp when wind drops after sunset",
        "narrative_bias": "watch the morning ramp; Ankara can turn from cold start to quick plateau",
    },
    "EGLC": {
        "city": "London",
        "profile_type": "maritime_urban_airport",
        "primary_risks": "cloud_cap, urban_station_delta, settlement_station_mismatch",
        "onshore_wind_bands": [(180, 290)],
        "tmax_bias_watch": "rare clean sun days matter, but most days are capped or softened",
        "tmin_bias_watch": "cloud and urban heat often prevent deep overnight lows",
        "narrative_bias": "London needs extra caution: archive can be useful while settlement remains gated",
    },
    "LFPG": {
        "city": "Paris Tmax",
        "profile_type": "urban_basin_support_airport",
        "primary_risks": "settlement_station_switch, urban_heat_island, cloud_cap",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "Tmax station routing must be read per market note before trust",
        "tmin_bias_watch": "not the primary Tmin settlement station; use LFPB for Paris lows",
        "narrative_bias": "Paris daytime support is useful only after station routing is explicit",
    },
    "LFPB": {
        "city": "Paris Tmin",
        "profile_type": "urban_edge_settlement_airport",
        "primary_risks": "radiative_cooling_depth, cloud_cap, WU_final_verification",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "support only until Tmax settlement notes confirm LFPB",
        "tmin_bias_watch": "primary night-low station, but still TRADING-PILOT until enough closeouts match",
        "narrative_bias": "night physics is separate from the warm daytime feel",
    },
}


def city_profile_for(city_key: str) -> Dict[str, Any]:
    return dict(CITY_WEATHER_PROFILES.get(str(city_key or "").upper(), _unknown_city_profile(city_key)))


def classify_day_wind_role(
    *,
    wind_mps: Optional[float],
    gust_mps: Optional[float] = None,
    wind_dir_deg: Optional[float] = None,
    city_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Classify whether wind helps, caps, or barely affects daytime Tmax."""
    speed = _effective_wind_speed(wind_mps, gust_mps)
    if speed is None:
        return _role("wind_unknown", "insufficient_data", "по ветру не хватает данных; не усиливаем вывод")

    profile = city_profile or {}
    if _is_onshore(wind_dir_deg, profile.get("onshore_wind_bands")) and speed >= 3.0:
        return _role(
            "sea_breeze_cap",
            "caps_tmax",
            "морской поток может срезать верхушку прогрева, даже если солнца достаточно",
        )
    if speed >= 8.0:
        return _role(
            "wind_suppresses_tmax",
            "suppresses_tmax",
            "сильный ветер перемешивает воздух и снимает часть дневного прогрева",
        )
    if speed >= 4.5:
        return _role(
            "breezy_mixing",
            "mixed_effect",
            "ветер держит воздух перемешанным; Tmax возможен, но без свободного рывка",
        )
    if speed <= 2.0:
        return _role(
            "calm_supports_heating",
            "supports_tmax",
            "слабый ветер не мешает воздуху собирать дневной прогрев",
        )
    return _role("light_wind_neutral", "neutral", "ветер слабый или умеренный; сам по себе max не решает")


def classify_night_wind_role(
    *,
    wind_mps: Optional[float],
    gust_mps: Optional[float] = None,
    wind_dir_deg: Optional[float] = None,
    city_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Classify whether wind allows radiative cooling or keeps Tmin higher."""
    speed = _effective_wind_speed(wind_mps, gust_mps)
    if speed is None:
        return _role("night_wind_unknown", "insufficient_data", "по ночному ветру не хватает данных")

    profile = city_profile or {}
    if _is_onshore(wind_dir_deg, profile.get("onshore_wind_bands")) and speed >= 3.0:
        return _role(
            "marine_mixing_holds_tmin",
            "keeps_tmin_higher",
            "морской поток удерживает перемешивание и не даёт ночи провалиться слишком глубоко",
        )
    if speed <= 1.8:
        return _role(
            "calm_radiative_cooling",
            "supports_lower_tmin",
            "штиль даёт радиационному охлаждению работать почти без помех",
        )
    if speed >= 5.0:
        return _role(
            "night_mixing_blocks_cooling",
            "keeps_tmin_higher",
            "ветер ломает приземную инверсию и держит ночной минимум выше",
        )
    return _role(
        "light_night_mixing",
        "limited_cooling",
        "ветер не сильный, но часть глубокого охлаждения он всё равно снимает",
    )


def dewpoint_deficit(temp_c: Optional[float], dewpoint_c: Optional[float]) -> Optional[float]:
    temp = _safe_float(temp_c)
    dew = _safe_float(dewpoint_c)
    if temp is None or dew is None:
        return None
    return round(temp - dew, 2)


def classify_moisture_gate(
    *,
    temp_c: Optional[float] = None,
    dewpoint_c: Optional[float] = None,
    humidity_pct: Optional[float] = None,
    market: str = "tmax",
) -> Dict[str, Any]:
    """Classify humidity/dew point as a support, cap, or uncertainty gate."""
    deficit = dewpoint_deficit(temp_c, dewpoint_c)
    humidity = _safe_float(humidity_pct)
    market = str(market or "tmax").lower()

    if deficit is None and humidity is None:
        return {
            **_role("moisture_unknown", "insufficient_data", "по влаге и точке росы данных недостаточно"),
            "dewpoint_deficit_c": "",
        }

    near_saturation = (deficit is not None and deficit <= 2.0) or (humidity is not None and humidity >= 88.0)
    dry_air = (deficit is not None and deficit >= 8.0) or (humidity is not None and humidity <= 45.0)

    if market == "tmin":
        if near_saturation:
            result = _role(
                "dewpoint_floor_limits_tmin",
                "keeps_tmin_higher",
                "точка росы близко; ниже неё ночь уходит тяжело, Tmin лучше не занижать",
            )
        elif dry_air:
            result = _role(
                "dry_air_supports_cooling",
                "supports_lower_tmin",
                "сухой воздух оставляет запас для ночного охлаждения",
            )
        else:
            result = _role("moisture_neutral_tmin", "neutral", "влага не даёт сильного отдельного сигнала по Tmin")
    else:
        if near_saturation:
            result = _role(
                "humid_heavy_cap",
                "caps_tmax",
                "влажный тяжёлый воздух делает прогрев вязким и режет свободный рывок",
            )
        elif dry_air:
            result = _role(
                "dry_air_supports_heating",
                "supports_tmax",
                "сухой воздух не душит прогрев и помогает собрать дневной максимум",
            )
        else:
            result = _role("moisture_neutral_tmax", "neutral", "влага не является главным ограничителем Tmax")
    return {**result, "dewpoint_deficit_c": "" if deficit is None else deficit}


def _role(role: str, effect: str, reasoning_hint: str) -> Dict[str, str]:
    return {"role": role, "effect": effect, "reasoning_hint": reasoning_hint}


def _effective_wind_speed(wind_mps: Optional[float], gust_mps: Optional[float]) -> Optional[float]:
    wind = _safe_float(wind_mps)
    gust = _safe_float(gust_mps)
    if wind is None and gust is None:
        return None
    if wind is None:
        return gust
    if gust is None:
        return wind
    return max(wind, gust * 0.65)


def _is_onshore(direction: Optional[float], bands: Optional[Sequence[Tuple[float, float]]]) -> bool:
    deg = _safe_float(direction)
    if deg is None or not bands:
        return False
    deg = deg % 360.0
    for start, end in bands:
        start = float(start) % 360.0
        end = float(end) % 360.0
        if start <= end:
            if start <= deg <= end:
                return True
        elif deg >= start or deg <= end:
            return True
    return False


def _safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _unknown_city_profile(city_key: str) -> Dict[str, Any]:
    return {
        "city": str(city_key or "unknown"),
        "profile_type": "unknown",
        "primary_risks": "profile_missing",
        "onshore_wind_bands": [],
        "tmax_bias_watch": "profile missing; do not use city adaptation",
        "tmin_bias_watch": "profile missing; do not use city adaptation",
        "narrative_bias": "keep generic and cautious",
    }

