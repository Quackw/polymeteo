"""ARCH_TAG: live-support
ARCH_ROLE: Presentation-only weather card narrative, scene markers, and emoji signals.

Narrative elements are presentation-only hints. They must not change weather truth,
max logic, settlement logic, alert routing, or market decisions.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


# ---------------------------------------------------------------------------
# Atmosphere emoji helpers
# ---------------------------------------------------------------------------


ATMOSPHERE_EMOJI = {
    "morning": "🌅",
    "clean_warm": "🔆",
    "muted": "⛅",
    "cloud_cap": "☁️",
    "heavy": "🌫️",
    "fade": "💤",
    "up": "⬆️",
    "down": "⬇️",
    "flat": "↔️",
    "hold": "⚖️",
    "wind": "💨",
    "moisture": "💧",
    "humid": "💦",
    "marine": "🌊",
    "support": "📌",
    "market_hit": "🎯",
    "risk": "⚠️",
    "market": "💹",
    "ok": "✅",
    "weak": "❌",
    "spike": "🔥",
}

_KNOWN_PREFIXES = tuple(sorted(set(ATMOSPHERE_EMOJI.values()), key=len, reverse=True))


def prefix_signal(text: str, emoji: Optional[str]) -> str:
    """Prefix text with one stable emoji unless it already has one."""
    cleaned = str(text or "").strip()
    if not cleaned or not emoji:
        return cleaned
    if cleaned.startswith(_KNOWN_PREFIXES):
        return cleaned
    return f"{emoji} {cleaned}"


def today_scene_emoji(regime: str, growth: str, truth_mode: str) -> str:
    if truth_mode == "source_mismatch":
        return ATMOSPHERE_EMOJI["risk"]
    if regime in {"closeout"} or growth == "post_peak":
        return ATMOSPHERE_EMOJI["fade"]
    if regime in {"wet_suppressed"}:
        return ATMOSPHERE_EMOJI["heavy"]
    if regime in {"cloud_suppressed"}:
        return ATMOSPHERE_EMOJI["cloud_cap"]
    if regime in {"near_cap"} or growth == "near_cap":
        return ATMOSPHERE_EMOJI["hold"]
    if regime in {"clean_strong"} or growth == "working":
        return ATMOSPHERE_EMOJI["clean_warm"]
    if regime in {"wind_limited", "mixed"} or growth == "mixed":
        return ATMOSPHERE_EMOJI["muted"]
    return ATMOSPHERE_EMOJI["hold"]


def today_motion_emoji(growth: str, trend: Optional[float] = None) -> str:
    if growth == "working":
        return ATMOSPHERE_EMOJI["up"]
    if growth in {"post_peak", "suppressed"}:
        return ATMOSPHERE_EMOJI["down"]
    if growth in {"near_cap", "possible", "flat"}:
        return ATMOSPHERE_EMOJI["flat"]
    if growth in {"mixed", "uncertain"}:
        return ATMOSPHERE_EMOJI["hold"]
    if trend is not None and trend > 0.2:
        return ATMOSPHERE_EMOJI["up"]
    return ATMOSPHERE_EMOJI["flat"]


def driver_emoji(text: str) -> str:
    lowered = str(text or "").lower()
    if any(token in lowered for token in ("солн", "сух", "прогрев", "тепл")):
        return ATMOSPHERE_EMOJI["clean_warm"]
    if "вет" in lowered:
        return ATMOSPHERE_EMOJI["wind"]
    if any(token in lowered for token in ("мор", "бриз")):
        return ATMOSPHERE_EMOJI["marine"]
    if any(token in lowered for token in ("влаж", "рос", "дефиц")):
        return ATMOSPHERE_EMOJI["moisture"]
    if "облак" in lowered:
        return ATMOSPHERE_EMOJI["muted"]
    return ATMOSPHERE_EMOJI["hold"]


def tension_emoji(text: str, truth_mode: str = "") -> str:
    lowered = str(text or "").lower()
    if truth_mode == "source_mismatch" or any(token in lowered for token in ("mismatch", "риск", "нельзя", "расход")):
        return ATMOSPHERE_EMOJI["risk"]
    if any(token in lowered for token in ("тормоз", "пик", "потол", "облак", "ветер", "нехват")):
        return ATMOSPHERE_EMOJI["risk"]
    return ATMOSPHERE_EMOJI["hold"]


def meaning_emoji(truth_mode: str) -> str:
    if truth_mode == "market_confirmed":
        return ATMOSPHERE_EMOJI["support"]
    if truth_mode == "pending_confirmation":
        return ATMOSPHERE_EMOJI["hold"]
    if truth_mode == "source_mismatch":
        return ATMOSPHERE_EMOJI["risk"]
    if truth_mode == "proxy_only":
        return ATMOSPHERE_EMOJI["hold"]
    return ATMOSPHERE_EMOJI["support"]


def tomorrow_scene_emoji(scenario: str) -> str:
    return {
        "clean_warming_day": ATMOSPHERE_EMOJI["clean_warm"],
        "capped_day": ATMOSPHERE_EMOJI["muted"],
        "late_release_day": ATMOSPHERE_EMOJI["morning"],
        "plateau_day": ATMOSPHERE_EMOJI["hold"],
        "risky_spike_day": ATMOSPHERE_EMOJI["spike"],
        "heavy_humid_day": ATMOSPHERE_EMOJI["heavy"],
        "uncertain_day": ATMOSPHERE_EMOJI["risk"],
    }.get(str(scenario or ""), ATMOSPHERE_EMOJI["hold"])


def tomorrow_motion_emoji(scenario: str) -> str:
    return {
        "clean_warming_day": ATMOSPHERE_EMOJI["up"],
        "late_release_day": ATMOSPHERE_EMOJI["up"],
        "risky_spike_day": ATMOSPHERE_EMOJI["risk"],
        "capped_day": ATMOSPHERE_EMOJI["flat"],
        "heavy_humid_day": ATMOSPHERE_EMOJI["flat"],
        "plateau_day": ATMOSPHERE_EMOJI["flat"],
        "uncertain_day": ATMOSPHERE_EMOJI["hold"],
    }.get(str(scenario or ""), ATMOSPHERE_EMOJI["flat"])


def force_emoji(kind: str, text: str = "") -> str:
    lowered = str(text or "").lower()
    if kind == "cloud":
        if any(token in lowered for token in ("почти открыто", "проходит", "окно")):
            return ATMOSPHERE_EMOJI["muted"]
        return ATMOSPHERE_EMOJI["cloud_cap"]
    if kind == "wind":
        if any(token in lowered for token in ("мор", "бриз")):
            return ATMOSPHERE_EMOJI["marine"]
        return ATMOSPHERE_EMOJI["wind"]
    if kind == "moisture":
        if any(token in lowered for token in ("вязк", "влаж", "мокр")):
            return ATMOSPHERE_EMOJI["humid"]
        return ATMOSPHERE_EMOJI["moisture"]
    if kind == "market":
        return ATMOSPHERE_EMOJI["market"]
    return ATMOSPHERE_EMOJI["hold"]


# ---------------------------------------------------------------------------
# Shared helpers & compact scene markers
# ---------------------------------------------------------------------------


TRADING_SCENE_CITIES = {"LTAC", "UUWW", "LTFM", "LLBG", "EGLC"}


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


def _city_tag(icao: str, base: str) -> str:
    icao = str(icao or "").upper()
    city_overrides = {
        "LTAC": {
            "clean": "сухой высокогорный рывок",
            "plateau": "спокойное плато",
            "capped": "ветер режет пик",
            "late": "резкий континентальный день",
            "humid": "тяжёлый сухой спор",
            "spike": "узкое окно рывка",
        },
        "UUWW": {
            "clean": "медленный тёплый ход",
            "plateau": "медленное удержание",
            "capped": "тяжёлый межсезонный день",
            "late": "поздний ломкий прогрев",
            "humid": "тяжёлый влажный день",
            "spike": "ломкое окно рывка",
        },
        "LTFM": {
            "clean": "рваный прогрев",
            "plateau": "морское удержание",
            "capped": "морской приглушённый день",
            "late": "поздний морской добор",
            "humid": "тяжёлый влажный день",
            "spike": "узкое окно вспышки",
            "wind": "ветер съедает верхушку",
        },
        "LLBG": {
            "clean": "сухой быстрый прогрев",
            "plateau": "морское удержание",
            "capped": "бриз приглушает пик",
            "late": "поздний сухой добор",
            "humid": "тяжёлый влажный день",
            "spike": "узкое окно вспышки",
            "post_peak": "тёплый выдыхающийся день",
        },
        "EGLC": {
            "clean": "чистое окно потепления",
            "plateau": "скучное удержание",
            "capped": "мягкий серый день",
            "late": "позднее окно потепления",
            "humid": "тяжёлый влажный день",
            "spike": "узкое окно потепления",
        },
    }
    return city_overrides.get(icao, {}).get(base, {
        "clean": "чистый тёплый день",
        "plateau": "скучное удержание",
        "capped": "приглушённый прогрев",
        "late": "поздний тёплый рывок",
        "humid": "тяжёлый влажный день",
        "spike": "узкое окно вспышки",
        "post_peak": "тёплый выдыхающийся день",
        "wind": "ветер режет пик",
        "mismatch": "спорный максимум",
    }.get(base, base))


def build_today_scene_marker(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    """Return a compact observed-day marker for today's card."""
    icao = str(snapshot.get("icao") or "").upper()
    truth_mode = str(scenario.get("market_truth_mode") or "")
    if truth_mode == "source_mismatch" or scenario.get("max_consistency_state") == "mismatch":
        return _city_tag(icao, "mismatch")

    regime = str(scenario.get("day_regime") or "mixed")
    growth = str(scenario.get("growth_state") or "flat")
    cloud = _to_float(snapshot.get("cloud_cover_pct"))
    humidity = _to_float(snapshot.get("humidity_pct"))
    wind_kt = _to_float(snapshot.get("wind_speed_kt"))
    day_max = _to_float(snapshot.get("day_max_c"))
    temp = _to_float(snapshot.get("temperature_c"))
    gap_from_max = None if day_max is None or temp is None else day_max - temp

    is_heavy = (
        regime == "wet_suppressed"
        or (humidity is not None and humidity >= 78)
    )
    if is_heavy:
        return _city_tag(icao, "humid")

    if regime == "cloud_suppressed" or (cloud is not None and cloud >= 75):
        return _city_tag(icao, "capped")

    if regime == "wind_limited" or (wind_kt is not None and wind_kt >= 18):
        return _city_tag(icao, "wind")

    if scenario.get("post_peak_flag") or growth == "post_peak":
        if cloud is not None and cloud <= 45 and (humidity is None or humidity < 72):
            if icao in {"LLBG", "LTAC"}:
                return _city_tag(icao, "clean")
            return _city_tag(icao, "post_peak")
        return _city_tag(icao, "plateau")

    if growth == "working":
        if cloud is None or cloud <= 45:
            return _city_tag(icao, "clean")
        return _city_tag(icao, "late")

    if scenario.get("near_cap_flag") or growth in {"near_cap", "possible", "flat"}:
        return _city_tag(icao, "plateau")

    if growth == "mixed":
        return _city_tag(icao, "late" if gap_from_max is not None and gap_from_max > 0.6 else "plateau")

    if regime in {"near_cap", "mixed"}:
        return _city_tag(icao, "plateau")

    return _city_tag(icao, "plateau")


def build_tomorrow_scene_marker(icao: str, scenario: str) -> str:
    """Return a compact forecast-scenario marker for tomorrow's card."""
    scenario_key = str(scenario or "").strip()
    scenario_to_base = {
        "clean_warming_day": "clean",
        "capped_day": "capped",
        "late_release_day": "late",
        "plateau_day": "plateau",
        "risky_spike_day": "spike",
        "heavy_humid_day": "humid",
        "uncertain_day": "mismatch",
    }
    return _city_tag(str(icao or "").upper(), scenario_to_base.get(scenario_key, "plateau"))


# ---------------------------------------------------------------------------
# Today atmospheric scene narrative
# ---------------------------------------------------------------------------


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
