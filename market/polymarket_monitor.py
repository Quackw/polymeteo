#!/usr/bin/env python3
"""
ARCH_TAG: parked
ARCH_ROLE: fallback Polymarket monitor utility; not the primary market path in the canonical live contour.

Polymarket Weather Markets Monitor
Сканирует погодные рынки на Polymarket, сравнивает с нашими прогнозами
"""

import requests
import json
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple

from forecast.project_weather import estimate_market_probability

# API endpoints
GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"

# Ключевые слова для поиска погодных рынков
WEATHER_KEYWORDS = [
    "temperature", "temp", "high", "low", "celsius", "°c", "degrees",
    "weather", "precipitation", "rain", "snow", "wind", "frost"
]

# Города которые нас интересуют (из нашего основного бота)
TARGET_CITIES = {
    "moscow": {"name": "Moscow 🇷🇺", "icao": "UUWW", "keywords": ["moscow", "moscow", "msk"]},
    "tel_aviv": {"name": "Tel Aviv 🇮🇱", "icao": "LLBG", "keywords": ["tel aviv", "tlv", "israel"]},
    "istanbul": {"name": "Istanbul 🇹🇷", "icao": "LTFM", "keywords": ["istanbul", "turkey"]},
    "london": {"name": "London 🇬🇧", "icao": "EGLC", "keywords": ["london", "uk", "britain"]},
    "shanghai": {"name": "Shanghai 🇨🇳", "icao": "ZSPD", "keywords": ["shanghai", "china"]},
    "wellington": {"name": "Wellington 🇳🇿", "icao": "NZWN", "keywords": ["wellington", "new zealand", "nz"]},
}

# Известные погодные рынки (добавлять по мере обнаружения)
# Format: {"market_id": {"slug": "...", "city": "moscow", "threshold": 15, "operator": "exceed"}}
KNOWN_WEATHER_MARKETS = {}  # Заполнять по мере обнаружения рынков


def fetch_polymarket_data(endpoint: str, params: Dict = None, verbose: bool = False) -> List[Dict]:
    """Тянет данные из Polymarket API"""
    try:
        url = f"{GAMMA_API}{endpoint}"
        resp = requests.get(url, params=params or {}, timeout=10)
        resp.raise_for_status()
        return resp.json() if isinstance(resp.json(), list) else [resp.json()]
    except Exception as e:
        if verbose:
            print(f"  ❌ Polymarket API error: {e}")
        return []


def get_market_price(market_id: str, verbose: bool = False) -> Optional[Dict]:
    """Получает текущую цену рынка (YES/NO цены)"""
    try:
        # CLOB API endpoint для цены рынка
        url = f"{CLOB_API}/markets/{market_id}"
        resp = requests.get(url, timeout=5)
        if resp.status_code in (404, 410):
            return None
        resp.raise_for_status()
        data = resp.json()

        if "best_bid" in data and "best_ask" in data:
            return {
                "best_bid": float(data["best_bid"]),
                "best_ask": float(data["best_ask"]),
                "last_price": float(data.get("last_price", 0)),
                "spread": float(data["best_ask"]) - float(data["best_bid"]),
            }
    except Exception as e:
        if verbose:
            print(f"    [Price error for {market_id}]: {e}")
    return None


def find_weather_markets(verbose: bool = False) -> List[Dict]:
    """Находит все активные погодные рынки на Polymarket"""
    if verbose:
        print("🔍 Сканирую Polymarket на погодные рынки...")

    markets = fetch_polymarket_data("/markets", {"limit": 100, "active": True}, verbose=verbose)
    weather_markets = []

    for m in markets:
        question = m.get("question", "").lower()

        # Проверяем, содержит ли вопрос ключевые слова
        has_weather_keyword = any(kw in question for kw in WEATHER_KEYWORDS)

        if has_weather_keyword:
            # Проверяем, относится ли к нашим городам
            city = None
            for city_key, city_info in TARGET_CITIES.items():
                if any(kw in question for kw in city_info["keywords"]):
                    city = city_key
                    break

            if city:
                market_data = {
                    "id": m.get("id"),
                    "slug": m.get("slug"),
                    "question": m.get("question"),
                    "city": city,
                    "end_date": m.get("endDate"),
                    "liquidity": m.get("liquidityNum", 0),
                    "volume_24h": m.get("volume24hr", 0),
                }
                weather_markets.append(market_data)

    if verbose:
        print(f"  ✅ Найдено {len(weather_markets)} погодных рынков")
    return weather_markets


