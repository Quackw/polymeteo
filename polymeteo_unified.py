#!/usr/bin/env python3
"""
ARCH_TAG: live
ARCH_ROLE: canonical live runtime for forecasts, verification capture, and Telegram delivery.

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
import copy
import re
import time
import json
import threading
import math
import os
import sys
import atexit
import inspect
import html as html_module
import fcntl
from collections import deque
from datetime import datetime, timezone, timedelta

from project_config import (
    CHECKWX_API_KEY,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TELEGRAM_LISTENER_ENABLED,
    WU_API_KEY,
)
from project_paths import data_file, runtime_file
from project_runtime import (
    fetch_text,
    get_network_health_snapshot,
    log_event,
    send_telegram,
    telegram_request,
)
from project_trade_feed import export_trade_feed
from project_resolution_guard import build_resolution_guard
from forecast.project_historical_hint import build_historical_hint_summary
from project_hot_market_alerts import (
    build_hot_market_signal,
    build_preconfirmation_alert_payload,
    should_emit_preconfirmation_alert,
)
from forecast.project_model_signal import build_model_signal_summary
from forecast.project_range_hint import build_range_hint
from project_source_reliability import classify_odds_fetch_result, summarize_odds_run
from project_support_layer_rollout import historical_hint_pm_enabled, pm_model_signal_enabled, pm_range_hint_enabled
from project_temperature_truth import (
    build_temperature_divergence_alert,
    build_temperature_truth_contract,
    build_temperature_truth_note,
    should_emit_temperature_divergence_alert,
    temperature_truth_outcome_label,
)
from project_wu_history_confirm import (
    build_market_reference_display,
    build_market_reference_point,
    should_emit_wu_source_update_alert,
)
from forecast.project_weather import round_half_up, should_use_taf_tx
from forecast.project_forecast_engine import (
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
from forecast.project_forecast_safety import audit_forecast_safety, format_safety_lines
from forecast.project_confidence import compute_forecast_confidence
from forecast.project_taf import (
    build_taf_metadata,
    parse_taf as project_parse_taf,
    parse_taf_precip_probability as project_parse_taf_precip_probability,
)
from forecast.project_forecast_data import (
    get_daily_forecast as project_get_daily_forecast,
    get_forecast_at_local_hour as project_get_forecast_at_local_hour,
    get_forecast_hour as project_get_forecast_hour,
)
from forecast.project_satellite import get_satellite_radiation_hour, summarize_satellite_heating
from forecast.project_temperature_trajectory import build_temperature_trajectory
from forecast.project_day_state import compute_day_state, compute_time_of_day_phase
from forecast.project_anomalies import compute_temperature_anomaly
from forecast.project_airport_live import summarize_airport_live_status
from forecast.project_airport_truth import build_taf_timeline, summarize_airport_observation, summarize_taf_airport_plan
from forecast.project_early_warning import compute_early_warning
from forecast.project_nowcast import compute_nowcast_risk
from forecast.project_upstream_metar import analyze_upstream_metar
from evidence.project_source_qc import (
    build_source_qc_contract,
    build_source_reliability_profile,
    update_source_qc_history,
    update_verification_counters,
)
from project_backtest_verification import append_source_verification_row
from project_evidence_reports import append_closeout_audit_row
from project_source_verification import build_closeout_truth_path_guard, build_runtime_source_verification_row
from project_moscow_live_archive import append_moscow_live_archive_row
from project_post_analysis import (
    explain_boundary_day,
    explain_forecast_day,
    summarize_recent_boundary_days,
    summarize_recent_post_analysis,
)
from project_performance import summarize_network_performance, summarize_station_performance
from project_explanations import (
    build_growth_focus_lines,
    build_compact_expert_signal,
    build_decision_context_lines,
    build_tomorrow_decision_context_lines,
    build_tomorrow_focus_lines,
    build_today_expert_lines,
    build_tomorrow_expert_lines,
    build_tomorrow_key_factors,
)
from forecast.project_tomorrow_narrative import build_tomorrow_narrative
from project_paris_tmin_telegram import build_paris_tmin_telegram_card
from project_station_consensus import compute_station_consensus
from project_parallel_consensus import build_parallel_consensus, append_parallel_consensus_history
from monitoring.alignment_metrics import AlignmentMonitor
from trading.decision_interface import TradingDecisionEngine, write_trading_consensus_dashboard
from bot_route_maps import (
    COMMAND_TO_ICAO,
    REPLY_BTN,
    polymarket_compact_mode,
    reply_button_action,
    resolve_callback_city_icao,
    resolve_callback_detailed_icao,
    resolve_command_city_icao,
    resolve_detailed_icao,
    resolve_tomorrow_callback,
)
from bot_runtime_helpers import (
    build_performance_message,
    build_status_message,
    send_bulk_tomorrow_analysis,
    send_tomorrow_callback_analysis,
)
from bot_minute_runtime import (
    build_watchdog_incidents,
    build_minute_runtime_snapshot,
    emit_watchdog_incidents,
    finish_cycle,
    is_non_critical_source,
    is_watchdog_warmup_reason,
    log_runtime_issue,
    mark_cycle_start,
    mark_source_attempt,
    mark_source_failure,
    mark_source_partial,
    mark_source_standby,
    set_source_mode,
    mark_source_success,
    mark_station_attempt,
    mark_station_issue,
    mark_station_success,
    read_minute_runtime_snapshot,
    seed_startup_runtime_snapshot,
    should_emit_runtime_alert,
    sync_odds_source_from_trade_feed,
    write_minute_runtime_snapshot,
)
from card_renderers import (
    render_ltac_model_report,
    render_performance_report,
    render_station_payload_card,
    render_station_snapshot_card,
    render_status_report,
    render_tomorrow_card,
)
from city_reply_payload import build_city_reply_payload
from ltac_provider import read_ltac_model_snapshot
from market.market_provider import build_market_scan_rows
from db.station_provider import (
    build_performance_snapshot,
    build_runtime_status_snapshots,
    build_station_lines_for_performance,
    get_station_snapshot,
)
from text_formatters import (
    format_conditions_line,
    format_human_status_label,
    format_models_line,
    format_spread_line,
    format_temperature_sources_line,
)
from forecast.project_regimes import compute_weather_regime
from project_trading import (
    compute_contract_edge,
    compute_late_day_boundary_risk,
    compute_market_edge_signal,
    compute_temperature_market_opportunities,
    compute_trade_decision,
    summarize_market_alignment,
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
PROCESS_LOCK_FILE  = runtime_file("polymeteo.lock")
PROCESS_PID_FILE   = runtime_file("polymeteo.pid")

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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / EGLC",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / ZSPD",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / RJTT",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / EDDM",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / LFPG",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / EPWA",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / EHAM",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / LEMD",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / LTAC",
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
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / EFHK",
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

TELEGRAM_ACTIVE_ICAOS = (
    "LLBG",  # Tel Aviv
    "LTFM",  # Istanbul
    "UUWW",  # Moscow
    "LTAC",  # Ankara: visible in bot, but market alerts stay gated below.
    "EGLC",  # London: visible in bot as guarded/watch, alerts stay gated below.
)
TELEGRAM_ACTIVE_ICAO_SET = frozenset(TELEGRAM_ACTIVE_ICAOS)
UI_VISIBLE_ICAOS = TELEGRAM_ACTIVE_ICAOS
TELEGRAM_ALERT_ICAOS = (
    "LLBG",  # Tel Aviv
    "LTFM",  # Istanbul
    "UUWW",  # Moscow
)
TELEGRAM_ALERT_ICAO_SET = frozenset(TELEGRAM_ALERT_ICAOS)

UI_CITY_LABELS = {
    "UUWW": "🇷🇺 Moscow",
    "LLBG": "🇮🇱 Tel Aviv",
    "LTFM": "🇹🇷 Istanbul",
    "EGLC": "🇬🇧 London",
    "ZSPD": "🇨🇳 Shanghai",
    "RJTT": "🇯🇵 Tokyo",
    "EDDM": "🇩🇪 Munich",
    "LFPG": "🇫🇷 Paris",
    "EPWA": "🇵🇱 Warsaw",
    "EHAM": "🇳🇱 Amsterdam",
    "LEMD": "🇪🇸 Madrid",
    "LTAC": "🇹🇷 Ankara",
    "EFHK": "🇫🇮 Helsinki",
}


def iter_ui_icaos():
    return [icao for icao in UI_VISIBLE_ICAOS if icao in STATIONS]


def is_telegram_active_icao(icao):
    return str(icao or "").upper() in TELEGRAM_ACTIVE_ICAO_SET


def is_telegram_alert_icao(icao):
    return str(icao or "").upper() in TELEGRAM_ALERT_ICAO_SET


def build_telegram_city_pause_notice(icao):
    cfg = STATIONS.get(icao, {"name": icao})
    active_cities = ", ".join(UI_CITY_LABELS.get(code, STATIONS[code]["name"]) for code in iter_ui_icaos())
    return (
        f"⏸ <b>{cfg['name']}</b> временно убран из Telegram-режима.\n"
        "Сбор данных и статистика по городу продолжаются в фоне.\n"
        f"В Telegram сейчас работаем только с: <b>{active_cities}</b>."
    )


def send_city_tg(icao, msg, chat_id=None):
    if not is_telegram_alert_icao(icao):
        return False
    send_tg(msg, chat_id=chat_id)
    return True


def build_reply_keyboard_rows():
    rows = [[{"text": "🌍 All active cities"}]]
    current_row = []
    for icao in iter_ui_icaos():
        current_row.append({"text": UI_CITY_LABELS.get(icao, STATIONS[icao]["name"])})
        if len(current_row) == 2:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)
    rows.extend(
        [
            [{"text": "📊 Анализ"}, {"text": "📊 Статистика"}, {"text": "📈 Решения"}],
            [{"text": "🔮 Завтра"}, {"text": "🌙 Ночь Париж"}],
            [{"text": "🔄 Обновить"}],
            [{"text": "➖ Скрыть меню"}],
        ]
    )
    return rows


def build_inline_city_rows(prefix=""):
    rows = []
    current_row = []
    for icao in iter_ui_icaos():
        cfg = STATIONS[icao]
        current_row.append(
            {
                "text": UI_CITY_LABELS.get(icao, cfg["name"]),
                "callback_data": f"{prefix}{cfg['cmd']}",
            }
        )
        if len(current_row) == 2:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)
    return rows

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
DAY_STATE_FLOOR_FILE = data_file("day_state_floor.json")
DAY_STATE_REGRESSION_AUDIT_FILE = data_file("day_max_regression_audit.jsonl")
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

_DAY_MAX_PRESERVE_FIELDS = (
    "day_max",
    "day_max_time_local",
    "day_max_hour_local",
    "day_max_time_unknown",
    "peak_lock_first_local",
    "peak_lock_first_hour_local",
    "last_day_state_info",
    "last_time_of_day_info",
)

def _float_or_none(value):
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None

def _read_json_dict(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"  [json load {path}] {e}")
        return {}

def _best_saved_day_max_row(icao, local_date=None):
    best = None
    best_max = None
    for saved_data in (_read_json_dict(DAY_STATE_FILE), _read_json_dict(DAY_STATE_FLOOR_FILE)):
        saved = saved_data.get(icao)
        if not isinstance(saved, dict):
            continue
        if local_date is not None and saved.get("date") != local_date:
            continue
        saved_max = _float_or_none(saved.get("day_max"))
        if saved_max is None:
            continue
        if best_max is None or saved_max > best_max:
            best = saved
            best_max = saved_max
    return best, best_max

def _append_day_max_regression_audit(
    icao,
    *,
    local_date,
    saved_max,
    candidate_max,
    source,
    saved_row=None,
):
    try:
        row = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "event": "prevented_regression",
            "icao": icao,
            "date": local_date,
            "saved_max": saved_max,
            "candidate_max": candidate_max,
            "source": source,
            "saved_time_local": (saved_row or {}).get("day_max_time_local"),
        }
        with open(DAY_STATE_REGRESSION_AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"  [day_max_regression_audit] {e}")

def _update_day_max_floor_file(data):
    floor = _read_json_dict(DAY_STATE_FLOOR_FILE)
    changed = False
    for icao, candidate in data.items():
        if not isinstance(candidate, dict):
            continue
        candidate_date = candidate.get("date")
        candidate_max = _float_or_none(candidate.get("day_max"))
        if candidate_date is None or candidate_max is None:
            continue

        saved = floor.get(icao)
        saved_max = _float_or_none(saved.get("day_max")) if isinstance(saved, dict) else None
        same_day = isinstance(saved, dict) and saved.get("date") == candidate_date
        if (not same_day) or saved_max is None or candidate_max > saved_max:
            floor[icao] = {field: candidate.get(field) for field in _DAY_MAX_PRESERVE_FIELDS if field in candidate}
            floor[icao]["date"] = candidate_date
            changed = True

    if changed:
        with open(DAY_STATE_FLOOR_FILE, "w", encoding="utf-8") as f:
            json.dump(floor, f, ensure_ascii=False)

def _merge_saved_day_max_floor(data):
    """Do not let a same-day restart overwrite a higher already observed max."""
    for icao, candidate in list(data.items()):
        if not isinstance(candidate, dict):
            continue
        saved, saved_max = _best_saved_day_max_row(icao, candidate.get("date"))
        if not isinstance(saved, dict) or saved_max is None:
            continue

        candidate_max = _float_or_none(candidate.get("day_max"))
        if candidate_max is not None and candidate_max >= saved_max:
            continue

        merged = dict(candidate)
        for field in _DAY_MAX_PRESERVE_FIELDS:
            if field in saved:
                merged[field] = saved.get(field)
        data[icao] = merged

        _append_day_max_regression_audit(
            icao,
            local_date=candidate.get("date"),
            saved_max=saved_max,
            candidate_max=candidate_max,
            source="save_day_state",
            saved_row=saved,
        )
        candidate_label = "missing" if candidate_max is None else f"{candidate_max:.1f}"
        print(
            f"  🔒 {icao} day_state floor preserved: "
            f"{saved_max:.1f}°C > {candidate_label}°C"
        )
    return data

def _apply_saved_day_max_floor_to_state(icao, local_date=None):
    """Lift in-memory day_max from disk if the same local day already saw more."""
    saved, saved_max = _best_saved_day_max_row(icao, local_date)
    if not isinstance(saved, dict):
        return False

    st = state.get(icao) or {}
    target_date = local_date or st.get("day_state_date") or saved.get("date")
    if saved.get("date") != target_date:
        return False

    current_max = _float_or_none(st.get("day_max"))
    if saved_max is None:
        return False
    if current_max is not None and current_max >= saved_max:
        return False

    for field in _DAY_MAX_PRESERVE_FIELDS:
        if field in saved:
            st[field] = saved.get(field)
    st["day_max"] = saved_max
    st["day_state_date"] = target_date
    saved_time = saved.get("day_max_time_local")
    time_note = f" в {saved_time}" if saved_time else ""
    current_label = "missing" if current_max is None else f"{current_max:.1f}"
    _append_day_max_regression_audit(
        icao,
        local_date=target_date,
        saved_max=saved_max,
        candidate_max=current_max,
        source="in_memory_state_floor",
        saved_row=saved,
    )
    print(
        f"  🔒 {icao} in-memory day_max floor restored: "
        f"{saved_max:.1f}°C > {current_label}°C{time_note}"
    )
    return True

def save_day_state():
    """Сохраняет текущий day_max каждого города с датой — переживает рестарт."""
    try:
        data = {}
        for icao in STATIONS:
            dm   = state[icao].get("day_max")
            date = state[icao].get("day_state_date")
            if date is not None:
                data[icao] = {
                    "day_max": dm,
                    "date": date,
                    "day_max_time_local": state[icao].get("day_max_time_local"),
                    "day_max_hour_local": state[icao].get("day_max_hour_local"),
                    "peak_lock_first_local": state[icao].get("peak_lock_first_local"),
                    "peak_lock_first_hour_local": state[icao].get("peak_lock_first_hour_local"),
                    "day_max_time_unknown": state[icao].get("day_max_time_unknown", False),
                    "last_good_metar": state[icao].get("last_good_metar"),
                    "last_good_metar_raw": state[icao].get("last_good_metar_raw"),
                    "last_good_metar_source": state[icao].get("last_good_metar_source"),
                    "last_good_metar_at": state[icao].get("last_good_metar_at"),
                    "last_day_state_info": state[icao].get("last_day_state_info"),
                    "last_time_of_day_info": state[icao].get("last_time_of_day_info"),
                    "last_source_qc_info": state[icao].get("last_source_qc_info"),
                    "last_source_reliability_info": state[icao].get("last_source_reliability_info"),
                    "verification_counters": state[icao].get("verification_counters"),
                    "last_verification_row_id": state[icao].get("last_verification_row_id"),
                    "last_verification_date": state[icao].get("last_verification_date"),
                }
        data = _merge_saved_day_max_floor(data)
        _update_day_max_floor_file(data)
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


def _get_wu_history_confirm(icao):
    try:
        station_state = state.get(icao) or {}
    except Exception:
        return None
    return station_state.get("last_wu_history_confirm")


def _current_market_reference_state(icao, *, current_temp=None, day_max=None):
    cfg = STATIONS[icao]
    st = state.get(icao) or {}
    forecast_decision = get_forecast_decision(icao)
    resolution_guard = build_resolution_guard(
        cfg,
        decision_source=(forecast_decision or {}).get("source"),
        closeout_mode=bool((st.get("last_temperature_contract") or {}).get("closeout_mode")),
        locked=bool((forecast_decision or {}).get("locked")),
        history_confirm=_get_wu_history_confirm(icao),
    )
    market_reference = build_market_reference_point(
        st,
        resolution_mode=resolution_guard.get("resolution_mode"),
    )
    truth_contract = build_temperature_truth_contract(
        cfg,
        st,
        resolution_guard=resolution_guard,
        market_reference=market_reference,
        current_temp=current_temp,
    )
    reference_temp = market_reference.get("market_reference_max_c")
    if reference_temp is None:
        reference_temp = day_max if day_max is not None else current_temp
    return {
        "resolution_guard": resolution_guard,
        "market_reference": market_reference,
        "truth_contract": truth_contract,
        "reference_temp": reference_temp,
        "reference_outcome": get_outcome(reference_temp, icao) if reference_temp is not None else None,
    }


def _market_reference_compact_note(market_reference_state, *, day_max=None):
    market_reference = (market_reference_state or {}).get("market_reference") or {}
    truth_contract = (market_reference_state or {}).get("truth_contract") or {}
    truth_note = build_temperature_truth_note(truth_contract, proxy_max_c=day_max)
    if not truth_note:
        return ""
    return f" | {truth_note['compact']}"


def _build_hot_market_signal_from_station(icao, *, snapshot=None):
    st = state.get(icao) or {}
    cfg = STATIONS.get(icao) or {}
    snapshot = snapshot or st.get("last_signal_snapshot") or {}
    now_utc = datetime.now(timezone.utc)
    local_now = now_utc + timedelta(hours=cfg.get("utc_offset", 0))
    truth_contract = st.get("last_temperature_truth_contract") or {}
    return build_hot_market_signal(
        current_temp_c=st.get("wu_temp") or st.get("pws_temp") or snapshot.get("current_temp"),
        day_max_c=st.get("day_max"),
        forecast_max_c=st.get("last_display_forecast") or st.get("predicted_max") or snapshot.get("predicted_max") or st.get("model_max_avg"),
        market_reference_max_c=snapshot.get("market_reference_max_c"),
        next_level_c=snapshot.get("next_level_target_c") or (st.get("last_temperature_contract") or {}).get("next_level_target_c"),
        boundary_margin=snapshot.get("boundary_margin") or (st.get("last_edge_info") or {}).get("boundary_margin"),
        edge_pct=snapshot.get("edge_pct") or (st.get("last_edge_info") or {}).get("edge_pct"),
        market_prob=(st.get("last_edge_info") or {}).get("market_prob"),
        confidence=snapshot.get("confidence") or st.get("confidence"),
        truth_status=truth_contract.get("truth_status"),
        alert_status=truth_contract.get("alert_status"),
        decision_ladder=truth_contract.get("decision_ladder"),
        temperature_phase=snapshot.get("temperature_phase") or (st.get("last_temperature_contract") or {}).get("temperature_phase"),
        hours_to_peak=snapshot.get("hours_to_peak"),
        resolution_guard_blocked=snapshot.get("resolution_guard_blocked"),
        resolution_guard_reason=snapshot.get("resolution_guard_reason"),
        odds_status=st.get("odds_status"),
        local_hour=local_now.hour + local_now.minute / 60.0,
        temp_history=st.get("temp_history", []),
    )


def _emit_preconfirmation_alert_if_needed(icao, *, hot_signal=None):
    st = state.get(icao) or {}
    cfg = STATIONS.get(icao) or {"name": icao}
    hot_signal = hot_signal or _build_hot_market_signal_from_station(icao)
    st["last_hot_market_signal"] = hot_signal

    previous_state = st.get("last_pre_alert_state")
    previous_signature = st.get("last_pre_alert_signature")
    last_alert_ts = st.get("last_pre_alert_ts") or 0.0

    current_state = str(hot_signal.get("pre_alert_state") or "none")
    current_signature = hot_signal.get("pre_alert_signature")
    if should_emit_preconfirmation_alert(
        previous_signature,
        previous_state,
        hot_signal,
        last_alert_ts=last_alert_ts,
    ):
        payload = build_preconfirmation_alert_payload(
            city=cfg["name"],
            signal=hot_signal,
        )
        if payload:
            send_city_tg(
                icao,
                "\n".join(
                    [
                        payload["title"],
                        payload["line"],
                        payload["detail"],
                        payload["truth_note"],
                    ]
                ),
            )
            st["last_pre_alert_ts"] = time.time()

    if current_state == "none":
        st["last_pre_alert_state"] = "none"
        st["last_pre_alert_signature"] = None
        return

    st["last_pre_alert_state"] = current_state
    st["last_pre_alert_signature"] = current_signature


def _ordered_station_poll_icaos():
    ranked = []
    for index, icao in enumerate(STATIONS):
        hot_signal = _build_hot_market_signal_from_station(icao)
        state[icao]["last_hot_market_signal"] = hot_signal
        ranked.append(
            (
                -(int(hot_signal.get("priority_score") or 0)),
                index,
                icao,
            )
        )
    ranked.sort()
    return [icao for _, _, icao in ranked]


def _run_hot_market_fast_pass(last_trade_feed_payload, cycle_started_at):
    hot_rows = sorted(
        [
            row for row in list((last_trade_feed_payload or {}).get("cities") or [])
            if row.get("icao") in STATIONS
            and (
                row.get("hot_market_tier") in {"hot", "warm"}
                or row.get("hot_market_watch_window_active")
            )
        ],
        key=lambda row: (
            0 if is_telegram_active_icao(row.get("icao")) else 1,
            -(int(row.get("hot_market_priority_score") or 0)),
            0 if row.get("hot_market_tier") == "hot" else 1,
            str(row.get("icao") or ""),
        ),
    )
    if not hot_rows:
        return False

    max_extra_passes = 2
    pass_count = 0
    updated = False
    hottest_interval = min(int(row.get("hot_market_poll_interval_sec") or POLL_INTERVAL) for row in hot_rows)

    while pass_count < max_extra_passes:
        remaining = (cycle_started_at + POLL_INTERVAL) - time.time()
        if remaining <= hottest_interval:
            break
        time.sleep(max(5, min(hottest_interval, remaining - 5)))
        for row in hot_rows[:5]:
            icao = row.get("icao")
            if icao not in STATIONS:
                continue
            st = state.get(icao) or {}
            last_processed = st.get("runtime_last_processed_at")
            if last_processed:
                try:
                    processed_dt = datetime.fromisoformat(str(last_processed))
                    if processed_dt.tzinfo is None:
                        processed_dt = processed_dt.replace(tzinfo=timezone.utc)
                    if (datetime.now(timezone.utc) - processed_dt).total_seconds() < max(15, hottest_interval - 5):
                        continue
                except Exception:
                    pass
            should_fast_refresh_odds = bool(
                row.get("hot_market_watch_window_active")
                or row.get("hot_market_tier") == "hot"
                or st.get("odds_status") in {"cached_context_only", "fetch_failed"}
                or not st.get("live_odds")
            )
            if should_fast_refresh_odds:
                try:
                    last_checked = st.get("odds_last_checked_at")
                    if last_checked is None:
                        force_refresh = True
                    else:
                        if getattr(last_checked, "tzinfo", None) is None:
                            last_checked = last_checked.replace(tzinfo=timezone.utc)
                        force_refresh = (datetime.now(timezone.utc) - last_checked).total_seconds() >= max(
                            10,
                            int(row.get("hot_market_poll_interval_sec") or POLL_INTERVAL) - 5,
                        )
                    if force_refresh:
                        fetch_live_odds(icao, force=True)
                except Exception:
                    pass
            result = poll_station(icao) or {}
            if result.get("status") in {"fresh", "partial"}:
                updated = True
        pass_count += 1
    return updated


def _process_wu_market_reference_updates():
    for icao, cfg in STATIONS.items():
        st = state.get(icao) or {}
        confirm_entry = st.get("last_wu_history_confirm") or {}
        previous_bucket = st.get("last_wu_source_signal_bucket")
        previous_status = st.get("last_wu_source_signal_status")
        previous_divergence_status = st.get("last_temperature_divergence_status")
        previous_divergence_signature = st.get("last_temperature_divergence_signature")
        market_reference = build_market_reference_point(
            st,
            resolution_mode="wu_daily_history_finalized" if cfg.get("wu_location") else None,
        )
        st["last_market_reference_info"] = market_reference

        if not cfg.get("wu_location"):
            continue

        current_bucket = market_reference.get("market_reference_bucket")
        current_status = confirm_entry.get("confirm_status")
        current_max = market_reference.get("market_reference_max_c")
        if current_bucket is not None:
            st["last_wu_source_signal_bucket"] = current_bucket
        if current_status:
            st["last_wu_source_signal_status"] = current_status
        if current_max is not None:
            st["last_wu_source_signal_max_c"] = current_max

        truth_contract = build_temperature_truth_contract(
            cfg,
            st,
            market_reference=market_reference,
            current_temp=st.get("wu_temp"),
        )
        divergence_alert = build_temperature_divergence_alert(
            truth_contract,
            proxy_max_c=st.get("day_max"),
        )
        if divergence_alert:
            st["last_temperature_divergence_status"] = divergence_alert["divergence_status"]
            st["last_temperature_divergence_signature"] = divergence_alert["signature"]
            if should_emit_temperature_divergence_alert(
                previous_divergence_signature,
                previous_divergence_status,
                divergence_alert,
            ):
                st["last_temperature_divergence_alert_ts"] = time.time()
                detail = divergence_alert.get("detail") or ""
                detail_block = f"{detail}\n" if detail else ""
                send_city_tg(
                    icao,
                    f"⚠️ <b>{cfg['name']} | SOURCE DIVERGENCE</b>\n"
                    f"{divergence_alert['headline']}\n"
                    f"{detail_block}"
                    f"{divergence_alert['status_line']}\n"
                    "Это не hard MAX confirm и не финальный рыночный резолв."
                )
        else:
            st["last_temperature_divergence_status"] = None
            st["last_temperature_divergence_signature"] = None

        if not should_emit_wu_source_update_alert(previous_bucket, previous_status, confirm_entry):
            continue

        proxy_day_max = st.get("day_max")
        proxy_text = (
            f"{float(proxy_day_max):.1f}°C → {get_outcome(float(proxy_day_max), icao)}"
            if proxy_day_max is not None
            else "нет proxy MAX"
        )
        market_text = (
            f"{float(current_max):.1f}°C → {int(current_bucket)}°C"
            if current_max is not None and current_bucket is not None
            else "нет settlement-source max"
        )
        send_city_tg(
            icao,
            f"🧭 <b>{cfg['name']} | WU SOURCE UPDATE</b>\n"
            f"WU daily summary теперь показывает: <b>{market_text}</b>\n"
            f"Прокси MAX бота: <b>{proxy_text}</b>\n"
            "Это market-aligned update с settlement source, но день ещё открыт — финальный резолв не подтверждён."
        )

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
    market_reference_state = _current_market_reference_state(
        icao,
        current_temp=current_temp,
        day_max=st.get("day_max"),
    )
    odds = st.get("live_odds") or {}
    predicted_outcome = get_outcome(final_max, icao) if final_max is not None else None
    predicted_key = predicted_outcome.replace("°C", "") if predicted_outcome else None
    snapshot = st.get("last_signal_snapshot") or {}
    best_snapshot = st.get("best_signal_snapshot") or {}
    resolution_guard = market_reference_state["resolution_guard"]
    market_reference = market_reference_state["market_reference"]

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
            "peak_lock_first_local": st.get("peak_lock_first_local"),
            "current_outcome": market_reference_state["reference_outcome"],
            "market_reference_max": _safe_round(market_reference.get("market_reference_max_c"), 1),
            "market_reference_bucket": market_reference.get("market_reference_bucket"),
            "market_reference_source": market_reference.get("market_reference_source"),
            "market_reference_status": market_reference.get("market_reference_status"),
            "temperature_truth_max": _safe_round(market_reference_state["truth_contract"].get("canonical_max_c"), 1),
            "temperature_truth_status": market_reference_state["truth_contract"].get("canonical_status"),
            "temperature_truth_contract_status": market_reference_state["truth_contract"].get("truth_status"),
            "temperature_decision_ladder": market_reference_state["truth_contract"].get("decision_ladder"),
            "temperature_source_divergence_status": market_reference_state["truth_contract"].get("source_divergence_status"),
        },
        "forecast": {
            "final_max": _safe_round(final_max, 1),
            "outcome": predicted_outcome,
            "confidence": (forecast_decision or {}).get("confidence") or st.get("confidence"),
            "source": (forecast_decision or {}).get("source"),
            "locked": bool((forecast_decision or {}).get("locked")),
            "resolution_mode": resolution_guard.get("resolution_mode"),
            "resolution_status": resolution_guard.get("status"),
            "resolution_guard_blocked": bool(resolution_guard.get("action_blocked")),
            "resolution_guard_reason": resolution_guard.get("reason"),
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
            "day_state": (st.get("last_day_state_info") or {}).get("state"),
            "day_state_bias": (st.get("last_day_state_info") or {}).get("trading_bias"),
            "last_signal": snapshot,
            "best_signal": best_snapshot,
        },
        "source_qc": _json_safe(st.get("last_source_qc_info") or {}),
        "source_reliability": _json_safe(st.get("last_source_reliability_info") or {}),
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


def build_source_verification_row(icao, log_entry, now_utc=None):
    return build_runtime_source_verification_row(
        icao=icao,
        cfg=STATIONS[icao],
        state_row=state[icao],
        log_entry=log_entry,
        now_utc=now_utc,
    )


def _build_station_closeout_log_entry(icao, *, date_local, day_max, predicted):
    st = state[icao]
    date_text = str(date_local or "")
    try:
        day_dt = datetime.strptime(date_text, "%Y-%m-%d")
        weekday = day_dt.weekday()
        month = day_dt.month
    except Exception:
        weekday = None
        month = None

    error = None
    if day_max is not None and predicted is not None:
        try:
            error = float(day_max) - float(predicted)
        except (TypeError, ValueError):
            error = None

    log_entry = {
        "date": date_text or None,
        "weekday": weekday,
        "month": month,
        "actual_peak_local": st.get("day_max_time_local"),
        "actual_peak_last_uptick_local": st.get("day_max_time_local"),
        "actual_peak_closeout_local": st.get("peak_lock_first_local"),
        "confidence": st.get("confidence"),
        "model_range": list(st.get("model_max_range") or []),
        "model_maxes": {k: round(v, 1) for k, v in st.get("model_maxes", {}).items()},
        "cloud_cover": st.get("_last_cloud_cover"),
        "humidity": st.get("_last_humidity"),
        "used_taf_tx": st.get("_last_used_taf_tx", False),
        "decision": (st.get("last_decision_info") or {}).get("decision"),
        "decision_reason": (st.get("last_decision_info") or {}).get("reason"),
        "decision_score": (st.get("last_decision_info") or {}).get("score"),
        "edge_pct": ((st.get("last_edge_info") or {}).get("edge_pct")),
        "contract_label": ((st.get("last_edge_info") or {}).get("contract_label")),
        "boundary_margin": ((st.get("last_edge_info") or {}).get("boundary_margin")),
        "anomaly": ((st.get("last_anomaly_info") or {}).get("anomaly")),
        "percentile": ((st.get("last_anomaly_info") or {}).get("percentile")),
        "anomaly_rarity": ((st.get("last_anomaly_info") or {}).get("rarity")),
        "consensus_status": ((st.get("last_consensus_info") or {}).get("status")),
        "consensus_score": ((st.get("last_consensus_info") or {}).get("score")),
        "consensus_delta": ((st.get("last_consensus_info") or {}).get("delta_from_consensus")),
        "nowcast_status": ((st.get("last_nowcast_info") or {}).get("status")),
        "nowcast_score": ((st.get("last_nowcast_info") or {}).get("score")),
        "boundary_risk_status": ((st.get("last_boundary_risk_info") or {}).get("status")),
        "boundary_risk_score": ((st.get("last_boundary_risk_info") or {}).get("score")),
        "boundary_risk_summary": ((st.get("last_boundary_risk_info") or {}).get("summary")),
        "day_state": ((st.get("last_day_state_info") or {}).get("state")),
        "day_state_bias": ((st.get("last_day_state_info") or {}).get("trading_bias")),
        "last_signal_time_utc": ((st.get("last_signal_snapshot") or {}).get("timestamp_utc")),
        "last_signal_source": ((st.get("last_signal_snapshot") or {}).get("source")),
        "last_signal_decision": ((st.get("last_signal_snapshot") or {}).get("decision")),
        "last_signal_reason": ((st.get("last_signal_snapshot") or {}).get("decision_reason")),
        "last_signal_score": ((st.get("last_signal_snapshot") or {}).get("decision_score")),
        "last_signal_edge_pct": ((st.get("last_signal_snapshot") or {}).get("edge_pct")),
        "last_signal_contract": ((st.get("last_signal_snapshot") or {}).get("contract_label")),
        "best_signal_time_utc": ((st.get("best_signal_snapshot") or {}).get("timestamp_utc")),
        "best_signal_source": ((st.get("best_signal_snapshot") or {}).get("source")),
        "best_signal_decision": ((st.get("best_signal_snapshot") or {}).get("decision")),
        "best_signal_reason": ((st.get("best_signal_snapshot") or {}).get("decision_reason")),
        "best_signal_score": ((st.get("best_signal_snapshot") or {}).get("decision_score")),
        "best_signal_edge_pct": ((st.get("best_signal_snapshot") or {}).get("edge_pct")),
        "best_signal_contract": ((st.get("best_signal_snapshot") or {}).get("contract_label")),
        "decision_timeline": list((st.get("decision_timeline") or [])[-20:]),
    }
    if day_max is not None:
        log_entry["real_max"] = round(float(day_max), 1)
    if predicted is not None:
        log_entry["predicted_max"] = round(float(predicted), 1)
    if error is not None:
        log_entry["error"] = round(error, 1)
    taf_info = st.get("last_taf_info") or {}
    if taf_info.get("tx") is not None:
        log_entry["taf_tx"] = taf_info.get("tx")
    return log_entry


def _finalize_station_local_day(icao, *, date_local, now_utc=None, reason="rollover"):
    st = state[icao]
    now_utc = now_utc or datetime.now(timezone.utc)
    target_date = str(date_local or "").strip()
    if not target_date:
        return None

    source_qc = st.get("last_source_qc_info") or {}
    if source_qc.get("taf_present") is False:
        taf_state = "taf_missing"
    elif source_qc.get("taf_parse_ok") is False:
        taf_state = "taf_parse_failed"
    elif source_qc.get("taf_window_alignment_flag") is False:
        taf_state = "taf_unaligned"
    elif source_qc:
        taf_state = "taf_ready"
    else:
        taf_state = "taf_unknown"

    audit_base = {
        "timestamp_utc": now_utc.isoformat(timespec="seconds"),
        "icao": icao,
        "date_local": target_date,
        "reason": reason,
        "has_day_max": st.get("day_max") is not None,
        "has_signal_snapshot": bool(st.get("last_signal_snapshot")),
        "has_temperature_contract": bool(st.get("last_temperature_contract")),
        "has_source_qc": bool(source_qc),
        "temperature_phase": (st.get("last_temperature_contract") or {}).get("temperature_phase"),
        "closeout_mode": bool((st.get("last_temperature_contract") or {}).get("closeout_mode")),
        "consensus_status": ((st.get("last_consensus_info") or {}).get("status")),
        "nowcast_state": ((st.get("last_nowcast_info") or {}).get("status")) or "missing",
        "day_state": ((st.get("last_day_state_info") or {}).get("state")),
        "taf_state": taf_state,
        "taf_present": source_qc.get("taf_present"),
        "taf_parse_ok": source_qc.get("taf_parse_ok"),
        "taf_window_alignment_flag": source_qc.get("taf_window_alignment_flag"),
        "taf_used_tx": st.get("_last_used_taf_tx", False),
    }

    if st.get("last_verification_date") == target_date:
        append_closeout_audit_row(
            {
                **audit_base,
                "audit_status": "skip_already_finalized",
                "skip_reason": "verification_row_already_exists",
                "verification_row_id": st.get("last_verification_row_id"),
            }
        )
        return None

    day_max = st.get("day_max")
    predicted = get_forecast_value(icao)
    if predicted is None:
        predicted = st.get("model_max_avg")
    audit_base["has_predicted"] = predicted is not None
    try:
        audit_base["day_max"] = None if day_max is None else round(float(day_max), 1)
    except (TypeError, ValueError):
        audit_base["day_max"] = None
    try:
        audit_base["predicted_max"] = None if predicted is None else round(float(predicted), 1)
    except (TypeError, ValueError):
        audit_base["predicted_max"] = None

    has_closeout_payload = any(
        value is not None
        for value in (
            day_max,
            predicted,
            st.get("last_signal_snapshot"),
            st.get("last_temperature_contract"),
            st.get("last_source_qc_info"),
        )
    )
    if not has_closeout_payload:
        append_closeout_audit_row(
            {
                **audit_base,
                "audit_status": "skip_missing_payload",
                "skip_reason": "no_closeout_payload",
            }
        )
        print(f"  ℹ️ {icao} verification skip for {target_date}: нет payload ({reason})")
        return None

    closeout_guard = build_closeout_truth_path_guard(
        day_max=day_max,
        last_signal=st.get("last_signal_snapshot"),
        truth_contract=st.get("last_temperature_truth_contract"),
    )
    audit_base.update(
        {
            "truth_path_guard_status": closeout_guard.get("status"),
            "truth_path_guard_reference_max": closeout_guard.get("reference_max_c"),
            "truth_path_guard_reference_delta": closeout_guard.get("reference_delta_c"),
            "truth_path_guard_reference_field": closeout_guard.get("reference_field"),
        }
    )
    if not closeout_guard.get("allowed", True):
        append_closeout_audit_row(
            {
                **audit_base,
                "audit_status": closeout_guard.get("status"),
                "skip_reason": closeout_guard.get("reason"),
            }
        )
        print(
            f"  🛑 {icao} verification blocked for {target_date}: "
            f"{closeout_guard.get('reason')} "
            f"(day_max={day_max}, reference={closeout_guard.get('reference_max_c')}, "
            f"delta={closeout_guard.get('reference_delta_c')})"
        )
        return None

    log_entry = _build_station_closeout_log_entry(
        icao,
        date_local=target_date,
        day_max=day_max,
        predicted=predicted,
    )
    verification_row = build_source_verification_row(icao, log_entry, now_utc=now_utc)
    verification_row["row_id"] = verification_row.get("row_id") or f"live:{target_date}:{icao}"
    row_id = append_source_verification_row(verification_row)
    verification_row["row_id"] = row_id
    st["last_verification_row_id"] = row_id
    st["last_verification_date"] = target_date
    st["verification_counters"] = update_verification_counters(
        st.get("verification_counters"),
        verification_row,
    )
    append_closeout_audit_row(
        {
            **audit_base,
            "audit_status": "finalized",
            "skip_reason": None,
            "verification_row_id": row_id,
            "verification_quality_grade": verification_row.get("verification_quality_grade"),
            "taf_support_state": verification_row.get("taf_support_state"),
            "taf_support_flag": verification_row.get("taf_support_flag"),
            "nowcast_support_state": verification_row.get("nowcast_support_state"),
            "nowcast_hit_flag": verification_row.get("nowcast_hit_flag"),
            "nowcast_false_alarm_flag": verification_row.get("nowcast_false_alarm_flag"),
        }
    )
    st["stats_log"].append(log_entry)
    st["last_source_reliability_info"] = build_source_reliability_profile(
        stats_log=st.get("stats_log"),
        source_qc_history=st.get("source_qc_history"),
        verification_counters=st.get("verification_counters"),
    )
    if day_max is not None and predicted is not None:
        error = float(day_max) - float(predicted)
        print(
            f"  📊 {icao} статистика за день ({target_date}): реально={day_max:.1f}°C, "
            f"прогноз={predicted:.1f}°C, ошибка={error:+.1f}°C, clouds={log_entry.get('cloud_cover')}"
        )
    else:
        print(
            f"  📊 {icao} verification row ({target_date}) сохранён как partial "
            f"(real={day_max}, forecast={predicted}, reason={reason})"
        )
    save_stats_log(state)
    return verification_row

# ─────────────────────────────────────────────────────────
# СОСТОЯНИЕ
# ─────────────────────────────────────────────────────────

state = {icao: {
    "day_max":          None,
    "day_max_time_local": None,
    "day_max_hour_local": None,
    "peak_lock_first_local": None,
    "peak_lock_first_hour_local": None,
    "day_max_time_unknown": False,
    "day_state_date":   None,
    "last_metar_raw":   "",
    "last_metar":       None,
    "last_good_metar_raw": "",
    "last_good_metar":  None,
    "last_good_metar_source": None,
    "last_good_metar_at": None,
    "last_taf_raw":     "",
    "last_taf_info":    None,
    "taf_updated_at":   None,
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
    "odds_status":      "unknown",
    "odds_context_status": None,
    "odds_last_checked_at": None,
    "odds_last_error":  None,
    "odds_context_quotes": {},
    "odds_context_updated_at": None,
    "polymarket_url":   "",   # актуальный URL (заполняется при первом fetch_live_odds)
    "pws_temp":         None, # температура с частной PWS станции
    "pws_time":         None, # время последнего обновления PWS
    "wu_temp":          None, # live WU temp for the resolution station; not a finalized daily high
    "wu_time_utc":      None, # время последнего WU наблюдения
    "last_wu_obs":      None, # расширенный WU snapshot для external nowcast
    # Полный прогноз (влажность, UV, радиация, облачность, осадки)
    "forecast_full":    None,   # dict hourly+daily от Open-Meteo (forecast_days=2)
    "forecast_loaded_at": None,
    "satellite_radiation": None, # dict от Open-Meteo Satellite Radiation API
    "satellite_loaded_at": None,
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
    "last_parallel_consensus_info": None,
    "last_alignment_metrics_info": None,
    "last_trading_decision_engine_state": None,
    "last_consensus_summary": None,
    "last_nowcast_info":  None,
    "last_boundary_risk_info": None,
    "last_regime_info":   None,
    "last_day_state_info": None,
    "last_time_of_day_info": None,
    "last_temperature_contract": None,
    "last_source_qc_info": None,
    "last_source_reliability_info": None,
    "source_qc_history": [],
    "verification_counters": {},
    "last_verification_row_id": None,
    "last_verification_date": None,
    "last_early_warning_info": None,
    "last_upstream_info": None,
    "last_airport_truth_info": None,
    "last_trajectory_info": None,
    "last_signal_snapshot": None,
    "best_signal_snapshot": None,
    "last_temperature_divergence_status": None,
    "last_temperature_divergence_signature": None,
    "last_temperature_divergence_alert_ts": 0.0,
    "last_pre_alert_state": None,
    "last_pre_alert_signature": None,
    "last_pre_alert_ts": 0.0,
    "last_hot_market_signal": None,
    "decision_timeline": [],
    "runtime_last_attempt_at": None,
    "runtime_last_success_at": None,
    "runtime_last_processed_at": None,
    "runtime_last_published_at": None,
    "runtime_status": "unknown",
    "runtime_publish_status": "unknown",
    "runtime_publish_eligible": False,
    "model_cycle_updated_at": None,
    "runtime_last_error": None,
    "runtime_last_error_stage": None,
    "runtime_last_detail": None,
    "runtime_updated_sources": [],
    "last_moscow_live_archive_status": None,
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
    "recent_update_ids": deque(maxlen=500),
    "recent_update_id_set": set(),
    "recent_callback_ids": deque(maxlen=500),
    "recent_callback_id_set": set(),
    "recent_callback_actions": {},
    "runtime_sources": {},
    "runtime_cycle": {},
    "runtime_alerts": {},
    "last_successful_cycle_at": None,
}

_process_lock_handle = None


def get_station_local_day(icao, now_utc=None):
    cfg = STATIONS[icao]
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    dynamic_offset = get_current_utc_offset(cfg["tz"])
    offset = dynamic_offset if dynamic_offset is not None else cfg["utc_offset"]
    return (now_utc + timedelta(hours=offset)).strftime("%Y-%m-%d"), offset


def reset_station_day_tracking(icao, local_today=None, persist=True):
    st = state[icao]
    if local_today is None:
        local_today, _ = get_station_local_day(icao)

    st["day_max"] = None
    st["day_max_time_local"] = None
    st["day_max_hour_local"] = None
    st["peak_lock_first_local"] = None
    st["peak_lock_first_hour_local"] = None
    st["day_max_time_unknown"] = False
    st["day_state_date"] = local_today
    st["alerted"] = set()
    st["_last_used_taf_tx"] = False
    st["last_boundary_risk_info"] = None
    st["last_day_state_info"] = None
    st["last_time_of_day_info"] = None
    st["last_temperature_contract"] = None
    st["last_signal_snapshot"] = None
    st["best_signal_snapshot"] = None
    st["decision_timeline"] = []

    if persist:
        save_day_state()


def ensure_station_day_state_current(icao, now_utc=None):
    local_today, offset = get_station_local_day(icao, now_utc=now_utc)
    st = state[icao]
    saved_date = st.get("day_state_date")
    if saved_date == local_today:
        _apply_saved_day_max_floor_to_state(icao, local_today)
        return False

    old_max = st.get("day_max")
    old_time = st.get("day_max_time_local")
    if saved_date:
        _finalize_station_local_day(
            icao,
            date_local=saved_date,
            now_utc=now_utc,
            reason="ensure_station_day_state_current",
        )
        bias = compute_systematic_bias(icao)
        st["systematic_bias"] = bias
        if abs(bias) > 0.1:
            print(f"  🔧 {icao} систематический bias (EWMA): {bias:+.2f}°C (будет добавлен к прогнозам)")
    reset_station_day_tracking(icao, local_today=local_today, persist=True)
    old_max_str = f"{old_max:.1f}°C" if old_max is not None else "—"
    old_time_str = f" в {old_time}" if old_time else ""
    print(
        f"  🔄 {icao} авто-сброс day_max: {saved_date or 'unknown'} → {local_today} "
        f"(старый MAX {old_max_str}{old_time_str}, offset={offset:+.1f}h)"
    )
    return True


def _append_moscow_live_archive_if_needed(icao):
    if icao != "UUWW":
        return None
    try:
        result = append_moscow_live_archive_row(cfg=STATIONS[icao], station_state=state[icao])
        state[icao]["last_moscow_live_archive_status"] = result
        return result
    except Exception as exc:
        state[icao]["last_moscow_live_archive_status"] = {
            "status": "error",
            "reason": str(exc),
        }
        print(f"  [Moscow live archive] {exc}")
        return None


def ensure_single_instance():
    global _process_lock_handle
    lock_path = str(PROCESS_LOCK_FILE)
    pid_path = str(PROCESS_PID_FILE)

    handle = open(lock_path, "w", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        try:
            existing_pid = PROCESS_PID_FILE.read_text(encoding="utf-8").strip()
        except Exception:
            existing_pid = "unknown"
        print(f"  ⚠️ Бот уже запущен в другом процессе (PID: {existing_pid})")
        handle.close()
        raise SystemExit(1)

    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    _process_lock_handle = handle
    try:
        PROCESS_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass


def release_single_instance():
    global _process_lock_handle
    try:
        PROCESS_PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass

    if _process_lock_handle is None:
        return

    try:
        fcntl.flock(_process_lock_handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        _process_lock_handle.close()
    except Exception:
        pass
    _process_lock_handle = None


atexit.register(release_single_instance)


def should_process_telegram_update(update_id):
    try:
        update_id = int(update_id)
    except Exception:
        return True

    recent_ids = bot_state.setdefault("recent_update_ids", deque(maxlen=500))
    recent_id_set = bot_state.setdefault("recent_update_id_set", set())
    if update_id in recent_id_set:
        return False

    if len(recent_ids) == recent_ids.maxlen:
        oldest = recent_ids[0]
        recent_id_set.discard(oldest)

    recent_ids.append(update_id)
    recent_id_set.add(update_id)
    return True


def should_process_callback_event(callback_id, chat_id, data, cooldown_sec=2.5):
    try:
        callback_id_str = str(callback_id or "")
    except Exception:
        callback_id_str = ""

    recent_ids = bot_state.setdefault("recent_callback_ids", deque(maxlen=500))
    recent_id_set = bot_state.setdefault("recent_callback_id_set", set())
    recent_actions = bot_state.setdefault("recent_callback_actions", {})
    now_ts = time.time()

    if callback_id_str:
        if callback_id_str in recent_id_set:
            return False
        if len(recent_ids) == recent_ids.maxlen:
            oldest = recent_ids[0]
            recent_id_set.discard(oldest)
        recent_ids.append(callback_id_str)
        recent_id_set.add(callback_id_str)

    action_key = f"{chat_id}:{data}"
    last_ts = float(recent_actions.get(action_key, 0.0) or 0.0)
    recent_actions[action_key] = now_ts

    stale_keys = [key for key, ts in recent_actions.items() if now_ts - float(ts) > 30.0]
    for key in stale_keys:
        recent_actions.pop(key, None)

    if now_ts - last_ts < cooldown_sec:
        return False
    return True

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

def fetch(url, timeout=15, retries=2, retry_delay=2, extra_headers=None, source="UnifiedHTTP"):
    return fetch_text(
        url,
        timeout=timeout,
        user_agent="PolymeteoUnified/4.0",
        accept="application/json, text/plain, */*",
        extra_headers=extra_headers,
        retries=retries,
        retry_delay=retry_delay,
        source=source,
    )


def _is_network_endpoint_degraded(endpoint):
    try:
        snapshot = get_network_health_snapshot()
        return str(endpoint) in set(snapshot.get("degraded") or [])
    except Exception:
        return False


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
    if not is_telegram_active_icao(icao):
        if chat_id is not None:
            send_tg(build_telegram_city_pause_notice(icao), chat_id)
        return
    msg = build_station_analysis(icao, detailed=detailed)
    keyboard_rows = []
    keyboard_rows.append([
        {"text": "🌍 Меню", "callback_data": "menu"},
        {"text": "⬇️ Показать меню", "callback_data": "show_reply_menu"},
    ])
    keyboard = {"inline_keyboard": keyboard_rows}
    tg_api("sendMessage", {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": msg,
        "parse_mode": "HTML",
        "reply_markup": keyboard,
    })


def send_tomorrow_analysis_card(icao, chat_id=None):
    if not is_telegram_active_icao(icao):
        if chat_id is not None:
            send_tg(build_telegram_city_pause_notice(icao), chat_id)
        return
    msg = build_tomorrow_analysis(icao)
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "🔙 К выбору городов", "callback_data": "tomorrow"},
            ],
            [
                {"text": "🌍 Меню", "callback_data": "menu"},
                {"text": "⬇️ Показать меню", "callback_data": "show_reply_menu"},
            ],
        ]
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
            "keyboard": build_reply_keyboard_rows(),
            "resize_keyboard": True,
            "one_time_keyboard": False,
            "input_field_placeholder": "Выберите город или действие",
        }
    })

def hide_reply_keyboard(chat_id=None):
    tg_api("sendMessage", {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": "Меню скрыто. Вернуть его можно кнопкой ниже или командой /menu.",
        "reply_markup": {
            "remove_keyboard": True,
        }
    })
    tg_api("sendMessage", {
        "chat_id": chat_id or TELEGRAM_CHAT_ID,
        "text": "⬇️ Если понадобится, меню можно вернуть в один тап.",
        "reply_markup": {
            "inline_keyboard": [[
                {"text": "⬇️ Показать меню", "callback_data": "show_reply_menu"},
                {"text": "🌍 Меню", "callback_data": "menu"},
            ]]
        }
    })

def send_menu(chat_id=None):
    now_utc   = datetime.now(timezone.utc)
    user_time = (now_utc + timedelta(hours=USER_UTC_OFFSET)).strftime("%H:%M")
    lines = [f"🌍 <b>PolymeteoX | {user_time}</b>", "━━━━━━━━━━━━━━━━━━━━━━━━"]

    for icao in iter_ui_icaos():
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
        market_reference_state = _current_market_reference_state(icao, current_temp=temp, day_max=dm)
        truth_contract = market_reference_state["truth_contract"]
        outcome_label = temperature_truth_outcome_label(truth_contract)

        # Риск .5
        thrs    = cfg["alert_thresholds"]
        ref_t   = market_reference_state["reference_temp"] if market_reference_state["reference_temp"] is not None else (dm if dm is not None else temp)
        nearest = min(thrs, key=lambda x: abs(ref_t - x))
        dist    = abs(ref_t - nearest)
        r_ref = round_half_up(ref_t)
        frac_ref = ref_t - int(ref_t)
        bnd = int(ref_t) + 0.5
        mgn = (bnd - ref_t) if frac_ref < 0.5 else (ref_t - bnd)
        flt = (r_ref + 1) if frac_ref < 0.5 else (r_ref - 1)
        if mgn < 0.3:
            dist_str = f"🚨 {outcome_label}: {r_ref}°C | -{mgn:.1f}°C до смены на {flt}°C"
        elif mgn < 0.6:
            dist_str = f"⚠️ {outcome_label}: {r_ref}°C | запас {mgn:.1f}°C"
        else:
            dist_str = f"✅ {outcome_label}: {r_ref}°C | запас {mgn:.1f}°C"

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
        dm_str += _market_reference_compact_note(market_reference_state, day_max=dm)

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
                {"text": "🌍 All active cities",    "callback_data": "all"},
            ],
            *build_inline_city_rows(),
            [
                {"text": "🔮 Завтра",        "callback_data": "tomorrow"},
                {"text": "🌙 Ночь Париж",    "callback_data": "parnight"},
            ],
            [
                {"text": "🎯 Polymarket",     "callback_data": "polymarket"},
            ],
            [
                {"text": "📊 Статистика",     "callback_data": "stats"},
                {"text": "📈 Решения",        "callback_data": "performance"},
            ],
            [
                {"text": "⬇️ Показать меню",   "callback_data": "show_reply_menu"},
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

def compute_confidence(
    model_spread,
    factors,
    metar_age_min,
    has_metar,
    source_qc=None,
    source_reliability=None,
    city_code=None,
    regime=None,
):
    return compute_forecast_confidence(
        model_spread,
        factors,
        metar_age_min,
        has_metar,
        source_qc=source_qc,
        source_reliability=source_reliability,
        city_code=city_code,
        regime=regime,
    )


def compute_confidence_compat(
    model_spread,
    factors,
    metar_age_min,
    has_metar,
    **kwargs,
):
    try:
        signature = inspect.signature(compute_confidence)
    except (TypeError, ValueError):
        signature = None

    if signature is None:
        return compute_confidence(model_spread, factors, metar_age_min, has_metar, **kwargs)

    parameters = signature.parameters
    if any(param.kind == inspect.Parameter.VAR_KEYWORD for param in parameters.values()):
        return compute_confidence(model_spread, factors, metar_age_min, has_metar, **kwargs)

    supported_kwargs = {key: value for key, value in kwargs.items() if key in parameters}
    return compute_confidence(model_spread, factors, metar_age_min, has_metar, **supported_kwargs)

def _round_forecast_value(value):
    if value is None:
        return None
    try:
        return round(float(value), 1)
    except Exception:
        return None


def _format_local_clock_hhmm(value):
    if value is None:
        return None
    try:
        total_minutes = int(round(float(value) * 60.0))
    except Exception:
        return None
    hour = (total_minutes // 60) % 24
    minute = total_minutes % 60
    return f"{hour:02d}:{minute:02d}"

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
    forecast_max=None,
    display_tmax=None,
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
        "forecast_max": _round_forecast_value(forecast_max if forecast_max is not None else final_value),
        "display_tmax": _round_forecast_value(display_tmax if display_tmax is not None else final_value),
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
        if decision.get("forecast_max") is None:
            decision["forecast_max"] = decision.get("raw_forecast") or decision.get("final_max")
        if decision.get("display_tmax") is None:
            decision["display_tmax"] = decision.get("final_max")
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
        factors = st.get("last_factors", {}) or {}
        closeout_mode = bool(factors.get("past_peak") or factors.get("peak_locked"))
        day_max_value = _round_forecast_value(st.get("day_max"))
        value = day_max_value if closeout_mode and day_max_value is not None else max(fallback_values)
        return {
            "final_max": value,
            "forecast_max": max(fallback_values),
            "display_tmax": value,
            "confidence": st.get("confidence"),
            "source": "fallback:closeout_daymax" if closeout_mode and day_max_value is not None else f"fallback:{fallback_source}",
            "locked": closeout_mode or fallback_source == "day_max",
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


def _update_source_quality_state(
    icao,
    *,
    nearby=None,
    consensus_info=None,
    nowcast_info=None,
    day_state_info=None,
    temperature_contract=None,
    append_history=False,
    cycle_utc=None,
):
    st = state[icao]
    now_utc = datetime.now(timezone.utc)
    dynamic_offset = get_current_utc_offset(STATIONS[icao]["tz"])
    effective_offset = dynamic_offset if dynamic_offset is not None else STATIONS[icao]["utc_offset"]
    local_hour = int((now_utc + timedelta(hours=effective_offset)).hour)
    metar = st.get("last_metar") or {}
    taf_raw = st.get("last_taf_raw") or ""
    taf_parsed = st.get("last_taf_info")
    if taf_raw and not taf_parsed:
        taf_parsed = parse_taf(taf_raw, icao)
    contract = build_source_qc_contract(
        cycle_utc=cycle_utc or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        icao=icao,
        state_row=st,
        metar=metar,
        taf_raw=taf_raw,
        taf_parsed=taf_parsed,
        nearby=nearby or [],
        consensus_info=consensus_info or st.get("last_consensus_info") or {},
        nowcast_info=nowcast_info or st.get("last_nowcast_info") or {},
        day_state_info=day_state_info or st.get("last_day_state_info") or {},
        temperature_contract=temperature_contract or st.get("last_temperature_contract") or {},
        local_hour=local_hour,
    )
    st["last_source_qc_info"] = contract
    if append_history:
        st["source_qc_history"] = update_source_qc_history(st.get("source_qc_history"), contract)
    reliability = build_source_reliability_profile(
        stats_log=st.get("stats_log"),
        source_qc_history=st.get("source_qc_history"),
        verification_counters=st.get("verification_counters"),
    )
    st["last_source_reliability_info"] = reliability
    return contract, reliability


def _ensure_source_quality_state(
    icao,
    *,
    nearby=None,
    consensus_info=None,
    nowcast_info=None,
    day_state_info=None,
    temperature_contract=None,
):
    st = state[icao]
    if st.get("last_source_qc_info") and st.get("last_source_reliability_info"):
        return st.get("last_source_qc_info"), st.get("last_source_reliability_info")
    return _update_source_quality_state(
        icao,
        nearby=nearby,
        consensus_info=consensus_info,
        nowcast_info=nowcast_info,
        day_state_info=day_state_info,
        temperature_contract=temperature_contract,
        append_history=False,
    )


def _build_temperature_display_contract(
    *,
    current_temp,
    day_max,
    forecast_max,
    forecast_truth_max=None,
    hours_to_peak,
    past_peak,
    peak_locked,
    day_state_info=None,
    metar_age_min=None,
    taf_tx=None,
    model_spread=None,
    nowcast_info=None,
    factors=None,
    spread=None,
    history_hint=None,
    resolution_guard=None,
):
    day_state_info = day_state_info or {}
    nowcast_info = nowcast_info or {}
    factors = factors or {}
    resolution_guard = resolution_guard or {}
    candidate_forecast = _round_forecast_value(forecast_max)
    raw_forecast = _round_forecast_value(forecast_truth_max if forecast_truth_max is not None else forecast_max)
    observed_daymax = _round_forecast_value(day_max)
    current_value = _round_forecast_value(current_temp)
    raw_hours = None
    if hours_to_peak is not None:
        try:
            raw_hours = max(0.0, float(hours_to_peak))
        except Exception:
            raw_hours = None

    temperature_phase = str(day_state_info.get("temperature_phase") or "")
    if not temperature_phase:
        if past_peak:
            temperature_phase = "past_peak"
        elif peak_locked:
            temperature_phase = "closing_day"
        elif raw_hours is not None and raw_hours <= 1.0:
            temperature_phase = "near_peak"
        else:
            temperature_phase = "before_peak"

    closeout_mode = bool(temperature_phase in {"past_peak", "closing_day"} or day_state_info.get("closeout_mode"))
    display_hours = None if closeout_mode else raw_hours
    observed_reference = observed_daymax if observed_daymax is not None else current_value

    if closeout_mode and observed_daymax is not None:
        display_tmax = observed_daymax
    elif candidate_forecast is not None:
        display_tmax = candidate_forecast
    elif raw_forecast is not None:
        display_tmax = raw_forecast
    else:
        display_tmax = observed_reference

    conflict_flags = []
    if closeout_mode:
        conflict_flags.append("closeout_mode")
    if resolution_guard.get("status") == "provisional_fact_unconfirmed":
        conflict_flags.append("resolution_finalization_pending")
    if raw_forecast is None:
        conflict_flags.append("forecast_fallback_mode")
    if metar_age_min is not None and float(metar_age_min) >= 35:
        conflict_flags.append("stale_metar")
    if peak_locked and not past_peak:
        conflict_flags.append("peak_locked_without_strict_past_peak")
    if (
        closeout_mode
        and observed_daymax is not None
        and raw_forecast is not None
        and float(raw_forecast) > float(observed_daymax) + 0.3
    ):
        conflict_flags.append("forecast_above_daymax_after_peak")
    if taf_tx is not None and raw_forecast is not None and abs(float(raw_forecast) - float(taf_tx)) >= 1.5:
        conflict_flags.append("taf_conflict")
    if str(nowcast_info.get("status") or "") in {"medium", "high"}:
        conflict_flags.append("nowcast_conflict")
    if model_spread is not None and float(model_spread) >= 2.5:
        conflict_flags.append("model_spread_high")

    primary_driver = None
    secondary_driver = None
    main_limiter = None
    resolution_pending = resolution_guard.get("status") == "provisional_fact_unconfirmed"

    if closeout_mode:
        if resolution_pending:
            primary_driver = "локальный пик уже наблюдался, но финальный максимум ещё не подтверждён"
            if observed_daymax is not None:
                secondary_driver = (
                    f"внутри дня станция уже доходила до {float(observed_daymax):.1f}°C, "
                    "но final daily high ещё может пересчитаться"
                )
            main_limiter = "финальный максимум дня ещё ждёт подтверждения daily history"
        else:
            primary_driver = "пик уже подтверждён фактом"
            if observed_daymax is not None:
                secondary_driver = f"текущий daymax {float(observed_daymax):.1f}°C держит базу дня"
    else:
        wind_bonus = float(factors.get("wind_bonus") or 0.0)
        cloud_penalty = float(factors.get("cloud_penalty") or 0.0)
        rain_penalty = float(factors.get("rain_penalty") or 0.0)
        ts_penalty = float(factors.get("ts_penalty") or 0.0)
        sea_breeze_penalty = float(factors.get("sea_breeze_penalty") or 0.0)

        if spread is not None and float(spread) >= 12:
            primary_driver = "сухой воздух оставляет место для прогрева"
        elif wind_bonus >= 0.5:
            primary_driver = "ветер сейчас помогает добору"
        elif history_hint:
            primary_driver = str(history_hint)

        if float(factors.get("growth_bias") or 0.0) >= 0.5:
            secondary_driver = "внутридневной темп пока поддерживает рост"
        elif str(day_state_info.get("state") or "") == "ACCELERATING":
            secondary_driver = "темп роста пока позволяет идти к верхнему сценарию"

        if ts_penalty <= -1.0:
            main_limiter = "гроза может быстро обрушить максимум"
        elif rain_penalty <= -0.5:
            main_limiter = "осадки могут быстро срезать Tmax"
        elif cloud_penalty <= -0.8:
            main_limiter = "облака режут прогрев"
        elif spread is not None and float(spread) <= 4:
            main_limiter = "влажный воздух тормозит прогрев"
        elif sea_breeze_penalty <= -0.8:
            main_limiter = "смена ветра может быстро охладить станцию"

    forecast_conflict_reason = None
    confidence_reason = None
    if resolution_pending and observed_daymax is not None:
        forecast_conflict_reason = (
            "Даже после локального пика рынок резолвится по финализированному daily history, "
            "поэтому этот максимум пока считаем только предварительным."
        )
        confidence_reason = (
            f"Надёжность ограниченная: внутри дня станция уже доходила до {float(observed_daymax):.1f}°C, "
            "но финальный WU daily high ещё не подтверждён."
        )
    elif "forecast_above_daymax_after_peak" in conflict_flags and observed_daymax is not None:
        forecast_conflict_reason = (
            f"После пика forecast всё ещё выше daymax на {float(raw_forecast) - float(observed_daymax):+.1f}°C, поэтому этот upside считаем шумом."
        )
        confidence_reason = (
            f"Надёжность ниже: после пика forecast всё ещё выше факта, поэтому активный upside считаем шумом и держим базу по {float(observed_daymax):.1f}°C."
        )
    elif "stale_metar" in conflict_flags and metar_age_min is not None:
        confidence_reason = f"Надёжность ниже: наблюдения уже старые, {int(float(metar_age_min))} мин без новой сводки."
        if forecast_conflict_reason is None:
            forecast_conflict_reason = "Текущая база может сдвинуться после нового METAR, потому что live-наблюдения уже стареют."
    elif closeout_mode and observed_daymax is not None:
        confidence_reason = f"Надёжность выше: пик уже подтверждён фактом, и база держится около {float(display_tmax):.1f}°C."
    elif model_spread is not None and float(model_spread) >= 2.5:
        confidence_reason = f"Надёжность ниже: модели спорят на {float(model_spread):.1f}°C."
        forecast_conflict_reason = f"Ансамбль не даёт одной чистой вершины дня: разброс моделей {float(model_spread):.1f}°C."
    elif "taf_conflict" in conflict_flags and taf_tx is not None and raw_forecast is not None:
        forecast_conflict_reason = f"TAF держит {float(taf_tx):.1f}°C, а базовый forecast сейчас {float(raw_forecast):.1f}°C."
    elif "nowcast_conflict" in conflict_flags:
        forecast_conflict_reason = "Nowcast уже видит краткосрочный погодный риск, который может быстро сломать базу."
    elif "forecast_fallback_mode" in conflict_flags:
        forecast_conflict_reason = "База собрана из fallback-логики, поэтому запаса по уверенности здесь нет."

    return {
        "temperature_phase": temperature_phase,
        "display_tmax": display_tmax,
        "forecast_max": raw_forecast if raw_forecast is not None else display_tmax,
        "daymax": observed_daymax,
        "hours_to_peak": display_hours,
        "past_peak": bool(past_peak),
        "peak_locked": bool(peak_locked),
        "closeout_mode": closeout_mode,
        "conflict_flags": conflict_flags,
        "confidence_reason": confidence_reason,
        "primary_driver": primary_driver,
        "secondary_driver": secondary_driver,
        "main_limiter": main_limiter,
        "forecast_conflict_reason": forecast_conflict_reason,
        "remaining_gain": max(
            0.0,
            float((raw_forecast if raw_forecast is not None else display_tmax) or 0.0) - float((observed_reference if observed_reference is not None else 0.0) or 0.0),
        ),
    }

def invalidate_forecast_decision(icao):
    st = state[icao]
    st["forecast_decision"] = None
    st["last_display_forecast"] = None
    st["predicted_max"] = None

def _get_trading_context(icao):
    cfg = STATIONS[icao]
    st = state[icao]
    ensure_station_day_state_current(icao)

    dm = st.get("day_max")
    d = st.get("last_metar") or {}
    cur_temp, _ = get_temp(d) if d else (None, None)
    if st.get("wu_temp") is not None:
        cur_temp = float(st["wu_temp"])
    model_avg = st.get("model_max_avg")

    now_utc = datetime.now(timezone.utc)
    local_now = now_utc + timedelta(hours=cfg["utc_offset"])
    daily_forecast = get_daily_forecast(icao, day=0) or {}
    peak_h = cfg.get("peak_local", 14)
    local_today, _ = get_station_local_day(icao, now_utc=now_utc)
    hours_to_peak = max(0.0, peak_h - (local_now.hour + local_now.minute / 60.0))
    past_peak = local_now.hour >= peak_h + 1
    cached_contract = st.get("last_temperature_contract") or {}
    if st.get("day_state_date") == local_today and cached_contract:
        if cached_contract.get("past_peak") is not None:
            past_peak = bool(cached_contract.get("past_peak"))
        if cached_contract.get("hours_to_peak") is None:
            hours_to_peak = None
        elif hours_to_peak is None:
            hours_to_peak = cached_contract.get("hours_to_peak")
    sunrise_hour = _parse_clock_hour(daily_forecast.get("sunrise"))
    sunset_hour = _parse_clock_hour(daily_forecast.get("sunset"))
    model_range = st.get("model_max_range")
    model_spread = (model_range[1] - model_range[0]) if model_range else None
    if d.get("dewpoint_c_precise") is not None and cur_temp is not None:
        spread = round(float(cur_temp) - float(d["dewpoint_c_precise"]), 1)
    elif d.get("dewpoint_c") is not None and cur_temp is not None:
        spread = round(float(cur_temp) - float(d["dewpoint_c"]), 1)
    else:
        spread = None

    factors = st.get("last_factors", {}) or {}
    decision = get_forecast_decision(icao)
    predicted = None
    if decision:
        predicted = decision.get("forecast_max")
        if predicted is None:
            predicted = decision.get("final_max")
    if predicted is None:
        predicted = st.get("predicted_max")
    taf = parse_taf(st.get("last_taf_raw", ""), icao) if st.get("last_taf_raw") else {}
    if d and cur_temp is not None and st.get("forecast_decision") is None:
        try:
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
    peak_locked = bool(factors.get("peak_locked", False))
    if st.get("day_state_date") == local_today and cached_contract.get("peak_locked") is not None:
        peak_locked = bool(cached_contract.get("peak_locked")) or peak_locked
    nowcast_info = compute_nowcast_risk(
        fh=get_forecast_hour(icao, day=0),
        fd=daily_forecast,
        pressure_history=st.get("pressure_history", []),
        temp_history=st.get("temp_history", []),
        factors=factors,
        external_obs=st.get("last_wu_obs"),
        station_obs={
            "temp": cur_temp,
            "sky": d.get("sky"),
            "phenomena": d.get("phenomena"),
            "wind_dir": d.get("wind_dir"),
            "wind_kt": d.get("wind_kt"),
        },
        wind_history=st.get("wind_history", []),
    )
    time_of_day_info = compute_time_of_day_phase(
        local_hour=local_now.hour + local_now.minute / 60.0,
        sunrise_hour=sunrise_hour,
        sunset_hour=sunset_hour,
        peak_local_hour=cfg.get("peak_local", 14),
    )
    day_state_info = compute_day_state(
        current_temp=cur_temp,
        predicted_max=predicted,
        day_max=dm,
        hours_to_peak=hours_to_peak,
        past_peak=past_peak,
        local_hour=local_now.hour + local_now.minute / 60.0,
        sunrise_hour=sunrise_hour,
        sunset_hour=sunset_hour,
        factors=factors,
        trajectory_info=build_temperature_trajectory(
            current_temp=cur_temp,
            predicted_max=predicted,
            day_max=dm,
            hours_to_peak=hours_to_peak,
            past_peak=past_peak,
            temp_history=st.get("temp_history", []),
            nowcast_info=nowcast_info,
        ),
        consensus_info={},
        nowcast_info=nowcast_info,
        time_of_day_phase=time_of_day_info.get("phase"),
    )
    reuse_cached_contract = (
        st.get("day_state_date") == local_today
        and bool(cached_contract)
        and cached_contract.get("daymax") == _round_forecast_value(dm)
        and cached_contract.get("forecast_max") == _round_forecast_value(predicted)
    )
    if reuse_cached_contract:
        temperature_contract = dict(cached_contract)
        temperature_contract["hours_to_peak"] = None if temperature_contract.get("closeout_mode") else hours_to_peak
    else:
        pre_resolution_guard = build_resolution_guard(
            cfg,
            decision_source=(decision or {}).get("source"),
            closeout_mode=bool(day_state_info.get("closeout_mode") or past_peak or peak_locked),
            locked=bool((decision or {}).get("locked") or peak_locked or past_peak),
            history_confirm=st.get("last_wu_history_confirm"),
        )
        temperature_contract = _build_temperature_display_contract(
            current_temp=cur_temp,
            day_max=dm,
            forecast_max=predicted,
            hours_to_peak=hours_to_peak,
            past_peak=past_peak,
            peak_locked=peak_locked,
            day_state_info=day_state_info,
            metar_age_min=st.get("metar_age_min"),
            taf_tx=taf.get("tx"),
            model_spread=model_spread,
            nowcast_info=nowcast_info,
            factors=factors,
            spread=spread,
            resolution_guard=pre_resolution_guard,
        )
    st["last_temperature_contract"] = dict(temperature_contract)
    source_qc_info, source_reliability_info = _ensure_source_quality_state(
        icao,
        nowcast_info=nowcast_info,
        day_state_info=day_state_info,
        temperature_contract=temperature_contract,
    )

    if st.get("forecast_decision") is None and temperature_contract.get("display_tmax") is not None:
        set_forecast_decision(
            icao,
            temperature_contract["display_tmax"],
            confidence=(st.get("last_safety_audit") or {}).get("confidence") or st.get("confidence"),
            source="trading_context_contract",
            locked=bool(temperature_contract.get("closeout_mode")),
            factors=factors,
            safety_audit=st.get("last_safety_audit") or {},
            raw_forecast=predicted,
            model_ref=model_avg,
            forecast_max=temperature_contract.get("forecast_max"),
            display_tmax=temperature_contract.get("display_tmax"),
        )
        decision = get_forecast_decision(icao)

    best = temperature_contract.get("display_tmax")
    locked = bool(temperature_contract.get("closeout_mode"))
    if best is None:
        if dm is not None and model_avg is not None:
            best = max(dm, model_avg)
        elif model_avg is not None:
            best = model_avg
        elif cur_temp is not None:
            best = cur_temp + hours_to_peak * 0.25
        else:
            return None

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
        "hours_to_peak": temperature_contract.get("hours_to_peak"),
        "peak_local": factors.get("peak_local"),
        "peak_local_astro": factors.get("peak_local_astro"),
        "thermal_lag_h": factors.get("thermal_lag_h"),
        "peak_local_source": factors.get("peak_local_source"),
        "issued_peak_local": _format_local_clock_hhmm(factors.get("peak_local")),
        "issue_local_time": local_now.strftime("%H:%M"),
        "model_spread": model_spread,
        "confidence": confidence,
        "safety_status": safety_audit.get("status"),
        "safety_priority": safety_audit.get("max_priority", 0),
        "current_temp": cur_temp,
        "day_max": dm,
        "model_avg": model_avg,
        "display_tmax": temperature_contract.get("display_tmax"),
        "forecast_max": temperature_contract.get("forecast_max"),
        "time_of_day_phase": time_of_day_info.get("phase"),
        "temperature_phase": temperature_contract.get("temperature_phase"),
        "past_peak": bool(temperature_contract.get("past_peak")),
        "peak_locked": bool(temperature_contract.get("peak_locked")),
        "closeout_mode": temperature_contract.get("closeout_mode"),
        "conflict_flags": list(temperature_contract.get("conflict_flags") or []),
        "confidence_reason": temperature_contract.get("confidence_reason"),
        "primary_driver": temperature_contract.get("primary_driver"),
        "secondary_driver": temperature_contract.get("secondary_driver"),
        "main_limiter": temperature_contract.get("main_limiter"),
        "forecast_conflict_reason": temperature_contract.get("forecast_conflict_reason"),
        "source_qc_info": source_qc_info,
        "source_reliability_info": source_reliability_info,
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


def build_market_alignment_line(icao, predicted_max, predicted_outcome=None, odds=None):
    odds = odds or get_odds(icao) or {}
    info = summarize_market_alignment(
        live_odds=odds,
        predicted_temp=predicted_max,
        predicted_outcome=predicted_outcome,
    )
    if not info:
        return None

    favorite_label = info["favorite_label"]
    implied_temp = info["implied_temp"]
    diff_c = abs(float(info["diff_c"]))

    if info["relation"] == "same":
        return f"💹 Рынок vs мы: совпадаем около <b>{favorite_label}°C</b> | средняя оценка рынка ~{implied_temp:.1f}°C"
    if info["relation"] == "we_higher":
        return (
            f"💹 Рынок vs мы: рынок <b>{favorite_label}°C</b> | мы выше на <b>+{diff_c:.1f}°C</b> "
            f"(средняя оценка рынка ~{implied_temp:.1f}°C)"
        )
    return (
        f"💹 Рынок vs мы: рынок <b>{favorite_label}°C</b> | рынок выше нас на <b>+{diff_c:.1f}°C</b> "
        f"(средняя оценка рынка ~{implied_temp:.1f}°C)"
    )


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
    if not d or predicted is None:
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
    now_utc = datetime.now(timezone.utc)
    local_now = now_utc + timedelta(hours=STATIONS[icao]["utc_offset"])
    sunrise_hour = _parse_clock_hour(fd.get("sunrise"))
    sunset_hour = _parse_clock_hour(fd.get("sunset"))

    ctx = _get_trading_context(icao) or {}
    resolution_guard = build_resolution_guard(
        STATIONS[icao],
        decision_source=(decision or {}).get("source"),
        closeout_mode=bool(ctx.get("closeout_mode")),
        locked=bool(ctx.get("locked")),
        history_confirm=st.get("last_wu_history_confirm"),
    )
    market_reference = build_market_reference_point(
        st,
        resolution_mode=resolution_guard.get("resolution_mode"),
    )
    truth_contract = build_temperature_truth_contract(
        STATIONS[icao],
        st,
        resolution_guard=resolution_guard,
        market_reference=market_reference,
        current_temp=temp,
    )
    source_qc_ctx = ctx.get("source_qc_info") or st.get("last_source_qc_info") or {}
    source_reliability_ctx = ctx.get("source_reliability_info") or st.get("last_source_reliability_info") or {}
    confidence = compute_confidence_compat(
        ctx.get("model_spread"),
        factors,
        st.get("metar_age_min"),
        d is not None,
        source_qc=source_qc_ctx,
        source_reliability=source_reliability_ctx,
        city_code=icao,
        regime=(st.get("last_temperature_contract") or {}).get("temperature_phase"),
    )
    edge_info = compute_market_edge(icao, predicted, confidence)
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
    time_of_day_info = compute_time_of_day_phase(
        local_hour=local_now.hour + local_now.minute / 60.0,
        sunrise_hour=sunrise_hour,
        sunset_hour=sunset_hour,
        peak_local_hour=STATIONS[icao].get("peak_local", 14),
    )
    day_state_info = compute_day_state(
        current_temp=temp,
        predicted_max=predicted,
        day_max=st.get("day_max"),
        hours_to_peak=ctx.get("hours_to_peak"),
        past_peak=bool(factors.get("past_peak")),
        local_hour=local_now.hour + local_now.minute / 60.0,
        sunrise_hour=sunrise_hour,
        sunset_hour=sunset_hour,
        factors=factors,
        trajectory_info=build_temperature_trajectory(
            current_temp=temp,
            predicted_max=predicted,
            day_max=st.get("day_max"),
            hours_to_peak=ctx.get("hours_to_peak"),
            past_peak=bool(factors.get("past_peak")),
            temp_history=st.get("temp_history", []),
            nowcast_info=nowcast_info,
        ),
        consensus_info=consensus_info,
        nowcast_info=nowcast_info,
        time_of_day_phase=time_of_day_info.get("phase"),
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
    parallel_consensus_info = build_parallel_consensus(
        station=icao,
        primary_max=predicted,
        primary_confidence=confidence,
        model_maxes=st.get("model_maxes") or {},
        model_avg=st.get("model_max_avg"),
        model_range=st.get("model_max_range"),
        taf_tx=(st.get("last_taf_info") or {}).get("tx"),
        factors=factors,
        nowcast_info=nowcast_info,
        day_state_info=day_state_info,
        source_reliability_info=source_reliability_ctx,
        station_bias_c=st.get("systematic_bias"),
        current_temp=temp,
        day_max=st.get("day_max"),
    )
    decision_info = compute_trade_decision(
        edge_info=edge_info,
        confidence=confidence,
        predicted_temp=predicted,
        anomaly_info=anomaly_info,
        consensus_info=consensus_info,
        nowcast_info=nowcast_info,
        factors=factors,
        boundary_risk_info=boundary_risk_info,
        day_state_info=day_state_info,
    )
    if truth_contract.get("decision_ladder") == "blocked_by_source_mismatch":
        decision_info = {
            "decision": "NO_TRADE",
            "reason": "proxy и settlement source расходятся; MAX остаётся candidate-only",
            "score": 0.0,
        }
    if resolution_guard.get("action_blocked"):
        decision_info = {
            "decision": "NO_TRADE",
            "reason": resolution_guard.get("reason"),
            "score": 0.0,
        }
    safety_info = st.get("last_safety_audit") or {}
    if int(safety_info.get("max_priority") or 0) >= 3:
        decision_info = {
            "decision": "NO_TRADE",
            "reason": "страховочная проверка нашла красный флаг в прогнозе",
            "score": 0.0,
        }

    hot_market_signal = build_hot_market_signal(
        current_temp_c=temp,
        day_max_c=st.get("day_max"),
        forecast_max_c=predicted,
        market_reference_max_c=market_reference.get("market_reference_max_c"),
        next_level_c=(st.get("last_temperature_contract") or {}).get("next_level_target_c"),
        boundary_margin=(edge_info or {}).get("boundary_margin"),
        edge_pct=(edge_info or {}).get("edge_pct"),
        market_prob=(edge_info or {}).get("market_prob"),
        confidence=confidence,
        truth_status=truth_contract.get("truth_status"),
        alert_status=truth_contract.get("alert_status"),
        decision_ladder=truth_contract.get("decision_ladder"),
        temperature_phase=(st.get("last_temperature_contract") or {}).get("temperature_phase"),
        hours_to_peak=ctx.get("hours_to_peak"),
        resolution_guard_blocked=resolution_guard.get("action_blocked"),
        resolution_guard_reason=resolution_guard.get("reason"),
        odds_status=st.get("odds_status"),
        local_hour=local_now.hour + local_now.minute / 60.0,
        temp_history=st.get("temp_history", []),
    )

    st["last_edge_info"] = edge_info
    st["last_market_opportunity_info"] = market_opportunity_info
    st["last_decision_info"] = decision_info
    st["last_anomaly_info"] = anomaly_info
    st["last_consensus_info"] = consensus_info
    st["last_parallel_consensus_info"] = parallel_consensus_info
    st["last_nowcast_info"] = nowcast_info
    st["last_boundary_risk_info"] = boundary_risk_info
    st["last_regime_info"] = regime_info
    st["last_day_state_info"] = day_state_info
    st["last_early_warning_info"] = early_warning_info
    st["last_upstream_info"] = upstream_info
    st["last_temperature_truth_contract"] = truth_contract
    st["last_hot_market_signal"] = hot_market_signal
    source_qc_info, source_reliability_info = _update_source_quality_state(
        icao,
        nearby=nearby,
        consensus_info=consensus_info,
        nowcast_info=nowcast_info,
        day_state_info=day_state_info,
        temperature_contract=st.get("last_temperature_contract") or {},
        append_history=False,
    )
    try:
        truth_max_for_consensus_eval = None
        if truth_contract.get("canonical_status") == "settlement_finalized":
            truth_max_for_consensus_eval = truth_contract.get("canonical_max_c")
        append_parallel_consensus_history(
            {
                "station": icao,
                "local_date": local_now.strftime("%Y-%m-%d"),
                "forecast_timestamp_utc": now_utc.isoformat(timespec="seconds"),
                "source": source,
                "primary_predicted_max": round(float(predicted), 1),
                "primary_confidence": int(round(float(confidence))),
                "consensus_predicted_max": parallel_consensus_info.get("consensus_max"),
                "consensus_confidence": parallel_consensus_info.get("consensus_confidence"),
                "consensus_spread": parallel_consensus_info.get("consensus_spread"),
                "consensus_regime": parallel_consensus_info.get("consensus_regime"),
                "consensus_quality_flag": parallel_consensus_info.get("consensus_quality_flag"),
                "alignment_with_primary": parallel_consensus_info.get("alignment_with_primary"),
                "delta_vs_primary": parallel_consensus_info.get("delta_vs_primary"),
                "reason_codes": parallel_consensus_info.get("reason_codes") or [],
                "supporting_models": parallel_consensus_info.get("supporting_models") or {},
                "truth_max": truth_max_for_consensus_eval,
                "temperature_truth_status": truth_contract.get("truth_status"),
                "temperature_truth_canonical_status": truth_contract.get("canonical_status"),
                "closeout_mode": bool(ctx.get("closeout_mode") or factors.get("past_peak") or factors.get("peak_locked")),
                "past_peak": bool(ctx.get("past_peak") or factors.get("past_peak")),
                "source_quality_grade": source_qc_info.get("source_quality_grade"),
                "source_reliability_score": source_reliability_info.get("reliability_score"),
            }
        )
    except Exception:
        # Shadow consensus logging must never break the live forecast path.
        pass
    consensus_summary = {
        "consensus_max": parallel_consensus_info.get("consensus_max"),
        "consensus_confidence": parallel_consensus_info.get("consensus_confidence"),
        "consensus_spread": parallel_consensus_info.get("consensus_spread"),
        "consensus_regime": parallel_consensus_info.get("consensus_regime"),
        "agreement_with_primary": parallel_consensus_info.get("delta_vs_primary"),
        "reason_codes": list(parallel_consensus_info.get("reason_codes") or []),
    }
    alignment_metrics_info = {
        "missing_data": True,
        "shadow_mode": True,
        "agreement_bucket": "missing_data",
    }
    decision_engine_state = {
        "state": "BREAKDOWN_STATE",
        "forecast_source_candidate": "none",
        "alignment_rate": None,
        "forecast_delta_abs": None,
        "confidence_delta_abs": None,
        "divergence_detected": False,
        "regime_mismatch": False,
        "shadow_mode": True,
        "reason_codes": ["alignment_engine_not_available"],
        "rollout_gate_passed": False,
    }
    try:
        alignment_monitor = AlignmentMonitor()
        alignment_metrics = alignment_monitor.compute(
            {
                "forecast": predicted,
                "confidence": confidence,
                "regime": (regime_info or {}).get("regime") or (day_state_info or {}).get("state"),
                "model_spread": ctx.get("model_spread"),
                "quality_flag": safety_info.get("status"),
            },
            parallel_consensus_info,
            station=icao,
            local_date=local_now.strftime("%Y-%m-%d"),
            timestamp_utc=now_utc.isoformat(timespec="seconds"),
        )
        alignment_monitor.log_hourly(alignment_metrics)
        alignment_monitor.log_daily(alignment_metrics)
        decision_engine = TradingDecisionEngine(alignment_monitor=alignment_monitor)
        trading_decision = decision_engine.decide(
            {
                "metrics": alignment_metrics,
                "station": icao,
                "local_date": local_now.strftime("%Y-%m-%d"),
                "reason_codes": parallel_consensus_info.get("reason_codes") or [],
            }
        )
        decision_engine.log_decision(trading_decision, alignment_metrics)
        write_trading_consensus_dashboard(
            current_metrics=alignment_metrics,
            current_decision=trading_decision,
        )
        alignment_metrics_info = alignment_metrics.to_dict()
        decision_engine_state = trading_decision.to_snapshot()
    except Exception as exc:
        alignment_metrics_info["error"] = str(exc)
        decision_engine_state["reason_codes"] = ["alignment_or_decision_engine_failed_safe"]
    st["last_alignment_metrics_info"] = alignment_metrics_info
    st["last_trading_decision_engine_state"] = decision_engine_state
    st["last_consensus_summary"] = consensus_summary
    closeout_seen = bool(
        (st.get("last_temperature_contract") or {}).get("closeout_mode")
        or ctx.get("closeout_mode")
        or factors.get("past_peak")
        or factors.get("peak_locked")
    )
    if closeout_seen and st.get("peak_lock_first_local") is None:
        st["peak_lock_first_local"] = local_now.strftime("%H:%M")
        st["peak_lock_first_hour_local"] = local_now.hour + local_now.minute / 60.0
        save_day_state()

    snapshot = {
        "timestamp_utc": now_utc.strftime("%H:%M"),
        "timestamp_iso_utc": now_utc.isoformat(timespec="seconds"),
        "source": source,
        "predicted_max": round(float(predicted), 1),
        "display_tmax": _safe_round(ctx.get("display_tmax"), 1),
        "forecast_max": _safe_round(ctx.get("forecast_max"), 1),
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
        "parallel_consensus_max": parallel_consensus_info.get("consensus_max"),
        "parallel_consensus_confidence": parallel_consensus_info.get("consensus_confidence"),
        "parallel_consensus_spread": parallel_consensus_info.get("consensus_spread"),
        "parallel_consensus_quality_flag": parallel_consensus_info.get("consensus_quality_flag"),
        "parallel_consensus_alignment": parallel_consensus_info.get("alignment_with_primary"),
        "parallel_consensus_delta_vs_primary": parallel_consensus_info.get("delta_vs_primary"),
        "parallel_consensus_regime": parallel_consensus_info.get("consensus_regime"),
        "parallel_consensus_reason_codes": list(parallel_consensus_info.get("reason_codes") or []),
        "decision_engine_state": decision_engine_state,
        "consensus_summary": consensus_summary,
        "alignment_metrics": alignment_metrics_info,
        "nowcast_status": (nowcast_info or {}).get("status"),
        "boundary_risk_status": (boundary_risk_info or {}).get("status"),
        "day_state": (day_state_info or {}).get("state"),
        "day_state_bias": (day_state_info or {}).get("trading_bias"),
        "issue_local_time": local_now.strftime("%H:%M"),
        "hours_to_peak": ctx.get("hours_to_peak"),
        "peak_local": ctx.get("peak_local"),
        "peak_local_astro": ctx.get("peak_local_astro"),
        "thermal_lag_h": ctx.get("thermal_lag_h"),
        "peak_local_source": ctx.get("peak_local_source"),
        "issued_peak_local": ctx.get("issued_peak_local"),
        "past_peak": bool(ctx.get("past_peak")),
        "closeout_mode": bool(ctx.get("closeout_mode")),
        "safety_status": safety_info.get("status"),
        "safety_priority": int(safety_info.get("max_priority") or 0),
        "source_quality_summary": source_qc_info.get("quality_summary"),
        "source_quality_grade": source_qc_info.get("source_quality_grade"),
        "source_quality_reason": source_qc_info.get("source_quality_reason"),
        "source_conflict_flags": list(source_qc_info.get("source_conflict_flags") or []),
        "observation_trust_score": source_qc_info.get("observation_trust_score"),
        "source_reliability_score": source_reliability_info.get("reliability_score"),
        "resolution_mode": resolution_guard.get("resolution_mode"),
        "resolution_status": resolution_guard.get("status"),
        "resolution_guard_blocked": bool(resolution_guard.get("action_blocked")),
        "resolution_guard_reason": resolution_guard.get("reason"),
        "wu_history_target_local_date": (st.get("last_wu_history_confirm") or {}).get("target_local_date"),
        "wu_history_confirm_status": (st.get("last_wu_history_confirm") or {}).get("confirm_status"),
        "wu_history_finalized": bool((st.get("last_wu_history_confirm") or {}).get("finalized")),
        "wu_history_summary_max_c": _safe_round((st.get("last_wu_history_confirm") or {}).get("source_summary_max_c"), 1),
        "market_reference_max_c": _safe_round(market_reference.get("market_reference_max_c"), 1),
        "market_reference_bucket": market_reference.get("market_reference_bucket"),
        "market_reference_source": market_reference.get("market_reference_source"),
        "market_reference_status": market_reference.get("market_reference_status"),
        "temperature_truth_max_c": _safe_round(truth_contract.get("canonical_max_c"), 1),
        "temperature_truth_bucket": truth_contract.get("canonical_bucket"),
        "temperature_truth_source": truth_contract.get("canonical_source"),
        "temperature_truth_status": truth_contract.get("canonical_status"),
        "temperature_decision_ladder": truth_contract.get("decision_ladder"),
        "temperature_alert_status": truth_contract.get("alert_status"),
        "temperature_hard_max_alert_allowed": bool(truth_contract.get("hard_max_alert_allowed")),
        "temperature_source_divergence_c": _safe_round(truth_contract.get("source_divergence_c"), 1),
        "temperature_source_divergence_status": truth_contract.get("source_divergence_status"),
        "temperature_truth_watchlist": bool(truth_contract.get("watchlist")),
        "temperature_truth_reason": truth_contract.get("reason"),
        "hot_market_tier": hot_market_signal.get("hot_market_tier"),
        "hot_market_poll_interval_sec": hot_market_signal.get("poll_interval_sec"),
        "hot_market_priority_score": hot_market_signal.get("priority_score"),
        "hot_market_watch_window_active": hot_market_signal.get("watch_window_active"),
        "hot_market_watch_window_reason": hot_market_signal.get("watch_window_reason"),
        "hot_market_threshold_pressure_score": hot_market_signal.get("threshold_pressure_score"),
        "hot_market_threshold_pressure_band": hot_market_signal.get("threshold_pressure_band"),
        "hot_market_short_temp_rate_c_per_h": hot_market_signal.get("short_temp_rate_c_per_h"),
        "hot_alert_state": hot_market_signal.get("routing_state"),
        "pre_alert_state": hot_market_signal.get("pre_alert_state"),
        "pre_alert_line": hot_market_signal.get("pre_alert_line"),
    }

    st["last_signal_snapshot"] = snapshot
    if _signal_snapshot_rank(snapshot) >= _signal_snapshot_rank(st.get("best_signal_snapshot")):
        st["best_signal_snapshot"] = snapshot
    _append_decision_timeline(icao, snapshot)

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
    if _is_network_endpoint_degraded("aviationweather"):
        return None
    url = STATIONS[icao]["avwx_url"]
    raw = fetch(url, timeout=3, retries=0, retry_delay=0, source="AviationWeather")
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


def fetch_aviationweather_metar(icao):
    return fetch_avwx(icao)


def fetch_noaa_metar(icao):
    cfg = STATIONS.get(icao) or {}
    metar_raw = fetch(cfg.get("metar_url"))
    if not metar_raw:
        return None
    for line in str(metar_raw).split("\n"):
        line = line.strip()
        if not line.startswith(icao):
            continue
        parsed = parse_metar(line, icao)
        if parsed is None:
            return None
        parsed["source"] = "NOAA txt"
        parsed["_source_raw"] = line
        return parsed
    return None


def fetch_checkwx_metar(icao):
    api_key = str(CHECKWX_API_KEY or "").strip()
    if not api_key:
        return None

    url = f"https://api.checkwx.com/metar/{icao}/decoded"
    raw = fetch(
        url,
        timeout=15,
        retries=1,
        retry_delay=1,
        extra_headers={"X-API-Key": api_key},
        source="CheckWX",
    )
    if not raw:
        return None

    try:
        data = json.loads(raw)
        obs_list = data.get("data") if isinstance(data, dict) else None
        if not isinstance(obs_list, list) or not obs_list:
            return None
        obs = obs_list[0] or {}

        raw_metar = (
            obs.get("raw_text")
            or obs.get("raw")
            or obs.get("icao", "").strip()
        )
        if raw_metar:
            parsed_raw = parse_metar(str(raw_metar), icao)
        else:
            parsed_raw = None

        decoded = parsed_raw or {
            "raw": str(raw_metar or ""),
            "icao": icao,
            "time_utc": None,
            "obs_age_min": None,
            "temp_c": None,
            "temp_c_precise": None,
            "dewpoint_c": None,
            "dewpoint_c_precise": None,
            "wind_dir": None,
            "wind_kt": None,
            "wind_gust": None,
            "qnh_hpa": None,
            "sky": [],
            "phenomena": [],
            "cavok": False,
        }

        temp_c = obs.get("temperature") or obs.get("temp") or {}
        dewpoint_c = obs.get("dewpoint") or obs.get("dewp") or {}
        wind = obs.get("wind") or {}
        bar = obs.get("barometer") or {}
        observed = obs.get("observed") or obs.get("observed_at") or obs.get("time") or ""

        def _extract_nested(value):
            if isinstance(value, dict):
                for key in ("celsius", "meters_per_second", "hpa", "degrees", "value"):
                    if value.get(key) is not None:
                        return value.get(key)
            return value

        if decoded.get("temp_c_precise") is None:
            value = _extract_nested(temp_c)
            if value is not None:
                decoded["temp_c_precise"] = float(value)
                decoded["temp_c"] = round(decoded["temp_c_precise"])
        if decoded.get("dewpoint_c_precise") is None:
            value = _extract_nested(dewpoint_c)
            if value is not None:
                decoded["dewpoint_c_precise"] = float(value)
                decoded["dewpoint_c"] = round(decoded["dewpoint_c_precise"])
        if decoded.get("wind_dir") is None:
            value = _extract_nested(wind.get("degrees"))
            if value is not None:
                decoded["wind_dir"] = str(int(float(value))).zfill(3)
        if decoded.get("wind_kt") is None:
            value = wind.get("speed_kts")
            if value is None:
                value = _extract_nested(wind.get("speed"))
                if value is not None:
                    value = float(value) * 1.94384
            if value is not None:
                decoded["wind_kt"] = int(round(float(value)))
        if decoded.get("wind_gust") is None:
            value = wind.get("gust_kts")
            if value is not None:
                decoded["wind_gust"] = int(round(float(value)))
        if decoded.get("qnh_hpa") is None:
            value = _extract_nested(bar)
            if value is not None:
                decoded["qnh_hpa"] = int(round(float(value)))
        if observed and decoded.get("obs_age_min") is None:
            try:
                observed_dt = datetime.fromisoformat(str(observed).replace("Z", "+00:00"))
                decoded["time_utc"] = f"{observed_dt.hour:02d}:{observed_dt.minute:02d}Z"
                decoded["obs_age_min"] = max(0, int((datetime.now(timezone.utc) - observed_dt).total_seconds() / 60))
            except Exception:
                pass

        decoded["source"] = "CheckWX"
        return decoded
    except Exception as e:
        print(f"  [CheckWX {icao}] {e}")
        return None


def _minutes_since_iso(value):
    if not value:
        return None
    try:
        normalized = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return max(0, int((datetime.now(timezone.utc) - dt).total_seconds() / 60))
    except Exception:
        return None


def _remember_last_good_metar(icao, metar_payload, source_name):
    if not metar_payload:
        return
    st = state[icao]
    st["last_good_metar"] = copy.deepcopy(metar_payload)
    st["last_good_metar_raw"] = (metar_payload.get("raw") or st.get("last_good_metar_raw") or "").strip()
    st["last_good_metar_source"] = source_name
    st["last_good_metar_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")


def _get_cached_metar_fallback(icao):
    st = state[icao]
    cached = st.get("last_good_metar") or st.get("last_metar")
    if not cached:
        return None

    payload = copy.deepcopy(cached)
    cached_source = st.get("last_good_metar_source") or payload.get("source") or "cached"
    cache_age_min = _minutes_since_iso(st.get("last_good_metar_at"))
    original_age = payload.get("obs_age_min")

    if cache_age_min is not None:
        if original_age is None:
            payload["obs_age_min"] = cache_age_min
        else:
            payload["obs_age_min"] = max(int(original_age), cache_age_min)

    payload["source"] = f"{cached_source} / cache"
    return payload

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
    # Startup restore is best-effort only: it must not block bot launch.
    raw = fetch(url, timeout=4, retries=0, retry_delay=0)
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
            state[icao]["last_good_metar"] = saved.get("last_good_metar") or state[icao].get("last_good_metar")
            state[icao]["last_good_metar_raw"] = saved.get("last_good_metar_raw") or state[icao].get("last_good_metar_raw") or ""
            state[icao]["last_good_metar_source"] = saved.get("last_good_metar_source") or state[icao].get("last_good_metar_source")
            state[icao]["last_good_metar_at"] = saved.get("last_good_metar_at") or state[icao].get("last_good_metar_at")
            state[icao]["last_source_qc_info"] = saved.get("last_source_qc_info")
            state[icao]["last_source_reliability_info"] = saved.get("last_source_reliability_info")
            state[icao]["verification_counters"] = saved.get("verification_counters") or state[icao].get("verification_counters") or {}
            state[icao]["last_verification_row_id"] = saved.get("last_verification_row_id")
            state[icao]["last_verification_date"] = saved.get("last_verification_date")
            state[icao]["peak_lock_first_local"] = saved.get("peak_lock_first_local")
            state[icao]["peak_lock_first_hour_local"] = saved.get("peak_lock_first_hour_local")
            saved_max = saved.get("day_max")
            if saved_max is not None:
                current = state[icao].get("day_max") or 0
                if saved_max > current:
                    state[icao]["day_max"] = saved_max
                    state[icao]["day_max_time_local"] = saved.get("day_max_time_local")
                    state[icao]["day_max_hour_local"] = saved.get("day_max_hour_local")
                    state[icao]["day_max_time_unknown"] = saved.get("day_max_hour_local") is None
                    state[icao]["peak_lock_first_local"] = saved.get("peak_lock_first_local")
                    state[icao]["peak_lock_first_hour_local"] = saved.get("peak_lock_first_hour_local")
                    state[icao]["last_day_state_info"] = saved.get("last_day_state_info")
                    state[icao]["last_time_of_day_info"] = saved.get("last_time_of_day_info")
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
        _apply_saved_day_max_floor_to_state(icao, local_today)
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
                send_city_tg(
                    icao,
                    f"📊 <b>{STATIONS[icao]['name']} | МОДЕЛИ ОБНОВИЛИСЬ!</b>\n"
                    f"Было: {state[icao]['prev_model_avg']}°C\n"
                    f"Стало: <b>{new_avg}°C</b> ({direction} на {diff:.1f}°C)\n"
                    f"Рынок может быть переоценён или недооценён!"
                )

        state[icao]["prev_model_avg"]  = new_avg
        state[icao]["model_max_avg"]   = new_avg
        state[icao]["model_max_range"] = (round(min(vals), 1), round(max(vals), 1))
        state[icao]["model_cycle_updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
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
    mark_source_attempt(bot_state, "models", detail="load_all_models")
    success_cities = []
    failed_cities = []
    for icao in STATIONS:
        load_model(icao)
        if state[icao].get("model_max_avg") is not None:
            success_cities.append(icao)
        else:
            failed_cities.append(icao)
    if success_cities and failed_cities:
        mark_source_partial(
            bot_state,
            "models",
            success_cities=success_cities,
            failed_cities=failed_cities,
            detail=f"loaded={len(success_cities)} failed={len(failed_cities)}",
        )
    elif success_cities:
        mark_source_success(
            bot_state,
            "models",
            cities=success_cities,
            detail=f"loaded={len(success_cities)}",
        )
    else:
        mark_source_failure(
            bot_state,
            "models",
            "no station model averages were loaded",
            detail=f"failed={len(failed_cities)}",
        )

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
        state[icao]["forecast_loaded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        invalidate_forecast_decision(icao)
        print(f"  🌤 {icao} полный прогноз загружен")
    except Exception as e:
        print(f"  [forecast {icao}] {e}")

def load_all_forecasts():
    mark_source_attempt(bot_state, "forecast", detail="load_all_forecasts")
    success_cities = []
    failed_cities = []
    for icao in STATIONS:
        load_full_forecast(icao)
        if state[icao].get("forecast_full") is not None:
            success_cities.append(icao)
        else:
            failed_cities.append(icao)
    if success_cities and failed_cities:
        mark_source_partial(
            bot_state,
            "forecast",
            success_cities=success_cities,
            failed_cities=failed_cities,
            detail=f"loaded={len(success_cities)} failed={len(failed_cities)}",
        )
    elif success_cities:
        mark_source_success(
            bot_state,
            "forecast",
            cities=success_cities,
            detail=f"loaded={len(success_cities)}",
        )
    else:
        mark_source_failure(
            bot_state,
            "forecast",
            "forecast_full missing for all stations",
            detail=f"failed={len(failed_cities)}",
        )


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
            state[icao]["satellite_loaded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            print(f"  🛰 {icao} спутниковая радиация загружена")
    except Exception as e:
        print(f"  [satellite {icao}] {e}")


def load_all_satellite_radiation():
    mark_source_attempt(bot_state, "satellite", detail="load_all_satellite_radiation")
    success_cities = []
    failed_cities = []
    for icao in STATIONS:
        load_satellite_radiation(icao)
        if state[icao].get("satellite_radiation") is not None:
            success_cities.append(icao)
        else:
            failed_cities.append(icao)
    if success_cities and failed_cities:
        mark_source_partial(
            bot_state,
            "satellite",
            success_cities=success_cities,
            failed_cities=failed_cities,
            detail=f"loaded={len(success_cities)} failed={len(failed_cities)}",
        )
    elif success_cities:
        mark_source_success(
            bot_state,
            "satellite",
            cities=success_cities,
            detail=f"loaded={len(success_cities)}",
        )
    else:
        mark_source_failure(
            bot_state,
            "satellite",
            "satellite radiation missing for all stations",
            detail=f"failed={len(failed_cities)}",
        )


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


def _parse_clock_hour(value, default=None):
    if value in (None, ""):
        return default
    try:
        hour_str, minute_str = str(value).split(":", 1)
        return float(hour_str) + float(minute_str) / 60.0
    except Exception:
        return default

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
        cached_stale = cached and (now_ts - cached["ts"] <= STALE_CACHE_MAX_AGE_SEC)

    if _is_network_endpoint_degraded("aviationweather"):
        return cached["data"] if cached_stale else []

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
            report_time = obs.get("reportTime")
            if t is None or slat is None or slon is None:
                continue
            t       = float(t)
            dist_km = haversine_km(lat, lon, float(slat), float(slon))
            diff    = round(t - airport_t, 1) if airport_t is not None else None
            obs_age_min = None
            if report_time:
                try:
                    report_dt = datetime.fromisoformat(str(report_time).replace("Z", "+00:00"))
                    if report_dt.tzinfo is None:
                        report_dt = report_dt.replace(tzinfo=timezone.utc)
                    obs_age_min = max(0, int((datetime.now(timezone.utc) - report_dt.astimezone(timezone.utc)).total_seconds() / 60))
                except Exception:
                    obs_age_min = None
            results.append({
                "icao": sid, "name": name, "temp": t,
                "lat": float(slat), "lon": float(slon),
                "dist_km": dist_km, "diff": diff, "elev": elev,
                "obs_age_min": obs_age_min,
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
        return {
            "icao": icao,
            "city_odds_state": "cooldown_skipped",
            "source_bucket": "context_only" if state[icao].get("odds_context_quotes") else "inactive_market",
            "reason": "odds API cooldown is still active",
            "uses_cached_context": bool(state[icao].get("odds_context_quotes")),
        }

    cfg = STATIONS[icao]
    if not cfg.get("polymarket_city"):
        return {
            "icao": icao,
            "city_odds_state": "inactive_market",
            "source_bucket": "inactive_market",
            "reason": "city has no polymarket mapping",
            "uses_cached_context": False,
        }
    state[icao]["odds_last_checked_at"] = datetime.now(timezone.utc)

    slugs_and_urls = get_polymarket_slug(icao)  # (slug_today, slug_tmrw, url_today, url_tmrw)
    slug_today, slug_tmrw, url_today, url_tmrw = slugs_and_urls

    events = []
    had_network_error = False
    active_market_found = False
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
            if parsed_events:
                active_market_found = bool(parsed_events[0].get("markets"))
            if parsed_events and parsed_events[0].get("markets"):
                events = parsed_events
                active_url = "https://polymarket.com/event/" + slug
                break
        if events:
            break

    # Сохраняем актуальный URL для алертов
    state[icao]["polymarket_url"] = active_url

    previous_odds = dict(state[icao].get("live_odds") or {})
    existing_context_quotes = dict(state[icao].get("odds_context_quotes") or {})
    previous_updated_at = state[icao].get("odds_updated_at")
    if previous_odds:
        state[icao]["odds_context_quotes"] = previous_odds
        state[icao]["odds_context_updated_at"] = previous_updated_at

    if not events:
        # Если API лёг — даём ему «остыть», чтобы не плодить таймауты и лаги.
        if had_network_error:
            bot_state["odds_api_cooldown_until"] = now_ts + 120
        result = classify_odds_fetch_result(
            had_network_error=had_network_error,
            active_market_found=False,
            extracted_quote_count=0,
            had_cached_context=bool(previous_odds or existing_context_quotes),
        )
        state[icao]["live_odds"] = {}
        state[icao]["odds_updated_at"] = None
        state[icao]["odds_status"] = result["city_odds_state"]
        state[icao]["odds_context_status"] = "last_known_context" if result["uses_cached_context"] else "none"
        state[icao]["odds_last_error"] = result["reason"]
        print(f"  [odds {icao}] {result['reason']}")
        return {"icao": icao, **result}
    try:
        odds = _extract_polymarket_odds(events)

        if odds:
            state[icao]["live_odds"]       = odds
            state[icao]["odds_updated_at"] = datetime.now(timezone.utc)
            state[icao]["odds_status"] = "live_quotes"
            state[icao]["odds_context_status"] = "live"
            state[icao]["odds_last_error"] = None
            print(f"  💰 {icao} котировки: {odds}")
            return {
                "icao": icao,
                "city_odds_state": "live_quotes",
                "source_bucket": "updated",
                "reason": "live odds updated from Gamma API",
                "uses_cached_context": False,
            }
        else:
            result = classify_odds_fetch_result(
                had_network_error=False,
                active_market_found=active_market_found,
                extracted_quote_count=0,
                had_cached_context=bool(previous_odds or existing_context_quotes),
            )
            state[icao]["live_odds"] = {}
            state[icao]["odds_updated_at"] = None
            state[icao]["odds_status"] = result["city_odds_state"]
            state[icao]["odds_context_status"] = "last_known_context" if result["uses_cached_context"] else "none"
            state[icao]["odds_last_error"] = result["reason"]
            print(f"  [odds {icao}] {result['reason']}")
            return {"icao": icao, **result}

    except Exception as e:
        result = classify_odds_fetch_result(
            had_network_error=True,
            active_market_found=active_market_found,
            extracted_quote_count=0,
            had_cached_context=bool(previous_odds or existing_context_quotes),
        )
        state[icao]["live_odds"] = {}
        state[icao]["odds_updated_at"] = None
        state[icao]["odds_status"] = result["city_odds_state"]
        state[icao]["odds_context_status"] = "last_known_context" if result["uses_cached_context"] else "none"
        state[icao]["odds_last_error"] = str(e)
        print(f"  [odds {icao}] {e}")
        return {"icao": icao, **result}

def fetch_all_live_odds():
    mark_source_attempt(bot_state, "odds", detail="fetch_all_live_odds")
    success_cities = []
    failed_cities = []
    city_results = []
    for icao in STATIONS:
        result = fetch_live_odds(icao)
        if result:
            city_results.append(result)
        if state[icao].get("odds_status") == "live_quotes":
            success_cities.append(icao)
        elif state[icao].get("odds_status") in {"fetch_failed", "needs_verification"}:
            failed_cities.append(icao)
        time.sleep(0.5)
    summary = summarize_odds_run(city_results)
    set_source_mode(bot_state, "odds", mode=summary["mode"], detail=summary["detail"])
    if summary["status"] == "standby":
        mark_source_standby(
            bot_state,
            "odds",
            detail=summary["detail"],
        )
    elif summary["status"] == "partial":
        mark_source_partial(
            bot_state,
            "odds",
            success_cities=success_cities,
            failed_cities=failed_cities,
            detail=summary["detail"],
        )
    elif summary["status"] == "fresh":
        mark_source_success(
            bot_state,
            "odds",
            cities=success_cities,
            detail=summary["detail"],
        )
    else:
        mark_source_failure(
            bot_state,
            "odds",
            "no usable live odds or context state were available",
            detail=summary["detail"],
        )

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
    mark_source_attempt(bot_state, "pws", detail="fetch_all_pws")
    success_cities = []
    failed_cities = []
    for icao in STATIONS:
        if STATIONS[icao].get("pws_id"):
            fetch_pws(icao)
            if state[icao].get("pws_temp") is not None:
                success_cities.append(icao)
            else:
                failed_cities.append(icao)
    if success_cities and failed_cities:
        mark_source_partial(
            bot_state,
            "pws",
            success_cities=success_cities,
            failed_cities=failed_cities,
            detail=f"updated={len(success_cities)} failed={len(failed_cities)}",
        )
    elif success_cities:
        mark_source_success(
            bot_state,
            "pws",
            cities=success_cities,
            detail=f"updated={len(success_cities)}",
        )
    elif failed_cities:
        mark_source_failure(
            bot_state,
            "pws",
            "configured PWS stations did not update",
            detail=f"failed={len(failed_cities)}",
        )

def fetch_wu_current(icao):
    """Тянет текущую температуру с Weather Underground для станции резолюции, но не финализированный daily high."""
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
            "temp":     int(m["temp"]),        # live WU current temp; это не финализированный максимум дня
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
    status = state[icao].get("odds_status")
    updated = state[icao].get("odds_updated_at")
    context_updated = state[icao].get("odds_context_updated_at")
    if status == "inactive_market":
        return "сегодня активного рынка нет"
    if status == "cached_context_only" and context_updated:
        mins = int((datetime.now(timezone.utc) - context_updated).total_seconds() / 60)
        return f"живых котировок нет, есть last-known context {mins} мин назад"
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
        "peak_local": peak_local,
        "peak_local_astro": peak_local_astro if "peak_local_astro" in locals() else None,
        "thermal_lag_h": thermal_lag if "thermal_lag" in locals() else None,
        "peak_local_source": "dynamic_astro_lag" if "peak_local_astro" in locals() else "static_fallback",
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
    ref_temp — прогнозируемый MAX.
    Polymarket weather markets резолвятся по целому значению bucket, даже если live source
    внутри дня может выглядеть как предварительный прокси, а не финализированный дневной high.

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
    if st.get("wu_temp") is not None:
        temp = float(st["wu_temp"])
    ph   = weather_human(d["phenomena"], d["sky"], d["cavok"])
    wind = wind_human(d["wind_dir"], d["wind_kt"], d["wind_gust"])
    market_reference_state = _current_market_reference_state(icao, current_temp=temp, day_max=dm)
    out  = market_reference_state["reference_outcome"]
    pr_out = get_outcome(pred, icao) if pred is not None else "?"
    age  = metar_age_str(icao)

    thrs    = cfg["alert_thresholds"]
    ref_t   = market_reference_state["reference_temp"] if market_reference_state["reference_temp"] is not None else (dm if dm is not None else temp)
    nearest = min(thrs, key=lambda x: abs(ref_t - x))
    dist    = abs(ref_t - nearest)
    dist_str = rounding_risk_str(ref_t, thrs)

    lt = local_time_str(icao)
    return (
        f"{cfg['name']} 🕐{lt} | T=<b>{temp:.1f}°C</b>{age}"
        + (f" MAX={dm:.1f}°C" if dm is not None else "")
        + _market_reference_compact_note(market_reference_state, day_max=dm)
        + f" → <b>{out}</b> (прогноз: {pr_out})"
        + f"\n   {ph} | 💨 {wind} | {dist_str}"
    )

def build_full_summary():
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    lines   = [
        f"🌍 <b>POLYMETEO v4.0 | {now_str}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for icao in iter_ui_icaos():
        try:
            lines.append("")
            lines.append(station_one_liner(icao))
            cfg  = STATIONS[icao]
            st   = state[icao]
            d    = st["last_metar"]
            if not d:
                continue
            temp, _ = get_temp(d)
            if st.get("wu_temp") is not None:
                temp = float(st["wu_temp"])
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
                f"   🎯 Прогноз MAX: <b>{pred:.1f}°C → {get_outcome(pred, icao)}</b>" if pred is not None else "",
                f"   📡 {cfg['source']}",
            ]
            if cfg.get("resolution_note"):
                lines.append(f"   {cfg['resolution_note']}")
            lines.append("──────────────────────────────")
        except Exception as e:
            log_event("Summary", f"build_full_summary skipped {icao}: {type(e).__name__}: {e}")
            lines.append("   ⚠️ summary temporarily unavailable")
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


def build_station_analysis(icao, detailed=False):
    snapshot = get_station_snapshot(STATIONS, state, icao)
    cfg = snapshot["config"]
    st = snapshot["state"]
    d = snapshot["last_metar"]
    dm = snapshot["day_max"]
    if not d:
        return f"⏳ {cfg['name']}: данные ещё загружаются"

    temp, precise = get_temp(d)
    if st.get("wu_temp") is not None:
        temp = float(st["wu_temp"])
    taf    = parse_taf(st["last_taf_raw"], icao) if st["last_taf_raw"] else {}
    if taf:
        st["last_taf_info"] = taf

    # Точный spread: если используем WU как primary temp, считаем spread от него,
    # но точку росы продолжаем брать из аэропортового METAR.
    if d.get("dewpoint_c_precise") is not None:
        spread = round(float(temp) - d["dewpoint_c_precise"], 1)
        td_str = f"{d['dewpoint_c_precise']:.1f}°C"
    elif d.get("dewpoint_c") is not None:
        spread = round(float(temp) - d["dewpoint_c"], 1)
        td_str = f"{d['dewpoint_c']}°C"
    else:
        spread = None
        td_str = "—"

    pred, factors = predict_max(icao, temp, d["wind_dir"], d["wind_kt"], spread, d["phenomena"], taf.get("tx"), d.get("visibility_m"))
    raw_pred = pred

    # ── PASS 9: Вычисляем confidence и ensemble metrics ──
    model_range = state[icao].get("model_max_range")
    model_spread = (model_range[1] - model_range[0]) if model_range else None
    metar_age = state[icao].get("metar_age_min")
    has_metar = state[icao].get("last_metar") is not None
    confidence = compute_confidence_compat(
        model_spread,
        factors,
        metar_age,
        has_metar,
        source_qc=st.get("last_source_qc_info") or {},
        source_reliability=st.get("last_source_reliability_info") or {},
        city_code=icao,
        regime=(st.get("last_temperature_contract") or {}).get("temperature_phase"),
    )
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

    # Если есть WU station feed, используем её как live temp станции резолюции для текущего состояния карточки.
    wu_t    = st.get("wu_temp")
    wu_time = st.get("wu_time_utc")
    if wu_t is not None:
        temp    = float(wu_t)
        src_mark = "🌐 Weather Underground live"

    # Дистанция до ближайшего порога .5 по canonical truth path, а не по сырому proxy MAX.
    market_reference_state = _current_market_reference_state(icao, current_temp=temp, day_max=dm)
    thrs    = cfg["alert_thresholds"]
    ref_t   = market_reference_state["reference_temp"] if market_reference_state["reference_temp"] is not None else (dm if dm is not None else temp)
    nearest = min(thrs, key=lambda x: abs(ref_t - x))
    dist    = abs(ref_t - nearest)
    b, a    = int(nearest - 0.5), int(nearest + 0.5)
    dist_str = rounding_risk_str(ref_t, thrs)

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
    sunrise_hour = _parse_clock_hour(fd.get("sunrise"))
    sunset_hour = _parse_clock_hour(fd.get("sunset"))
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
    peak_locked_flag = bool(factors.get("peak_locked"))
    display_hours_to_peak = None
    if hours_to_peak is not None and float(hours_to_peak) < 999 and not past_peak_flag and not peak_locked_flag:
        display_hours_to_peak = max(0.0, float(hours_to_peak))
    peak_time_label = None
    if display_hours_to_peak is not None:
        try:
            peak_time_label = (local_now + timedelta(hours=float(display_hours_to_peak))).strftime("%H:%M")
        except Exception:
            peak_time_label = None
    model_maxes = st.get("model_maxes", {})
    outlier_info = detect_outlier_models(model_maxes, icao)

    # ════════════════════════════════════════
    # PRESENTATION BLOCKS
    # ════════════════════════════════════════
    metar_t_raw = d.get("temp_c_precise") or d.get("temp_c")
    wu_t    = st.get("wu_temp")
    wu_time = st.get("wu_time_utc")
    temperature_sources_line = format_temperature_sources_line(metar_t_raw, wu_t)
    if wu_t is not None:
        temp = float(wu_t)
    humidity = fh.get("humidity")

    pws_t = st.get("pws_temp")
    fog_type, fog_penalty, fog_desc, fog_morning = detect_fog(d, icao)
    cape_risk, cape_penalty, cape_desc = analyze_cape(fh.get("cape"), fh.get("lifted_index"))
    cloud_type, cloud_pen, cloud_desc = analyze_cloud_type(
        fh.get("cloud_low"), fh.get("cloud_mid"), fh.get("cloud_high"), fh.get("cloud_cover"))
    now_local_h = (datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])).hour
    sb_risk, sb_penalty, sb_desc = analyze_sea_breeze(
        icao, temp, d.get("wind_dir"), d.get("wind_kt"), now_local_h, fh)

    forecast_choice = select_forecast_method(
        display_hours_to_peak if display_hours_to_peak is not None else 999,
        outlier_info.get("reliable_forecast"),
        pred,
        temp,
        icao,
        past_peak=past_peak_flag,
        day_max=dm,
        peak_locked=peak_locked_flag,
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
        hours_to_peak=display_hours_to_peak if display_hours_to_peak is not None else 0.0,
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
        raw_forecast=raw_pred,
        model_ref=outlier_info.get("reliable_forecast"),
    )
    fcst_val = (forecast_decision or {}).get("final_max", fcst_val)
    conf = (forecast_decision or {}).get("confidence", conf)

    outcome  = get_outcome(fcst_val, icao) if fcst_val is not None else "?"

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

    # Модели — компактно одной строкой
    model_parts = {}
    for key, name in [("gfs_seamless","GFS"), ("ecmwf_ifs025","ECMWF"),
                      ("icon_seamless","ICON"), ("jma_msm","JMA"), ("cma_grapes_global","CMA")]:
        val = model_maxes.get(key)
        if val is None:
            continue
        flag = "🚩" if key in outlier_info.get("outliers", {}) else ""
        model_parts[f"{name}{flag}"] = val
    peak_hour_utc = (cfg.get("peak_local", 14) - cfg.get("utc_offset", 0)) % 24
    taf_timeline_lines = build_taf_timeline(
        st.get("last_taf_raw"),
        target_day=datetime.now(timezone.utc).day,
        peak_hour_utc=peak_hour_utc,
        label="сегодня",
        max_lines=2 if detailed else 1,
    )
    live_odds = get_odds(icao) or {}
    market_alignment_line = build_market_alignment_line(
        icao,
        fcst_val,
        predicted_outcome=outcome,
        odds=live_odds,
    )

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
        hours_to_peak=display_hours_to_peak if display_hours_to_peak is not None else 0.0,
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
    time_of_day_info = compute_time_of_day_phase(
        local_hour=local_now.hour + local_now.minute / 60.0,
        sunrise_hour=sunrise_hour,
        sunset_hour=sunset_hour,
        peak_local_hour=cfg.get("peak_local", 14),
    )
    day_state_info = compute_day_state(
        current_temp=temp,
        predicted_max=fcst_val,
        day_max=day_max_observed,
        hours_to_peak=display_hours_to_peak if display_hours_to_peak is not None else 0.0,
        past_peak=past_peak_flag,
        local_hour=local_now.hour + local_now.minute / 60.0,
        sunrise_hour=sunrise_hour,
        sunset_hour=sunset_hour,
        factors=factors,
        trajectory_info=trajectory_info,
        consensus_info=context_consensus_info,
        nowcast_info=context_nowcast_info,
        time_of_day_phase=time_of_day_info.get("phase"),
    )
    st["last_day_state_info"] = day_state_info
    st["last_time_of_day_info"] = time_of_day_info
    ltac_history_hint = None
    if icao == "LTAC":
        try:
            ltac_history_hint = next(
                (
                    str(line).strip()
                    for line in (
                        explain_forecast_day((st.get("stats_log") or [])[-1])
                        if st.get("stats_log")
                        else []
                    )
                    if line
                ),
                None,
            )
        except Exception:
            ltac_history_hint = None
    station_resolution_guard = build_resolution_guard(
        cfg,
        decision_source=(forecast_decision or {}).get("source"),
        closeout_mode=bool(day_state_info.get("closeout_mode") or past_peak_flag or peak_locked_flag),
        locked=bool((forecast_decision or {}).get("locked") or past_peak_flag or peak_locked_flag),
        history_confirm=st.get("last_wu_history_confirm"),
    )
    temperature_contract = _build_temperature_display_contract(
        resolution_guard=station_resolution_guard,
        current_temp=temp,
        day_max=day_max_observed,
        forecast_max=fcst_val,
        forecast_truth_max=raw_pred,
        hours_to_peak=display_hours_to_peak if display_hours_to_peak is not None else hours_to_peak,
        past_peak=past_peak_flag,
        peak_locked=peak_locked_flag,
        day_state_info=day_state_info,
        metar_age_min=st.get("metar_age_min"),
        taf_tx=taf.get("tx"),
        model_spread=model_spread,
        nowcast_info=context_nowcast_info,
        factors=factors,
        spread=spread,
        history_hint=ltac_history_hint,
    )
    st["last_temperature_contract"] = dict(temperature_contract)
    source_qc_info, source_reliability_info = _update_source_quality_state(
        icao,
        nearby=nearby,
        consensus_info=context_consensus_info,
        nowcast_info=context_nowcast_info,
        day_state_info=day_state_info,
        temperature_contract=temperature_contract,
        append_history=False,
    )
    conf = compute_confidence_compat(
        model_spread,
        factors,
        metar_age,
        has_metar,
        source_qc=source_qc_info,
        source_reliability=source_reliability_info,
        city_code=icao,
        regime=temperature_contract.get("temperature_phase"),
    )
    state[icao]["confidence"] = conf
    display_hours_to_peak = temperature_contract.get("hours_to_peak")
    if display_hours_to_peak is not None:
        try:
            peak_time_label = (local_now + timedelta(hours=float(display_hours_to_peak))).strftime("%H:%M")
        except Exception:
            peak_time_label = None
    else:
        peak_time_label = None
    forecast_decision = set_forecast_decision(
        icao,
        temperature_contract["display_tmax"],
        confidence=conf,
        source="CLOSEOUT_DAYMAX" if temperature_contract["closeout_mode"] and day_max_observed is not None else method,
        locked=bool(temperature_contract["closeout_mode"] or method == "ACTUAL_MAX"),
        factors=factors,
        safety_audit=safety_audit,
        raw_forecast=raw_pred,
        model_ref=outlier_info.get("reliable_forecast"),
        forecast_max=temperature_contract["forecast_max"],
        display_tmax=temperature_contract["display_tmax"],
    )
    fcst_val = (forecast_decision or {}).get("final_max", fcst_val)
    conf = (forecast_decision or {}).get("confidence", conf)
    early_warning_info = compute_early_warning(
        hours_to_peak=hours_to_peak if not past_peak_flag else 0.0,
        past_peak=past_peak_flag,
        factors=factors,
        nowcast_info=context_nowcast_info,
        consensus_info=context_consensus_info,
        airport_live_info=airport_live_info,
        upstream_info=upstream_info,
    )

    trade_forecast = fcst_val if fcst_val is not None else pred
    maybe_refresh_odds_in_background(icao)
    refresh_trade_snapshot(icao, source="station_card", nearby=nearby, forecast_override=trade_forecast)
    temp_trend_1h = compute_recent_temp_trend(st.get("temp_history", []), window_points=12)
    temp_trend_3h = compute_recent_temp_trend(st.get("temp_history", []), window_points=36)
    pressure_change_3h = None
    if len(pressure_hist) >= 2:
        try:
            pressure_change_3h = float(pressure_hist[-1][1]) - float(pressure_hist[0][1])
        except Exception:
            pressure_change_3h = None
    anomaly_info = compute_temperature_anomaly(
        temperature_contract["display_tmax"],
        st.get("hist_stats"),
    )
    next_level_target = None
    observed_for_level = day_max_observed if day_max_observed is not None else temp
    if observed_for_level is not None:
        try:
            next_level_target = float(math.floor(float(observed_for_level)) + 1)
        except Exception:
            next_level_target = None
    market_reference = build_market_reference_point(
        st,
        resolution_mode=station_resolution_guard.get("resolution_mode"),
    )
    truth_contract = build_temperature_truth_contract(
        cfg,
        st,
        resolution_guard=station_resolution_guard,
        market_reference=market_reference,
        current_temp=temp,
    )
    weather_snapshot = {
        "city_name": cfg["name"],
        "icao": icao,
        "user_time": user_time,
        "local_time": lt,
        "utc_offset": offset,
        "close_str": close_str,
        "minutes_to_close": remaining_secs // 60,
        "hours_to_close": remaining_secs / 3600.0,
        "observation_time_utc": st.get("metar_time_utc") or d.get("time_utc"),
        "observation_age_min": st.get("metar_age_min"),
        "sunrise": fd.get("sunrise"),
        "sunset": fd.get("sunset"),
        "solar_peak": fd.get("solar_peak"),
        "temperature_c": temp,
        "temperature_trend_1h_c_per_h": temp_trend_1h,
        "temperature_trend_3h_c_per_h": temp_trend_3h,
        "day_max_c": day_max_observed,
        "forecast_max_c": temperature_contract["display_tmax"],
        "model_max_avg": st.get("model_max_avg"),
        "model_max_range": list(st.get("model_max_range") or []) if st.get("model_max_range") else None,
        "model_maxes": {
            key: round(value, 1)
            for key, value in (st.get("model_maxes") or {}).items()
            if value is not None
        },
        "pressure_hpa": d.get("qnh_hpa"),
        "pressure_change_hpa_3h": pressure_change_3h,
        "wind_dir_deg": d.get("wind_dir"),
        "wind_dir_text": wind_str.split(",")[0] if wind_str else None,
        "wind_kt": d.get("wind_kt"),
        "wind_gust_kt": d.get("wind_gust"),
        "humidity_pct": humidity,
        "dew_point_c": d.get("dewpoint_c_precise") if d.get("dewpoint_c_precise") is not None else d.get("dewpoint_c"),
        "dewpoint_gap_c": spread,
        "sky_codes": list(d.get("sky") or []),
        "cloud_cover_pct": fh.get("cloud_cover"),
        "cloud_low_pct": fh.get("cloud_low"),
        "cloud_mid_pct": fh.get("cloud_mid"),
        "cloud_high_pct": fh.get("cloud_high"),
        "cloud_base_ft": None,
        "visibility_m": d.get("visibility_m"),
        "precip_now_mm_h": fh.get("precip"),
        "precip_prob_pct": fd.get("precip_prob"),
        "precip_sum_mm": fd.get("precip_sum"),
        "phenomena": list(d.get("phenomena") or []),
        "sun_status": satellite_info.get("status"),
        "sun_efficiency": satellite_info.get("efficiency"),
        "sun_shortwave_wm2": satellite_info.get("shortwave"),
        "uv_index": uv_now,
        "temperature_phase": temperature_contract["temperature_phase"],
        "time_of_day_phase": time_of_day_info.get("phase"),
        "confidence": conf,
        "confidence_reason": temperature_contract.get("confidence_reason"),
        "primary_driver": temperature_contract.get("primary_driver"),
        "secondary_driver": temperature_contract.get("secondary_driver"),
        "main_limiter": temperature_contract.get("main_limiter"),
        "forecast_conflict_reason": temperature_contract.get("forecast_conflict_reason"),
        "hours_to_peak": display_hours_to_peak,
        "peak_time_label": peak_time_label,
        "past_peak": past_peak_flag,
        "peak_locked": peak_locked_flag,
        "closeout_mode": temperature_contract["closeout_mode"],
        "base_upside_c": base_upside,
        "next_level_target_c": next_level_target,
        "airport_quality_score": airport_live_info.get("quality_score"),
        "airport_truth_line": airport_truth_info.get("line"),
        "airport_consensus_status": context_consensus_info.get("status"),
        "airport_consensus_summary": context_consensus_info.get("summary"),
        "source_conflict_flags": list(source_qc_info.get("source_conflict_flags") or []),
        "metar_age_min": st.get("metar_age_min"),
        "sea_breeze_risk": sb_risk,
        "sea_breeze_desc": sb_desc,
        "trajectory_status": trajectory_info.get("status"),
        "trajectory_line": trajectory_info.get("line"),
        "nowcast_status": context_nowcast_info.get("status"),
        "nowcast_signal": context_nowcast_info.get("signal"),
        "anomaly_c": anomaly_info.get("anomaly") if anomaly_info else None,
        "anomaly_rarity": anomaly_info.get("rarity") if anomaly_info else None,
        "market_reference_max_c": market_reference.get("market_reference_max_c"),
        "market_reference_bucket": market_reference.get("market_reference_bucket"),
        "market_reference_source": market_reference.get("market_reference_source"),
        "market_reference_status": market_reference.get("market_reference_status"),
        "market_reference_finalized": market_reference.get("market_reference_finalized"),
        "temperature_truth_max_c": truth_contract.get("canonical_max_c"),
        "temperature_truth_bucket": truth_contract.get("canonical_bucket"),
        "temperature_truth_source": truth_contract.get("canonical_source"),
        "temperature_truth_status": truth_contract.get("canonical_status"),
        "temperature_truth_contract_status": truth_contract.get("truth_status"),
        "temperature_decision_ladder": truth_contract.get("decision_ladder"),
        "temperature_alert_status": truth_contract.get("alert_status"),
        "temperature_hard_max_alert_allowed": truth_contract.get("hard_max_alert_allowed"),
        "temperature_source_divergence_c": truth_contract.get("source_divergence_c"),
        "temperature_source_divergence_status": truth_contract.get("source_divergence_status"),
        "temperature_truth_watchlist": truth_contract.get("watchlist"),
        "temperature_truth_reason": truth_contract.get("reason"),
    }
    status_label = format_human_status_label(
        runtime_status=st.get("runtime_status"),
        runtime_publish_status=st.get("runtime_publish_status"),
        is_ltac=icao == "LTAC",
    )
    return render_station_snapshot_card(
        weather_snapshot,
        status_label=status_label,
        mode="full" if detailed else "standard",
    )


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


def _degree_in_range(degree, bounds):
    if degree is None or not bounds:
        return False
    start, end = bounds
    if start <= end:
        return start <= degree <= end
    return degree >= start or degree <= end


def _wind_cardinal_label(degree):
    directions = [
        "северный",
        "северо-восточный",
        "восточный",
        "юго-восточный",
        "южный",
        "юго-западный",
        "западный",
        "северо-западный",
    ]
    idx = int(((float(degree) % 360) + 22.5) // 45) % 8
    return directions[idx]


def _lookup_logged_day_max(stats_log, target_date):
    if not target_date:
        return None
    target_str = target_date.strftime("%Y-%m-%d")
    for rec in reversed(stats_log or []):
        if str(rec.get("date") or "").strip() != target_str:
            continue
        value = rec.get("real_max")
        if value is None:
            continue
        try:
            return float(value)
        except Exception:
            return None
    return None


def _resolve_tomorrow_reference_max(st, target_dt):
    previous_day_max = _lookup_logged_day_max(st.get("stats_log"), target_dt - timedelta(days=1))
    if previous_day_max is not None:
        return previous_day_max, "Макс прошлого дня"

    current_day_max = st.get("day_max")
    if current_day_max is not None:
        try:
            return float(current_day_max), "Сегодня на сейчас"
        except Exception:
            return None, None
    return None, None


def _build_tomorrow_variable_lines(cfg, fh, fd, tmax_ensemble):
    lines = []

    cloud = fh.get("cloud_cover")
    if cloud is None:
        lines.append("Облака: данных недостаточно.")
    else:
        if cloud <= 15:
            cloud_effect = "ясно, облаков почти нет"
            cloud_reason = "солнце должно пройти почти без потерь"
        elif cloud <= 40:
            cloud_effect = "небольшая облачность"
            cloud_reason = "сильно пик не режет"
        elif cloud <= 70:
            cloud_effect = "переменная облачность"
            cloud_reason = "часть дневного пика может сгладиться"
        else:
            cloud_effect = "плотная облачность"
            cloud_reason = "прогрев будет заметно сдержан"
        lines.append(f"Облака: {cloud_effect} ({cloud:.0f}%) — {cloud_reason}.")

    wind_spd = fh.get("wind_spd")
    wind_dir = fh.get("wind_dir")
    wind_part = "ветер: данных недостаточно"
    if wind_spd is not None and wind_dir is not None:
        wind_deg = int(float(wind_dir)) % 360
        wind_label = _wind_cardinal_label(wind_deg)
        if _degree_in_range(wind_deg, cfg.get("wind_south_range", (135, 225))):
            wind_effect = "скорее помогает прогреву"
        elif _degree_in_range(wind_deg, cfg.get("wind_west_range", (255, 315))):
            wind_effect = "может срезать верхушку дня"
        elif _degree_in_range(wind_deg, cfg.get("wind_cold_range", (315, 90))):
            wind_effect = "охлаждает фон"
        else:
            wind_effect = "без жёсткого сигнала"
        wind_part = f"ветер {wind_label} {round(float(wind_spd))} км/ч — {wind_effect}"

    humidity = fh.get("humidity")
    dew = fh.get("dew_point")
    moisture_part = "влага: данных недостаточно"
    if dew is not None and tmax_ensemble is not None:
        deficit = float(tmax_ensemble) - float(dew)
        humidity_label = f"{float(humidity):.0f}%" if humidity is not None else "н/д"
        if deficit >= 15:
            moisture_effect = "воздух сухой, добор идёт легче"
        elif deficit >= 8:
            moisture_effect = "влажность умеренная, сильного тормоза нет"
        else:
            moisture_effect = "воздух сырой, прогрев будет вязким"
        moisture_part = (
            f"влажность {humidity_label}, точка росы {float(dew):.1f}°C, дефицит {deficit:.1f}°C — {moisture_effect}"
        )
    elif humidity is not None:
        moisture_part = f"влажность {float(humidity):.0f}% — без полной картины по точке росы"

    lines.append(f"Ветер и влага: {wind_part}; {moisture_part}.")

    precip_prob = fd.get("precip_prob")
    precip_sum = fd.get("precip_sum")
    if precip_prob is None:
        precip_part = "по осадкам данных мало"
    elif float(precip_prob) >= 60:
        precip_part = f"осадки вероятны: {float(precip_prob):.0f}% и около {float(precip_sum or 0):.1f} мм"
    elif float(precip_prob) >= 30:
        precip_part = f"осадки возможны: {float(precip_prob):.0f}%"
    else:
        precip_part = f"осадочного тормоза почти не видно ({float(precip_prob):.0f}%)"

    solar_peak = str(fd.get("solar_peak") or "").strip()
    if solar_peak:
        sun_part = f"пик солнца около {solar_peak}"
    else:
        sun_part = "точное солнечное окно не подтверждено"
    lines.append(f"Осадки и солнце: {precip_part}; {sun_part}.")

    return lines


def _build_tomorrow_reasoning_lines(cfg, reference_max, tmax_ensemble, fh, fd, model_spread):
    lines = []

    if reference_max is not None and tmax_ensemble is not None:
        diff = float(tmax_ensemble) - float(reference_max)
        if diff >= 1.5:
            lines.append(f"База завтра выше опорного максимума на {diff:.1f}°C, так что день действительно смотрит теплее.")
        elif diff <= -1.5:
            lines.append(f"База завтра ниже опорного максимума на {abs(diff):.1f}°C, поэтому повторить прошлый пик будет сложно.")
        else:
            lines.append("База завтра стоит рядом с опорным максимумом, так что сценарий больше про удержание, чем про резкий сдвиг.")

    positives = []
    blockers = []

    cloud = fh.get("cloud_cover")
    if cloud is not None:
        if cloud <= 40:
            positives.append("облака почти не режут солнце")
        elif cloud >= 75:
            blockers.append("плотная облачность держит потолок ниже")
        else:
            blockers.append("облачность может приглушить верхушку дня")

    dew = fh.get("dew_point")
    if dew is not None and tmax_ensemble is not None:
        deficit = float(tmax_ensemble) - float(dew)
        if deficit >= 8:
            positives.append("воздух не выглядит слишком сырым")
        elif deficit <= 5:
            blockers.append("влажность делает прогрев более вязким")

    precip_prob = fd.get("precip_prob")
    if precip_prob is not None:
        if float(precip_prob) < 30:
            positives.append("осадочного тормоза почти нет")
        elif float(precip_prob) >= 60:
            blockers.append("осадки могут срезать максимум")

    wind_spd = fh.get("wind_spd")
    wind_dir = fh.get("wind_dir")
    if wind_spd is not None and wind_dir is not None:
        wind_deg = int(float(wind_dir)) % 360
        if _degree_in_range(wind_deg, cfg.get("wind_south_range", (135, 225))):
            positives.append("ветер не спорит с прогревом")
        elif _degree_in_range(wind_deg, cfg.get("wind_west_range", (255, 315))) or _degree_in_range(
            wind_deg,
            cfg.get("wind_cold_range", (315, 90)),
        ):
            blockers.append("ветер может держать верх чуть ниже")

    if positives and not blockers:
        lines.append("По переменным фон поддерживает прогрев: " + ", ".join(positives[:3]) + ".")
    elif blockers and not positives:
        lines.append("По переменным фон сдержанный: " + ", ".join(blockers[:2]) + ".")
    elif positives or blockers:
        lines.append(
            "Фон смешанный: "
            + ", ".join(positives[:2])
            + ("; но " if positives and blockers else "")
            + ", ".join(blockers[:2])
            + "."
        )

    if model_spread is not None:
        if model_spread <= 1.0:
            lines.append("Модели близки, поэтому верхний потолок выглядит устойчиво.")
        elif model_spread <= 2.0:
            lines.append("Модели в целом рядом, но верхнюю кромку лучше читать без лишней жёсткости.")
        else:
            lines.append("Разброс моделей заметный, поэтому максимум лучше читать как диапазон, а не как жёсткую точку.")

    return lines[:3]


def _build_tomorrow_summary_phrase(reference_max, tmax_ensemble, fh, fd):
    if tmax_ensemble is None:
        return None

    blockers = 0
    cloud = fh.get("cloud_cover")
    if cloud is not None and float(cloud) >= 70:
        blockers += 1
    precip_prob = fd.get("precip_prob")
    if precip_prob is not None and float(precip_prob) >= 50:
        blockers += 1
    dew = fh.get("dew_point")
    if dew is not None:
        deficit = float(tmax_ensemble) - float(dew)
        if deficit <= 5:
            blockers += 1

    if reference_max is not None:
        diff = float(tmax_ensemble) - float(reference_max)
        if diff >= 1.5 and blockers == 0:
            return "Вероятнее день выйдет теплее опорного максимума."
        if diff <= -1.5:
            return "Сценарий выглядит сдержанным и ниже опорного максимума."
        if abs(diff) < 1.0 and blockers <= 1:
            return "Сценарий ближе к удержанию рядом с текущим уровнем."

    if blockers >= 2:
        return "Верхний максимум выглядит хрупко и легко режется погодными тормозами."
    if blockers == 0:
        return "Фон в целом поддерживает обычный дневной прогрев."
    return "Сценарий рабочий, но верхнюю кромку лучше читать осторожно."


def build_tomorrow_analysis(icao):
    """Короткая карточка завтра в стиле Polymeteo: сценарий, проверка и вывод."""
    snapshot = get_station_snapshot(STATIONS, state, icao)
    cfg = snapshot["config"]
    st = snapshot["state"]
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
    model_spread = None
    if len(model_values) >= 2:
        model_spread = max(model_values) - min(model_values)

    tmr_odds = fetch_tomorrow_odds(icao, day_shift=max(target_day_index, 0))

    today_max = st.get("day_max")
    reference_max, reference_label = _resolve_tomorrow_reference_max(st, target_dt)
    comparison_max = reference_max if reference_max is not None else today_max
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
    factors_list, risks_list = build_tomorrow_key_factors(cfg, fh, fd, tmax_ensemble)

    focus_lines = build_tomorrow_focus_lines(
        tmax_ensemble=tmax_ensemble,
        today_max=comparison_max,
        model_values=list(models.values()),
        factors_list=factors_list,
        risks_list=risks_list,
    )
    expert_lines = build_tomorrow_expert_lines(
        cfg=cfg,
        icao=icao,
        fh=fh,
        fd=fd,
        models=models,
        tmax_ensemble=tmax_ensemble,
        today_max=comparison_max,
        tmr_odds=tmr_odds,
        get_outcome=get_outcome,
        analyze_cape=analyze_cape,
        analyze_cloud_type=analyze_cloud_type,
        analyze_soil_moisture=analyze_soil_moisture,
        analyze_sea_breeze=analyze_sea_breeze,
    )
    visible_tomorrow_exp = _pick_compact_expert_lines(expert_lines, max_lines=1)

    model_line = format_models_line(models, spread=model_spread)

    factor_hint = None
    if factors_list:
        factor_hint = f"✅ Главный плюс: {factors_list[0]}."
    risk_hint = None
    if risks_list:
        risk_hint = f"⚠️ Главный риск: {risks_list[0]}."
    elif satellite_info.get("line"):
        risk_hint = f"🛰 Спутник/облачность: {satellite_info['line']}"

    market_alignment_line = None
    if tmax_ensemble is not None and tmr_odds:
        market_alignment_line = build_market_alignment_line(
            icao,
            tmax_ensemble,
            predicted_outcome=outcome,
            odds=tmr_odds,
    )

    # — TAF TX (если покрывает завтра) —
    taf_tmr_plan_lines = []
    taf_tx = None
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

    conflict_flags = []
    if model_spread is not None and model_spread >= 2.5:
        conflict_flags.append("model_spread_high")
    if taf_tx is not None and tmax_ensemble is not None and abs(float(tmax_ensemble) - float(taf_tx)) >= 1.5:
        conflict_flags.append("taf_conflict")
    if str(nowcast_tmr.get("status") or "") in {"medium", "high"}:
        conflict_flags.append("nowcast_conflict")
    source_qc_info, source_reliability_info = _ensure_source_quality_state(
        icao,
        nearby=nearby,
        nowcast_info=nowcast_tmr,
    )

    confidence_reason = None
    if "model_spread_high" in conflict_flags and model_spread is not None:
        confidence_reason = f"Надёжность ниже: модели спорят на {model_spread:.1f}°C."
    elif "taf_conflict" in conflict_flags and taf_tx is not None and tmax_ensemble is not None:
        confidence_reason = f"Надёжность ниже: TAF даёт {taf_tx:.1f}°C, а ансамбль держит {tmax_ensemble:.1f}°C."
    elif "nowcast_conflict" in conflict_flags:
        confidence_reason = f"Надёжность ниже: nowcast уже видит погодный риск на целевой день."
    elif source_qc_info.get("stale_flags"):
        confidence_reason = f"Надёжность ниже: {source_qc_info.get('quality_summary')}."
    elif source_reliability_info.get("reliability_bucket") == "low":
        confidence_reason = "Надёжность ниже: этот город пока даёт хрупкий source-profile на истории."

    tomorrow_risk = None
    if model_values:
        risk_upper = max(model_values)
        if taf_tx is not None:
            risk_upper = max(risk_upper, float(taf_tx))
        if tmax_ensemble is not None and risk_upper > float(tmax_ensemble) + 0.4:
            tomorrow_risk = risk_upper

    verdict_parts = []
    if tmax_ensemble is not None:
        verdict_parts.append(f"База завтра: <b>{tmax_ensemble:.1f}°C</b>")
    if tomorrow_risk is not None:
        verdict_parts.append(f"верхний риск <b>{tomorrow_risk:.1f}°C</b>")
    verdict_line = ", ".join(verdict_parts) + "."
    summary_phrase = _build_tomorrow_summary_phrase(reference_max, tmax_ensemble, fh, fd)
    if summary_phrase:
        verdict_line += f" {summary_phrase}"
    if risks_list:
        verdict_line += f" Главный риск — {risks_list[0].rstrip('.')}."
    elif factors_list:
        verdict_line += f" Сценарий держится, пока работает {factors_list[0].rstrip('.').lower()}."
    if confidence_reason:
        verdict_line += f" {confidence_reason}"

    peak_time_label = fd.get("solar_peak") or (f"{peak_hour:02d}:00" if peak_hour is not None else None)
    timing_lines = []
    if peak_time_label:
        timing_lines.append(f"Пик температуры ориентиром около {peak_time_label} местного.")
    taf_window = next(
        (
            str(line).strip()
            for line in taf_tmr_plan_lines
            if line and "явных опасных изменений" not in str(line).lower()
        ),
        None,
    )
    if taf_window:
        timing_lines.append(taf_window)
    elif fh.get("cape") or fd.get("precip_prob"):
        precip_prob = fd.get("precip_prob")
        if fh.get("cape") and float(fh.get("cape") or 0) >= 400:
            timing_lines.append("Есть окно конвекции: грозовой риск не базовый, но его нельзя игнорировать.")
        elif precip_prob is not None and float(precip_prob) >= 40:
            timing_lines.append(f"Окно осадков есть: вероятность дождя около {int(float(precip_prob))}%.")
        else:
            timing_lines.append("Ближайший день пока выглядит без жёсткого окна дождя.")

    tmax_lines = []
    if tmax_ensemble is not None:
        base_line = f"База: <b>{tmax_ensemble:.1f}°C</b>"
        if tomorrow_risk is not None:
            base_line += f" | риск-сценарий: <b>{tomorrow_risk:.1f}°C</b>"
        if peak_time_label:
            base_line += f" | пик около <b>{peak_time_label}</b>"
        tmax_lines.append(base_line + ".")
    if reference_max is not None and tmax_ensemble is not None:
        diff = float(tmax_ensemble) - float(reference_max)
        tmax_lines.append(f"{reference_label}: <b>{reference_max:.1f}°C</b> → база завтра <b>{tmax_ensemble:.1f}°C</b> ({diff:+.1f}°C).")
    if model_line:
        tmax_lines.append(model_line + ".")
    if taf_tx is not None:
        taf_delta = "" if tmax_ensemble is None else f", расхождение {float(tmax_ensemble) - float(taf_tx):+.1f}°C"
        tmax_lines.append(f"TAF: TX {float(taf_tx):.1f}°C{taf_delta}.")
    elif market_alignment_line:
        tmax_lines.append(f"{market_alignment_line}.")

    variable_lines = _build_tomorrow_variable_lines(cfg, fh, fd, tmax_ensemble)
    why_lines = _build_tomorrow_reasoning_lines(
        cfg=cfg,
        reference_max=reference_max,
        tmax_ensemble=tmax_ensemble,
        fh=fh,
        fd=fd,
        model_spread=model_spread,
    )
    if not why_lines and factor_hint:
        why_lines.append(factor_hint.replace("✅ Главный плюс: ", "").rstrip(".") + ".")
    elif not why_lines and focus_lines:
        why_lines.append(focus_lines[0].replace("🌡 ", "").replace("📡 ", "").replace("✅ ", "").replace("⚠️ ", "").rstrip(".") + ".")

    risk_lines = []
    if risk_hint:
        risk_lines.append(risk_hint.replace("⚠️ ", ""))
    if confidence_reason:
        risk_lines.append(confidence_reason)
    elif model_spread is not None:
        risk_lines.append(
            f"Надёжность {'выше' if model_spread <= 1.2 else 'средняя' if model_spread <= 2.5 else 'ниже'}: разброс моделей {model_spread:.1f}°C."
        )
    if market_alignment_line:
        risk_lines.append(market_alignment_line + ".")

    conclusion_line = None
    if visible_tomorrow_exp:
        conclusion_line = visible_tomorrow_exp[0]
    elif tmax_ensemble is not None:
        conclusion_line = f"Завтра базовый максимум около {tmax_ensemble:.1f}°C; сценарий пересмотрим только если TAF/nowcast резко ухудшатся."

    relation_line = None
    if day_ctx.get("relation_note"):
        relation_line = "🕐 По твоему времени это завтра, а по местному времени города — уже сегодня."
    subheadline = relation_line
    if sunlight_line:
        subheadline = f"{subheadline}\n☀️ {sunlight_line}" if subheadline else f"☀️ {sunlight_line}"

    tomorrow_narrative = build_tomorrow_narrative(
        icao=icao,
        cfg=cfg,
        fh=fh,
        fd=fd,
        reference_max=reference_max,
        reference_label=reference_label,
        tmax_ensemble=tmax_ensemble,
        tmin=tmin,
        model_values=model_values,
        model_spread=model_spread,
        model_line=model_line,
        tmr_odds=tmr_odds,
        outcome=outcome,
        tomorrow_risk=tomorrow_risk,
        peak_time_label=peak_time_label,
        taf_tx=taf_tx,
        confidence_reason=confidence_reason,
    )
    tomorrow_scene_marker = str(tomorrow_narrative.get("scene_marker") or "").strip()
    if tomorrow_scene_marker:
        scene_marker_line = f"🔮 <b>СЦЕНА ЗАВТРА:</b> {tomorrow_scene_marker}"
        subheadline = f"{subheadline}\n{scene_marker_line}" if subheadline else scene_marker_line
    narrative_verdict = f"{tomorrow_narrative['scene']} {tomorrow_narrative['motion']}"
    narrative_tmax_lines = tomorrow_narrative.get("trajectory") or tmax_lines
    if not narrative_tmax_lines:
        narrative_tmax_lines = tmax_lines
    narrative_market_lines = tomorrow_narrative.get("models_market") or risk_lines
    if market_alignment_line and all(market_alignment_line not in str(line) for line in narrative_market_lines):
        narrative_market_lines = [*narrative_market_lines, market_alignment_line + "."]

    tomorrow_payload = build_city_reply_payload(
        headline=f"🔮 <b>{cfg['name']} — ЗАВТРА ({target_str})</b>",
        subheadline=subheadline,
        card_kind="tomorrow",
        verdict_line=narrative_verdict or verdict_line,
        now_lines=tomorrow_narrative.get("forces") or variable_lines,
        tmax_lines=narrative_tmax_lines,
        timing_lines=timing_lines,
        why_lines=tomorrow_narrative.get("tension") or why_lines,
        risk_lines=narrative_market_lines[:3],
        current_summary="",
        forecast_summary=f"Завтра ждём максимум около {tmax_ensemble:.1f}°C → {outcome}" if tmax_ensemble is not None else "Прогноз на завтра пока недоступен.",
        trust_label=confidence_reason or "",
        freshness_label="",
        reason_lines=[],
        conclusion_line=tomorrow_narrative.get("human_take") or conclusion_line,
        time_of_day_phase="tomorrow",
        temperature_phase="before_peak",
        display_tmax=tmax_ensemble,
        forecast_max=tmax_ensemble,
        daymax=None,
        hours_to_peak=None,
        rain_window=timing_lines[1] if len(timing_lines) > 1 else None,
        thunder_window="гроза/конвекция" if fh.get("cape") and float(fh.get("cape") or 0) >= 400 else None,
        confidence_reason=confidence_reason,
        conflict_flags=conflict_flags,
        metadata={
            "card_kind": "tomorrow",
            "icao": icao,
            "target_date": target_str,
            "model_spread": model_spread,
            "taf_tx": taf_tx,
            "source_qc_info": source_qc_info,
            "source_reliability_info": source_reliability_info,
            "tomorrow_narrative": tomorrow_narrative,
        },
    )
    return render_station_payload_card(tomorrow_payload)

# ─────────────────────────────────────────────────────────
# POLYMARKET WEATHER MARKETS MONITORING
# ─────────────────────────────────────────────────────────

def build_polymarket_opportunities(compact: bool = True, icaos=None):
    """Сводка value по городам на базе нашего market_distribution_engine."""
    lines = [f"🎯 <b>VALUE SCAN | {datetime.now().strftime('%H:%M')}</b>"]
    ranked_rows = []
    fallback_reason = None
    selected_icaos = [icao for icao in (icaos or STATIONS.keys()) if icao in STATIONS]
    selected_stations = {icao: STATIONS[icao] for icao in selected_icaos}

    try:
        ranked_rows = build_market_scan_rows(
            selected_stations,
            state,
            get_forecast_decision,
            _get_trading_context,
            compute_temperature_market_opportunities,
            fetch_live_odds,
        )

        if ranked_rows:
            limit = 3 if compact else 5
            lines.append(f"\n✅ Найдено {len(ranked_rows)} городов с value по распределению")
            if compact:
                lines.append("ℹ️ Показаны только 3 лучших сигнала")
            for i, row in enumerate(ranked_rows[:limit], 1):
                item = row["top_item"]
                icao = row.get("icao")
                st = state.get(icao, {}) if icao else {}
                resolution_guard = build_resolution_guard(
                    STATIONS.get(icao, {}),
                    decision_source=(get_forecast_decision(icao) or {}).get("source") if icao else None,
                    closeout_mode=bool((st.get("last_day_state_info") or {}).get("closeout_mode")),
                    locked=bool((get_forecast_decision(icao) or {}).get("locked")) if icao else False,
                    history_confirm=st.get("last_wu_history_confirm"),
                ) if icao else {}
                market_reference = build_market_reference_point(
                    st,
                    resolution_mode=resolution_guard.get("resolution_mode"),
                ) if icao else {}
                reference_display = build_market_reference_display(
                    market_reference_max_c=market_reference.get("market_reference_max_c"),
                    market_reference_bucket=market_reference.get("market_reference_bucket"),
                    market_reference_source=market_reference.get("market_reference_source"),
                    market_reference_status=market_reference.get("market_reference_status"),
                    market_reference_finalized=bool(market_reference.get("market_reference_finalized")),
                    proxy_day_max_c=st.get("day_max"),
                )
                truth_contract = build_temperature_truth_contract(
                    STATIONS.get(icao, {}),
                    st,
                    resolution_guard=resolution_guard,
                    market_reference=market_reference,
                    current_temp=st.get("wu_temp") or st.get("pws_temp") or st.get("temp_c"),
                ) if icao else {}
                truth_note = build_temperature_truth_note(truth_contract, proxy_max_c=st.get("day_max")) if icao else None
                historical_hint = {}
                if icao:
                    proxy_max = st.get("day_max")
                    market_reference_max = market_reference.get("market_reference_max_c")
                    truth_status = truth_contract.get("truth_status")
                    anchor_max = (
                        market_reference_max
                        if truth_status in {"market_confirmed", "pending_confirmation"} and market_reference_max is not None
                        else proxy_max
                    )
                    predicted_max = row.get("predicted")
                    live_conclusion = "Температура будет стоять на месте."
                    try:
                        if anchor_max is not None and predicted_max is not None:
                            upside_c = float(predicted_max) - float(anchor_max)
                            if upside_c > 1.0:
                                live_conclusion = "Температура будет расти."
                            elif upside_c > 0.3:
                                live_conclusion = "Температура может слегка добрать, но сильного роста не видно."
                    except (TypeError, ValueError):
                        live_conclusion = "Температура будет стоять на месте."
                    historical_hint = build_historical_hint_summary(
                        {"icao": icao},
                        conclusion=live_conclusion,
                        confidence_band=row.get("confidence"),
                        truth_status=truth_status,
                    )
                model_summary = build_model_signal_summary(
                    st.get("model_maxes"),
                    model_avg=st.get("model_max_avg"),
                    model_range=st.get("model_max_range"),
                ) if icao else {}
                range_hint = build_range_hint(
                    proxy_max_c=st.get("day_max"),
                    forecast_max_c=row.get("predicted"),
                    market_reference_max_c=market_reference.get("market_reference_max_c"),
                    truth_status=truth_contract.get("truth_status"),
                    alert_status=truth_contract.get("alert_status"),
                    decision_ladder=truth_contract.get("decision_ladder"),
                    confidence=row.get("confidence"),
                    temperature_phase=(st.get("last_day_state_info") or {}).get("temperature_phase"),
                ) if icao else {}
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
                if reference_display:
                    lines.append(
                        f"   🧭 {reference_display['summary']}"
                    )
                    if truth_note and truth_note.get("status_line"):
                        lines.append(f"   {truth_note['status_line']}")
                    detail_line = str(reference_display.get("detail") or "").strip()
                    if detail_line and not compact:
                        lines.append(f"   {detail_line}")
                model_summary_line = str(model_summary.get("summary_line") or "").strip()
                if pm_model_signal_enabled() and model_summary_line:
                    lines.append(f"   🤖 {model_summary_line.replace('Модели: ', '', 1)}")
                range_hint_line = str(range_hint.get("range_hint") or "").strip()
                if pm_range_hint_enabled() and range_hint_line:
                    lines.append(f"   🪜 {range_hint_line.replace('Диапазон: ', '', 1)}")
                historical_hint_line = str(historical_hint.get("summary_line") or "").strip()
                if (
                    not compact
                    and historical_hint_pm_enabled(icao)
                    and historical_hint.get("show_in_pm")
                    and historical_hint_line
                    and historical_hint_line != "🟦 данных недостаточно."
                ):
                    lines.append(f"   {historical_hint_line}")
        else:
            fallback_reason = "market_distribution_engine не нашёл явного value на текущем срезе"

    except Exception as e:
        fallback_reason = f"ошибка распределительного сканера: {e}"

    if not ranked_rows:
        lines.append("\n⚠️ " + (fallback_reason or "Нет активных opportunities на текущем срезе"))
        lines.append("ℹ️ Если нужно, можно запросить полный режим через /pm full.")

        if not compact:
            try:
                from market.polymarket_monitor import monitor_weather_markets

                forecasts = {}
                for icao in selected_icaos:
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
        market_reference_state = _current_market_reference_state(icao, current_temp=temp, day_max=dm)
        cur_out = market_reference_state["reference_outcome"]
        truth_contract = market_reference_state["truth_contract"]
        truth_note = build_temperature_truth_note(truth_contract, proxy_max_c=dm)
        current_marker = temperature_truth_outcome_label(truth_contract)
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
                if is_cur:                 mark = f" ◄ {current_marker.upper()}"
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

        if truth_note:
            lines.append(f"  🧭 {truth_note['status_line']}")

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
    return build_performance_message(
        stations=STATIONS,
        state=state,
        build_performance_snapshot_fn=build_performance_snapshot,
        summarize_network_performance_fn=summarize_network_performance,
        explain_boundary_day_fn=explain_boundary_day,
        build_station_lines_for_performance_fn=build_station_lines_for_performance,
        render_performance_report_fn=render_performance_report,
    )


def build_ltac_model_view():
    return render_ltac_model_report(read_ltac_model_snapshot())


def build_status_view():
    active_stations = {icao: STATIONS[icao] for icao in iter_ui_icaos()}
    return build_status_message(
        stations=active_stations,
        state=state,
        bot_state=bot_state,
        temp_formatter=_fmt_temp,
        build_runtime_status_snapshots_fn=build_runtime_status_snapshots,
        render_status_report_fn=render_status_report,
        time_fn=time.time,
    )

# ─────────────────────────────────────────────────────────
# ОБРАБОТКА КОМАНД
# ─────────────────────────────────────────────────────────

def handle_callback(callback_id, chat_id, data):
    answer_callback(callback_id)
    print(f"  [CALLBACK] data={data} chat={chat_id}")
    try:
        city_icao = resolve_callback_city_icao(data, STATIONS)
        if city_icao:
            print(f"    -> build_station_analysis({city_icao})")
            send_station_analysis_card(city_icao, chat_id)
            return
        detailed_icao = resolve_callback_detailed_icao(data, STATIONS, COMMAND_TO_ICAO)
        if detailed_icao:
            print(f"    -> build_station_analysis({detailed_icao}) [unified city alias]")
            send_station_analysis_card(detailed_icao, chat_id)
            return
        if str(data).startswith(("details_", "detail_", "signals_")):
            send_tg("⚠️ Не понял город для общего анализа.", chat_id)
            return

        tomorrow_target = resolve_tomorrow_callback(data, STATIONS, COMMAND_TO_ICAO)
        if tomorrow_target:
            icao, city_label = tomorrow_target
            send_tomorrow_callback_analysis(
                icao=icao,
                city_label=city_label,
                chat_id=chat_id,
                send_tomorrow_analysis_card_fn=send_tomorrow_analysis_card,
                send_tg_fn=send_tg,
            )
            return

        if data == "menu":
            print(f"    -> send_menu")
            send_menu(chat_id)
            send_reply_keyboard(chat_id)
        elif data == "show_reply_menu":
            print(f"    -> send_reply_keyboard")
            send_reply_keyboard(chat_id)
            send_menu(chat_id)
        elif data == "all":
            print(f"    -> build_full_summary")
            msg = build_full_summary()
            print(f"    -> msg length={len(msg) if msg else 0}")
            send_tg(msg, chat_id)
        elif data == "tomorrow":
            keyboard_rows = build_inline_city_rows(prefix="tomorrow_")
            keyboard_rows.append([{"text": "🔙 Назад", "callback_data": "menu"}])
            keyboard = {"inline_keyboard": keyboard_rows}
            tg_api("sendMessage", {
                "chat_id": chat_id,
                "text": "🔮 <b>Прогноз на ЗАВТРА — выбери город</b>",
                "parse_mode": "HTML",
                "reply_markup": keyboard
            })
        elif data == "parnight":
            send_tg(build_paris_tmin_telegram_card(log_request=True), chat_id)
        elif data == "polymarket":
            try:
                msg = build_polymarket_opportunities(icaos=iter_ui_icaos())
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

def handle_command(chat_id, text):
    register_chat_id(chat_id)
    key = text.strip().lower()
    reply_action = reply_button_action(key)
    if reply_action:
        handle_callback("", chat_id, reply_action)
        return

    cmd = text.strip().lower().split()[0]
    if cmd in ["/parnight", "/nightparis"]:
        send_tg(build_paris_tmin_telegram_card(log_request=True), chat_id)
        return

    clean_cmd = cmd.lstrip("/")
    detailed_icao = resolve_detailed_icao(clean_cmd, STATIONS, COMMAND_TO_ICAO)
    if detailed_icao:
        send_station_analysis_card(detailed_icao, chat_id)
        return
    if clean_cmd.startswith(("details_", "detail_", "signals_")):
        send_tg("⚠️ Не понял город для общего анализа. Пример: /tky", chat_id)
        return

    city_icao = resolve_command_city_icao(cmd, clean_cmd, COMMAND_TO_ICAO)
    if city_icao:
        send_station_analysis_card(city_icao, chat_id)
        return

    if cmd in ["/help", "/start", "/menu"]:
        send_menu(chat_id)
        send_reply_keyboard(chat_id)
    elif cmd in ["/hide", "/hide_menu"]:
        hide_reply_keyboard(chat_id)
    elif cmd == "/all":
        send_tg(build_full_summary(), chat_id)
    elif cmd in ["/tomorrow", "/завтра"]:
        send_bulk_tomorrow_analysis(
            chat_id=chat_id,
            stations=STATIONS,
            iter_ui_icaos_fn=iter_ui_icaos,
            build_tomorrow_analysis_fn=build_tomorrow_analysis,
            send_tg_fn=send_tg,
            sleep_fn=time.sleep,
            log_fn=print,
        )
    elif cmd == "/status":
        send_tg(build_status_view(), chat_id)
    elif cmd == "/stats":
        send_tg(build_stats_report(), chat_id)
    elif cmd in ["/performance", "/perf"]:
        send_tg(build_performance_report(), chat_id)
    elif cmd in ["/ltac", "/ank_model"]:
        send_tg(build_telegram_city_pause_notice("LTAC"), chat_id)
    elif cmd in ["/polymarket", "/pm"]:
        send_tg(
            build_polymarket_opportunities(
                compact=polymarket_compact_mode(text),
                icaos=iter_ui_icaos(),
            ),
            chat_id,
        )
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
    offset = bot_state.get("offset") or load_telegram_offset()
    bot_state["offset"] = offset
    while True:
        try:
            mark_source_attempt(bot_state, "telegram_listener", detail="getUpdates")
            resp = tg_api("getUpdates", {"timeout": 5, "offset": offset, "limit": 10})
            had_updates = bool(resp.get("ok") and resp.get("result"))
            if resp.get("ok"):
                mark_source_success(
                    bot_state,
                    "telegram_listener",
                    detail=f"updates={len(resp.get('result') or [])}",
                )
            else:
                mark_source_failure(bot_state, "telegram_listener", "telegram getUpdates failed")
            if had_updates:
                for upd in resp["result"]:
                    update_id = upd.get("update_id")
                    if update_id is not None and not should_process_telegram_update(update_id):
                        offset = max(offset, int(update_id) + 1)
                        bot_state["offset"] = offset
                        save_telegram_offset(offset)
                        continue
                    offset = upd["update_id"] + 1
                    bot_state["offset"] = offset
                    save_telegram_offset(offset)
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
                        if not should_process_callback_event(cbid, cid, data):
                            print(f"  [BTN SKIP DUP] {cid}: {data}")
                            continue
                        print(f"  [BTN] {cid}: {data}")
                        handle_callback(cbid, cid, data)
            else:
                # Не было апдейтов — короткая пауза снижает CPU без заметной задержки UI.
                time.sleep(0.2)
        except Exception as e:
            mark_source_failure(bot_state, "telegram_listener", str(e))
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
        for icao in iter_ui_icaos():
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
    for icao in iter_ui_icaos():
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
        try:
            now_utc = datetime.now(timezone.utc)
            for icao in STATIONS:
                # BUG 6 FIX: используем dynamic UTC offset вместо static значения
                dynamic_offset = get_current_utc_offset(STATIONS[icao]["tz"])
                offset = dynamic_offset if dynamic_offset is not None else STATIONS[icao]["utc_offset"]

                local  = now_utc + timedelta(hours=offset)
                # Сброс в первые 2 минуты нового местного дня
                is_midnight = local.hour == 0 and local.minute < 2
                if is_midnight and not reset_done[icao]:
                    today_date = local.strftime("%Y-%m-%d")
                    previous_date = state[icao].get("day_state_date")

                    if previous_date and previous_date != today_date:
                        _finalize_station_local_day(
                            icao,
                            date_local=previous_date,
                            now_utc=now_utc,
                            reason="midnight_resetter",
                        )

                        # ── Обновляем систематический bias после логирования (теперь EWMA) ──
                        bias = compute_systematic_bias(icao)
                        state[icao]["systematic_bias"] = bias
                        if abs(bias) > 0.1:
                            print(f"  🔧 {icao} систематический bias (EWMA): {bias:+.2f}°C (будет добавлен к прогнозам)")

                        # Сброс на новый день
                        reset_station_day_tracking(icao, local_today=today_date, persist=True)
                        print(f"  🔄 {icao} сброс day_max и tracking (новый день по местному времени, offset={offset:.1f}h, bias={bias:+.2f}°C)")
                    reset_done[icao] = True
                elif not is_midnight:
                    reset_done[icao] = False
            time.sleep(60)
        except Exception as e:
            print(f"  ⚠️  Ошибка в midnight_resetter: {e}")
            time.sleep(300)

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
TELEGRAM_OFFSET_FILE = runtime_file("telegram_offset.txt")
NETWORK_ALERT_COOLDOWN_SEC = 1800
NETWORK_RECOVERY_STABLE_SEC = 180
PROCESS_STARTED_AT_UTC = datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fmt_runtime_age(seconds):
    if seconds is None:
        return "unknown"
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {sec:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


def format_watchdog_source_alert(source_label, source_row):
    source_row = dict(source_row or {})
    source_status = str(source_row.get("status") or "unknown")
    source_age = source_row.get("age_seconds")
    source_error = source_row.get("last_error")
    source_detail = source_row.get("last_detail")

    lines = [
        f"⚠️ <b>WATCHDOG | {source_label}</b>",
        f"Статус minute pipeline: <b>{source_status}</b>",
    ]

    if source_status == "stale":
        lines.append(f"Последний успешный апдейт был <b>{_fmt_runtime_age(source_age)}</b> назад.")
    elif source_error:
        lines.append(f"Причина: <code>{source_error}</code>")
        if source_age is not None:
            lines.append(f"Без успешного апдейта уже <b>{_fmt_runtime_age(source_age)}</b>.")
    elif source_age is not None and source_status in {"blocked", "partial"}:
        lines.append(f"Последний успешный апдейт был <b>{_fmt_runtime_age(source_age)}</b> назад.")

    if source_detail and source_detail != source_error:
        lines.append(f"Последний batch: <code>{source_detail}</code>")

    return "\n".join(lines)


WATCHDOG_SOURCE_LABELS = {
    "metar_pipeline": "METAR pipeline",
    "metar_avwx": "AviationWeather / METAR",
    "metar_noaa": "NOAA METAR",
    "metar_checkwx": "CheckWX METAR",
    "models": "модели",
    "forecast": "прогноз Open-Meteo",
    "satellite": "спутниковый слой",
    "pws": "частные станции (PWS)",
    "odds": "рынок Polymarket",
    "ltac_published_surface": "LTAC published surface",
}


def load_telegram_offset():
    try:
        raw = TELEGRAM_OFFSET_FILE.read_text(encoding="utf-8").strip()
        return max(0, int(raw))
    except Exception:
        return 0


def save_telegram_offset(offset):
    try:
        TELEGRAM_OFFSET_FILE.write_text(str(int(offset)), encoding="utf-8")
        return True
    except Exception:
        return False


def summarize_runtime_network_health():
    snapshot = get_network_health_snapshot()
    degraded_lines = []
    now_ts = time.time()

    for endpoint in snapshot.get("degraded", []):
        info = snapshot["endpoints"].get(endpoint, {})
        degraded_lines.append({
            "endpoint": endpoint,
            "failures": int(info.get("consecutive_failures") or 0),
            "last_error": info.get("last_error") or "unknown",
            "last_success_age_sec": None if not info.get("last_success_ts") else now_ts - float(info["last_success_ts"]),
            "last_failure_age_sec": None if not info.get("last_failure_ts") else now_ts - float(info["last_failure_ts"]),
        })

    return {
        "snapshot": snapshot,
        "status": "degraded" if degraded_lines else "ok",
        "degraded_lines": degraded_lines,
    }


def build_runtime_degraded_alert(network_health):
    lines = [
        "⚠️ <b>Проблема со связью</b>",
        "",
        "Бот работает, но часть внешних сервисов сейчас недоступна.",
    ]

    label_map = {
        "telegram": "Telegram",
        "polymarket": "Polymarket",
        "aviationweather": "AviationWeather",
        "noaa": "NOAA",
        "open-meteo": "Open-Meteo",
        "weather-com": "Weather.com",
    }

    for item in network_health["degraded_lines"][:3]:
        label = label_map.get(item["endpoint"], item["endpoint"])
        if item.get("last_success_age_sec") is None:
            failures = int(item.get("failures") or 0)
            lines.append(f"• {label}: серия таймаутов ({failures}), успешного ответа в этом запуске ещё не было")
        else:
            age = _fmt_runtime_age(item["last_success_age_sec"])
            lines.append(f"• {label}: нет ответа уже примерно {age}")

    lines.extend([
        "",
        "Прогноз может быть частично устаревшим, но бот не упал.",
    ])
    return "\n".join(lines)

def healthcheck_monitor():
    """
    Записывает хеартбит каждую минуту.
    Отдельно фиксирует сетевую деградацию, чтобы отличать реальное падение
    процесса от проблем внешних API/DNS.
    """
    network_alert_state = {
        "last_alert_ts": 0.0,
        "was_degraded": False,
        "recovered_since_ts": None,
    }
    while True:
        try:
            now_utc = datetime.now(timezone.utc)
            network_health = summarize_runtime_network_health()
            degraded = network_health["status"] == "degraded"
            minute_snapshot = build_minute_runtime_snapshot(
                stations=STATIONS,
                state=state,
                bot_state=bot_state,
                network_health=network_health,
                poll_interval=POLL_INTERVAL,
            )
            write_minute_runtime_snapshot(minute_snapshot)
            issues = minute_snapshot["issues"]
            if minute_snapshot["overall_status"] == "alert":
                healthcheck_status = "alert"
            elif degraded or minute_snapshot["overall_status"] == "degraded":
                healthcheck_status = "degraded"
            else:
                healthcheck_status = "ok"

            with open(HEALTHCHECK_FILE, 'w') as f:
                f.write(f"{now_utc.isoformat()}\n")
                f.write(f"status={healthcheck_status}\n")
                f.write(f"pid={os.getpid()}\n")
                f.write(f"started_at={PROCESS_STARTED_AT_UTC}\n")
                f.write(f"stations={','.join(STATIONS.keys())}\n")
                f.write(f"minute_runtime_status={minute_snapshot['overall_status']}\n")
                f.write(f"last_successful_cycle_at={minute_snapshot['cycle']['last_successful_cycle_at'] or ''}\n")
                f.write(f"cycle_status={minute_snapshot['cycle']['cycle_status']}\n")
                f.write(f"cycle_duration_sec={minute_snapshot['cycle']['cycle_duration_sec']}\n")
                f.write(f"cycle_age_seconds={minute_snapshot['cycle']['cycle_age_seconds']}\n")
                f.write(f"updated_cities={','.join(minute_snapshot['cycle']['updated_cities'])}\n")
                f.write(f"failed_cities={','.join(minute_snapshot['cycle']['failed_cities'])}\n")
                f.write(f"partial_cities={','.join(minute_snapshot['cycle']['partial_cities'])}\n")
                f.write(f"stale_cities={','.join(issues['stale_cities'])}\n")
                f.write(f"stale_sources={','.join(issues['stale_sources'])}\n")
                f.write(f"failed_sources={','.join(issues['failed_sources'])}\n")
                f.write(f"publish_blocked_cities={','.join(issues['publish_blocked_cities'])}\n")
                if degraded:
                    degraded_names = ",".join(item["endpoint"] for item in network_health["degraded_lines"])
                    f.write(f"degraded_endpoints={degraded_names}\n")
                    for item in network_health["degraded_lines"]:
                        f.write(
                            "endpoint={endpoint};failures={failures};last_success_age={last_success};"
                            "last_failure_age={last_failure};error={error}\n".format(
                                endpoint=item["endpoint"],
                                failures=item["failures"],
                                last_success=_fmt_runtime_age(item["last_success_age_sec"]),
                                last_failure=_fmt_runtime_age(item["last_failure_age_sec"]),
                                error=(item["last_error"] or "").replace("\n", " ")[:200],
                            )
                        )
                else:
                    f.write("degraded_endpoints=\n")

            watchdog_incidents = build_watchdog_incidents(minute_snapshot, network_health)
            emit_watchdog_incidents(bot_state, watchdog_incidents, log_fn=log_runtime_issue)

            if degraded:
                network_alert_state["was_degraded"] = True
                network_alert_state["recovered_since_ts"] = None
                now_ts = time.time()
                if now_ts - network_alert_state["last_alert_ts"] > NETWORK_ALERT_COOLDOWN_SEC:
                    send_tg(build_runtime_degraded_alert(network_health))
                    network_alert_state["last_alert_ts"] = now_ts
            elif network_alert_state["was_degraded"]:
                if network_alert_state["recovered_since_ts"] is None:
                    network_alert_state["recovered_since_ts"] = time.time()
                elif time.time() - network_alert_state["recovered_since_ts"] >= NETWORK_RECOVERY_STABLE_SEC:
                    send_tg("✅ <b>Runtime:</b> сеть снова стабильна, бот работает в штатном режиме.")
                    network_alert_state["was_degraded"] = False
                    network_alert_state["recovered_since_ts"] = None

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

        pid_raw = PROCESS_PID_FILE.read_text(encoding="utf-8").strip() if PROCESS_PID_FILE.exists() else ""
        if not pid_raw:
            return False
        try:
            os.kill(int(pid_raw), 0)
        except Exception:
            return False

        with open(HEALTHCHECK_FILE, 'r') as f:
            lines = [line.strip() for line in f.readlines() if line.strip()]
        if not lines:
            return False
        last_heartbeat = lines[0]
        health_meta = {}
        for line in lines[1:]:
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            health_meta[key] = value

        last_time = datetime.fromisoformat(last_heartbeat)
        now = datetime.now(timezone.utc)
        age = (now - last_time).total_seconds() / 60  # в минутах

        if health_meta.get("status") == "alert":
            return False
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
            network_health = summarize_runtime_network_health()
            for icao in STATIONS:
                st   = state[icao]
                name = STATIONS[icao]["name"]

                # 1. METAR отсутствует 2+ циклов подряд
                if st["last_metar"] is None and st.get("metar_fail_count", 0) >= 2:
                    if now - st.get("last_alert_metar", 0) > WATCHDOG_COOLDOWN:
                        fail = st["metar_fail_count"]
                        send_city_tg(
                            icao,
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
                        send_city_tg(
                            icao,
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

            if issues and should_emit_runtime_alert(
                bot_state,
                "watchdog_station_issues",
                cooldown_sec=WATCHDOG_COOLDOWN,
            ):
                log_runtime_issue(
                    "warning",
                    "WATCHDOG WARNING: station data issues active: " + ", ".join(issues[:6]),
                    {"issues": issues[:12]},
                )

            minute_snapshot = read_minute_runtime_snapshot() or build_minute_runtime_snapshot(
                stations=STATIONS,
                state=state,
                bot_state=bot_state,
                network_health=network_health,
                poll_interval=POLL_INTERVAL,
            )
            minute_issues = minute_snapshot.get("issues", {})

            if minute_issues.get("cycle_missing") and should_emit_runtime_alert(bot_state, "cycle_missing"):
                send_tg(
                    "🚨 <b>WATCHDOG | minute cycle stuck</b>\n"
                    "Основной минутный цикл давно не завершался успешно.\n"
                    "Данные могут быть старыми даже если процесс ещё жив."
                )

            if minute_issues.get("listener_stale") and should_emit_runtime_alert(bot_state, "telegram_listener_stale"):
                send_tg(
                    "⚠️ <b>WATCHDOG | Telegram listener stale</b>\n"
                    "Polling getUpdates давно не подтверждался успешно.\n"
                    "Бот может не принимать команды вовремя."
                )

            for source_name in minute_issues.get("failed_sources", []) + minute_issues.get("stale_sources", []):
                if source_name not in WATCHDOG_SOURCE_LABELS:
                    continue
                if is_non_critical_source(source_name):
                    continue
                alert_key = f"source:{source_name}"
                if not should_emit_runtime_alert(bot_state, alert_key):
                    continue
                source_row = (minute_snapshot.get("sources") or {}).get(source_name, {})
                send_tg(format_watchdog_source_alert(WATCHDOG_SOURCE_LABELS[source_name], source_row))

            for icao in minute_issues.get("publish_blocked_cities", []):
                station_row = (minute_snapshot.get("cities") or {}).get(icao, {})
                station_reason = station_row.get("last_error") or station_row.get("publish_status") or "blocked"
                if is_watchdog_warmup_reason(station_reason, minute_snapshot.get("cycle", {}).get("cycle_status")):
                    continue
                alert_key = f"publish_blocked:{icao}"
                if not should_emit_runtime_alert(bot_state, alert_key):
                    continue
                send_city_tg(
                    icao,
                    f"⚠️ <b>WATCHDOG | {STATIONS[icao]['name']}</b>\n"
                    f"Данные дошли до state, но publish/update layer сейчас заблокирован.\n"
                    f"Причина: <code>{station_reason}</code>"
                )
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
    ensure_station_day_state_current(icao)
    mark_station_attempt(st, sources=["taf", "metar"])
    station_sources = []

    # TAF — сохраняем полный блок от строки "TAF ICAO..." до конца файла
    mark_source_attempt(bot_state, "taf_fetch", city=icao)
    taf_raw = fetch(cfg["taf_url"])
    if taf_raw:
        mark_source_success(bot_state, "taf_fetch", cities=[icao], detail=f"{icao}:taf")
        station_sources.append("taf")
        lines = taf_raw.split("\n")
        for i, line in enumerate(lines):
            if "TAF" in line and icao in line:
                st["last_taf_raw"] = "\n".join(lines[i:]).strip()
                st["last_taf_info"] = parse_taf(st["last_taf_raw"], icao)
                st["taf_updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                break
    else:
        mark_source_failure(bot_state, "taf_fetch", "taf unavailable", city=icao)

    # ── METAR pipeline: NOAA primary -> AviationWeather -> CheckWX -> cache ──
    mark_source_attempt(bot_state, "metar_pipeline", city=icao)
    set_source_mode(bot_state, "metar_pipeline", mode="probing", detail=f"{icao}:metar_probe_start")
    metar_source = None
    used_cached_metar = False
    d = None

    mark_source_attempt(bot_state, "metar_noaa", city=icao)
    d = fetch_noaa_metar(icao)
    if d is not None:
        mark_source_success(bot_state, "metar_noaa", cities=[icao], detail=f"{icao}:primary")
        set_source_mode(bot_state, "metar_noaa", mode="primary", detail=f"{icao}:noaa_primary")
        mark_source_success(bot_state, "metar_pipeline", cities=[icao], detail=f"{icao}:metar_noaa_primary")
        set_source_mode(bot_state, "metar_pipeline", mode="noaa_primary", detail=f"{icao}:metar_noaa_primary")
        station_sources.append("metar_noaa")
        metar_source = "metar_noaa"
    else:
        mark_source_failure(bot_state, "metar_noaa", "noaa metar unavailable", city=icao)
        set_source_mode(bot_state, "metar_noaa", mode="down", detail=f"{icao}:noaa_unavailable")

        mark_source_attempt(bot_state, "metar_avwx", city=icao)
        d = fetch_aviationweather_metar(icao)
        if d is not None:
            mark_source_success(bot_state, "metar_avwx", cities=[icao], detail=f"{icao}:fallback")
            set_source_mode(bot_state, "metar_avwx", mode="fallback", detail=f"{icao}:aviationweather_fallback")
            mark_source_success(bot_state, "metar_pipeline", cities=[icao], detail=f"{icao}:metar_avwx_fallback")
            set_source_mode(bot_state, "metar_pipeline", mode="aviationweather_fallback", detail=f"{icao}:metar_avwx_fallback")
            station_sources.append("metar_avwx")
            metar_source = "metar_avwx"
        else:
            mark_source_failure(bot_state, "metar_avwx", "aviationweather unavailable", city=icao)
            set_source_mode(bot_state, "metar_avwx", mode="down", detail=f"{icao}:aviationweather_unavailable")

            if str(CHECKWX_API_KEY or "").strip():
                mark_source_attempt(bot_state, "metar_checkwx", city=icao)
                d = fetch_checkwx_metar(icao)
                if d is not None:
                    mark_source_success(bot_state, "metar_checkwx", cities=[icao], detail=f"{icao}:secondary")
                    set_source_mode(bot_state, "metar_checkwx", mode="secondary", detail=f"{icao}:checkwx_secondary")
                    mark_source_success(bot_state, "metar_pipeline", cities=[icao], detail=f"{icao}:metar_checkwx_secondary")
                    set_source_mode(bot_state, "metar_pipeline", mode="checkwx_secondary", detail=f"{icao}:metar_checkwx_secondary")
                    station_sources.append("metar_checkwx")
                    metar_source = "metar_checkwx"
                else:
                    mark_source_failure(bot_state, "metar_checkwx", "checkwx metar unavailable", city=icao)
                    set_source_mode(bot_state, "metar_checkwx", mode="down", detail=f"{icao}:checkwx_unavailable")
            else:
                set_source_mode(bot_state, "metar_checkwx", mode="disabled", detail="checkwx_api_key_missing")

            if d is None:
                cached_metar = _get_cached_metar_fallback(icao)
                if cached_metar is not None:
                    d = cached_metar
                    metar_source = "metar_cache"
                    used_cached_metar = True
                    station_sources.append("metar_cache")
                    mark_source_partial(
                        bot_state,
                        "metar_pipeline",
                        success_cities=[icao],
                        failed_cities=[icao],
                        detail=f"{icao}:cached_last_good",
                    )
                    set_source_mode(bot_state, "metar_pipeline", mode="cached_last_good", detail=f"{icao}:cached_last_good")
                else:
                    state[icao]["metar_fail_count"] += 1
                    mark_source_failure(bot_state, "metar_pipeline", "all metar sources unavailable", city=icao, detail=f"{icao}:no_live_no_cache")
                    set_source_mode(bot_state, "metar_pipeline", mode="down", detail=f"{icao}:no_live_no_cache")
                    mark_station_issue(
                        st,
                        status="failed",
                        stage="metar_fetch",
                        reason="metar_unavailable",
                        publish_eligible=False,
                        publish_status="failed",
                        updated_sources=station_sources,
                    )
                    return {"status": "failed", "stage": "metar_fetch", "reason": "metar_unavailable"}

    new_raw = (d.get("raw") or d.get("_source_raw") or "").strip() if d else ""
    if new_raw and new_raw == st["last_metar_raw"]:
        st["last_metar"] = d
        if not used_cached_metar:
            _remember_last_good_metar(icao, d, metar_source)
            st["metar_fail_count"] = 0
        st["metar_age_min"] = d.get("obs_age_min")
        st["metar_time_utc"] = d.get("time_utc")
        has_publishable_snapshot = (
            st.get("last_signal_snapshot") is not None
            or st.get("runtime_last_published_at") is not None
        )
        if has_publishable_snapshot and not used_cached_metar:
            _append_moscow_live_archive_if_needed(icao)
            mark_station_success(
                st,
                updated_sources=station_sources,
                publish_eligible=True,
                publish_status="unchanged",
                detail="metar_unchanged",
            )
            return {"status": "fresh", "stage": "metar_no_change", "reason": "metar_unchanged"}
    if new_raw:
        st["last_metar_raw"] = new_raw

    st["last_metar"]    = d
    if used_cached_metar:
        st["metar_fail_count"] += 1
    else:
        _remember_last_good_metar(icao, d, metar_source)
        st["metar_fail_count"] = 0   # сброс счётчика при успехе
    st["metar_age_min"] = d.get("obs_age_min")
    st["metar_time_utc"]= d.get("time_utc")

    temp, precise = get_temp(d)
    if temp is None:
        mark_station_issue(
            st,
            status="partial",
            stage="parse",
            reason="temperature_missing",
            publish_eligible=False,
            publish_status="blocked",
            updated_sources=station_sources,
        )
        return {"status": "partial", "stage": "parse", "reason": "temperature_missing"}

    # ── WU live proxy: для WU-resolution cities держим live temp станции резолюции ──
    # Важно: это live current temp, а не финализированный daily-history max для settlement.
    if cfg.get("wu_location"):
        wu = fetch_wu_current(icao)
        if wu and wu["temp"] is not None:
            temp   = float(wu["temp"])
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

    snapshot = refresh_trade_snapshot(icao, source="poll")
    _update_source_quality_state(
        icao,
        nearby=get_nearby_for_card(icao),
        consensus_info=st.get("last_consensus_info") or {},
        nowcast_info=st.get("last_nowcast_info") or {},
        day_state_info=st.get("last_day_state_info") or {},
        temperature_contract=st.get("last_temperature_contract") or {},
        append_history=True,
    )

    # Алерт: ВЕТЕР РЕЗКО ИЗМЕНИЛСЯ (кулдаун 20 минут)
    wind_label = factors['wind_label']
    if st["prev_wind_label"] is not None and st["prev_wind_label"] != wind_label:
        old_type = "горячий" if "горячий" in st["prev_wind_label"] else "морской" if "морской" in st["prev_wind_label"] else "другой"
        new_type = "горячий" if "горячий" in wind_label else "морской" if "морской" in wind_label else "другой"
        last_wind_alert = st.get("last_wind_alert_time", 0)
        if old_type != new_type and time.time() - last_wind_alert > 1200:
            st["last_wind_alert_time"] = time.time()
            send_city_tg(
                icao,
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
                send_city_tg(
                    icao,
                    f"🌧️ <b>{cfg['name']} | ОСАДКИ НАЧАЛИСЬ</b>\n"
                    f"Температура упадёт на 2°C — проверь ставку"
                )
            else:
                send_city_tg(
                    icao,
                    f"☀️ <b>{cfg['name']} | ОСАДКИ ЗАКОНЧИЛИСЬ</b>\n"
                    f"Температура может вырасти — следи за MAX"
                )
    st["prev_has_rain"] = has_rain

    # Перед проверкой нового MAX поднимаем in-memory state до уже сохранённого
    # максимума этого же локального дня. Это защищает truth path после рестарта:
    # текущий METAR вечером не должен занизить уже виденный дневной пик.
    local_today_for_floor, _ = get_station_local_day(icao)
    _apply_saved_day_max_floor_to_state(icao, local_today_for_floor)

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
            resolution_guard = build_resolution_guard(
                cfg,
                decision_source="new_day_max_alert",
                closeout_mode=bool(fresh_factors.get("peak_locked") or fresh_factors.get("past_peak")),
                locked=bool(fresh_factors.get("peak_locked") or fresh_factors.get("past_peak")),
                history_confirm=st.get("last_wu_history_confirm"),
            )
            market_reference = build_market_reference_point(
                st,
                resolution_mode=resolution_guard.get("resolution_mode"),
            )
            truth_contract = build_temperature_truth_contract(
                cfg,
                st,
                resolution_guard=resolution_guard,
                market_reference=market_reference,
                current_temp=temp,
            )
            st["last_temperature_truth_contract"] = truth_contract
            alert_forecast = max(
                v for v in [
                    get_forecast_value(icao),
                    pred_adj,
                    temp,
                ] if v is not None
            )
            if resolution_guard.get("alert_allowed") and truth_contract.get("hard_max_alert_allowed"):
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

            if resolution_guard.get("alert_allowed") and truth_contract.get("hard_max_alert_allowed"):
                send_city_tg(
                    icao,
                    f"📈 <b>{cfg['name']} | НОВЫЙ ДНЕВНОЙ MAX</b>\n"
                    f"T = <b>{temp:.1f}°C</b> (было {old_max:.1f}°C, +{temp-old_max:.1f}°C)\n"
                    f"🎯 Market truth сейчас: <b>{get_outcome(truth_contract.get('canonical_max_c'), icao)}</b>\n"
                    f"🪜 Статус: <b>{truth_contract.get('decision_ladder')}</b> | "
                    f"алерт: <b>{truth_contract.get('alert_status')}</b>"
                    + model_str + adj_str
                )
            else:
                print(
                    f"  🛑 {icao} provisional MAX alert suppressed: "
                    f"{resolution_guard.get('reason') or truth_contract.get('reason')} "
                    f"[{truth_contract.get('alert_status')}]"
                )

    _append_moscow_live_archive_if_needed(icao)
    check_alerts(icao, temp)
    if snapshot is not None and not used_cached_metar:
        try:
            _emit_preconfirmation_alert_if_needed(icao, hot_signal=st.get("last_hot_market_signal"))
        except Exception as exc:
            print(f"  [PRE-ALERT] {icao}: {exc}")
    if snapshot is not None:
        if used_cached_metar:
            mark_station_issue(
                st,
                status="partial",
                stage="metar_fetch",
                reason="metar_cached_fallback",
                publish_eligible=False,
                publish_status="degraded",
                updated_sources=station_sources + ([metar_source] if metar_source else []),
            )
            return {"status": "partial", "stage": "metar_fetch", "reason": "metar_cached_fallback"}
        mark_station_success(
            st,
            updated_sources=station_sources + ([metar_source] if metar_source else []),
            publish_eligible=True,
            publish_status="updated",
            detail="trade_snapshot_updated",
        )
        return {"status": "fresh", "stage": "publish", "reason": "updated"}

    mark_station_issue(
        st,
        status="partial",
        stage="publish",
        reason="trade_snapshot_not_ready",
        publish_eligible=False,
        publish_status="blocked",
        updated_sources=station_sources + ([metar_source] if metar_source else []),
    )
    return {"status": "partial", "stage": "publish", "reason": "trade_snapshot_not_ready"}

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
        market_reference_state = _current_market_reference_state(icao, current_temp=temp, day_max=dm)
        out  = market_reference_state["reference_outcome"]
        truth_contract = market_reference_state["truth_contract"]
        outcome_label = temperature_truth_outcome_label(truth_contract)
        pr   = get_outcome(model_max, icao) if model_max is not None else "?"
        thrs = cfg["alert_thresholds"]
        ref_t = market_reference_state["reference_temp"] if market_reference_state["reference_temp"] is not None else (dm if dm is not None else temp)
        if ref_t is not None:
            nearest = min(thrs, key=lambda x: abs(ref_t - x))
            dist = abs(ref_t - nearest)
            dist_str = f"{dist:.2f}°C"
            warn = " 🚨" if dist < 0.4 else ""
        else:
            dist_str = "—"
            warn = ""
        temp_str = f"{temp:.1f}°C" if temp is not None else "—"
        dm_str  = f"{dm:.1f}°C" if dm is not None else "—"
        age_str = f" ({st['metar_age_min']}мин)" if st["metar_age_min"] is not None else ""
        src_str = "✅AVX" if d.get("source") == "AviationWX" else "⚠️NOAA"
        market_note = _market_reference_compact_note(market_reference_state, day_max=dm)
        print(f"  {cfg['name']} | T={temp_str}{age_str} {src_str}  MAX={dm_str}{market_note}  {ph}")
        print(f"    → {outcome_label}: {out}  Прогноз MAX: {pr}  До .5: {dist_str}{warn}")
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
    if not is_telegram_active_icao(icao):
        return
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

            for icao in iter_ui_icaos():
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
                resolution_guard = build_resolution_guard(
                    cfg,
                    decision_source=(get_forecast_decision(icao) or {}).get("source"),
                    closeout_mode=bool(ctx.get("closeout_mode")),
                    locked=bool(ctx.get("locked")),
                    history_confirm=st.get("last_wu_history_confirm"),
                )
                if resolution_guard.get("action_blocked"):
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


def init_startup_warmup():
    """Best-effort warmup that must never block Telegram listener startup."""
    try:
        print("  📈 Восстанавливаю дневной MAX из истории METAR (12ч)...")
        init_all_day_maxes()
    except Exception as e:
        print(f"  [startup warmup day_max] {e}")

    try:
        print("  📡 Первичная загрузка METAR...")
        for icao in STATIONS:
            poll_station(icao)
    except Exception as e:
        print(f"  [startup warmup metar] {e}")

def main():
    ensure_single_instance()
    bot_state["startup_ts"] = time.time()  # для вычисления uptime
    seed_startup_runtime_snapshot(
        stations=STATIONS,
        state=state,
        bot_state=bot_state,
        network_health=summarize_runtime_network_health(),
        poll_interval=POLL_INTERVAL,
    )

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

    # ── PASS 10: BUG 4 & 6 FIX — Initial DST correction ──
    print("  🌍 Инициализирую динамический UTC offset (DST поправка)...")
    for icao in STATIONS:
        new_offset = get_current_utc_offset(STATIONS[icao]["tz"])
        if new_offset is not None:
            STATIONS[icao]["utc_offset"] = new_offset
            if abs(new_offset - STATIONS[icao].get("utc_offset", new_offset)) > 0.1:
                print(f"  ✓ {icao}: UTC offset = {new_offset:.1f}h")

    print("  🚀 Запускаю сервисы...")
    threading.Thread(target=healthcheck_monitor,   daemon=True).start()  # HEALTHCHECK
    if TELEGRAM_LISTENER_ENABLED:
        threading.Thread(target=bot_listener, daemon=True).start()
    else:
        print("  ℹ️ Telegram listener disabled for this instance (passive mode)")
    threading.Thread(target=init_startup_warmup, daemon=True).start()  # FAST STARTUP WARMUP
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
    threading.Thread(target=data_watchdog,        daemon=True).start()  # DATA WATCHDOG
    threading.Thread(target=startup_verification, daemon=True).start()  # STARTUP CHECK
    threading.Thread(target=utc_offset_updater,   daemon=True).start()  # DST UPDATER (PASS 10)
    threading.Thread(target=edge_scanner,         daemon=True).start()  # EDGE ALERTS (1-10¢)
    threading.Thread(target=backtest_snapshot_logger, daemon=True).start()  # BACKTEST DATASET
    scan_cheap_no_markets()  # disabled for now

    send_reply_keyboard()   # постоянное меню внизу чата
    time.sleep(1)

    while True:
        cycle_started_at = time.time()
        mark_cycle_start(bot_state, cycle_name="station_poll")
        updated_cities = []
        partial_cities = []
        failed_cities = []
        for icao in _ordered_station_poll_icaos():
            result = poll_station(icao) or {}
            status = result.get("status")
            if status == "fresh":
                updated_cities.append(icao)
            elif status == "partial":
                partial_cities.append(icao)
            else:
                failed_cities.append(icao)
            time.sleep(0.5)

        finish_cycle(
            bot_state,
            updated_cities=updated_cities,
            partial_cities=partial_cities,
            failed_cities=failed_cities,
        )
        minute_snapshot = build_minute_runtime_snapshot(
            stations=STATIONS,
            state=state,
            bot_state=bot_state,
            network_health=summarize_runtime_network_health(),
            poll_interval=POLL_INTERVAL,
        )
        write_minute_runtime_snapshot(minute_snapshot)
        trade_feed_payload = {}
        try:
            trade_feed_payload = export_trade_feed(STATIONS, state) or {}
            if sync_odds_source_from_trade_feed(bot_state, trade_feed_payload):
                minute_snapshot = build_minute_runtime_snapshot(
                    stations=STATIONS,
                    state=state,
                    bot_state=bot_state,
                    network_health=summarize_runtime_network_health(),
                    poll_interval=POLL_INTERVAL,
                )
                write_minute_runtime_snapshot(minute_snapshot)
        except Exception:
            pass
        try:
            _process_wu_market_reference_updates()
        except Exception:
            pass
        try:
            if _run_hot_market_fast_pass(trade_feed_payload, cycle_started_at):
                minute_snapshot = build_minute_runtime_snapshot(
                    stations=STATIONS,
                    state=state,
                    bot_state=bot_state,
                    network_health=summarize_runtime_network_health(),
                    poll_interval=POLL_INTERVAL,
                )
                write_minute_runtime_snapshot(minute_snapshot)
                trade_feed_payload = export_trade_feed(STATIONS, state) or trade_feed_payload
                if sync_odds_source_from_trade_feed(bot_state, trade_feed_payload):
                    minute_snapshot = build_minute_runtime_snapshot(
                        stations=STATIONS,
                        state=state,
                        bot_state=bot_state,
                        network_health=summarize_runtime_network_health(),
                        poll_interval=POLL_INTERVAL,
                    )
                    write_minute_runtime_snapshot(minute_snapshot)
        except Exception as exc:
            print(f"  [HOT MARKET FAST PASS] {exc}")
        print_console()
        elapsed = time.time() - cycle_started_at
        time.sleep(max(5, POLL_INTERVAL - elapsed))

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  ⏹ Unified Monitor остановлен")
        for icao in STATIONS:
            dm = state[icao]["day_max"]
            max_str = f"{dm:.1f}°C" if dm is not None else "—"
            print(f"  {STATIONS[icao]['name']}: MAX={max_str}")
    finally:
        release_single_instance()
