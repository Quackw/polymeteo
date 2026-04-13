#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════╗
║   POLYMETEO UNIFIED v4.0 — Единый монитор 13 контрактов    ║
║   Moscow (UUWW) · Tel Aviv (LLBG) · Istanbul (LTFM)         ║
║   London (EGLC) · Shanghai (ZSPD) · Tokyo (RJTT)            ║
║   Munich (EDDM) · Paris (LFPG) · Warsaw (EPWA)              ║
║   Amsterdam (EHAM) · Madrid (LEMD) · Ankara (LTAC)          ║
║   Helsinki (EFHK)                                           ║
╚══════════════════════════════════════════════════════════════╝

Улучшения v4.0:
  ✅ Aviation Weather JSON API — decimal температура (не целые числа)
  ✅ Multi-model прогноз: GFS + ECMWF + ICON (усреднение + разброс)
  ✅ Фильтрация model_max только по дневным часам (07-17 местное)
  ✅ Котировки Polymarket в реальном времени (обновление каждые 15 мин)
  ✅ Возраст METAR — показываем сколько минут назад обновилось
  ✅ Расширенный анализ TAF: грозы, видимость, ветер, аномалии

Команды Telegram:
  /all       — сводка по ВСЕМ 13 ГОРОДАМ
  /msk       — Moscow (UUWW) статус + прогноз
  /tlv       — Tel Aviv (LLBG) статус + прогноз
  /ist       — Istanbul (LTFM) статус + прогноз
  /lnd       — London (EGLC) статус + прогноз
  /sgh       — Shanghai (ZSPD) статус + прогноз
  /tky       — Tokyo (RJTT) статус + прогноз
  /muc       — Munich (EDDM) статус + прогноз
  /par       — Paris (LFPG) статус + прогноз
  /war       — Warsaw (EPWA) статус + прогноз
  /ams       — Amsterdam (EHAM) статус + прогноз
  /mad       — Madrid (LEMD) статус + прогноз
  /ank       — Ankara (LTAC) статус + прогноз
  /hel       — Helsinki (EFHK) статус + прогноз
  /details_tky — подробный разбор города (пример для Tokyo)
  /analysis  — полный разбор всех 13 ГОРОДОВ
  /odds      — котировки vs реальная T (все 13 ГОРОДОВ)
  /pm        — 🎯 Polymarket opportunities (top-3 by default, /pm full for more)
  /stats     — статистика точности прогноза
  /performance — качество решений BUY / WAIT / NO TRADE
  /help      — список команд

Автоматически:
  🚨 При приближении T к границе округления — любой город
  📈 При новом дневном MAX — любой город
  📊 Каждые 4 часа — сводка по всем 13 городам
