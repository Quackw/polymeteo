#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║  POLYMARKET WEATHER SCANNER                             ║
║  Сканирует ВСЕ активные погодные контракты              ║
║  Находит станцию, источник, odds — и шлёт в Telegram   ║
╚══════════════════════════════════════════════════════════╝
"""

import urllib.request
import json
import re
import time
from datetime import datetime

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from project_paths import data_file
from project_runtime import fetch_text, project_alerts_enabled, send_telegram

# База городов: Polymarket slug → ICAO станция
CITY_TO_ICAO = {
    "tel-aviv":      "LLBG",
    "milan":         "LIMC",
    "ankara":        "LTAC",
    "london":        "EGLL",
    "paris":         "LFPG",
    "madrid":        "LEMD",
    "rome":          "LIRF",
    "athens":        "LGAV",
    "istanbul":      "LTFM",
    "berlin":        "EDDB",
    "amsterdam":     "EHAM",
    "vienna":        "LOWW",
    "warsaw":        "EPWA",
    "kiev":          "UKBB",
    "moscow":        "UUEE",
    "dubai":         "OMDB",
    "riyadh":        "OERK",
    "cairo":         "HECA",
    "new-york":      "KJFK",
    "los-angeles":   "KLAX",
    "chicago":       "KORD",
    "miami":         "KMIA",
    "houston":       "KHOU",
    "phoenix":       "KPHX",
    "dallas":        "KDFW",
    "las-vegas":     "KLAS",
    "denver":        "KDEN",
    "seattle":       "KSEA",
    "toronto":       "CYYZ",
    "tokyo":         "RJTT",
    "beijing":       "ZBAA",
    "singapore":     "WSSS",
    "sydney":        "YSSY",
    "bangkok":       "VTBD",
    "mumbai":        "VABB",
    "delhi":         "VIDP",
}

def fetch(url, timeout=15):
    return fetch_text(
        url,
        timeout=timeout,
        user_agent="Mozilla/5.0 PolyWeatherScanner/1.0",
        accept="application/json",
        source="ScannerHTTP",
    )

def send_tg(msg):
    if not project_alerts_enabled():
        return
    send_telegram(msg, chat_id=TELEGRAM_CHAT_ID, source="ScannerTG")

def get_current_temp_metar(icao):
    """Получаем текущую температуру по METAR."""
    url = f"https://tgftp.nws.noaa.gov/data/observations/metar/stations/{icao}.TXT"
    raw = fetch(url)
    if not raw: return None, None
    for line in raw.split("\n"):
        if line.startswith(icao):
            # Базовая T
            m = re.search(r'\b(M?)(\d{2})/(M?)(\d{2})\b', line)
            if m:
                t = (-1 if m.group(1)=='M' else 1) * int(m.group(2))
                # RMK точная
                rmk = re.search(r'T([01])(\d{3})([01])(\d{3})', line)
                if rmk:
                    t = (-1 if rmk.group(1)=='1' else 1) * int(rmk.group(2)) / 10
                return t, line.strip()
    return None, None

def scan_polymarket_weather_contracts():
    """Сканируем Polymarket Gamma API на погодные контракты."""
    print("  🔍 Сканирую Polymarket...")
    contracts = []

    # Пробуем разные endpoints Polymarket
    urls = [
        "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=200&tag=weather",
        "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=100&keyword=temperature",
        "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=100&keyword=highest+temperature",
        "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=100&keyword=weather",
    ]

    seen_ids = set()
    all_markets = []

    for url in urls:
        raw = fetch(url)
        if not raw: continue
        try:
            data = json.loads(raw)
            markets = data if isinstance(data, list) else data.get("markets", [])
            for m in markets:
                mid = m.get("id") or m.get("condition_id", "")
                if mid not in seen_ids:
                    seen_ids.add(mid)
                    all_markets.append(m)
        except Exception as e:
            print(f"  [parse] {e}")
        time.sleep(0.5)

    print(f"  Найдено рынков всего: {len(all_markets)}")

    # Фильтруем погодные
    weather_keywords = ["temperature", "weather", "celsius", "fahrenheit", "warm", "cold", "hot", "degrees", "temp"]

    for m in all_markets:
        title = (m.get("question") or m.get("title") or m.get("description") or "").lower()
        if not any(kw in title for kw in weather_keywords):
            continue

        # Определяем город и ICAO
        icao = None
        city_found = None
        for city, code in CITY_TO_ICAO.items():
            if city in title or city.replace("-", " ") in title:
                icao = code
                city_found = city
                break

        # Текущая котировка
        outcomes = m.get("outcomes", [])
        outcome_prices = m.get("outcomePrices", [])
        volume = m.get("volume", 0) or m.get("volumeNum", 0)
        end_date = m.get("endDate") or m.get("end_date_iso", "")

        contracts.append({
            "id":       m.get("id") or m.get("condition_id"),
            "title":    m.get("question") or m.get("title", ""),
            "city":     city_found,
            "icao":     icao,
            "outcomes": outcomes,
            "prices":   outcome_prices,
            "volume":   volume,
            "end_date": end_date[:10] if end_date else "?",
            "url":      f"https://polymarket.com/event/{m.get('slug', '')}",
        })

    return contracts

def analyze_contract(c):
    """Анализируем контракт: сравниваем котировки с реальной T."""
    if not c["icao"]:
        return None

    current_t, metar_str = get_current_temp_metar(c["icao"])
    if current_t is None:
        return None

    # Пытаемся найти исход соответствующий текущей T
    rounded = round(current_t)
    edge = None
    best_outcome = None
    best_price = None

    for i, outcome in enumerate(c["outcomes"]):
        try:
            price = float(c["prices"][i]) if i < len(c["prices"]) else None
        except:
            price = None

        # Ищем совпадение с текущей T
        out_str = str(outcome).lower()
        if str(rounded) in out_str or f"{rounded}°" in out_str:
            best_outcome = outcome
            best_price = price
            if price and price < 0.6:  # цена ниже 60% при очевидном совпадении
                edge = price

    return {
        "current_t": current_t,
        "metar": metar_str,
        "best_outcome": best_outcome,
        "best_price": best_price,
        "edge": edge,
    }

def build_scanner_report(contracts, analyses):
    """Формируем отчёт для Telegram."""
    lines = [
        f"🔍 <b>POLYMARKET WEATHER SCANNER</b>",
        f"📅 {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        f"Найдено контрактов: {len(contracts)}",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
    ]

    edge_contracts = []
    normal_contracts = []

    for c, a in zip(contracts, analyses):
        if a is None:
            normal_contracts.append((c, a))
            continue
        if a.get("edge"):
            edge_contracts.append((c, a))
        else:
            normal_contracts.append((c, a))

    if edge_contracts:
        lines.append(f"\n🎯 <b>ПОТЕНЦИАЛЬНЫЙ EDGE ({len(edge_contracts)} контракт(а)):</b>")
        for c, a in edge_contracts[:5]:
            lines += [
                f"\n📌 <b>{c['title'][:60]}</b>",
                f"   Станция: {c['icao']} | T сейчас: {a['current_t']:.1f}°C",
                f"   Исход: {a['best_outcome']} | Котировка: {a['best_price']:.0%}" if a['best_price'] else "   ?",
                f"   🔗 {c['url']}",
            ]
    else:
        lines.append("\n✅ Явных расхождений котировок с реальной T не найдено")

    lines.append(f"\n\n📊 <b>ВСЕ АКТИВНЫЕ КОНТРАКТЫ:</b>")
    for c, a in (normal_contracts + edge_contracts)[:15]:
        t_str = f"{a['current_t']:.1f}°C" if a and a.get("current_t") else "—"
        icao_str = c['icao'] or "?"
        lines.append(f"• {c['title'][:50]}... | {icao_str} | T={t_str} | {c['end_date']}")

    return "\n".join(lines)

def main():
    print("""
