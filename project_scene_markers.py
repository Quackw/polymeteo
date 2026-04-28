"""ARCH_TAG: live-support
ARCH_ROLE: Compact scene/day-type labels for today and tomorrow cards.

Scene markers are narrative-only labels. They help humans read the day type
quickly and must not change forecast, truth, settlement, alert, or market logic.
"""

from __future__ import annotations

from typing import Any, Dict


TRADING_SCENE_CITIES = {"LTAC", "UUWW", "LTFM", "LLBG", "EGLC"}


def _to_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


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

