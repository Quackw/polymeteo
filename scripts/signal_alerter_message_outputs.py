"""Alert message output helpers for signal_alerter.

Pure helpers only: no runtime reads, no Telegram sends, no alert decisions.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from scripts.signal_alerter_formatting import (
    _format_c,
    _format_plain_c,
    _format_step,
    _safe_float,
    city_label_for_icao,
)


def _temperature_step_digest_message(events: Iterable[Mapping[str, Any]]) -> str:
    rows = []
    for event in events:
        city_label = city_label_for_icao(event.get("icao"))
        current_temp = _safe_float(event.get("current_temp"))
        delta_t = _safe_float(event.get("delta_t"))
        arrow = "📈" if (delta_t or 0.0) > 0 else "📉"
        rows.append(f"{arrow} [{city_label}] {_format_plain_c(current_temp)} ({_format_step(delta_t)})")
    return "\n".join(["🌡 Температурные шаги подтверждены:", *rows])


def _thermal_breakout_message(event: Mapping[str, Any]) -> str:
    delta_t = _safe_float(event.get("delta_t"))
    minutes = _safe_float(event.get("minutes"))
    velocity = _safe_float(event.get("temp_velocity"))
    city_label = city_label_for_icao(event.get("icao"))
    return "\n".join(
        [
            "🚨 EDGE ALERT: ТЕРМАЛЬНЫЙ ПРОБОЙ!",
            f"📍 {city_label}",
            f"🔥 Скачок: {_format_plain_c(delta_t, signed=True)} за последние {minutes:.0f} мин.",
            f"⚡ Скорость: {velocity:.1f}°C / час",
            "👉 Рынок может недооценивать верха. Ищите дешевые YES на дальних страйках!",
        ]
    )


def _thermal_breakout_watch_message(event: Mapping[str, Any]) -> str:
    delta_t = _safe_float(event.get("delta_t"))
    minutes = _safe_float(event.get("minutes"))
    target = _safe_float(event.get("target_strike"))
    target_label = str(event.get("target_label") or "").strip()
    if not target_label and target is not None:
        target_label = _format_plain_c(target)
    market_prob = _safe_float(event.get("market_implied_prob"))
    bot_prob = _safe_float(event.get("bot_true_prob"))
    edge_pct = _safe_float(event.get("edge_pct"))
    city_label = city_label_for_icao(event.get("icao"))
    return "\n".join(
        [
            f"🚨 THERMAL WATCH: {city_label}",
            f"Температура резко ускорилась: {_format_plain_c(delta_t, signed=True)} за {minutes:.0f} мин.",
            "",
            f"Цель рынка: {target_label}",
            f"Рынок оценивает: {market_prob:.0f}%",
            f"Наша вероятность: {bot_prob:.0f}%",
            f"Преимущество: +{edge_pct:.0f}%",
            "",
            "Смысл: рынок мог не успеть переоценить новый прогрев.",
            f"Действие: открыть карточку {city_label} и проверить YES вручную.",
        ]
    )


def _format_market_price(value: Any) -> str:
    price = _safe_float(value)
    if price is None:
        return "—"
    if price <= 1.0:
        return f"{price * 100:.0f}c"
    return f"{price:.0f}c"


def _buy_the_dip_watch_message(event: Mapping[str, Any]) -> str:
    city_label = city_label_for_icao(event.get("icao"))
    return "\n".join(
        [
            f"🚨 BUY_THE_DIP_WATCH: [{city_label}] рынок мог испугаться WU",
            f"📉 WU: {_format_plain_c(_safe_float(event.get('wu_temp_c')))} | 🛫 METAR/NOAA: {_format_plain_c(_safe_float(event.get('metar_temp_c')))}",
            f"🎯 Страйк: {event.get('market_label') or _format_plain_c(_safe_float(event.get('market_target_c')))} | YES: {_format_market_price(event.get('market_price'))}",
            f"🧠 Наш расчетный пик: {_format_c(_safe_float(event.get('expected_peak_c')))}",
            "⚠️ Авто-вход заблокирован Sanity Gate. Смысл: WU холоднее аэропорта, рынок может продавать временный шум.",
            "👉 Ручная проверка: если нет OVC/ливня/фронта и окно нагрева ещё открыто, смотри BUY YES на просадке.",
        ]
    )


def _exact_bucket_watch_message(event: Mapping[str, Any]) -> str:
    city_label = city_label_for_icao(event.get("icao"))
    target_label = str(event.get("target_label") or "").strip() or _format_plain_c(_safe_float(event.get("target_strike")))
    next_label = str(event.get("next_bucket_label") or "").strip()
    if not next_label or next_label == "—":
        next_label = _format_plain_c(_safe_float(event.get("next_bucket_c")))
    market_prob = _safe_float(event.get("market_implied_prob"))
    bot_prob = _safe_float(event.get("bot_true_prob"))
    edge_pct = _safe_float(event.get("edge_pct"))
    prob_line = None
    if market_prob is not None and bot_prob is not None:
        if edge_pct is not None:
            prob_line = f"Рынок: {market_prob:.0f}% | Наша: {bot_prob:.0f}% | Edge: {edge_pct:+.0f}%"
        else:
            prob_line = f"Рынок: {market_prob:.0f}% | Наша: {bot_prob:.0f}%"

    lines = [
        f"🚨 EXACT_BUCKET_WATCH: {city_label}",
        f"Bucket уже активен: max {_format_plain_c(_safe_float(event.get('day_max')))} → {target_label}",
        f"Расчетный пик: {_format_plain_c(_safe_float(event.get('expected_peak_c')))}; следующий bucket {next_label} не подтвержден.",
        f"YES {target_label}: {_format_market_price(event.get('market_price'))} | YES {next_label}: {_format_market_price(event.get('next_bucket_price'))}",
    ]
    if prob_line:
        lines.append(prob_line)
    lines.extend(
        [
            "Смысл: не прыгать механически на следующий градус, а проверить удержание exact bucket.",
            f"Действие: открыть карточку {city_label}, сверить WU/NOAA и цену вручную.",
        ]
    )
    return "\n".join(lines)


def _false_cap_message(event: Mapping[str, Any]) -> str:
    icao = str(event.get("icao") or "—").strip().upper() or "—"
    return (
        f"🚨 FALSE CAP DETECTED ({icao}): Marine shield failing. "
        "Dry continental mixing in progress. Temp dip is noise. "
        "Breakout highly probable. Look for cheap YES shares."
    )