╔══════════════════════════════════════════════════════╗
║  POLYMARKET WEATHER SCANNER                         ║
╚══════════════════════════════════════════════════════╝
""")
    send_tg("🔍 <b>Запускаю сканер Polymarket...</b>\nИщу все активные погодные контракты.")

    contracts = scan_polymarket_weather_contracts()
    print(f"  Погодных контрактов: {len(contracts)}")

    if not contracts:
        msg = ("⚠️ <b>Сканер Polymarket</b>\n\n"
               "Погодных контрактов не найдено через API.\n"
               "Возможно Polymarket заблокировал автоматические запросы.\n\n"
               "Используй ручную проверку: polymarket.com → Weather")
        send_tg(msg)
        return contracts

    print("  📊 Анализирую контракты vs реальная T...")
    analyses = []
    for c in contracts:
        a = analyze_contract(c)
        analyses.append(a)
        time.sleep(0.3)

    report = build_scanner_report(contracts, analyses)
    send_tg(report)
    print("  ✅ Отчёт отправлен в Telegram!")

    # Сохраняем данные
    with open(data_file("polymarket_contracts.json"), "w", encoding="utf-8") as f:
        json.dump(contracts, f, ensure_ascii=False, indent=2)
    print("  💾 Сохранено: polymarket_contracts.json")

    return contracts

if __name__ == "__main__":
    main()
