#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║  EDGE FINDER — Поиск расхождений котировок             ║
║  Сравнивает реальную T с ценами на Polymarket          ║
║  Находит "лёгкие деньги"                               ║
╚══════════════════════════════════════════════════════════╝
"""

import urllib.request
import json
import re
import time
from datetime import datetime

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from core.project_runtime import fetch_text, project_alerts_enabled, send_telegram

# Активные контракты для поиска edge
# Добавляй сюда по мере появления новых контрактов
KNOWN_CONTRACTS = [
    {
        "name":     "Tel Aviv Highest Temp Apr 2",
        "icao":     "LLBG",
        "date":     "2026-04-02",
        "url":      "https://polymarket.com/event/highest-temperature-in-tel-aviv-on-april-2-2026",
        "source":   "NOAA/weather.gov",
        "outcomes": [("≤20", 20.5), ("21", 21.5), ("22", 22.5), ("23", 23.5),
                     ("24", 24.5), ("25", 25.5), ("26", 26.5), ("27", 27.5),
                     ("28", 28.5), ("29", 29.5), ("≥30", 999)],
    },
    # Добавь новые контракты сюда когда появятся:
    # {"name": "...", "icao": "...", "date": "...", "url": "...", "outcomes": [...]},
]

def fetch(url):
    return fetch_text(url, timeout=12, user_agent="EdgeFinder/1.0", source="EdgeHTTP")

def send_tg(msg):
    if not project_alerts_enabled():
        return
    send_telegram(msg, chat_id=TELEGRAM_CHAT_ID, source="EdgeTG")

def get_metar_temp(icao):
    url = f"https://tgftp.nws.noaa.gov/data/observations/metar/stations/{icao}.TXT"
    raw = fetch(url)
    if not raw: return None, None, None
    for line in raw.split("\n"):
        line = line.strip()
        if line.startswith(icao):
            td_val = None
            m = re.search(r'\b(M?)(\d{2})/(M?)(\d{2})\b', line)
            if m:
                t = (-1 if m.group(1)=='M' else 1) * int(m.group(2))
                td_val = (-1 if m.group(3)=='M' else 1) * int(m.group(4))
                rmk = re.search(r'T([01])(\d{3})([01])(\d{3})', line)
                if rmk:
                    t = (-1 if rmk.group(1)=='1' else 1) * int(rmk.group(2)) / 10
                    td_val = (-1 if rmk.group(3)=='1' else 1) * int(rmk.group(4)) / 10
                return t, td_val, line
    return None, None, None

def get_taf_data(icao):
    url = f"https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/{icao}.TXT"
    raw = fetch(url)
    if not raw: return {}, ""
    taf_line = ""
    for line in raw.split("\n"):
        if "TAF" in line and icao in line:
            taf_line = line.strip()
            break
    taf = {}
    m = re.search(r'TX(\d{2})/(\d{4})Z', taf_line)
    if m: taf["tx"], taf["tx_time"] = int(m.group(1)), m.group(2)
    m = re.search(r'TN(\d{2})/(\d{4})Z', taf_line)
    if m: taf["tn"], taf["tn_time"] = int(m.group(1)), m.group(2)
    return taf, taf_line

def determine_likely_outcome(current_t, taf_data, contract):
    """
    Определяем наиболее вероятный исход на основе:
    1. Текущей температуры
    2. Прогноза TAF TX
    3. Времени суток
    """
    now_utc = datetime.utcnow().hour

    # Если дневной пик ещё не наступил (до 14:00 UTC)
    if now_utc < 12:
        # Используем TAF TX если есть
        if taf_data.get("tx"):
            predicted_max = taf_data["tx"]
        else:
            # Эвристика: прибавляем к текущей T потенциал прогрева
            predicted_max = current_t + max(0, 12 - now_utc) * 0.4
    else:
        # После 14:00 — текущая T близка к максимуму
        predicted_max = current_t

    # Определяем исход
    rounded = round(predicted_max)
    if rounded <= 20: return "≤20", predicted_max, 20.0
    if rounded >= 30: return "≥30", predicted_max, 30.0
    return str(rounded), predicted_max, float(rounded)

def analyze_edge(contract):
    """Анализируем один контракт на наличие edge."""
    icao     = contract["icao"]
    outcomes = contract["outcomes"]

    # Получаем данные
    current_t, td, metar = get_metar_temp(icao)
    taf_data, taf_line   = get_taf_data(icao)

    if current_t is None:
        return None

    # Определяем вероятный исход
    likely_name, predicted_max, predicted_rounded = determine_likely_outcome(current_t, taf_data, contract)

    # Вычисляем расстояние до всех границ .5
    spread = current_t - td if td is not None else None
    dew_depression = spread

    # Риск для ставки
    risk_factors = []
    if spread is not None and spread < 5:
        risk_factors.append("💧 Влажный воздух — прогрев ограничен")
    if taf_data.get("tx"):
        if abs(taf_data["tx"] - predicted_rounded) >= 2:
            risk_factors.append(f"⚠️ TAF TX={taf_data['tx']}°C расходится с прогнозом")

    # Расстояние до ближайшей границы .5
    thresholds = [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5]
    nearest_thr   = min(thresholds, key=lambda x: abs(predicted_max - x))
    dist_to_thr   = abs(predicted_max - nearest_thr)

    # Confidence
    if dist_to_thr > 0.7:
        confidence = "🟢 ВЫСОКАЯ"
        confidence_note = "Далеко от границы .5 — результат предсказуем"
    elif dist_to_thr > 0.3:
        confidence = "🟡 СРЕДНЯЯ"
        confidence_note = "Умеренный риск смены исхода"
    else:
        confidence = "🔴 НИЗКАЯ"
        confidence_note = "Очень близко к границе .5 — высокий риск!"

    return {
        "current_t":      current_t,
        "td":             td,
        "spread":         spread,
        "taf":            taf_data,
        "predicted_max":  predicted_max,
        "likely_outcome": likely_name,
        "confidence":     confidence,
        "confidence_note":confidence_note,
        "dist_to_thr":    dist_to_thr,
        "nearest_thr":    nearest_thr,
        "risk_factors":   risk_factors,
        "metar":          metar,
    }

def build_edge_report(contract, analysis):
    if analysis is None:
        return f"⚠️ {contract['name']}: нет данных по станции {contract['icao']}"

    a = analysis
    taf = a["taf"]
    now_str = datetime.now().strftime("%H:%M")

    lines = [
        f"💡 <b>EDGE FINDER — {contract['name']}</b>",
        f"📅 {contract['date']} | {now_str}",
        f"📡 Станция: {contract['icao']} | Источник: {contract['source']}",
        f"\n<code>{a['metar']}</code>",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🌡 T сейчас: <b>{a['current_t']:.1f}°C</b>",
    ]

    if a["spread"] is not None:
        lines.append(f"💧 Спред ΔT: {a['spread']:.0f}°C")
    if taf.get("tx"):
        lines.append(f"📋 TAF TX: {taf['tx']}°C в {taf['tx_time']}Z")

    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🎯 Прогнозируемый MAX: <b>{a['predicted_max']:.1f}°C</b>",
        f"📌 Вероятный исход: <b>{a['likely_outcome']}°C</b>",
        f"📏 До границы .5: {a['dist_to_thr']:.2f}°C (граница: {a['nearest_thr']:.1f}°C)",
        f"🔒 Уверенность: {a['confidence']}",
        f"   {a['confidence_note']}",
    ]

    if a["risk_factors"]:
        lines.append("\n⚠️ Риски:")
        for r in a["risk_factors"]:
            lines.append(f"  • {r}")

    below = int(a["nearest_thr"] - 0.5)
    above = int(a["nearest_thr"] + 0.5)
    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        f"💰 <b>РЕКОМЕНДАЦИЯ:</b>",
    ]

    if a["confidence"] == "🟢 ВЫСОКАЯ":
        lines.append(f"  ✅ Ставьте на <b>{a['likely_outcome']}°C</b> — высокая уверенность")
    elif a["confidence"] == "🟡 СРЕДНЯЯ":
        lines.append(f"  ⚡ Ставка на <b>{a['likely_outcome']}°C</b> возможна, но следите за T")
    else:
        lines.append(f"  ⚠️ СТАВКУ НЕ РЕКОМЕНДУЮ — T={a['current_t']:.1f}°C в {a['dist_to_thr']:.2f}°C от границы\n"
                     f"  Ещё немного — и исход сменится с {below}°C на {above}°C!")

    lines.append(f"\n🔗 {contract['url']}")
    return "\n".join(lines)

def run_edge_finder(send_to_telegram=True):
    """Запускаем поиск edge по всем известным контрактам."""
    reports = []
    for contract in KNOWN_CONTRACTS:
        print(f"  Анализирую: {contract['name']}...")
        analysis = analyze_edge(contract)
        report   = build_edge_report(contract, analysis)
        reports.append(report)
        if send_to_telegram:
            send_tg(report)
        print(report[:200])
        time.sleep(1)
    return reports

def main():
    print("""
╔══════════════════════════════════════════════════════╗
║  EDGE FINDER                                        ║
╚══════════════════════════════════════════════════════╝
""")
    send_tg("💡 <b>Edge Finder запущен!</b>\nИщу расхождения между котировками и реальными данными...")
    run_edge_finder()
    print("  ✅ Edge Finder завершён!")

if __name__ == "__main__":
    main()
