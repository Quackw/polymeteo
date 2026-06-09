from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: Support-only atmospheric narrative layer for Telegram weather cards.

from typing import Any, Dict

from forecast.project_atmosphere_emoji import (
    driver_emoji,
    meaning_emoji,
    prefix_signal,
    tension_emoji,
    today_motion_emoji,
    today_scene_emoji,
)


def _to_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt_temp(value: Any) -> str:
    number = _to_float(value)
    return f"{number:.1f}°C" if number is not None else "—"


def _sentence(text: str) -> str:
    cleaned = str(text or "").strip().rstrip(".")
    if not cleaned:
        return ""
    return cleaned[:1].upper() + cleaned[1:] + "."


CITY_NARRATIVE_ARCHETYPE: Dict[str, str] = {
    "LLBG": "coastal_airport",
    "LTFM": "coastal_transition",
    "EGLC": "urban_river_airport",
    "UUWW": "inland_continental",
    "LTAC": "dry_interior_plateau",
    "EFHK": "northern_coastal",
    "ZSPD": "humid_coastal_plain",
    "ZSQD": "humid_coastal_plain",
    "RJTT": "marine_urban_airport",
    "RKPK": "coastal_airport",
    "EDDM": "inland_airport",
    "LFPG": "urban_plain",
    "EPWA": "inland_plain",
    "EHAM": "lowland_marine",
    "LEMD": "dry_inland_plateau",
}


def _city_lens(icao: str) -> str:
    archetype = CITY_NARRATIVE_ARCHETYPE.get(str(icao or "").upper(), "generic_airport")
    return {
        "coastal_airport": "у моря локальный бриз может быстро снять часть тепла",
        "coastal_transition": "прибрежный поток легко делает рост рваным",
        "urban_river_airport": "городской фон может быть теплее, чем рыночная станция",
        "inland_continental": "континентальный фон обычно честнее показывает дневной ход",
        "dry_interior_plateau": "сухой плато-режим быстро греется, но легко упирается в ветер",
        "northern_coastal": "северный прибрежный фон часто даёт короткое окно прогрева",
        "humid_coastal_plain": "влажный прибрежный воздух может скрывать реальный потолок дня",
        "marine_urban_airport": "морской городской фон часто спорит с модельным разгоном",
        "inland_airport": "внутренний аэропорт обычно хорошо показывает дневной пик",
        "urban_plain": "городская равнина может держать тепло даже при слабом солнце",
        "inland_plain": "равнинный фон обычно движется плавно, если нет облачного тормоза",
        "lowland_marine": "низменный морской фон легко режет прогрев облаками и ветром",
        "dry_inland_plateau": "сухой высокий фон даёт быстрые пики, но без большого хвоста",
    }.get(archetype, "локальный аэропорт остаётся главным фактическим датчиком")


def _scene_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    regime = str(scenario.get("day_regime") or "mixed")
    growth = str(scenario.get("growth_state") or "flat")
    truth_mode = str(scenario.get("market_truth_mode") or "")
    temp = _fmt_temp(snapshot.get("temperature_c"))
    sky_state = str(scenario.get("cloud_block_state") or "")
    sun_state = str(scenario.get("sun_state") or "")

    if truth_mode == "source_mismatch":
        return (
            f"Воздух сейчас выглядит теплее рыночной опоры: live показывает {temp}, "
            "но settlement-aware максимум не подтверждает этот ход"
        )
    if regime == "wet_suppressed":
        return "Воздух тяжёлый и влажный: осадки забирают у дня чистое окно прогрева"
    if regime == "cloud_suppressed":
        return "Небо держит день закрытым: свет проходит слабо, воздух прогревается вязко"
    if regime == "wind_limited":
        return "День не мёртвый, но поток постоянно снимает часть накопленного тепла"
    if regime == "closeout" or growth == "post_peak":
        return "Воздух уже не собирает новый разгон: основной дневной пик, похоже, позади"
    if regime == "near_cap" or growth == "near_cap":
        return "День уже собрал почти весь доступный максимум, дальше остаётся короткий хвост"
    if regime == "clean_strong" or growth == "working":
        return "День открыт и дышит легко: солнце и сухой фон дают воздуху рабочий разгон"
    if sun_state in {"strong", "moderate"} and sky_state in {"open", "light"}:
        return "Фон дня живой: свет ещё проходит, воздух может добирать без грубого тормоза"
    if sky_state in {"moderate", "material"}:
        return "День читается рвано: облака не закрывают всё полностью, но уже мешают разгону"
    return "День идёт без яркого импульса: воздух держится ровно, но сильного разгона не видно"


