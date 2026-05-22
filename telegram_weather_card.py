from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: Card Narrator for canonical user-facing Telegram weather cards in the live contour.

import copy
import html
import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

from forecast.project_historical_hint import build_historical_hint_summary
from forecast.project_model_signal import build_model_signal_summary
from forecast.project_range_hint import build_range_hint
from forecast.project_scene_markers import build_today_scene_marker
from project_support_layer_rollout import (
    card_model_signal_enabled,
    card_range_hint_enabled,
    historical_hint_card_enabled,
)
from project_temperature_truth import build_temperature_truth_note
from forecast.project_weather_scene_narrative import build_weather_scene_narrative
from project_wu_history_confirm import build_market_reference_display

_CITY_FLAGS = {
    "LLBG": "🇮🇱",
    "UUWW": "🇷🇺",
    "LTFM": "🇹🇷",
    "EGLC": "🇬🇧",
    "ZSPD": "🇨🇳",
    "RJTT": "🇯🇵",
    "RKSI": "🇰🇷",
    "RKPK": "🇰🇷",
    "EDDM": "🇩🇪",
    "LFPG": "🇫🇷",
    "EPWA": "🇵🇱",
    "EHAM": "🇳🇱",
    "LEMD": "🇪🇸",
    "LTAC": "🇹🇷",
    "EFHK": "🇫🇮",
}

def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> Optional[int]:
    number = _to_float(value)
    if number is None:
        return None
    try:
        return int(round(number))
    except (TypeError, ValueError):
        return None

def _fmt_temp(value: Any) -> str:
    number = _to_float(value)
    return f"{number:.1f}°C" if number is not None else "—"


def _fmt_pct(value: Any) -> str:
    number = _to_float(value)
    return f"{int(round(number))}%" if number is not None else "—"


def _fmt_hpa(value: Any) -> str:
    number = _to_float(value)
    return f"{number:.0f} hPa" if number is not None else "—"


def _fmt_clock(value: Any) -> str:
    if value is None:
        return "нет данных"
    text = str(value).strip()
    if not text:
        return "нет данных"
    if "T" in text:
        text = text.split("T", 1)[-1]
    if " " in text:
        text = text.split()[-1]
    parts = text.split(":")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"{int(parts[0]):02d}:{int(parts[1]):02d}"
    return text[:5]


def _clock_to_hours(value: Any) -> Optional[float]:
    text = _fmt_clock(value)
    if text in {"—", "нет данных"} or ":" not in text:
        return None
    try:
        hours_text, minutes_text = text.split(":", 1)
        return int(hours_text) + int(minutes_text) / 60.0
    except (TypeError, ValueError):
        return None


def _fmt_delta(value: Any, unit: str, digits: int = 1) -> str:
    number = _to_float(value)
    if number is None:
        return "—"
    return f"{number:+.{digits}f}{unit}"