"""

import urllib.request
import re
import time
import json
import threading
import math
import os
import html as html_module
from datetime import datetime, timezone, timedelta

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, WU_API_KEY
from project_paths import data_file, runtime_file
from project_runtime import fetch_text, log_event, send_telegram, telegram_request
from project_trade_feed import export_trade_feed
from project_weather import round_half_up, should_use_taf_tx
from project_forecast_engine import (
    assess_peak_lock,
    compute_cloud_adjustment,
    compute_clear_morning_upside,
    compute_intraday_growth_bias,
    compute_sea_breeze_adjustment,
    compute_recent_temp_trend,
    cap_temperature_growth,
    choose_predicted_max,
    compute_wind_adjustment,
    describe_precip_penalty,
)
from project_forecast_safety import audit_forecast_safety, format_safety_lines
from project_confidence import compute_forecast_confidence
from project_taf import parse_taf as project_parse_taf, parse_taf_precip_probability as project_parse_taf_precip_probability
from project_forecast_data import (
    get_daily_forecast as project_get_daily_forecast,
    get_forecast_at_local_hour as project_get_forecast_at_local_hour,
    get_forecast_hour as project_get_forecast_hour,
)
from project_satellite import get_satellite_radiation_hour, summarize_satellite_heating
from project_temperature_trajectory import build_temperature_trajectory
from project_anomalies import compute_temperature_anomaly
from project_airport_live import summarize_airport_live_status
from project_airport_truth import build_taf_timeline, summarize_airport_observation, summarize_taf_airport_plan
from project_early_warning import compute_early_warning
from project_nowcast import compute_nowcast_risk
from project_upstream_metar import analyze_upstream_metar
from project_post_analysis import (
    explain_boundary_day,
    explain_forecast_day,
    summarize_recent_boundary_days,
    summarize_recent_post_analysis,
)
from project_performance import summarize_network_performance, summarize_station_performance
from project_explanations import (
    build_compact_expert_signal,
    build_decision_context_lines,
    build_tomorrow_decision_context_lines,
    build_today_expert_lines,
    build_tomorrow_expert_lines,
    build_tomorrow_key_factors,
)
from project_station_consensus import compute_station_consensus
from project_regimes import compute_weather_regime
from project_trading import (
    compute_contract_edge,
    compute_late_day_boundary_risk,
    compute_market_edge_signal,
    compute_temperature_market_opportunities,
    format_market_opportunity_lines,
    compute_trade_decision,
)

# ─────────────────────────────────────────────────────────
# THREADING
# ─────────────────────────────────────────────────────────
_stats_log_lock = threading.Lock()
_backtest_snapshot_lock = threading.Lock()

# ─────────────────────────────────────────────────────────
# НАСТРОЙКИ
# ─────────────────────────────────────────────────────────

POLL_INTERVAL      = 60     # секунд между опросами
SUMMARY_INTERVAL   = 14400  # 4 часа — авто-сводка (6 раз в день)
MORNING_BRIEF_UTC  = 7      # 07:00 UTC = 10:00 мск
ODDS_REFRESH_MIN   = 15     # обновление котировок каждые N минут
BACKTEST_SNAPSHOT_INTERVAL_SEC = 15 * 60
USER_UTC_OFFSET    = 3      # твой часовой пояс (UTC+3 = Москва)

# ─────────────────────────────────────────────────────────
# КОНФИГУРАЦИЯ СТАНЦИЙ
# ─────────────────────────────────────────────────────────

STATIONS = {
    "UUWW": {
        "name":       "Moscow 🇷🇺",
        "cmd":        "msk",
        "source":     "NOAA / weather.gov",
        "source_url": "https://www.weather.gov/wrh/timeseries?site=UUWW",
        "resolution_note": None,
        "lat": 55.5953, "lon": 37.2617,
        "tz": "Europe/Moscow",
        "utc_offset": 3,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/UUWW.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/UUWW.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=UUWW&format=json",
        "alert_thresholds": [2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5],
        "polymarket_city": "moscow",
        "wind_south_range": (135, 225),
        "wind_west_range":  (255, 315),
        "wind_cold_range":  (315, 90),    # N/NW/NE - Arctic/Siberian (wraparound at 0°)
        "uhi_correction":   0.5,          # suburban airport, moderate UHI
    },
    "LLBG": {
        "name":       "Tel Aviv 🇮🇱",
        "cmd":        "tlv",
        "source":     "NOAA / weather.gov",
        "source_url": "https://www.weather.gov/wrh/timeseries?site=LLBG",
        "resolution_note": None,
        "lat": 32.0055, "lon": 34.8854,
        "tz": "Asia/Jerusalem",
        "utc_offset": 3,
        "peak_local": 13,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/LLBG.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/LLBG.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=LLBG&format=json",
        "alert_thresholds": [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5],
        "polymarket_city": "tel-aviv",
        "wind_south_range": (120, 220),
        "wind_west_range":  (250, 310),
        "wind_cold_range":  (280, 360),   # NW - cold Mediterranean winter air (wraparound at 360°)
        "uhi_correction":   0.3,          # coastal, moderate UHI
        "pws_id":      "IISTAN64",
        "pws_api_key": WU_API_KEY,
    },
    "LTFM": {
        "name":       "Istanbul 🇹🇷",
        "cmd":        "ist",
        "source":     "NOAA / weather.gov",
        "source_url": "https://www.weather.gov/wrh/timeseries?site=LTFM",
        "resolution_note": None,
        "lat": 41.2753, "lon": 28.7519,
        "tz": "Europe/Istanbul",
        "utc_offset": 3,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/LTFM.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/LTFM.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=LTFM&format=json",
        "alert_thresholds": [14.5, 15.5, 16.5, 17.5, 18.5],
        "polymarket_city": "istanbul",
        "wind_south_range": (180, 240),
        "wind_west_range":  (260, 320),
        "wind_cold_range":  (340, 60),    # NNW/N/NNE - Black Sea cold outflow (wraparound at 0°)
        "uhi_correction":   0.8,          # large dense city
    },
    "EGLC": {
        "name":       "London 🇬🇧",
        "cmd":        "lnd",
        "source":     "Weather Underground (EGLC)",
        "source_url": "https://www.wunderground.com/history/daily/gb/london/EGLC",
        "resolution_note": "✅ Источник резолюции: Weather Underground / EGLC",
        "wu_location": "EGLC:9:GB",
        "wu_api_key":  WU_API_KEY,
        "lat": 51.5048, "lon": 0.0495,
        "tz": "Europe/London",
        "utc_offset": 1,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/EGLC.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/EGLC.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=EGLC&format=json",
        "alert_thresholds": [7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5],
        "polymarket_city": "london",
        "pws_id":     "ILONDO288",   # частная станция, обновляется быстрее METAR
        "pws_api_key": WU_API_KEY,
        "wind_south_range": (135, 225),
        "wind_west_range":  (255, 315),
        "wind_cold_range":  (0, 90),      # N/NE - Scandinavia/Arctic
        "uhi_correction":   1.2,          # dense urban, Thames corridor, strong UHI
    },
    "ZSPD": {
        "name":       "Shanghai 🇨🇳",
        "cmd":        "sgh",
        "source":     "Weather Underground (ZSPD)",
        "source_url": "https://www.wunderground.com/history/daily/cn/shanghai/ZSPD",
        "resolution_note": "✅ Источник резолюции: Weather Underground / ZSPD",
        "wu_location": "ZSPD:9:CN",
        "wu_api_key":  WU_API_KEY,
        "lat": 31.14, "lon": 121.81,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 13,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZSPD.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZSPD.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=ZSPD&format=json",
        "alert_thresholds": [15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5],
        "polymarket_city": "shanghai",
        "wind_south_range": (135, 225),
        "wind_west_range":  (255, 315),
        "wind_cold_range":  (310, 50),    # NW/N/NE - cold Siberian air (wraparound at 0°)
        "uhi_correction":   1.0,          # megacity, significant UHI
    },
    "RJTT": {
        "name":       "Tokyo 🇯🇵",
        "cmd":        "tky",
        "source":     "Weather Underground (RJTT)",
        "source_url": "https://www.wunderground.com/history/daily/jp/tokyo/RJTT",
        "resolution_note": "✅ Источник резолюции: Weather Underground / RJTT",
        "wu_location": "RJTT:9:JP",
        "wu_api_key":  WU_API_KEY,
        "lat": 35.5494, "lon": 139.7798,
        "tz": "Asia/Tokyo",
        "utc_offset": 9,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/RJTT.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/RJTT.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=RJTT&format=json",
        "alert_thresholds": [13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5],
        "polymarket_city": "tokyo",
        "wind_south_range": (130, 220),  # южный ветер - теплый воздух
        "wind_west_range":  (240, 310),  # западный ветер - переменный
        "wind_cold_range":  (300, 60),   # NW/N/NE - cold Siberian/Manchurian air (wraparound at 0°)
        "uhi_correction":   1.5,         # one of world's largest urban heat islands
        "volatility_note": "ВЫСОКАЯ ВОЛАТИЛЬНОСТЬ: апрель в Токио - переходный сезон, муссоны начинают влиять",
    },
    "EDDM": {
        "name":       "Munich 🇩🇪",
        "cmd":        "muc",
        "source":     "Weather Underground (EDDM)",
        "source_url": "https://www.wunderground.com/history/daily/de/munich/EDDM",
        "resolution_note": "✅ Источник резолюции: Weather Underground / EDDM",
        "wu_location": "EDDM:9:DE",
        "wu_api_key":  WU_API_KEY,
        "lat": 48.3667, "lon": 11.7833,
        "tz": "Europe/Berlin",
        "utc_offset": 2,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/EDDM.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/EDDM.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=EDDM&format=json",
        "alert_thresholds": [5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5],
        "polymarket_city": "munich",
        "wind_south_range": (135, 225),  # южный ветер - теплый воздух
        "wind_west_range":  (255, 315),  # западный ветер
        "wind_cold_range":  (315, 90),   # N/NW/NE - холодный альпийский воздух (wraparound at 0°)
        "uhi_correction":   0.8,         # средний город, но альпийский климат
    },
    "LFPG": {
        "name":       "Paris 🇫🇷",
        "cmd":        "par",
        "source":     "Weather Underground (LFPG)",
        "source_url": "https://www.wunderground.com/history/daily/fr/paris/LFPG",
        "resolution_note": "✅ Источник резолюции: Weather Underground / LFPG",
        "wu_location": "LFPG:9:FR",
        "wu_api_key":  WU_API_KEY,
        "lat": 48.87, "lon": 2.55,
        "tz": "Europe/Paris",
        "utc_offset": 2,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/LFPG.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/LFPG.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=LFPG&format=json",
        "alert_thresholds": [2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5],
        "polymarket_city": "paris",
        "wind_south_range": (135, 225),  # южный ветер - теплый воздух
        "wind_west_range":  (255, 315),  # западный ветер - осадки и облачность
        "wind_cold_range":  (315, 90),   # N/NW/NE - холодный арктический воздух (wraparound at 0°)
        "uhi_correction":   1.0,         # большой город, заметный UHI
    },
    "EPWA": {
        "name":       "Warsaw 🇵🇱",
        "cmd":        "war",
        "source":     "Weather Underground (EPWA)",
        "source_url": "https://www.wunderground.com/history/daily/pl/warsaw/EPWA",
        "resolution_note": "✅ Источник резолюции: Weather Underground / EPWA",
        "wu_location": "EPWA:9:PL",
        "wu_api_key":  WU_API_KEY,
        "lat": 52.17, "lon": 21.01,
        "tz": "Europe/Warsaw",
        "utc_offset": 2,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/EPWA.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/EPWA.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=EPWA&format=json",
        "alert_thresholds": [1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5],
        "polymarket_city": "warsaw",
        "wind_south_range": (135, 225),  # южный ветер - теплый воздух
        "wind_west_range":  (255, 315),  # западный ветер - осадки
        "wind_cold_range":  (315, 90),   # N/NW/NE - холодный воздух (wraparound at 0°)
        "uhi_correction":   0.5,         # средний европейский город
    },
    "EHAM": {
        "name":       "Amsterdam 🇳🇱",
        "cmd":        "ams",
        "source":     "Weather Underground (EHAM)",
        "source_url": "https://www.wunderground.com/history/daily/nl/schiphol/EHAM",
        "resolution_note": "✅ Источник резолюции: Weather Underground / EHAM",
        "wu_location": "EHAM:9:NL",
        "wu_api_key":  WU_API_KEY,
        "lat": 52.31, "lon": 4.76,
        "tz": "Europe/Amsterdam",
        "utc_offset": 2,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/EHAM.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/EHAM.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=EHAM&format=json",
        "alert_thresholds": [1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5],
        "polymarket_city": "amsterdam",
        "wind_south_range": (135, 225),  # южный ветер - теплый воздух
        "wind_west_range":  (255, 315),  # западный ветер - облачность, осадки (Атлантика)
        "wind_cold_range":  (315, 90),   # N/NW/NE - холодный воздух (wraparound at 0°)
        "uhi_correction":   0.3,         # прибрежный город, умеренный UHI
    },
    "LEMD": {
        "name":       "Madrid 🇪🇸",
        "cmd":        "mad",
        "source":     "Weather Underground (LEMD)",
        "source_url": "https://www.wunderground.com/history/daily/es/madrid/LEMD",
        "resolution_note": "✅ Источник резолюции: Weather Underground / LEMD",
        "wu_location": "LEMD:9:ES",
        "wu_api_key":  WU_API_KEY,
        "lat": 40.45, "lon": -3.70,
        "tz": "Europe/Madrid",
        "utc_offset": 2,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/LEMD.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/LEMD.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=LEMD&format=json",
        "alert_thresholds": [5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5],
        "polymarket_city": "madrid",
        "wind_south_range": (135, 225),  # южный ветер - теплый воздух
        "wind_west_range":  (255, 315),  # западный ветер - облачность
        "wind_cold_range":  (315, 90),   # N/NW/NE - холодный воздух (wraparound at 0°)
        "uhi_correction":   1.5,         # большой город на плато, сильный UHI
    },
    "LTAC": {
        "name":       "Ankara 🇹🇷",
        "cmd":        "ank",
        "source":     "Weather Underground (LTAC)",
        "source_url": "https://www.wunderground.com/history/daily/tr/çubuk/LTAC",
        "resolution_note": "✅ Источник резолюции: Weather Underground / LTAC",
        "wu_location": "LTAC:9:TR",
        "wu_api_key":  WU_API_KEY,
        "lat": 39.93, "lon": 32.99,
        "tz": "Europe/Istanbul",
        "utc_offset": 3,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/LTAC.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/LTAC.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=LTAC&format=json",
        "alert_thresholds": [5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5],
        "polymarket_city": "ankara",
        "wind_south_range": (135, 225),  # южный ветер - теплый воздух
        "wind_west_range":  (255, 315),  # западный ветер
        "wind_cold_range":  (315, 90),   # N/NW/NE - холодный воздух (wraparound at 0°)
        "uhi_correction":   1.0,         # крупный город на плато, умеренный UHI
    },
    "EFHK": {
        "name":       "Helsinki 🇫🇮",
        "cmd":        "hel",
        "source":     "Weather Underground (EFHK)",
        "source_url": "https://www.wunderground.com/history/daily/fi/vantaa/EFHK",
        "resolution_note": "✅ Источник резолюции: Weather Underground / EFHK",
        "wu_location": "EFHK:9:FI",
        "wu_api_key":  WU_API_KEY,
        "lat": 60.32, "lon": 25.20,
        "tz": "Europe/Helsinki",
        "utc_offset": 3,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/EFHK.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/EFHK.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=EFHK&format=json",
        "alert_thresholds": [-2.5, -1.5, -0.5, 0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5],
        "polymarket_city": "helsinki",
        "wind_south_range": (135, 225),  # южный ветер - теплый воздух
        "wind_west_range":  (255, 315),  # западный ветер - облачность, осадки
        "wind_cold_range":  (315, 90),   # N/NW/NE - холодный воздух (wraparound at 0°)
        "uhi_correction":   0.5,         # средний город, умеренный UHI
    },
}

# ─────────────────────────────────────────────────────────
# ДЕТЕКТОР ТУМАНА
# ─────────────────────────────────────────────────────────

def detect_fog(metar_d, icao):
    """
    Определяет наличие тумана/дымки по METAR и оценивает влияние на MAX.

    FG (fog)  — туман, видимость < 1000м → сильный штраф
    BR (mist) — дымка, видимость 1000–5000м → умеренный штраф
    HZ (haze) — мгла → слабый штраф

    Важно: туман УТРОМ (до 11:00 местного) — это основной сигнал.
    После 11:00 туман обычно рассеялся и его влияние на MAX минимально.

    Возвращает: (fog_type, penalty_°C, description, is_morning)
    """
    if not metar_d:
        return None, 0.0, None, False

    phenomena = metar_d.get("phenomena", [])
    visibility_m = metar_d.get("visibility_m")

    cfg = STATIONS[icao]
    now_utc = datetime.now(timezone.utc)
    local_hour = (now_utc + timedelta(hours=cfg["utc_offset"])).hour
    is_morning = local_hour < 11

    # Определяем тип из phenomena
    fog_codes = set()
    for p in phenomena:
        p_str = p if isinstance(p, str) else (p[0] if isinstance(p, (list, tuple)) else str(p))
        for code in ["FG", "BR", "HZ", "MIFG", "PRFG", "BCFG"]:
            if code in p_str:
                fog_codes.add(code)

    # Также проверяем видимость напрямую
    if visibility_m is not None:
        if visibility_m < 500:
            fog_codes.add("FG")
        elif visibility_m < 1500:
            fog_codes.add("BR")

    if not fog_codes:
        return None, 0.0, None, False

    # Оцениваем штраф
    if "FG" in fog_codes or "MIFG" in fog_codes:
        if is_morning:
            penalty = -2.0
            desc = (f"🌫 <b>ТУМАН утром</b> (видимость {visibility_m}м) — "
                    f"солнце заблокировано до рассеивания. "
                    f"Пик сместится на 1–2 часа, MAX ниже на ~2°C.")
        else:
            penalty = -0.5
            desc = f"🌫 Туман (рассеивается) — влияние на MAX минимально."
        return "FG", penalty, desc, is_morning

    elif "BR" in fog_codes or "PRFG" in fog_codes or "BCFG" in fog_codes:
        if is_morning:
            penalty = -1.0
            vis_str = f"{visibility_m}м" if visibility_m else "ограничена"
            desc = (f"🌁 <b>Дымка утром</b> (видимость {vis_str}) — "
                    f"солнечная радиация снижена. MAX ниже на ~1°C.")
        else:
            penalty = 0.0
            desc = f"🌁 Дымка — при рассеивании влияния нет."
        return "BR", penalty, desc, is_morning

    elif "HZ" in fog_codes:
        penalty = -0.3 if is_morning else 0.0
        desc = f"🏜 Мгла (haze) — незначительное снижение инсоляции."
        return "HZ", penalty, desc, is_morning

    return None, 0.0, None, False


# ─────────────────────────────────────────────────────────
# ДОПОЛНИТЕЛЬНЫЕ МЕТЕО-ФУНКЦИИ (CAPE, ОБЛАКА, БРИЗ, ПОЧВА)
# ─────────────────────────────────────────────────────────

def analyze_cape(cape, lifted_index):
    """
    CAPE (Дж/кг) и Lifted Index — оценка конвективного риска.
    CAPE = запас энергии для гроз.
    LI < 0 → атмосфера нестабильная.

    Возвращает: (риск_str, штраф_°C, описание)
    """
    if cape is None:
        return None, 0.0, None

    # Lifted Index: чем ниже — тем нестабильнее
    li_unstable = lifted_index is not None and lifted_index < 0

    if cape > 2000 or (cape > 1000 and li_unstable):
        return "🔴 ВЫСОКИЙ", -2.5, (f"CAPE={cape:.0f} Дж/кг, LI={lifted_index:.1f} — "
                                     f"высокий риск гроз и конвективных облаков. "
                                     f"Облака в пиковые часы снизят MAX на 2–3°C.")
    elif cape > 500:
        return "🟡 СРЕДНИЙ", -1.0, (f"CAPE={cape:.0f} Дж/кг — умеренная нестабильность. "
                                     f"Возможны кучевые облака в послеполуденные часы.")
    elif cape > 100:
        return "🟢 НИЗКИЙ", 0.0, (f"CAPE={cape:.0f} Дж/кг — атмосфера устойчива, "
                                    f"конвекции не ожидается.")
    else:
        return "🟢 СТАБИЛЬНО", 0.0, f"CAPE≈0 — полная устойчивость, грозы исключены."


def analyze_cloud_type(cloud_low, cloud_mid, cloud_high, cloud_total):
    """
    Тип облачности по высотным слоям.
    Низкие (0–2км): stratus — блокируют всё
    Средние (2–6км): altocumulus — частичное снижение
    Высокие (6–12км): cirrus — почти не мешают

    Возвращает: (тип_str, штраф_°C, описание)
    """
    if cloud_low is None or cloud_mid is None or cloud_high is None:
        return None, 0.0, None

    if cloud_low > 70:
        return ("☁️ Stratus (низкие)", -2.5,
                f"Низкие облака {cloud_low:.0f}% (высота 0–2км) — "
                f"полная блокировка солнца, нагрев минимальный.")
    elif cloud_low > 40:
        return ("⛅ Частично Stratus", -1.5,
                f"Частичная низкая облачность {cloud_low:.0f}% — "
                f"солнце пробивается, нагрев снижен.")
    elif cloud_mid > 60:
        return ("🌥 Altocumulus (средние)", -1.0,
                f"Средние облака {cloud_mid:.0f}% (2–6км) — "
                f"умеренное рассеивание солнца.")
    elif cloud_high > 70:
        return ("🌤 Cirrus (высокие)", -0.3,
                f"Перистые облака {cloud_high:.0f}% (6–12км) — "
                f"почти не влияют на нагрев, солнце проходит.")
    elif (cloud_total or 0) < 20:
        return ("☀️ Ясно", 0.0,
                f"Облачность {cloud_total:.0f}% — максимальная инсоляция.")
    else:
        return ("🌤 Переменная", 0.0,
                f"Облачность смешанная ({cloud_total:.0f}%) — умеренный нагрев.")


def analyze_sea_breeze(icao, temp, wind_dir, wind_kt, local_hour, fh):
    return compute_sea_breeze_adjustment(icao, temp, wind_dir, wind_kt, local_hour, fh)


def analyze_soil_moisture(soil_moisture, prev_rain):
    """
    Влажность почвы (0–7см, м³/м³).
    После дождя почва испаряет воду — поглощает тепло вместо нагрева воздуха.

    0.00–0.10 — сухая → быстрый нагрев
    0.10–0.25 — умеренная → нормальный нагрев
    0.25–0.40 — влажная → медленный нагрев (-0.5–1.5°C)
    > 0.40    — насыщенная → сильный штраф (-1.5–2.0°C)
    """
    if soil_moisture is None:
        return None, 0.0, None

    if soil_moisture > 0.40:
        return ("🌊 Насыщенная", -2.0,
                f"Почва очень влажная ({soil_moisture:.3f} м³/м³) — "
                f"испарение поглощает солнечную энергию, нагрев резко снижен.")
    elif soil_moisture > 0.25:
        return ("💧 Влажная", -1.0,
                f"Почва влажная ({soil_moisture:.3f} м³/м³) после осадков — "
                f"часть энергии уходит на испарение, MAX ниже на ~1°C.")
    elif soil_moisture > 0.10:
        return ("🟡 Умеренная", 0.0,
                f"Влажность почвы в норме ({soil_moisture:.3f} м³/м³) — "
                f"нейтральное влияние на нагрев.")
    else:
        return ("🟢 Сухая", 0.3,
                f"Почва сухая ({soil_moisture:.3f} м³/м³) — "
                f"быстрый нагрев поверхности, небольшой плюс к MAX.")


# ─────────────────────────────────────────────────────────
# OUTLIER DETECTION И АНАЛИЗ ОШИБОК МОДЕЛЕЙ
# ─────────────────────────────────────────────────────────

def detect_outlier_models(model_maxes, icao=None):
    """
    Обнаруживает и исключает outlier модели (завышающие или занижающие)

    model_maxes = {
        "gfs_seamless": 13.1,
        "ecmwf_ifs025": 13.2,
        "icon_seamless": 15.3,  ← OUTLIER
        "google_next": 14.3,
    }

    Возвращает:
    {
        "reliable_forecast": 13.5,           # средняя БЕЗ outliers
        "full_forecast": 13.7,               # средняя СО ВСЕМИ
        "outliers": {
            "icon_seamless": {
                "value": 15.3,
                "deviation": 1.75,
                "direction": "ЗАВЫШАЕТ"
            }
        },
        "confidence": 85,  # 100% - (outlier_count * 15%)
        "outlier_count": 1
    }
    """
    if not model_maxes or len(model_maxes) < 2:
        return {
            "reliable_forecast": None,
            "full_forecast": None,
            "outliers": {},
            "confidence": 0,
            "outlier_count": 0
        }

    import statistics

    values = list(model_maxes.values())
    median = statistics.median(values)

    # Обнаружить outliers (абсолютное отклонение)
    outliers = {}
    for model_name, value in model_maxes.items():
        deviation = abs(value - median)

        # Threshold: если отклонение > 1.2°C это outlier
        if deviation > 1.2:
            direction = "ЗАВЫШАЕТ" if value > median else "ЗАНИЖАЕТ"
            outliers[model_name] = {
                "value": value,
                "deviation": round(deviation, 2),
                "direction": direction,
                "amount": round(value - median, 2)
            }

    # Вычислить среднее с outliers и без
    all_values = list(model_maxes.values())
    full_forecast = round(sum(all_values) / len(all_values), 1) if all_values else None

    reliable_models = {k: v for k, v in model_maxes.items() if k not in outliers}
    reliable_forecast = round(sum(reliable_models.values()) / len(reliable_models), 1) if reliable_models else full_forecast

    # Confidence score
    # Базовая = 100%, -15% за каждый outlier, -10% если моделей < 3
    confidence = 100
    confidence -= len(outliers) * 15
    if len(model_maxes) < 3:
        confidence -= 10
    confidence = max(40, min(100, confidence))  # bounds: 40-100%

    return {
        "reliable_forecast": reliable_forecast,
        "full_forecast": full_forecast,
        "outliers": outliers,
        "confidence": confidence,
        "outlier_count": len(outliers),
        "model_count": len(model_maxes),
        "reliable_model_count": len(reliable_models)
    }


def get_model_historical_error(icao):
    """
    Возвращает историческую ошибку КАЖДОЙ модели за последние 10 дней

    Возвращает:
    {
        "gfs_seamless": {
            "avg_error": +0.8,      # в среднем завышает на 0.8°C
            "std_dev": 0.5,         # стандартное отклонение
            "samples": 8,           # дней с данными
            "bias": "ЗАВЫШАЕТ",     # систематическая ошибка
            "reliability": 0.8      # 0-1, где 1 = идеально
        },
        "ecmwf_ifs025": {
            "avg_error": +0.1,
            "std_dev": 0.3,
            "samples": 10,
            "bias": "НЕЙТРАЛЬНА",
            "reliability": 0.95
        },
        ...
    }
    """
    st = state[icao]
    stats_log = st.get("stats_log", [])

    if not stats_log or len(stats_log) < 2:
        return {}

    # Берем последние 10 дней
    recent = stats_log[-10:] if len(stats_log) >= 10 else stats_log

    # Для каждой модели считаем ошибку
    model_errors = {}

    for day_record in recent:
        # day_record = {
        #   "date": "2026-04-08",
        #   "predicted_max": 13.5,
        #   "real_max": 13.2,
        #   "error": -0.3,
        #   "model_maxes": {"gfs": 13.1, "ecmwf": 13.2, ...}
        # }

        model_maxes = day_record.get("model_maxes", {})
        real_max = day_record.get("real_max")

        if real_max is None:
            continue

        for model_name, forecast_val in model_maxes.items():
            if model_name not in model_errors:
                model_errors[model_name] = []

            error = forecast_val - real_max  # + = завышает, - = занижает
            model_errors[model_name].append(error)

    # Вычислить статистику
    result = {}
    for model_name, errors in model_errors.items():
        if not errors:
            continue

        avg_error = sum(errors) / len(errors)
        std_dev = (sum((e - avg_error) ** 2 for e in errors) / len(errors)) ** 0.5

        if abs(avg_error) < 0.2:
            bias = "НЕЙТРАЛЬНА"
        elif avg_error > 0:
            bias = f"ЗАВЫШАЕТ на {avg_error:+.1f}°C"
        else:
            bias = f"ЗАНИЖАЕТ на {abs(avg_error):.1f}°C"

        # Reliability: чем меньше std, тем более стабильна модель
        # reliability = 1 / (1 + std_dev)
        reliability = 1 / (1 + std_dev)

        result[model_name] = {
            "avg_error": round(avg_error, 2),
            "std_dev": round(std_dev, 2),
            "samples": len(errors),
            "bias": bias,
            "reliability": round(reliability, 2)
        }

    return result


# ─────────────────────────────────────────────────────────
# АВТОГЕНЕРАЦИЯ POLYMARKET SLUG/URL ПО ДАТЕ
# ─────────────────────────────────────────────────────────

def make_polymarket_slug(city, date):
    """highest-temperature-in-london-on-april-3-2026"""
    month = date.strftime("%B").lower()   # april
    day   = str(date.day)                 # 3  (без ведущего нуля)
    year  = date.strftime("%Y")           # 2026
    return f"highest-temperature-in-{city}-on-{month}-{day}-{year}"

def get_polymarket_slug(icao):
    """
    Возвращает актуальный slug по ЛОКАЛЬНОЙ дате города.
    Polymarket именует контракты по локальной дате, не UTC.
    Для Токио (UTC+9) апрель-9 в 06:00 UTC → slug april-9, не april-8.
    """
    city = STATIONS[icao].get("polymarket_city", "")
    if not city:
        return "", ""
    utc_offset  = STATIONS[icao]["utc_offset"]
    local_now   = datetime.now(timezone.utc) + timedelta(hours=utc_offset)
    today_local    = local_now
    tomorrow_local = local_now + timedelta(days=1)
    slug_today = make_polymarket_slug(city, today_local)
    slug_tmrw  = make_polymarket_slug(city, tomorrow_local)
    url_base   = "https://polymarket.com/event/"
    return slug_today, slug_tmrw, url_base + slug_today, url_base + slug_tmrw

# Модели Open-Meteo для мульти-модельного прогноза
METEO_MODELS = ["gfs_seamless", "ecmwf_ifs025", "icon_seamless"]

# ─────────────────────────────────────────────────────────
# ФУНКЦИИ ДЛЯ СОХРАНЕНИЯ/ЗАГРУЗКИ ИСТОРИИ
# ─────────────────────────────────────────────────────────

STATS_FILE     = data_file("forecast_history.json")
DAY_STATE_FILE = data_file("day_state.json")
CHAT_STATE_FILE = data_file("telegram_chat_ids.json")
BACKTEST_SNAPSHOT_DIR = data_file("backtest_snapshots")

_chat_state_lock = threading.Lock()

def load_known_chat_ids():
    chat_ids = set()
    if TELEGRAM_CHAT_ID:
        chat_ids.add(str(TELEGRAM_CHAT_ID))
    try:
        if CHAT_STATE_FILE.exists():
            with open(CHAT_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            for chat_id in data.get("chat_ids", []):
                if chat_id:
                    chat_ids.add(str(chat_id))
    except Exception as e:
        print(f"  [chat_state load] {e}")
    return chat_ids

def save_known_chat_ids(chat_ids):
    try:
        with open(CHAT_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"chat_ids": sorted(str(x) for x in chat_ids)}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  [chat_state save] {e}")

KNOWN_CHAT_IDS = load_known_chat_ids()

def register_chat_id(chat_id):
    if not chat_id:
        return
    chat_id = str(chat_id)
    with _chat_state_lock:
        if chat_id in KNOWN_CHAT_IDS:
            return
        KNOWN_CHAT_IDS.add(chat_id)
        save_known_chat_ids(KNOWN_CHAT_IDS)

def save_day_state():
    """Сохраняет текущий day_max каждого города с датой — переживает рестарт."""
    try:
        data = {}
        for icao in STATIONS:
            dm   = state[icao].get("day_max")
            date = state[icao].get("day_state_date")
            if dm is not None and date is not None:
                data[icao] = {
                    "day_max": dm,
                    "date": date,
                    "day_max_time_local": state[icao].get("day_max_time_local"),
                    "day_max_hour_local": state[icao].get("day_max_hour_local"),
                    "day_max_time_unknown": state[icao].get("day_max_time_unknown", False),
                }
        with open(DAY_STATE_FILE, 'w') as f:
            json.dump(data, f)
    except Exception as e:
        print(f"  [save_day_state] {e}")

def load_day_state():
    """Загружает сохранённый day_max при старте — используется как нижняя граница."""
    try:
        with open(DAY_STATE_FILE, 'r') as f:
            return json.load(f)
    except:
        return {}

def save_stats_log(state):
    """Сохраняет stats_log всех станций в JSON файл (потокобезопасно)"""
    with _stats_log_lock:
        try:
            data = {}
            for icao in STATIONS:
                data[icao] = state[icao].get("stats_log", [])
            with open(STATS_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"⚠️  Ошибка при сохранении истории: {e}")
            return False

def load_stats_log():
    """Загружает stats_log из JSON файла"""
    try:
        with open(STATS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"⚠️  Ошибка при загрузке истории: {e}")
        return {}

def _safe_round(value, digits=3):
    try:
        if value is None:
            return None
        return round(float(value), digits)
    except Exception:
        return None

def _json_safe(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, set):
        return sorted(value)
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return value

def build_backtest_snapshot_row(icao, now_utc=None):
    now_utc = now_utc or datetime.now(timezone.utc)
    cfg = STATIONS[icao]
    st = state[icao]
    d = st.get("last_metar") or {}
    local_now = now_utc + timedelta(hours=cfg["utc_offset"])
    forecast_decision = get_forecast_decision(icao)
    final_max = (forecast_decision or {}).get("final_max")
    current_temp, _ = get_temp(d) if d else (None, None)
    if st.get("wu_temp") is not None:
        current_temp = float(st["wu_temp"])
    current_outcome_ref = st.get("day_max") if st.get("day_max") is not None else current_temp
    odds = st.get("live_odds") or {}
    predicted_outcome = get_outcome(final_max, icao) if final_max is not None else None
    predicted_key = predicted_outcome.replace("°C", "") if predicted_outcome else None
    snapshot = st.get("last_signal_snapshot") or {}
    best_snapshot = st.get("best_signal_snapshot") or {}

    return {
        "schema_version": 1,
        "timestamp_utc": now_utc.isoformat(timespec="seconds"),
        "local_date": local_now.strftime("%Y-%m-%d"),
        "local_time": local_now.strftime("%H:%M"),
        "icao": icao,
        "city": cfg.get("name"),
        "station_tz": cfg.get("tz"),
        "metar": {
            "temp": _safe_round(current_temp, 1),
            "raw_temp": _safe_round(d.get("temp_c_precise") if d.get("temp_c_precise") is not None else d.get("temp_c"), 1),
            "age_min": st.get("metar_age_min"),
            "time_utc": st.get("metar_time_utc") or d.get("time_utc"),
            "source": d.get("source"),
            "wind_dir": d.get("wind_dir"),
            "wind_kt": d.get("wind_kt"),
            "phenomena": list(d.get("phenomena") or []),
            "sky": list(d.get("sky") or []),
            "dewpoint": _safe_round(d.get("dewpoint_c_precise") if d.get("dewpoint_c_precise") is not None else d.get("dewpoint_c"), 1),
        },
        "observed": {
            "day_max": _safe_round(st.get("day_max"), 1),
            "day_max_time_local": st.get("day_max_time_local"),
            "current_outcome": get_outcome(current_outcome_ref, icao) if current_outcome_ref is not None else None,
        },
        "forecast": {
            "final_max": _safe_round(final_max, 1),
            "outcome": predicted_outcome,
            "confidence": (forecast_decision or {}).get("confidence") or st.get("confidence"),
            "source": (forecast_decision or {}).get("source"),
            "locked": bool((forecast_decision or {}).get("locked")),
            "raw_forecast": _safe_round((forecast_decision or {}).get("raw_forecast"), 1),
            "model_ref": _safe_round((forecast_decision or {}).get("model_ref"), 1),
            "safety_status": (forecast_decision or {}).get("safety_status"),
            "safety_priority": (forecast_decision or {}).get("safety_priority"),
        },
        "models": {
            "avg": _safe_round(st.get("model_max_avg"), 1),
            "range": list(st.get("model_max_range") or []),
            "maxes": {k: _safe_round(v, 1) for k, v in (st.get("model_maxes") or {}).items()},
        },
        "market": {
            "odds": {str(k): _safe_round(v, 4) for k, v in odds.items()},
            "odds_updated_at": st.get("odds_updated_at").isoformat(timespec="seconds") if st.get("odds_updated_at") else None,
            "predicted_contract": predicted_key,
            "predicted_contract_price": _safe_round(odds.get(predicted_key), 4) if predicted_key else None,
            "polymarket_url": st.get("polymarket_url"),
        },
        "signals": {
            "decision": (st.get("last_decision_info") or {}).get("decision"),
            "decision_reason": (st.get("last_decision_info") or {}).get("reason"),
            "decision_score": _safe_round((st.get("last_decision_info") or {}).get("score"), 3),
            "edge_pct": _safe_round((st.get("last_edge_info") or {}).get("edge_pct"), 4),
            "contract_label": (st.get("last_edge_info") or {}).get("contract_label"),
            "anomaly_rarity": (st.get("last_anomaly_info") or {}).get("rarity"),
            "consensus_status": (st.get("last_consensus_info") or {}).get("status"),
            "consensus_score": _safe_round((st.get("last_consensus_info") or {}).get("score"), 3),
            "nowcast_status": (st.get("last_nowcast_info") or {}).get("status"),
            "boundary_risk_status": (st.get("last_boundary_risk_info") or {}).get("status"),
            "last_signal": snapshot,
            "best_signal": best_snapshot,
        },
    }

def write_backtest_snapshot(now_utc=None):
    now_utc = now_utc or datetime.now(timezone.utc)
    BACKTEST_SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKTEST_SNAPSHOT_DIR / f"{now_utc.strftime('%Y-%m-%d')}.jsonl"
    rows = [build_backtest_snapshot_row(icao, now_utc=now_utc) for icao in STATIONS]
    with _backtest_snapshot_lock:
        with open(path, "a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(_json_safe(row), ensure_ascii=False, separators=(",", ":")) + "\n")
    return path, len(rows)

# ─────────────────────────────────────────────────────────
# СОСТОЯНИЕ
# ─────────────────────────────────────────────────────────

state = {icao: {
    "day_max":          None,
    "day_max_time_local": None,
    "day_max_hour_local": None,
    "day_max_time_unknown": False,
    "last_metar_raw":   "",
    "last_metar":       None,
    "last_taf_raw":     "",
    "metar_age_min":    None,   # возраст METAR в минутах
    "metar_time_utc":   None,   # время последнего METAR (строка HH:MM)
    "alerted":          set(),
    "temp_history":     [],
    "model_forecasts":  {},     # {"gfs025": [(time, t), ...], ...}
    "model_maxes":      {},     # {"gfs_seamless": 24.1, "ecmwf_ifs025": 23.8, ...}
    "model_maxes_by_day": {},   # {0: {...сегодня...}, 1: {...завтра...}, 2: {...послезавтра...}}
    "model_max_avg":    None,   # взвешенное среднее (ECMWF 60% / GFS 20% / ICON 20%)
    "model_max_range":  None,   # (min, max) по моделям
    "predicted_max":    None,
    "last_display_forecast": None, # финальный прогноз, показанный пользователю
    "forecast_decision": None, # единый объект финального прогноза для всех блоков
    # Статистика точности моделей
    "stats_log":        [],    # ВРЕМЕННО ПУСТО - заполняется в реальном времени
    # Котировки Polymarket (обновляются каждые 15 мин)
    "live_odds":        {},
    "odds_updated_at":  None,
    "polymarket_url":   "",   # актуальный URL (заполняется при первом fetch_live_odds)
    "pws_temp":         None, # температура с частной PWS станции
    "pws_time":         None, # время последнего обновления PWS
    "wu_temp":          None, # температура WU (источник резолюции, целое число)
    "wu_time_utc":      None, # время последнего WU наблюдения
    "last_wu_obs":      None, # расширенный WU snapshot для external nowcast
    # Полный прогноз (влажность, UV, радиация, облачность, осадки)
    "forecast_full":    None,   # dict hourly+daily от Open-Meteo (forecast_days=2)
    "satellite_radiation": None, # dict от Open-Meteo Satellite Radiation API
    "last_satellite_info": None,
    # Исторические статистики (10 лет) для этой даты
    "hist_stats":       None,   # {"mean": X, "std": Y, "years": [...]}
    # Отслеживание для алертов
    "prev_wind_label":  None,   # предыдущий тип ветра (для обнаружения изменений)
    "prev_has_rain":    None,   # было ли дождя в прошлый раз
    "prev_model_avg":   None,   # предыдущее среднее по моделям
    # ── Надёжность (мониторинг) ────────────────────────────
    "metar_fail_count":   0,    # подряд идущие опросы где METAR не загрузился
    "model_fail_count":   0,    # подряд идущие load_model где model_max_avg остался None
    "last_alert_metar":   0,    # time.time() последнего алерта "нет METAR" (кулдаун)
    "last_alert_model":   0,    # time.time() последнего алерта "нет модели" (кулдаун)
    "last_alert_stale":   0,    # time.time() последнего алерта "METAR устарел" (кулдаун)
    # ── Систематическая коррекция ──────────────────────────
    "systematic_bias":    0.0,  # rolling mean error за 10 дней (добавляется к predicted_max)
    # ── Данные для полночи (мониторинг условий) ──────────────
    "_last_cloud_cover":  None,  # облачность в последний poll_station()
    "_last_humidity":     None,  # влажность в последний poll_station()
    "_last_used_taf_tx":  False, # использовали ли TAF TX в последнем predict_max()
    # ── Давление ──────────────────────────────────────────────
    "pressure_history":   [],    # [(time.time(), pressure_hpa), ...] — последние 6 значений
    "wind_history":       [],    # [(time.time(), wind_dir, wind_kt)] — последние смены ветра на станции
    # ── Уверенность прогноза (0-100%) ──────────────────────────
    "confidence":         None,  # вычисляется в predict_max() и возвращается в factors
    # ── Последнее решение / контекст для post-analysis ─────────
    "last_decision_info": None,
    "last_edge_info":     None,
    "last_anomaly_info":  None,
    "last_consensus_info": None,
    "last_nowcast_info":  None,
    "last_boundary_risk_info": None,
    "last_regime_info":   None,
    "last_early_warning_info": None,
    "last_upstream_info": None,
    "last_airport_truth_info": None,
    "last_trajectory_info": None,
    "last_signal_snapshot": None,
    "best_signal_snapshot": None,
    "decision_timeline": [],
} for icao in STATIONS}

# ЗАГРУЖАЕМ ИСТОРИЮ ИЗ ФАЙЛА
stats_from_file = load_stats_log()
for icao in STATIONS:
    if icao in stats_from_file:
        state[icao]["stats_log"] = stats_from_file[icao]
        print(f"  📊 {icao}: загружено {len(stats_from_file[icao])} записей истории")

bot_state = {
    "offset":           0,
    "morning_sent":     False,
    "last_summary_ts":  0,
    "startup_ts":       0,      # устанавливается в main() (для вычисления uptime)
    "odds_api_cooldown_until": 0.0,
}

# Кэши внешних API для ускорения карточек и снижения задержек UI.
_api_cache_lock = threading.Lock()
_nearby_cache = {}         # {icao: {"ts": float, "data": list}}
_tomorrow_odds_cache = {}  # {slug: {"ts": float, "data": dict}}
_nearby_refresh_inflight = set()
_odds_refresh_inflight = set()
NEARBY_CACHE_TTL_SEC = 300
TOMORROW_ODDS_CACHE_TTL_SEC = 180
STALE_CACHE_MAX_AGE_SEC = 1800

# ─────────────────────────────────────────────────────────
# СЕТЕВЫЕ ФУНКЦИИ
# ─────────────────────────────────────────────────────────

def fetch(url, timeout=15, retries=2, retry_delay=2):
    return fetch_text(
        url,
        timeout=timeout,
        user_agent="PolymeteoUnified/4.0",
        accept="application/json, text/plain, */*",
        retries=retries,
        retry_delay=retry_delay,
        source="UnifiedHTTP",
    )


def _decode_polymarket_events(raw):
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except Exception:
        return []
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        return [parsed]
    return []


def _extract_polymarket_odds(events):
    odds = {}
    for event in events:
        for mkt in event.get("markets", []):
            title = (mkt.get("groupItemTitle") or "").strip()
            if not title:
                continue

            try:
                outcomes = json.loads(mkt.get("outcomes", "[]"))
                prices = json.loads(mkt.get("outcomePrices", "[]"))
            except Exception:
                continue

            if "Yes" not in outcomes:
                continue
            yes_idx = outcomes.index("Yes")
            if yes_idx >= len(prices):
                continue

            try:
                yes_price = float(prices[yes_idx])
            except Exception:
                continue

            if "or below" in title or "or lower" in title:
                m = re.search(r"\d+", title)
                key = f"≤{m.group()}" if m else title
            elif "or higher" in title or "or above" in title:
                m = re.search(r"\d+", title)
                key = f"≥{m.group()}" if m else title
            else:
                key = title.replace("°C", "").strip()

            odds[key] = round(yes_price, 4)
    return odds

def tg_api(method, params):
    timeout = 15 if method == "getUpdates" else 12
    return telegram_request(method, params, timeout=timeout, source="UnifiedTG")

def split_telegram_message(text, limit=3900):
    if not text or len(text) <= limit:
        return [text]

    parts = []
    current = []
    current_len = 0

    for line in text.splitlines():
        line_len = len(line) + 1
        if current and current_len + line_len > limit:
            parts.append("\n".join(current))
            current = [line]
            current_len = line_len
        elif not current and line_len > limit:
            for i in range(0, len(line), limit):
                parts.append(line[i:i + limit])
            current = []
            current_len = 0
        else:
            current.append(line)
            current_len += line_len

    if current:
        parts.append("\n".join(current))

    return parts

def send_tg(msg, chat_id=None):
    if chat_id:
        target_chats = [str(chat_id)]
    else:
        with _chat_state_lock:
            target_chats = sorted(KNOWN_CHAT_IDS) or ([str(TELEGRAM_CHAT_ID)] if TELEGRAM_CHAT_ID else [])

    for target_chat in target_chats:
        for part in split_telegram_message(msg):
            send_telegram(part, chat_id=target_chat, source="UnifiedTG")


def send_station_analysis_card(icao, chat_id=None, detailed=False):
    msg = build_station_analysis(icao, detailed=detailed)
    if detailed:
        send_tg(msg, chat_id)
        return

    cfg = STATIONS[icao]
    keyboard = {
        "inline_keyboard": [[
            {"text": "🔎 Подробный разбор", "callback_data": f"details_{cfg['cmd']}"},
        ]]
    }
    tg_api("sendMessage", {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": msg,
        "parse_mode": "HTML",
        "reply_markup": keyboard,
    })

def send_reply_keyboard(chat_id=None):
    """
    Меню внизу чата (у поля ввода).
    Его можно свернуть вручную или через кнопку "Скрыть меню".
    """
    tg_api("sendMessage", {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": "⬇️ Меню с городами доступно внизу чата",
        "reply_markup": {
            "keyboard": [
                [{"text": "🌍 Все города"}],
                [{"text": "🇷🇺 Moscow"},    {"text": "🇮🇱 Tel Aviv"}, {"text": "🇹🇷 Istanbul"}, {"text": "🇬🇧 London"}],
                [{"text": "🇨🇳 Shanghai"},   {"text": "🇯🇵 Tokyo"}, {"text": "🇩🇪 Munich"}],
                [{"text": "🇫🇷 Paris"},      {"text": "🇵🇱 Warsaw"}, {"text": "🇳🇱 Amsterdam"}],
                [{"text": "🇪🇸 Madrid"},      {"text": "🇹🇷 Ankara"}, {"text": "🇫🇮 Helsinki"}],
                [{"text": "📊 Анализ"},     {"text": "📊 Статистика"}, {"text": "📈 Решения"}],
                [{"text": "🔮 Завтра"}],
                [{"text": "🔄 Обновить"}],
                [{"text": "➖ Скрыть меню"}],
            ],
            "resize_keyboard": True,
            "is_persistent": False,
            "one_time_keyboard": False,
            "input_field_placeholder": "Выберите город или действие",
        }
    })

def hide_reply_keyboard(chat_id=None):
    tg_api("sendMessage", {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": "Меню скрыто. Вернуть его можно командой /menu.",
        "reply_markup": {
            "remove_keyboard": True,
        }
    })

def send_menu(chat_id=None):
    now_utc   = datetime.now(timezone.utc)
    user_time = (now_utc + timedelta(hours=USER_UTC_OFFSET)).strftime("%H:%M")
    lines = [f"🌍 <b>PolymeteoX | {user_time}</b>", "━━━━━━━━━━━━━━━━━━━━━━━━"]

    for icao in STATIONS:
        cfg = STATIONS[icao]
        st  = state[icao]
        d   = st["last_metar"]
        lt  = local_time_str(icao)

        if not d:
            lines.append(f"\n{cfg['name']} 🕐{lt}")
            lines.append(f"  ⏳ загрузка данных...")
            continue

        temp, _ = get_temp(d)
        wu_t = st.get("wu_temp")
        if wu_t is not None:
            temp = float(wu_t)
        dm = st["day_max"]

        # Риск .5
        thrs    = cfg["alert_thresholds"]
        ref_t   = dm if dm is not None else temp
        nearest = min(thrs, key=lambda x: abs(ref_t - x))
        dist    = abs(ref_t - nearest)
        r_ref = round_half_up(ref_t)
        frac_ref = ref_t - int(ref_t)
        bnd = int(ref_t) + 0.5
        mgn = (bnd - ref_t) if frac_ref < 0.5 else (ref_t - bnd)
        flt = (r_ref + 1) if frac_ref < 0.5 else (r_ref - 1)
        if mgn < 0.3:
            dist_str = f"🚨 Исход: {r_ref}°C | -{mgn:.1f}°C до смены на {flt}°C"
        elif mgn < 0.6:
            dist_str = f"⚠️ Исход: {r_ref}°C | запас {mgn:.1f}°C"
        else:
            dist_str = f"✅ Исход: {r_ref}°C | запас {mgn:.1f}°C"

        # До закрытия
        local_now = now_utc + timedelta(hours=cfg["utc_offset"])
        midnight  = local_now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        rem_secs  = int((midnight - local_now).total_seconds())
        h_cl, m_cl = rem_secs // 3600, (rem_secs % 3600) // 60
        if h_cl == 0 and m_cl < 30:
            close_str = f"🚨 {m_cl} мин до закрытия!"
        elif h_cl < 2:
            close_str = f"⚠️ {h_cl}ч {m_cl:02d}м до закрытия"
        else:
            close_str = f"⏰ {h_cl}ч {m_cl:02d}м до закрытия"

        dm_str = f"MAX <b>{dm:.1f}°C</b>" if dm is not None else "MAX —"

        # Два прогноза: модель
        model_avg = st.get("model_max_avg")
        model_str = f" | прогноз {model_avg:.1f}°C" if model_avg else ""

        lines.append("")
        lines.append(f"<b>{cfg['name']}</b>  🕐 {lt}")
        lines.append(f"  🌡 <b>{temp:.1f}°C</b> | {dm_str}{model_str}")
        lines.append(f"  {dist_str} | {close_str}")

    keyboard = {
        "inline_keyboard": [
            [
                {"text": "🌍 Все города",    "callback_data": "all"},
            ],
            [
                {"text": "🇷🇺 Moscow",        "callback_data": "msk"},
                {"text": "🇮🇱 Tel Aviv",      "callback_data": "tlv"},
                {"text": "🇹🇷 Istanbul",      "callback_data": "ist"},
            ],
            [
                {"text": "🇬🇧 London",        "callback_data": "lnd"},
                {"text": "🇨🇳 Shanghai",      "callback_data": "sgh"},
            ],
            [
                {"text": "🇯🇵 Tokyo",         "callback_data": "tky"},
                {"text": "🇩🇪 Munich",        "callback_data": "muc"},
                {"text": "🇫🇷 Paris",         "callback_data": "par"},
            ],
            [
                {"text": "🇵🇱 Warsaw",        "callback_data": "war"},
                {"text": "🇳🇱 Amsterdam",     "callback_data": "ams"},
            ],
            [
                {"text": "🇪🇸 Madrid",        "callback_data": "mad"},
                {"text": "🇹🇷 Ankara",        "callback_data": "ank"},
                {"text": "🇫🇮 Helsinki",      "callback_data": "hel"},
            ],
            [
                {"text": "🔮 Завтра",        "callback_data": "tomorrow"},
                {"text": "🎯 Polymarket",     "callback_data": "polymarket"},
            ],
            [
                {"text": "📊 Статистика",     "callback_data": "stats"},
                {"text": "📈 Решения",        "callback_data": "performance"},
            ],
            [
                {"text": "🔄 Обновить",        "callback_data": "menu"},
            ],
        ]
    }
    tg_api("sendMessage", {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": "\n".join(lines),
        "parse_mode": "HTML",
        "reply_markup": keyboard
    })

def answer_callback(callback_id, text=""):
    if callback_id:
        tg_api("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})

# ─────────────────────────────────────────────────────────
# ЧЕЛОВЕКОЧИТАЕМЫЙ ВЫВОД: ВЕТЕР И ОСАДКИ
# ─────────────────────────────────────────────────────────

def wind_human(wind_dir, wind_kt, wind_gust=None):
    """Переводим ветер в простой русский: 'западный, 31 км/ч, порывы 46 км/ч'"""
    if wind_kt is None:
        return "штиль"
    kmh = round(wind_kt * 1.852)
    if wind_dir == "VRB":
        dir_str = "переменный"
    elif wind_dir:
        wd = int(wind_dir) % 360  # 360° → 0° (север)
        dirs = [
            (23,  "северный"),
            (68,  "северо-восточный"),
            (113, "восточный"),
            (158, "юго-восточный"),
            (203, "южный"),
            (248, "юго-западный"),
            (293, "западный"),
            (338, "северо-западный"),
            (360, "северный"),
        ]
        dir_str = next(name for limit, name in dirs if wd < limit)
    else:
        dir_str = "—"

    result = f"{dir_str}, {kmh} км/ч"
    if wind_gust:
        g_kmh = round(wind_gust * 1.852)
        result += f", порывы {g_kmh} км/ч"
    if kmh == 0:
        return "штиль"
    return result

def weather_human(phenomena, sky, cavok=False):
    """Переводим METAR-коды в простой русский: 'лёгкий дождь, дымка'"""
    PHENOM = {
        "+TSRA": "сильная гроза с дождём",
        "TSRA":  "гроза с дождём",
        "-TSRA": "гроза с небольшим дождём",
        "+TS":   "сильная гроза",
        "TS":    "гроза",
        "+SHRA": "сильный ливень",
        "SHRA":  "ливень",
        "-SHRA": "небольшой ливень",
        "+RA":   "сильный дождь",
        "RA":    "дождь",
        "-RA":   "лёгкий дождь",
        "+SN":   "сильный снег",
        "SN":    "снег",
        "-SN":   "лёгкий снег",
        "SHSN":  "снежный ливень",
        "DZ":    "морось",
        "-DZ":   "лёгкая морось",
        "+DZ":   "сильная морось",
        "GR":    "град",
        "GS":    "крупа",
        "FG":    "туман",
        "BR":    "дымка",
        "HZ":    "мгла",
        "DU":    "пыль",
        "SA":    "песчаная буря",
        "FU":    "дым",
        "SH":    "ливень",
    }
    SKY = {
        "FEW": "небольшая облачность",
        "SCT": "переменная облачность",
        "BKN": "значительная облачность",
        "OVC": "сплошная облачность",
    }
    parts = []
    for p in phenomena:
        label = PHENOM.get(p)
        if not label:
            # Попробуем разобрать вручную: "-RA" = "-" + "RA"
            key = p.lstrip("+-")
            pfx = p[:len(p)-len(key)]
            base = PHENOM.get(key, key.lower())
            pfx_str = {"": "", "-": "лёгкий ", "+": "сильный "}.get(pfx, "")
            label = pfx_str + base
        parts.append(label)

    # Облачность — берём максимальную
    max_sky = None
    for code in ["OVC", "BKN", "SCT", "FEW"]:
        if any(code in s for s in sky):
            max_sky = SKY[code]
            break

    if cavok or (not phenomena and not max_sky):
        return "ясно ☀️"

    result_parts = parts[:]
    if max_sky and not parts:
        result_parts.append(max_sky)
    elif max_sky and "BKN" in max_sky or "OVC" in max_sky if max_sky else False:
        result_parts.append(max_sky)

    return ", ".join(result_parts) if result_parts else "ясно ☀️"

# ─────────────────────────────────────────────────────────
# ПАРСИНГ METAR (NOAA текстовый формат — резерв)
# ─────────────────────────────────────────────────────────

def parse_metar(raw, icao):
    d = {
        "raw": raw, "icao": icao, "time_utc": None,
        "obs_dt": None,
        "temp_c": None, "temp_c_precise": None,
        "dewpoint_c": None, "dewpoint_c_precise": None,
        "wind_dir": None, "wind_kt": None, "wind_gust": None,
        "qnh_hpa": None, "sky": [], "phenomena": [], "cavok": False,
        "visibility_m": None,
        "source": "NOAA",
    }
    if "CAVOK" in raw:
        d["cavok"] = True
    m = re.search(r'\b(\d{2})(\d{2})(\d{2})Z\b', raw)
    if m:
        d["time_utc"] = f"{m.group(2)}:{m.group(3)}Z"
        # Запоминаем для расчёта возраста
        now = datetime.now(timezone.utc)
        try:
            obs_min  = int(m.group(2)) * 60 + int(m.group(3))
            now_min  = now.hour * 60 + now.minute
            age_min  = now_min - obs_min
            if age_min < 0:
                age_min += 1440
            d["obs_age_min"] = age_min
        except:
            d["obs_age_min"] = None
    # Целая T и Td
    m = re.search(r'\b(M?)(\d{2})/(M?)(\d{2})\b', raw)
    if m:
        d["temp_c"]     = (-1 if m.group(1)=='M' else 1) * int(m.group(2))
        d["dewpoint_c"] = (-1 if m.group(3)=='M' else 1) * int(m.group(4))
    # Точная T из RMK (только US-станции, но проверяем)
    m = re.search(r'T([01])(\d{3})([01])(\d{3})', raw)
    if m:
        d["temp_c_precise"]     = (-1 if m.group(1)=='1' else 1) * int(m.group(2)) / 10
        d["dewpoint_c_precise"] = (-1 if m.group(3)=='1' else 1) * int(m.group(4)) / 10
    # Ветер — поддержка KT (узлы) и MPS (м/с, российский формат)
    m = re.search(r'\b(\d{3}|VRB)(\d{2,3})(G(\d{2,3}))?(KT|MPS)\b', raw)
    if m:
        d["wind_dir"]  = m.group(1)
        spd = int(m.group(2))
        gst = int(m.group(4)) if m.group(4) else None
        if m.group(5) == "MPS":
            spd = round(spd * 1.944)   # м/с → узлы
            gst = round(gst * 1.944) if gst else None
        d["wind_kt"]   = spd
        d["wind_gust"] = gst
    # Видимость (метры, 4 цифры)
    m = re.search(r'(?<=\s)(\d{4})(?=\s)', raw)
    if m and not d["cavok"]:
        vis = int(m.group(1))
        d["visibility_m"] = vis if vis != 9999 else None  # 9999 = неограничена
    m = re.search(r'Q(\d{4})', raw)
    if m:
        d["qnh_hpa"] = int(m.group(1))
    d["sky"] = [f"{s[0]}{s[1]}" for s in re.findall(r'(FEW|SCT|BKN|OVC)(\d{3})', raw)]
    d["phenomena"] = ["".join(p) for p in re.findall(
        r'(?<!\w)(-|\+)?(RA|SN|TS|BR|FG|SHRA|TSRA|DZ|SH)(?!\w)', raw
    )]
    return d

# ─────────────────────────────────────────────────────────
# ─────────────────────────────────────────────────────────
# CAMS СОЛНЕЧНАЯ РАДИАЦИЯ (Copernicus - простая估 на основе времени суток)
# ─────────────────────────────────────────────────────────

def estimate_solar_radiation(lat, lon, now_utc_h, peak_local_h, utc_offset, cloud_cover=None):
    """
    Оценивает солнечную радиацию на основе времени суток и положения солнца.
    Простая модель на основе косинуса с коррекцией на облачность.

    Args:
        lat: широта
        now_utc_h: текущий UTC час (0-24)
        peak_local_h: время пика солнца (локальное, часы)
        utc_offset: UTC смещение
        cloud_cover: облачность (0-100%, опционально)

    Returns:
        float: примерная радиация в Вт/м² (0-1000)
    """
    now_local_h = now_utc_h + utc_offset
    if now_local_h >= 24:
        now_local_h -= 24

    # Время от пика в часах
    hours_from_peak = abs(now_local_h - peak_local_h)
    if hours_from_peak > 12:
        hours_from_peak = 24 - hours_from_peak

    # Если ночь (>6 часов от пика) - нет солнца
    if hours_from_peak > 6:
        return 0

    # Косинусоидальная модель максимума радиации
    # На пике: ~800-1000 Вт/м² в зависимости от широты
    lat_rad = math.radians(abs(lat))
    max_radiation = 950 * math.cos(lat_rad)  # на экваторе ~950, на полюсе ~0

    # Снижение от пика по времени
    clear_sky_radiation = max_radiation * math.cos(hours_from_peak * math.pi / 12)  # падает к нулю за 6 часов

    # ── КОРРЕКЦИЯ НА ОБЛАЧНОСТЬ ────────────────────────────
    # Облака снижают радиацию примерно на 75% при полной облачности
    # при 50% облачности снижение ~37%
    if cloud_cover is not None and cloud_cover >= 0:
        cloud_factor = 1.0 - (cloud_cover / 100.0) * 0.75
        return max(0, clear_sky_radiation * cloud_factor)

    return max(0, clear_sky_radiation)

# КОСИНУСОИДАЛЬНАЯ МОДЕЛЬ НАГРЕВА (ФАЗА 3)
# ─────────────────────────────────────────────────────────

def estimate_temp_rise_sine(temp_min, temp_max, now_local_h, sunrise_h, sunset_h, peak_local_h):
    """
    Оценивает текущую температуру на основе синусоидальной модели суточного хода.
    Более реалистична чем линейная модель (функция использует sin(π*phase)).

    Args:
        temp_min: минимальная температура дня
        temp_max: ожидаемая максимальная температура дня
        now_local_h: текущий локальный час
        sunrise_h: час восхода
        sunset_h: час заката
        peak_local_h: час пика солнца

    Returns:
        float: текущая ожидаемая температура
    """
    if now_local_h < sunrise_h or now_local_h > sunset_h:
        # Ночь — температура близка к минимуму
        return temp_min

    # Дневное время: косинус от восхода до заката
    # Минимум в восходе, максимум в пике, минимум в закате
    daylight_length = sunset_h - sunrise_h
    if daylight_length <= 0:
        return temp_min

    # Смещение внутри дня (0 = восход, 1 = закат)
    phase = (now_local_h - sunrise_h) / daylight_length

    # Синусоидальная функция (пик в середине дня, 0 на краях)
    # Использует форму: sin(π * phase)
    # На восходе (phase=0): sin(0)=0 → функция=0
    # На пике (phase=0.5): sin(π/2)=1 → функция=1
    # На закате (phase=1): sin(π)=0 → функция=0
    sine_factor = math.sin(math.pi * phase)

    # Текущая температура = минимум + (максимум - минимум) * sine_factor
    current_temp = temp_min + (temp_max - temp_min) * sine_factor

    return current_temp

def _in_wind_range(wd, c1, c2):
    """
    Проверяет находится ли направление ветра внутри диапазона.
    Поддерживает wraparound на 0°/360°.

    Пример: для диапазона (315, 90) ветер 350° вернёт True,
    потому что 350 >= 315 OR 350 <= 90 (wraparound через 0°).
    """
    if c1 <= c2:
        return c1 <= wd <= c2
    else:  # wraparound (e.g., 315-90 crosses 360°)
        return wd >= c1 or wd <= c2

def detect_cold_wind(wind_dir, cfg):
    """
    Определяет холодный ли ветер, используя per-station конфигурацию.

    Args:
        wind_dir: направление ветра в градусах (строка или число)
        cfg: конфигурация станции (содержит wind_cold_range)

    Returns:
        bool: True если холодный ветер, False иначе
    """
    if wind_dir is None or wind_dir == "VRB":
        return False

    # Получаем диапазон холодного ветра из конфигурации станции
    cold_range = cfg.get("wind_cold_range")
    if cold_range is None:
        return False

    wd = int(wind_dir)
    c1, c2 = cold_range
    return _in_wind_range(wd, c1, c2)

# ─────────────────────────────────────────────────────────
# НОВЫЕ ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ (ФАЗА 3 + УЛУЧШЕНИЯ)
# ─────────────────────────────────────────────────────────

def get_current_utc_offset(tz_name):
    """
    Получает текущий UTC смещение в часах, правильно обрабатывая DST.
    Использует pytz для автоматического определения летнего/зимнего времени.

    Args:
        tz_name: имя часового пояса (e.g., "Europe/London", "Pacific/Auckland")

    Returns:
        float: смещение в часах (может быть дробным)
        None: если pytz недоступен или ошибка
    """
    try:
        import pytz
        tz = pytz.timezone(tz_name)
        now = datetime.now(tz)
        offset = now.utcoffset()
        if offset is None:
            return None
        return offset.total_seconds() / 3600
    except:
        return None

def detect_inversion(temp_surface, t850):
    """
    Обнаруживает температурную инверсию.
    Инверсия = 850hPa теплее чем поверхность → потолок для нагрева.

    Args:
        temp_surface: температура поверхности в °C
        t850: температура на высоте 850hPa в °C

    Returns:
        tuple: (has_inversion: bool, penalty: float)
               penalty > 0 для применения как шапка на base_max
    """
    if t850 is None or temp_surface is None:
        return False, 0.0

    delta = t850 - temp_surface
    if delta > 5:
        return True, -1.5    # Сильная инверсия
    elif delta > 3:
        return True, -0.8    # Умеренная инверсия
    return False, 0.0

def estimate_boundary_layer_m(hours_since_sunrise, lat, cloud_cover_pct):
    """
    Оценивает высоту пограничного слоя (смешанного слоя) в метрах.
    Более глубокий слой → энергия распределяется на больший объём → медленнее нагрев.

    Args:
        hours_since_sunrise: часы после восхода (может быть отрицательной ночью)
        lat: широта в градусах
        cloud_cover_pct: облачность в процентах (0-100)

    Returns:
        int: высота пограничного слоя в метрах
    """
    if hours_since_sunrise <= 0:
        return 100  # Ночной остаточный слой, инертный

    # Базовая высота растёт как корень из времени (турбулентная диффузия)
    base = min(2000, 100 + 600 * math.sqrt(hours_since_sunrise))

    # Широта: низкая широта → сильнее конвекция (быстрее рост)
    lat_factor = max(0.5, 1.0 - abs(lat) / 90 * 0.5)

    # Облачность: облака блокируют солнце → слабее конвекция
    cloud_factor = max(0.3, 1.0 - cloud_cover_pct / 100 * 0.7)

    return int(base * lat_factor * cloud_factor)

def compute_confidence(model_spread, factors, metar_age_min, has_metar):
    return compute_forecast_confidence(model_spread, factors, metar_age_min, has_metar)

def _round_forecast_value(value):
    if value is None:
        return None
    try:
        return round(float(value), 1)
    except Exception:
        return None

def set_forecast_decision(
    icao,
    final_max,
    confidence=None,
    source=None,
    locked=False,
    factors=None,
    safety_audit=None,
    raw_forecast=None,
    model_ref=None,
    weather_risks=None,
):
    """Сохраняет единый финальный прогноз, который должны использовать все блоки."""
    st = state[icao]
    final_value = _round_forecast_value(final_max)
    if final_value is None:
        return None

    safety_audit = safety_audit or st.get("last_safety_audit") or {}
    if confidence is None:
        confidence = st.get("confidence")
    if confidence is None and safety_audit.get("confidence") is not None:
        confidence = safety_audit.get("confidence")

    confidence_value = None
    if confidence is not None:
        try:
            confidence_value = float(confidence)
        except Exception:
            confidence_value = None

    decision = {
        "final_max": final_value,
        "confidence": confidence_value,
        "source": source or "unknown",
        "locked": bool(locked),
        "raw_forecast": _round_forecast_value(raw_forecast),
        "model_ref": _round_forecast_value(model_ref),
        "safety_status": safety_audit.get("status"),
        "safety_priority": int(safety_audit.get("max_priority") or 0),
        "weather_risks": weather_risks or [],
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    st["forecast_decision"] = decision
    st["last_display_forecast"] = final_value
    if confidence_value is not None:
        st["confidence"] = confidence_value
    if factors is not None:
        st["last_factors"] = factors
    if safety_audit:
        st["last_safety_audit"] = safety_audit
    return decision

def get_forecast_decision(icao, allow_fallback=True):
    """Возвращает единый прогноз или безопасный fallback для старых путей кода."""
    st = state.get(icao, {})
    decision = st.get("forecast_decision")
    if decision and decision.get("final_max") is not None:
        return decision
    if not allow_fallback:
        return None

    fallback_values = []
    fallback_source = None
    for field in ("last_display_forecast", "predicted_max", "model_max_avg", "day_max"):
        value = _round_forecast_value(st.get(field))
        if value is not None:
            fallback_values.append(value)
            if fallback_source is None:
                fallback_source = field
    if fallback_values:
        value = max(fallback_values)
        return {
            "final_max": value,
            "confidence": st.get("confidence"),
            "source": f"fallback:{fallback_source}",
            "locked": fallback_source == "day_max",
            "raw_forecast": _round_forecast_value(st.get("predicted_max")),
            "model_ref": _round_forecast_value(st.get("model_max_avg")),
            "safety_status": (st.get("last_safety_audit") or {}).get("status"),
            "safety_priority": int((st.get("last_safety_audit") or {}).get("max_priority") or 0),
            "weather_risks": [],
            "updated_at_utc": None,
        }
    return None

def get_forecast_value(icao, allow_fallback=True):
    decision = get_forecast_decision(icao, allow_fallback=allow_fallback)
    if not decision:
        return None
    return decision.get("final_max")

def invalidate_forecast_decision(icao):
    st = state[icao]
    st["forecast_decision"] = None
    st["last_display_forecast"] = None
    st["predicted_max"] = None

def _get_trading_context(icao):
    cfg = STATIONS[icao]
    st = state[icao]

    dm = st.get("day_max")
    d = st.get("last_metar") or {}
    cur_temp, _ = get_temp(d) if d else (None, None)
    if st.get("wu_temp") is not None:
        cur_temp = float(st["wu_temp"])
    model_avg = st.get("model_max_avg")

    now_utc = datetime.now(timezone.utc)
    local_now = now_utc + timedelta(hours=cfg["utc_offset"])
    peak_h = cfg.get("peak_local", 14)
    hours_to_peak = max(0.0, peak_h - (local_now.hour + local_now.minute / 60.0))
    past_peak = local_now.hour >= peak_h + 1

    factors = st.get("last_factors", {}) or {}
    decision = get_forecast_decision(icao)
    predicted = decision.get("final_max") if decision else st.get("predicted_max")
    if d and cur_temp is not None and st.get("forecast_decision") is None:
        try:
            if d.get("dewpoint_c_precise") is not None and d.get("temp_c_precise") is not None:
                spread = round(d["temp_c_precise"] - d["dewpoint_c_precise"], 1)
            elif d.get("temp_c") is not None and d.get("dewpoint_c") is not None:
                spread = d["temp_c"] - d["dewpoint_c"]
            else:
                spread = None
            taf = parse_taf(st.get("last_taf_raw", ""), icao) if st.get("last_taf_raw") else {}
            predicted, factors = predict_max(
                icao,
                cur_temp,
                d.get("wind_dir"),
                d.get("wind_kt"),
                spread,
                d.get("phenomena", []),
                taf.get("tx"),
                d.get("visibility_m"),
            )
            hours_to_peak = float(factors.get("hrs_left", hours_to_peak))
            past_peak = bool(factors.get("past_peak", past_peak))
            safety_audit = audit_forecast_safety(
                icao=icao,
                current_temp=cur_temp,
                day_max=dm,
                forecast=predicted,
                model_ref=model_avg,
                model_range=st.get("model_max_range"),
                hours_to_peak=hours_to_peak,
                past_peak=past_peak,
                confidence=st.get("confidence") or 62,
                factors=factors,
                metar_age_min=st.get("metar_age_min"),
                day_max_local_hour=st.get("day_max_hour_local"),
                day_max_time_unknown=st.get("day_max_time_unknown", False),
            )
            if safety_audit.get("adjusted_forecast") is not None:
                predicted = safety_audit["adjusted_forecast"]
            st["last_safety_audit"] = safety_audit
            if st.get("forecast_decision") is None and predicted is not None:
                set_forecast_decision(
                    icao,
                    predicted,
                    confidence=safety_audit.get("confidence") or st.get("confidence"),
                    source="trading_context",
                    locked=bool(factors.get("peak_locked", False)),
                    factors=factors,
                    safety_audit=safety_audit,
                    raw_forecast=predicted,
                    model_ref=model_avg,
                )
                decision = get_forecast_decision(icao)
        except Exception as e:
            print(f"  ⚠️ trading context fallback {icao}: {e}")

    if factors:
        hours_to_peak = float(factors.get("hrs_left", hours_to_peak))
        past_peak = bool(factors.get("past_peak", past_peak))

    if past_peak and dm is not None:
        best = dm
        locked = True
    elif dm is not None and predicted is not None:
        best = max(dm, predicted)
        locked = bool(factors.get("peak_locked", False))
    elif predicted is not None:
        best = predicted
        locked = bool(factors.get("peak_locked", False))
    elif dm is not None and model_avg is not None:
        best = max(dm, model_avg)
        locked = False
    elif model_avg is not None:
        best = model_avg
        locked = False
    elif cur_temp is not None:
        best = cur_temp + hours_to_peak * 0.25
        locked = False
    else:
        return None

    model_range = st.get("model_max_range")
    model_spread = (model_range[1] - model_range[0]) if model_range else None
    confidence = st.get("confidence")
    if decision and decision.get("confidence") is not None:
        confidence = decision.get("confidence")
    if confidence is None:
        confidence = 70 if locked else 62
    safety_audit = st.get("last_safety_audit") or {}
    if safety_audit.get("confidence") is not None:
        confidence = min(float(confidence), float(safety_audit["confidence"]))

    return {
        "best": float(best),
        "locked": locked,
        "hours_to_peak": hours_to_peak,
        "model_spread": model_spread,
        "confidence": confidence,
        "safety_status": safety_audit.get("status"),
        "safety_priority": safety_audit.get("max_priority", 0),
        "current_temp": cur_temp,
        "day_max": dm,
        "model_avg": model_avg,
    }

def compute_market_edge(icao, predicted, confidence):
    """
    Вычисляет арбитражный эдж относительно рыночных котировок.
    Используется для рекомендаций по ставкам.

    Args:
        icao: код аэропорта
        predicted: наш прогноз температуры в °C
        confidence: уверенность в прогнозе (0-100)

    Returns:
        dict с ключами {"threshold", "edge_pct", "action"} или None
    """
    st = state[icao]
    odds = st.get("live_odds", {})
    if not odds or predicted is None:
        return None

    try:
        ctx = _get_trading_context(icao)
        if not ctx:
            return None
        return compute_market_edge_signal(
            live_odds=odds,
            predicted_temp=predicted,
            confidence=confidence,
            model_spread=ctx["model_spread"],
            hours_to_peak=ctx["hours_to_peak"],
            locked=ctx["locked"],
        )
    except Exception:
        pass

    return None


def _signal_snapshot_rank(snapshot):
    if not snapshot:
        return (0, 0.0, 0.0)
    decision_priority = {
        "BUY": 4,
        "REDUCE": 3,
        "WAIT": 2,
        "NO_TRADE": 1,
    }
    return (
        decision_priority.get(snapshot.get("decision"), 0),
        abs(float(snapshot.get("edge_pct") or 0.0)),
        float(snapshot.get("decision_score") or 0.0),
    )


def _append_decision_timeline(icao, snapshot):
    st = state[icao]
    timeline = st.setdefault("decision_timeline", [])
    boundary_info = st.get("last_boundary_risk_info") or {}
    entry = {
        "timestamp_utc": snapshot.get("timestamp_utc"),
        "source": snapshot.get("source"),
        "predicted_max": snapshot.get("predicted_max"),
        "current_temp": snapshot.get("current_temp"),
        "day_max": st.get("day_max"),
        "decision": snapshot.get("decision"),
        "decision_reason": snapshot.get("decision_reason"),
        "contract_label": snapshot.get("contract_label"),
        "edge_pct": snapshot.get("edge_pct"),
        "boundary_risk_status": boundary_info.get("status"),
        "boundary_risk_summary": boundary_info.get("summary"),
    }

    last = timeline[-1] if timeline else None
    changed = (
        last is None
        or last.get("decision") != entry["decision"]
        or last.get("contract_label") != entry["contract_label"]
        or last.get("boundary_risk_status") != entry["boundary_risk_status"]
        or abs(float(last.get("predicted_max") or 0.0) - float(entry.get("predicted_max") or 0.0)) >= 0.5
    )
    if changed:
        timeline.append(entry)
        del timeline[:-40]


def refresh_trade_snapshot(icao, source="runtime", nearby=None, forecast_override=None):
    st = state[icao]
    d = st.get("last_metar")
    predicted = forecast_override
    if predicted is None:
        predicted = get_forecast_value(icao)
    decision = get_forecast_decision(icao)
    confidence = (decision or {}).get("confidence")
    if confidence is None:
        confidence = st.get("confidence")
    if not d or predicted is None or confidence is None:
        return None

    temp, _ = get_temp(d)
    wu_temp = st.get("wu_temp")
    if wu_temp is not None:
        temp = float(wu_temp)
    if temp is None:
        return None

    fh = get_forecast_hour(icao, day=0)
    fd = get_daily_forecast(icao, day=0)
    factors = st.get("last_factors", {})
    pressure_history = st.get("pressure_history", [])
    nearby = nearby or []

    edge_info = compute_market_edge(icao, predicted, confidence)
    ctx = _get_trading_context(icao) or {}
    market_opportunity_info = compute_temperature_market_opportunities(
        live_odds=st.get("live_odds", {}),
        predicted_temp=predicted,
        confidence=confidence,
        model_spread=ctx.get("model_spread"),
        hours_to_peak=ctx.get("hours_to_peak"),
        locked=bool(ctx.get("locked")),
        safety_priority=int((st.get("last_safety_audit") or {}).get("max_priority") or 0),
    )
    anomaly_info = compute_temperature_anomaly(predicted, st.get("hist_stats"))
    consensus_info = compute_station_consensus(
        primary_temp=temp,
        nearby=nearby,
        wu_temp=st.get("wu_temp"),
        pws_temp=st.get("pws_temp"),
    )
    nowcast_info = compute_nowcast_risk(
        fh=fh,
        fd=fd,
        pressure_history=pressure_history,
        temp_history=st.get("temp_history", []),
        factors=factors,
        external_obs=st.get("last_wu_obs"),
        station_obs={
            "temp": temp,
            "sky": d.get("sky"),
            "phenomena": d.get("phenomena"),
            "wind_dir": d.get("wind_dir"),
            "wind_kt": d.get("wind_kt"),
        },
        wind_history=st.get("wind_history", []),
    )
    airport_live_info = summarize_airport_live_status(
        metar_age_min=st.get("metar_age_min"),
        temp_history=st.get("temp_history", []),
        consensus_info=consensus_info,
        wu_temp=st.get("wu_temp"),
        metar_temp=d.get("temp_c_precise") if d.get("temp_c_precise") is not None else d.get("temp_c"),
    )
    upstream_info = analyze_upstream_metar(
        airport_lat=STATIONS[icao]["lat"],
        airport_lon=STATIONS[icao]["lon"],
        airport_temp=temp,
        wind_dir=d.get("wind_dir"),
        wind_kt=d.get("wind_kt"),
        nearby=nearby,
    )
    boundary_risk_info = compute_late_day_boundary_risk(
        predicted_temp=predicted,
        current_temp=temp,
        day_max=st.get("day_max"),
        hours_to_peak=ctx.get("hours_to_peak"),
        confidence=confidence,
        factors=factors,
        edge_info=edge_info,
    )
    regime_info = compute_weather_regime(
        icao=icao,
        predicted_max=predicted,
        current_temp=temp,
        confidence=confidence,
        hours_to_peak=ctx.get("hours_to_peak"),
        factors=factors,
        consensus_info=consensus_info,
        nowcast_info=nowcast_info,
        boundary_risk_info=boundary_risk_info,
    )
    early_warning_info = compute_early_warning(
        hours_to_peak=ctx.get("hours_to_peak"),
        past_peak=bool(factors.get("past_peak")),
        factors=factors,
        nowcast_info=nowcast_info,
        consensus_info=consensus_info,
        airport_live_info=airport_live_info,
        upstream_info=upstream_info,
    )
    decision_info = compute_trade_decision(
        edge_info=edge_info,
        confidence=confidence,
        anomaly_info=anomaly_info,
        consensus_info=consensus_info,
        nowcast_info=nowcast_info,
        factors=factors,
        boundary_risk_info=boundary_risk_info,
    )
    safety_info = st.get("last_safety_audit") or {}
    if int(safety_info.get("max_priority") or 0) >= 3:
        decision_info = {
            "decision": "NO_TRADE",
            "reason": "страховочная проверка нашла красный флаг в прогнозе",
            "score": 0.0,
        }

    st["last_edge_info"] = edge_info
    st["last_market_opportunity_info"] = market_opportunity_info
    st["last_decision_info"] = decision_info
    st["last_anomaly_info"] = anomaly_info
    st["last_consensus_info"] = consensus_info
    st["last_nowcast_info"] = nowcast_info
    st["last_boundary_risk_info"] = boundary_risk_info
    st["last_regime_info"] = regime_info
    st["last_early_warning_info"] = early_warning_info
    st["last_upstream_info"] = upstream_info

    snapshot = {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%H:%M"),
        "source": source,
        "predicted_max": round(float(predicted), 1),
        "current_temp": round(float(temp), 1),
        "confidence": int(round(float(confidence))),
        "decision": decision_info.get("decision"),
        "decision_reason": decision_info.get("reason"),
        "decision_score": round(float(decision_info.get("score") or 0.0), 2),
        "edge_pct": round(float((edge_info or {}).get("edge_pct") or 0.0), 3),
        "contract_label": (edge_info or {}).get("contract_label"),
        "boundary_margin": (edge_info or {}).get("boundary_margin"),
        "market_opportunities": market_opportunity_info.get("items", [])[:3],
        "anomaly_rarity": (anomaly_info or {}).get("rarity"),
        "consensus_status": (consensus_info or {}).get("status"),
        "nowcast_status": (nowcast_info or {}).get("status"),
        "boundary_risk_status": (boundary_risk_info or {}).get("status"),
        "safety_status": safety_info.get("status"),
        "safety_priority": int(safety_info.get("max_priority") or 0),
    }

    st["last_signal_snapshot"] = snapshot
    if _signal_snapshot_rank(snapshot) >= _signal_snapshot_rank(st.get("best_signal_snapshot")):
        st["best_signal_snapshot"] = snapshot
    _append_decision_timeline(icao, snapshot)
    try:
        export_trade_feed(STATIONS, state)
    except Exception:
        pass

    return snapshot

# АСТРОНОМИЧЕСКИЙ РАСЧЕТ ПИКА СОЛНЦА
# ─────────────────────────────────────────────────────────

def calc_solar_noon(lat, lon, utc_offset_static, tz_name=None):
    """
    Рассчитывает местное время солнечного полудня (пик солнца).
    Использует уравнение времени и поправку на долготу.
    Автоматически учитывает DST если доступно.

    Args:
        lat: широта (градусы)
        lon: долгота (градусы, отрицательная = запад)
        utc_offset_static: статическое смещение от UTC (fallback если нет tzname)
        tz_name: имя часового пояса для DST детекции (например "Europe/London")

    Returns:
        float: локальное время в часах (12.5 = 12:30)
    """
    now_utc = datetime.now(timezone.utc)
    day_of_year = now_utc.timetuple().tm_yday

    # ── АВТОДЕТЕКЦИЯ DST ──────────────────────────────────────
    actual_utc_offset = utc_offset_static  # fallback
    if tz_name:
        try:
            import pytz
            tz = pytz.timezone(tz_name)
            now_local = now_utc.astimezone(tz)
            # Получаем активный UTC offset (с учётом DST)
            actual_utc_offset = now_local.utcoffset().total_seconds() / 3600
        except:
            # Если pytz недоступен, используем встроенный механизм
            try:
                # Попробуем создать локальное время в нужном часовом поясе через strptime + strftime
                # Это неточно но лучше чем ничего
                actual_utc_offset = utc_offset_static
            except:
                pass

    # Уравнение времени (в минутах) - параболическое приближение
    # Это учитывает эллиптичность орбиты Земли и наклон оси
    b = 360 * (day_of_year - 1) / 365.25
    b_rad = math.radians(b)
    eot = 229.18 * (0.000075 + 0.001868*math.cos(b_rad) -
                     0.032077*math.sin(b_rad) -
                     0.014615*math.cos(2*b_rad) -
                     0.040849*math.sin(2*b_rad))

    # Поправка на долготу (в минутах)
    # Стандартный меридиан зависит от UTC offset (с DST)
    standard_meridian = actual_utc_offset * 15  # 15° на час
    longitude_correction = 4 * (standard_meridian - lon)  # 4 мин на 1 градус

    # Истинное солнечное полудение (в минутах от полуночи)
    solar_noon_minutes = 12*60 + eot + longitude_correction

    # Конвертируем в часы (0-24)
    solar_noon_hours = solar_noon_minutes / 60
    if solar_noon_hours < 0:
        solar_noon_hours += 24
    elif solar_noon_hours >= 24:
        solar_noon_hours -= 24

    return solar_noon_hours

# Явления погоды в TAF (порядок важен — длинные коды проверяем первыми)
_TAF_PHENOM = [
    ("TSRA", "гроза с дождём"), ("TSSN", "гроза со снегом"), ("TSGS", "гроза с градом"),
    ("TS",   "гроза"),
    ("+RA",  "сильный дождь"),  ("-RA",  "слабый дождь"),
    ("+SN",  "сильный снег"),   ("-SN",  "слабый снег"),
    ("SHRA", "ливень"),         ("SHSN", "снегопад"),
    ("FZRA", "ледяной дождь"),  ("RASN", "снег с дождём"),
    ("RA",   "дождь"),          ("SN",   "снег"),
    ("DZ",   "морось"),         ("GR",   "град"),
    ("FG",   "туман"),
]

def parse_taf(raw, icao):
    cfg = STATIONS.get(icao, {})
    local_now = datetime.now(timezone.utc) + timedelta(hours=cfg.get("utc_offset", 0))
    target_day = local_now.day
    parsed = project_parse_taf(raw, today_utc_day=target_day)
    m = re.search(r'TX(-?\d+)/(\d{2})(\d{2})Z', raw or "")
    if m and "tx" not in parsed:
        tx_day = int(m.group(2))
        print(f"  [TAF] TX={m.group(1)}°C пропущен — день {tx_day} != локальный день {target_day}")
    return parsed

def parse_taf_precip_probability(raw):
    return project_parse_taf_precip_probability(raw)

def parse_taf_tomorrow(raw, tomorrow_day):
    """
    Извлекает из TAF данные для завтрашнего дня (UTC).
    tomorrow_day: int, день месяца UTC.
    Возвращает dict: tx, tn, phenomena (list[str]), wind_groups (list[str])
    """
    if not raw:
        return {}

    # Нормализуем многострочный TAF: склеиваем строки-продолжения
    text = re.sub(r'\n\s+', ' ', raw).strip()

    result = {}
    day2 = f"{tomorrow_day:02d}"

    # TX/TN для нужного дня
    m = re.search(r'TX(-?\d+)/(' + day2 + r'\d{2})Z', text)
    if m:
        result["tx"] = int(m.group(1))
        result["tx_hour_utc"] = int(m.group(2)[-2:])
    m = re.search(r'TN(-?\d+)/(' + day2 + r'\d{2})Z', text)
    if m:
        result["tn"] = int(m.group(1))
        result["tn_hour_utc"] = int(m.group(2)[-2:])

    # Разбиваем на группы по маркерам
    parts = re.split(r'((?:BECMG|TEMPO)\s+\d{4}/\d{4}|FM\d{6})', text)

    # Заголовок TAF даёт базовый период
    header_m = re.search(r'TAF\s+\w+\s+\d{6}Z\s+(\d{2})(\d{2})/(\d{2})(\d{2})', text)

    groups = []  # (type, from_day, from_hour, to_day, to_hour, content)
    if header_m:
        hfd, hfh = int(header_m.group(1)), int(header_m.group(2))
        htd, hth = int(header_m.group(3)), int(header_m.group(4))
        groups.append(("BASE", hfd, hfh, htd, hth, parts[0] if parts else ""))

    i = 1
    while i + 1 < len(parts):
        marker, content = parts[i], parts[i + 1]
        fm_m  = re.match(r'FM(\d{2})(\d{2})\d{2}', marker)
        bt_m  = re.match(r'(BECMG|TEMPO)\s+(\d{2})(\d{2})/(\d{2})(\d{2})', marker)
        if fm_m:
            fd2 = int(fm_m.group(1)); fh2 = int(fm_m.group(2))
            td2 = htd if header_m else fd2; th2 = hth if header_m else 0
            groups.append(("FM", fd2, fh2, td2, th2, content))
        elif bt_m:
            groups.append((bt_m.group(1),
                           int(bt_m.group(2)), int(bt_m.group(3)),
                           int(bt_m.group(4)), int(bt_m.group(5)), content))
        i += 2

    phenom_seen = []
    wind_groups = []

    for gtype, fd2, fh2, td2, th2, gcontent in groups:
        # Группа перекрывается с завтра
        if not (fd2 <= tomorrow_day <= td2):
            continue

        # Явления
        for code, desc in _TAF_PHENOM:
            if re.search(r'(?<![A-Z+\-])' + re.escape(code) + r'(?![A-Z])', gcontent):
                label = f"{gtype}: {desc}"
                if label not in phenom_seen:
                    phenom_seen.append(label)

        # Ветер
        wm = re.search(r'(\d{3}|VRB)(\d{2,3})(G(\d{2,3}))?(KT|MPS)', gcontent)
        if wm:
            spd = int(wm.group(2)); gust = int(wm.group(4)) if wm.group(4) else None
            if wm.group(5) == "MPS":
                spd = round(spd * 1.944)
                if gust: gust = round(gust * 1.944)
            dir_s = wm.group(1)
            dir_i = None if dir_s == "VRB" else int(dir_s) % 360
            dir_arg = "000" if dir_i is None else str(dir_i).zfill(3)
            wind_groups.append(f"{gtype}: {wind_human(dir_arg, spd, gust)}")

    if phenom_seen:
        result["phenomena"] = phenom_seen
    if wind_groups:
        result["wind_groups"] = wind_groups

    return result

def get_temp(d):
    """Возвращает (temp, is_precise). Точная если с decimal знаком."""
    if d.get("temp_c_precise") is not None:
        return d["temp_c_precise"], True
    if d.get("temp_c") is not None:
        return float(d["temp_c"]), False
    return None, False

def _fmt_temp(st):
    """Форматирует температуру из state[icao] как строку. Возвращает '?' если нет данных."""
    d = st.get("last_metar")
    if not d:
        return "?"
    t = d.get("temp_c_precise") or d.get("temp_c")
    return f"{t:.1f}°C" if t is not None else "?"

# ─────────────────────────────────────────────────────────
# AVIATION WEATHER JSON API — основной источник (decimal T)
# ─────────────────────────────────────────────────────────

def fetch_avwx(icao):
    """
    Aviation Weather JSON API — структурированные данные, точное время наблюдения.
    Примечание: LLBG/LTFM/LTAC не пишут decimal T в METAR (только US/Canada ASOS),
    поэтому температура всё равно целое число — но время/ветер/облачность точнее.
    """
    url = STATIONS[icao]["avwx_url"]
    raw = fetch(url)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, list) or not data:
            return None
        obs = data[0]

        # Строим структуру совместимую с parse_metar
        d = {
            "raw":               obs.get("rawOb", ""),
            "icao":              icao,
            "time_utc":          None,
            "obs_age_min":       None,
            "temp_c":            None,
            "temp_c_precise":    None,
            "dewpoint_c":        None,
            "dewpoint_c_precise": None,
            "wind_dir":          None,
            "wind_kt":           None,
            "wind_gust":         None,
            "qnh_hpa":           None,
            "sky":               [],
            "phenomena":         [],
            "cavok":             False,
            "source":            "AviationWX",
        }

        # Decimal температура — главное преимущество этого API
        t  = obs.get("temp")
        td = obs.get("dewp")
        if t is not None:
            d["temp_c_precise"] = float(t)
        if td is not None:
            d["dewpoint_c_precise"] = float(td)

        # Целые (fallback)
        if d["temp_c_precise"] is not None:
            d["temp_c"] = round(d["temp_c_precise"])
        if d["dewpoint_c_precise"] is not None:
            d["dewpoint_c"] = round(d["dewpoint_c_precise"])

        # Ветер
        wdir = obs.get("wdir")
        wspd = obs.get("wspd")
        wgst = obs.get("wgst")
        if wdir is not None and str(wdir) != "VRB":
            d["wind_dir"] = str(int(wdir)).zfill(3)
        elif wdir == "VRB":
            d["wind_dir"] = "VRB"
        if wspd is not None:
            d["wind_kt"] = int(wspd)
        if wgst:
            d["wind_gust"] = int(wgst)

        # Давление
        altim = obs.get("altim")
        if altim:
            d["qnh_hpa"] = round(float(altim) * 33.8639)

        # Время и возраст — используем полный ISO datetime (не HH:MM)
        report_time = obs.get("reportTime") or ""
        if report_time:
            try:
                # "2026-04-02T09:20:00.000Z" → UTC datetime
                report_dt = datetime.fromisoformat(report_time[:19] + "+00:00")
                now       = datetime.now(timezone.utc)
                age_min   = max(0, int((now - report_dt).total_seconds() / 60))
                d["time_utc"]    = f"{report_dt.hour:02d}:{report_dt.minute:02d}Z"
                d["obs_age_min"] = age_min
            except:
                pass

        # Облачность и явления — из raw METAR строки (если есть)
        if d["raw"]:
            parsed_raw = parse_metar(d["raw"], icao)
            d["sky"]        = parsed_raw.get("sky", [])
            d["phenomena"]  = parsed_raw.get("phenomena", [])
            d["cavok"]      = parsed_raw.get("cavok", False)
            # Не перезаписываем decimal T — берём из JSON API
        else:
            # Явления из поля wx
            wx = obs.get("wx", "") or ""
            if wx:
                d["phenomena"] = wx.split()

        return d

    except Exception as e:
        print(f"  [AVWX {icao}] {e}")
        return None

# ─────────────────────────────────────────────────────────
# ИНИЦИАЛИЗАЦИЯ ДНЕВНОГО МАКСИМУМА ПО ИСТОРИИ METAR
# ─────────────────────────────────────────────────────────

def local_date_str(icao):
    """Текущая дата по местному времени станции (YYYY-MM-DD)."""
    from datetime import timedelta
    offset = STATIONS[icao]["utc_offset"]
    return (datetime.now(timezone.utc) + timedelta(hours=offset)).strftime("%Y-%m-%d")

def local_midnight_utc(icao):
    """UTC-время местной полуночи для этой станции (сегодня)."""
    from datetime import timedelta
    offset  = STATIONS[icao]["utc_offset"]
    local_now = datetime.now(timezone.utc) + timedelta(hours=offset)
    local_midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_midnight - timedelta(hours=offset)   # назад в UTC

def init_day_max(icao):
    """
    Загружаем историю METAR ТОЛЬКО с момента местной полуночи СЕГОДНЯ (00:00 по местному).
    Исключаем вчерашние данные. Восстанавливаем реальный дневной MAX при старте бота.
    """
    cfg = STATIONS[icao]

    # Локальное время СЕГОДНЯ
    local_now = datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])
    local_today = local_now.strftime("%Y-%m-%d")

    # Полночь СЕГОДНЯ по местному (naïve datetime) → конвертируем в UTC
    # Формула: UTC_time = local_time - UTC_offset
    # Пример UTC+3: 00:00 - 3ч = 21:00 UTC (вчера) ✓
    # Пример UTC-5: 00:00 - (-5ч) = 05:00 UTC (сегодня) ✓
    local_midnight = datetime.fromisoformat(f"{local_today}T00:00:00")
    midnight_utc = (local_midnight - timedelta(hours=cfg["utc_offset"])).replace(tzinfo=timezone.utc)

    # Сколько часов прошло с полуночи (плюс запас в 1 час на округления)
    hours_since = int((datetime.now(timezone.utc) - midnight_utc).total_seconds() / 3600) + 1

    url = f"https://aviationweather.gov/api/data/metar?ids={icao}&format=json&hours={hours_since}"
    raw = fetch(url)
    if not raw:
        return

    try:
        data = json.loads(raw)
        day_max = None
        day_max_time_local = None
        day_max_hour_local = None

        for obs in data:
            rt = obs.get("reportTime", "")
            t  = obs.get("temp")
            if t is None:
                continue

            # Строгая фильтрация: только СЕГОДНЯШНИЕ METAR-ы (по локальной дате)
            try:
                obs_utc = datetime.fromisoformat(rt[:19] + "+00:00")
                obs_local = obs_utc + timedelta(hours=cfg["utc_offset"])
                obs_date = obs_local.strftime("%Y-%m-%d")

                # Пропускаем если это вчерашний день
                if obs_date != local_today:
                    continue

            except:
                continue

            t = float(t)
            if day_max is None or t > day_max:
                day_max = t
                day_max_time_local = obs_local.strftime("%H:%M")
                day_max_hour_local = obs_local.hour + obs_local.minute / 60

        if day_max is not None:
            state[icao]["day_max"] = day_max
            state[icao]["day_max_time_local"] = day_max_time_local
            state[icao]["day_max_hour_local"] = day_max_hour_local
            state[icao]["day_max_time_unknown"] = False
            time_note = f" в {day_max_time_local}" if day_max_time_local else ""
            print(f"  📈 {icao} дневной MAX (с 00:00 местн. на {local_today}): {day_max:.1f}°C{time_note}")
        else:
            print(f"  ⏳ {icao} нет данных METAR на {local_today} (только только начался день?)")

        # Сверяемся с сохранённым day_state — WU или предыдущий рестарт мог видеть больше
        saved = _saved_day_state.get(icao)
        if saved and saved.get("date") == local_today:
            saved_max = saved.get("day_max")
            if saved_max is not None:
                current = state[icao].get("day_max") or 0
                if saved_max > current:
                    state[icao]["day_max"] = saved_max
                    state[icao]["day_max_time_local"] = saved.get("day_max_time_local")
                    state[icao]["day_max_hour_local"] = saved.get("day_max_hour_local")
                    state[icao]["day_max_time_unknown"] = saved.get("day_max_hour_local") is None
                    saved_time = saved.get("day_max_time_local")
                    time_note = f" в {saved_time}" if saved_time else ""
                    print(f"  📈 {icao} восстановлен пиковый MAX из day_state: {saved_max:.1f}°C{time_note}")

    except Exception as e:
        print(f"  [init_day_max {icao}] {e}")

_saved_day_state = load_day_state()

def init_all_day_maxes():
    for icao in STATIONS:
        init_day_max(icao)
    # Устанавливаем day_state_date и сразу сохраняем текущий day_max
    for icao in STATIONS:
        cfg = STATIONS[icao]
        offset = cfg["utc_offset"]
        local_today = (datetime.now(timezone.utc) + timedelta(hours=offset)).strftime("%Y-%m-%d")
        state[icao]["day_state_date"] = local_today
    save_day_state()  # сохраняем текущее состояние сразу после инициализации

# ─────────────────────────────────────────────────────────
# GOOGLE WEATHERNEXT 2
# ─────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────
# ЗАГРУЗКА MULTI-MODEL ПРОГНОЗА (GFS + ECMWF + ICON)
# ─────────────────────────────────────────────────────────

def _load_model_once(icao):
    """
    Загружаем прогноз от нескольких NWP моделей.
    Фильтруем max только по дневным часам (07-17 местное время).
    """
    cfg = STATIONS[icao]
    lat, lon = cfg["lat"], cfg["lon"]
    tz  = cfg["tz"]
    utc_offset = cfg["utc_offset"]

    model_maxes    = {}
    model_forecasts = {}

    local_now = datetime.now(timezone.utc) + timedelta(hours=utc_offset)
    today = local_now.strftime('%Y-%m-%d')
    tomorrow = (local_now + timedelta(days=1)).strftime('%Y-%m-%d')
    day_after_tomorrow = (local_now + timedelta(days=2)).strftime('%Y-%m-%d')
    model_maxes_tomorrow = {}
    model_maxes_by_day = {0: {}, 1: {}, 2: {}}

    # Все модели для загрузки: глобальные + региональные для этого города
    regional = []
    if icao == "RJTT":
        regional = ["jma_msm"]
    elif icao == "ZSPD":
        regional = ["cma_grapes_global"]
    all_models = METEO_MODELS + regional

    for model in all_models:
        # forecast_days=3 — покрываем сегодня / завтра / послезавтра по локальной дате станции.
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            f"&hourly=temperature_2m"
            f"&models={model}"
            f"&forecast_days=3"
            f"&timezone={tz}"
        )
        raw = fetch(url)

        if not raw:
            url_fallback = (
                f"https://historical-forecast-api.open-meteo.com/v1/forecast"
                f"?latitude={lat}&longitude={lon}"
                f"&hourly=temperature_2m"
                f"&models={model}"
                f"&start_date={today}&end_date={day_after_tomorrow}"
                f"&timezone={tz}"
            )
            raw = fetch(url_fallback)
            if raw:
                print(f"  ℹ️  {icao}/{model}: использую fallback API")

        if not raw:
            continue
        try:
            data  = json.loads(raw)
            times = data["hourly"]["time"]
            temps = data["hourly"]["temperature_2m"]
            pairs = list(zip(times, temps))
            model_forecasts[model] = pairs

            for day_idx, target_date in enumerate((today, tomorrow, day_after_tomorrow)):
                day_temps = [
                    v for t, v in pairs
                    if v is not None and t[:10] == target_date and 7 <= int(t[11:13]) <= 17
                ]
                if day_temps:
                    model_maxes_by_day[day_idx][model] = max(day_temps)

        except Exception as e:
            print(f"  [model {model} {icao}] {e}")

    model_maxes = dict(model_maxes_by_day.get(0, {}))
    model_maxes_tomorrow = dict(model_maxes_by_day.get(1, {}))
    state[icao]["model_maxes_by_day"] = model_maxes_by_day
    state[icao]["model_maxes_tomorrow"] = model_maxes_tomorrow

    # Региональные модели: JMA MSM для Токио, CMA GRAPES для Шанхая
    regional_models = []
    if icao == "RJTT":
        regional_models = ["jma_msm"]
    elif icao == "ZSPD":
        regional_models = ["cma_grapes_global"]

    for model in regional_models:
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            f"&hourly=temperature_2m"
            f"&models={model}"
            f"&forecast_days=1"
            f"&timezone={tz}"
        )
        raw = fetch(url)
        if not raw:
            print(f"  ⚠️  {icao}/{model}: недоступна")
            continue
        try:
            data  = json.loads(raw)
            times = data["hourly"]["time"]
            temps = data["hourly"]["temperature_2m"]
            pairs = list(zip(times, temps))
            model_forecasts[model] = pairs

            daytime_temps = [v for t, v in pairs if v is not None and 7 <= int(t[11:13]) <= 17]
            if daytime_temps:
                model_maxes[model] = max(daytime_temps)
                print(f"  ✅ {icao}/{model}: MAX={model_maxes[model]:.1f}°C")
        except Exception as e:
            print(f"  [regional model {model} {icao}] {e}")

    state[icao]["model_forecasts"] = model_forecasts
    state[icao]["model_maxes"]     = model_maxes

    if model_maxes:
        vals = list(model_maxes.values())
        gfs   = model_maxes.get("gfs_seamless")
        ecmwf = model_maxes.get("ecmwf_ifs025")
        icon  = model_maxes.get("icon_seamless")
        jma   = model_maxes.get("jma_msm")
        cma   = model_maxes.get("cma_grapes_global")

        # Веса для глобальных моделей
        # Для Токио: JMA MSM приоритетнее ICON (знает регион лучше)
        # Для Шанхая: CMA GRAPES приоритетнее ICON
        weights = []
        weighted_sum = 0.0
        if ecmwf is not None:
            weighted_sum += ecmwf * 0.50; weights.append(0.50)
        if gfs is not None:
            weighted_sum += gfs * 0.20;   weights.append(0.20)
        # Региональные модели имеют вес как ICON или чуть выше
        if jma is not None:
            weighted_sum += jma * 0.15;   weights.append(0.15)
        elif cma is not None:
            weighted_sum += cma * 0.15;   weights.append(0.15)
        elif icon is not None:
            weighted_sum += icon * 0.10;  weights.append(0.10)
        # Если нет ни региональной ни ICON — всё равно добавляем ICON
        if icon is not None and jma is None and cma is None:
            pass  # уже учтён выше
        elif icon is not None and (jma is not None or cma is not None):
            weighted_sum += icon * 0.05;  weights.append(0.05)

        total_w = sum(weights)
        new_avg = round(weighted_sum / total_w, 1) if total_w > 0 else None

        # Алерт: МОДЕЛИ ОБНОВИЛИСЬ И ДАЛИ ОЧЕНЬ ДРУГОЙ РЕЗУЛЬТАТ
        if state[icao]["prev_model_avg"] is not None and new_avg is not None:
            diff = abs(new_avg - state[icao]["prev_model_avg"])
            if diff >= 1.5:
                direction = "выше" if new_avg > state[icao]["prev_model_avg"] else "ниже"
                send_tg(
                    f"📊 <b>{STATIONS[icao]['name']} | МОДЕЛИ ОБНОВИЛИСЬ!</b>\n"
                    f"Было: {state[icao]['prev_model_avg']}°C\n"
                    f"Стало: <b>{new_avg}°C</b> ({direction} на {diff:.1f}°C)\n"
                    f"Рынок может быть переоценён или недооценён!"
                )

        state[icao]["prev_model_avg"]  = new_avg
        state[icao]["model_max_avg"]   = new_avg
        state[icao]["model_max_range"] = (round(min(vals), 1), round(max(vals), 1))
        invalidate_forecast_decision(icao)
        print(f"  📊 {icao} модели: {model_maxes} → avg={new_avg}°C")
    else:
        state[icao]["model_max_avg"]   = None
        state[icao]["model_max_range"] = None

def load_model(icao):
    """Загружает модели с одной немедленной повторной попыткой при полном отказе."""
    _load_model_once(icao)
    if state[icao]["model_max_avg"] is None:
        state[icao]["model_fail_count"] = state[icao].get("model_fail_count", 0) + 1
        if state[icao]["model_fail_count"] <= 3:
            print(f"  ⚠️  {icao} модели не загружены (попытка #{state[icao]['model_fail_count']}), повтор через 10с...")
            time.sleep(10)
            _load_model_once(icao)
        if state[icao]["model_max_avg"] is not None:
            state[icao]["model_fail_count"] = 0   # успешно восстановлено
    else:
        state[icao]["model_fail_count"] = 0       # успех с первой попытки

def load_all_models():
    for icao in STATIONS:
        load_model(icao)

# ─────────────────────────────────────────────────────────
# ПОЛНЫЙ ПРОГНОЗ (влажность, UV, радиация, облачность, осадки)
# ─────────────────────────────────────────────────────────

def load_full_forecast(icao):
    """
    Загружаем полный прогноз на сегодня + завтра + послезавтра:
    влажность, UV, солнечная радиация, облачность, осадки, давление,
    точка росы, восход/закат.
    """
    cfg = STATIONS[icao]
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={cfg['lat']}&longitude={cfg['lon']}"
        f"&hourly=temperature_2m,relative_humidity_2m,dew_point_2m,"
        f"precipitation,cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,"
        f"shortwave_radiation,uv_index,surface_pressure,"
        f"wind_speed_10m,wind_direction_10m,"
        f"temperature_850hPa,cape,lifted_index,soil_moisture_0_to_7cm"
        f"&daily=sunrise,sunset,uv_index_max,precipitation_sum,"
        f"precipitation_probability_max,temperature_2m_max,temperature_2m_min"
        f"&forecast_days=3&timezone={cfg['tz']}"
    )
    raw = fetch(url)
    if not raw:
        return
    try:
        state[icao]["forecast_full"] = json.loads(raw)
        invalidate_forecast_decision(icao)
        print(f"  🌤 {icao} полный прогноз загружен")
    except Exception as e:
        print(f"  [forecast {icao}] {e}")

def load_all_forecasts():
    for icao in STATIONS:
        load_full_forecast(icao)


def load_satellite_radiation(icao):
    """Загружает спутниковую радиацию: факт солнечного прогрева у аэропорта."""
    cfg = STATIONS[icao]
    now_utc = datetime.now(timezone.utc)
    local_now = now_utc + timedelta(hours=cfg["utc_offset"])
    # Archive API не принимает дату, которая ещё будущая относительно UTC.
    # Для Tokyo/Shanghai локально уже может быть завтра, пока спутниковый архив
    # физически ещё не выложил этот день.
    api_end_date = min(local_now.date(), now_utc.date())
    start_date = (api_end_date - timedelta(days=1)).strftime("%Y-%m-%d")
    end_date = api_end_date.strftime("%Y-%m-%d")
    hourly_vars = [
        "shortwave_radiation",
        "direct_radiation",
        "diffuse_radiation",
        "terrestrial_radiation",
    ]
    # Clear-sky radiation у Open-Meteo доступна не для всех спутниковых доменов.
    # Для Himawari/Азии оставляем чистый satellite GHI, иначе API может вернуть 400.
    if icao not in ("RJTT", "ZSPD"):
        hourly_vars.insert(1, "shortwave_radiation_clear_sky")
    url = (
        f"https://satellite-api.open-meteo.com/v1/archive"
        f"?latitude={cfg['lat']}&longitude={cfg['lon']}"
        f"&start_date={start_date}&end_date={end_date}"
        f"&hourly={','.join(hourly_vars)}"
        f"&models=satellite_radiation_seamless&timezone={cfg['tz']}"
    )
    raw = fetch(url, timeout=8, retries=1, retry_delay=1)
    if not raw:
        return
    try:
        parsed = json.loads(raw)
        if parsed.get("hourly"):
            state[icao]["satellite_radiation"] = parsed
            print(f"  🛰 {icao} спутниковая радиация загружена")
    except Exception as e:
        print(f"  [satellite {icao}] {e}")


def load_all_satellite_radiation():
    for icao in STATIONS:
        load_satellite_radiation(icao)


def get_satellite_heating_info(icao, local_hour=None, day=0, fallback_fh=None):
    cfg = STATIONS[icao]
    st = state[icao]
    snapshot = get_satellite_radiation_hour(
        st.get("satellite_radiation"),
        cfg["utc_offset"],
        local_hour=local_hour,
        day=day,
    )
    fallback_radiation = (fallback_fh or {}).get("radiation") or (fallback_fh or {}).get("shortwave")
    info = summarize_satellite_heating(snapshot, fallback_radiation=fallback_radiation)
    st["last_satellite_info"] = info
    return info


def get_forecast_at_local_hour(icao, local_hour, day=0):
    return project_get_forecast_at_local_hour(
        state[icao].get("forecast_full"),
        STATIONS[icao]["utc_offset"],
        local_hour,
        day=day,
    )

def get_forecast_hour(icao, day=0):
    return project_get_forecast_hour(
        state[icao].get("forecast_full"),
        STATIONS[icao]["utc_offset"],
        day=day,
    )

def get_daily_forecast(icao, day=0):
    return project_get_daily_forecast(state[icao].get("forecast_full"), day=day)

def format_sunlight_line(fd):
    if not fd:
        return None
    sunrise = fd.get("sunrise")
    sunset = fd.get("sunset")
    solar_peak = fd.get("solar_peak")
    parts = []
    if sunrise:
        parts.append(f"🌅 рассвет {sunrise}")
    if sunset:
        parts.append(f"🌇 закат {sunset}")
    if solar_peak:
        parts.append(f"☀️ пик солнца {solar_peak}")
    if not parts:
        return None
    return " | ".join(parts)


def resolve_station_day_for_user(icao, user_day_shift=0, now_utc=None):
    """
    Преобразует день пользователя в индекс дня для локального времени станции.

    Пример:
    - у пользователя уже "завтра"
    - в Токио это может быть уже "сегодня"
    """
    cfg = STATIONS[icao]
    now_utc = now_utc or datetime.now(timezone.utc)
    station_now = now_utc + timedelta(hours=cfg["utc_offset"])
    user_now = now_utc + timedelta(hours=USER_UTC_OFFSET)
    target_user_date = (user_now + timedelta(days=user_day_shift)).date()
    station_day_index = (target_user_date - station_now.date()).days
    station_target_date = station_now.date() + timedelta(days=station_day_index)
    return {
        "station_now": station_now,
        "user_now": user_now,
        "target_user_date": target_user_date,
        "station_day_index": station_day_index,
        "station_target_date": station_target_date,
        "relation_note": (
            "у города это уже сегодня" if station_day_index == 0 and user_day_shift > 0
            else "у города это ещё завтра" if station_day_index > user_day_shift
            else None
        ),
    }

# ─────────────────────────────────────────────────────────
# ИСТОРИЧЕСКИЕ СТАТИСТИКИ (10 лет) ДЛЯ ТЕКУЩЕЙ ДАТЫ
# ─────────────────────────────────────────────────────────

def load_hist_stats(icao):
    """
    Загружаем исторические данные за ±3 дня от текущей даты за 10 лет.
    Вычисляем средние, std, и корреляции с осадками/ветром.
    """
    from datetime import timedelta
    cfg    = STATIONS[icao]
    now    = datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])
    month  = now.month
    day    = now.day

    years  = []
    maxes  = []
    rainy  = []   # был ли дождь
    winds  = []   # скорость ветра

    for yr in range(now.year - 10, now.year):
        # Берём ±1 день для статистики
        d1 = f"{yr}-{month:02d}-{max(1,day-1):02d}"
        d2 = f"{yr}-{month:02d}-{min(28,day+1):02d}"
        url = (
            f"https://archive-api.open-meteo.com/v1/archive"
            f"?latitude={cfg['lat']}&longitude={cfg['lon']}"
            f"&start_date={d1}&end_date={d2}"
            f"&daily=temperature_2m_max,precipitation_sum,wind_speed_10m_max"
            f"&timezone={cfg['tz']}"
        )
        raw = fetch(url)
        if not raw:
            continue
        try:
            data  = json.loads(raw)
            dates = data["daily"]["time"]
            tmaxs = data["daily"]["temperature_2m_max"]
            precs = data["daily"]["precipitation_sum"]
            wspds = data["daily"]["wind_speed_10m_max"]
            # Берём точную дату
            exact = f"{yr}-{month:02d}-{day:02d}"
            for i, dt in enumerate(dates):
                if dt == exact and tmaxs[i] is not None:
                    years.append(yr)
                    maxes.append(tmaxs[i])
                    rainy.append((precs[i] or 0) > 1.0)
                    winds.append(wspds[i] or 0)
        except:
            continue

    if not maxes:
        return

    import statistics
    dry_maxes  = [m for m, r in zip(maxes, rainy) if not r]
    rain_maxes = [m for m, r in zip(maxes, rainy) if r]

    state[icao]["hist_stats"] = {
        "years":      years,
        "maxes":      maxes,
        "mean":       round(statistics.mean(maxes), 1),
        "std":        round(statistics.stdev(maxes), 1) if len(maxes) > 1 else 0,
        "min":        round(min(maxes), 1),
        "max":        round(max(maxes), 1),
        "dry_mean":   round(statistics.mean(dry_maxes), 1) if dry_maxes else None,
        "rain_mean":  round(statistics.mean(rain_maxes), 1) if rain_maxes else None,
        "n_rainy":    sum(rainy),
        "n_dry":      len(maxes) - sum(rainy),
    }
    s = state[icao]["hist_stats"]
    print(f"  📅 {icao} история {month}/{day}: "
          f"mean={s['mean']}°C ±{s['std']}°C "
          f"(сухо={s['dry_mean']}°C, дождь={s['rain_mean']}°C)")

def load_all_hist_stats():
    for icao in STATIONS:
        load_hist_stats(icao)

# ─────────────────────────────────────────────────────────
# БЛИЖНИЕ МЕТЕОСТАНЦИИ (Задание №2)
# ─────────────────────────────────────────────────────────

def haversine_km(lat1, lon1, lat2, lon2):
    import math
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    return R * 2 * math.asin(math.sqrt(a))

def fetch_nearby_for_icao(icao):
    """Ищем ближние METAR-станции в радиусе ~0.6° от аэропорта."""
    now_ts = time.time()
    with _api_cache_lock:
        cached = _nearby_cache.get(icao)
        if cached and (now_ts - cached["ts"] <= NEARBY_CACHE_TTL_SEC):
            return cached["data"]

    cfg = STATIONS[icao]
    lat, lon = cfg["lat"], cfg["lon"]
    r = 0.6
    url = (
        f"https://aviationweather.gov/api/data/metar"
        f"?bbox={lat-r},{lon-r},{lat+r},{lon+r}"
        f"&format=json&hours=1"
    )
    # Интерактивный запрос из карточки: держим короткий timeout, чтобы не подвешивать UX.
    raw = fetch(url, timeout=2.5, retries=0, retry_delay=0)
    if not raw:
        if cached and (now_ts - cached["ts"] <= STALE_CACHE_MAX_AGE_SEC):
            return cached["data"]
        return []
    try:
        data = json.loads(raw)
        # Дедупликация: только последнее наблюдение на станцию
        latest = {}
        for obs in data:
            sid = obs.get("icaoId") or ""
            rt  = obs.get("reportTime", "")
            if sid and (sid not in latest or rt > latest[sid].get("reportTime", "")):
                latest[sid] = obs
        results = []
        airport_t = None
        if state[icao].get("last_metar"):
            airport_t, _ = get_temp(state[icao]["last_metar"])
        for sid, obs in latest.items():
            if sid == icao:
                continue
            t    = obs.get("temp")
            slat = obs.get("lat")
            slon = obs.get("lon")
            elev = obs.get("elev")
            name = obs.get("name", "")
            if t is None or slat is None or slon is None:
                continue
            t       = float(t)
            dist_km = haversine_km(lat, lon, float(slat), float(slon))
            diff    = round(t - airport_t, 1) if airport_t is not None else None
            results.append({
                "icao": sid, "name": name, "temp": t,
                "lat": float(slat), "lon": float(slon),
                "dist_km": dist_km, "diff": diff, "elev": elev,
                "raw": obs.get("rawOb") or obs.get("raw") or "",
            })
        sorted_results = sorted(results, key=lambda x: x["dist_km"])
        with _api_cache_lock:
            _nearby_cache[icao] = {"ts": now_ts, "data": sorted_results}
        return sorted_results
    except Exception as e:
        print(f"  [nearby {icao}] {e}")
        if cached and (now_ts - cached["ts"] <= STALE_CACHE_MAX_AGE_SEC):
            return cached["data"]
        return []

def _start_background_nearby_refresh(icao):
    with _api_cache_lock:
        if icao in _nearby_refresh_inflight:
            return
        _nearby_refresh_inflight.add(icao)

    def worker():
        try:
            fetch_nearby_for_icao(icao)
        finally:
            with _api_cache_lock:
                _nearby_refresh_inflight.discard(icao)

    threading.Thread(target=worker, daemon=True).start()

def get_nearby_for_card(icao):
    """
    Быстрый путь для Telegram-карточки: отдаём кэш сразу, сеть обновляем в фоне.
    Так внешний AviationWeather не блокирует открытие города.
    """
    now_ts = time.time()
    with _api_cache_lock:
        cached = _nearby_cache.get(icao)
        if cached and (now_ts - cached["ts"] <= STALE_CACHE_MAX_AGE_SEC):
            data = cached["data"]
            should_refresh = now_ts - cached["ts"] > NEARBY_CACHE_TTL_SEC
        else:
            data = []
            should_refresh = True

    if should_refresh:
        _start_background_nearby_refresh(icao)
    return data

def build_nearby_report():
    """Telegram-отчёт о ближних станциях для всех городов."""
    lines = [
        f"📡 <b>БЛИЖНИЕ СТАНЦИИ vs АЭРОПОРТЫ</b>",
        f"📅 {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for icao in STATIONS:
        cfg = STATIONS[icao]
        st  = state[icao]
        d   = st.get("last_metar")
        at  = None
        if d:
            at, _ = get_temp(d)
        at_str = f"{at:.1f}°C" if at is not None else "нет данных"

        lines += [f"\n<b>{cfg['name']} ({icao})</b>", f"🏢 Аэропорт: <b>{at_str}</b>"]

        nearby = fetch_nearby_for_icao(icao)
        if not nearby:
            lines.append("  ⚠️ Ближних станций не найдено")
        else:
            for r in nearby[:6]:
                diff_str = f"{r['diff']:+.1f}°C" if r["diff"] is not None else "?"
                warn     = " 🚨" if r["diff"] is not None and abs(r["diff"]) >= 3 else ""
                elev_str = f" [{r['elev']}м]" if r["elev"] else ""
                name_str = f" {r['name'].split(',')[0]}" if r.get("name") else ""
                lines.append(
                    f"  <code>{r['icao']:8s}</code>{name_str}"
                    f" {r['dist_km']:.0f}км T=<b>{r['temp']:.1f}°C</b>"
                    f" Δ={diff_str}{elev_str}{warn}"
                )
            diffs = [r["diff"] for r in nearby if r["diff"] is not None]
            if diffs:
                avg = sum(diffs) / len(diffs)
                mx  = max(diffs, key=abs)
                lines.append(f"  📊 Среднее Δ: <b>{avg:+.1f}°C</b>  |  Макс Δ: <b>{mx:+.1f}°C</b>")

        lines.append("──────────────────────────────")

    lines += [
        "\n<b>Пояснение:</b> Δ = разница с аэропортом.",
        "🚨 ≥3°C — значительная разница (рельеф/микроклимат).",
    ]
    return "\n".join(lines)

# ─────────────────────────────────────────────────────────
# КОТИРОВКИ POLYMARKET (живые)
# ─────────────────────────────────────────────────────────

def fetch_live_odds(icao, force=False):
    """
    Котировки Polymarket Gamma API.
    Автоматически пробует сегодняшний slug, если рынок пуст — завтрашний.
    """
    now_ts = time.time()
    if not force and now_ts < float(bot_state.get("odds_api_cooldown_until", 0.0)):
        return

    cfg = STATIONS[icao]
    if not cfg.get("polymarket_city"):
        return

    slugs_and_urls = get_polymarket_slug(icao)  # (slug_today, slug_tmrw, url_today, url_tmrw)
    slug_today, slug_tmrw, url_today, url_tmrw = slugs_and_urls

    events = []
    had_network_error = False
    active_url = url_today
    for slug in [slug_today, slug_tmrw]:
        slug_urls = [
            f"https://gamma-api.polymarket.com/events/slug/{slug}",
            f"https://gamma-api.polymarket.com/events?slug={slug}",
        ]
        for url in slug_urls:
            r = fetch(url, timeout=2.5, retries=0, retry_delay=0)
            if not r:
                had_network_error = True
                continue
            parsed_events = _decode_polymarket_events(r)
            if parsed_events and parsed_events[0].get("markets"):
                events = parsed_events
                active_url = "https://polymarket.com/event/" + slug
                break
        if events:
            break

    # Сохраняем актуальный URL для алертов
    state[icao]["polymarket_url"] = active_url

    if not events:
        # Если API лёг — даём ему «остыть», чтобы не плодить таймауты и лаги.
        if had_network_error:
            bot_state["odds_api_cooldown_until"] = now_ts + 120
        print(f"  [odds {icao}] нет активного рынка на сегодня/завтра")
        return
    try:
        odds = _extract_polymarket_odds(events)

        if odds:
            state[icao]["live_odds"]       = odds
            state[icao]["odds_updated_at"] = datetime.now(timezone.utc)
            print(f"  💰 {icao} котировки: {odds}")
        else:
            print(f"  [odds {icao}] нет данных от API")

    except Exception as e:
        print(f"  [odds {icao}] {e}")

def fetch_all_live_odds():
    for icao in STATIONS:
        fetch_live_odds(icao)
        time.sleep(0.5)

def maybe_refresh_odds_in_background(icao, max_age_sec=20 * 60):
    """Не блокирует карточку: устаревшие котировки обновляются отдельным потоком."""
    st = state[icao]
    odds_updated_at = st.get("odds_updated_at")
    has_odds = bool(st.get("live_odds"))
    is_stale = (
        not odds_updated_at
        or (datetime.now(timezone.utc) - odds_updated_at).total_seconds() > max_age_sec
    )
    if has_odds and not is_stale:
        return

    with _api_cache_lock:
        if icao in _odds_refresh_inflight:
            return
        _odds_refresh_inflight.add(icao)

    def worker():
        try:
            fetch_live_odds(icao, force=True)
        finally:
            with _api_cache_lock:
                _odds_refresh_inflight.discard(icao)

    threading.Thread(target=worker, daemon=True).start()

def fetch_pws(icao):
    """Тянет данные с частной PWS станции (Wunderground) если прописана в конфиге."""
    cfg     = STATIONS[icao]
    pws_id  = cfg.get("pws_id")
    api_key = cfg.get("pws_api_key")
    if not pws_id or not api_key:
        return
    url = (f"https://api.weather.com/v2/pws/observations/current"
           f"?stationId={pws_id}&format=json&units=m&apiKey={api_key}")
    raw = fetch(url)
    if not raw:
        return
    try:
        obs = json.loads(raw)["observations"][0]
        t   = obs["metric"]["temp"]
        ts  = obs.get("obsTimeUtc", "")
        state[icao]["pws_temp"]    = float(t)
        state[icao]["pws_time"]    = ts
        print(f"  📡 PWS {pws_id}: {t}°C ({ts[11:16]} UTC)")
    except Exception as e:
        print(f"  [PWS {icao}] {e}")

def fetch_all_pws():
    for icao in STATIONS:
        if STATIONS[icao].get("pws_id"):
            fetch_pws(icao)

def fetch_wu_current(icao):
    """Тянет текущую температуру с Weather Underground (источник резолюции Polymarket)."""
    cfg     = STATIONS[icao]
    loc     = cfg.get("wu_location")
    api_key = cfg.get("wu_api_key")
    if not loc or not api_key:
        return None
    url = f"https://api.weather.com/v1/location/{loc}/observations/current.json?apiKey={api_key}&units=m"
    raw = fetch(url)
    if not raw:
        return None
    try:
        o   = json.loads(raw)["observation"]
        m   = o["metric"]
        ts  = datetime.fromtimestamp(o["obs_time"], tz=timezone.utc).strftime("%H:%M")
        result = {
            "temp":     int(m["temp"]),        # WU даёт целые числа — именно они идут в резолюцию
            "temp_max": m.get("temp_max_24hour"),
            "dewpt":    m.get("dewpt"),
            "rh":       o.get("rh"),
            "pressure": m.get("mslp"),
            "wspd":     m.get("wspd"),
            "wdir":     o.get("wdir"),
            "precip_rate": m.get("precip_rate"),
            "precip_total": m.get("precip_total"),
            "obs_epoch": o.get("obs_time"),
            "time_utc": ts,
        }
        print(f"  🌐 WU {icao}: {result['temp']}°C ({ts} UTC)")
        return result
    except Exception as e:
        print(f"  [WU {icao}] {e}")
        return None

def get_odds(icao):
    """Возвращает словарь котировок. Живые если есть, иначе None."""
    odds = state[icao].get("live_odds", {})
    return odds if odds else None

def odds_age_str(icao):
    """Строка с возрастом котировок."""
    updated = state[icao].get("odds_updated_at")
    if not updated:
        return "котировки не загружены"
    mins = int((datetime.now(timezone.utc) - updated).total_seconds() / 60)
    return f"котировки обновлены {mins} мин назад"

# ─────────────────────────────────────────────────────────
# ПРОГНОЗ ДНЕВНОГО MAX
# ─────────────────────────────────────────────────────────

def predict_max(icao, temp, wind_dir, wind_kt, spread, phenomena, taf_tx, visibility_m=None):
    # ГАРАНТИРОВАННАЯ инициализация всех переменных которые вернёмся в factors
    has_inversion = False
    inversion_penalty = 0.0
    bl_correction = 0.0

    # Сначала рассчитываем время пика (нужно для всех путей)
    cfg         = STATIONS[icao]
    now_utc     = datetime.now(timezone.utc)
    peak_local  = cfg["peak_local"]  # fallback
    utc_offset  = cfg["utc_offset"]
    lat         = cfg["lat"]
    lon         = cfg["lon"]

    # Расчитываем астрономическое время пика солнца (с DST автодетекцией)
    try:
        peak_local_astro = calc_solar_noon(lat, lon, utc_offset, tz_name=cfg["tz"])

        # ── ДИНАМИЧЕСКИЙ THERMAL LAG ────────────────────────────
        # Реальный тепловой лаг зависит от сезона и широты
        # Зима (день короткий): лаг ~0.8-1.2ч, лето (день длинный): лаг ~1.5-2.5ч
        day_of_year = now_utc.timetuple().tm_yday

        # Сезонная функция: минимум зимой (~день 355), максимум летом (~день 172)
        seasonal_factor = 0.5 * (1 + math.cos(2 * math.pi * (day_of_year - 172) / 365.25))
        # seasonal_factor: ~0.0 летом, ~1.0 зимой

        # Базовый лаг: зимой 0.8h, летом 2.0h
        base_lag = 0.8 + 1.2 * (1 - seasonal_factor)

        # Коррекция на широту: более высокая широта имеет больший лаг летом
        # (потому что солнце медленнее двигается на небе)
        lat_factor = 1.0 + 0.3 * abs(lat) / 60  # 0 на экваторе, ~1.3 на 60°
        thermal_lag = base_lag * lat_factor

        peak_local = peak_local_astro + thermal_lag
    except Exception as e:
        # Fallback на статический peak_local если что-то не вычислилось
        print(f"  ⚠️  Ошибка при расчёте солнечного полудня: {e}")
        pass

    now_h       = now_utc.hour + now_utc.minute / 60
    now_local_h = now_h + utc_offset
    if now_local_h >= 24:
        now_local_h -= 24
    hrs_left    = max(0, peak_local - now_local_h)
    past_peak   = now_local_h > peak_local
    hrs_passed  = now_local_h - peak_local if past_peak else 0

    # ── ФЛАГ ДЛЯ ИСПОЛЬЗОВАНИЯ TAF TX (если валиден) ──────────
    model_avg   = state[icao]["model_max_avg"]
    model_range = state[icao]["model_max_range"]
    forecasts   = state[icao]["model_forecasts"]
    fc_now      = get_forecast_hour(icao, day=0)

    use_taf_tx = should_use_taf_tx(
        temp,
        taf_tx,
        model_avg=model_avg,
        hrs_left=hrs_left,
        min_temp_gain=1.0,
        max_model_divergence=2.5,
    )

    # Смещение модели (bias): реальная T vs модельная T сейчас
    model_now = None
    model_now_values = []
    local_model_time = now_utc + timedelta(hours=utc_offset)
    local_model_key = local_model_time.strftime("%Y-%m-%dT%H:00")
    for model_name, pairs in forecasts.items():
        for t, v in pairs:
            if t[:13] == local_model_key[:13] and v is not None:
                model_now_values.append(float(v))
                break
    if model_now_values:
        model_now = sum(model_now_values) / len(model_now_values)

    bias     = (temp - model_now) if (model_now is not None and temp is not None) else 0.0
    if not past_peak and hrs_left > 1.5:
        # METAR is the truth, but one hourly model mismatch must not inflate the whole day.
        bias = max(-2.0, min(float(bias), 1.0))
    base_max = (model_avg + bias) if model_avg is not None else temp

    # ── Обнаруживаем ИНВЕРСИЮ (850hPa теплее чем поверхность) ──
    # Инверсия ограничивает нагрев поверхности (действует как шапка)
    t850_current = None
    try:
        t850_current = fc_now.get("t850")
        if t850_current is not None and temp is not None:
            has_inv, inv_pen = detect_inversion(temp, t850_current)
            if has_inv:
                has_inversion = True
                inversion_penalty = inv_pen
                base_max = max(temp, base_max + inversion_penalty)  # cap, не может быть ниже текущей
    except:
        pass

    # ── Рассчитываем слой перемешивания (boundary layer) ──
    # Высота BL влияет на эффективность нагрева поверхности
    try:
        # Получаем время восхода из дневного прогноза
        daily_forecast = get_daily_forecast(icao, day=0)
        sunrise_str = daily_forecast.get("sunrise", "06:00")
        sunrise_h = float(sunrise_str.split(":")[0]) + float(sunrise_str.split(":")[1]) / 60

        # Часы с момента восхода
        now_h_utc = datetime.now(timezone.utc).hour + datetime.now(timezone.utc).minute / 60
        now_h_local = now_h_utc + utc_offset
        if now_h_local >= 24:
            now_h_local -= 24
        hours_since_sunrise = max(0, now_h_local - sunrise_h)

        # Облачность из прогноза
        cloud_cover = fc_now.get("cloud_cover", 50) or 50

        # Получаем высоту BL
        lat = cfg.get("lat", 55.0)
        bl_m = estimate_boundary_layer_m(hours_since_sunrise, lat, cloud_cover)

        # Применяем коррекцию
        if bl_m < 500:
            bl_correction = 0.3   # неглубокий слой = лучше нагрев
        elif bl_m > 1500:
            bl_correction = -0.2  # глубокий слой = хуже нагрев
        # иначе нейтральный (0.0)

        base_max += bl_correction
    except:
        pass

    # Тип ветра + 850hPa коррекция + холодный ветер (ФАЗА 3)
    t850_peak = None
    if wind_dir and wind_dir != "VRB":
        try:
            fc_peak = get_forecast_at_local_hour(icao, peak_local, day=0)
            t850_peak = fc_peak.get("t850")
        except Exception:
            t850_peak = None

    wind_bonus, wind_label = compute_wind_adjustment(
        wind_dir,
        wind_kt,
        cfg["wind_south_range"],
        cfg["wind_west_range"],
        detect_cold_wind(wind_dir, cfg) if wind_dir and wind_dir != "VRB" else False,
        t850_peak=t850_peak,
    )

    # Получаем расширенный TAF
    taf_full = parse_taf(state[icao].get("last_taf_raw", ""), icao)

    # Применяем градуированный штраф на основе вероятности осадков из TAF
    precip_prob = parse_taf_precip_probability(state[icao].get("last_taf_raw", ""))

    precip_start = taf_full.get("precip_start_utc")
    if not precip_start and state[icao].get("last_taf_raw"):
        m = re.search(r'(?:FM|TEMPO|BECMG)\s*(\d{2})(\d{2})', state[icao].get("last_taf_raw", ""))
        if m:
            val1 = int(m.group(1))
            if 'FM' in state[icao].get("last_taf_raw")[m.start()-2:m.start()]:
                precip_start = (datetime.now(timezone.utc).day, val1)
            else:
                precip_start = (val1, int(m.group(2)))

    rain_penalty, precip_label = describe_precip_penalty(
        bool(phenomena),
        precip_prob,
        precip_start,
        hrs_left,
        now_utc=datetime.now(timezone.utc),
    )

    # TS-штраф (сильнее осадков)
    if taf_full.get("has_thunderstorm"):
        ts_penalty = -3.0
        ts_label = "гроза в TAF"
    else:
        ts_penalty = 0.0
        ts_label = None

    # Штраф за туман/видимость — используем детектор
    fog_type, fog_penalty, fog_desc, fog_morning = detect_fog(
        {"phenomena": state[icao].get("last_metar", {}).get("phenomena", []),
         "visibility_m": visibility_m},
        icao
    )
    visibility_penalty = fog_penalty
    visibility_label   = fog_type

    # ── ИТОГОВЫЙ WEATHER PENALTY ────────────────────────────
    # КРИТИЧНО: если есть TS (гроза), она ВКЛЮЧАЕТ осадки — не суммируем rain + ts!
    # TS penalty (-3.0) > rain penalty (-1.5 или -0.8) — используем только TS
    if taf_full.get("has_thunderstorm"):
        # Гроза: используем TS penalty, НЕ добавляем rain_penalty
        total_weather_penalty = ts_penalty + visibility_penalty
    else:
        # Обычные осадки или ничего
        total_weather_penalty = rain_penalty + ts_penalty + visibility_penalty

    cloud_penalty, cloud_label = compute_cloud_adjustment(
        fc_now.get("cloud_cover"),
        fc_now.get("cloud_low"),
        fc_now.get("cloud_mid"),
        fc_now.get("cloud_high"),
        fc_now.get("shortwave") or fc_now.get("radiation"),
    )
    sea_breeze_risk, sea_breeze_penalty, sea_breeze_label = analyze_sea_breeze(
        icao,
        temp,
        wind_dir,
        wind_kt,
        now_local_h,
        fc_now,
    )
    if not past_peak:
        total_weather_penalty += cloud_penalty + sea_breeze_penalty

    dm = state[icao]["day_max"]
    peak_locked, peak_lock_reason, temp_trend_rate = assess_peak_lock(
        dm,
        temp,
        hrs_left,
        past_peak,
        state[icao].get("temp_history", []),
    )
    growth_info = compute_intraday_growth_bias(
        state[icao].get("temp_history", []),
        hrs_left,
        current_temp=temp,
        day_max=dm,
    )
    growth_bias = 0.0
    if not use_taf_tx and not past_peak and not peak_locked:
        growth_bias = float(growth_info.get("bias") or 0.0)

    temp_growth_sine = None
    if not use_taf_tx and not past_peak:
        # ── КОСИНУСОИДАЛЬНАЯ МОДЕЛЬ НАГРЕВА (ФАЗА 3) ──
        # Получаем времена восхода и заката из дневного прогноза
        daily_forecast = get_daily_forecast(icao, day=0)
        sunrise_str = daily_forecast.get("sunrise", "06:00")  # fallback
        sunset_str  = daily_forecast.get("sunset", "18:00")   # fallback

        try:
            sunrise_h = float(sunrise_str.split(":")[0]) + float(sunrise_str.split(":")[1]) / 60
            sunset_h  = float(sunset_str.split(":")[0]) + float(sunset_str.split(":")[1]) / 60
        except:
            sunrise_h = 6.0
            sunset_h  = 18.0

        # Текущий локальный час
        now_h       = now_utc.hour + now_utc.minute / 60
        now_local_h = now_h + utc_offset
        if now_local_h >= 24:
            now_local_h -= 24

        # Используем синусоидальную модель для расчёта роста температуры
        # Минимум = текущая T, максимум = модельный максимум
        temp_growth_sine = estimate_temp_rise_sine(
            temp,           # текущая = минимум
            base_max + total_weather_penalty,  # прогноз максимума с учётом штрафов
            now_local_h,
            sunrise_h,
            sunset_h,
            peak_local
        )

        temp_growth_sine = cap_temperature_growth(temp, temp_growth_sine, hrs_left)

        # DEBUG: печатаем промежуточные значения
        if icao == "UUWW":  # Debugging Moscow
            candidate = max(
                base_max + wind_bonus + total_weather_penalty,
                temp_growth_sine + wind_bonus + total_weather_penalty
            )
            print(f"\n  🔧 DEBUG {icao} predict_max (ФАЗА 3 синусоидальная модель):")
            print(f"     temp={temp:.1f}, hrs_left={hrs_left:.1f}")
            print(f"     sunrise={sunrise_h:.2f}, peak={peak_local:.2f}, sunset={sunset_h:.2f}")
            print(f"     model_avg={model_avg}, bias={bias:.2f}, base_max={base_max:.1f}")
            print(f"     wind_bonus={wind_bonus:.2f}")
            print(f"     total_weather_penalty={total_weather_penalty:.2f}")
            print(f"     growth_bias={growth_bias:.2f}")
            print(f"     temp_growth_sine={temp_growth_sine:.1f}")
            print(f"     candidate_1 (model)={base_max + wind_bonus + total_weather_penalty + growth_bias:.1f}")
            print(f"     candidate_2 (sine+penalty)={temp_growth_sine + wind_bonus + total_weather_penalty + growth_bias:.1f}")
            print(f"     candidate=max={candidate:.1f}")

    predicted = choose_predicted_max(
        temp,
        dm,
        taf_tx,
        use_taf_tx,
        total_weather_penalty,
        wind_bonus,
        past_peak,
        base_max,
        temp_growth_sine=temp_growth_sine,
        growth_bias=growth_bias,
    )
    clear_upside = {"candidate": None, "bonus": 0.0, "label": None}
    if not use_taf_tx and not past_peak and not peak_locked:
        clear_upside = compute_clear_morning_upside(
            temp,
            dm,
            model_avg,
            hrs_left,
            cloud_cover=fc_now.get("cloud_cover"),
            cloud_low=fc_now.get("cloud_low"),
            shortwave_radiation=fc_now.get("shortwave") or fc_now.get("radiation"),
            precip=fc_now.get("precip"),
            has_phenomena=bool(phenomena),
            wind_kt=wind_kt,
        )
        if clear_upside.get("candidate") is not None:
            predicted = max(float(predicted), float(clear_upside["candidate"]))

    if peak_locked and dm is not None:
        predicted = max(temp, dm)

    # ── Применяем UHI коррекцию (физическая константа) ──
    uhi = cfg.get("uhi_correction", 0.0)
    predicted_with_uhi = predicted + uhi

    # ── Применяем систематический bias коррекцию (из истории) ──
    systematic_bias = state[icao].get("systematic_bias", 0.0)
    predicted_with_bias = predicted_with_uhi + systematic_bias
    floor_ref = temp
    if dm is not None:
        floor_ref = max(float(dm), float(temp))
    predicted_with_bias = max(float(predicted_with_bias), float(floor_ref))

    state[icao]["predicted_max"] = round(predicted_with_bias, 1)

    return round(predicted_with_bias, 1), {
        "bias": bias if not use_taf_tx else 0,
        "model_avg": model_avg if not use_taf_tx else None,
        "model_range": model_range if not use_taf_tx else None,
        "wind_label": "—" if use_taf_tx else wind_label,
        "wind_bonus": 0 if use_taf_tx else wind_bonus,
        "rain_penalty": 0 if use_taf_tx else rain_penalty,
        "precip_label": None if use_taf_tx else precip_label,
        "cloud_penalty": 0 if use_taf_tx else cloud_penalty,
        "cloud_label": None if use_taf_tx else cloud_label,
        "sea_breeze_penalty": 0 if use_taf_tx else sea_breeze_penalty,
        "sea_breeze_risk": None if use_taf_tx else sea_breeze_risk,
        "sea_breeze_label": None if use_taf_tx else sea_breeze_label,
        "ts_penalty": ts_penalty,  # ВСЕГДА показываем критичные штрафы
        "ts_label": ts_label,
        "ts_start_utc": taf_full.get("ts_start_utc"),
        "visibility_penalty": visibility_penalty,  # ВСЕГДА показываем критичные штрафы
        "visibility_label": visibility_label,
        "taf_visibility": taf_full.get("visibility_m"),
        "taf_wind_kt": taf_full.get("wind_kt"),
        "hrs_left": hrs_left, "past_peak": past_peak, "hrs_passed": hrs_passed,
        "peak_locked": peak_locked,
        "peak_lock_reason": peak_lock_reason,
        "temp_trend_rate": temp_trend_rate,
        "growth_bias": 0 if use_taf_tx or past_peak or peak_locked else growth_bias,
        "growth_label": None if use_taf_tx else growth_info.get("label"),
        "growth_trend_rate": growth_info.get("trend_rate"),
        "clear_morning_bonus": clear_upside.get("bonus") if not use_taf_tx else 0.0,
        "clear_morning_label": clear_upside.get("label") if not use_taf_tx else None,
        "taf_tx": taf_tx, "use_taf_tx": use_taf_tx,
        "taf_rejected": taf_tx is not None and not use_taf_tx,
        # НОВЫЕ: инверсия и слой перемешивания
        "has_inversion": has_inversion,
        "inversion_penalty": inversion_penalty,
        "bl_correction": bl_correction,
    }

# ─────────────────────────────────────────────────────────
# ВЫБОР МЕТОДА ПРОГНОЗА (СЕГОДНЯ vs ЗАВТРА)
# ─────────────────────────────────────────────────────────

def select_forecast_method(hours_to_peak, model_avg, trend_forecast, temp_current, icao, past_peak=False, day_max=None, peak_locked=False, peak_lock_reason=None):
    """
    Выбирает между модельным и тренд-прогнозом для СЕГОДНЯ.

    Возвращает:
    {
        "method": "TREND_BASED" или "MODEL_BASED" или "ACTUAL",
        "forecast": выбранное значение,
        "confidence": % уверенности,
        "reasoning": [список причин],
        "model_forecast": model_avg (для справки),
        "trend_forecast": trend_forecast (для справки),
        "model_error": насколько модели ошибаются от текущей T
    }
    """

    # КРИТИЧНО: если пик уже прошел — используем ФАКТИЧЕСКИЙ день_макс (не модели!)
    if (past_peak or peak_locked) and day_max is not None:
        return {
            "method": "ACTUAL_MAX",
            "forecast": day_max,
            "confidence": 100 if past_peak else 95,
            "reasoning": [peak_lock_reason or "Пик уже прошел", f"Фактический максимум дня = {day_max:.1f}°C"],
            "model_forecast": model_avg,
            "trend_forecast": trend_forecast,
            "model_error": None
        }

    if hours_to_peak is None or hours_to_peak > 999:
        # Пик уже прошел или данные нет (fallback)
        if day_max is not None:
            forecast_val = max(
                value for value in (day_max, temp_current, model_avg)
                if value is not None
            ) if any(value is not None for value in (day_max, temp_current, model_avg)) else 20
        else:
            forecast_val = model_avg if model_avg is not None else temp_current if temp_current is not None else 20
        return {
            "method": "FALLBACK",
            "forecast": forecast_val,
            "confidence": 50 if forecast_val is not None else 30,
            "reasoning": ["Пик прошел или данные недоступны"],
            "model_forecast": model_avg,
            "trend_forecast": trend_forecast,
            "model_error": None
        }

    # Вычислить ошибку модели от текущей температуры
    model_error = None
    if model_avg is not None and temp_current is not None:
        model_error = model_avg - temp_current  # + = модель ниже, - = модель выше

    # ЛОГИКА ВЫБОРА
    if hours_to_peak <= 2:
        # ← ДО 2 ЧАСОВ: ТРЕНД точнее
        reasoning = []

        if hours_to_peak <= 0.5:
            reasoning.append(f"✅ До пика осталось {hours_to_peak*60:.0f} минут - видим реальный тренд")
        else:
            reasoning.append(f"✅ До пика осталось {hours_to_peak:.1f} часа - экстраполяция надежна")

        if model_error is not None and abs(model_error) > 1.0:
            reasoning.append(f"❌ Модели ошибаются на {abs(model_error):+.1f}°C от текущей T")

        reasoning.append("✅ Тренд основан на текущих факторах (солнце, влажность, ветер)")

        confidence = min(95, 85 + (2 - hours_to_peak) * 5)  # Выше confidence чем ближе к пику

        return {
            "method": "TREND_BASED",
            "forecast": trend_forecast,
            "confidence": int(confidence),
            "reasoning": reasoning,
            "model_forecast": model_avg,
            "trend_forecast": trend_forecast,
            "model_error": model_error
        }

    else:
        # > 2 ЧАСОВ: МОДЕЛИ точнее
        reasoning = []
        reasoning.append(f"✅ До пика осталось {hours_to_peak:.1f} часов - долгий прогноз")
        reasoning.append("✅ Модели учит давление, облачность, ветер на дальние сроки")
        reasoning.append("❌ Экстраполяция неверна для > 2 часов")

        confidence = 75
        if abs(model_error or 0) < 0.5:
            confidence = 85
            reasoning.append("✅ Модели еще верны (близко к текущей T)")

        observed_floor = None
        observed_values = [v for v in (day_max, temp_current) if v is not None]
        if observed_values:
            observed_floor = max(float(v) for v in observed_values)

        forecast_val = model_avg
        if (
            model_avg is not None
            and trend_forecast is not None
            and observed_floor is not None
            and observed_floor >= float(model_avg) - 0.3
        ):
            # Если аэропорт уже дошёл почти до модельного MAX, а до пика ещё далеко,
            # нельзя показывать "MAX=model" как финальный потолок дня.
            forecast_val = max(float(model_avg), float(trend_forecast), observed_floor)
            confidence = min(confidence, 75)
            reasoning.append("⚠️ Факт аэропорта уже у модельного MAX задолго до пика — используем hybrid forecast")

        return {
            "method": "MODEL_BASED",
            "forecast": forecast_val,
            "confidence": confidence,
            "reasoning": reasoning,
            "model_forecast": model_avg,
            "trend_forecast": trend_forecast,
            "model_error": model_error
        }


def format_forecast_section(forecast_choice, icao, model_maxes, outlier_info, hours_to_peak,
                            temp_current, metar_time_utc):
    """
    Форматирует раздел ФИНАЛЬНЫЙ ПРОГНОЗ с выбранным методом.

    Возвращает список строк для вывода.
    """
    lines = []

    # Заголовок
    method = forecast_choice["method"]
    forecast_val = forecast_choice["forecast"]
    confidence = forecast_choice["confidence"]
    confidence_emoji = "🟢" if confidence >= 85 else "🟡" if confidence >= 70 else "🔴"

    lines.append("")
    lines.append("════════════════════════════════════════════════════")
    lines.append(f"✅ ФИНАЛЬНЫЙ ПРОГНОЗ ({method})")
    lines.append("════════════════════════════════════════════════════")

    # Основной прогноз
    outcome = get_outcome(forecast_val, icao)
    lines.append(f"  🎯 <b>{forecast_val:.1f}°C → {outcome}</b>")
    lines.append(f"  Confidence: {confidence_emoji} <b>{confidence}%</b>")

    # Методология
    if method == "TREND_BASED":
        lines.append(f"  📈 Метод: Экстраполяция текущего тренда")
        lines.append(f"  ⏰ До пика: {hours_to_peak*60:.0f} минут")
    elif method == "ACTUAL_MAX":
        lines.append(f"  ✅ Метод: Фактический максимум дня")
        lines.append(f"  ⏰ Пик уже прошел - используем реальное значение")
    elif method == "FALLBACK":
        lines.append(f"  ⚠️ Метод: Fallback (пик неопределен)")
    else:
        lines.append(f"  📊 Метод: Модельный прогноз")
        lines.append(f"  ⏰ До пика: {hours_to_peak:.1f} часов")

    # Причины выбора этого метода
    if forecast_choice["reasoning"]:
        lines.append("")
        lines.append("  Причины:")
        for reason in forecast_choice["reasoning"]:
            lines.append(f"    {reason}")

    return lines


# ─────────────────────────────────────────────────────────
# ФОРМАТИРОВАНИЕ ИСХОДА
# ─────────────────────────────────────────────────────────

def get_outcome(temp, icao):
    """Возвращает исход (может быть диапазон или точное значение)."""
    if temp is None: return "?"
    r = round_half_up(temp)
    cfg = STATIONS[icao]
    thresholds = sorted(cfg["alert_thresholds"])
    min_val = int(thresholds[0] - 0.5)
    max_val = int(thresholds[-1] + 0.5)
    if r <= min_val: return f"≤{min_val}°C"
    if r >= max_val: return f"≥{max_val}°C"
    return f"{r}°C"

def rounding_risk_str(ref_temp, thresholds):
    """
    Объясняет риск округления простым языком.
    ref_temp — прогнозируемый MAX (может быть десятичным из METAR).
    Источник резолюции (WU или NOAA) округляет до целого → именно целое идёт в Polymarket.

    Возвращает строку вида:
      "🚨 14.7°C → Исход: 15°C  (до смены на 14°C: -0.2°C)"
      "✅ 14.2°C → Исход: 14°C  (запас 0.3°C)"
    """
    r = round_half_up(ref_temp)
    lower_boundary = r - 0.5
    upper_boundary = r + 0.5
    dist_to_lower = ref_temp - lower_boundary
    dist_to_upper = upper_boundary - ref_temp

    if dist_to_lower <= dist_to_upper:
        margin = dist_to_lower
        flip_to = r - 1
        direction = "-"
    else:
        margin = dist_to_upper
        flip_to = r + 1
        direction = "+"

    if margin < 0.3:
        return f"🚨 {ref_temp:.1f}°C → Исход: <b>{r}°C</b>  (до смены на {flip_to}°C: {direction}{margin:.1f}°C)"
    elif margin < 0.6:
        return f"⚠️ {ref_temp:.1f}°C → Исход: <b>{r}°C</b>  (запас {margin:.1f}°C)"
    return f"✅ {ref_temp:.1f}°C → Исход: <b>{r}°C</b>  (запас {margin:.1f}°C)"

# ─────────────────────────────────────────────────────────
# ФОРМАТИРОВАНИЕ СООБЩЕНИЙ
# ─────────────────────────────────────────────────────────

def local_time_str(icao):
    """Местное время для города."""
    from datetime import timedelta
    offset = STATIONS[icao]["utc_offset"]
    local  = datetime.now(timezone.utc) + timedelta(hours=offset)
    return local.strftime("%H:%M")

def metar_age_str(icao):
    age = state[icao].get("metar_age_min")
    if age is None:
        return ""
    if age <= 5:
        return f" <i>(свежий, {age}м)</i>"
    if age <= 60:
        return f" <i>({age}м назад)</i>"
    return f" <i>⚠️{age}м назад — устаревший!</i>"

def station_one_liner(icao):
    cfg  = STATIONS[icao]
    st   = state[icao]
    d    = st["last_metar"]
    dm   = st["day_max"]
    pred = get_forecast_value(icao)

    if not d:
        return f"{cfg['name']}: нет данных"

    temp, precise = get_temp(d)
    ph   = weather_human(d["phenomena"], d["sky"], d["cavok"])
    wind = wind_human(d["wind_dir"], d["wind_kt"], d["wind_gust"])
    out  = get_outcome(dm if dm is not None else temp, icao)
    pr_out = get_outcome(pred, icao) if pred is not None else "?"
    age  = metar_age_str(icao)

    thrs    = cfg["alert_thresholds"]
    ref_t   = dm if dm is not None else temp   # используем дневной MAX, не текущую T
    nearest = min(thrs, key=lambda x: abs(ref_t - x))
    dist    = abs(ref_t - nearest)
    dist_str = rounding_risk_str(ref_t, thrs)

    lt = local_time_str(icao)
    return (
        f"{cfg['name']} 🕐{lt} | T=<b>{temp:.1f}°C</b>{age}"
        + (f" MAX={dm:.1f}°C" if dm is not None else "")
        + f" → <b>{out}</b> (прогноз: {pr_out})"
        + f"\n   {ph} | 💨 {wind} | {dist_str}"
    )

def build_full_summary():
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    lines   = [
        f"🌍 <b>POLYMETEO v4.0 | {now_str}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for icao in STATIONS:
        lines.append("")
        lines.append(station_one_liner(icao))
        cfg  = STATIONS[icao]
        st   = state[icao]
        d    = st["last_metar"]
        if not d: continue
        temp, _ = get_temp(d)
        if st.get("wu_temp") is not None:
            temp = float(st["wu_temp"])
        dm   = st["day_max"]
        taf  = parse_taf(st["last_taf_raw"], icao) if st["last_taf_raw"] else {}
        spread = None
        if d.get("dewpoint_c_precise") is not None and d.get("temp_c_precise") is not None:
            spread = round(d["temp_c_precise"] - d["dewpoint_c_precise"], 1)
        elif d.get("temp_c") is not None and d.get("dewpoint_c") is not None:
            spread = d["temp_c"] - d["dewpoint_c"]

        pred, factors = predict_max(icao, temp, d["wind_dir"], d["wind_kt"], spread, d["phenomena"], taf.get("tx"), d.get("visibility_m"))
        forecast_decision = get_forecast_decision(icao)
        if forecast_decision and forecast_decision.get("final_max") is not None:
            pred = forecast_decision["final_max"]
        elif pred is not None:
            set_forecast_decision(
                icao,
                pred,
                confidence=st.get("confidence"),
                source="full_summary_predict",
                locked=bool(factors.get("peak_locked", False)),
                factors=factors,
                raw_forecast=pred,
                model_ref=st.get("model_max_avg"),
            )

        peak_str = f"   ⏱ {factors['hrs_left']:.1f}ч до пика" if not factors["past_peak"] else f"   ⏱ Пик прошёл {factors['hrs_passed']:.1f}ч назад"
        lines += [
            f"   💨 {wind_human(d['wind_dir'], d['wind_kt'], d['wind_gust'])}",
            f"   {factors['wind_label']}",
            peak_str,
            f"   🎯 Прогноз MAX: <b>{pred:.1f}°C → {get_outcome(pred, icao)}</b>" if pred else "",
            f"   📡 {cfg['source']}",
        ]
        if cfg.get("resolution_note"):
            lines.append(f"   {cfg['resolution_note']}")
        lines.append("──────────────────────────────")

    return "\n".join(l for l in lines if l != "   ")

def _pick_compact_expert_lines(exp, max_lines=3):
    if not exp:
        return []

    final_lines = [line for line in exp if "Итог:" in str(line)]
    context_lines = [line for line in exp if "Итог:" not in str(line)]
    selected = context_lines[: max(0, max_lines - 1)]
    if final_lines:
        selected.append(final_lines[-1])
    elif context_lines[max(0, max_lines - 1):]:
        selected.append(context_lines[max(0, max_lines - 1)])
    return selected[:max_lines]


def _build_compact_key_signal_lines(
    *,
    confidence,
    airport_live_info=None,
    consensus_info=None,
    trajectory_info=None,
    early_warning_info=None,
    nowcast_info=None,
    fallback_context_lines=None,
):
    """Сжимает технические сигналы в 3-4 практичные строки без повторов."""
    airport_live_info = airport_live_info or {}
    consensus_info = consensus_info or {}
    trajectory_info = trajectory_info or {}
    early_warning_info = early_warning_info or {}
    nowcast_info = nowcast_info or {}
    fallback_context_lines = fallback_context_lines or []

    try:
        quality = float(airport_live_info.get("quality_score"))
    except Exception:
        quality = None
    consensus_status = consensus_info.get("status")
    trajectory_risk = trajectory_info.get("risk")
    nowcast_status = nowcast_info.get("status")
    early_status = early_warning_info.get("status")

    fragile = (
        early_status in {"break_risk", "upstream_risk", "fragile", "stalling"}
        or consensus_status in {"local_hotspot", "local_cool_bias", "mixed"}
        or trajectory_risk in {"medium", "high"}
        or nowcast_status in {"medium", "high"}
        or (quality is not None and quality < 0.7)
    )
    strong = (
        not fragile
        and float(confidence or 0) >= 80
        and consensus_status in {"confirmed", "soft_confirmed", None}
        and nowcast_status in {"low", None}
    )

    if strong:
        reliability = "🟢 Надёжность прогноза: высокая — airport-сценарий пока подтверждается."
    elif fragile:
        reasons = []
        if consensus_status in {"local_hotspot", "local_cool_bias", "mixed"}:
            reasons.append("аэропорт отличается от соседних станций")
        if trajectory_risk in {"medium", "high"}:
            reasons.append("темп к прогнозу ещё не подтверждён")
        if nowcast_status in {"medium", "high"}:
            reasons.append("есть краткосрочный риск смены погоды")
        if early_status in {"break_risk", "upstream_risk", "stalling"}:
            reasons.append(early_warning_info.get("summary") or "есть ранний риск")
        reason = "; ".join(reasons[:2]) or "нужен ещё один airport update"
        reliability = f"🟡 Надёжность прогноза: средняя — {reason}."
    else:
        reliability = "🟡 Надёжность прогноза: рабочая, но без большого запаса."

    lines = [reliability]

    airport_lines = airport_live_info.get("lines") or []
    freshness_line = next((line for line in airport_lines if "Свежесть станции" in line), None)
    trend_line = next((line for line in airport_lines if "Темп аэропорта" in line), None)
    if freshness_line:
        lines.append(freshness_line)

    trajectory_line = trajectory_info.get("line")
    if trajectory_line:
        lines.append(trajectory_line)
    elif trend_line:
        lines.append(trend_line)

    if strong:
        verdict = "🎯 Вывод: прогноз можно использовать как основной сценарий."
    elif fragile:
        verdict = "🎯 Вывод: прогноз рабочий, но вход лучше подтверждать следующим airport update."
    else:
        verdict = "🎯 Вывод: сценарий нормальный, но около границы исхода нужен запас."
    lines.append(verdict)

    if len(lines) < 3:
        lines.extend(str(line).strip() for line in fallback_context_lines[: 3 - len(lines)])

    compact = []
    seen = set()
    for line in lines:
        line = str(line).strip()
        if not line or line in seen:
            continue
        seen.add(line)
        compact.append(line)
    return compact[:4]


def build_station_analysis(icao, detailed=False):
    cfg  = STATIONS[icao]
    st   = state[icao]
    d    = st["last_metar"]
    dm   = st["day_max"]
    if not d:
        return f"⏳ {cfg['name']}: данные ещё загружаются"

    temp, precise = get_temp(d)
    taf    = parse_taf(st["last_taf_raw"], icao) if st["last_taf_raw"] else {}

    # Точный spread если decimal данные доступны
    if d.get("dewpoint_c_precise") is not None and d.get("temp_c_precise") is not None:
        spread = round(d["temp_c_precise"] - d["dewpoint_c_precise"], 1)
        td_str = f"{d['dewpoint_c_precise']:.1f}°C"
    elif d.get("temp_c") is not None and d.get("dewpoint_c") is not None:
        spread = d["temp_c"] - d["dewpoint_c"]
        td_str = f"{d['dewpoint_c']}°C"
    else:
        spread = None
        td_str = "—"

    pred, factors = predict_max(icao, temp, d["wind_dir"], d["wind_kt"], spread, d["phenomena"], taf.get("tx"), d.get("visibility_m"))

    # ── PASS 9: Вычисляем confidence и ensemble metrics ──
    model_range = state[icao].get("model_max_range")
    model_spread = (model_range[1] - model_range[0]) if model_range else None
    metar_age = state[icao].get("metar_age_min")
    has_metar = state[icao].get("last_metar") is not None
    confidence = compute_confidence(model_spread, factors, metar_age, has_metar)
    state[icao]["confidence"] = confidence  # Сохраняем для истории

    # Если пик прошёл и day_max известен — он и есть финальный прогноз
    past_peak = factors.get("past_peak", False)
    if past_peak and dm is not None:
        pred = dm  # Факт важнее экстраполяции

    model_avg = state[icao].get("model_max_avg")
    ph_str   = weather_human(d["phenomena"], d["sky"], d["cavok"])
    wind_str = wind_human(d["wind_dir"], d["wind_kt"], d["wind_gust"])
    lt       = local_time_str(icao)

    # Откуда T
    src_mark = ("✅ AviationWX" if d.get("source") == "AviationWX"
                else "⚠️ NOAA txt (резерв)")

    r_cur = round_half_up(temp)
    frac  = temp - int(temp)
    boundary = int(temp) + 0.5
    margin   = (boundary - temp) if frac < 0.5 else (temp - boundary)
    flip_to  = (r_cur + 1) if frac < 0.5 else (r_cur - 1)
    if margin < 0.3:
        risk_str = f"🚨 {temp:.1f}°C → Исход: <b>{r_cur}°C</b>  (до смены на {flip_to}°C: {margin:.1f}°C)"
    elif margin < 0.6:
        risk_str = f"⚠️ {temp:.1f}°C → Исход: <b>{r_cur}°C</b>  (запас {margin:.1f}°C)"
    else:
        risk_str = f"✅ {temp:.1f}°C → Исход: <b>{r_cur}°C</b>  (запас {margin:.1f}°C)"

    age = metar_age_str(icao)
    airport_truth_info = summarize_airport_observation(
        d.get("raw"),
        st.get("metar_age_min"),
        source=d.get("source"),
    )
    st["last_airport_truth_info"] = airport_truth_info

    # Прогноз (текущий час) из Open-Meteo
    fh = get_forecast_hour(icao, day=0)
    fd = get_daily_forecast(icao, day=0)
    sunlight_line = format_sunlight_line(fd)

    # Дистанция до ближайшего порога .5
    thrs    = cfg["alert_thresholds"]
    ref_t   = dm if dm is not None else temp
    nearest = min(thrs, key=lambda x: abs(ref_t - x))
    dist    = abs(ref_t - nearest)
    b, a    = int(nearest - 0.5), int(nearest + 0.5)
    dist_str = rounding_risk_str(ref_t, thrs)

    # Для EGLC — подменяем temp на WU если доступна
    wu_t    = st.get("wu_temp")
    wu_time = st.get("wu_time_utc")
    if wu_t is not None:
        temp    = float(wu_t)
        src_mark = "🌐 Weather Underground (резолюция)"

    # Твое время и местное время города
    user_time = (datetime.now(timezone.utc) + timedelta(hours=USER_UTC_OFFSET)).strftime("%H:%M")
    offset = cfg["utc_offset"]
    offset_str = f"UTC{int(offset):+d}" if offset != 0 else "UTC"

    # ── УФ/радиация ──
    fh = get_forecast_hour(icao, day=0)
    now_utc_rad = datetime.now(timezone.utc)
    radiation = estimate_solar_radiation(cfg["lat"], cfg["lon"],
                                        now_utc_rad.hour + now_utc_rad.minute/60,
                                        cfg["peak_local"], cfg["utc_offset"],
                                        cloud_cover=fh.get("cloud_cover"))
    uv_now = fh.get("uv")
    satellite_info = get_satellite_heating_info(icao, fallback_fh=fh)

    # ── Инверсия температуры ──
    t850 = fh.get("t850")

    # ── Тренд давления ──
    pressure_hist = state[icao].get("pressure_history", [])

    # ── Время до закрытия контракта ──
    now_utc = datetime.now(timezone.utc)
    local_now = now_utc + timedelta(hours=cfg["utc_offset"])
    local_date_str = local_now.strftime("%d.%m.%Y")
    midnight_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    remaining_secs = int((midnight_local - local_now).total_seconds())
    h_left = remaining_secs // 3600
    m_left = (remaining_secs % 3600) // 60
    if h_left == 0 and m_left < 30:
        close_str = f"🚨 <b>До закрытия: {m_left}мин!</b>"
    elif h_left < 2:
        close_str = f"⚠️ До закрытия: {h_left}ч {m_left}мин"
    else:
        close_str = f"⏰ До закрытия: {h_left}ч {m_left}мин"

    hours_to_peak = factors.get("hrs_left", 999)
    past_peak_flag = factors.get("past_peak", False)
    model_maxes = st.get("model_maxes", {})
    outlier_info = detect_outlier_models(model_maxes, icao)

    # ════════════════════════════════════════
    # ЗАГОЛОВОК
    # ════════════════════════════════════════
    lines = [
        f"<b>{cfg['name']} ({icao})</b>",
        f"🕐 Твоё: <b>{user_time}</b> | Местное: <b>{lt}</b> ({offset_str}) | {close_str}",
    ]
    if sunlight_line:
        lines.append(f"☀️ {sunlight_line}")

    # ════════════════════════════════════════
    # БЛОК 1: СЕЙЧАС (факт)
    # ════════════════════════════════════════
    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append(f"🔵 <b>СЕЙЧАС</b> ({d.get('time_utc') or '—'} UTC{age})")
    if airport_truth_info.get("line"):
        lines.append(f"  {airport_truth_info['line']}")

    metar_t_raw = d.get("temp_c_precise") or d.get("temp_c")
    wu_t    = st.get("wu_temp")
    wu_time = st.get("wu_time_utc")

    # T: METAR + WU на одной строке
    if wu_t is not None and metar_t_raw is not None:
        diff = wu_t - float(metar_t_raw)
        diff_str = f" Δ{diff:+.0f}" if abs(diff) >= 0.5 else ""
        lines.append(f"  📡 METAR: <b>{float(metar_t_raw):.1f}°C</b> | 🎯 WU (Polymarket): <b>{wu_t}°C</b>{diff_str}")
        temp = float(wu_t)
    elif metar_t_raw is not None:
        lines.append(f"  📡 METAR: <b>{float(metar_t_raw):.1f}°C</b>")

    # PWS если есть и расходится
    pws_t = st.get("pws_temp")
    if pws_t is not None and abs(pws_t - temp) >= 0.5:
        pws_id = cfg.get("pws_id", "PWS")
        lines.append(f"  📡 PWS {pws_id}: <b>{pws_t:.1f}°C</b> (Δ{pws_t-temp:+.1f}°C)")

    # Метео — всё в компактном виде
    humidity = fh.get("humidity")
    hum_str = f" | 💦 {humidity:.0f}%" if humidity is not None else ""
    lines.append(f"  💨 {wind_str} | {ph_str}{hum_str}")
    if spread is not None:
        lines.append(f"  💧 Спред T–Td: <b>{spread:.1f}°C</b> (точка росы {td_str})")
    if 6 <= local_now.hour <= 18 and satellite_info.get("line"):
        lines.append(f"  🛰 {satellite_info['line']}")

    # Предупреждения (только критичные)
    if fh.get("precip") is not None and fh["precip"] > 0:
        lines.append(f"  🌧 <b>Осадки сейчас: {fh['precip']:.1f} мм/ч</b>")
    elif fd.get("precip_prob") is not None and fd["precip_prob"] >= 30:
        sum_str = f", {fd['precip_sum']:.1f} мм" if fd.get("precip_sum") else ""
        lines.append(f"  🌧 Осадки сегодня: вероятность <b>{fd['precip_prob']:.0f}%</b>{sum_str}")
    if len(pressure_hist) >= 2:
        p_change = pressure_hist[-1][1] - pressure_hist[0][1]
        if abs(p_change) >= 1.5:
            emoji = "📉" if p_change < 0 else "📈"
            lines.append(f"  {emoji} Давление резко {'падает' if p_change < 0 else 'растёт'}: Δ{p_change:+.1f} hPa")
    if t850 is not None:
        has_inv, inv_penalty = detect_inversion(temp, t850)
        if has_inv:
            lines.append(f"  ⚠️ <b>ИНВЕРСИЯ</b> T850={t850:.1f}°C → потолок прогрева (-{abs(inv_penalty):.1f}°C)")

    # Туман — самый важный утренний сигнал
    fog_type, fog_penalty, fog_desc, fog_morning = detect_fog(d, icao)
    if fog_desc:
        lines.append(f"  {fog_desc}")

    # CAPE — конвективный риск
    cape_risk, cape_penalty, cape_desc = analyze_cape(fh.get("cape"), fh.get("lifted_index"))
    if cape_risk and "ВЫСОКИЙ" in cape_risk:
        lines.append(f"  ⚡ <b>CAPE {cape_risk}</b>: {cape_desc}")

    # Тип облачности
    cloud_type, cloud_pen, cloud_desc = analyze_cloud_type(
        fh.get("cloud_low"), fh.get("cloud_mid"), fh.get("cloud_high"), fh.get("cloud_cover"))
    if cloud_type and "Stratus" in cloud_type:
        lines.append(f"  {cloud_desc}")

    # Морской бриз
    now_local_h = (datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])).hour
    sb_risk, sb_penalty, sb_desc = analyze_sea_breeze(
        icao, temp, d.get("wind_dir"), d.get("wind_kt"), now_local_h, fh)
    if sb_risk:
        lines.append(f"  🌊 <b>Морской бриз {sb_risk}</b>: {sb_desc}")

    # ════════════════════════════════════════
    # БЛОК 2: ПРОГНОЗ СЕГОДНЯ
    # ════════════════════════════════════════
    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")

    forecast_choice = select_forecast_method(
        hours_to_peak if not past_peak_flag else 999,
        outlier_info.get("reliable_forecast"),
        pred,
        temp,
        icao,
        past_peak=past_peak_flag,
        day_max=dm,
        peak_locked=factors.get("peak_locked", False),
        peak_lock_reason=factors.get("peak_lock_reason"),
    )

    method   = forecast_choice["method"]
    fcst_val = forecast_choice.get("forecast")
    conf     = forecast_choice.get("confidence", 50)

    # Защита от None
    if fcst_val is None:
        if pred is not None:
            fcst_val = pred
        elif temp is not None:
            fcst_val = temp
        else:
            fcst_val = 20
    if conf is None:
        conf = 50

    # Прогноз не может быть ниже уже наблюдённого MAX за день
    day_max_observed = st.get("day_max")
    if day_max_observed is not None and fcst_val < day_max_observed:
        fcst_val = day_max_observed
    safety_audit = audit_forecast_safety(
        icao=icao,
        current_temp=temp,
        day_max=day_max_observed,
        forecast=fcst_val,
        model_ref=outlier_info.get("reliable_forecast"),
        model_range=model_range,
        hours_to_peak=hours_to_peak if not past_peak_flag else 0.0,
        past_peak=past_peak_flag,
        confidence=conf,
        factors=factors,
        metar_age_min=st.get("metar_age_min"),
        context_forecast=pred,
        day_max_local_hour=st.get("day_max_hour_local"),
        day_max_time_unknown=st.get("day_max_time_unknown", False),
    )
    if safety_audit.get("adjusted_forecast") is not None:
        fcst_val = safety_audit["adjusted_forecast"]
    conf = safety_audit.get("confidence", conf)
    forecast_decision = set_forecast_decision(
        icao,
        fcst_val,
        confidence=conf,
        source=method,
        locked=bool(past_peak_flag or factors.get("peak_locked", False) or method == "ACTUAL_MAX"),
        factors=factors,
        safety_audit=safety_audit,
        raw_forecast=pred,
        model_ref=outlier_info.get("reliable_forecast"),
    )
    fcst_val = (forecast_decision or {}).get("final_max", fcst_val)
    conf = (forecast_decision or {}).get("confidence", conf)

    conf_e   = "🟢" if conf >= 85 else "🟡" if conf >= 70 else "🔴"
    outcome  = get_outcome(fcst_val, icao) if fcst_val is not None else "?"

    if method == "ACTUAL_MAX":
        if past_peak_flag:
            lines.append(f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — пик прошел {factors.get('hrs_passed', 0):.1f}ч назад")
        else:
            lines.append(f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — вероятно пик уже зафиксирован")
        lines.append(f"  ✅ <b>Базовый прогноз дня: {fcst_val:.1f}°C → {outcome}</b>")
        if factors.get("peak_lock_reason") and not past_peak_flag:
            lines.append(f"  📉 {factors['peak_lock_reason']}")
        # Предупреждение если модели ошиблись
        if outlier_info["reliable_forecast"] is not None and fcst_val > outlier_info["reliable_forecast"] + 0.5:
            lines.append(f"  ⚠️ Модели давали {outlier_info['reliable_forecast']:.1f}°C — реальность выше на {fcst_val - outlier_info['reliable_forecast']:.1f}°C")
    elif method == "TREND_BASED":
        t_str = f"{hours_to_peak*60:.0f} мин" if hours_to_peak <= 1 else f"{hours_to_peak:.1f}ч"
        lines.append(f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — до пика {t_str} (тренд)")
        if fcst_val is not None:
            lines.append(f"  🎯 <b>Базовый прогноз дня: {fcst_val:.1f}°C → {outcome}</b> {conf_e} {conf}%")
        else:
            lines.append(f"  ⚠️ Прогноз недоступен (данные загружаются)")
    else:
        t_str = f"{hours_to_peak:.1f}ч" if hours_to_peak < 999 else "—"
        lines.append(f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — до пика {t_str} (модели)")
        if fcst_val is not None:
            lines.append(f"  🎯 <b>Базовый прогноз дня: {fcst_val:.1f}°C → {outcome}</b> {conf_e} {conf}%")
        else:
            lines.append(f"  ⚠️ Прогноз недоступен (модели загружаются)")

    observed_ref = day_max_observed if day_max_observed is not None else temp
    aggressive_ceiling = fcst_val
    if model_range and model_range[1] is not None:
        aggressive_ceiling = max(
            aggressive_ceiling,
            model_range[1] + cfg.get("uhi_correction", 0.0) + st.get("systematic_bias", 0.0),
        )
    if pred is not None:
        aggressive_ceiling = max(aggressive_ceiling, pred)
    aggressive_ceiling = max(aggressive_ceiling, observed_ref)
    base_upside = max(0.0, fcst_val - observed_ref) if fcst_val is not None else 0.0
    aggressive_upside = max(0.0, aggressive_ceiling - observed_ref)

    lines.append("  📈 <b>Потенциал до конца дня</b>")
    if past_peak_flag or factors.get("peak_locked"):
        lines.append("  • День уже близок к финальному максимуму — сильный добор сверху маловероятен.")
    else:
        if base_upside < 0.3:
            lines.append("  • Базовый сценарий: день уже почти выбрал свой максимум.")
        else:
            lines.append(f"  • Базовый сценарий: реально ещё добрать <b>+{base_upside:.1f}°C</b> (до ~{fcst_val:.1f}°C).")

        if aggressive_upside >= base_upside + 0.7:
            lines.append(f"  • Верхний риск-сценарий: до <b>{aggressive_ceiling:.1f}°C</b> при более сильном прогреве. Это не основной прогноз дня.")

    # Модели — компактно одной строкой
    model_parts = []
    for key, name in [("gfs_seamless","GFS"), ("ecmwf_ifs025","ECMWF"),
                      ("icon_seamless","ICON"), ("jma_msm","JMA"), ("cma_grapes_global","CMA")]:
        val = model_maxes.get(key)
        if val is None:
            continue
        flag = "🚩" if key in outlier_info.get("outliers", {}) else ""
        model_parts.append(f"{name} {val:.1f}{flag}")
    if model_parts:
        lines.append(f"  📡 Модели: {' | '.join(model_parts)}")

    # Факторы влияющие на прогноз (только критичные)
    if factors['rain_penalty'] < -0.5:
        lines.append(f"  🌧 {factors.get('precip_label','Осадки').capitalize()} -{abs(factors['rain_penalty']):.1f}°C к прогнозу")
    if factors.get('ts_label'):
        lines.append(f"  ⛈ Гроза в TAF -{abs(factors['ts_penalty']):.1f}°C")
    vis_pen = factors.get('visibility_penalty', 0)
    if vis_pen < -0.5:
        lines.append(f"  🌫 Туман -{abs(vis_pen):.1f}°C")

    # TAF TX сверка
    if taf.get("tx") is not None:
        base_for_taf = fcst_val if fcst_val is not None else pred
        diff_taf = base_for_taf - taf["tx"]
        taf_mark = "✅" if abs(diff_taf) <= 1 else f"⚠️ расходимся на {abs(diff_taf):.1f}°C"
        lines.append(f"  📋 TAF TX={taf['tx']}°C {taf_mark}")
    peak_hour_utc = (cfg.get("peak_local", 14) - cfg.get("utc_offset", 0)) % 24
    taf_timeline_lines = build_taf_timeline(
        st.get("last_taf_raw"),
        target_day=datetime.now(timezone.utc).day,
        peak_hour_utc=peak_hour_utc,
        label="сегодня",
        max_lines=2 if detailed else 1,
    )
    for taf_line in taf_timeline_lines[:2 if detailed else 1]:
        if "явных опасных изменений" not in taf_line:
            lines.append(f"  {taf_line}")

    safety_lines = format_safety_lines(safety_audit, detailed=detailed)
    for safety_line in safety_lines:
        lines.append(f"  {safety_line}")

    # ════════════════════════════════════════
    # БЛОК КОНТЕКСТ
    # ════════════════════════════════════════
    nearby = get_nearby_for_card(icao)

    context_consensus_info = compute_station_consensus(
        primary_temp=temp,
        nearby=nearby,
        wu_temp=st.get("wu_temp"),
        pws_temp=st.get("pws_temp"),
    )
    airport_live_info = summarize_airport_live_status(
        metar_age_min=st.get("metar_age_min"),
        temp_history=st.get("temp_history", []),
        consensus_info=context_consensus_info,
        wu_temp=st.get("wu_temp"),
        metar_temp=metar_t_raw,
    )
    upstream_info = analyze_upstream_metar(
        airport_lat=cfg["lat"],
        airport_lon=cfg["lon"],
        airport_temp=temp,
        wind_dir=d.get("wind_dir"),
        wind_kt=d.get("wind_kt"),
        nearby=nearby,
    )
    context_nowcast_info = compute_nowcast_risk(
        fh=fh,
        fd=fd,
        pressure_history=pressure_hist,
        temp_history=st.get("temp_history", []),
        factors=factors,
        external_obs=st.get("last_wu_obs"),
        station_obs={
            "temp": temp,
            "sky": d.get("sky"),
            "phenomena": d.get("phenomena"),
            "wind_dir": d.get("wind_dir"),
            "wind_kt": d.get("wind_kt"),
        },
        wind_history=st.get("wind_history", []),
    )
    trajectory_info = build_temperature_trajectory(
        current_temp=temp,
        predicted_max=fcst_val,
        day_max=day_max_observed,
        hours_to_peak=hours_to_peak if not past_peak_flag else 0.0,
        past_peak=past_peak_flag,
        temp_history=st.get("temp_history", []),
        satellite_info=satellite_info,
        nowcast_info=context_nowcast_info,
    )
    st["last_trajectory_info"] = trajectory_info
    context_regime_info = compute_weather_regime(
        icao=icao,
        predicted_max=fcst_val,
        current_temp=temp,
        confidence=conf,
        hours_to_peak=hours_to_peak if not past_peak_flag else 0.0,
        factors=factors,
        consensus_info=context_consensus_info,
        nowcast_info=context_nowcast_info,
        boundary_risk_info=st.get("last_boundary_risk_info") or {},
    )
    early_warning_info = compute_early_warning(
        hours_to_peak=hours_to_peak if not past_peak_flag else 0.0,
        past_peak=past_peak_flag,
        factors=factors,
        nowcast_info=context_nowcast_info,
        consensus_info=context_consensus_info,
        airport_live_info=airport_live_info,
        upstream_info=upstream_info,
    )

    context_lines = [
        f"  {line}"
        for line in build_decision_context_lines(
            predicted_max=fcst_val,
            hist_stats=st.get("hist_stats"),
            primary_temp=temp,
            nearby=nearby,
            wu_temp=st.get("wu_temp"),
            pws_temp=st.get("pws_temp"),
            confidence=conf,
            hours_to_peak=hours_to_peak if not past_peak_flag else None,
            factors=factors,
            nowcast_info=context_nowcast_info,
            regime_info=context_regime_info,
        )
    ]

    key_signal_lines = _build_compact_key_signal_lines(
        confidence=conf,
        airport_live_info=airport_live_info,
        consensus_info=context_consensus_info,
        trajectory_info=trajectory_info,
        early_warning_info=early_warning_info,
        nowcast_info=context_nowcast_info,
        fallback_context_lines=context_lines,
    )

    if key_signal_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🧭 <b>КЛЮЧЕВЫЕ СИГНАЛЫ</b>")
        for key_signal_line in key_signal_lines:
            lines.append(f"  {key_signal_line}")

    # ════════════════════════════════════════
    # ИТОГ / ПОДРОБНЫЙ ЭКСПЕРТ
    # ════════════════════════════════════════
    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("🧠 <b>ПОДРОБНЫЙ РАЗБОР</b>" if detailed else "🧠 <b>ВЫВОД ДНЯ</b>")

    exp = build_today_expert_lines(
        icao=icao,
        temp=temp,
        d=d,
        fh=fh,
        spread=spread,
        factors=factors,
        st=st,
        fcst_val=fcst_val,
        method=method,
        hours_to_peak=hours_to_peak,
        model_ref=outlier_info.get("reliable_forecast"),
        model_range=model_range,
        day_max_observed=day_max_observed,
        get_outcome=get_outcome,
        analyze_cape=analyze_cape,
        analyze_cloud_type=analyze_cloud_type,
        analyze_soil_moisture=analyze_soil_moisture,
        analyze_sea_breeze=analyze_sea_breeze,
        now_local_h=now_local_h,
    )

    visible_exp = exp if detailed else _pick_compact_expert_lines(exp, max_lines=3)
    for line in visible_exp:
        lines.append(f"  {line}")
    if detailed and satellite_info.get("expert_line"):
        lines.append(f"  🛰 {satellite_info['expert_line']}")
    if detailed and trajectory_info.get("detail_line"):
        lines.append(f"  {trajectory_info['detail_line']}")

    trade_forecast = fcst_val if fcst_val is not None else pred
    live_odds = get_odds(icao) or {}
    maybe_refresh_odds_in_background(icao)
    refresh_trade_snapshot(icao, source="station_card", nearby=nearby, forecast_override=trade_forecast)
    market_opportunity_info = st.get("last_market_opportunity_info")
    opportunity_lines = format_market_opportunity_lines(market_opportunity_info, detailed=detailed)
    if opportunity_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("💎 <b>РЫНОЧНЫЕ ВОЗМОЖНОСТИ</b>")
        for opportunity_line in opportunity_lines:
            lines.append(f"  {opportunity_line}")

    if detailed:
        best_signal_snapshot = st.get("best_signal_snapshot")
        if best_signal_snapshot and best_signal_snapshot.get("decision") in ("BUY", "WAIT", "REDUCE"):
            signal_parts = [best_signal_snapshot["decision"]]
            if best_signal_snapshot.get("contract_label"):
                signal_parts.append(best_signal_snapshot["contract_label"])
            if best_signal_snapshot.get("timestamp_utc"):
                signal_parts.append(f"{best_signal_snapshot['timestamp_utc']} UTC")
            if best_signal_snapshot.get("edge_pct") is not None:
                signal_parts.append(f"edge {int(round(float(best_signal_snapshot['edge_pct']) * 100)):+d}%")
            lines.append(f"  🧠 Лучший сигнал дня: <b>{' | '.join(signal_parts)}</b>")
            if best_signal_snapshot.get("decision_reason"):
                lines.append(f"     {best_signal_snapshot['decision_reason']}")

        timeline = st.get("decision_timeline") or []
        if len(timeline) >= 2:
            short_timeline = []
            for entry in timeline[-3:]:
                point = f"{entry.get('timestamp_utc') or '--'} {entry.get('decision') or '?'}"
                if entry.get("contract_label"):
                    point += f" {entry['contract_label']}"
                short_timeline.append(point)
            if short_timeline:
                lines.append(f"  🕘 Последние смены мнения: <b>{'  →  '.join(short_timeline)}</b>")

        # ════════════════════════════════════════
        # ВЧЕРА (точность прогноза)
        # ════════════════════════════════════════
        stats_log = st.get("stats_log", [])
        if stats_log:
            last_stat = stats_log[-1]
            pred_max = last_stat.get("predicted_max")
            real_max = last_stat.get("real_max")
            error    = last_stat.get("error")
            if pred_max is not None and real_max is not None:
                acc_e = "✅" if abs(error) <= 0.5 else "⚠️" if abs(error) <= 1.5 else "❌"
                error_str = f"{error:+.1f}°C"
                lines.append(f"\n━━━━━━━━━━━━━━━━━━━━━━━━")
                lines.append(f"📊 Вчера: прогноз <b>{pred_max:.1f}</b> → факт <b>{real_max:.1f}°C</b> (ошибка {error_str}) {acc_e}")
                for expl in explain_forecast_day(last_stat)[:2]:
                    lines.append(f"  {expl}")
        else:
            lines.append(f"\n━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append("📊 Вчера: ⏳ данные накапливаются")

    if cfg.get("resolution_note"):
        lines.append(f"\n{cfg['resolution_note']}")

    lines.append(f"🔗 {cfg['source_url']}")
    return "\n".join(l for l in lines if l is not None)


def fetch_tomorrow_odds(icao, day_shift=1):
    """Тянет котировки Polymarket на целевой локальный день города."""
    cfg  = STATIONS[icao]
    city = cfg.get("polymarket_city", "")
    if not city:
        return {}
    local_now = datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])
    target_day = local_now + timedelta(days=day_shift)
    slug = make_polymarket_slug(city, target_day)
    now_ts = time.time()
    with _api_cache_lock:
        cached = _tomorrow_odds_cache.get(slug)
        if cached and (now_ts - cached["ts"] <= TOMORROW_ODDS_CACHE_TTL_SEC):
            return cached["data"]

    # Интерактивный запрос "завтра": лучше быстрый fallback, чем длинное ожидание.
    r = fetch(f"https://gamma-api.polymarket.com/events?slug={slug}", timeout=2.5, retries=0, retry_delay=0)
    if not r:
        if cached and (now_ts - cached["ts"] <= STALE_CACHE_MAX_AGE_SEC):
            return cached["data"]
        return {}
    try:
        data   = json.loads(r)
        events = data if isinstance(data, list) else [data]
        if not events or not events[0].get("markets"):
            return {}
        odds = {}
        for event in events:
            for mkt in event.get("markets", []):
                title = mkt.get("groupItemTitle", "").strip()
                if not title:
                    continue
                try:
                    outcomes = json.loads(mkt.get("outcomes", "[]"))
                    prices   = json.loads(mkt.get("outcomePrices", "[]"))
                except:
                    continue
                if "Yes" not in outcomes:
                    continue
                yes_idx = outcomes.index("Yes")
                if yes_idx >= len(prices):
                    continue
                yes_price = float(prices[yes_idx])
                if "or below" in title or "or lower" in title:
                    m = re.search(r'\d+', title)
                    key = f"≤{m.group()}" if m else title
                elif "or higher" in title or "or above" in title:
                    m = re.search(r'\d+', title)
                    key = f"≥{m.group()}" if m else title
                else:
                    key = title.replace("°C", "").strip()
                odds[key] = round(yes_price, 4)
        with _api_cache_lock:
            _tomorrow_odds_cache[slug] = {"ts": now_ts, "data": odds}
        return odds
    except Exception:
        if cached and (now_ts - cached["ts"] <= STALE_CACHE_MAX_AGE_SEC):
            return cached["data"]
        return {}


def build_tomorrow_verdict(icao, tmax, tmin, fh, fd, tmr_odds):
    """Словесное объяснение — почему будет такая температура завтра."""
    cfg     = STATIONS[icao]
    factors = []   # что способствует прогреву
    risks   = []   # что мешает

    # — Термодинамика: спред точки росы —
    if fh.get("dew_point") is not None and tmax is not None:
        spread = tmax - fh["dew_point"]
        if spread >= 15:
            factors.append(f"сухой воздух (разница между температурой и точкой росы {spread:.0f}°C) — прогрев пойдёт быстро")
        elif spread >= 7:
            factors.append(f"умеренная влажность (разница {spread:.0f}°C) не мешает нормальному прогреву")
        else:
            risks.append(f"высокая влажность (разница {spread:.0f}°C) — часть энергии уйдёт на испарение, прогрев замедлится")

    # — Облачность —
    cloud = fh.get("cloud_cover")
    if cloud is not None:
        if cloud < 20:
            factors.append("ясное небо — солнце будет греть максимально эффективно")
        elif cloud < 50:
            factors.append(f"частичная облачность ({cloud:.0f}%) умеренно снизит нагрев")
        elif cloud < 80:
            risks.append(f"значительная облачность ({cloud:.0f}%) ограничит солнечный прогрев")
        else:
            risks.append(f"сплошная облачность ({cloud:.0f}%) — нагрев от солнца минимален")

    # — Осадки —
    prob = fd.get("precip_prob") or 0
    psum = fd.get("precip_sum") or 0
    if prob >= 60:
        risks.append(f"высокий риск осадков ({prob:.0f}%, {psum:.1f}мм) — мокрая поверхность поглотит тепло испарением")
    elif prob >= 30:
        risks.append(f"умеренный риск осадков ({prob:.0f}%) может снизить максимум")

    # — Ветер и перенос воздуха —
    wind_spd = fh.get("wind_spd")
    wind_dir = fh.get("wind_dir")
    if wind_spd is not None and wind_dir is not None:
        wkmh = round(wind_spd)
        wd   = int(wind_dir) % 360
        sr   = cfg.get("wind_south_range", (135, 225))
        wr   = cfg.get("wind_west_range",  (255, 315))
        if sr[0] <= wd <= sr[1]:
            factors.append(f"южный ветер ({wkmh} км/ч) приносит более тёплый воздух")
        elif wr[0] <= wd <= wr[1]:
            risks.append(f"западный/морской ветер ({wkmh} км/ч) — охлаждающее влияние моря")
        elif wd <= 45 or wd >= 315:
            risks.append(f"северный ветер ({wkmh} км/ч) приносит более холодный воздух и снижает максимум")
        if wkmh > 40:
            factors.append(f"сильный ветер ({wkmh} км/ч) усилит перемешивание воздуха")

    # — Суточный перепад —
    if tmax is not None and tmin is not None:
        amp = tmax - tmin
        if amp >= 12:
            factors.append(f"большой перепад сутки ({amp:.1f}°C) — сухой континентальный день")
        elif amp <= 4:
            risks.append(f"малый перепад суток ({amp:.1f}°C) — пасмурно или влажно")

    # — Котировки рынка —
    if tmr_odds and tmax is not None:
        outcome = get_outcome(tmax, icao)
        key = outcome.replace("°C", "")
        p = tmr_odds.get(key)
        if p is not None:
            if p >= 0.65:
                factors.append(f"рынок Polymarket согласен: {outcome} с вероятностью {p:.0%}")
            elif p <= 0.20:
                risks.append(f"рынок оценивает наш исход {outcome} лишь в {p:.0%} — высокий риск расхождения")
            else:
                factors.append(f"рынок оценивает {outcome} в {p:.0%} — умеренная уверенность")

    lines = []
    if factors:
        lines.append("✅ <b>За прогноз:</b> " + "; ".join(factors))
    if risks:
        lines.append("⚠️ <b>Риски:</b> " + "; ".join(risks))
    return "\n".join(lines)


def build_tomorrow_analysis(icao):
    """Прогноз на завтра: температура + физика + котировки."""
    cfg  = STATIONS[icao]
    st   = state[icao]
    day_ctx = resolve_station_day_for_user(icao, user_day_shift=1)
    target_day_index = day_ctx["station_day_index"]
    if target_day_index < 0:
        target_day_index = 0

    fh = get_forecast_hour(icao, day=target_day_index)
    fd = get_daily_forecast(icao, day=target_day_index)

    if not fd:
        load_full_forecast(icao)
        fh = get_forecast_hour(icao, day=target_day_index)
        fd = get_daily_forecast(icao, day=target_day_index)
    sunlight_line = format_sunlight_line(fd)

    target_dt = day_ctx["station_target_date"]
    target_str = target_dt.strftime("%d.%m.%Y")

    if not fd:
        return f"⏳ {cfg['name']}: прогноз недоступен"

    # Для карточки "завтра" важна физика около дневного пика, а не текущий час.
    # Особенно это критично для Tokyo/Shanghai, где пользовательское "завтра"
    # может уже быть локальным "сегодня" у аэропорта.
    peak_hour = 14
    solar_peak = fd.get("solar_peak")
    if solar_peak:
        try:
            peak_hour = int(str(solar_peak).split(":")[0])
        except Exception:
            peak_hour = 14
    peak_fh = get_forecast_at_local_hour(icao, peak_hour, day=target_day_index)
    if peak_fh:
        fh = peak_fh
    satellite_info = get_satellite_heating_info(
        icao,
        local_hour=peak_hour,
        day=target_day_index,
        fallback_fh=fh,
    )

    tmax = fd.get("tmax_model")
    tmin = fd.get("tmin_model")

    # Ансамбль моделей на целевой локальный день станции.
    model_maxes_by_day = st.get("model_maxes_by_day", {})
    if target_day_index <= 0:
        model_maxes_tmr = st.get("model_maxes", {})
    else:
        model_maxes_tmr = model_maxes_by_day.get(target_day_index) or st.get("model_maxes_tomorrow", {})
    models = {}
    if model_maxes_tmr.get("gfs_seamless"):
        models["GFS"] = model_maxes_tmr["gfs_seamless"]
    if model_maxes_tmr.get("ecmwf_ifs025"):
        models["ECMWF"] = model_maxes_tmr["ecmwf_ifs025"]
    if model_maxes_tmr.get("icon_seamless"):
        models["ICON"] = model_maxes_tmr["icon_seamless"]
    # Региональные модели для Азии
    if icao == "RJTT" and model_maxes_tmr.get("jma_msm"):
        models["JMA MSM"] = model_maxes_tmr["jma_msm"]
    if icao == "ZSPD" and model_maxes_tmr.get("cma_grapes_global"):
        models["CMA GRAPES"] = model_maxes_tmr["cma_grapes_global"]
    # Fallback: если model_maxes_tmr пуст — используем Open-Meteo daily
    if not models and tmax is not None:
        models["Open-Meteo"] = tmax

    # Финальный прогноз: если есть multi-model данные, используем их как ансамбль.
    model_values = [v for v in models.values() if v is not None]
    tmax_ensemble = (sum(model_values) / len(model_values)) if model_values else tmax

    tmr_odds = fetch_tomorrow_odds(icao, day_shift=max(target_day_index, 0))

    today_max = st.get("day_max")
    outcome   = get_outcome(tmax_ensemble, icao) if tmax_ensemble is not None else "?"
    d_current = st.get("last_metar")
    primary_temp = None
    if d_current:
        primary_temp, _ = get_temp(d_current)
        if st.get("wu_temp") is not None:
            primary_temp = float(st["wu_temp"])
    nearby = get_nearby_for_card(icao)
    nowcast_tmr = compute_nowcast_risk(
        fh=fh,
        fd=fd,
        pressure_history=st.get("pressure_history", []),
        temp_history=st.get("temp_history", []),
        factors=st.get("last_factors", {}),
        external_obs=st.get("last_wu_obs"),
        station_obs={
            "temp": primary_temp,
            "sky": (st.get("last_metar") or {}).get("sky"),
            "phenomena": (st.get("last_metar") or {}).get("phenomena"),
            "wind_dir": (st.get("last_metar") or {}).get("wind_dir"),
            "wind_kt": (st.get("last_metar") or {}).get("wind_kt"),
        },
        wind_history=st.get("wind_history", []),
    )

    # ══ ЗАГОЛОВОК ══
    lines = [f"🔮 <b>{cfg['name']} — ЗАВТРА ({target_str})</b>"]
    if day_ctx.get("relation_note"):
        lines.append(f"🕐 По твоему времени это завтра, а по местному времени города — уже сегодня.")
    if sunlight_line:
        lines.append(f"☀️ {sunlight_line}")

    # ══ ПРОГНОЗ ТЕМПЕРАТУРЫ ══
    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("🌡️ <b>ПРОГНОЗ ТЕМПЕРАТУРЫ</b>")

    if tmax_ensemble is not None:
        # Сравнение с сегодня
        today_str = ""
        if today_max is not None:
            diff = tmax_ensemble - today_max
            if abs(diff) < 0.5:
                today_str = f" (похоже на сегодня {today_max:.1f}°C)"
            elif diff > 0:
                today_str = f" (↑ теплее на {diff:.1f}°C vs сегодня {today_max:.1f}°C)"
            else:
                today_str = f" (↓ холоднее на {abs(diff):.1f}°C vs сегодня {today_max:.1f}°C)"

        lines.append(f"  🎯 <b>MAX: {tmax_ensemble:.1f}°C → {outcome}</b>{today_str}")

    if tmin is not None:
        lines.append(f"  🌙 MIN: <b>{tmin:.1f}°C</b>")

    # Модели строкой (только отклонения показываем)
    model_vals = [f"{k} {v:.1f}" for k, v in models.items()]
    if model_vals:
        lines.append(f"  📡 {' | '.join(model_vals)}")

    # Разброс моделей
    all_vals = [v for v in models.values() if v is not None]
    if len(all_vals) >= 2:
        spread = max(all_vals) - min(all_vals)
        conf_e = "🟢" if spread < 0.8 else "🟡" if spread < 1.5 else "🔴"
        lines.append(f"  Разброс моделей: {conf_e} ±{spread:.1f}°C")

    factors_list, risks_list = build_tomorrow_key_factors(cfg, fh, fd, tmax_ensemble)

    if factors_list or risks_list or satellite_info.get("line"):
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("⚡ <b>КЛЮЧЕВЫЕ ФАКТОРЫ</b>")
        if satellite_info.get("line"):
            lines.append(f"  🛰 {satellite_info['line']}")
        if factors_list:
            lines.append("  ✅ " + " | ".join(factors_list))
        if risks_list:
            lines.append("  ⚠️ " + " | ".join(risks_list))

    context_lines = [
        f"  {line}"
        for line in build_tomorrow_decision_context_lines(
            tmax_ensemble=tmax_ensemble,
            today_max=today_max,
            model_values=list(models.values()),
        )
    ]
    if context_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🧭 <b>КОНТЕКСТ РЕШЕНИЯ</b>")
        lines.extend(context_lines)

    compact_lines = [
        f"  {line}"
        for line in build_compact_expert_signal(
            predicted_max=tmax_ensemble,
            hist_stats=st.get("hist_stats"),
            primary_temp=primary_temp,
            nearby=nearby,
            wu_temp=st.get("wu_temp"),
            pws_temp=st.get("pws_temp"),
            nowcast_info=nowcast_tmr,
        )
    ]
    if compact_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🧩 <b>КРАТКИЙ ЭКСПЕРТНЫЙ ВЫВОД</b>")
        lines.extend(compact_lines)
        external_nowcast_reasons = [
            reason for reason in (nowcast_tmr.get("reasons") or [])
            if "внешн" in str(reason).lower()
        ]
        if external_nowcast_reasons:
            lines.append(f"  🌐 External nowcast: {external_nowcast_reasons[0]}")

    # — TAF TX (если покрывает завтра) —
    taf_tmr_plan_lines = []
    if st.get("last_taf_raw"):
        taf_target_day = target_dt.day
        taf_tmr = parse_taf_tomorrow(st["last_taf_raw"], taf_target_day)
        peak_hour_utc = (peak_hour - cfg.get("utc_offset", 0)) % 24
        taf_tmr_plan_lines = build_taf_timeline(
            st["last_taf_raw"],
            target_day=taf_target_day,
            peak_hour_utc=peak_hour_utc,
            label="на целевой день",
            max_lines=2,
        )
        if taf_tmr and taf_tmr.get("tx") is not None:
            taf_tx = taf_tmr["tx"]
            if tmax_ensemble is not None:
                diff_taf = tmax_ensemble - taf_tx
                mark = "✅" if abs(diff_taf) <= 1.5 else f"⚠️ расходимся {abs(diff_taf):.0f}°C"
            else:
                mark = ""
            lines.append(f"  📋 TAF TX={taf_tx}°C {mark}")
            if taf_tmr.get("phenomena"):
                for p in taf_tmr["phenomena"]:
                    lines.append(f"  ⚠️ TAF: {p}")
    for taf_line in taf_tmr_plan_lines[:1]:
        if "явных опасных изменений" not in taf_line:
            lines.append(f"  {taf_line}")

    # ══ КОТИРОВКИ ══
    if tmr_odds:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("💰 <b>КОТИРОВКИ POLYMARKET</b>")
        top = sorted(tmr_odds.items(), key=lambda x: -x[1])[:6]
        for key, price in top:
            marker = " ◄ наш прогноз" if tmax_ensemble is not None and key == outcome.replace("°C","") else ""
            bar = "█" * int(price * 10)
            lines.append(f"  {key}°C: <b>{price:.0%}</b> {bar}{marker}")

        # Edge detection для завтра
        if tmax_ensemble is not None:
            our_key = outcome.replace("°C","")
            market_p = tmr_odds.get(our_key)
            if market_p is not None and market_p < 0.25:
                lines.append(f"\n  💹 <b>ЭДЖ:</b> рынок даёт {our_key}°C за {market_p:.0%}, наш прогноз → туда!")
            elif market_p is not None and market_p > 0.75:
                lines.append(f"\n  ⚠️ Рынок перегрет ({our_key}°C = {market_p:.0%}) — осторожно!")

    if not cfg.get("polymarket_city"):
        lines.append("  ⚠️ Polymarket не отслеживает этот город")

    # ══ МНЕНИЕ ЭКСПЕРТА (ЗАВТРА) ══
    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("🧠 <b>МНЕНИЕ ЭКСПЕРТА</b> <i>(прогноз ~24ч, погрешность ±1.5°C)</i>")

    exp = build_tomorrow_expert_lines(
        cfg=cfg,
        icao=icao,
        fh=fh,
        fd=fd,
        models=models,
        tmax_ensemble=tmax_ensemble,
        today_max=today_max,
        tmr_odds=tmr_odds,
        get_outcome=get_outcome,
        analyze_cape=analyze_cape,
        analyze_cloud_type=analyze_cloud_type,
        analyze_soil_moisture=analyze_soil_moisture,
        analyze_sea_breeze=analyze_sea_breeze,
    )

    for line in exp:
        lines.append(f"  {line}")
    if satellite_info.get("expert_line"):
        lines.append(f"  🛰 {satellite_info['expert_line']}")

    lines.append(f"\n🔗 {cfg['source_url']}")
    return "\n".join(l for l in lines if l is not None)

# ─────────────────────────────────────────────────────────
# POLYMARKET WEATHER MARKETS MONITORING
# ─────────────────────────────────────────────────────────

def build_polymarket_opportunities(compact: bool = True):
    """Сводка value по городам на базе нашего market_distribution_engine."""
    lines = [f"🎯 <b>VALUE SCAN | {datetime.now().strftime('%H:%M')}</b>"]
    ranked_rows = []
    fallback_reason = None

    try:
        for icao in STATIONS:
            st = state.get(icao, {})
            forecast_decision = get_forecast_decision(icao)
            predicted = (forecast_decision or {}).get("final_max")
            confidence = (forecast_decision or {}).get("confidence")
            if confidence is None:
                confidence = st.get("confidence")
            live_odds = st.get("live_odds") or {}

            if not live_odds:
                try:
                    fetch_live_odds(icao, force=True)
                    live_odds = state.get(icao, {}).get("live_odds") or {}
                except Exception:
                    live_odds = {}

            if not live_odds or predicted is None or confidence is None:
                continue

            ctx = _get_trading_context(icao) or {}
            opportunity_info = compute_temperature_market_opportunities(
                live_odds=live_odds,
                predicted_temp=predicted,
                confidence=confidence,
                model_spread=ctx.get("model_spread"),
                hours_to_peak=ctx.get("hours_to_peak"),
                locked=bool(ctx.get("locked")),
                safety_priority=int((st.get("last_safety_audit") or {}).get("max_priority") or 0),
            )
            items = opportunity_info.get("items") or []
            if not items:
                continue

            top_item = items[0]
            ranked_rows.append(
                {
                    "icao": icao,
                    "name": STATIONS[icao].get("name", icao),
                    "predicted": float(predicted),
                    "confidence": float(confidence),
                    "summary": opportunity_info.get("summary"),
                    "top_item": top_item,
                    "items": items,
                }
            )

        ranked_rows.sort(key=lambda row: float(row["top_item"].get("score", 0.0)), reverse=True)

        if ranked_rows:
            limit = 3 if compact else 5
            lines.append(f"\n✅ Найдено {len(ranked_rows)} городов с value по распределению")
            if compact:
                lines.append("ℹ️ Показаны только 3 лучших сигнала")
            for i, row in enumerate(ranked_rows[:limit], 1):
                item = row["top_item"]
                market_pct = int(round(float(item["market_prob"]) * 100))
                our_pct = int(round(float(item["our_prob"]) * 100))
                edge_pct = int(round(float(item["edge_pct"]) * 100))
                lines.append(
                    f"\n{i}. <b>{row['name']}</b> | прогноз {row['predicted']:.1f}°C | conf {int(round(row['confidence']))}%"
                )
                lines.append(
                    f"   {item['contract_label']}°C: рынок {market_pct}% → наш риск {our_pct}% "
                    f"(edge {edge_pct:+d}%)"
                )
                lines.append(f"   {item['label']}")
        else:
            fallback_reason = "market_distribution_engine не нашёл явного value на текущем срезе"

    except Exception as e:
        fallback_reason = f"ошибка распределительного сканера: {e}"

    if not ranked_rows:
        lines.append("\n⚠️ " + (fallback_reason or "Нет активных opportunities на текущем срезе"))
        lines.append("ℹ️ Если нужно, можно запросить полный режим через /pm full.")

        if not compact:
            try:
                from polymarket_monitor import monitor_weather_markets

                forecasts = {}
                for icao in STATIONS:
                    st = state[icao]
                    fd = st.get("last_daily_forecast", {})
                    if fd:
                        forecasts[icao] = {
                            "tmax": fd.get("tmax_model"),
                            "tmin": fd.get("tmin_model"),
                        }

                opportunities = monitor_weather_markets(forecasts, verbose=False)
                if opportunities:
                    lines.append("\n🔁 Фоллбек: найдено внешним монитором")
                    for i, opp in enumerate(opportunities[:3], 1):
                        city_name = opp.get("city", "?")
                        edge = float(opp.get("edge", 0.0)) * 100
                        threshold = opp.get("threshold", "?")
                        lines.append(f"  {i}. <b>{city_name}</b> → {threshold}°C | edge {edge:+.1f}%")
            except Exception as e:
                lines.append(f"\n⚠️ Fallback monitor error: {e}")

    return "\n".join(lines)

def build_odds_all():
    lines = [f"💰 <b>КОТИРОВКИ vs ДАННЫЕ | {datetime.now().strftime('%H:%M')}</b>"]
    for icao in STATIONS:
        cfg   = STATIONS[icao]
        st    = state[icao]
        d     = st["last_metar"]
        if not d: continue
        temp, _ = get_temp(d)
        dm   = st["day_max"]
        pred = get_forecast_value(icao)
        cur_out = get_outcome(dm if dm is not None else temp, icao)
        pr_out  = get_outcome(pred, icao) if pred is not None else "?"

        odds = get_odds(icao)
        odds_note = odds_age_str(icao)

        lines += [
            f"\n<b>{cfg['name']}</b> T={temp:.1f}°C | Прогноз: {pr_out}",
            f"<i>{odds_note}</i>",
        ]

        if odds:
            # Сортируем по убыванию вероятности
            for key, price in sorted(odds.items(), key=lambda x: -x[1]):
                is_cur  = key in cur_out or cur_out.replace("°C", "") == key
                is_pred = pred is not None and (key in pr_out or pr_out.replace("°C", "") == key)
                mark = ""
                if is_pred and not is_cur: mark = " ◄ ПРОГНОЗ"
                if is_cur:                 mark = " ◄ ТЕКУЩИЙ"
                bar  = "█" * int(price * 15)
                lines.append(f"  {key}°C: {price:.0%} {bar}{mark}")

            # Edge detection
            pk = pr_out.replace("°C", "")
            p  = odds.get(pk)
            if p is not None and p < 0.15:
                lines.append(f"  🚀 EDGE: рынок даёт {pk}°C за {p:.0%}, наш прогноз — туда!")
            elif p is not None and p > 0.5:
                lines.append(f"  ⚠️ Рынок переоценил {pk}°C ({p:.0%}) — осторожно!")
        else:
            lines.append("  ⚠️ Живые котировки недоступны (Polymarket API)")

        if cfg.get("resolution_note"):
            lines.append(f"  {cfg['resolution_note']}")

    return "\n".join(lines)

def build_stats_report():
    """Статистика точности прогнозов по городам."""
    lines = [f"📊 <b>СТАТИСТИКА ТОЧНОСТИ | {datetime.now().strftime('%d.%m.%Y')}</b>"]

    for icao in STATIONS:
        cfg = STATIONS[icao]
        st = state[icao]
        logs = st.get("stats_log", [])

        if not logs:
            lines.append(f"\n<b>{cfg['name']}:</b> нет данных (новый город)")
            continue

        # Вычисляем средние ошибки
        errors = [log["error"] for log in logs]
        avg_error = sum(errors) / len(errors)
        abs_errors = [abs(e) for e in errors]
        avg_abs_error = sum(abs_errors) / len(abs_errors)
        max_error = max(abs_errors)

        lines.append(f"\n<b>{cfg['name']}:</b> ({len(logs)} дн)")
        lines.append(f"  Средняя ошибка: {avg_error:+.2f}°C")
        lines.append(f"  Средняя абс ошибка: {avg_abs_error:.2f}°C")
        lines.append(f"  Максимальная ошибка: {max_error:.1f}°C")

        perf = summarize_station_performance(logs)
        if perf and perf.get("decision_counts"):
            decision_counts = perf["decision_counts"]
            decision_parts = []
            for key in ("BUY", "WAIT", "NO_TRADE", "REDUCE"):
                if decision_counts.get(key):
                    label = key.replace("_", " ")
                    decision_parts.append(f"{label} {decision_counts[key]}")
            if decision_parts:
                lines.append(f"  Решения: {' | '.join(decision_parts)}")

            verdict_counts = perf.get("verdict_counts", {})
            buy_good = verdict_counts.get("BUY:good")
            buy_bad = verdict_counts.get("BUY:bad")
            if buy_good or buy_bad:
                lines.append(f"  BUY good/bad: {buy_good or 0}/{buy_bad or 0}")

            top_consensus_failure = perf.get("top_consensus_failure")
            if top_consensus_failure:
                lines.append(f"  Частая проблема consensus: {top_consensus_failure[0]} ({top_consensus_failure[1]})")

            top_nowcast_failure = perf.get("top_nowcast_failure")
            if top_nowcast_failure:
                lines.append(f"  Частая проблема nowcast: {top_nowcast_failure[0]} ({top_nowcast_failure[1]})")

        # Последние 3 дня
        if logs:
            lines.append(f"  Последний день: {logs[-1]['date']} = {logs[-1]['real_max']}°C (прогноз {logs[-1]['predicted_max']}°C, ошибка {logs[-1]['error']:+.1f}°C)")
            for summary_line in summarize_recent_post_analysis(logs, limit=2):
                lines.append(f"  {summary_line}")
            for boundary_line in summarize_recent_boundary_days(logs, limit=1):
                lines.append(f"  {boundary_line}")

    lines.append("\n📝 Полная статистика обновляется ежедневно.")
    lines.append("Полный отчет раскрывается по мере накопления дневной истории.")

    return "\n".join(lines)


def build_performance_report():
    """Отдельный отчёт по качеству решений бота."""
    stats_by_station = {
        icao: state[icao].get("stats_log", [])
        for icao in STATIONS
        if state[icao].get("stats_log")
    }
    boundary_records = []
    for icao, logs in stats_by_station.items():
        for record in logs:
            enriched_record = dict(record)
            enriched_record["station_code"] = icao
            boundary_records.append(enriched_record)

    boundary_records.sort(
        key=lambda item: (
            str(item.get("date") or ""),
            str(item.get("station_code") or ""),
        )
    )
    summary = summarize_network_performance(stats_by_station)
    lines = [f"📈 <b>КАЧЕСТВО РЕШЕНИЙ | {datetime.now().strftime('%d.%m.%Y')}</b>"]

    if not summary:
        lines.append("")
        lines.append("⏳ Для performance-отчёта пока мало данных.")
        lines.append("Новые дневные записи уже сохраняют BUY / WAIT / NO TRADE и контекст решения.")
        return "\n".join(lines)

    decision_counts = summary.get("decision_counts", {})
    verdict_counts = summary.get("verdict_counts", {})
    pattern_labels = {
        "consensus:confirmed": "сигнал подтверждён станциями",
        "consensus:soft_confirmed": "сигнал в целом подтверждён",
        "consensus:mixed": "станции расходятся",
        "consensus:local_hotspot": "локальный перегрев станции",
        "consensus:local_cool_bias": "локальное холодное смещение",
        "nowcast:low": "спокойный nowcast",
        "nowcast:medium": "средний nowcast-риск",
        "nowcast:high": "высокий nowcast-риск",
        "boundary:safe_boundary": "далеко от границы контракта",
        "boundary:close_boundary": "близко к границе контракта",
        "boundary:near_boundary": "почти на границе контракта",
        "anomaly:very_warm": "очень тёплый сценарий",
        "anomaly:very_cold": "очень холодный сценарий",
        "anomaly:warm": "тёплый сценарий",
        "anomaly:cold": "холодный сценарий",
    }

    def verdict_line(decision_key, label):
        good = verdict_counts.get(f"{decision_key}:good", 0)
        bad = verdict_counts.get(f"{decision_key}:bad", 0)
        mixed = verdict_counts.get(f"{decision_key}:mixed", 0)
        if not (good or bad or mixed):
            return None
        parts = [f"good {good}", f"bad {bad}"]
        if mixed:
            parts.append(f"mixed {mixed}")
        return f"  {label}: " + " | ".join(parts)

    lines.append("")
    lines.append(
        f"Всего дней: <b>{summary['sample_size']}</b> | "
        f"средняя ошибка <b>{summary['avg_error']:+.2f}°C</b> | "
        f"MAE <b>{summary['mae']:.2f}°C</b>"
    )

    decision_parts = []
    for key in ("BUY", "WAIT", "NO_TRADE", "REDUCE"):
        if decision_counts.get(key):
            decision_parts.append(f"{key.replace('_', ' ')} {decision_counts[key]}")
    if decision_parts:
        lines.append("Решения: " + " | ".join(decision_parts))
    else:
        lines.append("Решения: ⏳ старые записи ещё без enriched decision-лога")
    ext_veto = int(summary.get("external_nowcast_veto_count", 0))
    if ext_veto:
        lines.append(f"External nowcast veto: {ext_veto}")

    lines.append("")
    lines.append("<b>Насколько хорошо сработали решения</b>")
    for key, label in (
        ("BUY", "BUY"),
        ("WAIT", "WAIT"),
        ("NO_TRADE", "NO TRADE"),
        ("REDUCE", "REDUCE"),
    ):
        line = verdict_line(key, label)
        if line:
            lines.append(line)

    top_consensus_failure = summary.get("top_consensus_failure")
    top_nowcast_failure = summary.get("top_nowcast_failure")
    if top_consensus_failure or top_nowcast_failure:
        lines.append("")
        lines.append("<b>Где сигнал чаще ломается</b>")
        if top_consensus_failure:
            lines.append(
                f"  Consensus: {top_consensus_failure[0]} "
                f"({top_consensus_failure[1]})"
            )
        if top_nowcast_failure:
            lines.append(
                f"  Nowcast: {top_nowcast_failure[0]} "
                f"({top_nowcast_failure[1]})"
            )

    strong_patterns = summary.get("top_strong_patterns", [])
    weak_patterns = summary.get("top_weak_patterns", [])
    if strong_patterns or weak_patterns:
        lines.append("")
        lines.append("<b>Когда боту особенно можно верить</b>")
        if strong_patterns:
            for tag, count in strong_patterns[:3]:
                lines.append(f"  ✅ {pattern_labels.get(tag, tag)} ({count})")
        else:
            lines.append("  ⏳ Пока мало enriched-истории для сильных паттернов")

        lines.append("")
        lines.append("<b>Когда лучше быть осторожнее</b>")
        if weak_patterns:
            for tag, count in weak_patterns[:3]:
                lines.append(f"  ⚠️ {pattern_labels.get(tag, tag)} ({count})")
        else:
            lines.append("  ⏳ Пока мало enriched-истории для слабых паттернов")

    boundary_lines = []
    for record in reversed(boundary_records):
        record_lines = explain_boundary_day(record)
        if not record_lines:
            continue
        cfg = STATIONS.get(record.get("station_code"), {"name": record.get("station_code", "station")})
        boundary_lines.append(
            f"  🧱 {cfg['name']} | {record.get('date', 'день')}: {record_lines[0]}"
        )
        if len(record_lines) > 1:
            boundary_lines.append(f"     {record_lines[1]}")
        if len(boundary_lines) >= 6:
            break
    if boundary_lines:
        lines.append("")
        lines.append("<b>Пограничные late-day дни</b>")
        lines.extend(boundary_lines)

    station_rows = summary.get("station_rows", [])
    if station_rows:
        lines.append("")
        lines.append("<b>По городам</b>")
        for row in station_rows:
            cfg = STATIONS.get(row["station_code"], {"name": row["station_code"]})
            station_decisions = row.get("decision_counts", {})
            buy_good = row.get("verdict_counts", {}).get("BUY:good", 0)
            buy_bad = row.get("verdict_counts", {}).get("BUY:bad", 0)
            decision_text = []
            for key in ("BUY", "WAIT", "NO_TRADE"):
                count = station_decisions.get(key)
                if count:
                    decision_text.append(f"{key.replace('_', ' ')} {count}")
            detail = " | ".join(decision_text) if decision_text else "решений мало"
            buy_text = f" | BUY {buy_good}/{buy_bad}" if (buy_good or buy_bad) else ""
            lines.append(
                f"  {cfg['name']}: MAE {row['mae']:.2f}°C | "
                f"{detail}{buy_text}"
            )

    lines.append("")
    lines.append("📝 Полные verdict-метрики будут раскрываться по мере накопления новых дней с enriched-логом.")
    return "\n".join(lines)

# ─────────────────────────────────────────────────────────
# ОБРАБОТКА КОМАНД
# ─────────────────────────────────────────────────────────

def handle_callback(callback_id, chat_id, data):
    answer_callback(callback_id)
    print(f"  [CALLBACK] data={data} chat={chat_id}")
    try:
        city_callbacks = {cfg["cmd"]: icao for icao, cfg in STATIONS.items()}
        if data in city_callbacks:
            print(f"    -> build_station_analysis({city_callbacks[data]})")
            send_station_analysis_card(city_callbacks[data], chat_id)
            return
        if str(data).startswith(("details_", "detail_", "signals_")):
            _, _, city_key = str(data).partition("_")
            icao = city_callbacks.get(city_key) or COMMAND_TO_ICAO.get(city_key)
            if icao:
                print(f"    -> build_station_analysis({icao}, detailed=True)")
                send_station_analysis_card(icao, chat_id, detailed=True)
            else:
                send_tg("⚠️ Не понял город для подробного разбора.", chat_id)
            return

        if data == "menu":
            print(f"    -> send_menu")
            send_menu(chat_id)
        elif data == "all":
            print(f"    -> build_full_summary")
            msg = build_full_summary()
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "msk":
            print(f"    -> build_station_analysis(UUWW)")
            msg = build_station_analysis("UUWW")
            print(f"    -> msg length={len(msg) if msg else 0} msg[:100]={msg[:100] if msg else 'NONE'}")
            send_tg(msg, chat_id)
        elif data == "tlv":
            print(f"    -> build_station_analysis(LLBG)")
            msg = build_station_analysis("LLBG")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "ist":
            print(f"    -> build_station_analysis(LTFM)")
            msg = build_station_analysis("LTFM")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "lnd":
            print(f"    -> build_station_analysis(EGLC)")
            msg = build_station_analysis("EGLC")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "sgh":
            print(f"    -> build_station_analysis(ZSPD)")
            msg = build_station_analysis("ZSPD")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "tky":
            print(f"    -> build_station_analysis(RJTT)")
            msg = build_station_analysis("RJTT")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "muc":
            print(f"    -> build_station_analysis(EDDM)")
            msg = build_station_analysis("EDDM")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "par":
            print(f"    -> build_station_analysis(LFPG)")
            msg = build_station_analysis("LFPG")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "war":
            print(f"    -> build_station_analysis(EPWA)")
            msg = build_station_analysis("EPWA")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "ams":
            print(f"    -> build_station_analysis(EHAM)")
            msg = build_station_analysis("EHAM")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "mad":
            print(f"    -> build_station_analysis(LEMD)")
            msg = build_station_analysis("LEMD")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "ank":
            print(f"    -> build_station_analysis(LTAC)")
            msg = build_station_analysis("LTAC")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "hel":
            print(f"    -> build_station_analysis(EFHK)")
            msg = build_station_analysis("EFHK")
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "tomorrow":
            keyboard = {
                "inline_keyboard": [
                    [
                        {"text": "🇷🇺 Moscow",    "callback_data": "tomorrow_msk"},
                        {"text": "🇮🇱 Tel Aviv",  "callback_data": "tomorrow_tlv"},
                    ],
                    [
                        {"text": "🇹🇷 Istanbul",  "callback_data": "tomorrow_ist"},
                        {"text": "🇬🇧 London",    "callback_data": "tomorrow_lnd"},
                    ],
                    [
                        {"text": "🇨🇳 Shanghai",  "callback_data": "tomorrow_sgh"},
                        {"text": "🇯🇵 Tokyo",     "callback_data": "tomorrow_tky"},
                    ],
                    [
                        {"text": "🇩🇪 Munich",    "callback_data": "tomorrow_muc"},
                        {"text": "🇫🇷 Paris",     "callback_data": "tomorrow_par"},
                    ],
                    [
                        {"text": "🇵🇱 Warsaw",    "callback_data": "tomorrow_war"},
                        {"text": "🇳🇱 Amsterdam", "callback_data": "tomorrow_ams"},
                    ],
                    [
                        {"text": "🇪🇸 Madrid",    "callback_data": "tomorrow_mad"},
                        {"text": "🇹🇷 Ankara",    "callback_data": "tomorrow_ank"},
                    ],
                    [
                        {"text": "🇫🇮 Helsinki",  "callback_data": "tomorrow_hel"},
                        {"text": "🔙 Назад",      "callback_data": "menu"},
                    ],
                ]
            }
            tg_api("sendMessage", {
                "chat_id": chat_id,
                "text": "🔮 <b>Прогноз на ЗАВТРА — выбери город</b>",
                "parse_mode": "HTML",
                "reply_markup": keyboard
            })
        elif data == "tomorrow_msk":
            try:
                msg = build_tomorrow_analysis("UUWW")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Moscow: ошибка ({e})", chat_id)
        elif data == "tomorrow_tlv":
            try:
                msg = build_tomorrow_analysis("LLBG")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Tel Aviv: ошибка ({e})", chat_id)
        elif data == "tomorrow_ist":
            try:
                msg = build_tomorrow_analysis("LTFM")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Istanbul: ошибка ({e})", chat_id)
        elif data == "tomorrow_lnd":
            try:
                msg = build_tomorrow_analysis("EGLC")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ London: ошибка ({e})", chat_id)
        elif data == "tomorrow_sgh":
            try:
                msg = build_tomorrow_analysis("ZSPD")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Shanghai: ошибка ({e})", chat_id)
        elif data == "tomorrow_tky":
            try:
                msg = build_tomorrow_analysis("RJTT")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Tokyo: ошибка ({e})", chat_id)
        elif data == "tomorrow_muc":
            try:
                msg = build_tomorrow_analysis("EDDM")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Munich: ошибка ({e})", chat_id)
        elif data == "tomorrow_par":
            try:
                msg = build_tomorrow_analysis("LFPG")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Paris: ошибка ({e})", chat_id)
        elif data == "tomorrow_war":
            try:
                msg = build_tomorrow_analysis("EPWA")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Warsaw: ошибка ({e})", chat_id)
        elif data == "tomorrow_ams":
            try:
                msg = build_tomorrow_analysis("EHAM")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Amsterdam: ошибка ({e})", chat_id)
        elif data == "tomorrow_mad":
            try:
                msg = build_tomorrow_analysis("LEMD")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Madrid: ошибка ({e})", chat_id)
        elif data == "tomorrow_ank":
            try:
                msg = build_tomorrow_analysis("LTAC")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Ankara: ошибка ({e})", chat_id)
        elif data == "tomorrow_hel":
            try:
                msg = build_tomorrow_analysis("EFHK")
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Helsinki: ошибка ({e})", chat_id)
        elif data == "polymarket":
            try:
                msg = build_polymarket_opportunities()
                send_tg(msg, chat_id)
            except Exception as e:
                send_tg(f"⚠️ Polymarket: ошибка ({e})", chat_id)
        elif data == "stats":
            send_tg(build_stats_report(), chat_id)
        elif data == "performance":
            send_tg(build_performance_report(), chat_id)
        elif data == "hide_menu":
            hide_reply_keyboard(chat_id)
    except Exception as e:
        import traceback
        print(f"  [CALLBACK ERROR] {e}")
        print(traceback.format_exc())

# Текстовые кнопки нижнего меню → команды
REPLY_BTN = {
    "🌍 все города":  "all",
    "💰 котировки":   "odds",
    "🇷🇺 moscow":     "msk",
    "🇮🇱 tel aviv":   "tlv",
    "🇹🇷 istanbul":   "ist",
    "🇬🇧 london":     "lnd",
    "🇨🇳 shanghai":   "sgh",
    "🇯🇵 tokyo":      "tky",
    "🇩🇪 munich":     "muc",
    "🇫🇷 paris":      "par",
    "🇵🇱 warsaw":     "war",
    "🇳🇱 amsterdam":   "ams",
    "🇪🇸 madrid":      "mad",
    "🇹🇷 ankara":      "ank",
    "🇫🇮 helsinki":    "hel",
    "📊 анализ":      "menu",
    "📊 статистика":  "stats",
    "📈 решения":     "performance",
    "🔮 завтра":      "tomorrow",
    "🔄 обновить":    "menu",
    "➖ скрыть меню": "hide_menu",
}

COMMAND_TO_ICAO = {
    "msk": "UUWW", "moscow": "UUWW",
    "tlv": "LLBG", "telaviv": "LLBG",
    "ist": "LTFM", "istanbul": "LTFM",
    "lnd": "EGLC", "london": "EGLC",
    "sgh": "ZSPD", "shanghai": "ZSPD",
    "tky": "RJTT", "tokyo": "RJTT",
    "muc": "EDDM", "munich": "EDDM",
    "par": "LFPG", "paris": "LFPG",
    "war": "EPWA", "warsaw": "EPWA",
    "ams": "EHAM", "amsterdam": "EHAM",
    "mad": "LEMD", "madrid": "LEMD",
    "ank": "LTAC", "ankara": "LTAC",
    "hel": "EFHK", "helsinki": "EFHK",
}

def handle_command(chat_id, text):
    register_chat_id(chat_id)
    # Проверяем кнопки нижнего меню
    key = text.strip().lower()
    if key in REPLY_BTN:
        handle_callback("", chat_id, REPLY_BTN[key])
        return

    cmd = text.strip().lower().split()[0]
    clean_cmd = cmd.lstrip("/")
    if clean_cmd.startswith(("details_", "detail_", "signals_")):
        _, _, city_key = clean_cmd.partition("_")
        icao = COMMAND_TO_ICAO.get(city_key)
        if icao:
            send_station_analysis_card(icao, chat_id, detailed=True)
        else:
            send_tg("⚠️ Не понял город для подробного разбора. Пример: /details_tky", chat_id)
        return
    if cmd.startswith("/") and clean_cmd in COMMAND_TO_ICAO:
        send_station_analysis_card(COMMAND_TO_ICAO[clean_cmd], chat_id)
        return

    if cmd in ["/help", "/start", "/menu"]:
        send_menu(chat_id)
        send_reply_keyboard(chat_id)
    elif cmd in ["/hide", "/hide_menu"]:
        hide_reply_keyboard(chat_id)
    elif cmd == "/all":
        send_tg(build_full_summary(), chat_id)
    elif cmd in ["/msk", "/moscow"]:
        send_tg(build_station_analysis("UUWW"), chat_id)
    elif cmd in ["/tlv", "/telaviv"]:
        send_tg(build_station_analysis("LLBG"), chat_id)
    elif cmd in ["/ist", "/istanbul"]:
        send_tg(build_station_analysis("LTFM"), chat_id)
    elif cmd in ["/lnd", "/london"]:
        send_tg(build_station_analysis("EGLC"), chat_id)
    elif cmd in ["/sgh", "/shanghai"]:
        send_tg(build_station_analysis("ZSPD"), chat_id)
    elif cmd in ["/tky", "/tokyo"]:
        send_tg(build_station_analysis("RJTT"), chat_id)
    elif cmd in ["/muc", "/munich"]:
        send_tg(build_station_analysis("EDDM"), chat_id)
    elif cmd in ["/par", "/paris"]:
        send_tg(build_station_analysis("LFPG"), chat_id)
    elif cmd in ["/war", "/warsaw"]:
        send_tg(build_station_analysis("EPWA"), chat_id)
    elif cmd in ["/ams", "/amsterdam"]:
        send_tg(build_station_analysis("EHAM"), chat_id)
    elif cmd in ["/mad", "/madrid"]:
        send_tg(build_station_analysis("LEMD"), chat_id)
    elif cmd in ["/ank", "/ankara"]:
        send_tg(build_station_analysis("LTAC"), chat_id)
    elif cmd in ["/hel", "/helsinki"]:
        send_tg(build_station_analysis("EFHK"), chat_id)
    elif cmd in ["/tomorrow", "/завтра"]:
        for icao in STATIONS:
            try:
                msg = build_tomorrow_analysis(icao)
                print(f"  [TMR] {icao}: {len(msg)} chars")
                send_tg(msg, chat_id)
            except Exception as e:
                print(f"  [TMR ERROR] {icao}: {e}")
                send_tg(f"⚠️ {STATIONS[icao]['name']}: ошибка при построении прогноза ({e})", chat_id)
            time.sleep(0.5)
    elif cmd == "/status":
        now_ts = time.time()
        lines  = [f"🔍 <b>PolymeteoX Status</b>  {datetime.now(timezone.utc).strftime('%H:%M UTC')}\n"]
        all_ok = True
        for icao in STATIONS:
            st   = state[icao]
            name = STATIONS[icao]["name"]
            metar_ok = st["last_metar"] is not None
            model_ok = st["model_max_avg"] is not None
            age      = st.get("metar_age_min")
            stale    = (age is not None and age > 30)
            if metar_ok and model_ok and not stale:
                age_s = f"{age}м" if age is not None else "?"
                lines.append(f"✅ {name}: T={_fmt_temp(st)}, METAR {age_s} назад, model={st['model_max_avg']}°C")
            else:
                problems = []
                station_pending = False
                if not metar_ok:
                    problems.append(f"нет METAR ({st.get('metar_fail_count',0)} сбоев)")
                if not model_ok:
                    if st.get("model_fail_count", 0) >= 2:
                        problems.append(f"нет модели ({st.get('model_fail_count',0)} сбоев)")
                    else:
                        problems.append("модель ещё загружается")
                        station_pending = True
                if stale:
                    problems.append(f"METAR устарел {age}м")
                mark = "⏳" if station_pending and metar_ok and not stale else "❌"
                lines.append(f"{mark} {name}: {'; '.join(problems)}")
                if mark == "❌":
                    all_ok = False
        lines.append("")
        lines.append("✅ Всё OK" if all_ok else "🚨 Есть проблемы!")
        uptime = int((now_ts - bot_state.get("startup_ts", now_ts)) / 60)
        lines.append(f"Uptime: {uptime} мин")
        send_tg("\n".join(lines), chat_id)
    elif cmd == "/stats":
        send_tg(build_stats_report(), chat_id)
    elif cmd in ["/performance", "/perf"]:
        send_tg(build_performance_report(), chat_id)
    elif cmd in ["/polymarket", "/pm"]:
        compact = not (len(text.strip().split()) > 1 and text.strip().split()[1].lower() in ("full", "all", "detail", "detailed"))
        send_tg(build_polymarket_opportunities(compact=compact), chat_id)
    else:
        send_menu(chat_id)

# ─────────────────────────────────────────────────────────
# АЛЕРТЫ
# ─────────────────────────────────────────────────────────

def check_alerts(icao, temp):
    pass  # ГРАНИЦА POLYMARKET алерты отключены

# ─────────────────────────────────────────────────────────
# ФОНОВЫЕ ПОТОКИ
# ─────────────────────────────────────────────────────────

def bot_listener():
    print("  🤖 Бот запущен (v4.0)")
    offset = bot_state["offset"]
    while True:
        try:
            resp = tg_api("getUpdates", {"timeout": 5, "offset": offset, "limit": 10})
            had_updates = bool(resp.get("ok") and resp.get("result"))
            if had_updates:
                for upd in resp["result"]:
                    offset = upd["update_id"] + 1
                    bot_state["offset"] = offset
                    if "message" in upd and "text" in upd["message"]:
                        cid = str(upd["message"]["chat"]["id"])
                        register_chat_id(cid)
                        txt = upd["message"]["text"]
                        print(f"  [BOT] {cid}: {txt}")
                        handle_command(cid, txt)
                    elif "callback_query" in upd:
                        cb   = upd["callback_query"]
                        cbid = cb["id"]
                        cid  = str(cb["message"]["chat"]["id"])
                        register_chat_id(cid)
                        data = cb.get("data", "")
                        print(f"  [BTN] {cid}: {data}")
                        handle_callback(cbid, cid, data)
            else:
                # Не было апдейтов — короткая пауза снижает CPU без заметной задержки UI.
                time.sleep(0.2)
        except Exception as e:
            print(f"  [LISTENER ERROR] {e}")
            time.sleep(1)

def auto_summary():
    while True:
        time.sleep(SUMMARY_INTERVAL)
        print("  📊 Авто-сводка...")
        send_tg(build_full_summary())

def build_morning_forecast(icao):
    """
    Утренний расчёт в 9:00 по местному времени города.
    Главный инструмент: в 9:00 уже виден тренд + условия дня.
    """
    cfg = STATIONS[icao]
    st  = state[icao]
    d   = st["last_metar"]
    if not d:
        return None

    temp, _ = get_temp(d)
    wu_t = st.get("wu_temp")
    if wu_t is not None:
        temp = float(wu_t)

    dm       = st["day_max"]
    pred     = get_forecast_value(icao)
    if pred is None:
        pred = st.get("model_max_avg")
    fh       = get_forecast_hour(icao, day=0)
    fd       = get_daily_forecast(icao, day=0)
    taf      = parse_taf(st["last_taf_raw"], icao) if st["last_taf_raw"] else {}
    model_avg = st.get("model_max_avg")

    now_utc   = datetime.now(timezone.utc)
    user_time = (now_utc + timedelta(hours=USER_UTC_OFFSET)).strftime("%H:%M")
    local_date_str = (now_utc + timedelta(hours=cfg["utc_offset"])).strftime("%d.%m.%Y")

    lines = [
        f"🌅 <b>УТРЕННИЙ РАСЧЁТ — {cfg['name']}</b>",
        f"🕐 {user_time} твоё | 09:00 местное",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
    ]

    # ── ТЕКУЩИЕ УСЛОВИЯ ──
    wind_str = wind_human(d.get("wind_dir"), d.get("wind_kt"), d.get("wind_gust"))
    ph_str   = weather_human(d.get("phenomena"), d.get("sky"), d.get("cavok"))
    hum_str  = f" | 💦 {fh['humidity']:.0f}%" if fh.get("humidity") else ""
    lines.append(f"🌡 <b>{temp:.1f}°C</b> | 💨 {wind_str} | {ph_str}{hum_str}")

    # ── ТУМАН ──
    fog_type, fog_penalty, fog_desc, fog_morning = detect_fog(d, icao)
    if fog_desc and fog_morning:
        lines.append(f"  {fog_desc}")

    # ── СКОРОСТЬ РОСТА С 7:00 ──
    temp_hist = st.get("temp_history", [])
    rise_str = ""
    if len(temp_hist) >= 2:
        # Берём данные за последние 2 часа
        recent = temp_hist[-min(len(temp_hist), 12):]
        if len(recent) >= 2:
            rise_per_hour = compute_recent_temp_trend(recent, window_points=len(recent)) or 0
            if rise_per_hour > 0.3:
                rise_str = f"📈 Рост: +{rise_per_hour:.1f}°C/час"
            elif rise_per_hour < -0.3:
                rise_str = f"📉 Падение: {rise_per_hour:.1f}°C/час"
            else:
                rise_str = f"➡️ Стабильно ({rise_per_hour:+.1f}°C/час)"
    if rise_str:
        lines.append(f"  {rise_str}")

    lines.append("")

    # ── ПРОГНОЗ MAX ──
    lines.append(f"📊 <b>ПРОГНОЗ MAX СЕГОДНЯ ({local_date_str})</b>")

    # Ансамбль: модели + тренд
    model_ref = st.get("model_max_avg")
    taf_tx    = taf.get("tx")

    forecasts_str = []
    if model_ref is not None:
        forecasts_str.append(f"Модели: {model_ref:.1f}°C")
    if taf_tx is not None:
        forecasts_str.append(f"TAF TX: {taf_tx}°C")
    if forecasts_str:
        lines.append(f"  {' | '.join(forecasts_str)}")

    # Финальный прогноз с учётом штрафов
    final_pred = pred
    penalties  = []
    if fog_penalty < 0 and fog_morning:
        penalties.append(f"туман {fog_penalty:.1f}°C")
    if factors_rain := state[icao].get("last_factors", {}):
        rp = factors_rain.get("rain_penalty", 0)
        if rp < -0.5:
            penalties.append(f"осадки {rp:.1f}°C")

    pen_str = f" ({', '.join(penalties)})" if penalties else ""
    if final_pred is not None:
        outcome  = get_outcome(final_pred, icao)
        # Дистанция до порога
        thrs    = cfg["alert_thresholds"]
        nearest = min(thrs, key=lambda x: abs(final_pred - x))
        dist    = abs(final_pred - nearest)
        b, a    = int(nearest - 0.5), int(nearest + 0.5)

        lines.append(f"  🎯 <b>{final_pred:.1f}°C → {outcome}</b>{pen_str}")

        if dist < 0.5:
            wu_out = round_half_up(final_pred)
            flip   = wu_out + 1 if (final_pred - int(final_pred)) < 0.5 else wu_out - 1
            mgn    = abs(final_pred - (int(final_pred) + 0.5))
            lines.append(f"  🎲 <b>ЗОНА РИСКА!</b> {final_pred:.1f}°C → WU покажет <b>{wu_out}°C</b>")
            lines.append(f"  До смены на {flip}°C: всего {mgn:.1f}°C — жди последних 2 часов")
        elif dist < 1.0:
            wu_out = round_half_up(final_pred)
            mgn    = abs(final_pred - (int(final_pred) + 0.5))
            lines.append(f"  ⚠️ {final_pred:.1f}°C → Исход: <b>{wu_out}°C</b>  (запас {mgn:.1f}°C — следи за динамикой)")
        else:
            lines.append(f"  ✅ Далеко от порога ({dist:.1f}°C) — прогноз устойчивый")

    # ── КЛЮЧЕВЫЕ РИСКИ ──
    risks = []
    cape_risk, _, cape_desc = analyze_cape(fh.get("cape"), fh.get("lifted_index"))
    if cape_risk and "ВЫСОКИЙ" in cape_risk:
        risks.append(f"⚡ Конвекция (CAPE высокий) — возможны облака в пиковые часы")

    sb_risk, _, sb_desc = analyze_sea_breeze(
        icao, temp, d.get("wind_dir"), d.get("wind_kt"), 9, fh)
    if sb_risk and "ВЫСОКИЙ" in sb_risk:
        risks.append(f"🌊 Морской бриз — риск охлаждения после 14:00")

    if fd.get("precip_prob", 0) >= 40:
        risks.append(f"🌧 Осадки {fd['precip_prob']:.0f}% — могут снизить MAX")

    if risks:
        lines.append("")
        lines.append("⚠️ <b>РИСКИ ДНЯ:</b>")
        for r in risks:
            lines.append(f"  • {r}")

    nearby = get_nearby_for_card(icao)
    context_lines = [
        f"  {line}"
        for line in build_decision_context_lines(
            predicted_max=final_pred,
            hist_stats=st.get("hist_stats"),
            primary_temp=temp,
            nearby=nearby,
            wu_temp=st.get("wu_temp"),
            pws_temp=st.get("pws_temp"),
            confidence=st.get("confidence", 70),
            hours_to_peak=max(0.0, cfg.get("peak_local", 14) - 9.0),
            factors=state[icao].get("last_factors", {}),
            nowcast_info=compute_nowcast_risk(
                fh=fh,
                fd=fd,
                pressure_history=state[icao].get("pressure_history", []),
                temp_history=st.get("temp_history", []),
                factors=state[icao].get("last_factors", {}),
                external_obs=st.get("last_wu_obs"),
                station_obs={
                    "temp": temp,
                    "sky": (st.get("last_metar") or {}).get("sky"),
                    "phenomena": (st.get("last_metar") or {}).get("phenomena"),
                    "wind_dir": (st.get("last_metar") or {}).get("wind_dir"),
                    "wind_kt": (st.get("last_metar") or {}).get("wind_kt"),
                },
                wind_history=st.get("wind_history", []),
            ),
        )
    ]
    if context_lines:
        lines.append("")
        lines.append("🧭 <b>КОНТЕКСТ РЕШЕНИЯ</b>")
        lines.extend(context_lines)

    # ── КОТИРОВКИ ──
    odds = get_odds(icao)
    if odds and final_pred:
        our_key  = get_outcome(final_pred, icao).replace("°C", "")
        market_p = odds.get(our_key)
        if market_p is not None:
            lines.append("")
            if market_p < 0.25:
                lines.append(f"💹 <b>ЭДЖ:</b> рынок {our_key}°C = {market_p:.0%}, наш прогноз → туда!")
            elif market_p > 0.75:
                lines.append(f"⚠️ Рынок перегрет ({our_key}°C = {market_p:.0%}) — осторожно")
            else:
                lines.append(f"💰 Рынок: {our_key}°C = {market_p:.0%}")

    return "\n".join(l for l in lines if l is not None)


def morning_briefing():
    """Утренний брифинг в 7:00 UTC + расчёт 9:00 по каждому городу."""
    sent_9am = {icao: False for icao in STATIONS}

    while True:
        now_utc = datetime.now(timezone.utc)

        # 07:00 UTC — общая сводка
        if now_utc.hour == MORNING_BRIEF_UTC and now_utc.minute < 2 and not bot_state["morning_sent"]:
            print("  🌅 Утренний брифинг 07:00 UTC...")
            send_tg("🌅 <b>УТРЕННИЙ БРИФИНГ</b>\n\n" + build_full_summary())
            bot_state["morning_sent"] = True
        elif now_utc.hour != MORNING_BRIEF_UTC:
            bot_state["morning_sent"] = False

        # 09:00 по местному времени каждого города — детальный расчёт
        for icao in STATIONS:
            cfg = STATIONS[icao]
            local_now = now_utc + timedelta(hours=cfg["utc_offset"])
            is_9am = local_now.hour == 9 and local_now.minute < 2

            if is_9am and not sent_9am[icao]:
                print(f"  🌅 Утренний расчёт 9:00 → {icao}...")
                msg = build_morning_forecast(icao)
                if msg:
                    send_tg(msg)
                sent_9am[icao] = True
            elif local_now.hour != 9:
                sent_9am[icao] = False

        time.sleep(60)

def startup_verification():
    """Проверяем старт после первичной загрузки, не пугая незавершёнными моделями."""
    time.sleep(180)
    deadline = time.time() + 9 * 60
    while time.time() < deadline:
        missing_models = [
            icao for icao in STATIONS
            if state[icao].get("last_metar") is not None and state[icao].get("model_max_avg") is None
        ]
        missing_metar = [icao for icao in STATIONS if state[icao].get("last_metar") is None]
        if not missing_models and not missing_metar:
            break
        time.sleep(30)

    lines = [f"🔍 <b>Проверка запуска</b>", ""]
    all_ok = True
    pending = False
    for icao in STATIONS:
        st   = state[icao]
        name = STATIONS[icao]["name"]
        if st["last_metar"] is not None and st["model_max_avg"] is not None:
            age_min = st["metar_age_min"]
            age_s = f"{age_min} минут назад" if age_min is not None else "свежий"
            t_now   = _fmt_temp(st)
            t_model = st["model_max_avg"]
            diff    = round(float(t_model) - float(t_now.replace("°C","")), 1) if t_now else None
            diff_s  = f" (модель выше на {diff}°C)" if diff and diff > 1.5 else \
                      f" (модель ниже на {abs(diff)}°C)" if diff and diff < -1.5 else ""
            lines.append(f"✅ <b>{name}</b>")
            lines.append(f"   📡 Сейчас: {t_now} | METAR: {age_s}")
            lines.append(f"   📊 Прогноз MAX: {t_model}°C{diff_s}")
            lines.append("")
        else:
            parts = []
            station_pending = False
            if st["last_metar"] is None:
                parts.append("нет METAR")
            if st["model_max_avg"] is None:
                if st.get("model_fail_count", 0) >= 2:
                    parts.append(f"нет модели ({st.get('model_fail_count')} сбоев)")
                else:
                    parts.append("модель ещё загружается")
                    station_pending = True
                    pending = True
            mark = "⏳" if station_pending and st["last_metar"] is not None else "❌"
            lines.append(f"{mark} <b>{name}</b>: {', '.join(parts)}")
            lines.append("")
            if mark == "❌":
                all_ok = False
    if all_ok and not pending:
        lines.append("✅ Все данные получены")
    elif pending:
        lines.append("⏳ Часть моделей ещё догружается. Это не авария: бот уже работает по METAR/WU, модели подтянутся в фоне.")
    else:
        lines.append("🚨 Некоторые станции действительно без данных!")
    send_tg("\n".join(lines))

def model_refresher():
    """Обновляем модели каждые 30 мин."""
    while True:
        time.sleep(1800)
        load_all_models()

def odds_refresher():
    """Обновляем котировки Polymarket каждые 15 мин."""
    while True:
        time.sleep(ODDS_REFRESH_MIN * 60)
        print("  💰 Обновляю котировки Polymarket...")
        fetch_all_live_odds()

def pws_refresher():
    """Обновляем PWS данные каждые 3 минуты."""
    while True:
        time.sleep(180)
        fetch_all_pws()

def forecast_refresher():
    """Обновляем полный прогноз (влажность, UV, осадки) каждые 60 мин."""
    while True:
        time.sleep(3600)
        print("  🌤 Обновляю полный прогноз...")
        load_all_forecasts()


def satellite_refresher():
    """Обновляем спутниковую радиацию каждые 10 минут."""
    while True:
        time.sleep(600)
        print("  🛰 Обновляю спутниковую радиацию...")
        load_all_satellite_radiation()

def backtest_snapshot_logger():
    """Каждые 15 минут сохраняет intraday-снимки для будущего бэктеста."""
    time.sleep(120)
    while True:
        try:
            path, rows = write_backtest_snapshot()
            print(f"  🧾 Backtest snapshot: {rows} rows → {path.name}")
        except Exception as e:
            print(f"  [backtest snapshot] {e}")
        time.sleep(BACKTEST_SNAPSHOT_INTERVAL_SEC)

def compute_systematic_bias(icao):
    """
    Вычисляет систематическую ошибку прогнозов за последние 10 дней.
    Использует EWMA (экспоненциально взвешенное скользящее среднее).
    Недавние дни имеют больший вес → более актуальные тренды.

    Возвращает bias который нужно ДОБАВИТЬ к predicted_max для коррекции.

    Конвенция:
      error > 0 = прогноз был ниже реального (недопредсказали) → коррекция +
      error < 0 = прогноз был выше реального (перепредсказали) → коррекция -
    """
    stats = state[icao].get("stats_log", [])
    if len(stats) < 3:  # Нужна минимум история для надёжности
        return 0.0

    # Берём последние 10 дней
    recent = stats[-10:]
    errors = [entry.get("error", 0) for entry in recent if "error" in entry]

    if not errors:
        return 0.0

    n = len(errors)

    # EWMA: недавние дни весят больше
    # weights[i] = 0.5^(n-1-i)
    # День 1 (старый): 0.5^(n-1)
    # День n (свежий): 0.5^0 = 1.0
    weights = [0.5 ** (n - 1 - i) for i in range(n)]
    total_weight = sum(weights)

    # Нормализуем веса и вычисляем EWMA
    weighted_bias = sum(e * w / total_weight for e, w in zip(errors, weights))

    # mean_error > 0 = прогноз был ниже реального (недопредсказали)
    # mean_error < 0 = прогноз был выше реального (перепредсказали)
    # Мы ДОБАВЛЯЕМ weighted_bias к predicted_max для коррекции

    return round(weighted_bias, 2)

def midnight_resetter():
    """
    Сбрасываем day_max и алерты в местную полночь (00:00 по местному).
    Логируем статистику с обогащением (weekday, month, cloud_cover, humidity, model_range).
    Проверяем каждую минуту.
    Использует dynamic UTC offset через get_current_utc_offset() (BUG 6 FIX).
    """
    from datetime import timedelta
    reset_done = {icao: False for icao in STATIONS}
    while True:
        now_utc = datetime.now(timezone.utc)
        for icao in STATIONS:
            # BUG 6 FIX: используем dynamic UTC offset вместо static значения
            dynamic_offset = get_current_utc_offset(STATIONS[icao]["tz"])
            offset = dynamic_offset if dynamic_offset is not None else STATIONS[icao]["utc_offset"]

            local  = now_utc + timedelta(hours=offset)
            # Сброс в первые 2 минуты нового местного дня
            is_midnight = local.hour == 0 and local.minute < 2
            if is_midnight and not reset_done[icao]:
                # ЛОГИРУЕМ статистику дня перед сбросом
                day_max = state[icao]["day_max"]
                # BUG 2 FIX: используем `is not None` вместо `or` (0.0 не считается False)
                predicted = get_forecast_value(icao)
                if predicted is None:
                    predicted = state[icao].get("model_max_avg")

                if day_max is not None and predicted is not None:
                    error = day_max - predicted
                    today_date = (datetime.now(timezone.utc) + timedelta(hours=offset)).strftime("%Y-%m-%d")
                    today_dt = datetime.strptime(today_date, "%Y-%m-%d")

                    # ОБОГАЩЕННАЯ log_entry (PASS 7 улучшение)
                    log_entry = {
                        "date": today_date,
                        "weekday": today_dt.weekday(),              # 0=Mon, 6=Sun
                        "month": today_dt.month,                    # 1-12
                        "real_max": round(day_max, 1),
                        "predicted_max": round(predicted, 1),
                        "error": round(error, 1),
                        "confidence": state[icao].get("confidence"),
                        "model_range": list(state[icao].get("model_max_range") or []),
                        "model_maxes": {k: round(v, 1) for k, v in state[icao].get("model_maxes", {}).items()},  # Каждая модель для анализа ошибок
                        "cloud_cover": state[icao].get("_last_cloud_cover"),
                        "humidity": state[icao].get("_last_humidity"),
                        "used_taf_tx": state[icao].get("_last_used_taf_tx", False),
                        "decision": (state[icao].get("last_decision_info") or {}).get("decision"),
                        "decision_reason": (state[icao].get("last_decision_info") or {}).get("reason"),
                        "decision_score": (state[icao].get("last_decision_info") or {}).get("score"),
                        "edge_pct": ((state[icao].get("last_edge_info") or {}).get("edge_pct")),
                        "contract_label": ((state[icao].get("last_edge_info") or {}).get("contract_label")),
                        "boundary_margin": ((state[icao].get("last_edge_info") or {}).get("boundary_margin")),
                        "anomaly": ((state[icao].get("last_anomaly_info") or {}).get("anomaly")),
                        "percentile": ((state[icao].get("last_anomaly_info") or {}).get("percentile")),
                        "anomaly_rarity": ((state[icao].get("last_anomaly_info") or {}).get("rarity")),
                        "consensus_status": ((state[icao].get("last_consensus_info") or {}).get("status")),
                        "consensus_score": ((state[icao].get("last_consensus_info") or {}).get("score")),
                        "consensus_delta": ((state[icao].get("last_consensus_info") or {}).get("delta_from_consensus")),
                        "nowcast_status": ((state[icao].get("last_nowcast_info") or {}).get("status")),
                        "nowcast_score": ((state[icao].get("last_nowcast_info") or {}).get("score")),
                        "boundary_risk_status": ((state[icao].get("last_boundary_risk_info") or {}).get("status")),
                        "boundary_risk_score": ((state[icao].get("last_boundary_risk_info") or {}).get("score")),
                        "boundary_risk_summary": ((state[icao].get("last_boundary_risk_info") or {}).get("summary")),
                        "last_signal_time_utc": ((state[icao].get("last_signal_snapshot") or {}).get("timestamp_utc")),
                        "last_signal_source": ((state[icao].get("last_signal_snapshot") or {}).get("source")),
                        "last_signal_decision": ((state[icao].get("last_signal_snapshot") or {}).get("decision")),
                        "last_signal_reason": ((state[icao].get("last_signal_snapshot") or {}).get("decision_reason")),
                        "last_signal_score": ((state[icao].get("last_signal_snapshot") or {}).get("decision_score")),
                        "last_signal_edge_pct": ((state[icao].get("last_signal_snapshot") or {}).get("edge_pct")),
                        "last_signal_contract": ((state[icao].get("last_signal_snapshot") or {}).get("contract_label")),
                        "best_signal_time_utc": ((state[icao].get("best_signal_snapshot") or {}).get("timestamp_utc")),
                        "best_signal_source": ((state[icao].get("best_signal_snapshot") or {}).get("source")),
                        "best_signal_decision": ((state[icao].get("best_signal_snapshot") or {}).get("decision")),
                        "best_signal_reason": ((state[icao].get("best_signal_snapshot") or {}).get("decision_reason")),
                        "best_signal_score": ((state[icao].get("best_signal_snapshot") or {}).get("decision_score")),
                        "best_signal_edge_pct": ((state[icao].get("best_signal_snapshot") or {}).get("edge_pct")),
                        "best_signal_contract": ((state[icao].get("best_signal_snapshot") or {}).get("contract_label")),
                        "decision_timeline": list((state[icao].get("decision_timeline") or [])[-20:]),
                    }
                    state[icao]["stats_log"].append(log_entry)
                    print(f"  📊 {icao} статистика за день: реально={day_max:.1f}°C, прогноз={predicted:.1f}°C, ошибка={error:+.1f}°C, clouds={log_entry['cloud_cover']}")
                    # СОХРАНЯЕМ ИСТОРИЮ В ФАЙЛ
                    save_stats_log(state)

                # ── Обновляем систематический bias после логирования (теперь EWMA) ──
                bias = compute_systematic_bias(icao)
                state[icao]["systematic_bias"] = bias
                if abs(bias) > 0.1:
                    print(f"  🔧 {icao} систематический bias (EWMA): {bias:+.2f}°C (будет добавлен к прогнозам)")

                # Сброс на новый день
                state[icao]["day_max"]        = None
                state[icao]["day_state_date"] = today_date  # новая дата — старый day_state устаревает
                state[icao]["alerted"]        = set()
                state[icao]["_last_used_taf_tx"] = False
                state[icao]["last_boundary_risk_info"] = None
                state[icao]["last_signal_snapshot"] = None
                state[icao]["best_signal_snapshot"] = None
                state[icao]["decision_timeline"] = []
                save_day_state()
                reset_done[icao] = True
                print(f"  🔄 {icao} сброс day_max и tracking (новый день по местному времени, offset={offset:.1f}h, bias={bias:+.2f}°C)")
            elif not is_midnight:
                reset_done[icao] = False
        time.sleep(60)

# ─────────────────────────────────────────────────────────
# HOURLY BACKUP ФУНКЦИЯ
# ─────────────────────────────────────────────────────────

def hourly_history_backup():
    """
    Сохраняет историю каждый час (безопасность от потери данных).
    Проверяет каждый час и сохраняет stats_log в файл.
    """
    last_backup_hour = -1
    while True:
        try:
            now = datetime.now()
            current_hour = now.hour

            # Сохраняем каждый час (когда hour меняется)
            if current_hour != last_backup_hour:
                save_stats_log(state)
                print(f"  💾 Часовая резервная копия истории сохранена ({now.strftime('%H:%M')})")
                last_backup_hour = current_hour

            time.sleep(60)  # Проверяем каждую минуту
        except Exception as e:
            print(f"  ⚠️  Ошибка в hourly_history_backup: {e}")
            time.sleep(300)

# ─────────────────────────────────────────────────────────
# HEALTHCHECK MONITOR
# ─────────────────────────────────────────────────────────

HEALTHCHECK_FILE = runtime_file("polymeteo_healthcheck.txt")

def healthcheck_monitor():
    """
    Записывает хеартбит каждую минуту.
    Если хеартбит не обновляется > 5 минут, значит бот упал.
    """
    while True:
        try:
            # Записываем текущее UTC время
            with open(HEALTHCHECK_FILE, 'w') as f:
                f.write(f"{datetime.now(timezone.utc).isoformat()}\n")
                f.write(f"Bot running. Stations: {', '.join(STATIONS.keys())}\n")

            time.sleep(60)  # Проверяем каждую минуту
        except Exception as e:
            print(f"  ⚠️  Ошибка в healthcheck_monitor: {e}")
            time.sleep(300)

def check_bot_health():
    """
    Проверяет здоровье бота (используется извне для мониторинга).
    Возвращает True если бот живой, False если мёртв.
    """
    try:
        if not os.path.exists(HEALTHCHECK_FILE):
            return False

        with open(HEALTHCHECK_FILE, 'r') as f:
            last_heartbeat = f.readline().strip()

        last_time = datetime.fromisoformat(last_heartbeat)
        now = datetime.now(timezone.utc)
        age = (now - last_time).total_seconds() / 60  # в минутах

        return age < 5  # Если хеартбит свежее 5 минут, бот живой
    except:
        return False

# ─────────────────────────────────────────────────────────
# DATA WATCHDOG — МОНИТОРИНГ КАЧЕСТВА ДАННЫХ
# ─────────────────────────────────────────────────────────

WATCHDOG_COOLDOWN = 1800   # 30 мин между повторными алертами одного типа

def data_watchdog():
    """Проверяет каждые 60с что у всех 7 станций есть свежие данные."""
    time.sleep(90)   # ждём начальную загрузку
    while True:
        try:
            now    = time.time()
            issues = []
            for icao in STATIONS:
                st   = state[icao]
                name = STATIONS[icao]["name"]

                # 1. METAR отсутствует 2+ циклов подряд
                if st["last_metar"] is None and st.get("metar_fail_count", 0) >= 2:
                    if now - st.get("last_alert_metar", 0) > WATCHDOG_COOLDOWN:
                        fail = st["metar_fail_count"]
                        send_tg(
                            f"🚨 <b>WATCHDOG | {name}</b>\n"
                            f"METAR недоступен {fail} опросов (~{fail} мин).\n"
                            f"Оба источника (AviationWX + NOAA) не ответили.\n"
                            f"Прогноз не обновляется!"
                        )
                        state[icao]["last_alert_metar"] = now
                    issues.append(f"{icao}:no_metar")

                # 2. Модели не загружены 2+ попытки
                if st["model_max_avg"] is None and st.get("model_fail_count", 0) >= 2:
                    if now - st.get("last_alert_model", 0) > WATCHDOG_COOLDOWN:
                        fail = st["model_fail_count"]
                        send_tg(
                            f"🚨 <b>WATCHDOG | {name}</b>\n"
                            f"Модели не загружены ({fail} попытки).\n"
                            f"GFS/ECMWF/ICON — нет данных Open-Meteo.\n"
                            f"Торговые решения под риском!"
                        )
                        state[icao]["last_alert_model"] = now
                    issues.append(f"{icao}:no_model")

                # 3. METAR устарел > 30 мин — только в лог, без Telegram
                age = st.get("metar_age_min")
                if age is not None and age > 30:
                    issues.append(f"{icao}:stale({age}m)")

            if issues:
                print(f"  [WATCHDOG] issues: {', '.join(issues)}")
        except Exception as e:
            print(f"  [WATCHDOG] error: {e}")
        time.sleep(60)

def utc_offset_updater():
    """
    Обновляет UTC offset для всех станций каждые 6 часов.
    Используется pytz для автоматического определения DST.

    Особенно важно для:
    - EGLC (London): GMT=UTC+0, BST=UTC+1
    """
    while True:
        try:
            for icao in STATIONS:
                cfg = STATIONS[icao]
                new_offset = get_current_utc_offset(cfg["tz"])
                if new_offset is not None:
                    old_offset = cfg.get("utc_offset", 0)
                    cfg["utc_offset"] = new_offset
                    # Выводим только если произошло изменение (переход на летнее/зимнее)
                    if abs(new_offset - old_offset) > 0.1:
                        print(f"  🕐 {icao}: UTC offset обновлён {old_offset:+.1f} → {new_offset:+.1f} (DST)")
        except Exception as e:
            print(f"  [UTC_OFFSET_UPDATER] error: {e}")

        # Обновляем каждые 6 часов
        time.sleep(6 * 3600)

# ─────────────────────────────────────────────────────────
# ОСНОВНОЙ ЦИКЛ ОПРОСА СТАНЦИЙ
# ─────────────────────────────────────────────────────────

def poll_station(icao):
    cfg = STATIONS[icao]
    st  = state[icao]

    # TAF — сохраняем полный блок от строки "TAF ICAO..." до конца файла
    taf_raw = fetch(cfg["taf_url"])
    if taf_raw:
        lines = taf_raw.split("\n")
        for i, line in enumerate(lines):
            if "TAF" in line and icao in line:
                st["last_taf_raw"] = "\n".join(lines[i:]).strip()
                break

    # ── METAR: Aviation Weather API (primary, decimal) ──────
    d = fetch_avwx(icao)

    # ── Fallback: NOAA текстовый METAR ─────────────────────
    if d is None:
        metar_raw = fetch(cfg["metar_url"])
        if metar_raw:
            for line in metar_raw.split("\n"):
                line = line.strip()
                if line.startswith(icao):
                    if line != st["last_metar_raw"]:
                        st["last_metar_raw"] = line
                        d = parse_metar(line, icao)
                    break
        if d is None:
            state[icao]["metar_fail_count"] += 1
            return
    else:
        # Для Aviation Weather проверяем что данные новее
        new_raw = d.get("raw", "")
        if new_raw and new_raw == st["last_metar_raw"]:
            # Данные не изменились — обновляем только возраст
            if st["last_metar"]:
                st["metar_age_min"] = d.get("obs_age_min")
            return
        if new_raw:
            st["last_metar_raw"] = new_raw

    st["last_metar"]    = d
    st["metar_fail_count"] = 0   # сброс счётчика при успехе
    st["metar_age_min"] = d.get("obs_age_min")
    st["metar_time_utc"]= d.get("time_utc")

    temp, precise = get_temp(d)
    if temp is None:
        return

    # ── WU override: для EGLC берём температуру из Weather Underground ──
    # WU — официальный источник резолюции Polymarket по Лондону
    if cfg.get("wu_location"):
        wu = fetch_wu_current(icao)
        if wu and wu["temp"] is not None:
            temp   = float(wu["temp"])   # целое число — именно оно идёт в резолюцию
            precise = False
            st["wu_temp"]     = wu["temp"]
            st["wu_time_utc"] = wu["time_utc"]
            st["last_wu_obs"] = wu

    st["temp_history"].append((datetime.now().strftime("%H:%M"), temp))
    if len(st["temp_history"]) > 48:
        st["temp_history"].pop(0)
    st["wind_history"].append((time.time(), d.get("wind_dir"), d.get("wind_kt")))
    st["wind_history"] = st["wind_history"][-12:]

    # Прогноз
    taf    = parse_taf(st["last_taf_raw"], icao) if st["last_taf_raw"] else {}
    if d.get("dewpoint_c_precise") is not None and d.get("temp_c_precise") is not None:
        spread = round(d["temp_c_precise"] - d["dewpoint_c_precise"], 1)
    elif d.get("temp_c") is not None and d.get("dewpoint_c") is not None:
        spread = d["temp_c"] - d["dewpoint_c"]
    else:
        spread = None

    _, factors = predict_max(icao, temp, d["wind_dir"], d["wind_kt"], spread, d["phenomena"], taf.get("tx"), d.get("visibility_m"))
    state[icao]["last_factors"] = factors

    # ── PASS 8: Tracking облачности, влажности, давления для полночи ──
    # Это будет использовано в midnight_resetter для обогащения log_entry
    fh = get_forecast_hour(icao, day=0)
    state[icao]["_last_cloud_cover"] = fh.get("cloud_cover")
    state[icao]["_last_humidity"]    = fh.get("humidity")
    state[icao]["_last_used_taf_tx"] = factors.get("use_taf_tx", False)

    # Отслеживаем давление для тренда (давление падает = плохая погода)
    pressure = fh.get("pressure")
    if pressure is not None:
        state[icao]["pressure_history"].append((time.time(), pressure))
        # Сохраняем последние 6 значений (примерно 6 часов при часовом опросе)
        state[icao]["pressure_history"] = state[icao]["pressure_history"][-6:]

    refresh_trade_snapshot(icao, source="poll")

    # Алерт: ВЕТЕР РЕЗКО ИЗМЕНИЛСЯ (кулдаун 20 минут)
    wind_label = factors['wind_label']
    if st["prev_wind_label"] is not None and st["prev_wind_label"] != wind_label:
        old_type = "горячий" if "горячий" in st["prev_wind_label"] else "морской" if "морской" in st["prev_wind_label"] else "другой"
        new_type = "горячий" if "горячий" in wind_label else "морской" if "морской" in wind_label else "другой"
        last_wind_alert = st.get("last_wind_alert_time", 0)
        if old_type != new_type and time.time() - last_wind_alert > 1200:
            st["last_wind_alert_time"] = time.time()
            send_tg(
                f"🌪️ <b>{cfg['name']} | ВЕТЕР ИЗМЕНИЛСЯ</b>\n"
                f"Было: {old_type} → Стало: {new_type}\n"
                f"Прогноз может измениться на 2–3°C"
            )
    st["prev_wind_label"] = wind_label

    # Алерт: ОСАДКИ НАЧАЛИСЬ/ЗАКОНЧИЛИСЬ (кулдаун 30 минут)
    has_rain = bool(d.get("phenomena"))
    if st["prev_has_rain"] is not None and st["prev_has_rain"] != has_rain:
        last_rain_alert = st.get("last_rain_alert_time", 0)
        if time.time() - last_rain_alert > 1800:
            st["last_rain_alert_time"] = time.time()
            if has_rain:
                send_tg(
                    f"🌧️ <b>{cfg['name']} | ОСАДКИ НАЧАЛИСЬ</b>\n"
                    f"Температура упадёт на 2°C — проверь ставку"
                )
            else:
                send_tg(
                    f"☀️ <b>{cfg['name']} | ОСАДКИ ЗАКОНЧИЛИСЬ</b>\n"
                    f"Температура может вырасти — следи за MAX"
                )
    st["prev_has_rain"] = has_rain

    # Новый дневной MAX — только если рост >= 0.5°C и кулдаун 10 минут
    if st["day_max"] is None or temp > st["day_max"]:
        old_max = st["day_max"]
        st["day_max"] = temp
        max_local_dt = datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])
        st["day_max_time_local"] = max_local_dt.strftime("%H:%M")
        st["day_max_hour_local"] = max_local_dt.hour + max_local_dt.minute / 60
        st["day_max_time_unknown"] = False
        save_day_state()  # сохраняем пик — переживёт рестарт
        # Уведомление только если реальный скачок >= 0.5°C и не было алерта последние 10 мин
        last_max_alert = st.get("last_max_alert_time", 0)
        if (old_max is not None
                and temp - old_max >= 0.5
                and time.time() - last_max_alert > 600):
            st["last_max_alert_time"] = time.time()
            # Пересчитываем прогноз уже после обновления day_max,
            # чтобы алерт не показывал устаревший сценарий "до нового пика".
            pred_adj, fresh_factors = predict_max(
                icao,
                temp,
                d["wind_dir"],
                d["wind_kt"],
                spread,
                d["phenomena"],
                taf.get("tx"),
                d.get("visibility_m"),
            )
            state[icao]["last_factors"] = fresh_factors
            alert_forecast = max(
                v for v in [
                    get_forecast_value(icao),
                    pred_adj,
                    temp,
                ] if v is not None
            )
            set_forecast_decision(
                icao,
                alert_forecast,
                confidence=st.get("confidence"),
                source="new_day_max_alert",
                locked=bool(fresh_factors.get("peak_locked", False)),
                factors=fresh_factors,
                raw_forecast=pred_adj,
                model_ref=st.get("model_max_avg"),
            )
            refresh_trade_snapshot(icao, source="new_day_max_alert")

            model_avg = st.get("model_max_avg")

            # Строим строку прогноза: только если модели уже загружены
            if model_avg is None:
                # Модели ещё не загружены — прогноз ненадёжен
                model_str = "\n📡 Модели ещё загружаются..."
                adj_str   = ""
            else:
                model_str = f"\n📡 Модели: <b>{model_avg:.1f}°C → {get_outcome(model_avg, icao)}</b>"
                if pred_adj is not None and abs(pred_adj - model_avg) >= 0.5:
                    adj_str = f"\n🧠 С учётом погоды: <b>{pred_adj:.1f}°C → {get_outcome(pred_adj, icao)}</b>"
                else:
                    adj_str = ""

            send_tg(
                f"📈 <b>{cfg['name']} | НОВЫЙ ДНЕВНОЙ MAX</b>\n"
                f"T = <b>{temp:.1f}°C</b> (было {old_max:.1f}°C, +{temp-old_max:.1f}°C)\n"
                f"🎯 Если день закроется прямо сейчас: <b>{get_outcome(temp, icao)}</b>"
                + model_str + adj_str
            )

    check_alerts(icao, temp)

# ─────────────────────────────────────────────────────────
# КОНСОЛЬНЫЙ ВЫВОД
# ─────────────────────────────────────────────────────────

def print_console():
    print("\n" + "═"*60)
    print(f"  ⏰ {datetime.now().strftime('%H:%M:%S')} | PolymeteoX v4.0")
    print("═"*60)
    for icao in STATIONS:
        cfg  = STATIONS[icao]
        st   = state[icao]
        d    = st["last_metar"]
        if not d:
            print(f"  {cfg['name']}: нет данных")
            continue
        temp, precise = get_temp(d)
        dm   = st["day_max"]
        model_max = get_forecast_value(icao)
        ctx = _get_trading_context(icao) if model_max is None else None
        if model_max is None and ctx:
            model_max = ctx.get("best")
        ph   = weather_human(d["phenomena"], d["sky"], d["cavok"])
        out  = get_outcome(dm if dm is not None else temp, icao)
        pr   = get_outcome(model_max, icao) if model_max is not None else "?"
        thrs = cfg["alert_thresholds"]
        ref_t = dm if dm is not None else temp   # используем дневной MAX, не текущую T
        nearest = min(thrs, key=lambda x: abs(ref_t - x))
        dist = abs(ref_t - nearest)
        warn = " 🚨" if dist < 0.4 else ""
        dm_str  = f"{dm:.1f}°C" if dm is not None else "—"
        age_str = f" ({st['metar_age_min']}мин)" if st["metar_age_min"] is not None else ""
        src_str = "✅AVX" if d.get("source") == "AviationWX" else "⚠️NOAA"
        print(f"  {cfg['name']} | T={temp:.1f}°C{age_str} {src_str}  MAX={dm_str}  {ph}")
        print(f"    → Исход: {out}  Прогноз MAX: {pr}  До .5: {dist:.2f}°C{warn}")
    print("═"*60)

# ─────────────────────────────────────────────────────────
# EDGE SCANNER: дешёвые YES (1–10¢) с высокой вероятностью
# ─────────────────────────────────────────────────────────

_edge_alert_cooldown = {}  # (icao, key) → timestamp последнего алерта

def _estimate_p_yes(icao, key):
    """
    Оцениваем НАШУ вероятность для контракта key (из словаря котировок).
    key: "16" (точный исход), "≥16" (выше или равно), "≤16" (ниже или равно).
    Возвращает (p_forecast: float | None, reason: str).
    """
    ctx = _get_trading_context(icao)
    if not ctx:
        return None, "нет данных"

    p = compute_contract_edge(
        contract_key=key,
        market_price=0.5,
        predicted_temp=ctx["best"],
        confidence=ctx["confidence"],
        model_spread=ctx["model_spread"],
        hours_to_peak=ctx["hours_to_peak"],
        locked=ctx["locked"],
    )
    if not p:
        return None, "ошибка парсинга ключа"

    lock_str = "факт" if ctx["locked"] else f"прогноз, ~{ctx['hours_to_peak']:.1f}ч до пика"
    reason = f"MAX ref = {ctx['best']:.1f}°C ({lock_str}, conf {int(ctx['confidence'])}%)"
    return p["our_prob"], reason


def _send_edge_alert(icao, alerts):
    """Форматирует и отправляет EDGE алерт в Telegram."""
    cfg = STATIONS[icao]
    st  = state[icao]

    dm        = st.get("day_max")
    model_avg = st.get("model_max_avg")
    wu_t      = st.get("wu_temp")
    d         = st.get("last_metar") or {}
    cur_temp, _ = get_temp(d) if d else (None, None)
    if wu_t is not None:
        cur_temp = float(wu_t)

    now_utc   = datetime.now(timezone.utc)
    local_now = now_utc + timedelta(hours=cfg["utc_offset"])
    peak_h    = cfg.get("peak_local", 14)
    midnight  = local_now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    rem       = midnight - local_now
    rem_h     = int(rem.total_seconds() // 3600)
    rem_m     = int((rem.total_seconds() % 3600) // 60)

    lines = [
        f"🎯 <b>EDGE ALERT — {cfg['name']}</b>",
        f"⏰ {local_now.strftime('%H:%M')} local  |  до закрытия: {rem_h}ч {rem_m:02d}м",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
    ]

    temp_parts = []
    if cur_temp is not None:
        temp_parts.append(f"T сейчас: <b>{cur_temp:.1f}°C</b>")
    if dm is not None:
        temp_parts.append(f"MAX день: <b>{dm:.1f}°C</b>")
    if model_avg is not None:
        temp_parts.append(f"Модели: <b>{model_avg:.1f}°C</b>")
    if temp_parts:
        lines.append("🌡 " + "  |  ".join(temp_parts))
    lines.append("")

    for key, market_prob, p_ours, edge, reason in sorted(alerts, key=lambda x: -x[3]):
        bar      = "█" * min(10, int(edge * 100) // 8)
        edge_pct = int(round(edge * 100))
        lines += [
            f"💰 Контракт <b>{key}</b>",
            f"   Рынок: <b>{market_prob:.0%}</b>  →  Наш прогноз: <b>{p_ours:.0%}</b>",
            f"   EDGE: <b>{edge_pct:+d}%</b> {bar}",
            f"   📊 {reason}",
            "",
        ]

    pm_url = st.get("polymarket_url", "")
    if pm_url:
        lines.append(f"🔗 <a href=\"{pm_url}\">Открыть контракт на Polymarket</a>")

    send_tg("\n".join(lines))


def edge_scanner():
    """
    Каждые 5 минут сканирует YES котировки 1–10¢ по всем городам.
    Алерт: наш прогноз > 50% И разрыв с рынком > 40%.
    Cooldown: 30 минут на один контракт.
    """
    SCAN_INTERVAL = 300   # 5 минут
    COOLDOWN      = 1800  # 30 минут на контракт
    MIN_MKT       = 0.01  # 1¢
    MAX_MKT       = 0.10  # 10¢
    MIN_P         = 0.50  # наш минимальный порог
    MIN_EDGE      = 0.40  # минимальный разрыв

    time.sleep(90)  # ждём пока загрузятся данные при старте

    while True:
        try:
            now_utc = datetime.now(timezone.utc)
            total_alerts = 0

            for icao in STATIONS:
                cfg  = STATIONS[icao]
                st   = state[icao]

                # Работаем только в дневное время города (06:00–18:00 местное)
                local_now = now_utc + timedelta(hours=cfg["utc_offset"])
                if not (6 <= local_now.hour <= 18):
                    continue

                # Свежие котировки (если устарели — обновляем)
                odds = get_odds(icao)
                odds_ts = st.get("odds_updated_at")
                if not odds or (odds_ts and (now_utc - odds_ts).total_seconds() > 600):
                    fetch_live_odds(icao)
                    odds = get_odds(icao)
                if not odds:
                    continue

                ctx = _get_trading_context(icao)
                if not ctx:
                    continue
                if int(ctx.get("safety_priority") or 0) >= 3:
                    continue

                city_alerts = []
                for key, mkt_price in odds.items():
                    if not (MIN_MKT <= mkt_price <= MAX_MKT):
                        continue

                    signal = compute_contract_edge(
                        contract_key=key,
                        market_price=mkt_price,
                        predicted_temp=ctx["best"],
                        confidence=ctx["confidence"],
                        model_spread=ctx["model_spread"],
                        hours_to_peak=ctx["hours_to_peak"],
                        locked=ctx["locked"],
                    )
                    if not signal:
                        continue

                    p_ours = signal["our_prob"]
                    market_prob = signal["market_prob"]
                    edge = signal["edge_pct"]

                    if signal["action"] != "BUY":
                        continue
                    if p_ours < MIN_P or edge < MIN_EDGE:
                        continue
                    if abs(signal["boundary_margin"]) < 0.15 and not ctx["locked"]:
                        continue

                    cooldown_key = f"{icao}_{key}"
                    if time.time() - _edge_alert_cooldown.get(cooldown_key, 0) < COOLDOWN:
                        continue

                    lock_str = "факт" if ctx["locked"] else f"прогноз, ~{ctx['hours_to_peak']:.1f}ч до пика"
                    reason = f"MAX ref = {ctx['best']:.1f}°C ({lock_str}, conf {int(ctx['confidence'])}%)"
                    city_alerts.append((key, market_prob, p_ours, edge, reason))
                    _edge_alert_cooldown[cooldown_key] = time.time()

                if city_alerts:
                    _send_edge_alert(icao, city_alerts)
                    total_alerts += len(city_alerts)

            if total_alerts:
                print(f"  🎯 EDGE scanner: {total_alerts} алертов отправлено")
            else:
                print(f"  🎯 EDGE scan OK ({now_utc.strftime('%H:%M')} UTC, нет edge)")

        except Exception as e:
            print(f"  [EDGE SCANNER ERROR] {e}")

        time.sleep(SCAN_INTERVAL)

# ─────────────────────────────────────────────────────────
# POLYMARKET CHEAP NO SCANNER (в отдельном потоке)
# ─────────────────────────────────────────────────────────

ENABLE_CHEAP_NO_SCANNER = False

def scan_cheap_no_markets():
    """Сканирует Polymarket каждые 10 минут, ищет NO в диапазоне $0.10–$0.20"""
    if not ENABLE_CHEAP_NO_SCANNER:
        return
    import threading

    def scanner_loop():
        last_alert_time = {}  # Чтобы не спамить одним и тем же alert
        first_run = True

        while True:
            try:
                if first_run:
                    time.sleep(15)
                    first_run = False
                else:
                    time.sleep(600)  # Каждые 10 минут

                print(f"  🔍 Cheap NO scan: {datetime.now(timezone.utc).strftime('%H:%M UTC')}")

                today    = datetime.now(timezone.utc)
                tomorrow = today + timedelta(days=1)

                for icao, cfg in STATIONS.items():
                    polymarket_city = cfg.get("polymarket_city")
                    if not polymarket_city:
                        continue

                    # Собираем ВСЕ дешёвые NO по городу в один словарь {day_label: [рынки]}
                    found = {}  # {"сегодня": [(title, price), ...], "завтра": [...]}

                    for day_dt, day_label in [(today, "сегодня"), (tomorrow, "завтра")]:
                        slug = make_polymarket_slug(polymarket_city, day_dt)
                        try:
                            r = fetch(f"https://gamma-api.polymarket.com/events?slug={slug}")
                            if not r:
                                continue
                            data   = json.loads(r)
                            events = data if isinstance(data, list) else [data]

                            for event in events:
                                for market in event.get("markets", []):
                                    title = market.get("groupItemTitle", "").strip()
                                    if not title:
                                        continue
                                    try:
                                        outcomes = json.loads(market.get("outcomes", "[]"))
                                        prices   = json.loads(market.get("outcomePrices", "[]"))
                                    except:
                                        continue
                                    if "No" not in outcomes:
                                        continue
                                    no_idx = outcomes.index("No")
                                    if no_idx >= len(prices):
                                        continue
                                    try:
                                        no_price = float(prices[no_idx])
                                    except:
                                        continue
                                    if 0.10 <= no_price <= 0.20:
                                        found.setdefault(day_label, []).append((title, no_price))
                        except Exception as e:
                            print(f"  [SCAN ERROR] {icao}/{day_label}: {e}")

                    # Отправляем ОДНО сообщение на город если что-то нашли
                    for day_label, markets in found.items():
                        alert_key = f"{polymarket_city}_{day_label}"
                        cooldown_ok = (alert_key not in last_alert_time or
                                       time.time() - last_alert_time[alert_key] > 1800)
                        if not cooldown_ok:
                            continue

                        last_alert_time[alert_key] = time.time()

                        # Сортируем по цене (самые дешёвые первыми)
                        markets.sort(key=lambda x: x[1])

                        lines_alert = [
                            f"🔴 <b>CHEAP NO — {cfg['name']} ({day_label})</b>",
                            f"⏰ {datetime.now(timezone.utc).strftime('%H:%M UTC')}",
                            "",
                        ]
                        for title, price in markets:
                            bar = "█" * int((1 - price) * 10)
                            lines_alert.append(f"  📊 {title}: <b>NO = ${price:.2f}</b> {bar}")

                        lines_alert += [
                            "",
                            "🔄 <b>CONVERT OPPORTUNITY:</b>",
                            f"  Купи NO по минимальной цене",
                            f"  Convert → YES нужного диапазона",
                            f"  Sell лишние YES",
                            "",
                            f"🔗 <a href=\"https://polymarket.com\">Открыть Polymarket</a>",
                        ]

                        alert_text = "\n".join(lines_alert)
                        print(f"  🔴 CHEAP NO: {cfg['name']} [{day_label}] — {len(markets)} рынков")
                        send_tg(alert_text, TELEGRAM_CHAT_ID)

            except Exception as e:
                print(f"  [CHEAP NO SCANNER ERROR] {e}")

    # Запускаем в отдельном потоке
    scanner_thread = threading.Thread(target=scanner_loop, daemon=True)
    scanner_thread.start()
    print("  🔍 Cheap NO Scanner started (checking every 10 minutes)")

# ─────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────

def init_heavy_data():
    """Загрузка тяжелых данных в отдельном потоке"""
    print("  📊 Загружаю мульти-модельный прогноз (GFS + ECMWF + ICON)...")
    load_all_models()
    print("  🌤 Загружаю полный прогноз (влажность, UV, осадки)...")
    load_all_forecasts()
    print("  🛰 Загружаю спутниковую радиацию...")
    load_all_satellite_radiation()
    print("  💰 Загружаю котировки Polymarket...")
    fetch_all_live_odds()
    print("  📡 Загружаю данные PWS станций...")
    fetch_all_pws()

def main():
    bot_state["startup_ts"] = time.time()  # для вычисления uptime

    print("""