def _motion_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    growth = str(scenario.get("growth_state") or "flat")
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    if growth == "working":
        return "Движение вверх ещё живое, но его должен подтвердить следующий апдейт"
    if growth == "mixed":
        return "Движение рваное: часть факторов толкает вверх, часть сразу забирает темп"
    if growth == "suppressed":
        return "День вязнет: даже оставшийся запас по максимуму не превращается в чистый рост"
    if growth == "possible":
        return "День может слегка добрать, но это скорее медленный хвост, чем ускорение"
    if growth == "near_cap":
        return "День держится у потолка, а не разгоняется заново"
    if growth == "post_peak":
        return "День выдыхается, новый максимум отсюда всё менее вероятен"
    if growth == "uncertain":
        return "Движение нельзя читать уверенно, пока источники не сойдутся"
    if trend is not None and trend > 0.2:
        return "Температура ещё шевелится вверх, но силы для большого шага пока не видно"
    return "Движение почти плоское: день скорее удерживает уровень, чем строит новый пик"


def _driver_sentence(scenario: Dict[str, Any]) -> str:
    driver = str(scenario.get("main_support") or "").strip()
    driver_key = str(scenario.get("main_support_key") or "")
    if not driver or "явного драйвера" in driver or driver_key in {"no_precip", "wind_ok"}:
        return "Главный двигатель не выражен: день держится скорее на инерции фона"
    return f"Главный двигатель — {driver}"


def _tension_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    limiter = str(scenario.get("main_limit") or "").strip()
    if truth_mode == "source_mismatch":
        return "Главное напряжение — source mismatch; proxy нельзя повышать до market-confirmed"
    if not limiter or "не видно" in limiter:
        return "Явного погодного тормоза мало, поэтому главный риск — нехватка нового импульса"
    return f"Главное напряжение — {limiter}"


def _trajectory_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    conclusion = str(scenario.get("conclusion") or "")
    next_level = _fmt_temp(snapshot.get("next_level_target_c"))
    truth_mode = str(scenario.get("market_truth_mode") or "")
    if truth_mode == "source_mismatch":
        return "Ближайший ход — ждать схождения источников, а не считать новый максимум финалом"
    if conclusion == "Температура будет расти.":
        return f"Ближайшая траектория смотрит вверх; следующий уровень {next_level} остаётся рабочей целью"
    if conclusion == "Температура может слегка добрать, но сильного роста не видно.":
        return f"Ближайшая траектория допускает слабый добор к {next_level}, но без свободного запаса"
    return "Ближайшая траектория скорее боковая: новый сильный максимум не выглядит главным сценарием"


def _meaning_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "not_applicable")
    growth = str(scenario.get("growth_state") or "")
    proxy = _fmt_temp(snapshot.get("day_max_c"))
    market = _fmt_temp(snapshot.get("market_reference_max_c"))
    forecast = _to_float(snapshot.get("forecast_max_c"))
    anchor = _to_float(snapshot.get("market_reference_max_c")) or _to_float(snapshot.get("day_max_c"))
    upper_not_live = (
        forecast is not None
        and anchor is not None
        and forecast - anchor >= 0.8
        and growth not in {"working"}
    )
    if truth_mode == "market_confirmed":
        if upper_not_live:
            return (
                f"Для max это значит: уровень {market if market != '—' else proxy} уже подтверждён; "
                "верхние уровни пока не подтверждены текущим ходом дня"
            )
        return f"Для max это значит: уровень {market if market != '—' else proxy} уже подтверждён как рыночная опора"
    if truth_mode == "pending_confirmation":
        return f"Для max это значит: рынок смотрит на {market}, но финальность ещё закрыта не полностью"
    if truth_mode == "source_mismatch":
        return f"Для max это значит: proxy {proxy} остаётся кандидатом, market reference {market} главнее"
    if truth_mode == "proxy_only":
        return f"Для max это значит: {proxy} пока наблюдение, а не settlement-confirmed правда"
    return f"Для max это значит: текущая вершина {proxy} важна, но её надо читать через ход дня"


def build_weather_scene_narrative(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, str]:
    """Build a compact atmospheric narrative without changing truth or decisions."""
    icao = str(snapshot.get("icao") or "").upper()
    regime = str(scenario.get("day_regime") or "mixed")
    growth = str(scenario.get("growth_state") or "flat")
    truth_mode = str(scenario.get("market_truth_mode") or "not_applicable")
    trend = _to_float(snapshot.get("temperature_trend_1h_c_per_h"))
    scene = _sentence(_scene_sentence(snapshot, scenario))
    motion = _sentence(_motion_sentence(snapshot, scenario))
    driver = _sentence(_driver_sentence(scenario))
    tension = _sentence(_tension_sentence(snapshot, scenario))
    trajectory = _sentence(_trajectory_sentence(snapshot, scenario))
    meaning = _sentence(_meaning_sentence(snapshot, scenario))
    lens = _sentence(_city_lens(icao))
    return {
        "scene": prefix_signal(scene, today_scene_emoji(regime, growth, truth_mode)),
        "motion": prefix_signal(motion, today_motion_emoji(growth, trend)),
        "driver": prefix_signal(driver, driver_emoji(driver)),
        "tension": prefix_signal(tension, tension_emoji(tension, truth_mode)),
        "trajectory": trajectory,
        "meaning": prefix_signal(meaning, meaning_emoji(truth_mode)),
        "city_lens": lens,
        "regime": regime,
        "archetype": CITY_NARRATIVE_ARCHETYPE.get(icao, "generic_airport"),
    }
