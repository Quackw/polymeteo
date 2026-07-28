"""Formatting helpers for signal_alerter.

Pure helpers only: no runtime reads, no Telegram sends, no alert decisions.
"""

from __future__ import annotations

from typing import Any, Optional

ICAO_CITY_NAMES_RU = {
    "EDDM": "Мюнхен",
    "EFHK": "Хельсинки",
    "LFPB": "Париж",
    "UUWW": "Москва",
    "RKSI": "Сеул",
    "RKPK": "Пусан",
    "ZGSZ": "Шэньчжэнь",
    "ZGGG": "Гуанчжоу",
    "NZWN": "Веллингтон",
    "EGLC": "Лондон",
    "LTFM": "Стамбул",
    "LLBG": "Тель-Авив",
    "LTAC": "Анкара",
    "ZSPD": "Шанхай",
    "RJTT": "Токио",
    "EPWA": "Варшава",
    "EHAM": "Амстердам",
    "LEMD": "Мадрид",
}
TEMPERATURE_STEP_ALERT_C = 1.0


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?", "—", "nan", "NaN"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _format_c(value: Optional[float], *, signed: bool = False) -> str:
    if value is None:
        return "—"
    if signed:
        return f"{value:+.1f}°C"
    return f"~{value:.1f}°C"


def _format_plain_c(value: Optional[float], *, signed: bool = False) -> str:
    if value is None:
        return "—"
    if signed:
        return f"{value:+.1f}°C"
    return f"{value:.1f}°C"


def _format_step(delta: Optional[float]) -> str:
    if delta is None:
        return "Шаг —"
    whole_steps = max(1, int(abs(delta) // TEMPERATURE_STEP_ALERT_C))
    sign = "+" if delta > 0 else "-"
    return f"Шаг {sign}{whole_steps}°C"


def city_label_for_icao(icao: Any) -> str:
    code = str(icao or "").strip().upper()
    return ICAO_CITY_NAMES_RU.get(code, code or "—")


def _state_label(state: Any) -> str:
    key = str(state or "").strip().upper()
    labels = {
        "ACCELERATING": "рост ускоряется",
        "RISING": "температура растёт",
        "BUILDING": "утренний прогрев",
        "STALLING": "рост замедлился",
        "UNSTABLE": "нестабильно",
        "PEAK_LOCKED": "пик зафиксирован",
        "TRACKING": "идёт наблюдение",
        "PEAK_SEARCH": "поиск дневного пика",
    }
    return labels.get(key, key.lower() if key else "состояние не определено")