def parse_market_threshold(question: str) -> Optional[Tuple[str, float]]:
    """
    Парсит вопрос и пытается найти threshold температуры
    Например: "Will Moscow high exceed 15°C?" → ("exceed", 15)

    Returns: (operator, temperature) или None
    """
    import re

    question_lower = question.lower()

    # Паттерны типа "exceed 15", "above 20", "below 10", "higher than 25"
    patterns = [
        (r"exceed\s+(\d+(?:\.\d+)?)\s*°?c?", "exceed"),
        (r"above\s+(\d+(?:\.\d+)?)\s*°?c?", "above"),
        (r"below\s+(\d+(?:\.\d+)?)\s*°?c?", "below"),
        (r"under\s+(\d+(?:\.\d+)?)\s*°?c?", "below"),
        (r"higher than\s+(\d+(?:\.\d+)?)\s*°?c?", "exceed"),
        (r"greater than\s+(\d+(?:\.\d+)?)\s*°?c?", "exceed"),
        (r"between\s+(\d+(?:\.\d+)?)\s*(?:and|–|-)\s*(\d+(?:\.\d+)?)", "range"),
    ]

    for pattern, op in patterns:
        match = re.search(pattern, question_lower)
        if match:
            if op == "range":
                return ("range", (float(match.group(1)), float(match.group(2))))
            else:
                return (op, float(match.group(1)))

    return None


def calculate_edge(forecast_prob: float, market_price: float, threshold: float) -> Dict:
    """
    Вычисляет edge для торговли

    Args:
        forecast_prob: Наша вероятность (из моделей)
        market_price: Цена YES на рынке
        threshold: Температурный threshold

    Returns:
        Информацию о edge (если есть)
    """

    # Рыночная вероятность = цена YES токена
    market_prob = market_price

    # Если наша вероятность выше рыночной на 5%+ → есть edge
    our_edge = forecast_prob - market_prob

    return {
        "our_probability": forecast_prob,
        "market_probability": market_prob,
        "edge": our_edge,
        "has_edge": abs(our_edge) > 0.05,  # 5% threshold
        "expected_value": our_edge * (1.0 - market_price) if our_edge > 0 else our_edge * market_price,
    }


