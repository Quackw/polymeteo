from __future__ import annotations

import html
from typing import Any, Dict, Iterable, List, Optional


_CITY_FLAGS = {
    "LLBG": "🇮🇱",
    "UUWW": "🇷🇺",
    "LTFM": "🇹🇷",
    "EGLC": "🇬🇧",
    "ZSPD": "🇨🇳",
    "ZGGG": "🇨🇳",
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