def _fmt_wind_dir(direction_deg: Any) -> str:
    value = _to_float(direction_deg)
    if value is None:
        return "переменный"
    sectors = [
        "северный",
        "северо-восточный",
        "восточный",
        "юго-восточный",
        "южный",
        "юго-западный",
        "западный",
        "северо-западный",
    ]
    idx = int(((value % 360) + 22.5) // 45) % 8
    return sectors[idx]


def _fmt_visibility(value_m: Any) -> str:
    value = _to_float(value_m)
    if value is None:
        return "не указана"
    if value >= 9999:
        return "10+ км"
    if value >= 1000:
        return f"{value / 1000:.1f} км"
    return f"{int(round(value))} м"


def _as_text(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _display_city_name(snapshot: Dict[str, Any]) -> str:
    city = str(snapshot.get("city_name") or "").strip()
    icao = str(snapshot.get("icao") or "").strip().upper()
    if not city:
        return icao
    if any(ch in city for ch in "🇦🇧🇨🇩🇪🇫🇬🇭🇮🇯🇰🇱🇲🇳🇴🇵🇶🇷🇸🇹🇺🇻🇼🇽🇾🇿"):
        return city
    flag = _CITY_FLAGS.get(icao)
    return f"{city} {flag}".strip() if flag else city


def _cloud_base_ft_from_sky(sky_codes: Iterable[str]) -> Optional[int]:
    bases: List[int] = []
    for raw_code in sky_codes or []:
        code = str(raw_code).strip().upper()
        if len(code) < 6:
            continue
        cover = code[:3]
        digits = "".join(ch for ch in code[3:] if ch.isdigit())
        if cover not in {"FEW", "SCT", "BKN", "OVC"} or len(digits) < 3:
            continue
        try:
            bases.append(int(digits[:3]) * 100)
        except ValueError:
            continue
    if not bases:
        return None
    return min(bases)


def _sky_label(sky_codes: Iterable[str], cloud_cover_pct: Any) -> str:
    sky_text = " ".join(str(code).upper() for code in (sky_codes or []))
    if "OVC" in sky_text:
        return "сплошная облачность"
    if "BKN" in sky_text:
        return "значительная облачность"
    if "SCT" in sky_text:
        return "переменная облачность"
    if "FEW" in sky_text:
        return "небольшая облачность"

    cloud_cover = _to_float(cloud_cover_pct)
    if cloud_cover is None:
        return "облачность не определена"
    if cloud_cover <= 15:
        return "почти ясно"
    if cloud_cover <= 40:
        return "небольшая облачность"
    if cloud_cover <= 70:
        return "переменная облачность"
    if cloud_cover <= 90:
        return "значительная облачность"
    return "сплошная облачность"


def _temp_feel(temp_c: Any) -> str:
    temp = _to_float(temp_c)
    if temp is None:
        return "погода читается неполно"
    if temp >= 31:
        return "очень жарко"
    if temp >= 26:
        return "жарко"
    if temp >= 21:
        return "тепло"
    if temp >= 15:
        return "умеренно тепло"
    if temp >= 9:
        return "прохладно"
    if temp >= 3:
        return "холодновато"
    return "холодно"


def _temperature_meaning(temp_c: Any, day_max_c: Any) -> str:
    if _to_float(temp_c) is None:
        return "текущая температура пока не подтвердилась"
    feel = _temp_feel(temp_c)
    if feel in {"жарко", "очень жарко"}:
        return "уже тёплый, рабочий режим"
    if feel in {"тепло", "умеренно тепло"}:
        return "день уже вышел в тёплый режим"
    if feel in {"прохладно", "холодновато"}:
        return "режим пока прохладный"
    return "холодный режим"


def _sentence_start(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    return text[:1].upper() + text[1:]


def _humidity_meaning(humidity_pct: Any) -> str:
    humidity = _to_float(humidity_pct)
    if humidity is None:
        return "влажность не считалась"
    if humidity < 35:
        return "воздух сухой, прогреву не мешает"
    if humidity < 65:
        return "воздух умеренно сухой, без явного тормоза"
    if humidity < 78:
        return "влажность уже чувствуется, прогрев идёт тяжелее"
    return "воздух влажный, лишний разгон температуры даётся труднее"


def _dew_gap_meaning(gap_c: Any, visibility_m: Any = None, cloud_low_pct: Any = None) -> str:
    gap = _to_float(gap_c)
    if gap is None:
        return "дефицит не посчитан"
    if gap >= 10:
        return "воздух сухой, туман и низкая облачность маловероятны"
    if gap >= 6:
        return "воздух не насыщен, запас для прогрева хороший"
    if gap >= 3:
        return "влага уже заметна, облака и дымка могут мешать сильнее"
    visibility = _to_float(visibility_m)
    cloud_low = _to_float(cloud_low_pct)
    if visibility is not None and visibility < 3000:
        return "воздух почти насыщен, риск тумана или дымки уже заметный"
    if cloud_low is not None and cloud_low >= 60:
        return "воздух почти насыщен, низкая облачность может удерживать станцию прохладнее"
    return "воздух почти насыщен, запас на сухой прогрев маленький"


def _pressure_meaning(pressure_hpa: Any, change_hpa: Any) -> str:
    pressure = _to_float(pressure_hpa)
    change = _to_float(change_hpa)
    if change is None:
        if pressure is None:
            return "фон давления читается неполно"
        if pressure >= 1020:
            return "фон спокойный, давление держится высоко"
        if pressure >= 1008:
            return "фон спокойный"
        return "фон чуть мягче обычного, но без тревожного сигнала"
    if change >= 1.5:
        return "давление уверенно растёт, фон скорее спокойный"
    if change >= 0.4:
        return "лёгкий рост, без тревожного сигнала"
    if change > -0.4:
        return "почти без движения, нейтральный фон"
    if change > -1.5:
        return "есть лёгкое падение, фон менее устойчивый"
    return "давление заметно падает, режим выглядит более хрупким"


def _wind_meaning(
    wind_kt: Any,
    gust_kt: Any = None,
    sea_breeze_risk: Optional[str] = None,
    sea_breeze_desc: Optional[str] = None,
) -> str:
    speed = _to_float(wind_kt)
    gust = _to_float(gust_kt)
    risk = str(sea_breeze_risk or "").lower()
    if risk == "high":
        if sea_breeze_desc:
            return sea_breeze_desc
        return "морской ветер уже может локально охлаждать аэропорт"
    if speed is None:
        return "ветровой эффект не определён"
    if speed <= 5:
        base = "ветер слабый, сильного охлаждающего эффекта нет"
    elif speed <= 12:
        base = "ветер умеренный, даёт перемешивание без жёсткого охлаждения"
    elif speed <= 20:
        base = "ветер уже заметный, может съедать часть прогрева"
    else:
        base = "ветер сильный, охлаждающий эффект уже существенный"
    if gust is not None and gust >= speed + 6:
        return f"{base}; порывы добавляют нестабильности"
    return base


def _cloud_meaning(
    *,
    sky_label: str,
    cloud_cover_pct: Any,
    cloud_low_pct: Any,
    sun_status: Optional[str],
) -> str:
    cover = _to_float(cloud_cover_pct)
    low = _to_float(cloud_low_pct)
    if low is not None and low >= 70:
        return "низкая облачность уже заметно режет солнце"
    if cover is None:
        return "влияние облаков оценено неполно"
    if cover <= 20:
        return "небо открытое, свет не режется"
    if cover <= 45:
        return "облака есть, но день не закрывают"
    if cover <= 75:
        return "облака уже съедают часть света"
    if sun_status in {"blocked", "weak"}:
        return "это уже один из главных тормозов прогрева"
    return "облачность заметно прижимает дневной ход"


def _precip_meaning(
    *,
    phenomena: Iterable[str],
    precip_now_mm_h: Any,
    precip_prob_pct: Any,
    precip_sum_mm: Any,
) -> str:
    precip_now = _to_float(precip_now_mm_h)
    precip_prob = _to_float(precip_prob_pct)
    precip_sum = _to_float(precip_sum_mm)
    raw = " ".join(str(code).upper() for code in (phenomena or []))
    if any(token in raw for token in ("TS", "SHRA", "RA", "DZ", "SN")) or (precip_now is not None and precip_now > 0):
        if precip_now is not None and precip_now > 0:
            return f"осадки уже есть ({precip_now:.1f} мм/ч), это прямой тормоз прогрева"
        return "осадки уже отмечаются в наблюдении, фон для прогрева неблагоприятный"
    if precip_prob is not None and precip_prob >= 60:
        if precip_sum is not None and precip_sum > 0:
            return f"осадков сейчас нет, но риск высокий: {int(round(precip_prob))}% и около {precip_sum:.1f} мм"
        return f"осадков сейчас нет, но вероятность уже высокая: {int(round(precip_prob))}%"
    return "осадков нет, осадочного тормоза сейчас не видно"


def _has_precip_signal(snapshot: Dict[str, Any]) -> bool:
    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
    if precip_now is not None and precip_now > 0:
        return True
    phenomena = " ".join(str(code).upper() for code in (snapshot.get("phenomena") or []))
    return any(token in phenomena for token in ("TS", "SHRA", "RA", "DZ", "SN", "GR", "GS"))


def _sun_meaning(status: Optional[str], efficiency: Any, shortwave: Any) -> str:
    eff = _to_float(efficiency)
    sw = _to_float(shortwave)
    if status == "strong":
        if eff is not None and eff >= 0.95:
            return "солнце работает почти без потерь"
        if sw is not None and sw >= 700:
            return "солнце реально работает, день открыт"
        return "солнце реально работает"
    if status == "moderate":
        if eff is not None and eff >= 0.7:
            return "солнце помогает, но без полного разгона"
        if sw is not None and sw >= 350:
            return "прогрев есть, но не в полный рост"
        return "солнце помогает, но без большого запаса"
    if status == "weak":
        if eff is not None and eff <= 0.35:
            return "солнце пробивается слабо, запас на прогрев ограничен"
        if sw is not None and sw <= 250:
            return "солнце работает вполсилы"
        return "солнце слабое, облака режут прогрев"
    if status == "blocked":
        return "солнце почти не работает, быстрый прогрев маловероятен"
    return "уровень солнца оценён неполно"


def _sun_value(status: Optional[str], efficiency: Any, shortwave: Any) -> str:
    if status == "strong":
        return "сильное"
    if status == "moderate":
        return "среднее"
    if status == "weak":
        return "слабое"
    if status == "blocked":
        return "заблокировано"
    return "неполная оценка"


def _trend_meaning(trend_1h: Any, trend_3h: Any, phase: Optional[str]) -> str:
    t1 = _to_float(trend_1h)
    t3 = _to_float(trend_3h)
    if t1 is None and t3 is None:
        return "данных по темпу пока мало"
    focus = t1 if t1 is not None else t3
    if focus is None:
        return "данных по темпу пока мало"
    if phase in {"past_peak", "closing_day"} and focus <= 0:
        return "день уже уходит в closeout, новый сильный рост не виден"
    if focus >= 1.2:
        return "темп сильный, день ускоряется"
    if focus >= 0.5:
        return "ход температуры подтверждается"
    if focus >= 0.1:
        return "рост есть, но без ускорения"
    if focus > -0.3:
        return "ход почти плоский"
    return "станция уже перестала греться"


def _confidence_meaning(confidence: Any) -> str:
    conf = _to_float(confidence)
    if conf is None:
        return "не рассчитана"
    if conf >= 75:
        return f"высокая ({int(round(conf))}%)"
    if conf >= 60:
        return f"средняя ({int(round(conf))}%)"
    return f"ограниченная ({int(round(conf))}%)"


def _determine_regime(snapshot: Dict[str, Any]) -> str:
    phase = str(snapshot.get("temperature_phase") or "")
    sun = str(snapshot.get("sun_status") or "")
    cover = _to_float(snapshot.get("cloud_cover_pct"))
    gap = _to_float(snapshot.get("dewpoint_gap_c"))
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    sea_breeze = str(snapshot.get("sea_breeze_risk") or "").lower()
    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
    phenomena = " ".join(str(code).upper() for code in (snapshot.get("phenomena") or []))

    if phase in {"past_peak", "closing_day"}:
        return "день близок к закрытию"
    if precip_now and precip_now > 0:
        return "осадочный подавленный режим"
    if any(token in phenomena for token in ("TS", "RA", "DZ", "SN")):
        return "влажный нестабильный режим"
    if sea_breeze == "high":
        return "ветреный охлаждающий режим"
    if cover is not None and cover >= 85 and sun in {"weak", "blocked"}:
        return "облачный плоский день"
    if gap is not None and gap >= 6 and sun == "strong" and trend is not None and trend >= 0.5:
        return "сильный прогрев"
    if trend is not None and trend <= 0.1 and cover is not None and cover >= 60:
        return "подавленный прогрев"
    return "смешанный день"


def _level_actionability(snapshot: Dict[str, Any], helps: List[str], hurts: List[str]) -> str:
    phase = str(snapshot.get("temperature_phase") or "")
    confidence = _to_float(snapshot.get("confidence"))
    hours_to_peak = _to_float(snapshot.get("hours_to_peak"))
    base_upside = _to_float(snapshot.get("base_upside_c")) or 0.0
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h")) or 0.0
    cover = _to_float(snapshot.get("cloud_cover_pct")) or 0.0
    humidity = _to_float(snapshot.get("humidity_pct")) or 0.0
    precip_now = _to_float(snapshot.get("precip_now_mm_h")) or 0.0
    severe_drag = (
        precip_now > 0
        or cover >= 80
        or humidity >= 80
        or len(hurts) >= 3
    )
    if phase in {"past_peak", "closing_day"}:
        return "дальнейший добор уже маловероятен"
    if base_upside >= 1.0 and trend >= 0.6 and confidence is not None and confidence >= 70 and len(hurts) <= 1:
        return "следующий уровень выглядит досягаемым"
    if severe_drag and (trend <= 0.3 or confidence is not None and confidence < 70):
        return "следующий уровень пока не подтверждён"
    if base_upside >= 0.5 and trend >= 0.2 and (hours_to_peak is None or hours_to_peak > 0.5):
        if len(hurts) >= 2:
            return "небольшой запас вверх ещё есть, но окно хрупкое"
        return "рост ещё возможен, но нужен следующий апдейт"
    return "сильного импульса вверх пока не видно"


def _level_chance(snapshot: Dict[str, Any]) -> str:
    phase = str(snapshot.get("temperature_phase") or "")
    if phase in {"past_peak", "closing_day"}:
        return "низкий"

    confidence = _to_float(snapshot.get("confidence")) or 0.0
    base_upside = _to_float(snapshot.get("base_upside_c")) or 0.0
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h")) or 0.0
    sun = str(snapshot.get("sun_status") or "")
    precip_now = _to_float(snapshot.get("precip_now_mm_h")) or 0.0
    cover = _to_float(snapshot.get("cloud_cover_pct")) or 0.0
    humidity = _to_float(snapshot.get("humidity_pct")) or 0.0
    low = _to_float(snapshot.get("cloud_low_pct")) or 0.0

    score = 0
    if confidence >= 75:
        score += 2
    elif confidence >= 60:
        score += 1
    if base_upside >= 1.0:
        score += 2
    elif base_upside >= 0.5:
        score += 1
    if trend >= 0.6:
        score += 2
    elif trend >= 0.2:
        score += 1
    if sun in {"strong", "moderate"}:
        score += 1
    if cover >= 75:
        score -= 1
    if low >= 60:
        score -= 1
    if humidity >= 75:
        score -= 1
    if precip_now > 0:
        score -= 2

    if score >= 6:
        return "рабочий"
    if score >= 3:
        return "умеренный"
    return "низкий"


def _day_max_meaning(snapshot: Dict[str, Any]) -> str:
    day_max = _to_float(snapshot.get("day_max_c"))
    forecast_max = _to_float(snapshot.get("forecast_max_c"))
    phase = str(snapshot.get("temperature_phase") or "")
    if day_max is None or forecast_max is None:
        return f"режим дня сейчас: {_determine_regime(snapshot)}"
    gap = forecast_max - day_max
    if phase in {"past_peak", "closing_day"}:
        return "день уже близок к закрытию, новый сильный прирост маловероятен"
    if gap <= 0.4:
        return "аэропорт уже близко к дневному ориентиру"
    if gap <= 1.0:
        return "до дневного ориентира ещё небольшой запас"
    return "до дневного ориентира ещё есть заметный запас"


def _current_max_meaning(snapshot: Dict[str, Any]) -> str:
    day_max = _to_float(snapshot.get("day_max_c"))
    if day_max is None:
        return "текущий максимум ещё не подтверждён"

    phase = str(snapshot.get("temperature_phase") or "")
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    regime = _determine_regime(snapshot)
    forecast_max = _to_float(snapshot.get("forecast_max_c"))

    if phase in {"past_peak", "closing_day"}:
        return "похоже, это уже почти финальная вершина дня"
    if forecast_max is not None and (forecast_max - day_max) <= 0.4:
        return "станция уже почти дошла до своего дневного потолка"
    if trend is not None and trend >= 0.5:
        return "текущий максимум ещё может обновиться"
    if regime in {"облачный плоский день", "подавленный прогрев", "осадочный подавленный режим"}:
        return "это текущая вершина дня, но сценарий вверх сейчас тяжёлый"
    return "это текущая вершина дня, но запас вверх ещё остаётся"


def _build_synopsis(snapshot: Dict[str, Any]) -> str:
    temp_feel = _temp_feel(snapshot.get("temperature_c"))
    humidity = _to_float(snapshot.get("humidity_pct"))
    sky_label = _sky_label(snapshot.get("sky_codes") or [], snapshot.get("cloud_cover_pct"))
    sun = str(snapshot.get("sun_status") or "")
    precip = _to_float(snapshot.get("precip_now_mm_h"))
    phenomena = " ".join(str(code).upper() for code in (snapshot.get("phenomena") or []))

    parts = [temp_feel]
    if humidity is not None:
        if humidity < 40:
            parts.append("суховато")
        elif humidity > 75:
            parts.append("влажно")
    if precip and precip > 0:
        parts.append("идут осадки")
    elif any(token in phenomena for token in ("RA", "DZ", "TS", "SN")):
        parts.append("в осадочном фоне")
    else:
        if "сплошная" in sky_label:
            parts.append("небо закрыто")
        elif "значительная" in sky_label:
            parts.append("облака заметны")
        elif sun in {"strong", "moderate"}:
            parts.append("солнце работает")
    if (
        sun in {"strong", "moderate"}
        and not (precip and precip > 0)
        and all(token not in phenomena for token in ("RA", "DZ", "TS", "SN"))
        and "небо закрыто" not in parts
    ):
        parts.append("день в целом открыт")
    return "Сейчас: " + ", ".join(parts[:4]) + "."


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


def _format_pressure_value(snapshot: Dict[str, Any]) -> str:
    pressure = _fmt_hpa(snapshot.get("pressure_hpa"))
    change = _to_float(snapshot.get("pressure_change_hpa_3h"))
    if pressure == "—":
        return "данных недостаточно"
    if change is not None:
        return f"{pressure}, {_fmt_delta(change, ' hPa')}"
    return pressure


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


def _derive_phase_flags(snapshot: Dict[str, Any]) -> Tuple[bool, bool]:
    phase = str(snapshot.get("temperature_phase") or "")
    hours_to_peak = _to_float(snapshot.get("hours_to_peak"))
    gap_to_ceiling = _temperature_gap_to_ceiling(snapshot)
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


def _build_canonical_scenario(snapshot: Dict[str, Any]) -> Dict[str, Any]:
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


def _build_temperature_field_simple(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, str]:
    temp_text = _format_temperature_value(snapshot)
    if temp_text != "не подтверждена":
        temp_text = f"📍 {temp_text}"
    meaning = _temp_feel(snapshot.get("temperature_c"))
    if scenario.get("growth_state") == "uncertain":
        meaning = f"{meaning}, но ход пока лучше читать осторожно"
    return _field("Температура", temp_text, meaning)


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
    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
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


def _reasoning_driver_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    growth_state = str(scenario.get("growth_state") or "")
    day_regime = str(scenario.get("day_regime") or "")
    main_support_key = str(scenario.get("main_support_key") or "")
    main_limit_key = str(scenario.get("main_limit_key") or "")

    if truth_mode == "source_mismatch":
        return "Текущая температура и рыночный ориентир по максимуму сейчас расходятся."
    if growth_state == "uncertain":
        return "Живая температура и уже записанный максимум пока не дают одной чистой линии."
    if scenario.get("post_peak_flag"):
        return "Основной прогрев, похоже, уже позади."
    if scenario.get("near_cap_flag"):
        return "Фон дня ещё не развалился, но основной запас вверх уже короткий."
    if growth_state == "working" and scenario.get("confidence_band") == "low":
        return "Фон дня ещё рабочий, но сигнал вверх уже не выглядит чистым."

    support_map = {
        "sun_open": "Солнце и открытое небо пока держат день рабочим.",
        "sun_help": "Солнце всё ещё поддерживает дневной ход.",
        "dry_air": "Сухой воздух не мешает прогреву, и фон пока остаётся рабочим.",
        "trend_live": "Локальный ход вверх ещё держится.",
        "wind_ok": "Сильного погодного тормоза по ветру пока не видно.",
    }
    limit_map = {
        "precip": "Осадки уже режут дневной ход.",
        "visibility": "Дымка и плохая видимость делают день тяжелее.",
        "low_cloud": "Низкая облачность сейчас держит день прохладнее.",
        "cloud_block": "Плотные облака уже режут рабочий прогрев.",
        "weak_sun": "Солнце сейчас работает слишком слабо.",
        "wind": "Ветер уже съедает часть прогрева.",
        "humidity": "Влажный воздух держит прогрев тяжелее.",
        "weak_trend": "Темп прогрева сам по себе пока слабый.",
    }

    if growth_state == "working":
        return support_map.get(main_support_key, "Фон дня пока остаётся рабочим.")
    if growth_state == "suppressed":
        return limit_map.get(main_limit_key, "День сейчас идёт тяжело для нового прогрева.")
    if growth_state == "mixed":
        return "Часть факторов ещё помогает дню, но главный тормоз уже заметен."
    if growth_state == "possible":
        return "Фон дня не развалился, но сигнал вверх пока не выглядит чистым."
    if day_regime in {"cloud_suppressed", "wet_suppressed", "wind_limited"}:
        return limit_map.get(main_limit_key, "День сейчас идёт тяжело для нового прогрева.")
    return "Явного драйвера для нового хода вверх сейчас не видно."


def _reasoning_path_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    current_gap = _to_float(scenario.get("current_gap_to_ceiling_c"))

    if truth_mode == "source_mismatch":
        return "Пока источники не сойдутся, этот максимум лучше не считать финальным."
    if scenario.get("growth_state") == "uncertain":
        return "До нового апдейта максимум лучше читать как рабочую отметку, а не как финал."
    if scenario.get("post_peak_flag"):
        return "Даже новый тёплый апдейт отсюда скорее даст только короткий хвост."
    if truth_mode == "pending_confirmation":
        return "Рынок уже видит этот уровень, но день ещё не закрыт."
    if truth_mode == "proxy_only":
        return "Максимум пока остаётся наблюдением, без подтверждения по рыночному источнику."
    if scenario.get("near_cap_flag"):
        return "Даже при следующем апдейте сильное ускорение отсюда выглядит маловероятным."
    if scenario.get("growth_state") == "working":
        if scenario.get("confidence_band") == "low":
            return "Запас вверх ещё может оставаться, но сильный добор отсюда не выглядит чистым."
        if current_gap is not None and current_gap >= 1.0:
            return "До дневного ориентира ещё есть запас, и текущий ход пока не сломан."
        return "Запас вверх ещё есть, но он уже не выглядит большим."
    if scenario.get("growth_state") == "suppressed":
        return "Даже при небольшом запасе по ориентиру день пока не показывает чистого импульса вверх."
    if scenario.get("growth_state") in {"mixed", "possible"}:
        return "Небольшой запас вверх остаётся, но он зависит от следующего чистого апдейта."
    return "Небольшой запас по ориентиру сам по себе ещё не делает сценарий сильным."


def _reasoning_caution_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    diagnostics = scenario.get("support_diagnostics") or {}
    model_summary = diagnostics.get("model_summary") or {}
    model_divergence = str(model_summary.get("model_divergence") or "")
    range_relation = str(diagnostics.get("range_relation") or "")

    if truth_mode in {"source_mismatch", "pending_confirmation", "proxy_only"}:
        return ""
    if scenario.get("confidence_band") == "low":
        if model_divergence == "notable":
            return "Модели тоже заметно расходятся, поэтому вывод лучше держать осторожным."
        if range_relation in {"caution", "mild_caution"}:
            return "Поддерживающие сигналы здесь не дают чистого усиления, поэтому вывод лучше держать осторожным."
        return "По данным это всё ещё хрупкий сценарий, поэтому вывод лучше держать осторожным."
    if model_divergence == "notable":
        return "Модели здесь тоже расходятся, так что запас лучше читать осторожно."
    if range_relation == "caution":
        return "Поддерживающие сигналы пока не усиливают этот сценарий."
    return ""


def _build_reasoning_line(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    sentences = [
        _reasoning_driver_sentence(snapshot, scenario),
        _reasoning_path_sentence(snapshot, scenario),
    ]
    caution = _reasoning_caution_sentence(snapshot, scenario)
    if caution:
        sentences.append(caution)

    cleaned: List[str] = []
    seen = set()
    for sentence in sentences:
        text = _sentence_start(str(sentence or "").strip().rstrip("."))
        if not text:
            continue
        normalized = text.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        cleaned.append(text + ".")

    if not cleaned:
        return "Сценарий дня пока читается неполно."
    return " ".join(cleaned[:3])


def _build_model_signal_line(snapshot: Dict[str, Any]) -> str:
    summary = build_model_signal_summary(
        snapshot.get("model_maxes"),
        model_avg=snapshot.get("model_max_avg"),
        model_range=snapshot.get("model_max_range"),
    )
    return str(summary.get("summary_line") or "Модели: данных недостаточно.")


def _build_range_hint_line(snapshot: Dict[str, Any]) -> str:
    hint = build_range_hint(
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
    return str(hint.get("range_hint") or "Диапазон: данных пока мало, сценарий нейтральный.")


def _build_historical_hint(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    summary = build_historical_hint_summary(
        snapshot,
        scenario=scenario,
        conclusion=scenario.get("conclusion"),
        confidence_band=scenario.get("confidence_band"),
        truth_status=scenario.get("market_truth_mode"),
    )
    return str(summary.get("summary_line") or "🟦 данных недостаточно.")


def _hint_core_text(text: str) -> str:
    cleaned = str(text or "").strip().lower()
    for prefix in ("📊 ", "⚠️ ", "✅ ", "🟦 "):
        if cleaned.startswith(prefix.lower()):
            cleaned = cleaned[len(prefix):]
            break
    return cleaned.rstrip(".").strip()


def _historical_hint_visible(snapshot: Dict[str, Any], historical_hint: str) -> bool:
    if not historical_hint_card_enabled(str(snapshot.get("icao") or "")):
        return False
    core = _hint_core_text(historical_hint)
    if not core or core == "данных недостаточно":
        return False
    return True


def _range_hint_visible(scenario: Dict[str, Any], range_hint: str) -> bool:
    if not card_range_hint_enabled():
        return False
    diagnostics = scenario.get("support_diagnostics") or {}
    relation = str(diagnostics.get("range_relation") or "")
    core = _hint_core_text(range_hint.replace("Диапазон: ", "", 1))
    if not core or "данных пока мало" in core or "сценарий нейтральный" in core:
        return False
    return relation == "aligned"


def _model_signal_visible(model_signal: str) -> bool:
    if not card_model_signal_enabled():
        return False
    core = _hint_core_text(model_signal.replace("Модели: ", "", 1))
    if not core or "данных недостаточно" in core:
        return False
    return True


def _airport_sensor_line(sensor: Dict[str, str]) -> str:
    status = str(sensor.get("status") or "")
    if status == "strong":
        return "репрезентативен"
    if status == "hot_bias":
        return "⚠️ риск завышения — аэропорт сейчас выглядит чуть теплее, чем стоило бы брать как строгий truth"
    if status == "cool_bias":
        return "⚠️ риск занижения — аэропорт может быть прохладнее города, нужна внешняя опора"
    if status == "caution":
        return "⚠️ нужна осторожность — локальные опоры спорят или данные уже стареют"
    return "только с подтверждением"


def _current_max_meaning_from_scenario(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    day_max = _to_float(snapshot.get("day_max_c"))
    if day_max is None:
        return "текущий максимум ещё не подтверждён"
    if scenario.get("max_consistency_state") == "mismatch":
        return "максимум уже записан, но текущая температура заметно ниже — этот MAX лучше читать осторожно"
    if scenario["post_peak_flag"]:
        return "похоже, это уже почти финальная вершина дня"
    if scenario["near_cap_flag"]:
        return "станция уже почти на своей вершине"
    if scenario["growth_state"] == "working":
        return "текущий максимум ещё может обновиться"
    if scenario["growth_state"] == "suppressed":
        return "это текущая вершина дня, но сценарий вверх сейчас тяжёлый"
    return "это текущая вершина дня, но движение ещё не закрыто"


def _day_max_meaning_from_scenario(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    gap = _temperature_gap_to_ceiling(snapshot)
    if gap is None:
        return f"режим дня сейчас: {scenario['regime_label']}"
    if scenario.get("max_consistency_state") == "mismatch":
        return "ориентир есть, но живая температура от него пока далеко"
    if scenario["post_peak_flag"]:
        return "ориентир выше факта теперь только как хвост риска"
    if scenario["near_cap_flag"] or gap <= 0.4:
        return "запас почти выбран"
    if scenario["growth_state"] == "suppressed":
        return "ориентир выше факта, но условия его режут"
    if scenario["growth_state"] == "working":
        return "рабочий запас ещё есть"
    return "запас ещё есть, но не выглядит чистым"


def _derive_helping_factors(snapshot: Dict[str, Any]) -> List[str]:
    factors: List[str] = []
    gap = _to_float(snapshot.get("dewpoint_gap_c"))
    sun = str(snapshot.get("sun_status") or "")
    cover = _to_float(snapshot.get("cloud_cover_pct"))
    low = _to_float(snapshot.get("cloud_low_pct"))
    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    wind = _to_float(snapshot.get("wind_kt"))
    sea_breeze = str(snapshot.get("sea_breeze_risk") or "").lower()

    if gap is not None and gap >= 6:
        factors.append("сухой воздух не душит прогрев")
    if sun in {"strong", "moderate"} and (cover is None or cover <= 45):
        factors.append("день открыт по солнцу и облачности")
    elif sun in {"strong", "moderate"}:
        factors.append("солнце всё ещё помогает дню")
    if not (precip_now is not None and precip_now > 0):
        factors.append("осадочного тормоза сейчас нет")
    if trend is not None and trend >= 0.5 and str(snapshot.get("temperature_phase") or "") not in {"past_peak", "closing_day"}:
        factors.append("температура ещё идёт вверх нормальным темпом")
    if wind is not None and 4 <= wind <= 12 and sea_breeze not in {"medium", "high"}:
        factors.append("ветер не ломает дневной ход")

    deduped: List[str] = []
    seen = set()
    for item in factors:
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    if not deduped:
        return ["Явных драйверов сильного прогрева сейчас почти нет."]
    return deduped[:4]


def _derive_hurting_factors(snapshot: Dict[str, Any]) -> List[str]:
    factors: List[str] = []
    cover = _to_float(snapshot.get("cloud_cover_pct"))
    low = _to_float(snapshot.get("cloud_low_pct"))
    humidity = _to_float(snapshot.get("humidity_pct"))
    gap = _to_float(snapshot.get("dewpoint_gap_c"))
    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
    visibility = _to_float(snapshot.get("visibility_m"))
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    sea_breeze = str(snapshot.get("sea_breeze_risk") or "").lower()
    sea_breeze_desc = snapshot.get("sea_breeze_desc")
    sun = str(snapshot.get("sun_status") or "")
    phase = str(snapshot.get("temperature_phase") or "")
    day_max = _to_float(snapshot.get("day_max_c"))
    forecast_max = _to_float(snapshot.get("forecast_max_c"))

    if phase in {"past_peak", "closing_day"}:
        factors.append("день уже близко к потолку")
    elif day_max is not None and forecast_max is not None and (forecast_max - day_max) <= 0.4:
        factors.append("станция уже почти у дневного потолка")
    if sea_breeze == "high":
        factors.append(str(sea_breeze_desc or "морской ветер может локально прижимать аэропорт"))
    if precip_now is not None and precip_now > 0:
        factors.append("осадки уже режут прогрев")
    if visibility is not None and visibility < 3000:
        factors.append("видимость ограничена, дымка или туман мешают прогреву")
    if low is not None and low >= 60:
        factors.append("низкая облачность держит аэропорт прохладнее")
    elif cover is not None and cover >= 75:
        factors.append("плотная облачность режет солнце")
    if sun in {"weak", "blocked"} and all("солнц" not in item for item in factors):
        factors.append("солнце работает слабо")
    if humidity is not None and humidity >= 70:
        factors.append("воздух слишком влажный")
    elif gap is not None and gap < 3:
        factors.append("дефицит маленький, воздух почти насыщен")
    if _to_float(snapshot.get("wind_kt")) is not None and (_to_float(snapshot.get("wind_kt")) or 0) >= 14:
        factors.append("ветер уже съедает часть прогрева")
    if trend is not None and trend <= 0.1 and phase not in {"past_peak", "closing_day"}:
        factors.append("темп прогрева слабый")

    deduped: List[str] = []
    seen = set()
    for item in factors:
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped[:3]


def _assess_airport_sensor(snapshot: Dict[str, Any]) -> Dict[str, str]:
    quality = _to_float(snapshot.get("airport_quality_score"))
    consensus = str(snapshot.get("airport_consensus_status") or "")
    sea_breeze = str(snapshot.get("sea_breeze_risk") or "").lower()
    conflicts = {str(flag) for flag in (snapshot.get("source_conflict_flags") or [])}
    metar_age = _to_float(snapshot.get("metar_age_min"))

    represent = "Показания аэропорта выглядят репрезентативно."
    bias = "Явного локального смещения по станции не видно."
    suitability = "Как опора для решения: хорошая."

    if sea_breeze == "high" or consensus == "local_cool_bias":
        represent = "Есть риск локального занижения по аэропорту."
        bias = "Морской или локально более холодный поток может удерживать аэропорт ниже города."
        suitability = "Как опора для решения: осторожно, без агрессивного добора."
    elif consensus == "local_hotspot":
        represent = "Есть риск локального завышения по аэропорту."
        bias = "Станция теплее окружения и может выглядеть горячее города."
        suitability = "Как опора для решения: только с подтверждением."
    elif consensus in {"mixed", "insufficient_data"} or quality is not None and quality < 0.55:
        represent = "Аэропортовый датчик сейчас выглядит хрупко."
        bias = "Соседние станции спорят или данных вокруг мало."
        suitability = "Как опора для решения: слабая, лучше ждать подтверждение."
    elif "wu_metar_divergence" in conflicts or "pws_metar_divergence" in conflicts:
        represent = "Есть локальный конфликт между аэропортом и внешними опорами."
        bias = "Часть локальных источников расходится с METAR."
        suitability = "Как опора для решения: рабочая, но с осторожностью."

    if metar_age is not None and metar_age >= 35:
        suitability = "Как опора для решения: осторожно, airport update уже стареет."

    return {
        "summary": represent,
        "bias": bias,
        "suitability": suitability,
    }


def _actionability_conclusion_line(actionability: str) -> str:
    if actionability == "следующий уровень выглядит досягаемым":
        return "Следующий уровень пока выглядит рабочим."
    if actionability == "рост ещё возможен, но нужен следующий апдейт":
        return "Запас вверх ещё есть, но нужен свежий тёплый апдейт."
    if actionability == "небольшой запас вверх ещё есть, но окно хрупкое":
        return "Запас вверх ещё есть, но окно для добора выглядит хрупким."
    if actionability == "дальнейший добор уже маловероятен":
        return "Новый сильный рост уже маловероятен."
    if actionability == "следующий уровень пока не подтверждён":
        return "Следующий уровень пока не подтверждён."
    return "Сильного импульса вверх пока не видно."


def _build_conclusion(snapshot: Dict[str, Any], regime: str, actionability: str, sensor: Dict[str, str]) -> str:
    confidence_line = _confidence_meaning(snapshot.get("confidence"))
    if confidence_line.startswith("уверенность "):
        confidence_clause = _sentence_start(confidence_line)
    elif confidence_line.endswith("."):
        confidence_clause = confidence_line
    else:
        confidence_clause = f"Уверенность {confidence_line}."

    if regime == "сильный прогрев":
        base_line = "День выглядит сильным для прогрева."
    elif regime == "облачный плоский день":
        base_line = "День выглядит плоским и тяжёлым для дальнейшего роста."
    elif regime == "подавленный прогрев":
        base_line = "Прогрев идёт вяло, без сильного запаса вверх."
    elif regime == "ветреный охлаждающий режим":
        base_line = "Погода тёплая, но ветер уже мешает чистому добору."
    elif regime == "осадочный подавленный режим":
        base_line = "Осадки и облачность сейчас прижимают дневной ход."
    else:
        base_line = "День выглядит смешанным: часть факторов помогает, часть тормозит."

    conclusion = f"{base_line} {_actionability_conclusion_line(actionability)} {confidence_clause}"
    if str(snapshot.get("airport_consensus_status") or "") in {"local_hotspot", "local_cool_bias", "mixed"}:
        conclusion += " Аэропорт лучше читать с подтверждением."
    elif "хорошая" in str(sensor.get("suitability") or ""):
        conclusion += " Аэропортовая опора выглядит рабочей."
    return conclusion


def _build_outlook(snapshot: Dict[str, Any], regime: str, actionability: str, hurts: List[str]) -> str:
    phase = str(snapshot.get("temperature_phase") or "")
    day_max = _to_float(snapshot.get("day_max_c"))
    forecast_max = _to_float(snapshot.get("forecast_max_c"))
    chance = _level_chance(snapshot)
    if phase in {"past_peak", "closing_day"}:
        return "Скорее всего день уже почти упёрся: дальше важнее удержание, чем новый рост."
    if regime in {"облачный плоский день", "подавленный прогрев", "осадочный подавленный режим"} or len(hurts) >= 3:
        if actionability in {"следующий уровень пока не подтверждён", "сильного импульса вверх пока не видно"}:
            return "Потолок ещё не выбран, но текущие тормозы держат день тяжёлым для добора."
        return "Небольшой запас вверх ещё есть, но без явного улучшения условий день останется тяжёлым."
    if day_max is not None and forecast_max is not None:
        gap = forecast_max - day_max
        if gap <= 0.4:
            return "Станция уже почти у дневного потолка: новый уровень без свежего импульса маловероятен."
        if chance == "рабочий":
            return "Температура ещё может дотянуться выше: окно для добора пока живое."
        if chance == "умеренный":
            if len(hurts) >= 2:
                return "Запас вверх ещё есть, но мешающие факторы уже делают окно для добора узким."
            return "Ещё есть место для роста, но нужен следующий тёплый апдейт."
    if chance == "низкий":
        return "Потенциал вверх пока слабый: без ускорения следующий уровень не подтверждается."
    return "Сценарий ещё живой, но до следующего уровня нужен чистый апдейт по станции."


def _build_main_limiter(snapshot: Dict[str, Any], hurts: List[str]) -> str:
    main_limiter = str(snapshot.get("main_limiter") or "").strip()
    if main_limiter:
        return main_limiter[:1].upper() + main_limiter[1:]
    for item in hurts:
        cleaned = str(item).strip()
        if cleaned and "явных тормозов" not in cleaned.lower():
            return cleaned[:1].upper() + cleaned[1:]
    if str(snapshot.get("temperature_phase") or "") in {"past_peak", "closing_day"}:
        return "Пик уже пройден, день близок к закрытию."
    return "Явного одного тормоза нет: день ограничивает смесь факторов."


def build_telegram_weather_card(snapshot: Dict[str, Any], mode: str = "standard") -> Dict[str, Any]:
    sky_label = _sky_label(snapshot.get("sky_codes") or [], snapshot.get("cloud_cover_pct"))
    cloud_base_ft = _cloud_base_ft_from_sky(snapshot.get("sky_codes") or [])
    if cloud_base_ft is None:
        cloud_base_ft = snapshot.get("cloud_base_ft")
    cloud_detail_parts = []
    for label, key in (("low", "cloud_low_pct"), ("mid", "cloud_mid_pct"), ("high", "cloud_high_pct")):
        value = _to_float(snapshot.get(key))
        if value is not None:
            cloud_detail_parts.append(f"{label} {int(round(value))}%")
    cloud_detail = ", ".join(cloud_detail_parts)
    dew_gap = snapshot.get("dewpoint_gap_c")
    pressure_change = snapshot.get("pressure_change_hpa_3h")
    wind_dir_text = snapshot.get("wind_dir_text") or _fmt_wind_dir(snapshot.get("wind_dir_deg"))
    scenario = _build_canonical_scenario(snapshot)
    helps = list(scenario["helps"])
    hurts = list(scenario["hurts"])
    sensor = dict(scenario["airport_sensor"])
    actionability = str(scenario["actionability"])
    outlook = str(scenario["next_step_outlook"])
    reasoning = _build_reasoning_line(snapshot, scenario)
    narrative = build_weather_scene_narrative(snapshot, scenario)
    scene_marker = build_today_scene_marker(snapshot, scenario)
    range_hint = _build_range_hint_line(snapshot)
    model_signal = _build_model_signal_line(snapshot)
    historical_hint = _build_historical_hint(snapshot, scenario)
    range_hint_visible = _range_hint_visible(scenario, range_hint)
    historical_hint_visible = _historical_hint_visible(snapshot, historical_hint)
    model_signal_visible = _model_signal_visible(model_signal)
    main_limiter_line = str(scenario["main_limiter_line"])
    conclusion = str(scenario["conclusion"])
    market_reference = build_market_reference_display(
        market_reference_max_c=_to_float(snapshot.get("market_reference_max_c")),
        market_reference_bucket=snapshot.get("market_reference_bucket"),
        market_reference_source=snapshot.get("market_reference_source"),
        market_reference_status=snapshot.get("market_reference_status"),
        market_reference_finalized=bool(snapshot.get("market_reference_finalized")),
        proxy_day_max_c=_to_float(snapshot.get("day_max_c")),
    )
    truth_note = build_temperature_truth_note(
        {
            "resolution_mode": snapshot.get("resolution_mode"),
            "proxy_max_c": snapshot.get("day_max_c"),
            "settlement_source_max_c": snapshot.get("market_reference_max_c"),
            "settlement_source_status": snapshot.get("market_reference_status"),
            "decision_ladder": snapshot.get("temperature_decision_ladder"),
            "alert_status": snapshot.get("temperature_alert_status"),
            "source_divergence_status": snapshot.get("temperature_source_divergence_status"),
            "canonical_max_c": snapshot.get("temperature_truth_max_c"),
        },
        proxy_max_c=_to_float(snapshot.get("day_max_c")),
    )
    if market_reference and truth_note:
        market_reference = dict(market_reference)
        if truth_note.get("detail"):
            existing_detail = str(market_reference.get("detail") or "").strip()
            extra_detail = str(truth_note.get("detail") or "").strip()
            if extra_detail and extra_detail not in existing_detail:
                market_reference["detail"] = (existing_detail + " " + extra_detail).strip()
        if truth_note.get("status_line"):
            market_reference["status_line"] = str(truth_note["status_line"])

    standard_fields = [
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
        standard_fields.append(settlement_field)

    extras = []
    if _to_float(snapshot.get("visibility_m")) is not None:
        extras.append(
            _field(
                "Видимость",
                _fmt_visibility(snapshot.get("visibility_m")),
                (
                    "воздух чистый, видимых ограничений нет"
                    if (_to_float(snapshot.get("visibility_m")) or 0) >= 8000
                    else "видимость урезана, дымка или осадки уже влияют на картину"
                ),
            )
        )
    if _to_float(snapshot.get("anomaly_c")) is not None:
        rarity = str(snapshot.get("anomaly_rarity") or "normal")
        rarity_map = {
            "very_warm": "аномально тёплый день",
            "warm": "день теплее нормы",
            "normal": "день близок к норме",
            "cold": "день холоднее нормы",
            "very_cold": "аномально холодный день",
        }
        extras.append(
            _field(
                "Аномалия к норме",
                _fmt_delta(snapshot.get("anomaly_c"), "°C"),
                rarity_map.get(rarity, "сезонный фон не выбивается сильно"),
            )
        )
    if snapshot.get("next_level_target_c") is not None:
        extras.append(
            _field(
                "Следующий уровень",
                _fmt_temp(snapshot.get("next_level_target_c")),
                actionability,
            )
        )

    fields = list(standard_fields)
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
        "range_hint_visible": range_hint_visible,
        "model_signal": model_signal,
        "model_signal_visible": model_signal_visible,
        "historical_hint": historical_hint,
        "historical_hint_visible": historical_hint_visible,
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
        return _render_structured_quant_weather_card_compact(snapshot)
    if mode != "short":
        return _render_structured_quant_weather_card(snapshot)

    card = build_telegram_weather_card(snapshot, mode=mode)
    city = _as_text(card["city"])
    synopsis = _as_text(card["synopsis"])
    narrative = card.get("narrative") or {}
    conclusion = _as_text(card["conclusion"])
    reasoning = _as_text(str(card.get("reasoning") or "Сценарий дня пока читается неполно."))
    range_hint = _as_text(str(card.get("range_hint") or "Диапазон: данных пока мало, сценарий нейтральный."))
    model_signal = _as_text(str(card.get("model_signal") or "Модели: данных недостаточно."))
    historical_hint = _as_text(str(card.get("historical_hint") or "🟦 данных недостаточно."))
    range_hint_visible = bool(card.get("range_hint_visible"))
    model_signal_visible = bool(card.get("model_signal_visible"))
    historical_hint_visible = bool(card.get("historical_hint_visible"))

    if mode == "short":
        return "\n".join(
            [
                f"<b>{city}</b>",
                synopsis,
                f"<b>Вывод:</b> {conclusion}",
            ]
        )

    lines = [f"<b>{city}</b>"]
    for header_line in card.get("header_lines") or []:
        lines.append(_as_text(header_line))
    if card.get("scene_marker"):
        lines.append(f"🎬 <b>СЦЕНА СЕГОДНЯ:</b> {_as_text(card['scene_marker'])}")
    lines.extend(["", synopsis])
    if card.get("user_takeaway"):
        lines.append(f"<b>Главное:</b> {_as_text(card['user_takeaway'])}")
    if card.get("temperature_plain"):
        lines.append(_as_text(card["temperature_plain"]))
    if card.get("growth_condition"):
        lines.append(f"<b>Что должно измениться:</b> {_as_text(card['growth_condition'])}")
    lines.append("")
    lines.append(f"<b>Сцена:</b> {_as_text(narrative.get('scene') or 'Сценарий дня пока читается неполно.')}")
    lines.append(f"<b>Движение:</b> {_as_text(narrative.get('motion') or 'Движение дня пока не подтверждено.')}")
    lines.append("<b>Силы дня:</b>")
    lines.append(_as_text(narrative.get("driver") or "Главный двигатель пока не выражен."))
    lines.append(_as_text(narrative.get("tension") or "Главное напряжение пока не подтверждено."))
    lines.append(f"<b>Траектория:</b> {_as_text(narrative.get('trajectory') or 'Нужен следующий апдейт.')}")
    lines.append(f"<b>Смысл для max:</b> {_as_text(narrative.get('meaning') or 'Максимум читаем через текущий truth state.')}")
    lines.append("")

    lines.append("<b>Основа</b>")
    for field in card["fields"]:
        lines.append(
            f"<b>{_as_text(field['label'])}:</b> {_as_text(field['value'])} — {_as_text(field['meaning'])}"
        )

    lines.append("")
    lines.append(f"<b>Почему:</b> {reasoning}")
    if range_hint_visible:
        lines.append("")
        lines.append(f"<b>Диапазон:</b> {range_hint.replace('Диапазон: ', '', 1)}")
    if model_signal_visible:
        lines.append("")
        lines.append(f"<b>Модели:</b> {model_signal.replace('Модели: ', '', 1)}")
    if historical_hint_visible:
        lines.append("")
        lines.append(f"<b>Исторический хвост:</b> {historical_hint}")
    lines.append("")
    lines.append("<b>Вывод</b>")
    lines.append(conclusion)
    lines.append("")
    lines.append(f"<b>Аэропорт:</b> {_as_text(_airport_sensor_line(card['airport_sensor']))}.")
    return "\n".join(lines)


def _first_present(snapshot: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = snapshot.get(key)
        if value is not None and value != "":
            return value
    return None


def _fmt_card_temp(value: Any) -> str:
    number = _to_float(value)
    return f"{number:.1f}°C" if number is not None else "нет данных"


def _bold_temperature_text(text: str) -> str:
    if text in {"", "—", "нет данных"}:
        return text
    return f"<b>{_as_text(text)}</b>"


def _fmt_card_temp_bold(value: Any) -> str:
    return _bold_temperature_text(_fmt_card_temp(value))


def _fmt_card_prob(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return "нет данных"
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.0f}%"


def _fmt_bucket_label(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return "—"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}°C"
    return f"{number:.1f}°C"


def _fmt_bucket_label_bold(value: Any) -> str:
    return _bold_temperature_text(_fmt_bucket_label(value))


def _target_bucket_from_snapshot(snapshot: Dict[str, Any]) -> Optional[float]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        context = {}
    probabilities = context.get("probabilities") or {}
    if not isinstance(probabilities, dict):
        probabilities = {}
    return _to_float(
        _first_present(
            probabilities,
            "strike_c",
        )
        or _first_present(
            context,
            "target_strike_c",
            "canonical_bucket",
        )
        or _first_present(
            snapshot,
            "target_strike",
            "market_strike",
            "market_reference_bucket",
            "temperature_truth_bucket",
        )
    )


def _bucket_temperature_context(snapshot: Dict[str, Any], *, include_boundary: bool) -> str:
    target = _target_bucket_from_snapshot(snapshot)
    if target is None:
        return ""
    upper = target + 1.0
    parts = [f"T {_fmt_bucket_label_bold(target)} → сосед {_fmt_bucket_label_bold(upper)}"]
    if include_boundary:
        parts.append(f"граница {_fmt_bucket_label_bold(target + 0.5)}")
    return " (" + ", ".join(parts) + ")"


def _bucket_probability_line(snapshot: Dict[str, Any]) -> Optional[str]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        return None
    probabilities = context.get("probabilities") or {}
    if not isinstance(probabilities, dict):
        return None
    if probabilities.get("p_bucket_current") is None:
        return None

    strike = _to_float(probabilities.get("strike_c") or context.get("target_strike_c"))
    if strike is None:
        return None
    lower = _fmt_bucket_label_bold(strike - 1.0)
    current = _fmt_bucket_label_bold(strike)
    upper = _fmt_bucket_label_bold(strike + 1.0)
    sample_size = _to_float(probabilities.get("calibration_sample_size"))
    sample_text = f", n={int(round(sample_size))}" if sample_size is not None else ""
    tail_note = ""
    if probabilities.get("evt_tail_diagnostic_flag"):
        tail_note = ", tail-check"
    return (
        f"• Бакеты L/C/U: {lower} {_fmt_card_prob(probabilities.get('p_bucket_lower'))} / "
        f"{current} {_fmt_card_prob(probabilities.get('p_bucket_current'))} / "
        f"{upper} {_fmt_card_prob(probabilities.get('p_bucket_upper'))} "
        f"(shadow{sample_text}{tail_note})"
    )


def _exact_bucket_probability(snapshot: Dict[str, Any], target_strike: Any) -> Optional[float]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        return None
    operator = str(context.get("market_contract_operator") or "exact").strip().lower()
    if operator not in {"", "exact"}:
        return None
    probabilities = context.get("probabilities") or {}
    if not isinstance(probabilities, dict):
        return None
    current_prob = _to_float(probabilities.get("p_bucket_current"))
    context_strike = _to_float(probabilities.get("strike_c") or context.get("target_strike_c"))
    strike = _to_float(target_strike)
    if current_prob is None or context_strike is None or strike is None:
        return None
    if abs(context_strike - strike) > 0.05:
        return None
    return current_prob


def _display_probability_and_edge(
    snapshot: Dict[str, Any],
    target_strike: Any,
    *,
    quant_has_base: bool,
) -> Tuple[str, str, str]:
    exact_prob = _exact_bucket_probability(snapshot, target_strike)
    market_prob = _to_float(snapshot.get("market_implied_prob"))
    if market_prob is not None and abs(market_prob) <= 1.0:
        market_pct = market_prob * 100.0
    else:
        market_pct = market_prob
    if exact_prob is not None:
        exact_pct = exact_prob * 100.0 if abs(exact_prob) <= 1.0 else exact_prob
        edge_pct = exact_pct - market_pct if market_pct is not None else None
        label = f"{_fmt_card_prob(exact_prob)} (exact bucket)"
        edge = _fmt_card_edge(edge_pct if edge_pct is not None else snapshot.get("edge_pct"))
        return label, edge, "exact"
    if quant_has_base:
        return _fmt_card_prob(snapshot.get("bot_true_prob")), _fmt_card_edge(snapshot.get("edge_pct")), "threshold"
    return "история молчит", _fmt_card_edge(snapshot.get("edge_pct")), "missing"


def _upside_bucket_warning_line(snapshot: Dict[str, Any], target_strike: Any) -> Optional[str]:
    target = _to_float(target_strike)
    if target is None:
        return None
    scenario_values = [
        _to_float(snapshot.get("anchor_tmax_c") or snapshot.get("gamma_anchor_tmax")),
        _to_float(snapshot.get("parallel_consensus_max_c")),
        _to_float(snapshot.get("monte_carlo_p50_tmax_c")),
        _to_float(snapshot.get("forecast_max_c")),
    ]
    warmest = max([value for value in scenario_values if value is not None], default=None)
    if warmest is None or warmest - target < 1.0:
        return None
    return (
        f"• Верхний риск: сценарии смотрят до ~{_fmt_card_temp_bold(warmest)}; "
        f"{_fmt_bucket_label_bold(target)} не читать как уверенный финал"
    )


def _boundary_risk_display_line(snapshot: Dict[str, Any]) -> Optional[str]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        context = {}
    status = str(
        _first_present(
            context,
            "boundary_risk_status",
        )
        or snapshot.get("boundary_risk_status")
        or ""
    ).strip().lower()
    if not status:
        return None
    label_map = {
        "high": "высокий",
        "medium": "средний",
        "low": "низкий",
    }
    label = label_map.get(status, _humanize_token(status))
    margin = _to_float(_first_present(context, "boundary_margin_c") or snapshot.get("boundary_margin_c"))
    gap = _to_float(_first_present(context, "gap_to_next_bucket_c") or snapshot.get("boundary_gap_to_next_bucket_c"))
    details: List[str] = []
    if margin is not None:
        details.append(f"от контракта до границы {margin:.1f}°C")
    if gap is not None:
        details.append(f"до следующего бакета {gap:.1f}°C")
    suffix = f" ({', '.join(details)})" if details else ""
    return f"• Риск границы: {label}{suffix}"


def _truth_status_display_line(snapshot: Dict[str, Any]) -> Optional[str]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        context = {}
    truth_status = str(
        context.get("truth_status")
        or snapshot.get("temperature_truth_contract_status")
        or snapshot.get("temperature_truth_status")
        or ""
    ).strip()
    canonical = str(context.get("canonical_status") or snapshot.get("temperature_truth_status") or "").strip()
    max_value = _first_present(context, "canonical_max_c") or snapshot.get("temperature_truth_max_c")
    if not truth_status and not canonical:
        return None
    lowered = truth_status.lower()
    if lowered == "market_confirmed" or canonical == "settlement_finalized":
        label = "confirmed"
        meaning = "можно читать как подтверждённый максимум"
    elif lowered == "source_mismatch":
        label = "conflict"
        meaning = "источники спорят, финальный бакет не фиксируем"
    elif (
        lowered in {"pending_confirmation", "proxy_only", "display_only", "candidate"}
        or "proxy" in canonical.lower()
        or "open" in canonical.lower()
    ):
        label = "provisional"
        meaning = "это ещё кандидат, ждём подтверждение WU/рынка"
    else:
        label = _humanize_token(truth_status or canonical)
        meaning = "статус максимума уточняется"
    value = _fmt_card_temp_bold(max_value)
    return f"• Статус max: {label} | {value} — {meaning}"


def _fmt_card_edge(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return "рынок не дал цену"
    if abs(number) <= 1.0:
        number *= 100.0
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.0f}%"


def _fmt_card_units(value: Any, grade: str) -> str:
    number = _to_float(value)
    if number is None:
        number = {"A": 3.0, "B": 1.5, "C": 0.5, "D": 0.0}.get(str(grade or "").upper(), 0.0)
    return f"{number:.1f}"


def _fmt_card_usd(value: Any, units: str) -> str:
    number = _to_float(value)
    if number is None:
        unit_number = _to_float(units) or 0.0
        number = unit_number * 1.0
    return f"{number:.2f}"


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
    local_time = str(snapshot.get("local_time") or "")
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


def _meaningful_gate_status(value: Any, *, gate_name: str = "") -> str:
    text = str(value or "").strip()
    upper = text.upper()
    if "SOURCE DISAGREEMENT" in upper:
        return "🔴 источники спорят"
    if "MISSING" in upper or "NULL" in upper:
        return "🔴 нет надёжных данных"
    if "BLOCK" in upper or "CLOSED" in upper:
        return "🔴 закрыто"
    if "PRE-MARKET" in upper or "WATCH" in upper:
        return "🟡 наблюдаем, вход ещё рано"
    if "SNIPER" in upper:
        return "🟢 открыто: окно входа"
    if "OPEN" in upper:
        return "🟢 открыто"
    if "PASS" in upper:
        return "🟢 проверка пройдена"
    if text:
        return _humanize_token(text)
    return "ожидание данных"


def _meaningful_trading_status(value: Any, *, blocked: bool = False) -> str:
    if blocked:
        return "🔴 вход запрещён: источники ненадёжны"
    text = str(value or "").strip()
    key = text.lower().replace(" ", "_")
    mapping = {
        "morning_build": "утро: собираем ход дня, вход только после подтверждения",
        "pre_market": "рано для сделки: ждём рабочее окно",
        "watch": "наблюдение: рынок ещё не подтверждён",
        "tracking": "наблюдение: день развивается",
        "peak_search": "поиск дневного максимума",
        "open": "🟢 можно рассматривать вход",
        "stable": "🟢 стабильный сценарий",
        "unstable": "🟠 нестабильно: нужен меньший размер или ожидание",
        "stalling": "🟡 рост замедляется",
        "peak_locked": "🔒 пик почти зафиксирован",
        "blocked": "🔴 вход запрещён",
    }
    return mapping.get(key, _humanize_token(text or "ожидание данных"))


def _meaningful_bias(value: Any) -> str:
    text = str(value or "").strip()
    key = text.lower().replace(" ", "_")
    mapping = {
        "target_heating": "за продолжение прогрева",
        "heating": "температура ещё может расти",
        "cooling": "прогрев сломан, выше идти трудно",
        "flat": "флэт: рынок лучше не догонять",
        "wait": "ждать подтверждения",
        "no_trade": "сделку пропускаем",
        "ожидание_данных": "ждём подтверждения",
    }
    return mapping.get(key, _humanize_token(text or "ждём подтверждения"))


def _meaningful_rr_status(value: Any, *, blocked: bool = False) -> str:
    if blocked:
        return "вход запрещён до восстановления источников"
    text = str(value or "").strip()
    key = text.lower()
    if not text or "ожидание" in key:
        return "ждём цену рынка"
    if "poor" in key or "плох" in key:
        return "цена плохая: риск/прибыль не нравится"
    if "dead" in key:
        return "цена выглядит как мёртвый рынок"
    if "ok" in key or "pass" in key or "допуст" in key:
        return "цена допустима"
    return _humanize_token(text)


def _meaningful_grade(grade: str) -> str:
    letter = str(grade or "D").strip().upper()[:1] or "D"
    mapping = {
        "A": "A: сильный сигнал, полный dry-run размер",
        "B": "B: рабочий сигнал, стандартный размер",
        "C": "C: слабый сигнал, только малый размер",
        "D": "D: не входить",
    }
    return mapping.get(letter, f"{letter}: осторожно")


def _humanize_token(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "ожидание данных"
    replacements = {
        "soft_confirmed": "мягко подтверждено",
        "confirmed": "подтверждено",
        "waiting_market": "ждём рынок",
        "no_market": "рынок не найден",
        "source_degraded": "источники ослаблены",
        "BLOCKED": "заблокировано",
        "OPEN": "открыто",
        "PASS": "проверка пройдена",
        "WAIT": "ждать",
    }
    if text in replacements:
        return replacements[text]
    lowered = text.lower()
    if lowered in replacements:
        return replacements[lowered]
    text = text.replace("_", " ").replace("-", " ")
    text = text.replace("SNIPER WINDOW", "окно входа")
    text = text.replace("PRE MARKET", "раннее наблюдение")
    return text


def _card_city_header(snapshot: Dict[str, Any]) -> str:
    icao = str(snapshot.get("icao") or "").upper()
    city = str(_first_present(snapshot, "city_name", "city") or icao or "CITY").strip()
    flag = _CITY_FLAGS.get(icao, "")
    if flag and flag not in city:
        city = f"{city} {flag}"
    return f"{_as_text(city)} ({_as_text(icao)})"


def _weather_description(snapshot: Dict[str, Any]) -> str:
    explicit = _first_present(snapshot, "weather_description", "weather_description_ru")
    if explicit:
        return _as_text(str(explicit))
    return _as_text(_sky_label(snapshot.get("sky_codes") or [], snapshot.get("cloud_cover_pct")))


def _physics_profile(snapshot: Dict[str, Any]) -> str:
    profile = _first_present(
        snapshot,
        "physics_profile",
        "physics_profile_modifier",
        "physics_modifier",
        "sea_breeze_desc",
        "main_limiter",
        "primary_driver",
    )
    return _as_text(str(profile or "нейтральный профиль"))


def _physics_taf_brief_lines(snapshot: Dict[str, Any]) -> List[str]:
    raw = snapshot.get("physics_taf_brief")
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [line.strip() for line in raw.splitlines()]
    elif isinstance(raw, (list, tuple)):
        items = [str(line or "").strip() for line in raw]
    else:
        return []
    return [_as_text(line) for line in items if line][:7]


def _current_weather_scene_line(snapshot: Dict[str, Any]) -> str:
    parts: List[str] = []

    if snapshot.get("closeout_mode") or snapshot.get("peak_locked") or str(snapshot.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}:
        parts.append("день уже близок к закрытию")

    temp = _to_float(_first_present(snapshot, "temperature_c", "live_temp", "current_temp_c"))
    day_max = _to_float(_first_present(snapshot, "wu_daily_max_c", "day_max_c", "market_reference_max_c"))
    if temp is not None and day_max is not None:
        if day_max - temp <= 0.2:
            parts.append(f"{_fmt_card_temp(temp)} у максимума дня")
        else:
            parts.append(f"{_fmt_card_temp(temp)}, максимум уже {_fmt_card_temp(day_max)}")
    elif temp is not None:
        parts.append(f"{_fmt_card_temp(temp)} сейчас")

    trend = _to_float(_first_present(snapshot, "temperature_trend_1h_c_per_h", "temp_trend_1h_c_per_h"))
    if trend is not None:
        if abs(trend) > 8.0:
            parts.append("резкий скачок датчика, ждём следующую точку")
        elif trend >= 0.7:
            parts.append(f"быстро греется ({trend:+.1f}°C/ч)")
        elif trend >= 0.2:
            parts.append(f"медленно греется ({trend:+.1f}°C/ч)")
        elif trend <= -0.3:
            parts.append(f"остывает ({trend:+.1f}°C/ч)")
        else:
            parts.append("ход почти плоский")

    wind = _to_float(snapshot.get("wind_kt"))
    if wind is not None:
        direction = str(snapshot.get("wind_dir_text") or _fmt_wind_dir(snapshot.get("wind_dir_deg"))).strip()
        if wind >= 18:
            parts.append(f"сильный {direction} ветер {wind:.0f} kt")
        elif wind >= 10:
            parts.append(f"{direction} ветер {wind:.0f} kt")
        else:
            parts.append(f"слабый ветер {wind:.0f} kt")

    cover = _to_float(snapshot.get("cloud_cover_pct"))
    sun_status = str(snapshot.get("sun_status") or "").strip().lower()
    shortwave = _to_float(snapshot.get("sun_shortwave_wm2"))
    if cover is not None:
        if cover <= 25:
            parts.append("небо открыто")
        elif cover <= 60:
            parts.append(f"облака частично ({cover:.0f}%)")
        else:
            parts.append(f"облачность давит ({cover:.0f}%)")
    elif sun_status in {"strong", "good"}:
        parts.append("солнце работает")
    elif sun_status in {"blocked", "weak"}:
        parts.append("солнце слабое")
    elif shortwave is not None and shortwave >= 550:
        parts.append("солнце работает")

    humidity = _to_float(snapshot.get("humidity_pct"))
    dew_gap = _to_float(snapshot.get("dewpoint_gap_c"))
    if dew_gap is not None:
        if dew_gap >= 8:
            parts.append("воздух сухой")
        elif dew_gap <= 3:
            parts.append("влажно, прогрев тяжелее")
    elif humidity is not None:
        if humidity >= 80:
            parts.append("очень влажно")
        elif humidity <= 45:
            parts.append("воздух сухой")

    precip_now = _to_float(snapshot.get("precip_now_mm_h"))
    phenomena = [str(item).upper() for item in (snapshot.get("phenomena") or [])]
    if precip_now is not None and precip_now > 0:
        parts.append(f"идут осадки {precip_now:.1f} мм/ч")
    elif any("RA" in item or "SH" in item or "TS" in item for item in phenomena):
        parts.append("есть осадочные признаки")

    if not parts:
        return "• Сейчас: живых деталей по станции пока мало"
    return "• Сейчас: " + _as_text("; ".join(parts[:5]))


def _compact_contract_compat_line(snapshot: Dict[str, Any]) -> str:
    current = _first_present(snapshot, "temperature_c", "live_temp", "current_temp_c")
    day_max = _first_present(snapshot, "wu_daily_max_c", "day_max_c", "market_reference_max_c")
    why = _weather_description(snapshot)
    airport = str(_first_present(snapshot, "airport_consensus_summary", "airport_truth_line", "source") or "источники читаются через проверку").strip()
    airport = airport.replace("Airport source:", "Источник аэропорта:")
    return _truncate_card_line(
        f"• <b>Температура:</b> {_fmt_card_temp_bold(current)}; "
        f"<b>Максимум дня:</b> {_fmt_card_temp_bold(day_max)}; "
        f"<b>Почему:</b> {_as_text(why)}; <b>Вывод</b>; "
        f"<b>Аэропорт:</b> {_as_text(airport)}",
        240,
    )


def _confidence_contract_compat_line(snapshot: Dict[str, Any]) -> str:
    confidence = _first_present(snapshot, "confidence", "confidence_pct", "confidence_percent")
    confidence_value = _to_float(confidence)
    if confidence_value is None:
        confidence_text = "нет данных"
    else:
        confidence_text = f"{confidence_value:.0f}%"
    return f"• <b>Уверенность:</b> {_as_text(confidence_text)}"


def _monte_carlo_range_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if snapshot.get("monte_carlo_available") is False:
        base_days = _to_float(_first_present(snapshot, "monte_carlo_base_days", "mc_base_days"))
        min_base_days = _to_float(_first_present(snapshot, "monte_carlo_min_base_days", "mc_min_base_days")) or 8
        method = str(_first_present(snapshot, "monte_carlo_method", "mc_method") or "").strip()
        if base_days is not None:
            return f"• 🎲 MC: мало базы {int(base_days)}/{int(min_base_days)} дней"
        if method:
            return f"• 🎲 MC: нет входных данных ({_as_text(method)})"
        return None
    p50 = _to_float(_first_present(snapshot, "monte_carlo_p50_tmax_c", "mc_p50_tmax_c"))
    p80 = _to_float(_first_present(snapshot, "monte_carlo_p80_tmax_c", "mc_p80_tmax_c"))
    p95 = _to_float(_first_present(snapshot, "monte_carlo_p95_tmax_c", "mc_p95_tmax_c"))
    if p50 is None or p80 is None or p95 is None:
        return None
    base_days = _first_present(snapshot, "monte_carlo_base_days", "mc_base_days")
    sims = _first_present(snapshot, "monte_carlo_simulations", "mc_simulations")
    meta = f" (база {int(_to_float(base_days) or 0)})" if base_days else ""
    return (
        f"• 🎲 MC: P50 {_fmt_card_temp_bold(p50)} / "
        f"P80 {_fmt_card_temp_bold(p80)} / P95 {_fmt_card_temp_bold(p95)}{meta}"
    )


def _monte_carlo_strike_line(snapshot: Dict[str, Any], target_strike: Any) -> Optional[str]:
    probabilities = snapshot.get("monte_carlo_strike_probabilities") or {}
    if not isinstance(probabilities, dict):
        return None
    strike = _to_float(target_strike)
    if strike is None:
        return None
    value = probabilities.get(f"{strike:.1f}")
    if value is None:
        return None
    return f"• 🎲 Monte Carlo: P(≥{_fmt_card_temp_bold(strike)}) = {_fmt_card_prob(value)}"


def _scenario_center_line(snapshot: Dict[str, Any]) -> Optional[str]:
    base = _to_float(_first_present(snapshot, "projected_tmax", "forecast_max_c", "predicted_max"))
    consensus = _to_float(snapshot.get("parallel_consensus_max_c"))
    mc_p50 = _to_float(_first_present(snapshot, "monte_carlo_p50_tmax_c", "mc_p50_tmax_c"))
    candidates = [value for value in (consensus, mc_p50) if value is not None]
    if base is None or not candidates:
        return None
    center = max(candidates)
    if center - base < 0.5:
        return None
    delta = center - base
    sources = []
    if consensus is not None and consensus - base >= 0.5:
        sources.append(f"consensus {_fmt_card_temp_bold(consensus)}")
    if mc_p50 is not None and mc_p50 - base >= 0.5:
        sources.append(f"MC P50 {_fmt_card_temp_bold(mc_p50)}")
    source_text = ", ".join(sources) if sources else "сценарные слои выше базы"
    delta_text = f"+{delta:.1f}°C к базе"
    return f"• Сценарный центр: ~{_fmt_card_temp_bold(center)} ({delta_text}; {source_text})"


def _regime_memory_line(snapshot: Dict[str, Any]) -> Optional[str]:
    state = str(_first_present(snapshot, "day_state", "day_state_state") or "").strip().upper()
    phase = str(snapshot.get("temperature_phase") or "").strip().lower()
    boundary_status = str(snapshot.get("boundary_risk_status") or "").strip().lower()
    boundary_margin = _to_float(snapshot.get("boundary_margin_c"))
    remaining_gain = _to_float(_first_present(snapshot, "day_state_remaining_gain_c", "base_upside_c", "growth_potential_c"))
    summary = str(
        _first_present(
            snapshot,
            "day_state_summary",
            "weather_regime_summary",
            "trajectory_line",
        )
        or ""
    ).strip()

    if boundary_status == "high" or (
        boundary_status == "medium"
        and boundary_margin is not None
        and boundary_margin <= 0.25
    ):
        label = "boundary trap"
        meaning = "рядом граница бакета, соседний исход легко оживает одним апдейтом"
    elif state == "PEAK_LOCKED" or phase in {"past_peak", "closing_day"}:
        label = "past peak"
        meaning = "основной пик уже выбран, верхний сосед теперь только хвост риска"
    elif state in {"ACCELERATING", "BUILDING"} or (
        remaining_gain is not None
        and remaining_gain >= 0.8
        and phase not in {"past_peak", "closing_day", "near_peak"}
    ):
        label = "растущий день"
        meaning = "прогрев ещё жив, следующий METAR/WU важнее старого ориентира"
    elif state in {"STALLING", "UNSTABLE"} or phase == "near_peak" or (
        remaining_gain is not None
        and remaining_gain <= 0.4
    ):
        label = "capped"
        meaning = "запас вверх маленький или день тормозится, верхний бакет читаем осторожно"
    elif not state and not phase and not summary:
        return None
    else:
        label = "смешанный день"
        meaning = "нет чистого ускорения или закрытия, ждём подтверждающий апдейт"

    temp_context = _bucket_temperature_context(snapshot, include_boundary=(label == "boundary trap"))
    return f"• Режим-память: <b>{_as_text(label)}</b>{temp_context} — {_as_text(meaning)}"


def _exact_bucket_reliability_line(snapshot: Dict[str, Any]) -> Optional[str]:
    info = snapshot.get("exact_bucket_reliability") or {}
    if not isinstance(info, dict):
        return None
    sample_size = _to_float(info.get("n"))
    if sample_size is None or sample_size <= 0:
        return None

    hit_rate = _to_float(info.get("hit_rate"))
    trap_rate = _to_float(info.get("tradable_upper_neighbor_trap_rate"))
    forecast_above = _to_float(info.get("forecast_above_truth_rate"))
    model_above = _to_float(info.get("model_above_truth_rate"))

    if sample_size < 20:
        label = "мало истории"
        meaning = "городская память ещё тонкая, не делаем сильный вывод"
    elif trap_rate is not None and trap_rate >= 0.12:
        label = "верхний сосед опасен"
        meaning = "история часто показывала ложный добор на следующий градус"
    elif (
        (forecast_above is not None and forecast_above >= 0.60)
        or (model_above is not None and model_above >= 0.60)
    ):
        label = "модель склонна завышать"
        meaning = "сценарный верх читаем как риск, а не как основной финал"
    elif hit_rate is not None and hit_rate >= 0.62 and (trap_rate is None or trap_rate <= 0.06):
        label = "город читается ровнее"
        meaning = "по прошлым точным бакетам шум ниже, но подтверждение всё равно важно"
    elif hit_rate is not None and hit_rate < 0.45:
        label = "город шумный"
        meaning = "точный бакет часто менялся, без свежего WU/METAR лучше не спешить"
    else:
        label = "нейтральная память"
        meaning = "особого перекоса по точным бакетам пока не видно"

    stats = [f"n={int(round(sample_size))}"]
    if trap_rate is not None:
        stats.append(f"ловушки {_fmt_card_prob(trap_rate)}")
    temp_context = _bucket_temperature_context(snapshot, include_boundary=False)
    return f"• Память бакетов: <b>{_as_text(label)}</b>{temp_context} ({', '.join(stats)})"


def _anchor_source_label(snapshot: Dict[str, Any]) -> str:
    source = str(_first_present(snapshot, "gamma_anchor_source", "anchor_source") or "").strip()
    status = str(_first_present(snapshot, "gamma_anchor_status", "anchor_status") or "").strip()
    if source == "gamma_anchors_live_cache":
        label = "заморожен утром"
    elif source == "open_meteo_daily_forecast":
        label = "live forecast"
    elif source == "missing_live_anchor":
        label = "не получен"
    else:
        label = _humanize_token(source or "источник не указан")
    if status and status not in {"exact_station_day_cache", "live_forecast_fallback"}:
        label = f"{label}, {_humanize_token(status)}"
    return label


def _open_meteo_anchor_line(snapshot: Dict[str, Any]) -> str:
    value = _first_present(snapshot, "anchor_tmax_c", "gamma_anchor_tmax", "morning_anchor_tmax")
    target_date = _first_present(snapshot, "gamma_anchor_target_local_date", "target_local_date", "local_date")
    date_text = f" на {_as_text(str(target_date))}" if target_date else ""
    return (
        f"• Прогноз Open-Meteo{date_text}: {_fmt_card_temp_bold(value)} "
        f"({_as_text(_anchor_source_label(snapshot))})"
    )


def _market_leader_conflict_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if not snapshot.get("market_leader_conflict"):
        return None
    label = str(snapshot.get("market_leader_label") or "").strip()
    bucket = _to_float(snapshot.get("market_leader_bucket"))
    probability = _to_float(snapshot.get("market_leader_probability"))
    reference = _to_float(_first_present(
        snapshot,
        "market_reference_bucket",
        "temperature_truth_bucket",
        "day_max_c",
    ))
    if not label and bucket is not None:
        label = f"{bucket:g}"
    label_text = _bold_temperature_text(label if "°C" in label else f"{label}°C")
    probability_text = f" {_fmt_card_prob(probability)}" if probability is not None else ""
    reference_text = _fmt_bucket_label(reference) if reference is not None else "нет данных"
    return (
        f"• ⚠️ Рынок/источник: Polymarket держит {label_text}{probability_text}, "
        f"WU пока {_as_text(reference_text)} — не считаем это финалом без settlement"
    )


def _raw_metar_touch_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if not snapshot.get("raw_metar_touch_active"):
        return None

    raw_bucket = _to_float(snapshot.get("raw_metar_touch_bucket"))
    raw_temp = _to_float(snapshot.get("raw_metar_touch_temp_c"))
    reference_bucket = _to_float(_first_present(
        snapshot,
        "raw_metar_touch_reference_bucket",
        "market_reference_bucket",
        "temperature_truth_bucket",
    ))
    severity = str(snapshot.get("raw_metar_touch_severity") or "").lower()
    icon = "🔴" if severity == "red" else "🟡"
    metar_time = _fmt_clock(_first_present(
        snapshot,
        "raw_metar_touch_metar_time_utc",
        "metar_time",
        "metar_time_utc",
        "observation_time_utc",
    ))
    raw_bucket_text = _bold_temperature_text(_fmt_bucket_label(raw_bucket))
    raw_temp_text = _fmt_card_temp(raw_temp)
    reference_text = _fmt_bucket_label(reference_bucket) if reference_bucket is not None else "нет данных"

    market_suffix = ""
    leader_bucket = _to_float(snapshot.get("market_leader_bucket"))
    leader_probability = _to_float(snapshot.get("market_leader_probability"))
    if leader_bucket is not None and raw_bucket is not None and leader_bucket >= raw_bucket and leader_probability is not None:
        market_suffix = f"; Polymarket уже смотрит туда {_fmt_card_prob(leader_probability)}"

    return (
        f"• {icon} Raw METAR {raw_bucket_text} ({_as_text(raw_temp_text)}, {metar_time}); "
        f"WU {_as_text(reference_text)}{market_suffix}"
    )


def _anti_upper_neighbor_guard_line(snapshot: Dict[str, Any]) -> Optional[str]:
    if not snapshot.get("anti_upper_neighbor_guard_active"):
        return None
    level = str(snapshot.get("anti_upper_neighbor_guard_level") or "").lower()
    icon = "🛑" if level == "hard" else "🟡"
    reason = str(snapshot.get("anti_upper_neighbor_guard_reason") or "").strip()
    target = _to_float(_first_present(snapshot, "target_strike", "next_level_target_c"))
    target_text = f" для {_fmt_bucket_label_bold(target)}" if target is not None else ""
    if not reason:
        reason = "верхний сосед требует нового raw/WU подтверждения"
    return f"• {icon} Анти-верхний сосед{target_text}: {_as_text(reason)}"


def _herbie_model_voice_line(snapshot: Dict[str, Any]) -> Optional[str]:
    voice = snapshot.get("herbie_model_voice")
    if not isinstance(voice, dict) or not voice.get("available"):
        return None
    left_label = _as_text(str(voice.get("left_label") or "GFS"))
    right_label = _as_text(str(voice.get("right_label") or "GEFS"))
    left_bucket = _fmt_bucket_label_bold(voice.get("left_bucket_c"))
    right_bucket = _fmt_bucket_label_bold(voice.get("right_bucket_c"))
    status = str(voice.get("status") or "").lower()
    reason = _as_text(str(voice.get("short_reason") or "shadow-only наблюдение"))
    if status == "ok":
        marker = "🟢"
    elif status == "conflict":
        marker = "🔴"
    else:
        marker = "🟡"
    return f"• {marker} Модельный голос: {left_label} {left_bucket} / {right_label} {right_bucket} — {reason}"


def _herbie_risk_filter_line(snapshot: Dict[str, Any]) -> Optional[str]:
    risk = snapshot.get("herbie_risk_filter")
    if not isinstance(risk, dict) or not risk.get("available"):
        return None
    severity = str(risk.get("severity") or "").lower()
    if severity == "high":
        marker = "🔴"
    elif severity == "medium":
        marker = "🟡"
    else:
        marker = "⚪"
    bucket = _fmt_bucket_label_bold(risk.get("bucket_c"))
    action = _as_text(str(risk.get("action_text") or "YES не усиливать"))
    reason = _as_text(str(risk.get("short_reason") or "shadow-only риск"))
    market_probability = _to_float(risk.get("market_probability"))
    edge_pct = _to_float(risk.get("edge_pct"))
    price_part = f"; рынок {_fmt_card_prob(market_probability)}" if market_probability is not None else ""
    edge_part = f"; edge {edge_pct:+.1f}pp" if edge_pct is not None else ""
    return f"• {marker} Herbie-риск {bucket}: {action}{price_part}{edge_part} — {reason}"


def _weather_core_pick(snapshot: Dict[str, Any]) -> Optional[float]:
    weather_core = snapshot.get("weather_core") or {}
    if not isinstance(weather_core, dict):
        weather_core = {}
    for value in (
        weather_core.get("corrected_forecast_bucket"),
        weather_core.get("forecast_bucket"),
        snapshot.get("temperature_truth_bucket"),
        snapshot.get("market_reference_bucket"),
        _to_float(_first_present(snapshot, "forecast_max_c", "projected_tmax", "predicted_max")),
    ):
        number = _to_float(value)
        if number is not None:
            return round(number)
    return None


def _battle_decision_text(snapshot: Dict[str, Any], display_edge: str) -> str:
    if snapshot.get("anti_upper_neighbor_guard_active"):
        return "WAIT/NO: верхний сосед заблокирован до нового raw/WU подтверждения"
    decision = str(snapshot.get("decision") or "").strip().upper()
    reason = str(snapshot.get("decision_reason") or "").strip()
    if decision in {"BUY", "YES"}:
        base = "YES-кандидат"
    elif decision == "WAIT":
        base = "WAIT"
    elif decision in {"NO_TRADE", "NO TRADE"}:
        base = "NO_TRADE"
    elif decision:
        base = _humanize_token(decision)
    else:
        edge_number = _to_float(snapshot.get("edge_pct"))
        base = "WAIT" if edge_number is not None and edge_number > 0 else "наблюдать"
    if reason and len(reason) <= 95:
        return f"{base}: {reason}"
    return f"{base}: edge {display_edge}"


def _money_side_line(snapshot: Dict[str, Any], display_edge: str) -> str:
    context = snapshot.get("money_side_context")
    if not isinstance(context, dict) or not context.get("available"):
        desk = snapshot.get("today_strategy_desk")
        if isinstance(desk, dict) and desk.get("available"):
            side = str(desk.get("battle_side") or "WATCH").upper()
            label = str(desk.get("battle_label") or ("NO" if side == "NO" else "только наблюдать"))
            priority = str(desk.get("priority") or "").strip()
            reason = str(desk.get("reason") or "today desk shadow-only")
            if priority:
                reason = f"{priority}: {reason}"
            context = {
                "available": True,
                "side": side,
                "label": label,
                "bucket_c": desk.get("bucket_c"),
                "reason": reason,
            }
        else:
            context = {}

    if not isinstance(context, dict) or not context.get("available"):
        risk = snapshot.get("herbie_risk_filter")
        if isinstance(risk, dict) and risk.get("available"):
            action = str(risk.get("action") or "")
            action_text = str(risk.get("action_text") or "").lower()
            if action == "NO_candidate_shadow" or "no/avoid" in action_text:
                context = {
                    "side": "NO",
                    "label": "NO-кандидат",
                    "bucket_c": risk.get("bucket_c"),
                    "reason": risk.get("short_reason") or "YES выглядит переоценённым",
                }
            elif action in {"avoid_yes", "watch_only"}:
                context = {
                    "side": "WAIT",
                    "label": "WAIT",
                    "bucket_c": risk.get("bucket_c"),
                    "reason": risk.get("short_reason") or "YES не усиливать",
                }
            else:
                context = {}
        else:
            context = {}

    if isinstance(context, dict) and context.get("side"):
        side = str(context.get("side") or "WAIT").upper()
        label = str(context.get("label") or side)
        bucket = _to_float(context.get("bucket_c"))
        reason = _as_text(str(context.get("reason") or "shadow-only наблюдение"))
        display_side = "только наблюдать" if side in {"WATCH", "OBSERVE"} else _as_text(side)
        bucket_part = f" по {_fmt_bucket_label_bold(bucket)}" if bucket is not None and side in {"NO", "WATCH", "OBSERVE"} else ""
        label_part = f" ({_as_text(label)})" if label and label.upper() != side and side not in {"WATCH", "OBSERVE"} else ""
        return f"• Деньги: <b>{_as_text(display_side)}</b>{bucket_part}{label_part}: {reason}"

    if snapshot.get("anti_upper_neighbor_guard_active"):
        return "• Деньги: <b>WAIT/NO</b>: верхний сосед заблокирован до нового подтверждения"

    decision = str(snapshot.get("decision") or "").strip().upper()
    if decision in {"BUY", "YES"}:
        return f"• Деньги: <b>YES</b> (кандидат): edge {display_edge}"
    if decision == "WAIT":
        return "• Деньги: <b>WAIT</b>: ждём подтверждения"
    return "• Деньги: <b>WAIT</b>: сделки нет или данных мало"


def _truncate_card_line(text: str, max_chars: int = 170) -> str:
    line = str(text or "").strip()
    if len(line) <= max_chars:
        return line
    return line[: max(0, max_chars - 1)].rstrip(" ;,.") + "…"


def _compact_model_risk_line(snapshot: Dict[str, Any], target_strike: Any) -> str:
    parts: List[str] = []

    boundary = str(snapshot.get("boundary_risk_status") or "").strip().lower()
    if boundary and boundary not in {"none", "low", "unknown"}:
        parts.append(f"граница {boundary}")

    voice = snapshot.get("herbie_model_voice")
    if isinstance(voice, dict) and voice.get("available"):
        left_label = str(voice.get("left_label") or "GFS")
        right_label = str(voice.get("right_label") or "GEFS")
        left_bucket = _to_float(voice.get("left_bucket_c"))
        right_bucket = _to_float(voice.get("right_bucket_c"))
        status = str(voice.get("status") or "").strip().lower()
        if left_bucket is not None and right_bucket is not None:
            voice_text = (
                f"{left_label} {_fmt_bucket_label(left_bucket)} / "
                f"{right_label} {_fmt_bucket_label(right_bucket)}"
            )
        else:
            voice_text = "GFS/GEFS"
        reason = str(voice.get("short_reason") or "").strip()
        if status == "conflict":
            parts.append(f"{voice_text}: {reason or 'конфликт'}")
        elif status in {"neighbor", "adjacent"}:
            parts.append(f"{voice_text}: {reason or 'соседний бакет'}")
        elif status == "watch":
            parts.append(f"{voice_text}: {reason or 'соседний бакет, уверенность не повышать'}")
        elif status == "ok":
            parts.append(f"{voice_text}: {reason or 'согласие моделей'}")
        elif status:
            parts.append(f"{voice_text}: {status}")

    risk = snapshot.get("herbie_risk_filter")
    if isinstance(risk, dict) and risk.get("available"):
        action_text = str(risk.get("action_text") or "YES не усиливать").strip()
        bucket = _to_float(risk.get("bucket_c") or target_strike)
        bucket_text = f" {_fmt_bucket_label(bucket)}" if bucket is not None else ""
        parts.append(f"{action_text}{bucket_text}")

    if snapshot.get("anti_upper_neighbor_guard_active"):
        parts.append("верхний сосед заблокирован")

    if not parts:
        parts.append("жёстких флагов нет")
    return _truncate_card_line("• Риски: " + "; ".join(parts[:3]), 180)


def _battle_summary_lines(
    snapshot: Dict[str, Any],
    *,
    target_strike: Any,
    market_implied: str,
    bot_true_prob: str,
    display_edge: str,
) -> List[str]:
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
    return [
        "⚡ БЫСТРЫЙ ВЫВОД",
        f"• Погода: бакет {_fmt_bucket_label_bold(pick)}; сейчас {_fmt_card_temp_bold(current)}, max {_fmt_card_temp_bold(day_max)}, база ~{_fmt_card_temp_bold(base)}",
        f"• Рынок: цель {_fmt_bucket_label_bold(target_strike)} = {_as_text(market_implied)}{leader_text}; наша оценка {_as_text(bot_true_prob)}",
        f"• Действие: {_as_text(_battle_decision_text(snapshot, display_edge))}",
        _money_side_line(snapshot, display_edge),
        "",
    ]


def _render_structured_quant_weather_card_compact(snapshot: Dict[str, Any]) -> str:
    icao = str(snapshot.get("icao") or "").upper()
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


def _render_structured_quant_weather_card(snapshot: Dict[str, Any]) -> str:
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


def get_telegram_weather_card_schema_json() -> Dict[str, Any]:
    return {
        "title": "TelegramWeatherCard",
        "type": "object",
        "required": [
            "schema_version",
            "mode",
            "city",
            "synopsis",
            "header_lines",
            "scene_marker",
            "user_takeaway",
            "temperature_plain",
            "growth_condition",
            "fields",
            "narrative",
            "reasoning",
            "range_hint",
            "model_signal",
            "historical_hint",
            "helps",
            "hurts",
            "outlook",
            "main_limiter_line",
            "airport_sensor",
            "market_reference",
            "conclusion",
            "scenario",
        ],
        "properties": {
            "schema_version": {"type": "integer", "enum": [1]},
            "mode": {"type": "string", "enum": ["short", "compact", "standard", "full"]},
            "city": {"type": "string"},
            "icao": {"type": "string"},
            "header_lines": {"type": "array", "items": {"type": "string"}},
            "scene_marker": {"type": "string"},
            "user_takeaway": {"type": "string"},
            "temperature_plain": {"type": "string"},
            "growth_condition": {"type": "string"},
            "synopsis": {"type": "string"},
            "fields": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["label", "value", "meaning"],
                    "properties": {
                        "label": {"type": "string"},
                        "value": {"type": "string"},
                        "meaning": {"type": "string"},
                    },
                },
            },
            "narrative": {
                "type": "object",
                "required": ["scene", "motion", "driver", "tension", "trajectory", "meaning"],
                "properties": {
                    "scene": {"type": "string"},
                    "motion": {"type": "string"},
                    "driver": {"type": "string"},
                    "tension": {"type": "string"},
                    "trajectory": {"type": "string"},
                    "meaning": {"type": "string"},
                    "city_lens": {"type": "string"},
                    "regime": {"type": "string"},
                    "archetype": {"type": "string"},
                },
            },
            "reasoning": {"type": "string"},
            "range_hint": {"type": "string"},
            "model_signal": {"type": "string"},
            "historical_hint": {"type": "string"},
            "helps": {"type": "array", "items": {"type": "string"}},
            "hurts": {"type": "array", "items": {"type": "string"}},
            "outlook": {"type": "string"},
            "main_limiter_line": {"type": "string"},
            "airport_sensor": {
                "type": "object",
                "required": ["summary", "bias", "suitability"],
                "properties": {
                    "summary": {"type": "string"},
                    "bias": {"type": "string"},
                    "suitability": {"type": "string"},
                },
            },
            "market_reference": {
                "anyOf": [
                    {"type": "null"},
                    {
                        "type": "object",
                        "required": ["summary", "detail", "status_line"],
                        "properties": {
                            "summary": {"type": "string"},
                            "detail": {"type": "string"},
                            "status_line": {"type": "string"},
                        },
                    },
                ]
            },
            "conclusion": {"type": "string"},
            "scenario": {
                "type": "object",
                "required": [
                    "day_regime",
                    "current_state",
                    "main_support",
                    "main_limit",
                    "near_cap_flag",
                    "post_peak_flag",
                    "growth_state",
                    "sun_state",
                    "cloud_block_state",
                    "wind_limit_state",
                    "confidence_band",
                    "sensor_reliability",
                    "next_step_outlook",
                ],
                "properties": {
                    "day_regime": {"type": "string"},
                    "current_state": {"type": "string"},
                    "main_support": {"type": "string"},
                    "main_limit": {"type": "string"},
                    "near_cap_flag": {"type": "boolean"},
                    "post_peak_flag": {"type": "boolean"},
                    "growth_state": {"type": "string"},
                    "sun_state": {"type": "string"},
                    "cloud_block_state": {"type": "string"},
                    "wind_limit_state": {"type": "string"},
                    "confidence_band": {"type": "string"},
                    "sensor_reliability": {"type": "string"},
                    "next_step_outlook": {"type": "string"},
                },
            },
            "raw_snapshot": {"type": "object"},
        },
    }


def get_example_weather_card_snapshots() -> List[Dict[str, Any]]:
    return [
        {
            "city_name": "Tel Aviv",
            "icao": "LLBG",
            "user_time": "09:52",
            "local_time": "09:52",
            "utc_offset": 3,
            "minutes_to_close": 847,
            "sunrise": "06:03",
            "sunset": "19:14",
            "solar_peak": "12:38",
            "temperature_c": 28.3,
            "day_max_c": 29.1,
            "forecast_max_c": 30.2,
            "model_max_avg": 30.0,
            "model_max_range": [29.7, 30.3],
            "model_maxes": {"ecmwf_ifs025": 30.1, "gfs_seamless": 29.7, "icon_seamless": 30.3},
            "pressure_hpa": 1012.0,
            "pressure_change_hpa_3h": -0.4,
            "wind_dir_deg": 290,
            "wind_dir_text": "западный",
            "wind_kt": 11,
            "wind_gust_kt": 15,
            "humidity_pct": 47,
            "dew_point_c": 16.4,
            "dewpoint_gap_c": 11.9,
            "sky_codes": ["FEW020", "SCT120"],
            "cloud_cover_pct": 18,
            "cloud_low_pct": 10,
            "cloud_mid_pct": 20,
            "cloud_high_pct": 25,
            "cloud_base_ft": 2000,
            "visibility_m": 9000,
            "precip_now_mm_h": 0.0,
            "precip_prob_pct": 5,
            "precip_sum_mm": 0.0,
            "phenomena": [],
            "sun_status": "strong",
            "sun_efficiency": 0.84,
            "sun_shortwave_wm2": 760,
            "temperature_trend_1h_c_per_h": 0.8,
            "temperature_trend_3h_c_per_h": 0.7,
            "temperature_phase": "afternoon_build",
            "time_of_day_phase": "afternoon",
            "confidence": 74,
            "confidence_reason": "Надёжность рабочая: источники в целом согласованы, но у моря всегда нужен контроль бриза.",
            "main_limiter": "морской ветер ближе к вечеру",
            "hours_to_peak": 1.6,
            "peak_time_label": "15:40",
            "base_upside_c": 0.9,
            "next_level_target_c": 30.0,
            "airport_quality_score": 0.71,
            "airport_consensus_status": "local_cool_bias",
            "source_conflict_flags": [],
            "metar_age_min": 12,
            "sea_breeze_risk": "high",
            "sea_breeze_desc": "морской ветер уже может локально прижимать аэропорт",
            "anomaly_c": 2.2,
            "anomaly_rarity": "warm",
        },
        {
            "city_name": "Moscow",
            "icao": "UUWW",
            "user_time": "09:52",
            "local_time": "09:52",
            "utc_offset": 3,
            "minutes_to_close": 847,
            "sunrise": "05:22",
            "sunset": "19:53",
            "solar_peak": "12:37",
            "temperature_c": 8.6,
            "day_max_c": 8.6,
            "forecast_max_c": 13.2,
            "model_max_avg": 12.7,
            "model_max_range": [12.1, 13.4],
            "model_maxes": {"ecmwf_ifs025": 12.8, "gfs_seamless": 12.1, "icon_seamless": 13.4},
            "pressure_hpa": 1018.0,
            "pressure_change_hpa_3h": 1.6,
            "wind_dir_deg": 50,
            "wind_dir_text": "северо-восточный",
            "wind_kt": 7,
            "wind_gust_kt": 10,
            "humidity_pct": 77,
            "dew_point_c": 4.9,
            "dewpoint_gap_c": 3.7,
            "sky_codes": ["BKN018", "OVC080"],
            "cloud_cover_pct": 88,
            "cloud_low_pct": 76,
            "cloud_mid_pct": 42,
            "cloud_high_pct": 18,
            "cloud_base_ft": 1800,
            "visibility_m": 5000,
            "precip_now_mm_h": 0.0,
            "precip_prob_pct": 40,
            "precip_sum_mm": 0.3,
            "phenomena": ["BR"],
            "sun_status": "weak",
            "sun_efficiency": 0.31,
            "sun_shortwave_wm2": 210,
            "temperature_trend_1h_c_per_h": 0.2,
            "temperature_trend_3h_c_per_h": 0.4,
            "temperature_phase": "morning_build",
            "time_of_day_phase": "morning",
            "confidence": 63,
            "confidence_reason": "Надёжность ограниченная: утренний ход ещё только формируется, облака и влажность важнее базы модели.",
            "main_limiter": "низкая облачность и влажный воздух",
            "hours_to_peak": 6.2,
            "peak_time_label": "15:10",
            "base_upside_c": 1.2,
            "next_level_target_c": 14.0,
            "airport_quality_score": 0.67,
            "airport_consensus_status": "soft_confirmed",
            "source_conflict_flags": [],
            "metar_age_min": 14,
            "sea_breeze_risk": "low",
            "sea_breeze_desc": None,
            "anomaly_c": -1.1,
            "anomaly_rarity": "cold",
        },
        {
            "city_name": "Paris",
            "icao": "LFPG",
            "user_time": "09:52",
            "local_time": "08:52",
            "utc_offset": 2,
            "minutes_to_close": 907,
            "sunrise": "06:43",
            "sunset": "20:44",
            "solar_peak": "13:43",
            "temperature_c": 16.8,
            "day_max_c": 17.1,
            "forecast_max_c": 18.0,
            "model_max_avg": 17.2,
            "model_max_range": [16.5, 17.8],
            "model_maxes": {"ecmwf_ifs025": 17.0, "gfs_seamless": 16.5, "icon_seamless": 17.8},
            "pressure_hpa": 1007.0,
            "pressure_change_hpa_3h": -1.8,
            "wind_dir_deg": 220,
            "wind_dir_text": "юго-западный",
            "wind_kt": 14,
            "wind_gust_kt": 23,
            "humidity_pct": 82,
            "dew_point_c": 13.9,
            "dewpoint_gap_c": 2.9,
            "sky_codes": ["OVC012"],
            "cloud_cover_pct": 97,
            "cloud_low_pct": 91,
            "cloud_mid_pct": 40,
            "cloud_high_pct": 10,
            "cloud_base_ft": 1200,
            "visibility_m": 4500,
            "precip_now_mm_h": 0.7,
            "precip_prob_pct": 88,
            "precip_sum_mm": 4.8,
            "phenomena": ["RA"],
            "sun_status": "blocked",
            "sun_efficiency": 0.16,
            "sun_shortwave_wm2": 110,
            "temperature_trend_1h_c_per_h": -0.1,
            "temperature_trend_3h_c_per_h": 0.1,
            "temperature_phase": "before_peak",
            "time_of_day_phase": "afternoon",
            "confidence": 58,
            "confidence_reason": "Надёжность ниже: осадки и плотная облачность делают день плоским и сдвигают максимум вниз.",
            "main_limiter": "дождь и сплошная низкая облачность",
            "hours_to_peak": 2.0,
            "peak_time_label": "16:10",
            "base_upside_c": 0.2,
            "next_level_target_c": 18.0,
            "airport_quality_score": 0.61,
            "airport_consensus_status": "mixed",
            "source_conflict_flags": ["taf_conflict"],
            "metar_age_min": 8,
            "sea_breeze_risk": "low",
            "sea_breeze_desc": None,
            "anomaly_c": -0.8,
            "anomaly_rarity": "normal",
        },
        {
            "city_name": "Helsinki",
            "icao": "EFHK",
            "user_time": "09:52",
            "local_time": "09:52",
            "utc_offset": 3,
            "minutes_to_close": 847,
            "sunrise": "05:27",
            "sunset": "20:59",
            "solar_peak": "13:13",
            "temperature_c": 13.7,
            "day_max_c": 14.0,
            "forecast_max_c": 15.4,
            "model_max_avg": 15.4,
            "model_max_range": [14.9, 15.9],
            "model_maxes": {"ecmwf_ifs025": 15.4, "gfs_seamless": 14.9, "icon_seamless": 15.9},
            "pressure_hpa": 1023.0,
            "pressure_change_hpa_3h": 0.8,
            "wind_dir_deg": 90,
            "wind_dir_text": "восточный",
            "wind_kt": 6,
            "wind_gust_kt": 8,
            "humidity_pct": 49,
            "dew_point_c": 3.8,
            "dewpoint_gap_c": 9.9,
            "sky_codes": ["FEW025"],
            "cloud_cover_pct": 12,
            "cloud_low_pct": 8,
            "cloud_mid_pct": 12,
            "cloud_high_pct": 14,
            "cloud_base_ft": 2500,
            "visibility_m": 9999,
            "precip_now_mm_h": 0.0,
            "precip_prob_pct": 5,
            "precip_sum_mm": 0.0,
            "phenomena": [],
            "sun_status": "strong",
            "sun_efficiency": 0.81,
            "sun_shortwave_wm2": 690,
            "temperature_trend_1h_c_per_h": 0.5,
            "temperature_trend_3h_c_per_h": 0.6,
            "temperature_phase": "near_peak",
            "time_of_day_phase": "afternoon",
            "confidence": 78,
            "confidence_reason": "Надёжность рабочая: сухой воздух и ясное небо поддерживают базовый сценарий.",
            "main_limiter": "запас по росту уже сокращается, пик близко",
            "hours_to_peak": 0.8,
            "peak_time_label": "15:20",
            "base_upside_c": 0.6,
            "next_level_target_c": 16.0,
            "airport_quality_score": 0.86,
            "airport_consensus_status": "confirmed",
            "source_conflict_flags": [],
            "metar_age_min": 9,
            "sea_breeze_risk": "low",
            "sea_breeze_desc": None,
            "anomaly_c": 1.4,
            "anomaly_rarity": "warm",
        },
        {
            "city_name": "Istanbul",
            "icao": "LTFM",
            "user_time": "09:52",
            "local_time": "09:52",
            "utc_offset": 3,
            "minutes_to_close": 847,
            "sunrise": "06:18",
            "sunset": "19:42",
            "solar_peak": "12:59",
            "temperature_c": 18.9,
            "day_max_c": 19.3,
            "forecast_max_c": 20.1,
            "model_max_avg": 18.9,
            "model_max_range": [18.1, 19.7],
            "model_maxes": {"ecmwf_ifs025": 18.7, "gfs_seamless": 18.1, "icon_seamless": 19.7},
            "pressure_hpa": 1010.0,
            "pressure_change_hpa_3h": -0.9,
            "wind_dir_deg": 35,
            "wind_dir_text": "северо-восточный",
            "wind_kt": 17,
            "wind_gust_kt": 26,
            "humidity_pct": 74,
            "dew_point_c": 14.2,
            "dewpoint_gap_c": 4.7,
            "sky_codes": ["SCT018", "BKN060"],
            "cloud_cover_pct": 64,
            "cloud_low_pct": 52,
            "cloud_mid_pct": 48,
            "cloud_high_pct": 20,
            "cloud_base_ft": 1800,
            "visibility_m": 7000,
            "precip_now_mm_h": 0.0,
            "precip_prob_pct": 30,
            "precip_sum_mm": 0.4,
            "phenomena": ["HZ"],
            "sun_status": "moderate",
            "sun_efficiency": 0.58,
            "sun_shortwave_wm2": 470,
            "temperature_trend_1h_c_per_h": 0.1,
            "temperature_trend_3h_c_per_h": 0.3,
            "temperature_phase": "afternoon_build",
            "time_of_day_phase": "afternoon",
            "confidence": 61,
            "confidence_reason": "Надёжность ограниченная: ветреный режим и влажность легко прижимают аэропорт ниже агрессивного сценария.",
            "main_limiter": "ветер и влажный воздух",
            "hours_to_peak": 2.3,
            "peak_time_label": "16:50",
            "base_upside_c": 0.4,
            "next_level_target_c": 20.0,
            "airport_quality_score": 0.59,
            "airport_consensus_status": "soft_confirmed",
            "source_conflict_flags": ["wu_metar_divergence"],
            "metar_age_min": 16,
            "sea_breeze_risk": "medium",
            "sea_breeze_desc": "прибрежный поток может слегка тянуть аэропорт вниз",
            "anomaly_c": 0.5,
            "anomaly_rarity": "normal",
        },
    ]
