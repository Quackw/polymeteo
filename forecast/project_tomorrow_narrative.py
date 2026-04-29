"""ARCH_TAG: live-support
ARCH_ROLE: tomorrow-card narrative layer; text-only support, no truth or market decision authority.

This module turns already computed tomorrow inputs into a city-aware scene.
It must not change forecast values, settlement state, alerts, or market logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from forecast.project_atmosphere_emoji import (
    ATMOSPHERE_EMOJI,
    force_emoji,
    prefix_signal,
    tension_emoji,
    tomorrow_motion_emoji,
    tomorrow_scene_emoji,
)
from forecast.project_scene_markers import build_tomorrow_scene_marker


TRADING_TOMORROW_CITY_KEYS = ("LTAC", "UUWW", "LTFM", "LLBG", "EGLC")


@dataclass(frozen=True)
class TomorrowCityProfile:
    city: str
    archetype: str
    lens: str
    warm_driver: str
    limiter: str
    market_note: str


CITY_PROFILES: Dict[str, TomorrowCityProfile] = {
    "LTAC": TomorrowCityProfile(
        city="Анкара",
        archetype="high_inland",
        lens="континентальный высокий город: ночь может быть холодной, а утро быстро разгоняется, если небо открыто",
        warm_driver="сухой воздух и солнце быстро собирают дневной пик",
        limiter="ветер или облака легко срезают верхушку после бодрого старта",
        market_note="рынок часто должен отличать реальный рывок от обычного удержания 17-20°C",
    ),
    "UUWW": TomorrowCityProfile(
        city="Москва",
        archetype="continental_inertia",
        lens="инерционный континентальный город: межсезонье часто держит воздух тяжёлым даже при плюсовых цифрах",
        warm_driver="если солнце получает окно, прогрев идёт медленно, но устойчиво",
        limiter="облачность, сырость и северный поток быстро возвращают день к удержанию",
        market_note="рынку важнее не одиночный тёплый час, а устойчивость дневного хода",
    ),
    "LTFM": TomorrowCityProfile(
        city="Стамбул",
        archetype="marine_mixed",
        lens="город между морем и рельефом: потенциал может быть высоким, но воздух часто сглаживается ветром",
        warm_driver="солнечное окно и тёплый перенос дают быстрый добор",
        limiter="морской ветер и облачность делают верхушку мягче, чем в моделях",
        market_note="рынок легко переоценивает чистый прогрев, если морской слой активен",
    ),
    "LLBG": TomorrowCityProfile(
        city="Тель-Авив",
        archetype="coastal_breeze",
        lens="прибрежный город: утро часто свежее, днём прогрев быстрый, но бриз решает форму пика",
        warm_driver="сухое окно и солнце быстро поднимают температуру аэропорта",
        limiter="морской бриз, облачность и маленький сдвиг ветра могут не дать дотянуть до сухих чисел моделей",
        market_note="рынок любит высокий потолок, но LLBG чувствителен к деталям ветра и облаков",
    ),
    "EGLC": TomorrowCityProfile(
        city="Лондон",
        archetype="maritime_cloud_cap",
        lens="морской город с мягким профилем: облака и влажность часто превращают прогрев в приглушённый день",
        warm_driver="редкое чистое солнечное окно может дать заметный скачок",
        limiter="облачность, влажность и ветер с Темзы сглаживают пик",
        market_note="рынок может слишком верить в солнечное окно, если settlement/source-контур ещё не чистый",
    ),
}


SCENARIO_LABELS = {
    "clean_warming_day": "чистый прогрев",
    "capped_day": "день под крышкой",
    "late_release_day": "позднее раскрытие",
    "plateau_day": "день удержания",
    "risky_spike_day": "риск короткого всплеска",
    "heavy_humid_day": "вязкий влажный день",
    "uncertain_day": "хрупкий сценарий",
}


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt_c(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "н/д"
    return f"{number:.1f}°C"


def _degree_in_range(degree: Optional[float], bounds: Optional[Tuple[float, float]]) -> bool:
    if degree is None or not bounds:
        return False
    start, end = bounds
    degree = degree % 360
    if start <= end:
        return start <= degree <= end
    return degree >= start or degree <= end


def _wind_name(degree: Optional[float]) -> str:
    if degree is None:
        return "ветер"
    names = (
        "северный",
        "северо-восточный",
        "восточный",
        "юго-восточный",
        "южный",
        "юго-западный",
        "западный",
        "северо-западный",
    )
    index = int(((degree % 360) + 22.5) // 45) % 8
    return names[index]


def _cloud_role(cloud: Optional[float]) -> Tuple[str, str]:
    if cloud is None:
        return "облака: данных мало", "небо пока не даёт чистого сигнала"
    if cloud <= 15:
        return f"облака {cloud:.0f}%", "окно солнца почти открыто"
    if cloud <= 40:
        return f"облака {cloud:.0f}%", "свет проходит с небольшими потерями"
    if cloud <= 70:
        return f"облака {cloud:.0f}%", "верхушка дня может стать мягче"
    return f"облака {cloud:.0f}%", "небо держит крышку над прогревом"


def _moisture_role(tmax: Optional[float], dew: Optional[float], humidity: Optional[float]) -> Tuple[str, str, Optional[float]]:
    if tmax is None or dew is None:
        if humidity is None:
            return "влага: данных мало", "роль влаги пока не читается", None
        return f"влажность {humidity:.0f}%", "без точки росы это только общий фон", None
    deficit = tmax - dew
    hum = f", влажность {humidity:.0f}%" if humidity is not None else ""
    label = f"точка росы {_fmt_c(dew)}, дефицит {deficit:.1f}°C{hum}"
    if deficit >= 14:
        return label, "воздух лёгкий, добору проще пройти", deficit
    if deficit >= 8:
        return label, "влага не выглядит главным тормозом", deficit
    return label, "воздух вязкий, часть прогрева теряется", deficit


def _wind_role(
    cfg: Mapping[str, Any],
    wind_spd: Optional[float],
    wind_dir: Optional[float],
) -> Tuple[str, str, str]:
    if wind_spd is None or wind_dir is None:
        return "ветер: данных мало", "перенос воздуха пока не читается", "neutral"

    direction = _wind_name(wind_dir)
    speed = round(wind_spd)
    if _degree_in_range(wind_dir, cfg.get("wind_south_range", (135, 225))):
        return f"{direction} {speed} км/ч", "скорее помогает тёплому сценарию", "warm"
    if _degree_in_range(wind_dir, cfg.get("wind_west_range", (255, 315))):
        return f"{direction} {speed} км/ч", "может сгладить верхушку дня", "cap"
    if _degree_in_range(wind_dir, cfg.get("wind_cold_range", (315, 90))):
        return f"{direction} {speed} км/ч", "охлаждает фон и режет запас", "cold"
    if speed >= 30:
        return f"{direction} {speed} км/ч", "сильно перемешивает воздух", "mix"
    return f"{direction} {speed} км/ч", "без жёсткого сигнала", "neutral"


def _precip_role(prob: Optional[float], precip_sum: Optional[float]) -> Tuple[str, str, bool]:
    if prob is None:
        return "осадки: данных мало", "осадочный тормоз не подтверждён", False
    if prob >= 60:
        return f"осадки {prob:.0f}% / {float(precip_sum or 0):.1f} мм", "мокрый фон может съесть часть пика", True
    if prob >= 30:
        return f"осадки {prob:.0f}%", "риск есть, но он пока не главный", True
    return f"осадки {prob:.0f}%", "осадочный тормоз почти не виден", False


def _market_line(icao: str, tmax: Optional[float], odds: Mapping[str, Any], outcome: Optional[str]) -> str:
    if not odds or tmax is None or not outcome:
        return "Рынок: явной рыночной опоры в карточке нет, поэтому edge читается только через погодную сцену."
    key = str(outcome).replace("°C", "").strip()
    value = odds.get(key)
    if value is None:
        return f"Рынок: для исхода {outcome} нет прямой цены, сравнение остаётся осторожным."
    try:
        price = float(value)
    except (TypeError, ValueError):
        return f"Рынок: цена по {outcome} нечитаема, не используем её как вывод."
    if price >= 0.65:
        return f"Рынок: {outcome} уже хорошо принят ({price:.0%}), явного дисконта мало."
    if price <= 0.25:
        return f"Рынок: {outcome} оценивается низко ({price:.0%}); если сцена подтвердится, появится проверяемое расхождение."
    return f"Рынок: {outcome} стоит умеренно ({price:.0%}), погода и цена пока без сильного конфликта."


def _classify_scenario(
    *,
    reference_max: Optional[float],
    tmax: Optional[float],
    tmin: Optional[float],
    cloud: Optional[float],
    precip_block: bool,
    deficit: Optional[float],
    wind_signal: str,
    model_spread: Optional[float],
    tomorrow_risk: Optional[float],
) -> str:
    if tmax is None:
        return "uncertain_day"

    diff = None if reference_max is None else tmax - reference_max
    blockers = 0
    if cloud is not None and cloud >= 70:
        blockers += 1
    if precip_block:
        blockers += 1
    if deficit is not None and deficit <= 5:
        blockers += 1
    if wind_signal in {"cap", "cold"}:
        blockers += 1

    spread = model_spread if model_spread is not None else 0.0
    risk_gap = 0.0 if tomorrow_risk is None else tomorrow_risk - tmax
    amp = None if tmin is None else tmax - tmin

    if spread >= 2.5 or risk_gap >= 1.0:
        return "risky_spike_day"
    if deficit is not None and deficit <= 5:
        return "heavy_humid_day"
    if blockers >= 2 or (cloud is not None and cloud >= 75):
        return "capped_day"
    if diff is not None and abs(diff) <= 0.9:
        return "plateau_day"
    if amp is not None and amp >= 10 and blockers <= 1:
        return "late_release_day"
    if diff is not None and diff >= 1.2 and blockers <= 1:
        return "clean_warming_day"
    if blockers >= 1:
        return "capped_day"
    return "plateau_day"


def _scene_sentence(profile: TomorrowCityProfile, scenario: str, tmax: Optional[float], reference_max: Optional[float]) -> str:
    label = SCENARIO_LABELS.get(scenario, "сценарий")
    if tmax is None:
        return f"Завтра по {profile.city} пока читается как хрупкий день: сцена есть, но максимум ещё не собран в надёжную точку."

    diff_text = ""
    if reference_max is not None:
        diff = tmax - reference_max
        if diff >= 1.2:
            diff_text = f" База выше опорного максимума на {diff:.1f}°C, значит день не просто повторяет вчерашний уровень."
        elif diff <= -1.2:
            diff_text = f" База ниже опорного максимума на {abs(diff):.1f}°C, поэтому день скорее приглушённый."
        else:
            diff_text = " База рядом с опорным максимумом, это больше день удержания, чем рывка."

    if scenario == "clean_warming_day":
        return f"Завтра в {profile.city} выглядит как день чистого прогрева: воздух получает окно для набора, пик должен собираться без тяжёлой крышки.{diff_text}"
    if scenario == "capped_day":
        return f"Завтра в {profile.city} выглядит приглушённо: потенциал есть, но верхушка дня будет зависеть от того, насколько небо и ветер отпустят прогрев.{diff_text}"
    if scenario == "late_release_day":
        return f"Завтра в {profile.city} стартует сдержанно, но может раскрыться ближе к дневному окну: пик будет не ранним, а собранным по мере прогрева воздуха.{diff_text}"
    if scenario == "risky_spike_day":
        return f"Завтра в {profile.city} не плоский: базовый день читается спокойно, но верхний риск держится за короткое окно более тёплого пика.{diff_text}"
    if scenario == "heavy_humid_day":
        return f"Завтра в {profile.city} воздух будет вязким: температура может добирать, но прогреву придётся пробиваться через влажный фон.{diff_text}"
    return f"Завтра в {profile.city} больше похож на плато: день держится около базового уровня, без ощущения свободного рывка вверх.{diff_text}"


def _trajectory_lines(
    *,
    reference_label: Optional[str],
    reference_max: Optional[float],
    tmax: Optional[float],
    tomorrow_risk: Optional[float],
    peak_time_label: Optional[str],
    model_line: Optional[str],
    taf_tx: Optional[float],
) -> List[str]:
    lines: List[str] = []
    if tmax is not None:
        base = f"База завтра: <b>{tmax:.1f}°C</b>"
        if tomorrow_risk is not None and tomorrow_risk > tmax + 0.3:
            base += f"; верхний риск: <b>{tomorrow_risk:.1f}°C</b>"
        if peak_time_label:
            base += f"; пик около <b>{peak_time_label}</b>"
        lines.append(prefix_signal(base + ".", ATMOSPHERE_EMOJI["support"]))
    if reference_max is not None and tmax is not None:
        label = reference_label or "Опорный максимум"
        lines.append(f"{label}: <b>{reference_max:.1f}°C</b> → завтра <b>{tmax:.1f}°C</b> ({tmax - reference_max:+.1f}°C).")
    if model_line:
        lines.append(model_line + ".")
    if taf_tx is not None:
        delta = "" if tmax is None else f", к базе {tmax - taf_tx:+.1f}°C"
        lines.append(f"TAF: TX {taf_tx:.1f}°C{delta}.")
    return lines[:4]


def build_tomorrow_narrative(
    *,
    icao: str,
    cfg: Mapping[str, Any],
    fh: Mapping[str, Any],
    fd: Mapping[str, Any],
    reference_max: Optional[float],
    reference_label: Optional[str],
    tmax_ensemble: Optional[float],
    tmin: Optional[float],
    model_values: Iterable[float],
    model_spread: Optional[float],
    model_line: Optional[str],
    tmr_odds: Mapping[str, Any],
    outcome: Optional[str],
    tomorrow_risk: Optional[float],
    peak_time_label: Optional[str],
    taf_tx: Optional[float],
    confidence_reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Build city-aware tomorrow card text from already computed data."""

    profile = CITY_PROFILES.get(
        icao,
        TomorrowCityProfile(
            city=str(cfg.get("name") or icao),
            archetype="generic",
            lens="город читается через локальное окно солнца, ветер, влагу и качество модели",
            warm_driver="солнечное окно поддерживает обычный дневной прогрев",
            limiter="облака, ветер или влажность могут сгладить пик",
            market_note="рынок читаем только после проверки погодной сцены",
        ),
    )

    tmax = _safe_float(tmax_ensemble)
    tmin_value = _safe_float(tmin)
    reference = _safe_float(reference_max)
    cloud = _safe_float(fh.get("cloud_cover"))
    humidity = _safe_float(fh.get("humidity"))
    dew = _safe_float(fh.get("dew_point"))
    wind_spd = _safe_float(fh.get("wind_spd"))
    wind_dir = _safe_float(fh.get("wind_dir"))
    precip_prob = _safe_float(fd.get("precip_prob"))
    precip_sum = _safe_float(fd.get("precip_sum"))

    cloud_label, cloud_text = _cloud_role(cloud)
    wind_label, wind_text, wind_signal = _wind_role(cfg, wind_spd, wind_dir)
    moisture_label, moisture_text, deficit = _moisture_role(tmax, dew, humidity)
    precip_label, precip_text, precip_block = _precip_role(precip_prob, precip_sum)

    scenario = _classify_scenario(
        reference_max=reference,
        tmax=tmax,
        tmin=tmin_value,
        cloud=cloud,
        precip_block=precip_block,
        deficit=deficit,
        wind_signal=wind_signal,
        model_spread=model_spread,
        tomorrow_risk=_safe_float(tomorrow_risk),
    )

    scene = prefix_signal(_scene_sentence(profile, scenario, tmax, reference), tomorrow_scene_emoji(scenario))
    motion_map = {
        "clean_warming_day": "Движение дня: набор вверх, если утренний старт не провалится.",
        "capped_day": "Движение дня: потенциал есть, но верхушка будет сглаживаться.",
        "late_release_day": "Движение дня: медленный старт и основной добор ближе к дневному окну.",
        "plateau_day": "Движение дня: удержание рядом с базой, без сильного ускорения.",
        "risky_spike_day": "Движение дня: базово спокойно, но есть риск короткой тёплой вспышки.",
        "heavy_humid_day": "Движение дня: прогрев вязкий, сильный рывок требует чистого солнца.",
        "uncertain_day": "Движение дня: сценарий пока хрупкий, лучше читать диапазоном.",
    }

    forces = [
        prefix_signal(f"Облака: {cloud_label} — {cloud_text}.", force_emoji("cloud", cloud_text)),
        prefix_signal(f"Ветер: {wind_label} — {wind_text}.", force_emoji("wind", wind_text)),
        prefix_signal(
            f"Влага/осадки: {moisture_label}; {precip_label} — {precip_text}.",
            force_emoji("moisture", f"{moisture_text} {precip_text}"),
        ),
    ]

    if scenario == "capped_day":
        tension = "Главный конфликт: день может хотеть выше по базе, но облака/ветер держат крышку и делают пик мягким."
    elif scenario == "risky_spike_day":
        tension = "Главный конфликт: верхний риск существует, но его нельзя читать как базу без подтверждения окна прогрева."
    elif scenario == "heavy_humid_day":
        tension = "Главный конфликт: влажный воздух не запрещает рост, но делает его медленнее и менее резким."
    elif scenario == "clean_warming_day":
        tension = "Главный конфликт: если облачность или ветер усилятся раньше пика, запас вверх быстро сузится."
    elif scenario == "late_release_day":
        tension = "Главный конфликт: позднее раскрытие даёт шанс на добор, но оставляет меньше времени на устойчивый максимум."
    else:
        tension = "Главный конфликт: рынок может ждать рывок, а погодная сцена пока больше про удержание."
    if confidence_reason:
        tension += f" {confidence_reason}"
    tension = prefix_signal(tension, tension_emoji(tension))

    model_values = [_safe_float(value) for value in (model_values or [])]
    model_values = [value for value in model_values if value is not None]
    if len(model_values) >= 2:
        lo, hi = min(model_values), max(model_values)
        if model_spread is not None and model_spread <= 1.0:
            model_sentence = f"Модели: в целом согласны ({lo:.1f}-{hi:.1f}°C), сценарий читается устойчиво."
        elif model_spread is not None and model_spread <= 2.0:
            model_sentence = f"Модели: есть небольшой разброс ({lo:.1f}-{hi:.1f}°C), верхнюю кромку читаем осторожно."
        else:
            model_sentence = f"Модели: заметно расходятся ({lo:.1f}-{hi:.1f}°C), максимум лучше держать как диапазон."
    else:
        model_sentence = "Модели: полного ансамбля нет, поэтому сцена важнее одиночной цифры."

    market_sentence = _market_line(icao, tmax, tmr_odds, outcome)
    market_lines = [model_sentence, market_sentence]

    trajectory = _trajectory_lines(
        reference_label=reference_label,
        reference_max=reference,
        tmax=tmax,
        tomorrow_risk=_safe_float(tomorrow_risk),
        peak_time_label=peak_time_label,
        model_line=None,
        taf_tx=taf_tx,
    )

    if scenario in {"clean_warming_day", "late_release_day"}:
        human_take = "Человеческий вывод: завтра будет день роста, но edge появляется только если рынок недооценивает это окно."
    elif scenario == "risky_spike_day":
        human_take = "Человеческий вывод: это не спокойный high-confidence день; смотреть надо за подтверждением короткого верхнего окна."
    elif scenario in {"capped_day", "heavy_humid_day"}:
        human_take = "Человеческий вывод: день может добрать, но сильный рост выглядит не базой, а требовательным сценарием."
    else:
        human_take = "Человеческий вывод: это день удержания; без нового погодного импульса агрессивный рост не выглядит главным сценарием."

    return {
        "city": profile.city,
        "city_profile": {
            "archetype": profile.archetype,
            "lens": profile.lens,
            "warm_driver": profile.warm_driver,
            "limiter": profile.limiter,
            "market_note": profile.market_note,
        },
        "scenario": scenario,
        "scenario_label": SCENARIO_LABELS.get(scenario, scenario),
        "scene_marker": build_tomorrow_scene_marker(icao, scenario),
        "scene": scene,
        "motion": prefix_signal(
            motion_map.get(scenario, "Движение дня: сценарий читаем осторожно."),
            tomorrow_motion_emoji(scenario),
        ),
        "forces": forces,
        "trajectory": trajectory,
        "tension": [tension],
        "models_market": market_lines,
        "human_take": human_take,
        "profile_lens": profile.lens,
        "driver": profile.warm_driver,
        "limiter": profile.limiter,
        "market_note": profile.market_note,
    }