╔═══════════════════════════════════════════════════════════╗
║  🌍 POLYMETEO UNIFIED v4.0                               ║
║  🇷🇺 Moscow (UUWW) · 🇮🇱 Tel Aviv (LLBG)                ║
║  🇹🇷 Istanbul (LTFM) · 🇬🇧 London (EGLC)                ║
║  🇨🇳 Shanghai (ZSPD) · 🇯🇵 Tokyo (RJTT)                 ║
║  🇩🇪 Munich (EDDM) — TREND-BASED + MODEL-BASED         ║
║  Aviation Weather API · Multi-Model Ensemble · Live Odds ║
╚═══════════════════════════════════════════════════════════╝
""")

    print("  📈 Восстанавливаю дневной MAX из истории METAR (12ч)...")
    init_all_day_maxes()

    # ── PASS 10: BUG 4 & 6 FIX — Initial DST correction ──
    print("  🌍 Инициализирую динамический UTC offset (DST поправка)...")
    for icao in STATIONS:
        new_offset = get_current_utc_offset(STATIONS[icao]["tz"])
        if new_offset is not None:
            STATIONS[icao]["utc_offset"] = new_offset
            if abs(new_offset - STATIONS[icao].get("utc_offset", new_offset)) > 0.1:
                print(f"  ✓ {icao}: UTC offset = {new_offset:.1f}h")

    print("  📡 Первичная загрузка METAR...")
    for icao in STATIONS:
        poll_station(icao)

    print("  🚀 Запускаю сервисы...")
    threading.Thread(target=bot_listener,       daemon=True).start()
    threading.Thread(target=init_heavy_data,    daemon=True).start()  # BACKGROUND LOAD
    threading.Thread(target=auto_summary,       daemon=True).start()
    threading.Thread(target=morning_briefing,   daemon=True).start()
    threading.Thread(target=model_refresher,    daemon=True).start()
    # threading.Thread(target=odds_refresher,     daemon=True).start()  # disabled: quotes not needed
    threading.Thread(target=midnight_resetter,  daemon=True).start()
    threading.Thread(target=forecast_refresher, daemon=True).start()
    threading.Thread(target=satellite_refresher, daemon=True).start()
    threading.Thread(target=pws_refresher,      daemon=True).start()
    threading.Thread(target=hourly_history_backup, daemon=True).start()  # HOURLY BACKUP
    threading.Thread(target=healthcheck_monitor,   daemon=True).start()  # HEALTHCHECK
    threading.Thread(target=data_watchdog,        daemon=True).start()  # DATA WATCHDOG
    threading.Thread(target=startup_verification, daemon=True).start()  # STARTUP CHECK
    threading.Thread(target=utc_offset_updater,   daemon=True).start()  # DST UPDATER (PASS 10)
    threading.Thread(target=edge_scanner,         daemon=True).start()  # EDGE ALERTS (1-10¢)
    threading.Thread(target=backtest_snapshot_logger, daemon=True).start()  # BACKTEST DATASET
    scan_cheap_no_markets()  # disabled for now

    send_reply_keyboard()   # постоянное меню внизу чата
    time.sleep(1)

    while True:
        for icao in STATIONS:
            poll_station(icao)
            time.sleep(0.5)

        print_console()
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  ⏹ Unified Monitor остановлен")
        for icao in STATIONS:
            dm = state[icao]["day_max"]
            max_str = f"{dm:.1f}°C" if dm is not None else "—"
            print(f"  {STATIONS[icao]['name']}: MAX={max_str}")