def monitor_weather_markets(weather_forecasts: Dict, verbose: bool = False) -> List[Dict]:
    """
    Мониторит погодные рынки и сравнивает с нашими прогнозами

    Args:
        weather_forecasts: Dict с прогнозами из основного бота
        Format: {
            "UUWW": {"tmax": 7.0, "date": "2026-04-07", ...},
            ...
        }

    Returns:
        Список opportunities с edge > 5%
    """

    opportunities = []
    markets = find_weather_markets(verbose=verbose)

    if not markets:
        if verbose:
            print("  ⚠️ Нет активных погодных рынков для нашего города")
        return opportunities

    for market in markets[:10]:  # Проверяем первые 10
        question = market["question"]
        city = market["city"]
        market_id = market["id"]

        # Получаем цену рынка
        price_data = get_market_price(market_id, verbose=verbose)
        if not price_data:
            continue

        # Парсим threshold из вопроса
        threshold_info = parse_market_threshold(question)
        if not threshold_info:
            continue

        operator, threshold = threshold_info

        # Получаем наш прогноз для этого города
        city_icao = TARGET_CITIES[city]["icao"]
        forecast = weather_forecasts.get(city_icao)

        if not forecast:
            continue

        # Вычисляем нашу вероятность на основе прогноза
        # Для примера используем tmax (максимум температуры)
        forecasted_temp = forecast.get("tmax")
        if forecasted_temp is None:
            continue

        uncertainty_c = forecast.get("uncertainty", 1.2)
        our_prob = estimate_market_probability(
            forecasted_temp,
            operator,
            threshold,
            uncertainty_c=uncertainty_c,
        )

        # Анализируем edge
        market_price = price_data["best_ask"]  # Цена которую нужно платить за YES
        edge = calculate_edge(our_prob, market_price, threshold)

        if edge["has_edge"] and price_data["spread"] <= 0.15:
            opportunity = {
                "city": city,
                "icao": city_icao,
                "question": question,
                "market_id": market_id,
                "slug": market["slug"],
                "threshold": threshold,
                "operator": operator,
                "forecasted_temp": forecasted_temp,
                "our_probability": edge["our_probability"],
                "market_probability": edge["market_probability"],
                "edge": edge["edge"],
                "expected_value": edge["expected_value"],
                "market_price": market_price,
                "bid_ask_spread": price_data["spread"],
                "liquidity": market["liquidity"],
                "uncertainty_c": uncertainty_c,
            }
            opportunities.append(opportunity)

    return opportunities


def format_opportunity_for_telegram(opp: Dict) -> str:
    """Форматирует opportunity для Telegram сообщения"""

    city_name = TARGET_CITIES[opp["city"]]["name"]
    edge_percent = opp["edge"] * 100
    ev = opp["expected_value"]

    if opp["operator"] == "exceed":
        condition = f"превысит {opp['threshold']}°C"
    elif opp["operator"] == "range":
        low, high = opp["threshold"]
        condition = f"будет в диапазоне {low}–{high}°C"
    else:
        condition = f"будет ниже {opp['threshold']}°C"

    msg = (
        f"🎯 <b>OPPORTUNITY: {city_name}</b>\n"
        f"❓ <b>{condition}</b>\n"
        f"\n"
        f"📊 <b>АНАЛИЗ:</b>\n"
        f"  Прогноз: {opp['forecasted_temp']:.1f}°C\n"
        f"  Неопределённость: ±{opp.get('uncertainty_c', 1.2):.1f}°C\n"
        f"  Твоя вероятность: {opp['our_probability']:.0%}\n"
        f"  Рыночная цена: {opp['market_probability']:.0%}\n"
        f"  <b>EDGE: {edge_percent:+.1f}%</b> {'✅' if edge_percent > 5 else '⚠️'}\n"
        f"\n"
        f"💰 <b>МАТЕМАТИКА:</b>\n"
        f"  Expected Value: ${ev:.2f} на $1 ставку\n"
        f"  Спред: {opp['bid_ask_spread']:.3f}\n"
        f"  Ликвидность: ${opp['liquidity']:.0f}\n"
        f"\n"
        f"🔗 <a href=\"https://polymarket.com/{opp['slug']}\">Открыть на Polymarket</a>"
    )

    return msg


if __name__ == "__main__":
    # Тестирование
    print("Testing Polymarket Monitor...")

    # Пример погодного прогноза (должен приходить из основного бота)
    test_forecast = {
        "UUWW": {"tmax": 10.5, "tmin": 3.0, "date": "2026-04-07"},
        "LLBG": {"tmax": 21.0, "tmin": 16.0, "date": "2026-04-07"},
        "NZWN": {"tmax": 20.5, "tmin": 14.0, "date": "2026-04-07"},
    }

    opportunities = monitor_weather_markets(test_forecast)

    print(f"\n✅ Найдено opportunities: {len(opportunities)}")
    for opp in opportunities:
        print(f"  - {opp['city']}: {opp['question'][:60]}...")
        print(f"    Edge: {opp['edge']*100:+.1f}%\n")
