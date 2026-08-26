#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════╗
║  NEARBY STATIONS FINDER                                      ║
║  Ищет метеостанции рядом с каждым аэропортом                ║
║  Сравнивает температуру с официальными данными METAR        ║
╚══════════════════════════════════════════════════════════════╝

Задание №2: найти частные/ближние метеостанции рядом с аэропортами,
сравнить их данные с тем, что получает аэропорт.
"""

import urllib.request
import json
import math
from datetime import datetime, timezone

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from project_paths import data_file
from core.project_runtime import fetch_text, project_alerts_enabled, send_telegram

# Основные аэропорты
AIRPORTS = {
    "UUWW": {"name": "Moscow (Vnukovo) 🇷🇺",  "lat": 55.5953, "lon": 37.2617, "radius_deg": 0.7},
    "LLBG": {"name": "Tel Aviv (Ben Gurion) 🇮🇱", "lat": 32.0055, "lon": 34.8854, "radius_deg": 0.5},
    "LTFM": {"name": "Istanbul (New Airport) 🇹🇷", "lat": 41.2753, "lon": 28.7519, "radius_deg": 0.7},
    "RKPK": {"name": "Busan (Gimhae) 🇰🇷", "lat": 35.1795, "lon": 128.9382, "radius_deg": 1.0},
    "ZGSZ": {"name": "Shenzhen (Bao'an) 🇨🇳", "lat": 22.6393, "lon": 113.8107, "radius_deg": 0.8},
    "NZWN": {"name": "Wellington (International) 🇳🇿", "lat": -41.3272, "lon": 174.8053, "radius_deg": 2.0},
    "HKO":  {"name": "Hong Kong Observatory / urban HKO 🇭🇰", "lat": 22.3022, "lon": 114.1742, "radius_deg": 0.7},
    "KLGA": {"name": "NYC LaGuardia 🇺🇸", "lat": 40.7769, "lon": -73.8740, "radius_deg": 0.6},
    "KLAX": {"name": "Los Angeles LAX 🇺🇸", "lat": 33.9425, "lon": -118.4081, "radius_deg": 0.8},
    "KSEA": {"name": "Seattle Sea-Tac 🇺🇸", "lat": 47.4502, "lon": -122.3088, "radius_deg": 0.8},
}

def fetch(url, timeout=15):
    return fetch_text(
        url,
        timeout=timeout,
        user_agent="NearbyStations/1.0",
        accept="application/json",
        source="NearbyHTTP",
    )

def send_tg(msg):
    if not project_alerts_enabled():
        return
    send_telegram(msg, chat_id=TELEGRAM_CHAT_ID, source="NearbyTG")

def haversine_km(lat1, lon1, lat2, lon2):
    """Расстояние между двумя точками в километрах."""
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    return R * 2 * math.asin(math.sqrt(a))

def fetch_nearby_metars(lat, lon, radius_deg):
    """
    Получаем все METAR станции в прямоугольнике вокруг точки.
    Aviation Weather API bbox: lat1,lon1,lat2,lon2
    """
    lat1 = lat - radius_deg
    lat2 = lat + radius_deg
    lon1 = lon - radius_deg
    lon2 = lon + radius_deg
    url = (
        f"https://aviationweather.gov/api/data/metar"
        f"?bbox={lat1},{lon1},{lat2},{lon2}"
        f"&format=json&hours=2"
    )
    raw = fetch(url)
    if not raw:
        return []
    try:
        return json.loads(raw)
    except:
        return []

def get_airport_temp(icao):
    """Получаем текущую температуру основного аэропорта."""
    url = f"https://aviationweather.gov/api/data/metar?ids={icao}&format=json"
    raw = fetch(url)
    if not raw:
        return None, None
    try:
        data = json.loads(raw)
        if not data:
            return None, None
        obs = data[0]
        t = obs.get("temp")
        report_time = obs.get("reportTime", "")
        if t is not None:
            return float(t), report_time
    except:
        pass
    return None, None

def analyze_nearby(icao):
    """Анализируем ближние станции для одного аэропорта."""
    cfg = AIRPORTS[icao]
    print(f"\n{'='*55}")
    print(f"  {cfg['name']} ({icao})")
    print(f"  Центр: {cfg['lat']:.4f}°N, {cfg['lon']:.4f}°E")
    print(f"  Радиус поиска: ~{cfg['radius_deg']*111:.0f} км")
    print(f"{'='*55}")

    # Температура основного аэропорта
    airport_t, report_time = get_airport_temp(icao)
    if airport_t is not None:
        print(f"  Основной аэропорт {icao}: T = {airport_t:.1f}°C  ({report_time[:16]})")
    else:
        print(f"  Основной аэропорт {icao}: нет данных")

    # Ближние станции
    nearby = fetch_nearby_metars(cfg["lat"], cfg["lon"], cfg["radius_deg"])
    print(f"  Найдено станций в bbox: {len(nearby)}")

    # Дедупликация: оставляем только самое свежее наблюдение на станцию
    latest = {}
    for obs in nearby:
        sid = (obs.get("icaoId") or obs.get("stationId") or
               obs.get("site") or obs.get("id") or "")
        rt  = obs.get("reportTime", "")
        if not sid:
            continue
        if sid not in latest or rt > latest[sid].get("reportTime", ""):
            latest[sid] = obs

    results = []
    for sid, obs in latest.items():
        t     = obs.get("temp")
        slat  = obs.get("lat")
        slon  = obs.get("lon")
        rt    = obs.get("reportTime", "")
        elev  = obs.get("elev")
        name  = obs.get("name") or obs.get("sname") or ""

        if sid == icao:
            continue  # пропускаем сам аэропорт
        if t is None or slat is None or slon is None:
            continue

        t = float(t)
        dist_km = haversine_km(cfg["lat"], cfg["lon"], float(slat), float(slon))
        diff = t - airport_t if airport_t is not None else None

        results.append({
            "icao":     sid,
            "name":     name,
            "temp":     t,
            "lat":      float(slat),
            "lon":      float(slon),
            "dist_km":  dist_km,
            "diff":     diff,
            "time":     rt[:16] if rt else "?",
            "elev":     elev,
        })

    results.sort(key=lambda x: x["dist_km"])

    for r in results:
        diff_str = f"{r['diff']:+.1f}°C" if r["diff"] is not None else "?"
        elev_str = f" ({r['elev']}м)" if r["elev"] else ""
        name_str = f" — {r['name']}" if r["name"] else ""
        warn = " ⚠️" if r["diff"] is not None and abs(r["diff"]) >= 3 else ""
        print(f"  {r['icao']:8s} {r['dist_km']:5.1f} км  T={r['temp']:.1f}°C  Δ={diff_str}{elev_str}{warn}{name_str}  [{r['time']}]")

    return {
        "icao":       icao,
        "name":       cfg["name"],
        "airport_t":  airport_t,
        "nearby":     results,
    }

def build_tg_report(all_results):
    """Формируем Telegram-отчёт."""
    lines = [
        f"📡 <b>БЛИЖНИЕ МЕТЕОСТАНЦИИ vs АЭРОПОРТЫ</b>",
        f"📅 {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]

    for res in all_results:
        icao = res["icao"]
        at   = res["airport_t"]
        at_str = f"{at:.1f}°C" if at is not None else "нет данных"

        lines += [
            f"\n<b>{res['name']} ({icao})</b>",
            f"🏢 Аэропорт: <b>{at_str}</b>",
        ]

        nearby = res["nearby"]
        if not nearby:
            lines.append("  ⚠️ Ближних станций не найдено")
            continue

        for r in nearby[:8]:  # топ-8 ближайших
            diff_str = f"{r['diff']:+.1f}°C" if r["diff"] is not None else "?"
            warn     = " 🚨" if r["diff"] is not None and abs(r["diff"]) >= 3 else ""
            elev_str = f" [{r['elev']}м]" if r["elev"] else ""
            name_str = f" {r['name']}" if r["name"] else ""
            icao_str = r['icao'] if r['icao'] else "???"
            lines.append(
                f"  <code>{icao_str:8s}</code>{name_str} {r['dist_km']:.0f}км"
                f" T=<b>{r['temp']:.1f}°C</b> Δ={diff_str}{elev_str}{warn}"
            )

        # Статистика разброса
        diffs = [r["diff"] for r in nearby if r["diff"] is not None]
        if diffs:
            avg_diff = sum(diffs) / len(diffs)
            max_diff = max(diffs, key=abs)
            lines += [
                f"  📊 Среднее отклонение: <b>{avg_diff:+.1f}°C</b>",
                f"  📊 Макс. отклонение: <b>{max_diff:+.1f}°C</b>",
            ]
            big = [r for r in nearby if r["diff"] is not None and abs(r["diff"]) >= 3]
            if big:
                names = ", ".join(r["icao"] for r in big)
                lines.append(f"  ⚠️ Значительная разница (≥3°C): {names}")

        lines.append("──────────────────────────────")

    lines += [
        "\n<b>Что это значит?</b>",
        "Разница температур между аэропортом и ближними станциями",
        "показывает, насколько репрезентативны данные аэропорта.",
        "Большое отклонение (≥3°C) говорит о локальных факторах:",
        "рельеф, застройка, близость воды, высота над уровнем моря.",
    ]

    return "\n".join(lines)

def main():
    print("""
╔═══════════════════════════════════════════════════════╗
║  NEARBY STATIONS FINDER                               ║
╚═══════════════════════════════════════════════════════╝
""")

    send_tg("📡 <b>Ищу ближние метеостанции...</b>\nСравниваю с данными аэропортов.")

    all_results = []
    for icao in AIRPORTS:
        res = analyze_nearby(icao)
        all_results.append(res)

    report = build_tg_report(all_results)
    send_tg(report)
    print("\n  ✅ Отчёт отправлен в Telegram!")

    # Сохраняем результаты
    with open(data_file("nearby_stations_result.json"), "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print("  💾 Сохранено: nearby_stations_result.json")

if __name__ == "__main__":
    main()
