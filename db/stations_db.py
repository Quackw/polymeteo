#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║  POLYMARKET WEATHER STATIONS DATABASE                   ║
║  Полная база городов → ICAO → источник расчёта         ║
╚══════════════════════════════════════════════════════════╝
"""

from project_paths import data_file

# ═════════════════════════════════════════════════════════
# ГЛАВНАЯ БАЗА ДАННЫХ
# Формат: "Город (Polymarket)" → {icao, lat, lon, tz, resolution_source, notes}
# ═════════════════════════════════════════════════════════

STATIONS_DB = {
    # ─── ИЗРАИЛЬ ──────────────────────────────────────
    "Tel Aviv": {
        "icao":              "LLBG",
        "name_full":         "Ben Gurion International Airport",
        "lat":               32.0055,
        "lon":               34.8854,
        "timezone":          "Asia/Jerusalem",
        "utc_offset":        "+3",
        "resolution_source": "NOAA / weather.gov",
        "resolution_url":    "https://weather.gov/wrh/timeseries?site=LLBG",
        "peak_hour_utc":     "09-12",  # пик прогрева
        "notes":             "Средиземноморский климат. Апрель: 20-27°C. Дует западный бриз.",
        "polymarket_slug":   "highest-temperature-in-tel-aviv",
    },

    # ─── ИТАЛИЯ ───────────────────────────────────────
    "Milan": {
        "icao":              "LIMC",
        "name_full":         "Milan Malpensa Airport",
        "lat":               45.6306,
        "lon":               8.7281,
        "timezone":          "Europe/Rome",
        "utc_offset":        "+2",
        "resolution_source": "Weather Underground daily history / LIMC",
        "resolution_url":    "https://www.wunderground.com/history/daily/it/milan/LIMC",
        "peak_hour_utc":     "11-14",
        "notes":             "Shadow-only: recent Polymarket Milan pages point to Malpensa/LIMC, but older hints mention Linate/LIML; keep source-conflict review before trading. Po Valley fog/cloud burnoff, Alpine foehn, and thunderstorms matter.",
        "polymarket_slug":   "highest-temperature-in-milan",
    },
    "Rome": {
        "icao":              "LIRF",
        "name_full":         "Rome Fiumicino Airport",
        "lat":               41.7999,
        "lon":               12.2462,
        "timezone":          "Europe/Rome",
        "utc_offset":        "+2",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "11-14",
        "notes":             "Средиземноморский. Апрель: 16-22°C.",
        "polymarket_slug":   "highest-temperature-in-rome",
    },

    # ─── ТУРЦИЯ ───────────────────────────────────────
    "Ankara": {
        "icao":              "LTAC",
        "name_full":         "Ankara Esenboga Airport",
        "lat":               40.1281,
        "lon":               32.9951,
        "timezone":          "Europe/Istanbul",
        "utc_offset":        "+3",
        "resolution_source": "NOAA / weather.gov",
        "resolution_url":    "https://weather.gov/wrh/timeseries?site=LTAC",
        "peak_hour_utc":     "10-13",
        "notes":             "Континентальный. Апрель: 12-20°C. Осадки частые.",
        "polymarket_slug":   "highest-temperature-in-ankara",
    },
    "Istanbul": {
        "icao":              "LTFM",
        "name_full":         "Istanbul Airport",
        "lat":               41.2753,
        "lon":               28.7519,
        "timezone":          "Europe/Istanbul",
        "utc_offset":        "+3",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "10-13",
        "notes":             "Умеренный приморский. Апрель: 12-18°C.",
        "polymarket_slug":   "highest-temperature-in-istanbul",
    },

    # ─── UK / ЗАПАДНАЯ ЕВРОПА ─────────────────────────
    "London": {
        "icao":              "EGLC",
        "name_full":         "London City Airport",
        "lat":               51.5048,
        "lon":               0.0495,
        "timezone":          "Europe/London",
        "utc_offset":        "+1",
        "resolution_source": "Weather Underground daily history / EGLC",
        "resolution_url":    "https://www.wunderground.com/history/daily/gb/london/EGLC",
        "peak_hour_utc":     "13-15",
        "notes":             "Морской умеренный. Апрель: 8-14°C. Облачность частая.",
        "polymarket_slug":   "highest-temperature-in-london",
    },
    "Paris": {
        "icao":              "LFPB",
        "name_full":         "Paris-Le Bourget Airport",
        "lat":               48.9694,
        "lon":               2.4414,
        "timezone":          "Europe/Paris",
        "utc_offset":        "+2",
        "resolution_source": "Weather Underground daily history / LFPB",
        "resolution_url":    "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB",
        "peak_hour_utc":     "12-14",
        "notes":             "Paris markets are read from LFPB / Le Bourget; LFPG/CDG is support-only legacy context.",
        "polymarket_slug":   "highest-temperature-in-paris",
    },
    "Madrid": {
        "icao":              "LEMD",
        "name_full":         "Madrid Barajas Airport",
        "lat":               40.4936,
        "lon":               -3.5668,
        "timezone":          "Europe/Madrid",
        "utc_offset":        "+2",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "12-15",
        "notes":             "Континентальный сухой. Апрель: 14-21°C. Потенциал сильного прогрева.",
        "polymarket_slug":   "highest-temperature-in-madrid",
    },
    "Berlin": {
        "icao":              "EDDB",
        "name_full":         "Berlin Brandenburg Airport",
        "lat":               52.3667,
        "lon":               13.5033,
        "timezone":          "Europe/Berlin",
        "utc_offset":        "+2",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "12-15",
        "notes":             "Континентальный. Апрель: 7-14°C.",
        "polymarket_slug":   "highest-temperature-in-berlin",
    },
    "Amsterdam": {
        "icao":              "EHAM",
        "name_full":         "Amsterdam Schiphol Airport",
        "lat":               52.3086,
        "lon":               4.7639,
        "timezone":          "Europe/Amsterdam",
        "utc_offset":        "+2",
        "resolution_source": "Weather Underground daily history / EHAM",
        "resolution_url":    "https://www.wunderground.com/history/daily/nl/schiphol/EHAM",
        "peak_hour_utc":     "12-14",
        "notes":             "Морской. Апрель: 9-14°C. Ветер с моря ограничивает прогрев.",
        "polymarket_slug":   "highest-temperature-in-amsterdam",
    },
    "Athens": {
        "icao":              "LGAV",
        "name_full":         "Athens International Airport",
        "lat":               37.9365,
        "lon":               23.9445,
        "timezone":          "Europe/Athens",
        "utc_offset":        "+3",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "10-13",
        "notes":             "Средиземноморский. Апрель: 16-22°C.",
        "polymarket_slug":   "highest-temperature-in-athens",
    },
    "Vienna": {
        "icao":              "LOWW",
        "name_full":         "Vienna International Airport",
        "lat":               48.1103,
        "lon":               16.5697,
        "timezone":          "Europe/Vienna",
        "utc_offset":        "+2",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "12-14",
        "notes":             "Континентальный. Апрель: 8-16°C.",
        "polymarket_slug":   "highest-temperature-in-vienna",
    },
    "Warsaw": {
        "icao":              "EPWA",
        "name_full":         "Warsaw Chopin Airport",
        "lat":               52.1672,
        "lon":               20.9679,
        "timezone":          "Europe/Warsaw",
        "utc_offset":        "+2",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "12-14",
        "notes":             "Континентальный. Апрель: 5-13°C.",
        "polymarket_slug":   "highest-temperature-in-warsaw",
    },

    # ─── БЛИЖНИЙ ВОСТОК ───────────────────────────────
    "Dubai": {
        "icao":              "OMDB",
        "name_full":         "Dubai International Airport",
        "lat":               25.2532,
        "lon":               55.3657,
        "timezone":          "Asia/Dubai",
        "utc_offset":        "+4",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "09-12",
        "notes":             "Аридный. Апрель: 28-37°C. RMK T-код редко доступен.",
        "polymarket_slug":   "highest-temperature-in-dubai",
    },
    "Cairo": {
        "icao":              "HECA",
        "name_full":         "Cairo International Airport",
        "lat":               30.1219,
        "lon":               31.4056,
        "timezone":          "Africa/Cairo",
        "utc_offset":        "+2",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "10-13",
        "notes":             "Аридный. Апрель: 24-32°C. Хамсин — риск аномального прогрева.",
        "polymarket_slug":   "highest-temperature-in-cairo",
    },

    # ─── США ──────────────────────────────────────────
    "New York": {
        "icao":              "KLGA",
        "name_full":         "LaGuardia Airport",
        "lat":               40.7769,
        "lon":               -73.8740,
        "timezone":          "America/New_York",
        "utc_offset":        "-4",
        "resolution_source": "Weather Underground daily history / KLGA",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
        "peak_hour_utc":     "18-20",  # 14-16 EST
        "notes":             "Polymarket NYC resolves on LaGuardia/KLGA whole-degree Fahrenheit WU history.",
        "polymarket_slug":   "nyc-daily-weather",
    },
    "Los Angeles": {
        "icao":              "KLAX",
        "name_full":         "Los Angeles International Airport",
        "lat":               33.9425,
        "lon":               -118.4081,
        "timezone":          "America/Los_Angeles",
        "utc_offset":        "-7",
        "resolution_source": "Weather Underground daily history / KLAX",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/ca/los-angeles/KLAX",
        "peak_hour_utc":     "21-23",
        "notes":             "Polymarket Los Angeles resolves on LAX/KLAX whole-degree Fahrenheit WU history. Marine layer and clearing timing dominate.",
        "polymarket_slug":   "los-angeles-daily-weather",
    },
    "Seattle": {
        "icao":              "KSEA",
        "name_full":         "Seattle-Tacoma International Airport",
        "lat":               47.4502,
        "lon":               -122.3088,
        "timezone":          "America/Los_Angeles",
        "utc_offset":        "-7",
        "resolution_source": "Weather Underground daily history / KSEA",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/wa/seatac/KSEA",
        "peak_hour_utc":     "21-23",
        "notes":             "Polymarket Seattle resolves on Sea-Tac/KSEA whole-degree Fahrenheit WU history. Marine push, low clouds, rain timing, and Puget Sound convergence matter.",
        "polymarket_slug":   "seattle-daily-weather",
    },
    "Austin": {
        "icao":              "KAUS",
        "name_full":         "Austin-Bergstrom International Airport",
        "lat":               30.1945,
        "lon":               -97.6699,
        "timezone":          "America/Chicago",
        "utc_offset":        "-5",
        "resolution_source": "Weather Underground daily history / KAUS",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/tx/austin/KAUS",
        "peak_hour_utc":     "20-22",
        "notes":             "Polymarket Austin resolves on Austin-Bergstrom/KAUS whole-degree Fahrenheit WU history. Dryline, cloud debris, Gulf return flow, and outflow boundaries matter.",
        "polymarket_slug":   "austin-daily-weather",
    },
    "Dallas": {
        "icao":              "KDAL",
        "name_full":         "Dallas Love Field",
        "lat":               32.8471,
        "lon":               -96.8518,
        "timezone":          "America/Chicago",
        "utc_offset":        "-5",
        "resolution_source": "Weather Underground daily history / KDAL",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/tx/dallas/KDAL",
        "peak_hour_utc":     "20-22",
        "notes":             "Polymarket Dallas resolves on Dallas Love Field/KDAL whole-degree Fahrenheit WU history. Dryline position, convective outflow, and cloud debris are the main source risks.",
        "polymarket_slug":   "dallas-daily-weather",
    },
    "Houston": {
        "icao":              "KHOU",
        "name_full":         "William P. Hobby Airport",
        "lat":               29.6454,
        "lon":               -95.2789,
        "timezone":          "America/Chicago",
        "utc_offset":        "-5",
        "resolution_source": "Weather Underground daily history / KHOU",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/tx/houston/KHOU",
        "peak_hour_utc":     "20-22",
        "notes":             "Polymarket Houston should track Hobby/KHOU whole-degree Fahrenheit WU history. Gulf humidity, marine cloud, sea breeze, and convective outflow can cap or delay the range bucket.",
        "polymarket_slug":   "highest-temperature-in-houston",
    },
    "Miami": {
        "icao":              "KMIA",
        "name_full":         "Miami International Airport",
        "lat":               25.7959,
        "lon":               -80.2870,
        "timezone":          "America/New_York",
        "utc_offset":        "-4",
        "resolution_source": "Weather Underground daily history / KMIA",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/fl/miami/KMIA",
        "peak_hour_utc":     "18-20",
        "notes":             "Polymarket Miami should track Miami International/KMIA whole-degree Fahrenheit WU history. Tropical humidity, sea breeze, storms, and cloud timing drive range-bucket risk.",
        "polymarket_slug":   "highest-temperature-in-miami",
    },
    "Chicago": {
        "icao":              "KORD",
        "name_full":         "O'Hare International Airport",
        "lat":               41.9742,
        "lon":               -87.9073,
        "timezone":          "America/Chicago",
        "utc_offset":        "-5",
        "resolution_source": "Weather Underground daily history / KORD",
        "resolution_url":    "https://www.wunderground.com/history/daily/us/il/chicago/KORD",
        "peak_hour_utc":     "19-21",
        "notes":             "Polymarket Chicago should track O'Hare/KORD whole-degree Fahrenheit WU history. Lake Michigan wind shifts, cloud cover, and frontal timing are key blockers.",
        "polymarket_slug":   "highest-temperature-in-chicago",
    },
    "Phoenix": {
        "icao":              "KPHX",
        "name_full":         "Phoenix Sky Harbor International Airport",
        "lat":               33.4373,
        "lon":               -112.0078,
        "timezone":          "America/Phoenix",
        "utc_offset":        "-7",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "21-23",
        "notes":             "Пустынный. Апрель: 25-35°C. Экстремальный прогрев.",
        "polymarket_slug":   "highest-temperature-in-phoenix",
    },

    # ─── АЗИЯ ─────────────────────────────────────────
    "Tokyo": {
        "icao":              "RJTT",
        "name_full":         "Tokyo Haneda Airport",
        "lat":               35.5533,
        "lon":               139.7811,
        "timezone":          "Asia/Tokyo",
        "utc_offset":        "+9",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "04-06",
        "notes":             "Умеренный. Апрель: 12-19°C. Сакура-период.",
        "polymarket_slug":   "highest-temperature-in-tokyo",
    },
    "Singapore": {
        "icao":              "WSSS",
        "name_full":         "Singapore Changi Airport",
        "lat":               1.3644,
        "lon":               103.9915,
        "timezone":          "Asia/Singapore",
        "utc_offset":        "+8",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "06-08",
        "notes":             "Экваториальный. Апрель: 27-33°C. Дожди и высокая влажность.",
        "polymarket_slug":   "highest-temperature-in-singapore",
    },
    "Busan": {
        "icao":              "RKPK",
        "name_full":         "Gimhae International Airport",
        "lat":               35.1795,
        "lon":               128.9382,
        "timezone":          "Asia/Seoul",
        "utc_offset":        "+9",
        "resolution_source": "Weather Underground daily history / RKPK",
        "resolution_url":    "https://www.wunderground.com/history/daily/kr/busan/RKPK",
        "peak_hour_utc":     "04-06",
        "notes":             "Прибрежный режим. Апрель/май: примерно 15-25°C, сильная роль морского бриза, облачности и влажности.",
        "polymarket_slug":   "highest-temperature-in-busan",
    },
    "Shenzhen": {
        "icao":              "ZGSZ",
        "name_full":         "Shenzhen Bao'an International Airport",
        "lat":               22.6393,
        "lon":               113.8107,
        "timezone":          "Asia/Shanghai",
        "utc_offset":        "+8",
        "resolution_source": "Weather Underground daily history / ZGSZ",
        "resolution_url":    "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
        "peak_hour_utc":     "05-08",
        "notes":             "Shadow-only: Polymarket Shenzhen resolves on WU Shenzhen Bao'an/ZGSZ whole-degree Celsius history. Pearl River Delta sea-breeze, clouds, rain bands, and Hong Kong divergence matter.",
        "polymarket_slug":   "shenzhen-daily-weather",
    },
    "Wellington": {
        "icao":              "NZWN",
        "name_full":         "Wellington International Airport",
        "lat":               -41.3272,
        "lon":               174.8053,
        "timezone":          "Pacific/Auckland",
        "utc_offset":        "+12",
        "resolution_source": "Weather Underground daily history / NZWN",
        "resolution_url":    "https://www.wunderground.com/history/daily/nz/wellington/NZWN",
        "peak_hour_utc":     "01-03",
        "notes":             "Морской ветровой режим. Апрель/май: примерно 11-20°C, сильная роль Cook Strait и облачности.",
        "polymarket_slug":   "highest-temperature-in-wellington",
    },
    "Hong Kong": {
        "icao":              "HKO",
        "name_full":         "Hong Kong Observatory",
        "support_icao":      "VHHH",
        "lat":               22.3022,
        "lon":               114.1742,
        "timezone":          "Asia/Hong_Kong",
        "utc_offset":        "+8",
        "resolution_source": "Hong Kong Observatory Daily Extract / Absolute Daily Max",
        "resolution_url":    "https://www.weather.gov.hk/en/cis/climat.htm",
        "peak_hour_utc":     "05-08",
        "notes":             "Polymarket resolves on HKO Daily Extract, not airport VHHH/HKA. Airport data is support context only.",
        "polymarket_slug":   "highest-temperature-in-hong-kong",
    },
    "Sydney": {
        "icao":              "YSSY",
        "name_full":         "Sydney Airport",
        "lat":               -33.9399,
        "lon":               151.1753,
        "timezone":          "Australia/Sydney",
        "utc_offset":        "+10",
        "resolution_source": "NOAA / weather.gov",
        "peak_hour_utc":     "02-04",
        "notes":             "Умеренный южн.полушарие. Апрель = осень: 16-23°C.",
        "polymarket_slug":   "highest-temperature-in-sydney",
    },
}

# ═════════════════════════════════════════════════════════
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ═════════════════════════════════════════════════════════

def get_station(city):
    """Поиск по городу (регистронезависимый)."""
    for key, val in STATIONS_DB.items():
        if city.lower() in key.lower():
            return key, val
    return None, None

def get_by_icao(icao):
    """Поиск по ICAO коду."""
    for city, data in STATIONS_DB.items():
        if data["icao"].upper() == icao.upper():
            return city, data
    return None, None

def print_all():
    """Выводим всю базу."""
    print(f"{'Город':<20} {'ICAO':<6} {'TZ UTC':<6} {'Апрель °C':<12} {'Источник'}")
    print("─" * 80)
    for city, d in sorted(STATIONS_DB.items()):
        notes_short = d.get("notes", "").split(".")[0][:25]
        print(f"{city:<20} {d['icao']:<6} {d['utc_offset']:<6} {notes_short:<25} {d['resolution_source']}")

def search(query):
    """Поиск по любому полю."""
    results = {}
    q = query.lower()
    for city, data in STATIONS_DB.items():
        if (q in city.lower() or
            q in data["icao"].lower() or
            q in data.get("notes", "").lower() or
            q in data.get("timezone", "").lower()):
            results[city] = data
    return results

def to_json():
    """Экспорт в JSON."""
    return json.dumps(STATIONS_DB, ensure_ascii=False, indent=2)

# ═════════════════════════════════════════════════════════
# MAIN
# ═════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    import json

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        print(f"\n🔍 Поиск: '{query}'\n")
        results = search(query)
        if results:
            for city, d in results.items():
                print(f"📍 {city}")
                for k, v in d.items():
                    print(f"   {k}: {v}")
                print()
        else:
            print("Не найдено")
    else:
        print(f"\n📋 POLYMARKET WEATHER STATIONS DB — {len(STATIONS_DB)} станций\n")
        print_all()
        print(f"\nИспользование: python3 db/stations_db.py [поисковый запрос]")
        print("Примеры:")
        print("  python3 db/stations_db.py LLBG")
        print("  python3 db/stations_db.py Tel Aviv")
        print("  python3 db/stations_db.py Mediterranean")

    # Сохраняем JSON
    with open(data_file("stations_db.json"), "w", encoding="utf-8") as f:
        f.write(to_json())
    print("\n💾 Сохранено: stations_db.json")
