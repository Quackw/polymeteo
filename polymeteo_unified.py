#!/usr/bin/env python3
"""
ARCH_TAG: live
ARCH_ROLE: canonical live runtime for forecasts, verification capture, and Telegram delivery.

╔══════════════════════════════════════════════════════════════╗
║   POLYMETEO UNIFIED v4.0 — Единый монитор 15 контрактов    ║
║   Moscow (UUWW) · Tel Aviv (LLBG) · Istanbul (LTFM)         ║
║   London (EGLC) · Shanghai (ZSPD) · Tokyo (RJTT)            ║
║   Seoul (RKSI, shadow) · Busan (RKPK, shadow)               ║
║   Munich (EDDM) · Paris (LFPB) · Warsaw (EPWA)              ║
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
  /all       — сводка по ВСЕМ 15 ГОРОДАМ
  /msk       — Moscow (UUWW) статус + прогноз
  /tlv       — Tel Aviv (LLBG) статус + прогноз
  /ist       — Istanbul (LTFM) статус + прогноз
  /lnd       — London (EGLC) статус + прогноз
  /sgh       — Shanghai (ZSPD) статус + прогноз
  /tky       — Tokyo (RJTT) статус + прогноз
  /seo       — Seoul (RKSI) статус + прогноз
  /bus       — Busan (RKPK) статус + прогноз
  /muc       — Munich (EDDM) статус + прогноз
  /par       — Paris (LFPB) статус + прогноз
  /war       — Warsaw (EPWA) статус + прогноз
  /ams       — Amsterdam (EHAM) статус + прогноз
  /mad       — Madrid (LEMD) статус + прогноз
  /ank       — Ankara (LTAC) статус + прогноз
  /hel       — Helsinki (EFHK) статус + прогноз
  /analysis  — полный разбор всех 15 ГОРОДОВ
  /odds      — котировки vs реальная T (все 15 ГОРОДОВ)
  /pm        — 🎯 Polymarket opportunities (top-3 by default, /pm full for more)
  /stats     — статистика точности прогноза
  /performance — качество решений BUY / WAIT / NO TRADE
  /entry     — ручной журнал копеечной сделки: /entry ZSPD 19 NO 0.94 2
  /help      — список команд

Автоматически:
  🚨 При приближении T к границе округления — любой город
  📈 При новом дневном MAX — любой город
  📊 Каждые 4 часа — сводка по всем 15 городам
"""

import urllib.request
import copy
import hashlib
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
from collections import Counter, deque
from datetime import datetime, timezone, timedelta
try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover - fallback for older runtimes
    ZoneInfo = None

from project_config import (
    CHECKWX_API_KEY,
    PWS_ENABLED,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TELEGRAM_LISTENER_ENABLED,
    SERVER_SAFE_COLLECTOR_ONLY,
    SERVER_SAFE_DISABLE_STRATEGY_SURFACES,
    SERVER_SAFE_HIDE_CITY_LIST,
    SERVER_SAFE_MODE,
    WU_API_KEY,
    get_env,
    get_env_bool,
)
from core.source_first_seen_clock_v1 import advance_first_seen_clock
from core.all_city_source_fast_check_v1 import (
    AdaptiveAllCityScheduler,
    canonical_noaa_raw,
    latest_rows_by_station,
    utc_time as fast_check_utc_time,
)
from core.runtime_memory_guard import maintain_runtime_memory
from project_paths import BASE_DIR, data_file, runtime_file
from project_runtime import (
    fetch_text,
    get_network_health_snapshot,
    log_event,
    log_event_throttled,
    send_telegram,
    telegram_request,
    telegram_outbound_enabled,
)
from project_dry_run_recorder import record_trade_feed_dry_run
from project_micro_live_entries import (
    append_micro_entry,
    format_micro_entry_confirmation,
    format_micro_entry_help,
    parse_micro_entry_text,
)
from project_trade_tickets import (
    DEFAULT_PAPER_STAKE_USD,
    build_execute_callback_data,
    build_menu_callback_data,
    build_micro_bucket_candidates,
    build_paper_ticket_text,
    build_ticket_callback_data,
    format_bucket_label,
    parse_trade_ticket_callback,
)

OPERATOR_LESSON_LONDON_CLOUD_CAP_ID = "LONDON_CLOUD_CAP_EARLY_PEAK"
OPERATOR_LESSON_LONDON_CLOUD_CAP_NOTE = (
    "London 2026-05-04: низкая BKN/OVC облачность и слабый утренний прогрев "
    "сломали высокий morning anchor; верхние страйки нужно резать, если day_max "
    "сильно отстаёт от forecast."
)
from project_trade_feed import export_trade_feed as _project_export_trade_feed
from project_resolution_guard import build_resolution_guard
from forecast.project_historical_hint import build_historical_hint_summary
from project_hot_market_alerts import (
    build_hot_market_signal,
    build_preconfirmation_alert_payload,
    should_emit_preconfirmation_alert,
)


def export_trade_feed(stations=None, state=None, *args, **kwargs):
    if stations is None or state is None:
        return {
            "status": "disabled",
            "reason": "server_safe_collector_only" if SERVER_SAFE_COLLECTOR_ONLY else "missing_runtime_state",
        }
    return _project_export_trade_feed(stations, state, *args, **kwargs)


from forecast.project_model_signal import build_model_signal_summary
from forecast.project_range_hint import build_range_hint
from forecast.herbie_model_voice import model_voice_context_for
from forecast.herbie_risk_filter import risk_context_for as herbie_risk_context_for
if SERVER_SAFE_DISABLE_STRATEGY_SURFACES:
    def today_strategy_desk_context_for(*_args, **_kwargs):
        return {"mode": "server_safe_redacted"}
else:
    from forecast.today_strategy_desk import desk_context_for as today_strategy_desk_context_for
from forecast.normal_bucket_probabilities import (
    bucket_probabilities_for_exact_strike,
    load_normal_error_calibration,
)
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
from core.time_oracle import ICAO_TIMEZONES, SNIPER_WINDOWS, TimeOracle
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
try:
    from legacy.project_moscow_live_archive import append_moscow_live_archive_row
except ModuleNotFoundError:  # pragma: no cover - compatibility with older VPS layouts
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
if SERVER_SAFE_DISABLE_STRATEGY_SURFACES:
    def build_paris_tmin_telegram_card(*_args, **_kwargs):
        return "Server-safe collector: market cards disabled."
else:
    try:
        from legacy.project_paris_tmin_telegram import build_paris_tmin_telegram_card
    except ModuleNotFoundError:  # pragma: no cover - compatibility with older VPS layouts
        from project_paris_tmin_telegram import build_paris_tmin_telegram_card
from project_station_consensus import compute_station_consensus
from project_parallel_consensus import build_parallel_consensus, append_parallel_consensus_history
from monitoring.alignment_metrics import AlignmentMonitor
from project_monitoring import write_live_monitoring_outputs
if SERVER_SAFE_DISABLE_STRATEGY_SURFACES:
    class _ServerSafeTradingDecision:
        def to_snapshot(self):
            return {
                "action": "disabled",
                "reason_codes": ["server_safe_collector_only"],
            }

    class TradingDecisionEngine:
        def __init__(self, *_args, **_kwargs):
            pass

        def decide(self, *_args, **_kwargs):
            return _ServerSafeTradingDecision()

        def log_decision(self, *_args, **_kwargs):
            return None

    def write_trading_consensus_dashboard(*_args, **_kwargs):
        return None
else:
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
    SOURCE_STALE_AFTER_SEC,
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
    update_cycle_progress,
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
if SERVER_SAFE_DISABLE_STRATEGY_SURFACES:
    def parse_contract_key(value):
        return str(value or "")

    def compute_contract_edge(*_args, **_kwargs):
        return {"edge_pct": 0.0, "contract_label": "", "server_safe_redacted": True}

    def compute_late_day_boundary_risk(*_args, **_kwargs):
        return {"status": "redacted", "server_safe_redacted": True}

    def compute_market_edge_signal(*_args, **_kwargs):
        return {"status": "redacted", "server_safe_redacted": True}

    def compute_temperature_market_opportunities(*_args, **_kwargs):
        return {"items": [], "server_safe_redacted": True}

    def compute_trade_decision(*_args, **_kwargs):
        return {"decision": "NO_TRADE", "reason": "server_safe_collector_only", "score": 0.0}

    def summarize_market_alignment(*_args, **_kwargs):
        return {"status": "redacted", "server_safe_redacted": True}
else:
    from project_trading import (
        compute_contract_edge,
        compute_late_day_boundary_risk,
        compute_market_edge_signal,
        compute_temperature_market_opportunities,
        compute_trade_decision,
        parse_contract_key,
        summarize_market_alignment,
    )
try:
    from scripts.quant_memory_core import (
        STATION_PROFILES as QUANT_MEMORY_STATION_PROFILES,
        get_tmax_probability as get_quant_memory_tmax_probability,
    )
except Exception:
    QUANT_MEMORY_STATION_PROFILES = {}

    def get_quant_memory_tmax_probability(**_kwargs):
        raise RuntimeError("quant_memory_core unavailable")
try:
    from scripts.monte_carlo_lite import simulate_tmax_distribution as simulate_monte_carlo_lite
except Exception:

    def simulate_monte_carlo_lite(**_kwargs):
        return {"available": False, "method": "monte_carlo_lite_unavailable"}
if SERVER_SAFE_DISABLE_STRATEGY_SURFACES:
    def log_operator_shadow_trade(*_args, **_kwargs):
        return {"status": "disabled", "reason": "server_safe_collector_only"}
else:
    from project_manual_trading_operator_console import log_operator_shadow_trade

# ─────────────────────────────────────────────────────────
# THREADING
# ─────────────────────────────────────────────────────────
_stats_log_lock = threading.Lock()
_backtest_snapshot_lock = threading.Lock()
_day_state_save_lock = threading.Lock()
_source_high_water_receipt_lock = threading.Lock()
_station_source_state_lock = threading.RLock()

# ─────────────────────────────────────────────────────────
# НАСТРОЙКИ
# ─────────────────────────────────────────────────────────

POLL_INTERVAL      = 60     # секунд между опросами
ALL_CITY_SOURCE_FAST_CHECK_ENABLED = get_env_bool(
    "POLYMETEO_ALL_CITY_SOURCE_FAST_CHECK_ENABLED", False,
)
ALL_CITY_SOURCE_FAST_CHECK_SWEEP_SEC = float(get_env(
    "POLYMETEO_ALL_CITY_SOURCE_FAST_CHECK_SWEEP_SEC", "15",
))
ALL_CITY_SOURCE_FAST_CHECK_HOT_SEC = float(get_env(
    "POLYMETEO_ALL_CITY_SOURCE_FAST_CHECK_HOT_SEC", "5",
))
ALL_CITY_SOURCE_FAST_CHECK_EXCLUDED = frozenset(
    part.strip().upper()
    for part in get_env(
        "POLYMETEO_ALL_CITY_SOURCE_FAST_CHECK_EXCLUDED_ICAOS",
        "HKO,RCSS,ZSJN",
    ).replace(";", ",").split(",")
    if part.strip()
)
SUMMARY_INTERVAL   = 14400  # 4 часа — авто-сводка (6 раз в день)
MORNING_BRIEF_UTC  = 7      # 07:00 UTC = 10:00 мск
MORNING_BRIEF_SEND_WINDOW_MIN = 15
ODDS_REFRESH_MIN   = 15     # обновление котировок каждые N минут
BACKTEST_SNAPSHOT_INTERVAL_SEC = 15 * 60
BASE_UNIT_USD      = 1.0
USER_UTC_OFFSET    = 3      # твой часовой пояс (UTC+3 = Москва)
USER_TIMEZONE_NAME = get_env("POLYMETEO_USER_TIMEZONE", "Europe/Kyiv")
TRADING_WINDOW_ACTIVE_LEAD_HOURS = 0.0
PROCESS_LOCK_FILE  = runtime_file("polymeteo.lock")
MORNING_SUMMARY_ENABLED = get_env_bool("POLYMETEO_MORNING_SUMMARY_ENABLED", True)
MORNING_CITY_BRIEFS_ENABLED = get_env_bool("POLYMETEO_MORNING_CITY_BRIEFS_ENABLED", False)
MORNING_CITY_BRIEF_ICAOS = tuple(
    part.strip().upper()
    for part in get_env("POLYMETEO_MORNING_CITY_BRIEF_ICAOS", "").replace(";", ",").split(",")
    if part.strip()
)
PROCESS_PID_FILE   = runtime_file("polymeteo.pid")
PROCESS_STARTED_MONOTONIC = time.monotonic()
MEMORY_MAINTENANCE_ENABLED = get_env_bool(
    "POLYMETEO_MEMORY_MAINTENANCE_ENABLED",
    False,
)
try:
    MEMORY_RECYCLE_RSS_MIB = float(
        get_env("POLYMETEO_MEMORY_RECYCLE_RSS_MIB", "2200")
    )
except (TypeError, ValueError):
    MEMORY_RECYCLE_RSS_MIB = 2200.0
MEMORY_MAINTENANCE_LATEST_FILE = runtime_file(
    "polymeteo_memory_maintenance_latest.json"
)


def _maintain_collector_memory(reason):
    result = maintain_runtime_memory(
        enabled=MEMORY_MAINTENANCE_ENABLED and SERVER_SAFE_COLLECTOR_ONLY,
        reason=reason,
        latest_path=MEMORY_MAINTENANCE_LATEST_FILE,
        recycle_rss_mib=MEMORY_RECYCLE_RSS_MIB,
        process_started_monotonic=PROCESS_STARTED_MONOTONIC,
    )
    if result.get("status") == "recycle_required" or float(
        result.get("rss_released_mib") or 0.0
    ) >= 10.0:
        print(
            "  🧹 Collector memory maintenance: "
            f"rss={result.get('rss_before_mib')}→{result.get('rss_after_mib')} MiB "
            f"released={result.get('rss_released_mib')} MiB "
            f"status={result.get('status')}"
        )
    return result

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
    "ZSQD": {
        "name":       "Qingdao 🇨🇳",
        "cmd":        "tao",
        "source":     "Weather Underground (ZSQD)",
        "source_url": "https://www.wunderground.com/history/daily/cn/qingdao/ZSQD",
        "resolution_note": "🟡 Shadow-only: Polymarket Qingdao resolves on WU Qingdao Jiaodong/ZSQD whole-degree Celsius history.",
        "wu_location": "ZSQD:9:CN",
        "wu_api_key":  WU_API_KEY,
        "lat": 36.3619, "lon": 120.0881,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZSQD.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZSQD.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=ZSQD&format=json",
        "alert_thresholds": [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5],
        "polymarket_city": "qingdao",
        "wind_south_range": (120, 220),
        "wind_west_range":  (240, 320),
        "wind_cold_range":  (330, 80),
        "uhi_correction":   0.4,
        "shadow_note":      "Qingdao/ZSQD onboarded from live Polymarket topology; Telegram trade alerts remain gated.",
        "volatility_note": "YELLOW SEA WINDOW: Qingdao/ZSQD is marine-limited; cloud ceiling, humidity, and sea breeze can cap upper buckets quickly.",
    },
    "ZGSZ": {
        "name":       "Shenzhen / Bao'an 🇨🇳",
        "cmd":        "szx",
        "source":     "Weather Underground (ZGSZ)",
        "source_url": "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
        "resolution_note": "🟡 Shadow-only: Polymarket Shenzhen resolves on WU Shenzhen Bao'an/ZGSZ whole-degree Celsius history.",
        "wu_location": "ZGSZ:9:CN",
        "wu_api_key":  WU_API_KEY,
        "lat": 22.6393, "lon": 113.8107,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZGSZ.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZGSZ.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=ZGSZ&format=json",
        "alert_thresholds": [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5, 36.5],
        "polymarket_city": "shenzhen",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (135, 225),
        "wind_west_range":  (240, 310),
        "wind_cold_range":  (300, 60),
        "uhi_correction":   0.6,
        "shadow_mode":      True,
        "shadow_note":      "Shenzhen/ZGSZ is onboarded for Pearl River Delta source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "PEARL RIVER DELTA: Shenzhen/ZGSZ can diverge from Hong Kong/HKO via sea-breeze timing, cloud/rain bands, and airport-vs-urban source differences.",
    },
    "ZGGG": {
        "name":       "Guangzhou / Baiyun 🇨🇳",
        "cmd":        "can",
        "source":     "Weather Underground (ZGGG)",
        "source_url": "https://www.wunderground.com/history/daily/cn/guangzhou/ZGGG",
        "resolution_note": "🟡 Shadow-only: Polymarket Guangzhou resolves on WU Guangzhou Baiyun/ZGGG whole-degree Celsius history.",
        "wu_location": "ZGGG:9:CN",
        "wu_api_key":  WU_API_KEY,
        "lat": 23.3924, "lon": 113.2988,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZGGG.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZGGG.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=ZGGG&format=json",
        "alert_thresholds": [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5, 36.5, 37.5, 38.5, 39.5, 40.5],
        "polymarket_city": "guangzhou",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range":  (240, 320),
        "wind_cold_range":  (315, 90),
        "uhi_correction":   0.7,
        "shadow_mode":      True,
        "shadow_note":      "Guangzhou/ZGGG is onboarded from live Polymarket topology; Telegram trade alerts remain gated.",
        "volatility_note": "PEARL RIVER DELTA: Guangzhou/ZGGG is sensitive to humid heating, cloud breaks, sea-breeze penetration, and convective outflow.",
    },
    "ZUUU": {
        "name":       "Chengdu / Shuangliu 🇨🇳",
        "cmd":        "ctu",
        "source":     "Weather Underground (ZUUU)",
        "source_url": "https://www.wunderground.com/history/daily/cn/chengdu/ZUUU",
        "resolution_note": "🟡 Shadow-only: Polymarket Chengdu resolves on WU Chengdu Shuangliu/ZUUU whole-degree Celsius history.",
        "wu_location": "ZUUU:9:CN",
        "wu_api_key":  WU_API_KEY,
        "lat": 30.5785, "lon": 103.9471,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZUUU.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZUUU.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=ZUUU&format=json",
        "alert_thresholds": [24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5, 36.5, 37.5],
        "polymarket_city": "chengdu",
        "nearby_radius_deg": 1.0,
        "wind_south_range": (135, 225),
        "wind_west_range":  (240, 310),
        "wind_cold_range":  (300, 60),
        "uhi_correction":   0.7,
        "shadow_mode":      True,
        "shadow_note":      "Chengdu/ZUUU is onboarded from Operator Lesson as a Sichuan Basin volatility city; Telegram trade alerts remain gated.",
        "volatility_note": "SICHUAN BASIN: ZUUU can swing between 29-33C on cloud breaks, moist southwesterly flow, basin heat trapping, and late convective development.",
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
    "RKSI": {
        "name":       "Seoul 🇰🇷",
        "cmd":        "seo",
        "source":     "Weather Underground (RKSI)",
        "source_url": "https://www.wunderground.com/history/daily/kr/seoul/RKSI",
        "resolution_note": "🟡 Shadow-only: собираем Seoul/RKSI, решения и алерты не усиливаем до проверки",
        "wu_location": "RKSI:9:KR",
        "wu_api_key":  WU_API_KEY,
        "lat": 37.4691, "lon": 126.4505,
        "tz": "Asia/Seoul",
        "utc_offset": 9,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/RKSI.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/RKSI.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=RKSI&format=json",
        "alert_thresholds": [10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5],
        "polymarket_city": "seoul",
        "wind_south_range": (135, 225),
        "wind_west_range":  (240, 310),
        "wind_cold_range":  (300, 60),
        "uhi_correction":   0.7,
        "shadow_mode":      True,
        "shadow_note":      "Seoul is collected for learning only; Telegram trade alerts remain gated.",
    },
    "RKPK": {
        "name":       "Busan 🇰🇷",
        "cmd":        "bus",
        "source":     "Weather Underground (RKPK)",
        "source_url": "https://www.wunderground.com/history/daily/kr/busan/RKPK",
        "resolution_note": "🟡 Shadow-only: собираем Busan/RKPK, решения и алерты не усиливаем до проверки",
        "wu_location": "RKPK:9:KR",
        "wu_api_key":  WU_API_KEY,
        "lat": 35.1795, "lon": 128.9382,
        "tz": "Asia/Seoul",
        "utc_offset": 9,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/RKPK.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/RKPK.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=RKPK&format=json",
        "alert_thresholds": [10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5],
        "polymarket_city": "busan",
        "nearby_radius_deg": 1.0,
        "wind_south_range": (135, 225),
        "wind_west_range":  (240, 310),
        "wind_cold_range":  (300, 60),
        "uhi_correction":   0.5,
        "shadow_mode":      True,
        "shadow_note":      "Busan/RKPK is a coastal airport onboarding city; Telegram trade alerts remain gated.",
        "volatility_note": "МОРСКОЙ РЕЖИМ: Gimhae/RKPK может быстро упираться в бриз, облака и влажную морскую массу.",
    },
    "HKO": {
        "name":       "Hong Kong 🇭🇰",
        "cmd":        "hko",
        "source":     "Hong Kong Observatory Daily Extract",
        "source_url": "https://www.weather.gov.hk/en/cis/climat.htm",
        "resolution_note": "🟡 Shadow-only: Polymarket resolves Hong Kong on HKO Daily Extract Absolute Daily Max; VHHH/HKA is support only.",
        "settlement_daily_id": "HKO",
        "support_hourly_icao": "VHHH",
        "support_airport": "VHHH",
        "lat": 22.3022, "lon": 114.1742,
        "tz": "Asia/Hong_Kong",
        "utc_offset": 8,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/VHHH.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/VHHH.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=VHHH&format=json",
        "alert_thresholds": [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5],
        "polymarket_city": "hong-kong",
        "nearby_radius_deg": 0.7,
        "wind_south_range": (135, 225),
        "wind_west_range":  (240, 310),
        "wind_cold_range":  (300, 60),
        "uhi_correction":   1.2,
        "shadow_mode":      True,
        "shadow_note":      "Hong Kong/HKO is onboarded for source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "HKO URBAN SOURCE: settlement is urban Observatory Daily Extract; VHHH/HKA airport readings can diverge and must stay support-only.",
    },
    "RCSS": {
        "name":       "Taipei / Songshan 🇹🇼",
        "cmd":        "tpe",
        "source":     "Weather Underground (RCSS)",
        "source_url": "https://www.wunderground.com/history/daily/tw/taipei/RCSS",
        "resolution_note": "🟡 Shadow-only: Polymarket Taipei resolves on WU Taipei Songshan Airport/RCSS whole-degree Celsius history.",
        "wu_location": "RCSS:9:TW",
        "wu_api_key":  WU_API_KEY,
        "lat": 25.0697, "lon": 121.5525,
        "tz": "Asia/Taipei",
        "utc_offset": 8,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/RCSS.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/RCSS.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=RCSS&format=json",
        "alert_thresholds": [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5, 36.5, 37.5, 38.5, 39.5, 40.5],
        "polymarket_city": "taipei",
        "nearby_radius_deg": 0.6,
        "wind_south_range": (135, 225),
        "wind_west_range":  (240, 310),
        "wind_cold_range":  (300, 60),
        "uhi_correction":   0.8,
        "shadow_mode":      True,
        "shadow_note":      "Taipei/RCSS is onboarded for Taiwan source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "TAIPEI BASIN WINDOW: Songshan/RCSS can heat sharply under subtropical ridge, urban basin effects, weak mixing, and delayed convective cloud.",
    },
    "KLGA": {
        "name":       "NYC / LaGuardia 🇺🇸",
        "cmd":        "nyc",
        "source":     "Weather Underground (KLGA)",
        "source_url": "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
        "resolution_note": "🟡 Shadow-only: Polymarket NYC resolves on WU LaGuardia/KLGA whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KLGA:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 40.7769, "lon": -73.8740,
        "tz": "America/New_York",
        "utc_offset": -4,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KLGA.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KLGA.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KLGA&format=json",
        "alert_thresholds": [-5.5, -4.5, -3.5, -2.5, -1.5, -0.5, 0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5],
        "polymarket_city": "nyc",
        "nearby_radius_deg": 0.6,
        "wind_south_range": (140, 230),
        "wind_west_range":  (240, 320),
        "wind_cold_range":  (290, 70),
        "uhi_correction":   0.8,
        "shadow_mode":      True,
        "shadow_note":      "NYC/KLGA is onboarded for Americas-window source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "NYC WINDOW: evening/night Kyiv coverage; KLGA sea-breeze, Hudson/East River flow, and urban heat can move late-day buckets.",
    },
    "KLAX": {
        "name":       "Los Angeles / LAX 🇺🇸",
        "cmd":        "la",
        "source":     "Weather Underground (KLAX)",
        "source_url": "https://www.wunderground.com/history/daily/us/ca/los-angeles/KLAX",
        "resolution_note": "🟡 Shadow-only: Polymarket Los Angeles resolves on WU Los Angeles International/KLAX whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KLAX:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 33.9425, "lon": -118.4081,
        "tz": "America/Los_Angeles",
        "utc_offset": -7,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KLAX.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KLAX.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KLAX&format=json",
        "alert_thresholds": [-0.5, 0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5, 36.5, 37.5, 38.5, 39.5, 40.5],
        "polymarket_city": "los-angeles",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (135, 225),
        "wind_west_range":  (230, 310),
        "wind_cold_range":  (240, 330),
        "uhi_correction":   0.3,
        "shadow_mode":      True,
        "shadow_note":      "Los Angeles/KLAX is onboarded for late-night Kyiv source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "PACIFIC NIGHT WINDOW: LA/KLAX is driven by marine layer, onshore flow, clearing timing, and basin-valley heat divergence.",
    },
    "KSEA": {
        "name":       "Seattle / Sea-Tac 🇺🇸",
        "cmd":        "sea",
        "source":     "Weather Underground (KSEA)",
        "source_url": "https://www.wunderground.com/history/daily/us/wa/seatac/KSEA",
        "resolution_note": "🟡 Shadow-only: Polymarket Seattle resolves on WU Seattle-Tacoma/KSEA whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KSEA:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 47.4502, "lon": -122.3088,
        "tz": "America/Los_Angeles",
        "utc_offset": -7,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KSEA.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KSEA.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KSEA&format=json",
        "alert_thresholds": [-10.5, -9.5, -8.5, -7.5, -6.5, -5.5, -4.5, -3.5, -2.5, -1.5, -0.5, 0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5],
        "polymarket_city": "seattle",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (135, 225),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (220, 330),
        "uhi_correction":   0.2,
        "shadow_mode":      True,
        "shadow_note":      "Seattle/KSEA is onboarded for Pacific night-window source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "PACIFIC NIGHT WINDOW: Seattle/KSEA is driven by marine push, low clouds, rain timing, and Puget Sound convergence.",
    },
    "KAUS": {
        "name":       "Austin / Bergstrom 🇺🇸",
        "cmd":        "aus",
        "source":     "Weather Underground (KAUS)",
        "source_url": "https://www.wunderground.com/history/daily/us/tx/austin/KAUS",
        "resolution_note": "🟡 Shadow-only: Polymarket Austin resolves on WU Austin-Bergstrom/KAUS whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KAUS:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 30.1945, "lon": -97.6699,
        "tz": "America/Chicago",
        "utc_offset": -5,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KAUS.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KAUS.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KAUS&format=json",
        "alert_thresholds": [45.5, 47.5, 49.5, 51.5, 53.5, 55.5, 57.5, 59.5, 61.5, 63.5, 65.5, 67.5, 69.5, 71.5, 73.5, 75.5, 77.5, 79.5, 81.5, 83.5, 85.5, 87.5, 89.5, 91.5, 93.5, 95.5, 97.5, 99.5],
        "polymarket_city": "austin",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (140, 230),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (300, 60),
        "uhi_correction":   0.4,
        "shadow_mode":      True,
        "shadow_note":      "Austin/KAUS is onboarded for Central-US night-window source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "CENTRAL TEXAS WINDOW: Austin/KAUS is driven by dryline/cloud timing, southerly Gulf return flow, and convective outflow boundaries.",
    },
    "KDAL": {
        "name":       "Dallas / Love Field 🇺🇸",
        "cmd":        "dal",
        "source":     "Weather Underground (KDAL)",
        "source_url": "https://www.wunderground.com/history/daily/us/tx/dallas/KDAL",
        "resolution_note": "🟡 Shadow-only: Polymarket Dallas resolves on WU Dallas Love Field/KDAL whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KDAL:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 32.8471, "lon": -96.8518,
        "tz": "America/Chicago",
        "utc_offset": -5,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KDAL.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KDAL.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KDAL&format=json",
        "alert_thresholds": [45.5, 47.5, 49.5, 51.5, 53.5, 55.5, 57.5, 59.5, 61.5, 63.5, 65.5, 67.5, 69.5, 71.5, 73.5, 75.5, 77.5, 79.5, 81.5, 83.5, 85.5, 87.5, 89.5, 91.5, 93.5, 95.5, 97.5, 99.5],
        "polymarket_city": "dallas",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (140, 230),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (300, 70),
        "uhi_correction":   0.5,
        "shadow_mode":      True,
        "shadow_note":      "Dallas/KDAL is onboarded for Central-US night-window source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "NORTH TEXAS WINDOW: Dallas/KDAL is driven by dryline position, Gulf moisture, cloud debris, and thunderstorm/outflow timing.",
    },
    "KATL": {
        "name":       "Atlanta / Hartsfield-Jackson 🇺🇸",
        "cmd":        "atl",
        "source":     "Weather Underground (KATL)",
        "source_url": "https://www.wunderground.com/history/daily/us/ga/atlanta/KATL",
        "resolution_note": "🟡 Shadow-only: Polymarket Atlanta resolves on WU Atlanta Hartsfield-Jackson/KATL whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KATL:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 33.6407, "lon": -84.4277,
        "tz": "America/New_York",
        "utc_offset": -4,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KATL.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KATL.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KATL&format=json",
        "alert_thresholds": [45.5, 47.5, 49.5, 51.5, 53.5, 55.5, 57.5, 59.5, 61.5, 63.5, 65.5, 67.5, 69.5, 71.5, 73.5, 75.5, 77.5, 79.5, 81.5, 83.5, 85.5, 87.5, 89.5, 91.5, 93.5, 95.5, 97.5, 99.5],
        "polymarket_city": "atlanta",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (135, 225),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (300, 70),
        "uhi_correction":   0.5,
        "shadow_mode":      True,
        "shadow_note":      "Atlanta/KATL is onboarded for Southeast-US shadow learning only; Telegram trade alerts remain gated.",
        "volatility_note": "SOUTHEAST US WINDOW: Atlanta/KATL is driven by humid Gulf flow, cloud debris, convective outflow, and storm-timing caps.",
    },
    "KHOU": {
        "name":       "Houston / Hobby 🇺🇸",
        "cmd":        "hou",
        "source":     "Weather Underground (KHOU)",
        "source_url": "https://www.wunderground.com/history/daily/us/tx/houston/KHOU",
        "resolution_note": "🟡 Shadow-only: Polymarket Houston resolves on WU Houston Hobby/KHOU whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KHOU:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 29.6454, "lon": -95.2789,
        "tz": "America/Chicago",
        "utc_offset": -5,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KHOU.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KHOU.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KHOU&format=json",
        "alert_thresholds": [45.5, 47.5, 49.5, 51.5, 53.5, 55.5, 57.5, 59.5, 61.5, 63.5, 65.5, 67.5, 69.5, 71.5, 73.5, 75.5, 77.5, 79.5, 81.5, 83.5, 85.5, 87.5, 89.5, 91.5, 93.5, 95.5, 97.5, 99.5],
        "polymarket_city": "houston",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (135, 225),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (300, 70),
        "uhi_correction":   0.4,
        "shadow_mode":      True,
        "shadow_note":      "Houston/KHOU is onboarded for Gulf-shadow range-bucket learning only; Telegram trade alerts remain gated.",
        "volatility_note": "GULF COAST WINDOW: Houston/KHOU is driven by humid Gulf flow, sea-breeze timing, low clouds, and convective outflow boundaries.",
    },
    "KORD": {
        "name":       "Chicago / O'Hare 🇺🇸",
        "cmd":        "chi",
        "source":     "Weather Underground (KORD)",
        "source_url": "https://www.wunderground.com/history/daily/us/il/chicago/KORD",
        "resolution_note": "🟡 Shadow-only: Polymarket Chicago resolves on WU Chicago O'Hare/KORD whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KORD:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 41.9742, "lon": -87.9073,
        "tz": "America/Chicago",
        "utc_offset": -5,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KORD.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KORD.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KORD&format=json",
        "alert_thresholds": [35.5, 37.5, 39.5, 41.5, 43.5, 45.5, 47.5, 49.5, 51.5, 53.5, 55.5, 57.5, 59.5, 61.5, 63.5, 65.5, 67.5, 69.5, 71.5, 73.5, 75.5, 77.5, 79.5, 81.5, 83.5, 85.5, 87.5, 89.5, 91.5, 93.5],
        "polymarket_city": "chicago",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (140, 230),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (300, 70),
        "uhi_correction":   0.3,
        "shadow_mode":      True,
        "shadow_note":      "Chicago/KORD is onboarded for Midwest/lake-breeze shadow learning only; Telegram trade alerts remain gated.",
        "volatility_note": "MIDWEST LAKE WINDOW: Chicago/KORD can be capped by Lake Michigan flow, cloud decks, frontal timing, and late warm-sector breaks.",
    },
    "KMIA": {
        "name":       "Miami / International 🇺🇸",
        "cmd":        "mia",
        "source":     "Weather Underground (KMIA)",
        "source_url": "https://www.wunderground.com/history/daily/us/fl/miami/KMIA",
        "resolution_note": "🟡 Shadow-only: Polymarket Miami resolves on WU Miami International/KMIA whole-degree Fahrenheit history.",
        "market_temperature_unit": "F",
        "wu_location": "KMIA:9:US",
        "wu_api_key":  WU_API_KEY,
        "lat": 25.7959, "lon": -80.2870,
        "tz": "America/New_York",
        "utc_offset": -4,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KMIA.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KMIA.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=KMIA&format=json",
        "alert_thresholds": [65.5, 67.5, 69.5, 71.5, 73.5, 75.5, 77.5, 79.5, 81.5, 83.5, 85.5, 87.5, 89.5, 91.5, 93.5, 95.5, 97.5],
        "polymarket_city": "miami",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (135, 225),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (300, 70),
        "uhi_correction":   0.3,
        "shadow_mode":      True,
        "shadow_note":      "Miami/KMIA is onboarded for tropical marine range-bucket learning only; Telegram trade alerts remain gated.",
        "volatility_note": "TROPICAL MARINE WINDOW: Miami/KMIA is capped by sea breeze, showers, high humidity, cloud timing, and late-day storm outflows.",
    },
    "LIMC": {
        "name":       "Milan / Malpensa 🇮🇹",
        "cmd":        "mil",
        "source":     "Weather Underground (LIMC)",
        "source_url": "https://www.wunderground.com/history/daily/it/milan/LIMC",
        "resolution_note": "🟡 Shadow-only: recent Polymarket Milan pages point to Malpensa/LIMC, but older source hints mention Linate/LIML; keep source-conflict review before trading.",
        "wu_location": "LIMC:9:IT",
        "wu_api_key":  WU_API_KEY,
        "lat": 45.6306, "lon": 8.7281,
        "tz": "Europe/Rome",
        "utc_offset": 2,
        "peak_local": 15,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/LIMC.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/LIMC.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=LIMC&format=json",
        "alert_thresholds": [-5.5, -4.5, -3.5, -2.5, -1.5, -0.5, 0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5, 36.5, 37.5, 38.5, 39.5, 40.5],
        "polymarket_city": "milan",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range":  (230, 315),
        "wind_cold_range":  (315, 90),
        "uhi_correction":   0.2,
        "shadow_mode":      True,
        "shadow_note":      "Milan/LIMC is onboarded for Europe-day source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "PO VALLEY WINDOW: Milan/Malpensa is driven by Alpine foehn, low-cloud/fog burnoff, thunderstorms, and airport-vs-city gradients.",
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
    "LFPB": {
        "name":       "Paris 🇫🇷",
        "cmd":        "par",
        "source":     "Weather Underground (LFPB)",
        "source_url": "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB",
        "resolution_note": "✅ Источник резолюции: финализированный Weather Underground daily history / LFPB Paris-Le Bourget",
        "wu_location": "LFPB:9:FR",
        "wu_api_key":  WU_API_KEY,
        "lat": 48.9694, "lon": 2.4414,
        "tz": "Europe/Paris",
        "utc_offset": 2,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/LFPB.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/LFPB.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=LFPB&format=json",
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
    "NZWN": {
        "name":       "Wellington 🇳🇿",
        "cmd":        "wel",
        "source":     "Weather Underground (NZWN)",
        "source_url": "https://www.wunderground.com/history/daily/nz/wellington/NZWN",
        "resolution_note": "🟡 Shadow-only: собираем Wellington/NZWN, nearby и live evidence до отдельного readiness/passport.",
        "wu_location": "NZWN:9:NZ",
        "wu_api_key":  WU_API_KEY,
        "lat": -41.3272, "lon": 174.8053,
        "tz": "Pacific/Auckland",
        "utc_offset": 12,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/NZWN.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/NZWN.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=NZWN&format=json",
        "alert_thresholds": [8.5, 9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5],
        "polymarket_city": "wellington",
        "wind_south_range": (135, 225),
        "wind_west_range":  (225, 315),
        "wind_cold_range":  (170, 260),
        "uhi_correction":   0.2,
        "nearby_radius_deg": 2.0,
        "shadow_mode":      True,
        "shadow_note":      "Wellington/NZWN is onboarded for nearby/source learning only; Telegram trade alerts remain gated.",
        "volatility_note": "МОРСКОЙ И ВЕТРОВОЙ РЕЖИМ: Wellington/NZWN чувствителен к Cook Strait, облачности и резким сменам ветра.",
    },
    "WSSS": {
        "name":       "Singapore 🇸🇬",
        "cmd":        "sin",
        "source":     "Weather Underground (WSSS)",
        "source_url": "https://www.wunderground.com/history/daily/sg/singapore/WSSS",
        "resolution_note": "🟡 Shadow-only: Singapore/WSSS onboarded for equatorial convection and humidity-cap learning; trade alerts remain gated.",
        "wu_location": "WSSS:9:SG",
        "wu_api_key":  WU_API_KEY,
        "lat": 1.3644, "lon": 103.9915,
        "tz": "Asia/Singapore",
        "utc_offset": 8,
        "peak_local": 14,
        "metar_url":  "https://tgftp.nws.noaa.gov/data/observations/metar/stations/WSSS.TXT",
        "taf_url":    "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/WSSS.TXT",
        "avwx_url":   "https://aviationweather.gov/api/data/metar?ids=WSSS&format=json",
        "alert_thresholds": [24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5],
        "polymarket_city": "singapore",
        "nearby_radius_deg": 0.6,
        "wind_south_range": (120, 220),
        "wind_west_range":  (230, 310),
        "wind_cold_range":  (300, 80),
        "uhi_correction":   0.7,
        "shadow_mode":      True,
        "shadow_note":      "Singapore/WSSS is onboarded as shadow/watch only until tropical closeout behavior is proven.",
        "volatility_note": "EQUATORIAL WINDOW: Singapore/WSSS is cloud/rain/outflow limited; short sunny gaps can create fast repricing.",
    },
    "KBKF": {
        "name": "Denver 🇺🇸",
        "cmd": "den",
        "source": "Weather Underground (KBKF)",
        "source_url": "https://www.wunderground.com/history/daily/us/co/aurora/KBKF",
        "resolution_note": "🟡 Shadow-only: Polymarket Denver resolves on WU Buckley Space Force Base/KBKF whole-degree Fahrenheit history.",
        "wu_location": "KBKF:9:US",
        "wu_api_key": WU_API_KEY,
        "lat": 39.7017, "lon": -104.7517,
        "tz": "America/Denver",
        "utc_offset": -6,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KBKF.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KBKF.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=KBKF&format=json",
        "alert_thresholds": [30.5, 35.5, 40.5, 45.5, 50.5, 55.5, 60.5, 65.5, 70.5, 75.5, 80.5, 85.5, 90.5, 95.5, 100.5],
        "polymarket_city": "denver",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (135, 225),
        "wind_west_range": (240, 330),
        "wind_cold_range": (300, 60),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": "Denver/KBKF is shadow/watch only until Buckley closeout behavior is proven.",
        "volatility_note": "HIGH-PLAINS WINDOW: Denver/KBKF can reprice on downslope warming, dry air, cloud timing, and storm outflow.",
    },
    "MPMG": {
        "name": "Panama City / Albrook 🇵🇦",
        "cmd": "pty",
        "source": "Weather Underground (MPMG)",
        "source_url": "https://www.wunderground.com/history/daily/pa/panama-city/MPMG",
        "resolution_note": (
            "🟡 Shadow-only exact whole-degree Celsius settlement station: Panama City resolves on "
            "MPMG/Albrook. MPTO/Tocumen is nearby context and is never interchangeable."
        ),
        "wu_location": "MPMG:9:PA",
        "wu_api_key": WU_API_KEY,
        "lat": 8.9733, "lon": -79.5556,
        "tz": "America/Panama",
        "utc_offset": -5,
        "peak_local": 14,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/MPMG.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/MPMG.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=MPMG&format=json",
        "alert_thresholds": [24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5],
        "polymarket_city": "panama-city",
        "nearby_radius_deg": 0.6,
        "nearby_reference_stations": ("MPTO",),
        "not_interchangeable_with": "MPTO",
        "wind_south_range": (120, 220),
        "wind_west_range": (230, 310),
        "wind_cold_range": (300, 80),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": (
            "Panama City/MPMG is collected in paper/shadow only until exact-source "
            "forward closeouts and executable books are proven."
        ),
        "volatility_note": (
            "TROPICAL CONVECTION WINDOW: cloud breaks, sea-breeze convergence, rain, "
            "and outflow can abruptly stop or restart heating."
        ),
    },
    "MMMX": {
        "name": "Mexico City 🇲🇽",
        "cmd": "mex",
        "source": "Weather Underground (MMMX)",
        "source_url": "https://www.wunderground.com/history/daily/mx/mexico-city/MMMX",
        "resolution_note": "🟡 Shadow-only: Mexico City/MMMX onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "MMMX:9:MX",
        "wu_api_key": WU_API_KEY,
        "lat": 19.4363, "lon": -99.0721,
        "tz": "America/Mexico_City",
        "utc_offset": -6,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/MMMX.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/MMMX.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=MMMX&format=json",
        "alert_thresholds": [10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5, 20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5],
        "polymarket_city": "mexico-city",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (300, 70),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Mexico City/MMMX is shadow/watch only until high-altitude basin source behavior is proven.",
        "volatility_note": "HIGH-BASIN WINDOW: Mexico City/MMMX depends on altitude, haze, cloud breaks, and afternoon convection.",
    },
    "ZBAA": {
        "name": "Beijing 🇨🇳",
        "cmd": "bjs",
        "source": "Weather Underground (ZBAA)",
        "source_url": "https://www.wunderground.com/history/daily/cn/beijing/ZBAA",
        "resolution_note": "🟡 Shadow-only: Beijing/ZBAA onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "ZBAA:9:CN",
        "wu_api_key": WU_API_KEY,
        "lat": 40.0799, "lon": 116.6031,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZBAA.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZBAA.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=ZBAA&format=json",
        "alert_thresholds": [-10.5, -5.5, -0.5, 4.5, 9.5, 14.5, 19.5, 24.5, 29.5, 34.5, 39.5],
        "polymarket_city": "beijing",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 330),
        "wind_cold_range": (315, 90),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Beijing/ZBAA is shadow/watch only until source and settlement behavior are proven.",
        "volatility_note": "NORTH-CHINA WINDOW: Beijing/ZBAA is sensitive to dry downslope flow, haze, fronts, and late cloud breaks.",
    },
    "ZSJN": {
        "name": "Jinan / Yaoqiang 🇨🇳",
        "cmd": "tna",
        "source": "Weather Underground (ZSJN)",
        "source_url": "https://www.wunderground.com/history/daily/cn/jinan/ZSJN",
        "resolution_note": "🟡 Shadow-only: exact Polymarket event contract uses WU Jinan Yaoqiang/ZSJN; model and trade alerts remain gated.",
        "wu_location": "ZSJN:9:CN",
        "wu_api_key": WU_API_KEY,
        "lat": 36.856, "lon": 117.206,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZSJN.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZSJN.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=ZSJN&format=json",
        "alert_thresholds": [4.5, 9.5, 14.5, 19.5, 24.5, 29.5, 34.5, 39.5, 44.5],
        "polymarket_city": "jinan",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (315, 90),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": "Jinan/ZSJN source and station identity only; no calibrated paper admission is implied.",
        "volatility_note": "NORTH-CHINA WINDOW: heating can change with haze, fronts, cloud breaks, and dry continental flow.",
    },
    "ZHCC": {
        "name": "Zhengzhou / Xinzheng 🇨🇳",
        "cmd": "cgo",
        "source": "NOAA / weather.gov",
        "source_url": "https://www.weather.gov/wrh/timeseries?site=ZHCC",
        "resolution_note": "🟡 Shadow-only: exact Polymarket event contract uses NOAA/WRH Temp for ZHCC; model and trade alerts remain gated.",
        "lat": 34.520, "lon": 113.834,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZHCC.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZHCC.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=ZHCC&format=json",
        "alert_thresholds": [4.5, 9.5, 14.5, 19.5, 24.5, 29.5, 34.5, 39.5, 44.5],
        "polymarket_city": "zhengzhou",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (315, 90),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": "Zhengzhou/ZHCC source and station identity only; no calibrated paper admission is implied.",
        "volatility_note": "NORTH-CHINA WINDOW: heating can change with haze, fronts, cloud breaks, and dry continental flow.",
    },
    "SAEZ": {
        "name": "Buenos Aires 🇦🇷",
        "cmd": "bue",
        "source": "Weather Underground (SAEZ)",
        "source_url": "https://www.wunderground.com/history/daily/ar/buenos-aires/SAEZ",
        "resolution_note": "🟡 Shadow-only: Buenos Aires/SAEZ onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "SAEZ:9:AR",
        "wu_api_key": WU_API_KEY,
        "lat": -34.8222, "lon": -58.5358,
        "tz": "America/Argentina/Buenos_Aires",
        "utc_offset": -3,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/SAEZ.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/SAEZ.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=SAEZ&format=json",
        "alert_thresholds": [5.5, 10.5, 15.5, 20.5, 25.5, 30.5, 35.5, 40.5],
        "polymarket_city": "buenos-aires",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 330),
        "wind_cold_range": (150, 260),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": "Buenos Aires/SAEZ is shadow/watch only until Pampas wind-shift closeout behavior is proven.",
        "volatility_note": "PAMPAS WINDOW: Buenos Aires/SAEZ can swing on northerly warmth, southerly change timing, humidity, and river breeze.",
    },
    "WMKK": {
        "name": "Kuala Lumpur 🇲🇾",
        "cmd": "kul",
        "source": "Weather Underground (WMKK)",
        "source_url": "https://www.wunderground.com/history/daily/my/kuala-lumpur/WMKK",
        "resolution_note": "🟡 Shadow-only: Kuala Lumpur/WMKK onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "WMKK:9:MY",
        "wu_api_key": WU_API_KEY,
        "lat": 2.7456, "lon": 101.7099,
        "tz": "Asia/Kuala_Lumpur",
        "utc_offset": 8,
        "peak_local": 14,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/WMKK.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/WMKK.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=WMKK&format=json",
        "alert_thresholds": [24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5],
        "polymarket_city": "kuala-lumpur",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range": (230, 310),
        "wind_cold_range": (300, 80),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": "Kuala Lumpur/WMKK is shadow/watch only until tropical convection closeout behavior is proven.",
        "volatility_note": "EQUATORIAL WINDOW: Kuala Lumpur/WMKK is driven by humidity caps, cloud bursts, storm outflow, and short sunny breaks.",
    },
    "RPLL": {
        "name": "Manila 🇵🇭",
        "cmd": "mnl",
        "source": "Weather Underground (RPLL)",
        "source_url": "https://www.wunderground.com/history/daily/ph/manila/RPLL",
        "resolution_note": "🟡 Shadow-only: Manila/RPLL onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "RPLL:9:PH",
        "wu_api_key": WU_API_KEY,
        "lat": 14.5086, "lon": 121.0194,
        "tz": "Asia/Manila",
        "utc_offset": 8,
        "peak_local": 14,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/RPLL.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/RPLL.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=RPLL&format=json",
        "alert_thresholds": [24.5, 25.5, 26.5, 27.5, 28.5, 29.5, 30.5, 31.5, 32.5, 33.5, 34.5, 35.5],
        "polymarket_city": "manila",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range": (230, 310),
        "wind_cold_range": (300, 80),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Manila/RPLL is shadow/watch only until tropical source and settlement behavior are proven.",
        "volatility_note": "TROPICAL URBAN WINDOW: Manila/RPLL can move on cloud timing, bay breeze, monsoon flow, and storm outflow.",
    },
    "OEJN": {
        "name": "Jeddah 🇸🇦",
        "cmd": "jed",
        "source": "Weather Underground (OEJN)",
        "source_url": "https://www.wunderground.com/history/daily/sa/jeddah/OEJN",
        "resolution_note": "🟡 Shadow-only: Jeddah/OEJN onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "OEJN:9:SA",
        "wu_api_key": WU_API_KEY,
        "lat": 21.6796, "lon": 39.1565,
        "tz": "Asia/Riyadh",
        "utc_offset": 3,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/OEJN.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/OEJN.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=OEJN&format=json",
        "alert_thresholds": [24.5, 29.5, 34.5, 39.5, 44.5, 49.5],
        "polymarket_city": "jeddah",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (300, 60),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Jeddah/OEJN is shadow/watch only until Red Sea heat and humidity behavior are proven.",
        "volatility_note": "RED-SEA WINDOW: Jeddah/OEJN is hot but humidity/sea breeze can cap or delay the peak.",
    },
    "VILK": {
        "name": "Lucknow 🇮🇳",
        "cmd": "lko",
        "source": "Weather Underground (VILK)",
        "source_url": "https://www.wunderground.com/history/daily/in/lucknow/VILK",
        "resolution_note": "🟡 Shadow-only: Lucknow/VILK onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "VILK:9:IN",
        "wu_api_key": WU_API_KEY,
        "lat": 26.7606, "lon": 80.8893,
        "tz": "Asia/Kolkata",
        "utc_offset": 5.5,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/VILK.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/VILK.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=VILK&format=json",
        "alert_thresholds": [24.5, 29.5, 34.5, 39.5, 44.5, 49.5],
        "polymarket_city": "lucknow",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (300, 80),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Lucknow/VILK is shadow/watch only until pre-monsoon heat closeout behavior is proven.",
        "volatility_note": "NORTH-INDIA HEAT WINDOW: Lucknow/VILK is driven by dry heat, haze, humidity arrival, and thunderstorm outflow.",
    },
    "ZHHH": {
        "name": "Wuhan 🇨🇳",
        "cmd": "wuh",
        "source": "Weather Underground (ZHHH)",
        "source_url": "https://www.wunderground.com/history/daily/cn/wuhan/ZHHH",
        "resolution_note": "🟡 Shadow-only: Wuhan/ZHHH onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "ZHHH:9:CN",
        "wu_api_key": WU_API_KEY,
        "lat": 30.7838, "lon": 114.2081,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZHHH.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZHHH.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=ZHHH&format=json",
        "alert_thresholds": [4.5, 9.5, 14.5, 19.5, 24.5, 29.5, 34.5, 39.5, 44.5],
        "polymarket_city": "wuhan",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (315, 90),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Wuhan/ZHHH is shadow/watch only until Yangtze basin heat behavior is proven.",
        "volatility_note": "YANGTZE BASIN WINDOW: Wuhan/ZHHH can run hot in humid basin air, then break on cloud and storm timing.",
    },
    "KSFO": {
        "name": "San Francisco 🇺🇸",
        "cmd": "sfo",
        "source": "Weather Underground (KSFO)",
        "source_url": "https://www.wunderground.com/history/daily/us/ca/san-francisco/KSFO",
        "resolution_note": "🟡 Shadow-only: San Francisco/KSFO onboarded from live Polymarket topology; trade alerts remain gated.",
        "market_temperature_unit": "F",
        "wu_location": "KSFO:9:US",
        "wu_api_key": WU_API_KEY,
        "lat": 37.6213, "lon": -122.3790,
        "tz": "America/Los_Angeles",
        "utc_offset": -7,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KSFO.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/KSFO.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=KSFO&format=json",
        "alert_thresholds": [40.5, 45.5, 50.5, 55.5, 60.5, 65.5, 70.5, 75.5, 80.5, 85.5, 90.5],
        "polymarket_city": "san-francisco",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (240, 330),
        "uhi_correction": 0.6,
        "shadow_mode": True,
        "shadow_note": "San Francisco/KSFO is shadow/watch only until marine-layer behavior is proven.",
        "volatility_note": "MARINE-LAYER WINDOW: San Francisco/KSFO is dominated by fog burnoff, sea breeze return, and airport-vs-city gradients.",
    },
    "ZUCK": {
        "name": "Chongqing 🇨🇳",
        "cmd": "ckg",
        "source": "Weather Underground (ZUCK)",
        "source_url": "https://www.wunderground.com/history/daily/cn/chongqing/ZUCK",
        "resolution_note": "🟡 Shadow-only: Chongqing/ZUCK onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "ZUCK:9:CN",
        "wu_api_key": WU_API_KEY,
        "lat": 29.7192, "lon": 106.6417,
        "tz": "Asia/Shanghai",
        "utc_offset": 8,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ZUCK.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ZUCK.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=ZUCK&format=json",
        "alert_thresholds": [4.5, 9.5, 14.5, 19.5, 24.5, 29.5, 34.5, 39.5, 44.5],
        "polymarket_city": "chongqing",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (315, 90),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Chongqing/ZUCK is shadow/watch only until basin heat behavior is proven.",
        "volatility_note": "BASIN HEAT WINDOW: Chongqing/ZUCK is a humid heat-bowl; cloud timing and outflow can change bucket odds fast.",
    },
    "SBGR": {
        "name": "Sao Paulo 🇧🇷",
        "cmd": "sao",
        "source": "Weather Underground (SBGR)",
        "source_url": "https://www.wunderground.com/history/daily/br/sao-paulo/SBGR",
        "resolution_note": "🟡 Shadow-only: Sao Paulo/SBGR onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "SBGR:9:BR",
        "wu_api_key": WU_API_KEY,
        "lat": -23.4356, "lon": -46.4731,
        "tz": "America/Sao_Paulo",
        "utc_offset": -3,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/SBGR.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/SBGR.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=SBGR&format=json",
        "alert_thresholds": [5.5, 10.5, 15.5, 20.5, 25.5, 30.5, 35.5],
        "polymarket_city": "sao-paulo",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (150, 260),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": "Sao Paulo/SBGR is shadow/watch only until plateau and storm timing behavior are proven.",
        "volatility_note": "SUBTROPICAL PLATEAU WINDOW: Sao Paulo/SBGR depends on cloud breaks, sea-breeze influence, and afternoon storm timing.",
    },
    "FACT": {
        "name": "Cape Town 🇿🇦",
        "cmd": "cpt",
        "source": "Weather Underground (FACT)",
        "source_url": "https://www.wunderground.com/history/daily/za/cape-town/FACT",
        "resolution_note": "🟡 Shadow-only: Cape Town/FACT onboarded from live Polymarket topology; trade alerts remain gated until settlement source is verified.",
        "wu_location": "FACT:9:ZA",
        "wu_api_key": WU_API_KEY,
        "lat": -33.9648, "lon": 18.6017,
        "tz": "Africa/Johannesburg",
        "utc_offset": 2,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/FACT.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/FACT.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=FACT&format=json",
        "alert_thresholds": [5.5, 10.5, 15.5, 20.5, 25.5, 30.5, 35.5, 40.5],
        "polymarket_city": "cape-town",
        "nearby_radius_deg": 0.9,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 330),
        "wind_cold_range": (180, 300),
        "uhi_correction": 0.6,
        "shadow_mode": True,
        "shadow_note": "Cape Town/FACT is shadow/watch only until sea-breeze, mountain-cloud, and source closeout behavior are proven.",
        "volatility_note": "CAPE COAST WINDOW: Cape Town/FACT can flip on sea-breeze timing, mountain cloud, dry northerly warmth, and late marine cooling.",
    },
    "OPKC": {
        "name": "Karachi 🇵🇰",
        "cmd": "khi",
        "source": "Weather Underground (OPKC)",
        "source_url": "https://www.wunderground.com/history/daily/pk/karachi/OPKC",
        "resolution_note": "🟡 Shadow-only: Karachi/OPKC onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "OPKC:9:PK",
        "wu_api_key": WU_API_KEY,
        "lat": 24.9065, "lon": 67.1608,
        "tz": "Asia/Karachi",
        "utc_offset": 5,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/OPKC.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/OPKC.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=OPKC&format=json",
        "alert_thresholds": [24.5, 29.5, 34.5, 39.5, 44.5, 49.5],
        "polymarket_city": "karachi",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (300, 80),
        "uhi_correction": 0.8,
        "shadow_mode": True,
        "shadow_note": "Karachi/OPKC is shadow/watch only until coastal desert heat behavior is proven.",
        "volatility_note": "COASTAL DESERT WINDOW: Karachi/OPKC balances hot inland flow, sea breeze, haze, and humidity timing.",
    },
    "CYYZ": {
        "name": "Toronto 🇨🇦",
        "cmd": "tor",
        "source": "Weather Underground (CYYZ)",
        "source_url": "https://www.wunderground.com/history/daily/ca/toronto/CYYZ",
        "resolution_note": "🟡 Shadow-only: Toronto/CYYZ onboarded from live Polymarket topology; trade alerts remain gated.",
        "wu_location": "CYYZ:9:CA",
        "wu_api_key": WU_API_KEY,
        "lat": 43.6777, "lon": -79.6248,
        "tz": "America/Toronto",
        "utc_offset": -4,
        "peak_local": 15,
        "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/CYYZ.TXT",
        "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/CYYZ.TXT",
        "avwx_url": "https://aviationweather.gov/api/data/metar?ids=CYYZ&format=json",
        "alert_thresholds": [25.5, 30.5, 35.5, 40.5, 45.5, 50.5, 55.5, 60.5, 65.5, 70.5, 75.5, 80.5, 85.5, 90.5, 95.5],
        "polymarket_city": "toronto",
        "nearby_radius_deg": 0.8,
        "wind_south_range": (120, 220),
        "wind_west_range": (240, 320),
        "wind_cold_range": (300, 80),
        "uhi_correction": 0.7,
        "shadow_mode": True,
        "shadow_note": "Toronto/CYYZ is shadow/watch only until Great Lakes thermal behavior is proven.",
        "volatility_note": "GREAT-LAKES WINDOW: Toronto/CYYZ is sensitive to lake breeze, fronts, cloud breaks, and airport-vs-city gradients.",
    },
}

for _station_cfg in STATIONS.values():
    _station_cfg.setdefault("timezone", _station_cfg.get("tz"))

TELEGRAM_ACTIVE_ICAOS = (
    "LLBG",  # Tel Aviv
    "LTFM",  # Istanbul
    "UUWW",  # Moscow
    "LTAC",  # Ankara: visible in bot, but market alerts stay gated below.
    "EGLC",  # London: visible in bot as guarded/watch, alerts stay gated below.
    "ZSPD",  # Shanghai
    "ZSQD",  # Qingdao: Yellow Sea marine shadow collection, no trade alerts.
    "ZGSZ",  # Shenzhen: Pearl River Delta shadow collection, no trade alerts.
    "ZGGG",  # Guangzhou: Baiyun/Pearl River Delta shadow collection, no trade alerts.
    "ZUUU",  # Chengdu: Sichuan Basin volatility shadow collection, no trade alerts.
    "RJTT",  # Tokyo
    "RKSI",  # Seoul: shadow-only onboarding, no trade alerts.
    "RKPK",  # Busan: shadow-only onboarding, no trade alerts.
    "HKO",   # Hong Kong: active local shadow collection, no trade alerts.
    "RCSS",  # Taipei: Taiwan/Songshan shadow collection, no trade alerts.
    "KLGA",  # NYC: Americas-window shadow collection, no trade alerts.
    "KLAX",  # Los Angeles: Pacific night-window shadow collection, no trade alerts.
    "KSEA",  # Seattle: Pacific night-window shadow collection, no trade alerts.
    "KAUS",  # Austin: Central-US night-window shadow collection, no trade alerts.
    "KDAL",  # Dallas: Central-US night-window shadow collection, no trade alerts.
    "KATL",  # Atlanta: Southeast-US shadow collection, no trade alerts.
    "KHOU",  # Houston: Gulf-shadow range-bucket collection, no trade alerts.
    "KORD",  # Chicago: Midwest/lake-breeze range-bucket collection, no trade alerts.
    "KMIA",  # Miami: tropical marine range-bucket collection, no trade alerts.
    "LIMC",  # Milan: Europe-day shadow collection, no trade alerts.
    "EDDM",  # Munich
    "LFPB",  # Paris / Le Bourget
    "EPWA",  # Warsaw
    "EHAM",  # Amsterdam
    "LEMD",  # Madrid
    "EFHK",  # Helsinki
    "NZWN",  # Wellington: NZ shadow collection, no trade alerts.
    "WSSS",  # Singapore: equatorial shadow collection, no trade alerts.
    "KBKF",  # Denver: Buckley settlement-source shadow collection, no trade alerts.
    "MMMX",  # Mexico City: live-topology shadow collection, no trade alerts.
    "ZBAA",  # Beijing: live-topology shadow collection, no trade alerts.
    "SAEZ",  # Buenos Aires: live-topology shadow collection, no trade alerts.
    "WMKK",  # Kuala Lumpur: live-topology shadow collection, no trade alerts.
    "RPLL",  # Manila: live-topology shadow collection, no trade alerts.
    "OEJN",  # Jeddah: live-topology shadow collection, no trade alerts.
    "VILK",  # Lucknow: live-topology shadow collection, no trade alerts.
    "ZHHH",  # Wuhan: live-topology shadow collection, no trade alerts.
    "KSFO",  # San Francisco: live-topology shadow collection, no trade alerts.
    "ZUCK",  # Chongqing: live-topology shadow collection, no trade alerts.
    "SBGR",  # Sao Paulo: live-topology shadow collection, no trade alerts.
    "FACT",  # Cape Town: live-topology shadow collection, no trade alerts.
    "OPKC",  # Karachi: live-topology shadow collection, no trade alerts.
    "CYYZ",  # Toronto: live-topology shadow collection, no trade alerts.
)
TELEGRAM_ACTIVE_ICAO_SET = frozenset(TELEGRAM_ACTIVE_ICAOS)
UI_VISIBLE_ICAOS = TELEGRAM_ACTIVE_ICAOS
TELEGRAM_ALERT_ICAOS = (
    "LLBG",  # Tel Aviv
    "LTFM",  # Istanbul
    "UUWW",  # Moscow
    "ZSPD",  # Shanghai: mature support city, NO/avoid evidence promoted to guarded live alerts.
    "RJTT",  # Tokyo: mature support city, NO/avoid evidence promoted to guarded live alerts.
    "LEMD",  # Madrid: mature support city, strongest NO/avoid evidence in support set.
    "EPWA",  # Warsaw: mature support city, guarded NO/avoid live expansion.
)
TELEGRAM_ALERT_ICAO_SET = frozenset(TELEGRAM_ALERT_ICAOS)

UI_CITY_LABELS = {
    "UUWW": "🇷🇺 Moscow",
    "LLBG": "🇮🇱 Tel Aviv",
    "LTFM": "🇹🇷 Istanbul",
    "EGLC": "🇬🇧 London",
    "ZSPD": "🇨🇳 Shanghai",
    "ZSQD": "🇨🇳 Qingdao",
    "ZGSZ": "🇨🇳 Shenzhen",
    "ZGGG": "🇨🇳 Guangzhou",
    "ZUUU": "🇨🇳 Chengdu",
    "RJTT": "🇯🇵 Tokyo",
    "RKSI": "🇰🇷 Seoul",
    "RKPK": "🇰🇷 Busan",
    "HKO": "🇭🇰 Hong Kong",
    "RCSS": "🇹🇼 Taipei",
    "KLGA": "🇺🇸 NYC",
    "KLAX": "🇺🇸 LA",
    "KSEA": "🇺🇸 Seattle",
    "KAUS": "🇺🇸 Austin",
    "KDAL": "🇺🇸 Dallas",
    "KATL": "🇺🇸 Atlanta",
    "KHOU": "🇺🇸 Houston",
    "KORD": "🇺🇸 Chicago",
    "KMIA": "🇺🇸 Miami",
    "LIMC": "🇮🇹 Milan",
    "EDDM": "🇩🇪 Munich",
    "LFPB": "🇫🇷 Paris",
    "EPWA": "🇵🇱 Warsaw",
    "EHAM": "🇳🇱 Amsterdam",
    "LEMD": "🇪🇸 Madrid",
    "LTAC": "🇹🇷 Ankara",
    "EFHK": "🇫🇮 Helsinki",
    "NZWN": "🇳🇿 Wellington",
    "WSSS": "🇸🇬 Singapore",
    "KBKF": "🇺🇸 Denver",
    "MPMG": "🇵🇦 Panama City",
    "MMMX": "🇲🇽 Mexico City",
    "ZBAA": "🇨🇳 Beijing",
    "ZSJN": "🇨🇳 Jinan",
    "ZHCC": "🇨🇳 Zhengzhou",
    "SAEZ": "🇦🇷 Buenos Aires",
    "WMKK": "🇲🇾 Kuala Lumpur",
    "RPLL": "🇵🇭 Manila",
    "OEJN": "🇸🇦 Jeddah",
    "VILK": "🇮🇳 Lucknow",
    "ZHHH": "🇨🇳 Wuhan",
    "KSFO": "🇺🇸 San Francisco",
    "ZUCK": "🇨🇳 Chongqing",
    "SBGR": "🇧🇷 Sao Paulo",
    "FACT": "🇿🇦 Cape Town",
    "OPKC": "🇵🇰 Karachi",
    "CYYZ": "🇨🇦 Toronto",
}

STATION_LEGACY_ALIASES = {
    "LFPB": ("LFPG",),  # Paris moved to Le Bourget; keep old CDG-keyed local memory readable.
}


def station_storage_keys(icao):
    code = str(icao or "").upper()
    return (code, *STATION_LEGACY_ALIASES.get(code, ()))


def with_legacy_station_aliases(data):
    if not isinstance(data, dict):
        return data
    merged = dict(data)
    for canonical, aliases in STATION_LEGACY_ALIASES.items():
        if canonical in merged:
            continue
        for alias in aliases:
            if alias in merged:
                merged[canonical] = merged[alias]
                break
    return merged


def iter_ui_icaos():
    return [icao for icao in UI_VISIBLE_ICAOS if icao in STATIONS]


def public_station_label(icao):
    code = str(icao or "").upper()
    if SERVER_SAFE_HIDE_CITY_LIST:
        try:
            index = list(STATIONS).index(code) + 1
        except ValueError:
            return "Station"
        return f"Station {index:02d}"
    return UI_CITY_LABELS.get(code, STATIONS.get(code, {}).get("name", code))


def public_station_name(icao):
    code = str(icao or "").upper()
    if SERVER_SAFE_HIDE_CITY_LIST:
        return public_station_label(code)
    return STATIONS.get(code, {}).get("name", code)


def is_telegram_active_icao(icao):
    return str(icao or "").upper() in TELEGRAM_ACTIVE_ICAO_SET


def is_telegram_alert_icao(icao):
    return str(icao or "").upper() in TELEGRAM_ALERT_ICAO_SET


CITY_TG_DEDUPE_TTL_SEC = 900
CITY_TG_DEDUPE_FILE = data_file("telegram_city_alert_dedupe.json")
_city_tg_dedupe_lock = threading.Lock()
PRECONFIRMATION_OPERATOR_COOLDOWN_SEC = 7200
PRECONFIRMATION_ALERTS_ENABLED = os.getenv("POLYMETEO_PRECONFIRMATION_ALERTS_ENABLED", "1").strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}
PRECONFIRMATION_MIN_THRESHOLD_SCORE = 65.0
WEATHER_CHANGE_ALERT_COOLDOWN_SEC = 7200
WEATHER_CHANGE_ACTIVE_LOCAL_HOURS = (8.0, 17.5)
WEATHER_CHANGE_PRECIP_TOKENS = ("RA", "DZ", "SN", "SHRA", "TSRA", "FZRA", "RASN", "GR", "GS")


def _city_tg_alert_hash(icao, msg):
    normalized = "\n".join(str(msg or "").replace("\r\n", "\n").splitlines()).strip()
    payload = f"{str(icao or '').upper()}|{normalized}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _should_suppress_city_tg_duplicate(
    icao,
    msg,
    *,
    now_ts=None,
    path=CITY_TG_DEDUPE_FILE,
    ttl_sec=CITY_TG_DEDUPE_TTL_SEC,
):
    now_ts = time.time() if now_ts is None else float(now_ts)
    code = str(icao or "").upper()
    alert_hash = _city_tg_alert_hash(code, msg)
    with _city_tg_dedupe_lock:
        data = _read_json_dict(path)
        city = data.get(code)
        if not isinstance(city, dict):
            city = {}
        recent = city.get("recent")
        if not isinstance(recent, dict):
            recent = {}
        recent = {
            str(key): float(value or 0.0)
            for key, value in recent.items()
            if now_ts - float(value or 0.0) < ttl_sec
        }
        last_ts = recent.get(alert_hash)
        if last_ts is not None and now_ts - float(last_ts) < ttl_sec:
            city["recent"] = recent
            data[code] = city
            _write_json_atomic(path, data)
            return True

        recent[alert_hash] = now_ts
        city["recent"] = recent
        data[code] = city
        _write_json_atomic(path, data)
        return False


def build_telegram_city_pause_notice(icao):
    cfg = STATIONS.get(icao, {"name": icao})
    active_cities = ", ".join(public_station_label(code) for code in iter_ui_icaos())
    return (
        f"⏸ <b>{public_station_name(icao)}</b> временно убран из Telegram-режима.\n"
        "Сбор данных и статистика по городу продолжаются в фоне.\n"
        f"В Telegram сейчас работаем только с: <b>{active_cities}</b>."
    )


def send_city_tg(icao, msg, chat_id=None):
    if not is_telegram_alert_icao(icao):
        return False
    if chat_id is None and _should_suppress_city_tg_duplicate(icao, msg):
        print(f"  🔁 {icao} duplicate Telegram city alert suppressed")
        return False
    send_tg(msg, chat_id=chat_id)
    return True


def _station_local_hour_now(icao):
    cfg = STATIONS.get(str(icao or "").upper()) or {}
    local_now = datetime.now(timezone.utc) + timedelta(hours=float(cfg.get("utc_offset") or 0))
    return local_now.hour + local_now.minute / 60.0


def _operator_alert_city_allowed(icao):
    code = str(icao or "").upper()
    cfg = STATIONS.get(code) or {}
    return bool(is_telegram_alert_icao(code) and not cfg.get("shadow_mode"))


def _weather_change_window_open(icao, *, local_hour=None):
    hour = _safe_float_or_none(local_hour)
    if hour is None:
        hour = _station_local_hour_now(icao)
    start, end = WEATHER_CHANGE_ACTIVE_LOCAL_HOURS
    return start <= float(hour) <= end


def _metar_fresh_enough_for_operator_alert(icao, max_age_min=25):
    st = state.get(str(icao or "").upper()) or {}
    age = _safe_float_or_none(st.get("metar_age_min"))
    return age is None or age <= max_age_min


def _weather_operator_alert_allowed(icao, alert_kind, *, now_ts=None, local_hour=None, cooldown_sec=WEATHER_CHANGE_ALERT_COOLDOWN_SEC):
    if not _operator_alert_city_allowed(icao):
        return False
    if not _weather_change_window_open(icao, local_hour=local_hour):
        return False
    if not _metar_fresh_enough_for_operator_alert(icao):
        return False
    st = state.get(str(icao or "").upper()) or {}
    sent_at = st.get("last_weather_alert_ts")
    if not isinstance(sent_at, dict):
        sent_at = {}
    now_ts = time.time() if now_ts is None else float(now_ts)
    last_ts = float(sent_at.get(str(alert_kind)) or 0.0)
    return now_ts - last_ts >= float(cooldown_sec)


def _mark_weather_operator_alert_sent(icao, alert_kind, *, now_ts=None):
    st = state.get(str(icao or "").upper()) or {}
    sent_at = st.get("last_weather_alert_ts")
    if not isinstance(sent_at, dict):
        sent_at = {}
    sent_at[str(alert_kind)] = time.time() if now_ts is None else float(now_ts)
    st["last_weather_alert_ts"] = sent_at


def _phenomena_has_precip(phenomena):
    raw = " ".join(str(item or "").upper() for item in (phenomena or []))
    return any(token in raw for token in WEATHER_CHANGE_PRECIP_TOKENS)


def _preconfirmation_operator_alert_allowed(icao, hot_signal):
    if not PRECONFIRMATION_ALERTS_ENABLED:
        return False
    if not _operator_alert_city_allowed(icao):
        return False
    signal = dict(hot_signal or {})
    if signal.get("pre_alert_state") in {None, "none"}:
        return False
    local_hour = _safe_float_or_none(signal.get("local_hour"))
    if not _weather_change_window_open(icao, local_hour=local_hour):
        return False
    if str(signal.get("confidence_band") or "").lower() == "low":
        return False
    if str(signal.get("odds_status") or "").strip() not in {"live_quotes", "unknown", ""}:
        return False
    score = _safe_float_or_none(signal.get("threshold_pressure_score")) or 0.0
    tier = str(signal.get("hot_market_tier") or "").lower()
    return tier == "hot" or score >= PRECONFIRMATION_MIN_THRESHOLD_SCORE


def _day_max_operator_alert_allowed(icao, old_max, new_max, *, local_hour=None):
    if not _operator_alert_city_allowed(icao):
        return False
    if not _weather_change_window_open(icao, local_hour=local_hour):
        return False
    if not _metar_fresh_enough_for_operator_alert(icao):
        return False
    old_value = _safe_float_or_none(old_max)
    new_value = _safe_float_or_none(new_max)
    if old_value is None or new_value is None:
        return False
    jump_c = new_value - old_value
    if jump_c < 0.5:
        return False
    if get_outcome(old_value, icao) != get_outcome(new_value, icao):
        return True
    boundary_distance = _distance_to_market_boundary(new_value, icao)
    if boundary_distance is not None and boundary_distance < 0.35:
        return True
    return jump_c >= 1.0


def build_reply_keyboard_rows():
    if SERVER_SAFE_COLLECTOR_ONLY:
        return [[{"text": "📡 Collector status"}, {"text": "🔄 Refresh"}], [{"text": "➖ Скрыть меню"}]]
    rows = [[{"text": "🌅 Брифинг"}, {"text": "⏱ Окна"}]]
    rows.append([{"text": "🌍 Active collectors" if SERVER_SAFE_HIDE_CITY_LIST else "🌍 All active cities"}])
    current_row = []
    for icao in iter_ui_icaos():
        current_row.append({"text": public_station_label(icao)})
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
    if SERVER_SAFE_COLLECTOR_ONLY:
        return []
    rows = []
    current_row = []
    for icao in iter_ui_icaos():
        cfg = STATIONS[icao]
        current_row.append(
            {
                "text": public_station_label(icao),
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
SOURCE_HIGH_WATER_RECEIPT_LATEST_FILE = data_file(
    "source_high_water_receipt_v1.latest.json"
)
SOURCE_HIGH_WATER_RECEIPT_JOURNAL_FILE = data_file(
    "source_high_water_receipts_v1.jsonl"
)
ALL_CITY_SOURCE_FAST_CHECK_LATEST_FILE = runtime_file(
    "all_city_source_fast_check_v1.latest.json"
)
ALL_CITY_SOURCE_FAST_CHECK_JOURNAL_FILE = runtime_file(
    "all_city_source_fast_check_v1.jsonl"
)
HEAVY_WEATHER_CONTEXT_FILE = data_file("executor_heavy_context.json")
DAY_STATE_FLOOR_FILE = data_file("day_state_floor.json")
DAY_STATE_REGRESSION_AUDIT_FILE = data_file("day_max_regression_audit.jsonl")
DAY_MAX_ALERT_DEDUPE_FILE = data_file("day_max_alert_dedupe.json")
CHAT_STATE_FILE = data_file("telegram_chat_ids.json")
BACKTEST_SNAPSHOT_DIR = data_file("backtest_snapshots")
EXACT_BUCKET_RELIABILITY_FILE = BASE_DIR / "reports" / "analysis" / "exact_bucket_reliability_latest.json"
_EXACT_BUCKET_RELIABILITY_CACHE = {"mtime": None, "data": {}}
WEATHER_CORE_BIAS_CORRECTIONS_FILE = BASE_DIR / "reports" / "analysis" / "weather_core_bias_corrections.json"
_WEATHER_CORE_BIAS_CORRECTIONS_CACHE = {"mtime": None, "data": {}}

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
    "day_max_source_persisted_at_utc",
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


def _write_json_atomic(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = str(path) + f".{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, sort_keys=True)
            f.write("\n")
        os.replace(tmp_file, path)
        return True
    except Exception as e:
        print(f"  [json save {path}] {e}")
        return False


def _day_max_alert_semantic_key(icao, local_date, alert_temp, truth_contract=None):
    truth_contract = truth_contract or {}
    canonical_max_c = _float_or_none(truth_contract.get("canonical_max_c"))
    truth_bucket = get_outcome(canonical_max_c, icao) if canonical_max_c is not None else "unknown"
    status = truth_contract.get("alert_status") or "unknown"
    return f"{str(icao or '').upper()}|{local_date}|{float(alert_temp):.1f}|{truth_bucket}|{status}"


def _load_day_max_alert_dedupe(path=DAY_MAX_ALERT_DEDUPE_FILE):
    data = _read_json_dict(path)
    return data if isinstance(data, dict) else {}


def _write_day_max_alert_dedupe(data, path=DAY_MAX_ALERT_DEDUPE_FILE):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = str(path) + f".{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, sort_keys=True)
            f.write("\n")
        os.replace(tmp_file, path)
        return True
    except Exception as e:
        print(f"  [day_max_alert_dedupe save] {e}")
        return False


def _day_max_alert_already_sent(icao, local_date, *keys, path=DAY_MAX_ALERT_DEDUPE_FILE):
    code = str(icao or "").upper()
    data = _load_day_max_alert_dedupe(path)
    city = data.get(code)
    if not isinstance(city, dict) or city.get("date") != local_date:
        return False
    sent_keys = city.get("sent_keys")
    if not isinstance(sent_keys, dict):
        return False
    return any(key and key in sent_keys for key in keys)


def _mark_day_max_alert_sent(icao, local_date, *keys, path=DAY_MAX_ALERT_DEDUPE_FILE, sent_at=None):
    code = str(icao or "").upper()
    sent_at = time.time() if sent_at is None else sent_at
    data = _load_day_max_alert_dedupe(path)
    city = data.get(code)
    if not isinstance(city, dict) or city.get("date") != local_date:
        city = {"date": local_date, "sent_keys": {}}
    sent_keys = city.get("sent_keys")
    if not isinstance(sent_keys, dict):
        sent_keys = {}
    for key in keys:
        if key:
            sent_keys[str(key)] = sent_at
    city["sent_keys"] = sent_keys
    data[code] = city
    return _write_day_max_alert_dedupe(data, path)


def _exact_bucket_reliability_for_city(icao):
    code = str(icao or "").strip().upper()
    if not code:
        return None
    try:
        mtime = EXACT_BUCKET_RELIABILITY_FILE.stat().st_mtime
    except FileNotFoundError:
        return None
    except Exception as e:
        print(f"  [exact bucket reliability stat] {e}")
        return None

    if _EXACT_BUCKET_RELIABILITY_CACHE.get("mtime") != mtime:
        payload = _read_json_dict(EXACT_BUCKET_RELIABILITY_FILE)
        cities = payload.get("strict_city_metrics") if isinstance(payload, dict) else {}
        if not isinstance(cities, dict):
            cities = {}
        _EXACT_BUCKET_RELIABILITY_CACHE["mtime"] = mtime
        _EXACT_BUCKET_RELIABILITY_CACHE["data"] = cities

    city_info = (_EXACT_BUCKET_RELIABILITY_CACHE.get("data") or {}).get(code)
    return city_info if isinstance(city_info, dict) else None


def _best_saved_day_max_row(icao, local_date=None):
    best = None
    best_max = None
    for saved_data in (_read_json_dict(DAY_STATE_FILE), _read_json_dict(DAY_STATE_FLOOR_FILE)):
        saved = None
        for storage_key in station_storage_keys(icao):
            saved = saved_data.get(storage_key)
            if isinstance(saved, dict):
                break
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
        with _day_state_save_lock:
            data = {}
            for icao in STATIONS:
                source_qc_info = state[icao].get("last_source_qc_info")
                if isinstance(source_qc_info, dict):
                    source_qc_info = dict(source_qc_info)
                    model_maxes = state[icao].get("model_maxes") if isinstance(state[icao].get("model_maxes"), dict) else {}
                    valid_model_names = []
                    for model_name, model_value in model_maxes.items():
                        try:
                            if model_value is not None:
                                float(model_value)
                                valid_model_names.append(str(model_name))
                        except Exception:
                            continue
                    primary_forecast_loaded = state[icao].get("forecast_full") is not None
                    ensemble_loaded = bool(valid_model_names or state[icao].get("model_max_avg") is not None)
                    source_qc_info["primary_forecast_loaded"] = bool(primary_forecast_loaded)
                    source_qc_info["ensemble_loaded"] = bool(ensemble_loaded)
                    source_qc_info["forecast_loaded"] = bool(primary_forecast_loaded or ensemble_loaded)
                    source_qc_info["model_count"] = len(valid_model_names)
                    source_qc_info["model_names"] = sorted(valid_model_names)
                    source_qc_info["wu_present"] = state[icao].get("wu_temp") is not None
                    source_qc_info["pws_present"] = state[icao].get("pws_temp") is not None
                    if ensemble_loaded:
                        stale_flags = [
                            flag
                            for flag in (source_qc_info.get("stale_flags") or [])
                            if flag != "forecast_age_unknown"
                        ]
                        if state[icao].get("model_cycle_updated_at") is not None:
                            stale_flags = [flag for flag in stale_flags if flag != "model_cycle_age_unknown"]
                        source_qc_info["stale_flags"] = sorted(set(stale_flags))
                    state[icao]["last_source_qc_info"] = source_qc_info
                dm   = state[icao].get("day_max")
                date = state[icao].get("day_state_date")
                if date is not None:
                    data[icao] = {
                        "day_max": dm,
                        "date": date,
                        "day_max_time_local": state[icao].get("day_max_time_local"),
                        "day_max_hour_local": state[icao].get("day_max_hour_local"),
                        "day_max_source_persisted_at_utc": state[icao].get(
                            "day_max_source_persisted_at_utc"
                        ),
                        "day_max_source_provider": state[icao].get("day_max_source_provider"),
                        "day_max_source_observation": state[icao].get("day_max_source_observation"),
                        "day_max_source_observation_id": state[icao].get("day_max_source_observation_id"),
                        "day_max_source_first_seen_at": state[icao].get("day_max_source_first_seen_at"),
                        "day_max_source_first_seen_status": state[icao].get("day_max_source_first_seen_status"),
                        "day_max_source_first_seen_by_id": state[icao].get("day_max_source_first_seen_by_id") or {},
                        "peak_lock_first_local": state[icao].get("peak_lock_first_local"),
                        "peak_lock_first_hour_local": state[icao].get("peak_lock_first_hour_local"),
                        "day_max_time_unknown": state[icao].get("day_max_time_unknown", False),
                        "last_good_metar": state[icao].get("last_good_metar"),
                        "last_good_metar_raw": state[icao].get("last_good_metar_raw"),
                        "last_good_metar_source": state[icao].get("last_good_metar_source"),
                        "last_good_metar_at": state[icao].get("last_good_metar_at"),
                        "last_good_metar_observation_id": state[icao].get(
                            "last_good_metar_observation_id"
                        ),
                        "last_good_metar_first_seen_at": state[icao].get(
                            "last_good_metar_first_seen_at"
                        ),
                        "last_good_metar_first_seen_status": state[icao].get(
                            "last_good_metar_first_seen_status"
                        ),
                        "last_good_metar_first_seen_by_id": state[icao].get(
                            "last_good_metar_first_seen_by_id"
                        ) or {},
                        "last_day_state_info": state[icao].get("last_day_state_info"),
                        "last_time_of_day_info": state[icao].get("last_time_of_day_info"),
                        "last_source_qc_info": source_qc_info,
                        "last_source_reliability_info": state[icao].get("last_source_reliability_info"),
                        "last_max_alert_time": state[icao].get("last_max_alert_time", 0),
                        "last_max_alert_key": state[icao].get("last_max_alert_key"),
                        "last_max_alert_semantic_key": state[icao].get("last_max_alert_semantic_key"),
                        "last_max_alert_temp": state[icao].get("last_max_alert_temp"),
                        "last_pre_alert_state": state[icao].get("last_pre_alert_state"),
                        "last_pre_alert_signature": state[icao].get("last_pre_alert_signature"),
                        "last_pre_alert_ts": state[icao].get("last_pre_alert_ts", 0),
                        "last_pre_alert_stable_key": state[icao].get("last_pre_alert_stable_key"),
                        "last_pre_alert_sent_keys": state[icao].get("last_pre_alert_sent_keys") or {},
                        "last_weather_alert_ts": state[icao].get("last_weather_alert_ts") or {},
                        "model_max_avg": state[icao].get("model_max_avg"),
                        "model_max_range": state[icao].get("model_max_range"),
                        "model_maxes": state[icao].get("model_maxes"),
                        "model_maxes_tomorrow": state[icao].get("model_maxes_tomorrow"),
                        "model_maxes_by_day": state[icao].get("model_maxes_by_day"),
                        "model_cycle_updated_at": state[icao].get("model_cycle_updated_at"),
                        "verification_counters": state[icao].get("verification_counters"),
                        "last_verification_row_id": state[icao].get("last_verification_row_id"),
                        "last_verification_date": state[icao].get("last_verification_date"),
                    }
            data = _merge_saved_day_max_floor(data)
            _update_day_max_floor_file(data)
            safe_data = _json_safe(data)
            DAY_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp_file = str(DAY_STATE_FILE) + f".{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(safe_data, f, ensure_ascii=False, sort_keys=True)
                f.write("\n")
            os.replace(tmp_file, DAY_STATE_FILE)
    except Exception as e:
        print(f"  [save_day_state] {e}")

def load_day_state():
    """Загружает сохранённый day_max при старте — используется как нижняя граница."""
    try:
        with open(DAY_STATE_FILE, 'r') as f:
            return with_legacy_station_aliases(json.load(f))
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
        return with_legacy_station_aliases(data)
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


def _safe_float_or_none(value):
    try:
        if value in (None, "", "—"):
            return None
        result = float(value)
    except Exception:
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _quant_memory_station_id(icao):
    code = str(icao or "").upper()
    if code in QUANT_MEMORY_STATION_PROFILES:
        return code
    if code == "LFPG" and "LFPB" in QUANT_MEMORY_STATION_PROFILES:
        return "LFPB"
    return None


def _cached_gamma_anchor_tmax(icao, target_local_date):
    code = str(icao or "").upper()
    target = str(target_local_date or "").strip()
    if not code or not target:
        return None
    try:
        with open(data_file("gamma_anchors.json"), "r", encoding="utf-8") as handle:
            cache = json.load(handle)
    except Exception:
        cache = None
    if not isinstance(cache, dict):
        return None
    keys = [f"{code}:{target}"]
    if code == "LFPG":
        keys.append(f"LFPB:{target}")
    for key in keys:
        row = cache.get(key)
        if isinstance(row, dict):
            value = _safe_float_or_none(row.get("anchor_tmax"))
            if value is not None:
                return value
    return None


def _resolve_live_gamma_anchor(icao, target_local_date, daily_forecast):
    """Return today's live forecast anchor only from live/cache sources.

    Historical forecast-error CSVs are valid only for finding past analogues.
    They must never become the current-day card anchor, otherwise a previous
    run like RJTT 2026-05-04 can leak into today's live card.
    """
    code = str(icao or "").upper()
    target = str(target_local_date or "").strip()
    cache_value = _cached_gamma_anchor_tmax(code, target)
    if cache_value is not None:
        return {
            "anchor_tmax": cache_value,
            "anchor_source": "gamma_anchors_live_cache",
            "anchor_status": "exact_station_day_cache",
            "target_local_date": target,
            "historical_anchor_allowed": False,
        }

    forecast_value = None
    if isinstance(daily_forecast, dict):
        forecast_value = _safe_float_or_none(daily_forecast.get("tmax_model"))
    if forecast_value is not None:
        return {
            "anchor_tmax": forecast_value,
            "anchor_source": "open_meteo_daily_forecast",
            "anchor_status": "live_forecast_fallback",
            "target_local_date": target,
            "historical_anchor_allowed": False,
        }

    return {
        "anchor_tmax": None,
        "anchor_source": "missing_live_anchor",
        "anchor_status": "missing_today_open_meteo_anchor",
        "target_local_date": target,
        "historical_anchor_allowed": False,
    }


def _quant_memory_context(
    icao,
    *,
    current_temp,
    target_strike,
    local_dt=None,
    local_now=None,
    anchor_tmax=None,
    wind_speed_kmh=None,
    cloud_cover_pct=None,
    shortwave_radiation=None,
    regime_strictness=True,
):
    station_id = _quant_memory_station_id(icao)
    current = _safe_float_or_none(current_temp)
    strike = _safe_float_or_none(target_strike)
    if not station_id:
        return None
    if current is None or strike is None:
        return {
            "station": station_id,
            "city": (QUANT_MEMORY_STATION_PROFILES.get(station_id) or {}).city
            if station_id in QUANT_MEMORY_STATION_PROFILES
            else station_id,
            "method": "input_missing",
            "total_similar_days": 0,
            "exceeding_strike_days": 0,
            "probability_pct": 0.0,
            "input_missing": True,
        }
    if local_dt is None and local_now is not None:
        local_dt = local_now
    if local_dt is None:
        cfg = STATIONS.get(str(icao or "").upper()) or {}
        local_dt = datetime.now(timezone.utc) + timedelta(hours=cfg.get("utc_offset", 0))
    try:
        return get_quant_memory_tmax_probability(
            station_id=station_id,
            current_month=int(local_dt.month),
            current_hour=int(local_dt.hour),
            current_temp=float(current),
            target_strike=float(strike),
            anchor_tmax=_safe_float_or_none(anchor_tmax),
            current_wind_speed_kmh=_safe_float_or_none(wind_speed_kmh),
            current_cloud_cover_pct=_safe_float_or_none(cloud_cover_pct),
            current_shortwave_radiation=_safe_float_or_none(shortwave_radiation),
            regime_strictness=bool(regime_strictness),
        )
    except Exception as exc:
        try:
            log_event("QuantMemory", f"{icao} skipped: {type(exc).__name__}: {exc}")
        except Exception:
            pass
        return None


def _market_label_target_value(label):
    text = str(label or "").strip()
    if not text:
        return None
    match = re.search(r"-?\d+(?:[.,]\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except Exception:
        return None


def _station_market_unit(icao):
    cfg = STATIONS.get(str(icao or "").upper()) or {}
    unit = str(cfg.get("market_temperature_unit") or "").strip().upper()
    if unit in {"F", "FAHRENHEIT"}:
        return "F"
    if unit in {"C", "CELSIUS"}:
        return "C"
    resolution_note = str(cfg.get("resolution_note") or "").lower()
    return "F" if "fahrenheit" in resolution_note else "C"


def _c_to_f(value):
    number = _safe_float_or_none(value)
    if number is None:
        return None
    return number * 9.0 / 5.0 + 32.0


def _station_market_value_from_c(icao, value_c):
    number = _safe_float_or_none(value_c)
    if number is None:
        return None
    if _station_market_unit(icao) == "F":
        return _c_to_f(number)
    return float(number)


def _format_market_value(value, icao, *, decimals=0):
    number = _safe_float_or_none(value)
    unit = _station_market_unit(icao)
    if number is None:
        return "?"
    if decimals:
        return f"{number:.{decimals}f}°{unit}"
    return f"{int(round(number))}°{unit}"


def _parse_market_bucket_label(label):
    text = str(label or "").strip()
    if not text:
        return None
    unit = "F" if "°F" in text or text.upper().endswith("F") else "C" if "°C" in text else None
    raw = (
        text.replace("°F", "")
        .replace("°C", "")
        .replace("F", "")
        .replace("C", "")
        .strip()
    )
    range_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*-\s*(\d+(?:[.,]\d+)?)", raw)
    if range_match:
        return {
            "operator": "range",
            "low": float(range_match.group(1).replace(",", ".")),
            "high": float(range_match.group(2).replace(",", ".")),
            "unit": unit,
        }
    numbers = [float(match.replace(",", ".")) for match in re.findall(r"-?\d+(?:[.,]\d+)?", raw)]
    if not numbers:
        return None
    raw_lower = raw.lower()
    if raw.startswith(("≥", ">=")) or "or higher" in raw_lower or "or above" in raw_lower:
        return {"operator": "exceed", "low": numbers[0], "high": None, "unit": unit}
    if raw.startswith(("≤", "<=")) or "or below" in raw_lower or "or lower" in raw_lower:
        return {"operator": "below", "low": None, "high": numbers[0], "unit": unit}
    return {"operator": "exact", "low": numbers[0], "high": numbers[0], "unit": unit}


def _market_bucket_contains_value(parsed, value):
    number = _safe_float_or_none(value)
    if parsed is None or number is None:
        return False
    operator = parsed.get("operator")
    low = _safe_float_or_none(parsed.get("low"))
    high = _safe_float_or_none(parsed.get("high"))
    rounded = round_half_up(number)
    if operator == "exceed":
        return low is not None and rounded >= low
    if operator == "below":
        return high is not None and rounded <= high
    if operator == "range":
        return low is not None and high is not None and low <= rounded <= high
    return low is not None and rounded == low


def _format_market_label(label, icao):
    text = str(label or "").strip()
    if not text:
        return "?"
    if "°C" in text or "°F" in text:
        return text
    unit = _station_market_unit(icao)
    plain_tail = re.fullmatch(
        r"\s*(-?\d+(?:[.,]\d+)?)\s+(or\s+(?:higher|above|below|lower))\s*",
        text,
        flags=re.IGNORECASE,
    )
    if plain_tail:
        return f"{plain_tail.group(1)}°{unit} {plain_tail.group(2)}"
    return f"{text}°{unit}"


def _fresh_market_odds_for_outcome(icao, *, max_age_sec=None):
    """Return only a recent, timestamped market ladder for bucket mapping.

    Persisted or test state can contain a ladder left over from another market
    date.  Such a ladder is useful for diagnostics, but it must not redefine
    today's temperature buckets unless it has a trustworthy refresh time.
    """
    station_icao = str(icao or "").upper()
    station_state = state.get(station_icao) or {}
    odds = station_state.get("live_odds")
    if not isinstance(odds, dict) or not odds:
        return {}

    updated_at = station_state.get("odds_updated_at")
    if not isinstance(updated_at, datetime):
        return {}
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    else:
        updated_at = updated_at.astimezone(timezone.utc)

    allowed_age_sec = max(
        60,
        int(max_age_sec or SOURCE_STALE_AFTER_SEC.get("odds", 1800)),
    )
    age_sec = (datetime.now(timezone.utc) - updated_at).total_seconds()
    if age_sec < -300 or age_sec > allowed_age_sec:
        return {}
    return odds


def _format_market_outcome_from_c(value_c, icao, *, live_odds=None):
    station_icao = str(icao or "").upper()
    market_value = _station_market_value_from_c(station_icao, value_c)
    if market_value is None:
        return "?"
    odds = (
        live_odds
        if isinstance(live_odds, dict)
        else _fresh_market_odds_for_outcome(station_icao)
    )
    for label in odds:
        parsed = _parse_market_bucket_label(label)
        if _market_bucket_contains_value(parsed, market_value):
            return _format_market_label(label, station_icao)
    return _format_market_value(round_half_up(market_value), station_icao)


def _distance_to_market_boundary(value_c, icao):
    market_value = _station_market_value_from_c(icao, value_c)
    if market_value is None:
        return None
    rounded = round_half_up(market_value)
    return min(
        abs(float(market_value) - (float(rounded) - 0.5)),
        abs((float(rounded) + 0.5) - float(market_value)),
    )


def _market_odds_price_for_outcome(odds, outcome, icao):
    if not isinstance(odds, dict):
        return None, None
    formatted_outcome = _format_market_label(outcome, icao)
    raw_outcome = str(outcome or "").strip()
    candidates = {
        raw_outcome,
        raw_outcome.replace("°F", "").replace("°C", ""),
        formatted_outcome,
        formatted_outcome.replace("°F", "").replace("°C", ""),
    }
    for key, price in odds.items():
        key_text = str(key or "").strip()
        formatted_key = _format_market_label(key_text, icao)
        if key_text in candidates or formatted_key in candidates:
            return key_text, price
    return None, None


def _market_implied_for_target(live_odds, target_strike):
    target = _safe_float_or_none(target_strike)
    if target is None or not isinstance(live_odds, dict) or not live_odds:
        return None, None

    exact_match = None
    for label, raw_prob in live_odds.items():
        prob = _safe_float_or_none(raw_prob)
        if prob is not None and abs(prob) > 1.0:
            prob = prob / 100.0
        label_target = _market_label_target_value(label)
        if prob is None or label_target is None:
            continue

        if abs(label_target - target) > 0.05:
            continue
        label_text = str(label or "").strip()
        exact_match = (max(0.0, min(1.0, prob)), label_text if "°C" in label_text else f"{label_text}°C")
        break

    if exact_match is None:
        return None, None
    return exact_match


def _market_leader_bucket_context(
    live_odds,
    *,
    reference_bucket=None,
    reference_value=None,
    icao=None,
    min_probability=0.85,
):
    if not isinstance(live_odds, dict) or not live_odds:
        return {}

    best = None
    for label, raw_prob in live_odds.items():
        parsed_label = _parse_market_bucket_label(label)
        parsed = parse_contract_key(label)
        prob = _safe_float_or_none(raw_prob)
        if prob is None:
            continue
        if abs(prob) > 1.0:
            prob = prob / 100.0
        if parsed_label is not None:
            operator = parsed_label["operator"]
            bucket = parsed_label.get("low") if parsed_label.get("low") is not None else parsed_label.get("high")
        elif parsed is not None:
            operator, bucket = parsed
        else:
            continue
        candidate = {
            "label": str(label).strip(),
            "operator": operator,
            "bucket": float(bucket),
            "parsed_label": parsed_label,
            "probability": max(0.0, min(1.0, float(prob))),
        }
        if best is None or candidate["probability"] > best["probability"]:
            best = candidate

    if not best:
        return {}

    ref = _safe_float_or_none(reference_bucket)
    ref_value = _safe_float_or_none(reference_value)
    mismatch = False
    if ref_value is None and icao:
        ref_value = _station_market_value_from_c(icao, ref)
    if (ref is not None or ref_value is not None) and best["probability"] >= float(min_probability):
        parsed_label = best.get("parsed_label")
        if parsed_label is not None and ref_value is not None:
            mismatch = not _market_bucket_contains_value(parsed_label, ref_value)
        elif best["operator"] == "exact":
            mismatch = abs(best["bucket"] - ref) >= 0.5
        elif best["operator"] == "exceed":
            mismatch = ref < best["bucket"]
        elif best["operator"] == "below":
            mismatch = ref > best["bucket"]

    best["reference_bucket"] = ref
    best["reference_value"] = ref_value
    best["reference_unit"] = _station_market_unit(icao) if icao else "C"
    best["mismatch"] = bool(mismatch)
    return best


def _market_leader_compact_note(market_reference_state):
    market_reference = (market_reference_state or {}).get("market_reference") or {}
    leader = (market_reference_state or {}).get("market_leader") or {}
    if not leader.get("mismatch"):
        return ""
    label = str(leader.get("label") or "?").strip()
    prob = _safe_float_or_none(leader.get("probability"))
    ref_value = _safe_float_or_none(leader.get("reference_value"))
    ref_bucket = _safe_float_or_none(market_reference.get("market_reference_bucket"))
    ref = ref_value if ref_value is not None else ref_bucket
    unit = str(leader.get("reference_unit") or "C").upper()
    prob_text = f" {prob * 100:.0f}%" if prob is not None else ""
    ref_text = f"{int(round(ref))}°{unit}" if ref is not None else "WU?"
    label_text = label if "°C" in label or "°F" in label else f"{label}°{unit}"
    return f"⚠️ рынок {label_text}{prob_text}, WU {ref_text}"


def _raw_metar_touch_context(icao, metar, *, market_reference=None, truth_contract=None, market_leader_info=None):
    raw_temp = _safe_float_or_none((metar or {}).get("temp_c_precise"))
    if raw_temp is None:
        raw_temp = _safe_float_or_none((metar or {}).get("temp_c"))

    market_reference = market_reference or {}
    truth_contract = truth_contract or {}
    market_leader_info = market_leader_info or {}

    raw_bucket = _weather_core_bucket(raw_temp)
    reference_max = _safe_float_or_none(market_reference.get("market_reference_max_c"))
    reference_bucket = _safe_float_or_none(market_reference.get("market_reference_bucket"))
    if reference_max is None:
        reference_max = _safe_float_or_none(truth_contract.get("canonical_max_c"))
    if reference_bucket is None:
        reference_bucket = _safe_float_or_none(truth_contract.get("canonical_bucket"))

    active = False
    if raw_temp is not None and raw_bucket is not None and reference_bucket is not None:
        try:
            active = raw_bucket > reference_bucket and raw_temp >= (float(reference_bucket) + 0.5)
        except Exception:
            active = False

    leader_bucket = _safe_float_or_none(market_leader_info.get("bucket"))
    leader_probability = _safe_float_or_none(market_leader_info.get("probability"))
    severity = "none"
    if active:
        severity = "yellow"
        if (
            leader_bucket is not None
            and leader_probability is not None
            and leader_bucket >= raw_bucket
            and leader_probability >= 0.75
        ):
            severity = "red"

    return {
        "active": bool(active),
        "severity": severity,
        "raw_temp_c": _safe_round(raw_temp, 1),
        "raw_bucket": raw_bucket,
        "reference_max_c": _safe_round(reference_max, 1),
        "reference_bucket": reference_bucket,
        "reference_source": market_reference.get("market_reference_source") or truth_contract.get("canonical_source"),
        "reference_status": market_reference.get("market_reference_status") or truth_contract.get("canonical_status"),
        "delta_c": _safe_round(raw_temp - reference_max, 1) if raw_temp is not None and reference_max is not None else None,
        "metar_time_utc": (metar or {}).get("time_utc"),
        "market_leader_bucket": leader_bucket,
        "market_leader_probability": leader_probability,
        "reason": "raw_metar_above_reference_bucket" if active else "aligned_or_missing",
    }


def _weather_core_bucket(value):
    number = _safe_float_or_none(value)
    if number is None:
        return None
    try:
        return float(round_half_up(number))
    except Exception:
        return None


def _weather_core_confidence_band(confidence):
    value = _safe_float_or_none(confidence)
    if value is None:
        return "unknown"
    if value >= 75:
        return "high"
    if value >= 60:
        return "medium"
    if value >= 45:
        return "low"
    return "very_low"


def _weather_core_source_agreement(source_qc_info, consensus_info=None, truth_contract=None):
    source_qc_info = source_qc_info if isinstance(source_qc_info, dict) else {}
    consensus_info = consensus_info if isinstance(consensus_info, dict) else {}
    truth_contract = truth_contract if isinstance(truth_contract, dict) else {}
    divergence = str(truth_contract.get("source_divergence_status") or "").strip()
    quality_grade = str(source_qc_info.get("source_quality_grade") or "").strip().upper()
    consensus_status = str(consensus_info.get("status") or source_qc_info.get("consensus_status") or "").strip()
    flags = list(source_qc_info.get("source_conflict_flags") or [])
    if divergence and divergence not in {"aligned", "none"}:
        status = "conflict"
    elif quality_grade in {"A", "B"} and consensus_status in {"confirmed", "soft_confirmed", "strong_agreement", "aligned"}:
        status = "aligned"
    elif quality_grade in {"A", "B", "C"}:
        status = "usable"
    else:
        status = "weak"
    return {
        "status": status,
        "quality_grade": quality_grade or None,
        "consensus_status": consensus_status or None,
        "observation_trust_score": _safe_round(source_qc_info.get("observation_trust_score"), 3),
        "wu_metar_delta_c": _safe_round(source_qc_info.get("wu_metar_delta"), 2),
        "pws_metar_delta_c": _safe_round(source_qc_info.get("pws_metar_delta"), 2),
        "model_spread_c": _safe_round(source_qc_info.get("model_spread"), 2),
        "conflict_flags": flags,
        "divergence_status": divergence or None,
    }


def _weather_core_season(month):
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    if month in (9, 10, 11):
        return "autumn"
    return "unknown"


def _weather_core_time_segment(local_dt):
    if not isinstance(local_dt, datetime):
        return "unknown"
    hour = int(local_dt.hour)
    if hour < 6:
        return "night"
    if hour < 10:
        return "morning"
    if hour < 14:
        return "midday"
    if hour < 18:
        return "afternoon"
    if hour < 22:
        return "evening"
    return "night"


def _load_weather_core_bias_corrections():
    try:
        mtime = WEATHER_CORE_BIAS_CORRECTIONS_FILE.stat().st_mtime
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"  [weather core bias corrections stat] {e}")
        return {}

    if _WEATHER_CORE_BIAS_CORRECTIONS_CACHE.get("mtime") != mtime:
        payload = _read_json_dict(WEATHER_CORE_BIAS_CORRECTIONS_FILE)
        if not isinstance(payload, dict):
            payload = {}
        _WEATHER_CORE_BIAS_CORRECTIONS_CACHE["mtime"] = mtime
        _WEATHER_CORE_BIAS_CORRECTIONS_CACHE["data"] = payload

    return _WEATHER_CORE_BIAS_CORRECTIONS_CACHE.get("data") or {}


def _weather_core_bias_correction_for(icao, *, local_dt=None, day_state=None, time_segment=None):
    payload = _load_weather_core_bias_corrections()
    corrections = payload.get("corrections") if isinstance(payload, dict) else {}
    if not isinstance(corrections, dict):
        corrections = {}
    code = str(icao or "").strip().upper()
    if not code:
        return {"scope": "none", "segment_key": "", "correction_c": 0.0, "n": 0, "mode": "shadow_only"}
    city_payload = payload.get("cities") if isinstance(payload, dict) else {}
    city_item = city_payload.get(code) if isinstance(city_payload, dict) else None
    if isinstance(city_item, dict) and city_item.get("apply_in_runtime") is False:
        return {
            "scope": "city_guard",
            "segment_key": code,
            "correction_c": 0.0,
            "n": city_item.get("n"),
            "mode": "shadow_only",
            "applied": False,
            "runtime_guard": city_item.get("runtime_guard"),
            "bias_c": city_item.get("bias_c"),
            "mae_c": city_item.get("mae_c"),
        }
    month = local_dt.month if isinstance(local_dt, datetime) else None
    season = _weather_core_season(month)
    day_state_text = str(day_state or "unknown")
    segment = str(time_segment or _weather_core_time_segment(local_dt))
    keys = [
        ("city_season_day_time", "|".join([code, season, day_state_text, segment])),
        ("city_season_day", "|".join([code, season, day_state_text])),
        ("city_season", "|".join([code, season])),
        ("city", code),
    ]
    for scope, key in keys:
        item = corrections.get(f"{scope}:{key}")
        if isinstance(item, dict):
            result = dict(item)
            result.setdefault("scope", scope)
            result.setdefault("segment_key", key)
            result.setdefault("mode", "shadow_only")
            result["applied"] = True
            return result
    if isinstance(city_item, dict):
        result = dict(city_item)
        result.setdefault("scope", "city")
        result.setdefault("segment_key", code)
        result.setdefault("mode", "shadow_only")
        result["applied"] = True
        return result
    return {"scope": "none", "segment_key": "", "correction_c": 0.0, "n": 0, "mode": "shadow_only", "applied": False}


def _build_weather_core_snapshot(
    *,
    icao,
    now_utc,
    local_dt,
    current_temp,
    day_max,
    forecast_max,
    confidence,
    forecast_source=None,
    locked=False,
    model_avg=None,
    model_range=None,
    model_maxes=None,
    consensus_info=None,
    parallel_consensus_info=None,
    nowcast_info=None,
    boundary_risk_info=None,
    day_state_info=None,
    regime_info=None,
    source_qc_info=None,
    source_reliability_info=None,
    truth_contract=None,
):
    """Market-free weather core snapshot for scoring weather before price."""
    forecast_bucket = _weather_core_bucket(forecast_max)
    lower_bucket = forecast_bucket - 1.0 if forecast_bucket is not None else None
    upper_bucket = forecast_bucket + 1.0 if forecast_bucket is not None else None
    parallel_consensus_info = parallel_consensus_info if isinstance(parallel_consensus_info, dict) else {}
    consensus_max = _safe_float_or_none(parallel_consensus_info.get("consensus_max"))
    centers = [value for value in (_safe_float_or_none(forecast_max), consensus_max) if value is not None]
    scenario_center = max(centers) if centers else None
    truth_contract = truth_contract if isinstance(truth_contract, dict) else {}
    day_state_info = day_state_info if isinstance(day_state_info, dict) else {}
    regime_info = regime_info if isinstance(regime_info, dict) else {}
    source_reliability_info = source_reliability_info if isinstance(source_reliability_info, dict) else {}
    model_range = list(model_range or [])
    model_low = _safe_float_or_none(model_range[0]) if len(model_range) >= 1 else None
    model_high = _safe_float_or_none(model_range[1]) if len(model_range) >= 2 else None
    time_segment = _weather_core_time_segment(local_dt)
    bias_correction = _weather_core_bias_correction_for(
        icao,
        local_dt=local_dt,
        day_state=day_state_info.get("state"),
        time_segment=time_segment,
    )
    correction_c = _safe_float_or_none(bias_correction.get("correction_c")) or 0.0
    corrected_forecast = None
    if _safe_float_or_none(forecast_max) is not None:
        corrected_forecast = float(forecast_max) + correction_c
    corrected_bucket = _weather_core_bucket(corrected_forecast)
    return {
        "schema_version": 1,
        "market_free": True,
        "generated_at_utc": now_utc.isoformat(timespec="seconds") if isinstance(now_utc, datetime) else None,
        "local_date": local_dt.strftime("%Y-%m-%d") if isinstance(local_dt, datetime) else None,
        "local_time": local_dt.strftime("%H:%M") if isinstance(local_dt, datetime) else None,
        "icao": str(icao or "").upper(),
        "forecast_max_c": _safe_round(forecast_max, 1),
        "forecast_bucket": forecast_bucket,
        "bias_correction": {
            "mode": "shadow_only",
            "applied": bool(bias_correction.get("applied")),
            "scope": bias_correction.get("scope"),
            "segment_key": bias_correction.get("segment_key"),
            "correction_c": _safe_round(correction_c, 2),
            "training_rows": bias_correction.get("n"),
            "historical_bias_c": _safe_round(bias_correction.get("bias_c"), 2),
            "historical_mae_c": _safe_round(bias_correction.get("mae_c"), 2),
            "runtime_guard": bias_correction.get("runtime_guard"),
        },
        "corrected_forecast_max_c": _safe_round(corrected_forecast, 1),
        "corrected_forecast_bucket": corrected_bucket,
        "corrected_neighbor_buckets": {
            "lower": corrected_bucket - 1.0 if corrected_bucket is not None else None,
            "current": corrected_bucket,
            "upper": corrected_bucket + 1.0 if corrected_bucket is not None else None,
        },
        "neighbor_buckets": {
            "lower": lower_bucket,
            "current": forecast_bucket,
            "upper": upper_bucket,
        },
        "confidence": _safe_round(confidence, 1),
        "confidence_band": _weather_core_confidence_band(confidence),
        "scenario_center_c": _safe_round(scenario_center, 1),
        "scenario_center_bucket": _weather_core_bucket(scenario_center),
        "scenario_center_source": "forecast_consensus" if consensus_max is not None else "forecast",
        "current_temp_c": _safe_round(current_temp, 1),
        "day_max_c": _safe_round(day_max, 1),
        "remaining_gain_c": _safe_round(day_state_info.get("remaining_gain"), 1),
        "forecast_source": forecast_source,
        "locked": bool(locked),
        "model_avg_c": _safe_round(model_avg, 1),
        "model_low_c": _safe_round(model_low, 1),
        "model_high_c": _safe_round(model_high, 1),
        "model_maxes": {
            str(key): _safe_round(value, 1)
            for key, value in (model_maxes or {}).items()
            if value is not None
        },
        "dynamic_model_weights": parallel_consensus_info.get("dynamic_model_weights"),
        "source_passport": parallel_consensus_info.get("source_passport"),
        "source_passport_consensus": parallel_consensus_info.get("source_passport_consensus"),
        "regime_weight_profile": parallel_consensus_info.get("regime_weight_profile"),
        "forecast_tasks": parallel_consensus_info.get("forecast_tasks"),
        "trade_gate_inputs": parallel_consensus_info.get("trade_gate_inputs"),
        "day_state": day_state_info.get("state"),
        "day_state_bias": day_state_info.get("trading_bias"),
        "time_segment": time_segment,
        "regime": regime_info.get("regime"),
        "regime_title": regime_info.get("title"),
        "nowcast_status": (nowcast_info or {}).get("status") if isinstance(nowcast_info, dict) else None,
        "boundary_risk_status": (boundary_risk_info or {}).get("status") if isinstance(boundary_risk_info, dict) else None,
        "source_agreement": _weather_core_source_agreement(source_qc_info, consensus_info, truth_contract),
        "source_reliability": {
            "score": _safe_round(source_reliability_info.get("reliability_score"), 3),
            "bucket": source_reliability_info.get("reliability_bucket"),
            "sample_size": source_reliability_info.get("sample_size"),
        },
        "truth": {
            "max_c": _safe_round(truth_contract.get("canonical_max_c"), 1),
            "bucket": truth_contract.get("canonical_bucket"),
            "status": truth_contract.get("canonical_status"),
            "decision_ladder": truth_contract.get("decision_ladder"),
            "divergence_status": truth_contract.get("source_divergence_status"),
        },
    }


def _probability_as_percent(value):
    prob = _safe_float_or_none(value)
    if prob is None:
        return None
    return prob * 100.0 if abs(prob) <= 1.0 else prob


def _quant_market_edge_pct(bot_true_prob, market_implied_prob):
    bot_pct = _probability_as_percent(bot_true_prob)
    market_pct = _probability_as_percent(market_implied_prob)
    if bot_pct is None or market_pct is None:
        return None
    return bot_pct - market_pct


def _build_card_bucket_probability_context(
    icao,
    *,
    forecast_tmax_c=None,
    target_strike=None,
    market_contract_label=None,
    target_local_date=None,
    truth_contract=None,
    boundary_risk_info=None,
    edge_info=None,
):
    """Shadow-only bucket context for Telegram cards.

    This explains nearby settlement buckets to the operator, but is deliberately
    not used by BUY/WAIT/NO logic.
    """
    forecast_tmax = _safe_float_or_none(forecast_tmax_c)
    strike = _safe_float_or_none(target_strike)
    operator = None
    threshold = None
    parsed = parse_contract_key(market_contract_label) if market_contract_label else None
    if parsed is not None:
        operator, threshold = parsed
    if strike is None and operator == "exact":
        strike = threshold
    if strike is None:
        return None

    boundary_margin_c = _safe_float_or_none((edge_info or {}).get("boundary_margin"))
    context = {
        "mode": "shadow",
        "station": str(icao or "").upper(),
        "target_strike_c": float(strike),
        "market_contract_label": str(market_contract_label or f"{strike:.0f}°C"),
        "market_contract_operator": operator or "exact",
        "truth_status": (truth_contract or {}).get("truth_status"),
        "canonical_status": (truth_contract or {}).get("canonical_status"),
        "alert_status": (truth_contract or {}).get("alert_status"),
        "canonical_max_c": (truth_contract or {}).get("canonical_max_c"),
        "canonical_bucket": (truth_contract or {}).get("canonical_bucket"),
        "boundary_risk_status": (boundary_risk_info or {}).get("status"),
        "boundary_risk_score": (boundary_risk_info or {}).get("score"),
        "gap_to_next_bucket_c": (boundary_risk_info or {}).get("gap_to_next_bucket"),
        "boundary_risk_summary": (boundary_risk_info or {}).get("summary"),
        "boundary_margin_c": abs(boundary_margin_c) if boundary_margin_c is not None else None,
    }
    if forecast_tmax is None:
        return context

    try:
        calibration = load_normal_error_calibration(
            str(icao or "").upper(),
            target_local_date=target_local_date,
        )
        if calibration is None:
            context["probability_status"] = "missing_calibration"
            return context
        context["probabilities"] = bucket_probabilities_for_exact_strike(
            forecast_tmax_c=float(forecast_tmax),
            strike_c=float(strike),
            calibration=calibration,
        )
        context["probability_status"] = "available"
    except Exception as exc:
        context["probability_status"] = "error"
        context["probability_error"] = type(exc).__name__
    return context


def _trading_target_strike_from_forecast(predicted_max, observed_temp=None):
    predicted = _safe_float_or_none(predicted_max)
    observed = _safe_float_or_none(observed_temp)
    reference = predicted
    if reference is None:
        reference = observed
    elif observed is not None:
        reference = max(reference, observed)
    if reference is None:
        return None
    try:
        # Polymarket Tmax markets are bucket markets. The trading target should
        # be the expected settlement bucket, not the next unhit integer. If
        # Tokyo is projected to finish around 21.0°C after already touching
        # 21°C, the card must keep 21°C as the target instead of jumping to 22°C.
        return float(round_half_up(reference))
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
    market_leader = _market_leader_bucket_context(
        st.get("live_odds") or {},
        reference_bucket=market_reference.get("market_reference_bucket"),
        reference_value=_station_market_value_from_c(icao, market_reference.get("market_reference_max_c")),
        icao=icao,
    )
    reference_temp = market_reference.get("market_reference_max_c")
    if reference_temp is None:
        reference_temp = day_max if day_max is not None else current_temp
    return {
        "resolution_guard": resolution_guard,
        "market_reference": market_reference,
        "truth_contract": truth_contract,
        "market_leader": market_leader,
        "reference_temp": reference_temp,
        "reference_outcome": get_outcome(reference_temp, icao) if reference_temp is not None else None,
    }


def _station_truth_compact_note(icao, truth_contract, *, proxy_max_c=None):
    mode = str((truth_contract or {}).get("resolution_mode") or "")
    if mode != "wu_daily_history_finalized":
        return None
    ladder = str((truth_contract or {}).get("decision_ladder") or "")
    alert_status = str((truth_contract or {}).get("alert_status") or "")
    divergence_status = str((truth_contract or {}).get("source_divergence_status") or "")
    proxy_max = _safe_float_or_none(proxy_max_c if proxy_max_c is not None else truth_contract.get("proxy_max_c"))
    settlement_max = _safe_float_or_none(truth_contract.get("settlement_source_max_c"))
    canonical_max = _safe_float_or_none(truth_contract.get("canonical_max_c"))
    if ladder == "blocked_by_source_mismatch":
        proxy_text = _format_market_value(_station_market_value_from_c(icao, proxy_max), icao, decimals=1)
        settlement_text = _format_market_value(_station_market_value_from_c(icao, settlement_max), icao, decimals=1)
        return f"⚠️ mismatch {proxy_text} / рынок {settlement_text}"
    if alert_status == "pending_settlement_confirmation":
        return f"🧭 рынок {_format_market_value(_station_market_value_from_c(icao, settlement_max), icao, decimals=1)} (pending)"
    if alert_status == "proxy_observation_only":
        return "🧭 рынок ждёт confirm"
    if alert_status == "market_confirmed_max":
        return f"🧭 резолв {_format_market_value(_station_market_value_from_c(icao, canonical_max), icao, decimals=1)}"
    if divergence_status:
        return "⚠️ source review"
    return None


def _market_reference_compact_note(market_reference_state, *, day_max=None, icao=None):
    market_reference = (market_reference_state or {}).get("market_reference") or {}
    truth_contract = (market_reference_state or {}).get("truth_contract") or {}
    truth_note = build_temperature_truth_note(truth_contract, proxy_max_c=day_max)
    parts = []
    station_truth_note = _station_truth_compact_note(icao, truth_contract, proxy_max_c=day_max) if icao else None
    if station_truth_note:
        parts.append(station_truth_note)
    elif truth_note:
        parts.append(truth_note["compact"])
    market_leader_note = _market_leader_compact_note(market_reference_state)
    if market_leader_note:
        parts.append(market_leader_note)
    return f" | {' | '.join(parts)}" if parts else ""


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
    local_day, _ = get_station_local_day(icao)
    next_level = _safe_round(hot_signal.get("next_level_c"), 1)
    # PRE-ALERT is an operator nudge, not a tick-by-tick feed. Keep the key
    # intentionally broad so noisy state/signature changes cannot repeat the
    # same city/day/level card.
    stable_key = f"{local_day}|pre_alert|{next_level if next_level is not None else 'na'}"
    sent_keys = st.get("last_pre_alert_sent_keys")
    if not isinstance(sent_keys, dict):
        sent_keys = {}
    sent_keys = {str(k): float(v or 0.0) for k, v in sent_keys.items() if str(k).startswith(f"{local_day}|")}
    st["last_pre_alert_sent_keys"] = sent_keys
    now_ts = time.time()
    city_cooldown_ok = not last_alert_ts or now_ts - float(last_alert_ts or 0.0) >= PRECONFIRMATION_OPERATOR_COOLDOWN_SEC
    stable_key_already_sent = stable_key in sent_keys or st.get("last_pre_alert_stable_key") == stable_key
    if should_emit_preconfirmation_alert(
        previous_signature,
        previous_state,
        hot_signal,
        last_alert_ts=last_alert_ts,
    ) and city_cooldown_ok and not stable_key_already_sent and _preconfirmation_operator_alert_allowed(icao, hot_signal):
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
            st["last_pre_alert_ts"] = now_ts
            st["last_pre_alert_stable_key"] = stable_key
            sent_keys[stable_key] = now_ts
            st["last_pre_alert_sent_keys"] = sent_keys
            save_day_state()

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


def _hot_market_max_extra_passes():
    """Keep hot-market fast-pass lighter on constrained hosts by default."""
    raw = get_env("POLYMETEO_HOT_MARKET_MAX_EXTRA_PASSES", "")
    if str(raw).strip():
        try:
            return max(0, int(raw))
        except Exception:
            pass
    cpu_count = os.cpu_count() or 1
    return 1 if cpu_count <= 1 else 2


def _trade_feed_heartbeat_interval_sec():
    """Use gentler monitoring refresh defaults on single-CPU hosts."""
    raw = get_env("POLYMETEO_TRADE_FEED_HEARTBEAT_SEC", "")
    if str(raw).strip():
        try:
            return max(30, int(raw))
        except Exception:
            pass
    cpu_count = os.cpu_count() or 1
    return 180 if cpu_count <= 1 else 120


def _trade_feed_heartbeat_initial_delay_sec():
    """Avoid stacking heartbeat export on top of startup warmup on thin hosts."""
    raw = get_env("POLYMETEO_TRADE_FEED_HEARTBEAT_INITIAL_DELAY_SEC", "")
    if str(raw).strip():
        try:
            return max(0, int(raw))
        except Exception:
            pass
    cpu_count = os.cpu_count() or 1
    return 45 if cpu_count <= 1 else 20


def _heavy_init_initial_delay_sec():
    """Delay heavy cold-start bootstrap on thin hosts so warmup gets first pass."""
    raw = get_env("POLYMETEO_HEAVY_INIT_INITIAL_DELAY_SEC", "")
    if str(raw).strip():
        try:
            return max(0, int(raw))
        except Exception:
            pass
    cpu_count = os.cpu_count() or 1
    return 30 if cpu_count <= 1 else 0


def _trade_feed_refresh_every_cities_default():
    raw = get_env("POLYMETEO_SAFE_PREVIEW_REFRESH_EVERY_CITIES", "")
    if str(raw).strip():
        try:
            return max(1, int(raw))
        except Exception:
            pass
    cpu_count = os.cpu_count() or 1
    return 8 if cpu_count <= 1 else 6


def _trade_feed_refresh_every_sec_default():
    raw = get_env("POLYMETEO_TRADE_FEED_REFRESH_EVERY_SEC", "")
    if str(raw).strip():
        try:
            return max(30, int(raw))
        except Exception:
            pass
    cpu_count = os.cpu_count() or 1
    return 180 if cpu_count <= 1 else 120


def _trade_feed_odds_tail_refresh_limit():
    """Keep odds source health moving without re-enabling the heavy full refresh loop."""
    raw = get_env("POLYMETEO_TRADE_FEED_ODDS_TAIL_REFRESH_LIMIT", "")
    if str(raw).strip():
        try:
            return max(0, int(raw))
        except Exception:
            pass
    cpu_count = os.cpu_count() or 1
    return 1 if cpu_count <= 1 else 2


def _trade_feed_odds_tail_max_age_sec():
    raw = get_env("POLYMETEO_TRADE_FEED_ODDS_TAIL_MAX_AGE_SEC", "")
    if str(raw).strip():
        try:
            return max(300, int(raw))
        except Exception:
            pass
    return int(SOURCE_STALE_AFTER_SEC.get("odds", 1800))


def _refresh_trade_feed_odds_tail(limit=None, *, max_age_sec=None):
    """Lightweight stale-odds upkeep for the heartbeat path.

    This is intentionally much smaller than the legacy full odds refresher: it
    only nudges the stalest/highest-priority city rows so aggregate runtime
    source health does not stay stale for hours after startup.
    """
    if limit is None:
        limit = _trade_feed_odds_tail_refresh_limit()
    limit = max(0, int(limit or 0))
    if limit <= 0:
        return []

    max_age_sec = max(300, int(max_age_sec or _trade_feed_odds_tail_max_age_sec()))
    now_utc = datetime.now(timezone.utc)
    candidates = []
    for priority_index, icao in enumerate(_ordered_station_poll_icaos()):
        st = state.get(icao) or {}
        odds_status = str(st.get("odds_status") or "").strip()
        if odds_status == "inactive_market":
            continue
        live_odds = st.get("live_odds") or {}
        odds_updated_at = st.get("odds_updated_at")
        odds_last_checked_at = st.get("odds_last_checked_at")
        reference_dt = odds_updated_at or odds_last_checked_at
        quote_age_sec = None
        if reference_dt is not None:
            try:
                if getattr(reference_dt, "tzinfo", None) is None:
                    reference_dt = reference_dt.replace(tzinfo=timezone.utc)
                quote_age_sec = max(0, int((now_utc - reference_dt).total_seconds()))
            except Exception:
                quote_age_sec = None
        refresh_due = (
            odds_status in {"", "unknown", "cached_context_only", "fetch_failed", "needs_verification"}
            or not live_odds
            or quote_age_sec is None
            or quote_age_sec > max_age_sec
        )
        if not refresh_due:
            continue
        last_checked_age_sec = None
        if odds_last_checked_at is not None:
            try:
                checked_dt = odds_last_checked_at
                if getattr(checked_dt, "tzinfo", None) is None:
                    checked_dt = checked_dt.replace(tzinfo=timezone.utc)
                last_checked_age_sec = max(0, int((now_utc - checked_dt).total_seconds()))
            except Exception:
                last_checked_age_sec = None
        # Avoid hammering the same city when the heartbeat loops faster than the source TTL.
        if last_checked_age_sec is not None and last_checked_age_sec < min(600, max_age_sec):
            continue
        candidates.append(
            (
                0 if odds_status in {"fetch_failed", "needs_verification", "cached_context_only", "unknown", ""} else 1,
                0 if quote_age_sec is None else -quote_age_sec,
                priority_index,
                icao,
            )
        )

    refreshed = []
    for *_meta, icao in sorted(candidates)[:limit]:
        try:
            fetch_live_odds(icao, force=True)
            refreshed.append(icao)
        except Exception:
            continue
    return refreshed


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

    max_extra_passes = _hot_market_max_extra_passes()
    if max_extra_passes <= 0:
        return False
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
    market_leader_info = _market_leader_bucket_context(
        odds,
        reference_bucket=market_reference.get("market_reference_bucket"),
    )
    raw_metar_touch_info = _raw_metar_touch_context(
        icao,
        d,
        market_reference=market_reference,
        truth_contract=market_reference_state["truth_contract"],
        market_leader_info=market_leader_info,
    )
    weather_core_snapshot = st.get("last_weather_core")
    if not isinstance(weather_core_snapshot, dict) or weather_core_snapshot.get("local_date") != local_now.strftime("%Y-%m-%d"):
        weather_core_snapshot = _build_weather_core_snapshot(
            icao=icao,
            now_utc=now_utc,
            local_dt=local_now,
            current_temp=current_temp,
            day_max=st.get("day_max"),
            forecast_max=final_max,
            confidence=(forecast_decision or {}).get("confidence") or st.get("confidence"),
            forecast_source=(forecast_decision or {}).get("source"),
            locked=bool((forecast_decision or {}).get("locked")),
            model_avg=st.get("model_max_avg"),
            model_range=st.get("model_max_range"),
            model_maxes=st.get("model_maxes") or {},
            consensus_info=st.get("last_consensus_info") or {},
            parallel_consensus_info=st.get("last_parallel_consensus_info") or {},
            nowcast_info=st.get("last_nowcast_info") or {},
            boundary_risk_info=st.get("last_boundary_risk_info") or {},
            day_state_info=st.get("last_day_state_info") or {},
            regime_info=st.get("last_regime_info") or {},
            source_qc_info=st.get("last_source_qc_info") or {},
            source_reliability_info=st.get("last_source_reliability_info") or {},
            truth_contract=market_reference_state["truth_contract"],
        )
    if SERVER_SAFE_COLLECTOR_ONLY:
        city_label = public_station_label(icao)
        signal_payload = {
            "decision": "COLLECTOR_ONLY",
            "decision_reason": "server_safe_mode_redacted",
            "decision_score": None,
            "edge_pct": None,
            "contract_label": None,
            "last_signal": {},
            "best_signal": {},
        }
    else:
        city_label = cfg.get("name")
        signal_payload = {
            "decision": (st.get("last_decision_info") or {}).get("decision"),
            "decision_reason": (st.get("last_decision_info") or {}).get("reason"),
            "decision_score": _safe_round((st.get("last_decision_info") or {}).get("score"), 3),
            "anti_upper_neighbor_guard_active": bool((st.get("last_decision_info") or {}).get("anti_upper_neighbor_guard_active")),
            "anti_upper_neighbor_guard_level": (st.get("last_decision_info") or {}).get("anti_upper_neighbor_guard_level"),
            "anti_upper_neighbor_guard_reason": (st.get("last_decision_info") or {}).get("anti_upper_neighbor_guard_reason"),
            "contract_position": (st.get("last_decision_info") or {}).get("contract_position"),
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
        }

    return {
        "schema_version": 1,
        "timestamp_utc": now_utc.isoformat(timespec="seconds"),
        "local_date": local_now.strftime("%Y-%m-%d"),
        "local_time": local_now.strftime("%H:%M"),
        "icao": icao,
        "city": city_label,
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
            "market_leader": _json_safe(market_leader_info),
        },
        "raw_metar_touch": _json_safe(raw_metar_touch_info),
        "signals": signal_payload,
        "weather_core": _json_safe(weather_core_snapshot),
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
    "day_max_source_persisted_at_utc": None,
    "day_max_source_provider": None,
    "day_max_source_observation": None,
    "day_max_source_observation_id": None,
    "day_max_source_first_seen_at": None,
    "day_max_source_first_seen_status": "NO_EVIDENCE",
    "day_max_source_first_seen_by_id": {},
    "day_state_date":   None,
    "last_metar_raw":   "",
    "last_metar":       None,
    "last_good_metar_raw": "",
    "last_good_metar":  None,
    "last_good_metar_source": None,
    "last_good_metar_at": None,
    "last_good_metar_observation_id": None,
    "last_good_metar_first_seen_at": None,
    "last_good_metar_first_seen_status": "NO_EVIDENCE",
    "last_good_metar_first_seen_by_id": {},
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
    "last_max_alert_time": 0,    # persistent cooldown for "new day max" alerts
    "last_max_alert_key": None,  # local_date|temp key to suppress restart duplicates
    "last_max_alert_semantic_key": None,
    "last_max_alert_temp": None,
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
    "last_pre_alert_stable_key": None,
    "last_pre_alert_sent_keys": {},
    "last_weather_alert_ts": {},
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
        print(f"  📊 {public_station_label(icao)}: загружено {len(stats_from_file[icao])} записей истории")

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


def station_timezone_name(icao):
    cfg = STATIONS.get(str(icao or "").upper()) or {}
    return cfg.get("timezone") or cfg.get("tz") or "UTC"


def station_local_dt(icao, dt_utc=None):
    if dt_utc is None:
        dt_utc = datetime.now(timezone.utc)
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    tz_name = station_timezone_name(icao)
    if ZoneInfo is not None:
        try:
            return dt_utc.astimezone(ZoneInfo(tz_name))
        except Exception:
            pass
    cfg = STATIONS.get(str(icao or "").upper()) or {}
    offset = get_current_utc_offset(tz_name)
    if offset is None:
        offset = cfg.get("utc_offset", 0)
    return dt_utc.astimezone(timezone(timedelta(hours=float(offset))))


def station_seconds_until_local_close(icao, now_utc=None):
    local_dt = station_local_dt(icao, now_utc)
    next_midnight = (local_dt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    remaining = int((next_midnight - local_dt).total_seconds())
    return max(0, remaining - 1 if remaining > 0 else 0)


def station_observation_local_dt(icao, observation):
    obs_dt = None
    if isinstance(observation, dict):
        obs_dt = observation.get("obs_dt") or observation.get("observed_at_utc")
    if obs_dt is None:
        obs_dt = datetime.now(timezone.utc)
    if isinstance(obs_dt, str):
        try:
            obs_dt = datetime.fromisoformat(obs_dt.replace("Z", "+00:00"))
        except Exception:
            obs_dt = datetime.now(timezone.utc)
    return station_local_dt(icao, obs_dt)


def station_observation_local_date(icao, observation):
    local_dt = station_observation_local_dt(icao, observation)
    return local_dt.date().isoformat(), local_dt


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
    st["last_max_alert_time"] = 0
    st["last_max_alert_key"] = None
    st["last_max_alert_semantic_key"] = None
    st["last_max_alert_temp"] = None
    st["last_pre_alert_state"] = None
    st["last_pre_alert_signature"] = None
    st["last_pre_alert_ts"] = 0.0
    st["last_pre_alert_stable_key"] = None
    st["last_pre_alert_sent_keys"] = {}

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
MINUTE_CYCLE_FETCH_TIMEOUT_SEC = 4
MINUTE_CYCLE_FETCH_RETRIES = 0
BACKGROUND_MODEL_FETCH_TIMEOUT_SEC = 6
BACKGROUND_MODEL_FETCH_RETRIES = 0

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


def unified_signal_only_telegram_mode():
    return get_env_bool("POLYMETEO_UNIFIED_SIGNAL_ONLY_TG", False)


def send_tg(msg, chat_id=None, *, allow_signal_only=False):
    if not telegram_outbound_enabled():
        log_event_throttled(
            "UnifiedTG",
            "send_tg suppressed: telegram_outbound_disabled",
            throttle_key="UnifiedTG:telegram:send_tg:suppressed:telegram_outbound_disabled",
            window_sec=3600,
        )
        return
    if unified_signal_only_telegram_mode() and not allow_signal_only:
        log_event_throttled(
            "UnifiedTG",
            "send_tg suppressed: unified_signal_only_mode",
            throttle_key="UnifiedTG:telegram:send_tg:suppressed:signal_only",
            window_sec=3600,
        )
        return

    if chat_id:
        target_chats = [str(chat_id)]
    else:
        with _chat_state_lock:
            target_chats = sorted(KNOWN_CHAT_IDS) or ([str(TELEGRAM_CHAT_ID)] if TELEGRAM_CHAT_ID else [])

    for target_chat in target_chats:
        for part in split_telegram_message(msg):
            send_telegram(part, chat_id=target_chat, source="UnifiedTG")


def _operator_target_strike_token(value):
    number = _safe_float_or_none(value)
    if number is None:
        return None
    return f"{float(round(number)):.1f}"


def _operator_center_token(value):
    number = _safe_float_or_none(value)
    if number is None:
        return None
    if _scenario_center_is_wait_zone(number):
        return f"{number:.1f}"
    return _operator_target_strike_token(number)


def _operator_target_date_token(value):
    text = str(value or "").strip()
    if not text:
        return None
    return text.replace("-", "")


def _operator_target_date_from_token(token):
    text = str(token or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[0:4]}-{text[4:6]}-{text[6:8]}"
    return text or None


def _station_shadow_trade_context(icao):
    code = str(icao or "").upper()
    st = state.get(code) or {}
    metar = st.get("last_metar") or st.get("last_good_metar") or {}
    current_temp = _safe_float_or_none(
        metar.get("temp_c")
        if isinstance(metar, dict)
        else None
    )
    if current_temp is None:
        current_temp = _safe_float_or_none(st.get("current_temp") or st.get("temperature_c"))
    day_max = _safe_float_or_none(st.get("day_max"))
    day_state = st.get("last_day_state_info") or {}
    source_qc = st.get("last_source_qc_info") or {}
    remaining_gain = _safe_float_or_none(day_state.get("remaining_gain"))
    bot_target = _safe_float_or_none(
        st.get("predicted_max")
        or st.get("forecast_max_c")
        or st.get("model_max_avg")
    )
    observed = day_max if day_max is not None else current_temp
    if bot_target is None and observed is not None and remaining_gain is not None:
        bot_target = observed + remaining_gain
    if bot_target is None:
        bot_target = observed
    target_strike = _safe_float_or_none(st.get("target_strike"))
    if target_strike is None:
        target_strike = _trading_target_strike_from_forecast(bot_target, observed)
    target_date = (
        st.get("last_observation_local_date")
        or st.get("day_state_date")
        or get_station_local_day(code)[0]
    )
    return {
        "icao": code,
        "current_temp": current_temp,
        "dew_point": _safe_float_or_none(
            metar.get("dewpoint_c") if isinstance(metar, dict) else None
        ),
        "day_max": day_max,
        "bot_target": bot_target,
        "market_strike": target_strike,
        "target_local_date": target_date,
        "bias": day_state.get("trading_bias") or day_state.get("bias"),
        "source_quality_grade": source_qc.get("source_quality_grade"),
    }


def _track_date_from_row(row):
    if not isinstance(row, dict):
        return ""
    return str(
        row.get("target_local_date")
        or row.get("local_date")
        or row.get("trade_date")
        or row.get("date")
        or ""
    )


def _risk_sizing_context(row):
    row = row if isinstance(row, dict) else {}
    grade = str(row.get("source_quality_grade") or "?").strip().upper()[:1] or "?"
    units = {"A": 3.0, "B": 1.5, "C": 0.5, "D": 0.0}.get(grade, 0.0)
    side = "NO" if str(row.get("trading_bias") or "").strip() == "avoid_upper_tail" else "YES"
    rr_label = "OK"

    quote = None
    try:
        quote = get_cached_market_quote(
            row.get("icao"),
            _safe_float_or_none(row.get("target_strike") or row.get("market_strike")),
            _track_date_from_row(row),
            side=side,
        )
    except Exception:
        quote = None

    if quote is not None:
        yes_price = _safe_float_or_none(getattr(quote, "yes_price", None) or getattr(quote, "display_price", None))
        no_price = _safe_float_or_none(getattr(quote, "no_price", None))
        if no_price is None and yes_price is not None:
            no_price = max(0.0, min(1.0, 1.0 - yes_price))
        if side == "NO" and no_price is not None and no_price >= 0.80:
            rr_label = "POOR R/R"
            units = 0.0
            grade = "D"
        elif side == "YES" and yes_price is not None and yes_price <= 0.10:
            rr_label = "DEAD MONEY"
            units = 0.0
            grade = "D"

    if row.get("force_no_trade"):
        units = 0.0
        grade = "D"
        rr_label = str(row.get("force_reason") or rr_label or "NO TRADE")

    return {
        "side": side,
        "grade": grade,
        "units": units,
        "usd": units * BASE_UNIT_USD,
        "rr_label": rr_label,
    }


def _update_tmin_physics_state(*_args, **_kwargs):
    return None


def _station_local_peak_lock_allowed(*_args, **_kwargs):
    return False


def _station_scenario_center_context(icao, ctx=None):
    code = str(icao or "").upper()
    st = state.get(code) or {}
    snapshot = st.get("last_weather_snapshot") if isinstance(st.get("last_weather_snapshot"), dict) else {}
    ctx = ctx or _station_shadow_trade_context(code)
    base = _safe_float_or_none(
        snapshot.get("forecast_max_c")
        or snapshot.get("projected_tmax")
        or snapshot.get("predicted_max")
        or ctx.get("bot_target")
        or st.get("predicted_max")
        or st.get("model_max_avg")
    )
    consensus = _safe_float_or_none(
        snapshot.get("parallel_consensus_max_c")
        or (st.get("last_parallel_consensus_info") or {}).get("consensus_max")
    )
    mc_p50 = _safe_float_or_none(
        snapshot.get("monte_carlo_p50_tmax_c")
        or snapshot.get("mc_p50_tmax_c")
    )
    candidates = [value for value in (consensus, mc_p50) if value is not None]
    source = "base"
    center = base
    if candidates:
        warm_center = max(candidates)
        if base is None or warm_center - base >= 0.5:
            center = warm_center
            source = "scenario"
    if center is None:
        center = _safe_float_or_none(ctx.get("market_strike") or ctx.get("day_max") or ctx.get("current_temp"))
        source = "fallback"
    return {
        "center_c": center,
        "base_c": base,
        "consensus_c": consensus,
        "mc_p50_c": mc_p50,
        "source": source,
        "current_c": ctx.get("current_temp"),
        "day_max_c": ctx.get("day_max"),
        "market_strike_c": ctx.get("market_strike"),
    }


def _format_scenario_center_button(center_info):
    center = _safe_float_or_none((center_info or {}).get("center_c"))
    if center is None:
        return "🎯 Центр T?"
    if _scenario_center_is_wait_zone(_scenario_center_bucket_value(center)):
        return f"🎯 Центр {_format_scenario_center_between_buckets(center)}"
    return f"🎯 Центр {_format_scenario_center_bucket(center)}"


def _scenario_center_bucket_value(center):
    value = _safe_float_or_none(center)
    if value is None:
        return None
    lower = math.floor(value)
    fraction = value - lower
    if abs(fraction - 0.5) < 1e-9:
        return lower + 0.5
    if fraction > 0.5:
        return float(lower + 1)
    return float(lower)


def _scenario_center_is_wait_zone(value):
    number = _safe_float_or_none(value)
    if number is None:
        return False
    return abs((number - math.floor(number)) - 0.5) < 1e-9


def _scenario_center_adjacent_buckets(value):
    number = _safe_float_or_none(value)
    if number is None:
        return None, None
    lower = math.floor(number)
    return float(lower), float(lower + 1)


def _format_scenario_center_between_buckets(center):
    bucket = _scenario_center_bucket_value(center)
    lower, upper = _scenario_center_adjacent_buckets(bucket)
    if lower is None or upper is None:
        return "между бакетами"
    return f"{int(lower)}/{int(upper)}°C"


def _format_scenario_center_bucket(center):
    value = _scenario_center_bucket_value(center)
    if value is None:
        return "T?"
    if _scenario_center_is_wait_zone(value):
        return "между " + _format_scenario_center_between_buckets(value)
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value))}°C"
    return f"{value:.1f}°C"


def _scenario_center_callback_answer(icao):
    info = _station_scenario_center_context(icao)
    center = _safe_float_or_none(info.get("center_c"))
    day_max = _safe_float_or_none(info.get("day_max_c"))
    strike = _safe_float_or_none(info.get("market_strike_c"))
    if center is None:
        return "Сценарный центр пока не посчитан."
    bucket = _scenario_center_bucket_value(center)
    if _scenario_center_is_wait_zone(bucket):
        parts = [
            f"Центр: {center:.1f}°C → {_format_scenario_center_bucket(center)}",
            "это не бакет Polymarket, лучше WAIT",
        ]
    else:
        parts = [f"Центр: {center:.1f}°C → {_format_scenario_center_bucket(center)}"]
    if day_max is not None:
        parts.append(f"факт {day_max:.1f}°C")
    if strike is not None:
        parts.append(f"цель {strike:.1f}°C")
    return " · ".join(parts)


def _log_scenario_center_click(icao, center_text, date_token):
    code = str(icao or "").upper()
    ctx = _station_shadow_trade_context(code)
    info = _station_scenario_center_context(code, ctx=ctx)
    center = _safe_float_or_none(info.get("center_c"))
    center_bucket = _safe_float_or_none(center_text)
    if center_bucket is None and center is not None:
        center_bucket = _scenario_center_bucket_value(center)
    center_wait_zone = _scenario_center_is_wait_zone(center_bucket)
    logged_market_strike = None if center_wait_zone else center_bucket
    lower_bucket, upper_bucket = _scenario_center_adjacent_buckets(center_bucket)
    target_local_date = _operator_target_date_from_token(date_token)
    pressed_at_utc = datetime.now(timezone.utc)
    press_context = _operator_button_press_context(
        code,
        pressed_at_utc,
        logged_market_strike,
        target_local_date,
        None,
    )
    return log_operator_shadow_trade(
        icao=code,
        action="CENTER",
        market_side=None,
        market_kind="scenario_center",
        entry_temp=ctx.get("current_temp"),
        day_max_at_entry=ctx.get("day_max"),
        bot_target=center,
        market_strike=logged_market_strike,
        target_local_date=target_local_date,
        bias=ctx.get("bias"),
        source_quality_grade=ctx.get("source_quality_grade"),
        extra={
            "scenario_center_raw_c": center,
            "scenario_center_bucket_c": logged_market_strike,
            "scenario_center_between_buckets": center_wait_zone,
            "scenario_center_between_c": center_bucket if center_wait_zone else None,
            "scenario_center_lower_bucket_c": lower_bucket if center_wait_zone else None,
            "scenario_center_upper_bucket_c": upper_bucket if center_wait_zone else None,
            "scenario_center_source": info.get("source"),
            "scenario_base_c": info.get("base_c"),
            "scenario_consensus_c": info.get("consensus_c"),
            "scenario_mc_p50_c": info.get("mc_p50_c"),
            "market_target_strike_c": ctx.get("market_strike"),
        },
        **press_context,
    )


def get_cached_market_quote(icao, strike, target_date=None, side="YES"):
    odds = get_odds(icao) or {}
    implied, label = _market_implied_for_target(odds, strike)
    if implied is None:
        return None
    yes_price = max(0.0, min(1.0, implied))
    no_price = max(0.0, min(1.0, 1.0 - yes_price))
    display_price = no_price if str(side or "").upper() == "NO" else yes_price

    class Quote:
        pass

    quote = Quote()
    quote.display_price = display_price
    quote.yes_price = yes_price
    quote.no_price = no_price
    quote.display_pool_size = None
    quote.contract_label = label
    return quote


def _operator_odds_updated_at_iso(icao):
    updated = (state.get(str(icao or "").upper()) or {}).get("odds_updated_at")
    if isinstance(updated, datetime):
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        return updated.astimezone(timezone.utc).isoformat(timespec="seconds")
    return str(updated) if updated else None


def _operator_button_press_context(icao, pressed_at_utc, strike, target_date, market_side):
    code = str(icao or "").upper()
    cfg = STATIONS.get(code) or {}
    offset = None
    try:
        offset = get_current_utc_offset(cfg.get("tz"))
    except Exception:
        offset = None
    if offset is None:
        offset = cfg.get("utc_offset")

    local_iso = None
    offset_float = _safe_float_or_none(offset)
    if offset_float is not None:
        local_tz = timezone(timedelta(hours=offset_float))
        local_iso = pressed_at_utc.astimezone(local_tz).isoformat(timespec="seconds")

    quote = get_cached_market_quote(code, strike, target_date, side=market_side or "YES")
    yes_price = _safe_float_or_none(getattr(quote, "yes_price", None)) if quote else None
    no_price = _safe_float_or_none(getattr(quote, "no_price", None)) if quote else None
    market_side_text = str(market_side or "").upper()
    if market_side_text == "YES":
        market_price = yes_price
    elif market_side_text == "NO":
        market_price = no_price
    else:
        market_price = None

    return {
        "button_pressed_at_utc": pressed_at_utc.isoformat(timespec="seconds"),
        "button_pressed_at_local": local_iso,
        "station_timezone": cfg.get("tz"),
        "station_utc_offset_hours": offset_float,
        "market_price_at_press": market_price,
        "market_yes_price_at_press": yes_price,
        "market_no_price_at_press": no_price,
        "market_contract_label_at_press": getattr(quote, "contract_label", None) if quote else None,
        "odds_updated_at_utc": _operator_odds_updated_at_iso(code),
    }


def _resolve_micro_entry_icao(token):
    raw = str(token or "").strip()
    if not raw:
        return None
    upper = raw.upper()
    if upper in STATIONS:
        return upper
    key = re.sub(r"[^a-zа-я0-9_-]", "", raw.lower().lstrip("/"))
    if key in COMMAND_TO_ICAO:
        return COMMAND_TO_ICAO[key]
    for icao, cfg in STATIONS.items():
        cmd = str(cfg.get("cmd") or "").lower()
        city = str(cfg.get("polymarket_city") or "").lower()
        name = re.sub(r"[^a-zа-я0-9]", "", str(cfg.get("name") or "").lower())
        if key in {cmd, city, city.replace("-", ""), name}:
            return icao
    return None


def _micro_entry_default_local_date(icao):
    cfg = STATIONS.get(str(icao or "").upper()) or {}
    tz_name = cfg.get("tz")
    if ZoneInfo is not None and tz_name:
        try:
            return datetime.now(timezone.utc).astimezone(ZoneInfo(tz_name)).date().isoformat()
        except Exception:
            pass
    offset = None
    try:
        offset = get_current_utc_offset(tz_name)
    except Exception:
        offset = None
    if offset is None:
        offset = cfg.get("utc_offset") or 0
    return (datetime.now(timezone.utc) + timedelta(hours=float(offset))).date().isoformat()


def _micro_entry_weather_context(icao):
    code = str(icao or "").upper()
    st = state.get(code) or {}
    current_temp = _safe_float_or_none(st.get("wu_temp"))
    if current_temp is None:
        metar = st.get("last_metar") or st.get("last_good_metar")
        if metar:
            try:
                current_temp, _ = get_temp(metar)
            except Exception:
                current_temp = None
    return {
        "current_temp_c": current_temp,
        "day_max_c": _safe_float_or_none(st.get("day_max")),
        "day_max_time_local": st.get("day_max_time_local"),
        "odds_updated_at_utc": _operator_odds_updated_at_iso(code),
    }


def handle_micro_entry_command(chat_id, text):
    parsed, error = parse_micro_entry_text(text)
    if error:
        return error

    icao = _resolve_micro_entry_icao(parsed.get("city_token"))
    if not icao:
        return f"Не понял город `{parsed.get('city_token')}`.\n\n{format_micro_entry_help()}"

    local_date = parsed.get("local_date") or _micro_entry_default_local_date(icao)
    bucket = parsed.get("bucket_c")
    side = parsed.get("side")
    pressed_at_utc = datetime.now(timezone.utc).replace(microsecond=0)
    cfg = STATIONS.get(icao) or {}
    operator_ctx = _operator_button_press_context(icao, pressed_at_utc, bucket, local_date, side)
    weather_ctx = _micro_entry_weather_context(icao)
    desk_ctx = today_strategy_desk_context_for(icao, local_date, target_bucket=bucket)
    risk_ctx = herbie_risk_context_for(icao, local_date, target_bucket=bucket)

    row = {
        "timestamp_utc": pressed_at_utc.isoformat(),
        "chat_id": str(chat_id),
        "raw_command": text,
        "icao": icao,
        "city": cfg.get("name") or icao,
        "local_date": local_date,
        "bucket_c": bucket,
        "side": side,
        "price": parsed.get("price"),
        "stake_usd": parsed.get("stake_usd"),
        "extra_tokens": parsed.get("extra_tokens") or [],
        "price_is_operator_entered": True,
        "market_yes_price_at_log": operator_ctx.get("market_yes_price_at_press"),
        "market_no_price_at_log": operator_ctx.get("market_no_price_at_press"),
        "market_contract_label_at_log": operator_ctx.get("market_contract_label_at_press"),
        "button_pressed_at_local": operator_ctx.get("button_pressed_at_local"),
        "station_timezone": operator_ctx.get("station_timezone"),
        "current_temp_c": weather_ctx.get("current_temp_c"),
        "day_max_c": weather_ctx.get("day_max_c"),
        "day_max_time_local": weather_ctx.get("day_max_time_local"),
        "today_desk": desk_ctx,
        "herbie_risk": risk_ctx,
    }
    saved = append_micro_entry(row)
    context_line = ""
    if weather_ctx.get("current_temp_c") is not None or weather_ctx.get("day_max_c") is not None:
        context_line = (
            f"\nКонтекст: сейчас {weather_ctx.get('current_temp_c')}°C, "
            f"max {weather_ctx.get('day_max_c')}°C."
        )
    return format_micro_entry_confirmation(saved) + context_line


def _paper_trade_quote_price(icao, strike, target_local_date, side):
    quote = get_cached_market_quote(icao, strike, target_local_date, side=side)
    if not quote:
        return None
    side_text = str(side or "").upper()
    if side_text == "NO":
        return _safe_float_or_none(getattr(quote, "no_price", None))
    if side_text == "YES":
        return _safe_float_or_none(getattr(quote, "yes_price", None))
    return _safe_float_or_none(getattr(quote, "display_price", None))


def _build_paper_trade_entry_row(chat_id, *, icao, bucket, side, local_date, price, stake_usd):
    code = str(icao or "").upper()
    pressed_at_utc = datetime.now(timezone.utc).replace(microsecond=0)
    cfg = STATIONS.get(code) or {}
    operator_ctx = _operator_button_press_context(code, pressed_at_utc, bucket, local_date, side)
    weather_ctx = _micro_entry_weather_context(code)
    desk_ctx = today_strategy_desk_context_for(code, local_date, target_bucket=bucket)
    risk_ctx = herbie_risk_context_for(code, local_date, target_bucket=bucket)
    return {
        "timestamp_utc": pressed_at_utc.isoformat(),
        "chat_id": str(chat_id),
        "raw_command": None,
        "icao": code,
        "city": cfg.get("name") or code,
        "local_date": local_date,
        "bucket_c": bucket,
        "side": side,
        "price": price,
        "stake_usd": stake_usd,
        "extra_tokens": [],
        "price_is_operator_entered": False,
        "price_source": "cached_polymarket_odds",
        "source": "telegram_paper_trade_ticket",
        "mode": "paper_micro_live",
        "paper_execution": True,
        "execution_logged_only": True,
        "no_auto_execution": True,
        "real_polymarket_order_sent": False,
        "market_yes_price_at_log": operator_ctx.get("market_yes_price_at_press"),
        "market_no_price_at_log": operator_ctx.get("market_no_price_at_press"),
        "market_contract_label_at_log": operator_ctx.get("market_contract_label_at_press"),
        "button_pressed_at_local": operator_ctx.get("button_pressed_at_local"),
        "station_timezone": operator_ctx.get("station_timezone"),
        "current_temp_c": weather_ctx.get("current_temp_c"),
        "day_max_c": weather_ctx.get("day_max_c"),
        "day_max_time_local": weather_ctx.get("day_max_time_local"),
        "today_desk": desk_ctx,
        "herbie_risk": risk_ctx,
    }


def _paper_trade_candidate_buckets(icao, *, fallback_bucket=None):
    ctx = _station_shadow_trade_context(icao)
    anchor = None
    current_temp = _safe_float_or_none(ctx.get("current_temp"))
    day_max = _safe_float_or_none(ctx.get("day_max"))
    if current_temp is not None and day_max is not None:
        anchor = max(current_temp, day_max)
    elif day_max is not None:
        anchor = day_max
    elif current_temp is not None:
        anchor = current_temp
    else:
        anchor = _safe_float_or_none(fallback_bucket)

    buckets = build_micro_bucket_candidates(anchor, upper_count=2)
    if not buckets and fallback_bucket is not None:
        buckets = build_micro_bucket_candidates(fallback_bucket, upper_count=2)

    unique_buckets = []
    seen = set()
    for bucket in buckets:
        token = _operator_target_strike_token(bucket)
        if token and token not in seen:
            seen.add(token)
            unique_buckets.append(float(bucket))
    return unique_buckets


def _build_paper_trade_keyboard_row(icao):
    ctx = _station_shadow_trade_context(icao)
    buckets = _paper_trade_candidate_buckets(icao, fallback_bucket=ctx.get("market_strike"))
    strike_token = _operator_target_strike_token(buckets[0] if buckets else ctx.get("market_strike"))
    date_token = _operator_target_date_token(ctx.get("target_local_date"))
    if not strike_token or not date_token:
        return []
    target_local_date = _operator_target_date_from_token(date_token)
    menu_data = build_menu_callback_data(icao, strike_token, target_local_date)
    if not menu_data:
        return []
    if len(buckets) >= 2:
        text = f"🧪 Micro {format_bucket_label(buckets[0])}-{format_bucket_label(buckets[-1])}"
    else:
        text = "🧪 Micro $1"
    return [{"text": text, "callback_data": menu_data}]


def _handle_paper_trade_ticket_callback(callback_id, chat_id, data):
    ticket = parse_trade_ticket_callback(data)
    if not ticket:
        return False
    if ticket.get("kind") == "cancel":
        answer_callback(callback_id, "Paper ticket отменён.")
        return True

    icao = str(ticket.get("icao") or "").upper()
    side = str(ticket.get("side") or "").upper()
    bucket = ticket.get("bucket_c")
    local_date = ticket.get("local_date")
    stake_usd = ticket.get("stake_usd") or DEFAULT_PAPER_STAKE_USD
    cfg = STATIONS.get(icao) or {}

    if ticket.get("kind") == "menu":
        buckets = _paper_trade_candidate_buckets(icao, fallback_bucket=bucket)
        if not buckets:
            buckets = [bucket]
        keyboard = {"inline_keyboard": []}
        for candidate in buckets:
            yes_data = build_ticket_callback_data(icao, "YES", candidate, local_date)
            no_data = build_ticket_callback_data(icao, "NO", candidate, local_date)
            row = []
            label = format_bucket_label(candidate)
            if yes_data:
                row.append({"text": f"YES {label}", "callback_data": yes_data})
            if no_data:
                row.append({"text": f"NO {label}", "callback_data": no_data})
            if row:
                keyboard["inline_keyboard"].append(row)
        keyboard["inline_keyboard"].append([{"text": "Отмена", "callback_data": "ptcancel"}])
        bucket_text = " / ".join(format_bucket_label(candidate) for candidate in buckets)
        tg_api(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": (
                    "🧪 Micro paper вход\n"
                    f"{cfg.get('name') or icao} / {icao} · {local_date}\n"
                    f"Бакеты: {bucket_text}\n"
                    "Выбери сторону. Реальный ордер в Polymarket не отправляется."
                ),
                "reply_markup": keyboard,
            },
        )
        answer_callback(callback_id, "Micro menu открыт.")
        return True

    price = _paper_trade_quote_price(icao, bucket, local_date, side)

    if ticket.get("kind") == "ticket":
        if price is None:
            answer_callback(callback_id, "Нет свежей цены для paper-ticket.")
            return True
        confirm_data = build_execute_callback_data(
            icao,
            side,
            bucket,
            local_date,
            stake_usd=stake_usd,
        )
        if not confirm_data:
            answer_callback(callback_id, "Не смог собрать paper-ticket.")
            return True
        keyboard = {
            "inline_keyboard": [
                [
                    {"text": f"✅ Paper {side} ${float(stake_usd):.0f}", "callback_data": confirm_data},
                    {"text": "Отмена", "callback_data": "ptcancel"},
                ]
            ]
        }
        tg_api(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": build_paper_ticket_text(
                    city=cfg.get("name") or icao,
                    icao=icao,
                    side=side,
                    bucket_c=bucket,
                    local_date=local_date,
                    price=price,
                    stake_usd=stake_usd,
                ),
                "reply_markup": keyboard,
            },
        )
        answer_callback(callback_id, "Paper-ticket создан.")
        return True

    if ticket.get("kind") == "execute":
        if price is None:
            answer_callback(callback_id, "Нет свежей цены, paper entry не записан.")
            return True
        row = _build_paper_trade_entry_row(
            chat_id,
            icao=icao,
            bucket=bucket,
            side=side,
            local_date=local_date,
            price=round(float(price), 6),
            stake_usd=stake_usd,
        )
        saved = append_micro_entry(row)
        answer_callback(callback_id, "Paper entry записан.")
        send_tg(format_micro_entry_confirmation(saved) + "\nPaper-mode: реальный ордер не отправлялся.", chat_id)
        return True

    return False


def _format_shadow_trade_button(label, strike, quote=None):
    strike_text = f"{float(strike):.1f}°C"
    if quote is None:
        return f"{label} ({strike_text})"
    price = _safe_float_or_none(getattr(quote, "display_price", None))
    pool = _safe_float_or_none(getattr(quote, "display_pool_size", None))
    if price is None:
        return f"{label} ({strike_text})"
    text = f"{label} {strike_text} | {price * 100:.0f}¢"
    if pool is not None:
        text += f" | ${pool / 1000:.1f}k"
    return text


def _build_shadow_trade_keyboard_row(icao):
    ctx = _station_shadow_trade_context(icao)
    strike_token = _operator_target_strike_token(ctx.get("market_strike"))
    date_token = _operator_target_date_token(ctx.get("target_local_date"))
    if not strike_token or not date_token:
        return []
    strike = float(strike_token)
    yes_quote = get_cached_market_quote(icao, strike, ctx.get("target_local_date"), side="YES")
    center_info = _station_scenario_center_context(icao, ctx=ctx)
    center_token = _operator_center_token(_scenario_center_bucket_value(center_info.get("center_c"))) or strike_token
    return [
        {
            "text": _format_shadow_trade_button("🟢 YES", strike, yes_quote),
            "callback_data": f"shdw_{str(icao).upper()}_buy_{strike_token}_{date_token}",
        },
        {
            "text": _format_scenario_center_button(center_info),
            "callback_data": f"shdw_{str(icao).upper()}_center_{center_token}_{date_token}",
        },
        {
            "text": f"👀 WAIT ({strike_token}°C)",
            "callback_data": f"shdw_{str(icao).upper()}_wait_{strike_token}_{date_token}",
        },
    ]


def _handle_shadow_trade_callback(callback_id, data):
    text = str(data or "")
    if text.startswith("shdm_"):
        answer_callback(callback_id, "MIN Engine отключён: сделка не записана.")
        return True
    center_match = re.match(r"^shdw_([A-Z0-9]{4})_center_(-?\d+(?:\.\d+)?)_(\d{8})$", text)
    if center_match:
        icao, center_text, date_token = center_match.groups()
        _log_scenario_center_click(icao, center_text, date_token)
        answer_callback(callback_id, _scenario_center_callback_answer(icao))
        return True
    match = re.match(r"^shdw_([A-Z0-9]{4})_(buy|yes|no|wait)_(-?\d+(?:\.\d+)?)_(\d{8})$", text)
    if not match:
        return False
    icao, raw_action, strike_text, date_token = match.groups()
    ctx = _station_shadow_trade_context(icao)
    action = "WAIT" if raw_action == "wait" else "BUY"
    market_side = None
    if raw_action in {"buy", "yes"}:
        market_side = "YES"
    elif raw_action == "no":
        market_side = "NO"
    strike = _safe_float_or_none(strike_text)
    target_local_date = _operator_target_date_from_token(date_token)
    pressed_at_utc = datetime.now(timezone.utc)
    press_context = _operator_button_press_context(
        icao,
        pressed_at_utc,
        strike,
        target_local_date,
        market_side,
    )
    payload = log_operator_shadow_trade(
        icao=icao,
        action=action,
        market_side=market_side,
        market_kind="tmax",
        entry_temp=ctx.get("current_temp"),
        day_max_at_entry=ctx.get("day_max"),
        bot_target=ctx.get("bot_target"),
        market_strike=strike,
        target_local_date=target_local_date,
        bias=ctx.get("bias"),
        source_quality_grade=ctx.get("source_quality_grade"),
        **press_context,
    )
    if action == "WAIT":
        answer_callback(callback_id, "Наблюдение записано.")
    else:
        side = payload.get("market_side") or market_side or "YES"
        answer_callback(callback_id, f"Shadow Trade: {side} TMAX {float(strike):.1f}°C записан.")
    return True


def send_station_analysis_card(icao, chat_id=None, detailed=False):
    legacy_state_only = str(icao or "").upper() not in STATIONS and str(icao or "").upper() in state
    if not is_telegram_active_icao(icao) and not legacy_state_only:
        if chat_id is not None:
            send_tg(build_telegram_city_pause_notice(icao), chat_id)
        return
    msg = _render_operator_trader_dashboard_card(icao) if legacy_state_only else build_station_analysis(icao, detailed=detailed)
    keyboard_rows = []
    if not legacy_state_only:
        trade_row = _build_shadow_trade_keyboard_row(icao)
        if trade_row:
            keyboard_rows.append(trade_row)
        paper_trade_row = _build_paper_trade_keyboard_row(icao)
        if paper_trade_row:
            keyboard_rows.append(paper_trade_row)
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
        dist_str = rounding_risk_str(ref_t, thrs, icao) if ref_t is not None else "?"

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
        dm_str += _market_reference_compact_note(market_reference_state, day_max=dm, icao=icao)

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
                {"text": "🌅 Брифинг",            "callback_data": "morning_brief"},
                {"text": "⏱ Окна",               "callback_data": "trading_windows"},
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


def send_signal_only_notice(chat_id=None):
    send_tg(
        "Подключено. Бот работает в signal-only режиме: здесь приходят только сигналы новой головы.",
        chat_id,
        allow_signal_only=True,
    )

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

def _physics_gate_log(*_args, **_kwargs):
    return None


def _metar_cloud_cover_category(raw, sky, cavok):
    raw_text = str(raw or "").upper()
    if cavok or " NCD " in f" {raw_text} " or " NSC " in f" {raw_text} ":
        return "CLR"
    prefixes = [str(item or "")[:3] for item in (sky or [])]
    if "OVC" in prefixes:
        return "OVC"
    if "BKN" in prefixes:
        return "BKN"
    if "SCT" in prefixes:
        return "SCT"
    if "FEW" in prefixes:
        return "FEW"
    return "CLR" if not prefixes else prefixes[0]


def _metar_weather_description_ru(raw, cloud_cover_category, phenomena):
    phenomena_text = " ".join(str(item or "").upper() for item in (phenomena or []))
    if "RA" in phenomena_text:
        intensity = "Небольшой дождь" if "-" in phenomena_text else "Дождь"
        if cloud_cover_category in {"BKN", "OVC"}:
            return f"{intensity}, облачно"
        return intensity
    if cloud_cover_category in {"BKN", "OVC"}:
        return "Облачно, без осадков"
    if cloud_cover_category == "SCT":
        return "Переменная облачность, без осадков"
    if cloud_cover_category in {"FEW", "CLR"}:
        return "Ясно, хорошая видимость"
    return "Без существенных явлений"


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
        try:
            now_for_obs = datetime.now(timezone.utc)
            obs_day = int(m.group(1))
            obs_hour = int(m.group(2))
            obs_minute = int(m.group(3))
            candidate = now_for_obs.replace(day=min(obs_day, 28), hour=obs_hour, minute=obs_minute, second=0, microsecond=0)
            if obs_day <= 28:
                d["obs_dt"] = candidate
        except Exception:
            d["obs_dt"] = None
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
        d["temp_dewpoint_token"] = m.group(0)
        d["temp_c"]     = (-1 if m.group(1)=='M' else 1) * int(m.group(2))
        d["dewpoint_c"] = (-1 if m.group(3)=='M' else 1) * int(m.group(4))
        if d["temp_c"] is not None and d["dewpoint_c"] is not None and d["temp_c"] < d["dewpoint_c"]:
            _physics_gate_log("metar_temp_below_dewpoint", icao, raw)
            return None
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
        r'(?<!\w)(-|\+)?(TSRA|SHRA|RA|SN|TS|BR|FG|DZ|SH)(?!\w)', raw
    )]
    d["dew_point"] = d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"]
    d["wind_speed_knots"] = d["wind_kt"]
    d["cloud_cover_category"] = _metar_cloud_cover_category(raw, d["sky"], d["cavok"])
    d["weather_description_ru"] = _metar_weather_description_ru(raw, d["cloud_cover_category"], d["phenomena"])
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


def _apply_operator_lesson_temperature_overrides(
    *,
    icao,
    contract,
    current_value,
    observed_daymax,
    raw_forecast,
    raw_hours,
    past_peak,
    peak_locked,
    factors,
):
    """Apply small named operator lessons as conservative forecast caps.

    These lessons are not a replacement for Quant Memory; they are explicit
    post-mortem filters for repeated physical traps the Operator has identified.
    """
    station = str(icao or "").upper()
    if station != "EGLC":
        return contract
    if past_peak or peak_locked or contract.get("closeout_mode"):
        return contract

    cloud_penalty = _safe_float_or_none((factors or {}).get("cloud_penalty"))
    daymax = _safe_float_or_none(observed_daymax)
    forecast = _safe_float_or_none(raw_forecast)
    current = _safe_float_or_none(current_value)
    hours_left = _safe_float_or_none(raw_hours)
    if cloud_penalty is None or cloud_penalty > -0.8:
        return contract
    if daymax is None or forecast is None:
        return contract
    if forecast - daymax < 2.0:
        return contract
    if current is not None and current > daymax + 0.7:
        return contract
    if hours_left is not None and hours_left > 5.0:
        return contract

    capped_display = max(daymax, current if current is not None else daymax) + 1.0
    previous_display = _safe_float_or_none(contract.get("display_tmax"))
    if previous_display is not None and previous_display > capped_display:
        contract["operator_lesson_original_display_tmax"] = round(previous_display, 1)
        contract["display_tmax"] = round(capped_display, 1)
        contract["operator_lesson_cap_c"] = round(capped_display, 1)

    flags = list(contract.get("conflict_flags") or [])
    if OPERATOR_LESSON_LONDON_CLOUD_CAP_ID not in flags:
        flags.append(OPERATOR_LESSON_LONDON_CLOUD_CAP_ID)
    contract["conflict_flags"] = flags
    contract["operator_lesson_active"] = True
    contract["operator_lesson_id"] = OPERATOR_LESSON_LONDON_CLOUD_CAP_ID
    contract["operator_lesson_note"] = OPERATOR_LESSON_LONDON_CLOUD_CAP_NOTE
    contract["main_limiter"] = "лондонский облачный кап: верхние страйки режем до подтверждения прогрева"
    contract["primary_driver"] = "низкая облачность не даёт утреннему якорю реализоваться"
    contract["forecast_conflict_reason"] = (
        "Operator Lesson London 4 May: forecast/anchor сильно выше фактического daymax, "
        "а низкая облачность держит прогрев. Поэтому дальний upside считаем ловушкой рынка."
    )
    contract["confidence_reason"] = (
        "Надёжность верхних страйков снижена: London уже показывал такой сценарий 4 мая, "
        "когда высокий якорь не реализовался из-за BKN/OVC облачного капа."
    )
    observed_reference = daymax if daymax is not None else current
    display = _safe_float_or_none(contract.get("display_tmax"))
    if observed_reference is not None and display is not None:
        contract["remaining_gain"] = max(0.0, display - observed_reference)
    return contract


def _build_temperature_display_contract(
    *,
    current_temp,
    day_max,
    forecast_max,
    forecast_truth_max=None,
    hours_to_peak,
    past_peak,
    peak_locked,
    icao=None,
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

    contract = {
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
    return _apply_operator_lesson_temperature_overrides(
        icao=icao,
        contract=contract,
        current_value=current_value,
        observed_daymax=observed_daymax,
        raw_forecast=raw_forecast,
        raw_hours=raw_hours,
        past_peak=past_peak,
        peak_locked=peak_locked,
        factors=factors,
    )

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
            icao=icao,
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
        "operator_lesson_active": temperature_contract.get("operator_lesson_active"),
        "operator_lesson_id": temperature_contract.get("operator_lesson_id"),
        "operator_lesson_note": temperature_contract.get("operator_lesson_note"),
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


def _record_dry_run_from_trade_feed(trade_feed_payload):
    try:
        summary = record_trade_feed_dry_run(trade_feed_payload or {})
        if summary.get("signal_audit_rows") or summary.get("ledger_rows"):
            log_event(
                "DryRunRecorder",
                "recorded dry-run surface",
                detail=(
                    f"signals={summary.get('signal_audit_rows', 0)} "
                    f"ledger={summary.get('ledger_rows', 0)}"
                ),
            )
        return summary
    except Exception as exc:
        log_event("DryRunRecorder", f"skipped: {type(exc).__name__}: {exc}")
        return {"signal_audit_rows": 0, "ledger_rows": 0, "error": str(exc)}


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
    market_leader_info = _market_leader_bucket_context(
        st.get("live_odds") or {},
        reference_bucket=market_reference.get("market_reference_bucket"),
    )
    raw_metar_touch_info = _raw_metar_touch_context(
        icao,
        d,
        market_reference=market_reference,
        truth_contract=truth_contract,
        market_leader_info=market_leader_info,
    )
    st["last_raw_metar_touch_info"] = raw_metar_touch_info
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
    weather_core_snapshot = _build_weather_core_snapshot(
        icao=icao,
        now_utc=now_utc,
        local_dt=local_now,
        current_temp=temp,
        day_max=st.get("day_max"),
        forecast_max=predicted,
        confidence=confidence,
        forecast_source=(decision or {}).get("source"),
        locked=bool((decision or {}).get("locked")),
        model_avg=st.get("model_max_avg"),
        model_range=st.get("model_max_range"),
        model_maxes=st.get("model_maxes") or {},
        consensus_info=consensus_info,
        parallel_consensus_info=parallel_consensus_info,
        nowcast_info=nowcast_info,
        boundary_risk_info=boundary_risk_info,
        day_state_info=day_state_info,
        regime_info=regime_info,
        source_qc_info=source_qc_info,
        source_reliability_info=source_reliability_info,
        truth_contract=truth_contract,
    )
    st["last_weather_core"] = weather_core_snapshot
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
        "anti_upper_neighbor_guard_active": bool(decision_info.get("anti_upper_neighbor_guard_active")),
        "anti_upper_neighbor_guard_level": decision_info.get("anti_upper_neighbor_guard_level"),
        "anti_upper_neighbor_guard_reason": decision_info.get("anti_upper_neighbor_guard_reason"),
        "contract_position": decision_info.get("contract_position"),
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
        "market_leader_label": market_leader_info.get("label"),
        "market_leader_bucket": market_leader_info.get("bucket"),
        "market_leader_probability": market_leader_info.get("probability"),
        "market_leader_conflict": bool(market_leader_info.get("mismatch")),
        "raw_metar_touch_active": bool(raw_metar_touch_info.get("active")),
        "raw_metar_touch_severity": raw_metar_touch_info.get("severity"),
        "raw_metar_touch_temp_c": raw_metar_touch_info.get("raw_temp_c"),
        "raw_metar_touch_bucket": raw_metar_touch_info.get("raw_bucket"),
        "raw_metar_touch_reference_max_c": raw_metar_touch_info.get("reference_max_c"),
        "raw_metar_touch_reference_bucket": raw_metar_touch_info.get("reference_bucket"),
        "raw_metar_touch_reference_source": raw_metar_touch_info.get("reference_source"),
        "raw_metar_touch_reference_status": raw_metar_touch_info.get("reference_status"),
        "raw_metar_touch_delta_c": raw_metar_touch_info.get("delta_c"),
        "raw_metar_touch_metar_time_utc": raw_metar_touch_info.get("metar_time_utc"),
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
        "weather_core": weather_core_snapshot,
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


def _all_city_fast_check_metar(icao, observation, *, now_utc):
    """Project one AWC batch row into the existing source identity shape."""

    if not isinstance(observation, dict):
        return None
    station = str(observation.get("icaoId") or "").upper()
    if station != icao:
        return None
    raw = canonical_noaa_raw(
        observation.get("rawOb") or observation.get("raw"),
    )
    parsed = parse_metar(raw, icao) if raw else None
    payload = parsed if isinstance(parsed, dict) else {
        "raw": raw,
        "icao": icao,
        "sky": [],
        "phenomena": [],
        "cavok": False,
    }
    temp = observation.get("temp")
    dewpoint = observation.get("dewp")
    if temp is not None:
        payload["temp_c_precise"] = float(temp)
        payload["temp_c"] = round(float(temp))
    if dewpoint is not None:
        payload["dewpoint_c_precise"] = float(dewpoint)
        payload["dewpoint_c"] = round(float(dewpoint))
    observed_at = fast_check_utc_time(observation.get("reportTime"))
    if observed_at is not None:
        payload["obs_dt"] = observed_at.isoformat()
        payload["time_utc"] = observed_at.strftime("%H:%MZ")
        payload["obs_age_min"] = max(
            0, int((now_utc - observed_at).total_seconds() / 60),
        )
    payload["icao"] = icao
    payload["source"] = "AviationWeather batch / NOAA"
    payload["_source_raw"] = raw
    return payload


def _record_all_city_fast_check(payload):
    _write_json_atomic(ALL_CITY_SOURCE_FAST_CHECK_LATEST_FILE, payload)
    try:
        ALL_CITY_SOURCE_FAST_CHECK_JOURNAL_FILE.parent.mkdir(
            parents=True, exist_ok=True,
        )
        with ALL_CITY_SOURCE_FAST_CHECK_JOURNAL_FILE.open(
            "a", encoding="utf-8",
        ) as handle:
            handle.write(json.dumps(payload, sort_keys=True) + "\n")
    except Exception as exc:
        print(f"  [ALL CITY SOURCE FAST CHECK JOURNAL] {exc}")


def all_city_source_fast_check_loop():
    """Run one cheap adaptive batch source check, independent of enrichment."""

    stations = tuple(
        icao for icao in STATIONS
        if icao not in ALL_CITY_SOURCE_FAST_CHECK_EXCLUDED
    )
    scheduler = AdaptiveAllCityScheduler(
        stations,
        full_sweep_seconds=max(5.0, ALL_CITY_SOURCE_FAST_CHECK_SWEEP_SEC),
        hot_check_seconds=max(2.0, ALL_CITY_SOURCE_FAST_CHECK_HOT_SEC),
    )
    while True:
        checked_at = datetime.now(timezone.utc)
        due = scheduler.due(checked_at)
        if not due:
            time.sleep(0.25)
            continue
        started = time.monotonic()
        url = (
            "https://aviationweather.gov/api/data/metar?ids="
            + ",".join(due)
            + "&format=json&taf=false&hours=2"
        )
        raw = fetch(
            url, timeout=4, retries=0, retry_delay=0,
            source="AllCitySourceFastCheck",
        )
        received = []
        if raw:
            try:
                value = json.loads(raw)
                received = value if isinstance(value, list) else []
            except json.JSONDecodeError:
                received = []
        by_station = latest_rows_by_station(received)
        new_events = []
        new_event_details = []
        advances = []
        errors = []
        now_utc = datetime.now(timezone.utc)
        for icao in due:
            observation = by_station.get(icao)
            try:
                metar = _all_city_fast_check_metar(
                    icao, observation, now_utc=now_utc,
                )
                if metar is None:
                    continue
                incoming_observed = fast_check_utc_time(metar.get("obs_dt"))
                with _station_source_state_lock:
                    previous_metar = state[icao].get("last_good_metar") or {}
                    previous_observed = fast_check_utc_time(
                        previous_metar.get("obs_dt"),
                    )
                    if (
                        incoming_observed is not None
                        and previous_observed is not None
                        and incoming_observed < previous_observed
                    ):
                        continue
                    previous_id = state[icao].get(
                        "last_good_metar_observation_id",
                    )
                    _remember_last_good_metar(
                        icao, metar, "metar_noaa_fast_batch",
                    )
                    current_id = state[icao].get(
                        "last_good_metar_observation_id",
                    )
                    changed = bool(current_id and current_id != previous_id)
                    scheduler.mark_observation(
                        icao, incoming_observed, now_utc, changed=changed,
                    )
                    if not changed:
                        continue
                    new_events.append(icao)
                    source_receipt_at = fast_check_utc_time(
                        observation.get("receiptTime") if observation else None,
                    )
                    first_seen_at = fast_check_utc_time(
                        state[icao].get("last_good_metar_first_seen_at"),
                    )
                    new_event_details.append({
                        "station": icao,
                        "report_time_utc": (
                            incoming_observed.isoformat()
                            if incoming_observed is not None else None
                        ),
                        "source_receipt_time_utc": (
                            source_receipt_at.isoformat()
                            if source_receipt_at is not None else None
                        ),
                        "local_first_seen_at_utc": (
                            first_seen_at.isoformat()
                            if first_seen_at is not None else None
                        ),
                        "source_detection_seconds": (
                            round(
                                (first_seen_at - source_receipt_at).total_seconds(),
                                3,
                            )
                            if first_seen_at is not None
                            and source_receipt_at is not None
                            and first_seen_at >= source_receipt_at
                            else None
                        ),
                    })
                    temp, _ = get_temp(metar)
                    result = persist_station_day_max_before_slow_context(
                        icao,
                        temp,
                        now_utc=now_utc,
                        source_receipt={
                            "provider": "metar_noaa_fast_batch",
                            "observation": copy.deepcopy(metar),
                            "source_observation_id": current_id,
                            "source_first_seen_at_utc": state[icao].get(
                                "last_good_metar_first_seen_at",
                            ),
                            "status": state[icao].get(
                                "last_good_metar_first_seen_status",
                            ),
                            "source_first_seen_by_id": dict(
                                state[icao].get(
                                    "last_good_metar_first_seen_by_id",
                                ) or {}
                            ),
                        },
                    )
                    if result.get("advanced"):
                        advances.append({
                            "station": icao,
                            "receipt_id": result.get(
                                "source_high_water_receipt_id",
                            ),
                        })
            except Exception as exc:
                errors.append({
                    "station": icao,
                    "error": f"{type(exc).__name__}: {exc}",
                })
        scheduler.mark_checked(due, now_utc)
        completed_at = datetime.now(timezone.utc)
        _record_all_city_fast_check({
            "schema_version": "all_city_source_fast_check_v1",
            "checked_at_utc": checked_at.isoformat(),
            "completed_at_utc": completed_at.isoformat(),
            "sweep_seconds": round(time.monotonic() - started, 4),
            "active_station_count": len(stations),
            "stations_due_count": len(due),
            "stations_received_count": len(by_station),
            "new_source_event_stations": new_events,
            "new_source_events": new_event_details,
            "high_water_advances": advances,
            "errors": errors,
            "max_starvation_seconds": scheduler.full_sweep_seconds,
            "hot_check_seconds": scheduler.hot_check_seconds,
            "excluded_source_routes": sorted(
                ALL_CITY_SOURCE_FAST_CHECK_EXCLUDED,
            ),
            "heavy_processing_started": False,
            "full_ladder_started": False,
            "edge_lab_used": False,
            "journal_full_reread": False,
            "safety": {
                "paper_only": True,
                "decision_influence": False,
                "orders_sent": False,
                "live_changed": False,
                "risk_changed": False,
                "telegram_sent": False,
            },
        })


def fetch_aviationweather_metar(icao):
    return fetch_avwx(icao)


def fetch_noaa_metar(icao):
    cfg = STATIONS.get(icao) or {}
    metar_raw = fetch(
        cfg.get("metar_url"),
        timeout=MINUTE_CYCLE_FETCH_TIMEOUT_SEC,
        retries=MINUTE_CYCLE_FETCH_RETRIES,
        retry_delay=0,
        source="NOAAMETAR",
    )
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
        timeout=MINUTE_CYCLE_FETCH_TIMEOUT_SEC,
        retries=MINUTE_CYCLE_FETCH_RETRIES,
        retry_delay=0,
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
    with _station_source_state_lock:
        return _remember_last_good_metar_locked(
            icao, metar_payload, source_name,
        )


def _remember_last_good_metar_locked(icao, metar_payload, source_name):
    if not metar_payload:
        return
    st = state[icao]
    received_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    first_seen = advance_first_seen_clock(
        previous_observation_id=st.get("last_good_metar_observation_id"),
        previous_first_seen_at_utc=st.get("last_good_metar_first_seen_at"),
        previous_first_seen_by_id=st.get("last_good_metar_first_seen_by_id"),
        payload=metar_payload,
        received_at_utc=received_at,
    )
    st["last_good_metar"] = copy.deepcopy(metar_payload)
    st["last_good_metar_raw"] = (metar_payload.get("raw") or st.get("last_good_metar_raw") or "").strip()
    st["last_good_metar_source"] = source_name
    st["last_good_metar_at"] = received_at
    st["last_good_metar_observation_id"] = first_seen.get(
        "source_observation_id"
    )
    st["last_good_metar_first_seen_at"] = first_seen.get(
        "source_first_seen_at_utc"
    )
    st["last_good_metar_first_seen_status"] = first_seen.get("status")
    st["last_good_metar_first_seen_by_id"] = first_seen.get(
        "source_first_seen_by_id"
    ) or st.get("last_good_metar_first_seen_by_id") or {}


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
            # Collector-only runtimes may deliberately disable network-heavy
            # model sweeps so the station poll cannot be starved.  Preserve the
            # last bounded model summary across restart.  Its timestamp remains
            # unchanged, therefore health still reports stale context honestly.
            for model_field in (
                "model_max_avg",
                "model_max_range",
                "model_maxes",
                "model_maxes_tomorrow",
                "model_maxes_by_day",
                "model_cycle_updated_at",
            ):
                if saved.get(model_field) is not None:
                    state[icao][model_field] = copy.deepcopy(saved.get(model_field))
            state[icao]["last_good_metar"] = saved.get("last_good_metar") or state[icao].get("last_good_metar")
            state[icao]["last_good_metar_raw"] = saved.get("last_good_metar_raw") or state[icao].get("last_good_metar_raw") or ""
            state[icao]["last_good_metar_source"] = saved.get("last_good_metar_source") or state[icao].get("last_good_metar_source")
            state[icao]["last_good_metar_at"] = saved.get("last_good_metar_at") or state[icao].get("last_good_metar_at")
            state[icao]["last_good_metar_observation_id"] = saved.get(
                "last_good_metar_observation_id"
            ) or state[icao].get("last_good_metar_observation_id")
            state[icao]["last_good_metar_first_seen_at"] = saved.get(
                "last_good_metar_first_seen_at"
            ) or state[icao].get("last_good_metar_first_seen_at")
            state[icao]["last_good_metar_first_seen_status"] = saved.get(
                "last_good_metar_first_seen_status"
            ) or state[icao].get("last_good_metar_first_seen_status")
            state[icao]["last_good_metar_first_seen_by_id"] = saved.get(
                "last_good_metar_first_seen_by_id"
            ) or state[icao].get("last_good_metar_first_seen_by_id") or {}
            for source_field in (
                "day_max_source_provider",
                "day_max_source_observation",
                "day_max_source_observation_id",
                "day_max_source_first_seen_at",
                "day_max_source_first_seen_status",
                "day_max_source_first_seen_by_id",
            ):
                if saved.get(source_field) is not None:
                    state[icao][source_field] = copy.deepcopy(saved.get(source_field))
            state[icao]["last_source_qc_info"] = saved.get("last_source_qc_info")
            state[icao]["last_source_reliability_info"] = saved.get("last_source_reliability_info")
            state[icao]["verification_counters"] = saved.get("verification_counters") or state[icao].get("verification_counters") or {}
            state[icao]["last_verification_row_id"] = saved.get("last_verification_row_id")
            state[icao]["last_verification_date"] = saved.get("last_verification_date")
            state[icao]["peak_lock_first_local"] = saved.get("peak_lock_first_local")
            state[icao]["peak_lock_first_hour_local"] = saved.get("peak_lock_first_hour_local")
            state[icao]["last_max_alert_time"] = saved.get(
                "last_max_alert_time",
                state[icao].get("last_max_alert_time", 0),
            ) or 0
            state[icao]["last_max_alert_key"] = saved.get("last_max_alert_key")
            state[icao]["last_max_alert_semantic_key"] = saved.get("last_max_alert_semantic_key")
            state[icao]["last_max_alert_temp"] = saved.get("last_max_alert_temp")
            state[icao]["last_pre_alert_state"] = saved.get("last_pre_alert_state")
            state[icao]["last_pre_alert_signature"] = saved.get("last_pre_alert_signature")
            state[icao]["last_pre_alert_ts"] = saved.get(
                "last_pre_alert_ts",
                state[icao].get("last_pre_alert_ts", 0),
            ) or 0
            state[icao]["last_pre_alert_stable_key"] = saved.get("last_pre_alert_stable_key")
            saved_pre_alert_sent_keys = saved.get("last_pre_alert_sent_keys")
            if isinstance(saved_pre_alert_sent_keys, dict):
                state[icao]["last_pre_alert_sent_keys"] = saved_pre_alert_sent_keys
            saved_weather_alert_ts = saved.get("last_weather_alert_ts")
            if isinstance(saved_weather_alert_ts, dict):
                state[icao]["last_weather_alert_ts"] = saved_weather_alert_ts
            saved_max = saved.get("day_max")
            if saved_max is not None:
                current = state[icao].get("day_max") or 0
                if saved_max > current:
                    state[icao]["day_max"] = saved_max
                    state[icao]["day_max_time_local"] = saved.get("day_max_time_local")
                    state[icao]["day_max_hour_local"] = saved.get("day_max_hour_local")
                    state[icao]["day_max_time_unknown"] = saved.get("day_max_hour_local") is None
                    state[icao]["day_max_source_persisted_at_utc"] = saved.get(
                        "day_max_source_persisted_at_utc"
                    )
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
        raw = fetch(
            url,
            timeout=BACKGROUND_MODEL_FETCH_TIMEOUT_SEC,
            retries=BACKGROUND_MODEL_FETCH_RETRIES,
            retry_delay=0,
            source="OpenMeteoModels",
        )

        if not raw:
            url_fallback = (
                f"https://historical-forecast-api.open-meteo.com/v1/forecast"
                f"?latitude={lat}&longitude={lon}"
                f"&hourly=temperature_2m"
                f"&models={model}"
                f"&start_date={today}&end_date={day_after_tomorrow}"
                f"&timezone={tz}"
            )
            raw = fetch(
                url_fallback,
                timeout=BACKGROUND_MODEL_FETCH_TIMEOUT_SEC,
                retries=BACKGROUND_MODEL_FETCH_RETRIES,
                retry_delay=0,
                source="OpenMeteoModelsFallback",
            )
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
        raw = fetch(
            url,
            timeout=BACKGROUND_MODEL_FETCH_TIMEOUT_SEC,
            retries=BACKGROUND_MODEL_FETCH_RETRIES,
            retry_delay=0,
            source="OpenMeteoRegionalModel",
        )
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
    save_day_state()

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
    raw = fetch(
        url,
        timeout=BACKGROUND_MODEL_FETCH_TIMEOUT_SEC,
        retries=BACKGROUND_MODEL_FETCH_RETRIES,
        retry_delay=0,
        source="OpenMeteoForecast",
    )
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
    if failed_cities:
        retry_failed = []
        for icao in list(failed_cities):
            load_full_forecast(icao)
            if state[icao].get("forecast_full") is not None:
                success_cities.append(icao)
            else:
                retry_failed.append(icao)
        failed_cities = retry_failed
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
    save_day_state()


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
        return {"status": "missing", "reason": "empty_response"}
    parsed_payload = _parse_satellite_radiation_payload(raw)
    if parsed_payload.get("status") == "loaded":
        state[icao]["satellite_radiation"] = parsed_payload["payload"]
        state[icao]["satellite_loaded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return {"status": "loaded"}
    return parsed_payload


def _parse_satellite_radiation_payload(raw):
    normalized_raw = re.sub(r'(?<=[:\[,])\s*nan(?=\s*[,}\]])', ' NaN', str(raw), flags=re.IGNORECASE)
    try:
        parsed = json.loads(normalized_raw)
    except json.JSONDecodeError as exc:
        raw_preview = str(raw).strip().replace("\n", " ")[:120]
        return {
            "status": "invalid_payload",
            "reason": f"json_decode_error:{exc.msg}",
            "raw_preview": raw_preview,
        }
    except Exception as exc:
        return {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}

    if parsed.get("hourly"):
        return {"status": "loaded", "payload": parsed}

    latitude = parsed.get("latitude")
    longitude = parsed.get("longitude")
    metadata_only = isinstance(parsed, dict) and "hourly" not in parsed
    nan_coordinates = (
        isinstance(latitude, float)
        and isinstance(longitude, float)
        and math.isnan(latitude)
        and math.isnan(longitude)
    )
    if metadata_only and nan_coordinates:
        return {
            "status": "missing",
            "reason": "no_hourly_coverage",
            "raw_preview": str(raw).strip().replace("\n", " ")[:120],
        }

    if metadata_only:
        return {
            "status": "missing",
            "reason": "hourly_missing",
            "raw_preview": str(raw).strip().replace("\n", " ")[:120],
        }
    return {"status": "missing", "reason": "hourly_missing"}


def _looks_like_satellite_no_hourly_coverage(result):
    preview = str((result or {}).get("raw_preview") or "").lower()
    return (
        str((result or {}).get("status") or "") == "invalid_payload"
        and '"latitude":nan' in preview
        and '"longitude":nan' in preview
        and '"timezone"' in preview
    )


def load_all_satellite_radiation():
    mark_source_attempt(bot_state, "satellite", detail="load_all_satellite_radiation")
    success_cities = []
    failed_cities = []
    retained_cities = []
    invalid_payload_rows = []
    no_coverage_rows = []
    failure_reasons = []
    for icao in STATIONS:
        had_cached_payload = state[icao].get("satellite_radiation") is not None
        result = load_satellite_radiation(icao) or {}
        if _looks_like_satellite_no_hourly_coverage(result):
            result = {
                **result,
                "status": "missing",
                "reason": "no_hourly_coverage",
            }
        status = result.get("status")
        has_payload = state[icao].get("satellite_radiation") is not None
        if status == "loaded":
            success_cities.append(icao)
        elif has_payload and had_cached_payload:
            retained_cities.append(icao)
        else:
            failed_cities.append(icao)
        if status == "invalid_payload":
            invalid_payload_rows.append(
                {
                    "icao": icao,
                    "reason": result.get("reason"),
                    "raw_preview": result.get("raw_preview"),
                }
            )
        elif status == "missing" and result.get("reason") == "no_hourly_coverage":
            no_coverage_rows.append(
                {
                    "icao": icao,
                    "reason": result.get("reason"),
                    "raw_preview": result.get("raw_preview"),
                }
            )
        elif status not in {None, "loaded"}:
            failure_reasons.append(f"{icao}:{result.get('reason') or status}")
    if success_cities:
        print(f"  🛰 Satellite loaded: {len(success_cities)} fresh stations")
    if retained_cities:
        print(f"  🛰 Satellite retained cached payloads: {len(retained_cities)} stations")
    if invalid_payload_rows:
        sample = ", ".join(
            f"{row['icao']}={row['reason']}" for row in invalid_payload_rows[:5]
        )
        log_event_throttled(
            "SatelliteRuntime",
            f"invalid satellite payloads: count={len(invalid_payload_rows)} sample={sample}",
            throttle_key="SatelliteRuntime:invalid_payloads",
            window_sec=600,
        )
    if no_coverage_rows:
        sample = ", ".join(
            f"{row['icao']}={row['reason']}" for row in no_coverage_rows[:5]
        )
        log_event_throttled(
            "SatelliteRuntime",
            f"satellite no-hourly coverage: count={len(no_coverage_rows)} sample={sample}",
            throttle_key="SatelliteRuntime:no_hourly_coverage",
            window_sec=21600,
        )
    if failure_reasons:
        log_event_throttled(
            "SatelliteRuntime",
            f"satellite refresh gaps: {', '.join(failure_reasons[:8])}",
            throttle_key="SatelliteRuntime:refresh_gaps",
            window_sec=600,
        )
    if success_cities and failed_cities:
        mark_source_partial(
            bot_state,
            "satellite",
            success_cities=success_cities + retained_cities,
            failed_cities=failed_cities,
            detail=(
                f"loaded={len(success_cities)} retained={len(retained_cities)} "
                f"failed={len(failed_cities)} invalid_payloads={len(invalid_payload_rows)} "
                f"no_hourly_coverage={len(no_coverage_rows)}"
            ),
        )
    elif success_cities or retained_cities:
        mark_source_success(
            bot_state,
            "satellite",
            cities=success_cities + retained_cities,
            detail=(
                f"loaded={len(success_cities)} retained={len(retained_cities)} "
                f"invalid_payloads={len(invalid_payload_rows)} no_hourly_coverage={len(no_coverage_rows)}"
            ),
        )
    else:
        mark_source_failure(
            bot_state,
            "satellite",
            "satellite radiation missing for all stations",
            detail=(
                f"failed={len(failed_cities)} invalid_payloads={len(invalid_payload_rows)} "
                f"no_hourly_coverage={len(no_coverage_rows)}"
            ),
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
    r = float(cfg.get("nearby_radius_deg", 0.6))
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
    raw = fetch(
        url,
        timeout=MINUTE_CYCLE_FETCH_TIMEOUT_SEC,
        retries=MINUTE_CYCLE_FETCH_RETRIES,
        retry_delay=0,
        source="WeatherComCurrent",
    )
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
    if not PWS_ENABLED:
        set_source_mode(bot_state, "pws", mode="disabled", detail="POLYMETEO_PWS_ENABLED=false")
        return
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
    save_day_state()

def fetch_wu_current(icao):
    """Тянет текущую температуру с Weather Underground для станции резолюции, но не финализированный daily high."""
    cfg     = STATIONS[icao]
    loc     = cfg.get("wu_location")
    api_key = cfg.get("wu_api_key")
    if not loc or not api_key:
        return None
    url = f"https://api.weather.com/v1/location/{loc}/observations/current.json?apiKey={api_key}&units=m"
    raw = fetch(
        url,
        timeout=MINUTE_CYCLE_FETCH_TIMEOUT_SEC,
        retries=MINUTE_CYCLE_FETCH_RETRIES,
        retry_delay=0,
        source="WeatherComWUCurrent",
    )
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

def _wu_current_snapshot_fresh(st, max_age_min=10):
    obs = st.get("last_wu_obs") or {}
    stamp = obs.get("obs_epoch") if isinstance(obs, dict) else None
    if stamp in (None, ""):
        stamp = st.get("wu_time_utc")
    if stamp in (None, ""):
        return False
    try:
        if isinstance(stamp, (int, float)):
            obs_dt = datetime.fromtimestamp(float(stamp), tz=timezone.utc)
        else:
            text = str(stamp).strip().replace("Z", "+00:00")
            if len(text) >= 4 and text[2] == ":":
                obs_dt = datetime.now(timezone.utc).replace(
                    hour=int(text[:2]), minute=int(text[3:5]), second=0, microsecond=0
                )
                if obs_dt > datetime.now(timezone.utc):
                    obs_dt -= timedelta(days=1)
            else:
                obs_dt = datetime.fromisoformat(text)
                if obs_dt.tzinfo is None:
                    obs_dt = obs_dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - obs_dt.astimezone(timezone.utc)).total_seconds() / 60.0 <= max_age_min
    except Exception:
        return False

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
    st = state.get(icao) or {}
    model_avg   = st.get("model_max_avg")
    model_range = st.get("model_max_range") or 0
    forecasts   = st.get("model_forecasts") or {}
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
    if temp is None:
        return "?"
    station_icao = str(icao or "").upper()
    fresh_odds = _fresh_market_odds_for_outcome(station_icao)
    if fresh_odds:
        # Canonical production mapping follows the current market topology.
        # Legacy alert thresholds are notification boundaries and can lag a
        # newly listed ladder by many degrees.
        return _format_market_outcome_from_c(temp, station_icao, live_odds=fresh_odds)

    if _station_market_unit(station_icao) == "F":
        # Native Fahrenheit cities still need a correctly converted fallback
        # even before the first fresh order-book snapshot arrives.
        return _format_market_outcome_from_c(temp, station_icao, live_odds={})

    # Preserve the established offline/unstamped-state behaviour.  This keeps
    # old reports deterministic while preventing a stale saved ladder from
    # silently remapping today's market.
    r = round_half_up(temp)
    cfg = STATIONS[station_icao]
    thresholds = sorted(cfg["alert_thresholds"])
    min_val = int(thresholds[0] - 0.5)
    max_val = int(thresholds[-1] + 0.5)
    if r <= min_val:
        return f"≤{min_val}°C"
    if r >= max_val:
        return f"≥{max_val}°C"
    return f"{r}°C"

def rounding_risk_str(ref_temp, thresholds, icao=None):
    """
    Объясняет риск округления простым языком.
    ref_temp — прогнозируемый MAX.
    Polymarket weather markets резолвятся по целому значению bucket, даже если live source
    внутри дня может выглядеть как предварительный прокси, а не финализированный дневной high.

    Возвращает строку вида:
      "🚨 14.7°C → Исход: 15°C  (до смены на 14°C: -0.2°C)"
      "✅ 14.2°C → Исход: 14°C  (запас 0.3°C)"
    """
    if icao and _station_market_unit(icao) == "F":
        market_value = _station_market_value_from_c(icao, ref_temp)
        if market_value is None:
            return "?"
        r = round_half_up(market_value)
        lower_boundary = r - 0.5
        upper_boundary = r + 0.5
        dist_to_lower = market_value - lower_boundary
        dist_to_upper = upper_boundary - market_value
        if dist_to_lower <= dist_to_upper:
            margin = dist_to_lower
            flip_to = r - 1
            direction = "-"
        else:
            margin = dist_to_upper
            flip_to = r + 1
            direction = "+"
        outcome = _format_market_outcome_from_c(ref_temp, icao)
        current_text = _format_market_value(market_value, icao, decimals=1)
        flip_text = _format_market_value(flip_to, icao)
        if margin < 0.3:
            return f"🚨 {current_text} → Исход: <b>{outcome}</b>  (до смены на {flip_text}: {direction}{margin:.1f}°F)"
        if margin < 0.6:
            return f"⚠️ {current_text} → Исход: <b>{outcome}</b>  (запас {margin:.1f}°F)"
        return f"✅ {current_text} → Исход: <b>{outcome}</b>  (запас {margin:.1f}°F)"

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


_PHYSICS_PRECIP_TOKENS = ("TS", "SHRA", "RA", "DZ", "SN", "FZRA", "RASN", "GR", "GS")


def _physics_phenomena_text(phenomena):
    return " ".join(str(item or "").upper() for item in (phenomena or []))


def _physics_taf_wind_line(taf, metar):
    wind_groups = list((taf or {}).get("wind_groups") or [])
    if wind_groups:
        return "TAF: " + "; ".join(str(item) for item in wind_groups[:2])
    return "METAR: " + wind_human((metar or {}).get("wind_dir"), (metar or {}).get("wind_kt"), (metar or {}).get("wind_gust"))


def _physics_dew_line(spread):
    gap = _safe_float_or_none(spread)
    if gap is None:
        return "ΔT T-Td: нет точки росы, термодинамику читаем по влажности/облакам."
    if gap < 2.0:
        meaning = "воздух почти насыщен, быстрый прогрев хрупкий"
    elif gap < 5.0:
        meaning = "влажно, часть энергии уйдёт в испарение"
    elif gap < 9.0:
        meaning = "умеренный запас, прогрев возможен без большого ускорения"
    else:
        meaning = "сухой воздух, потенциал быстрого прогрева выше"
    return f"ΔT T-Td: {gap:.1f}°C — {meaning}."


def _physics_surface_line(fh, fd, metar, taf):
    precip_now = _safe_float_or_none((fh or {}).get("precip"))
    precip_prob = _safe_float_or_none((fd or {}).get("precip_prob"))
    precip_sum = _safe_float_or_none((fd or {}).get("precip_sum"))
    raw = _physics_phenomena_text((metar or {}).get("phenomena"))
    raw += " " + _physics_phenomena_text((taf or {}).get("phenomena"))
    has_code = any(token in raw for token in _PHYSICS_PRECIP_TOKENS)
    if has_code or (precip_now is not None and precip_now > 0.05):
        return "Поверхность: latent heat trap активен — осадки/мокрый фон могут съесть утренний прогрев."
    if precip_prob is not None and precip_prob >= 55:
        amount = f", {precip_sum:.1f} мм" if precip_sum is not None and precip_sum > 0 else ""
        return f"Поверхность: latent heat trap возможен — риск осадков {precip_prob:.0f}%{amount}; верх дня надо читать осторожно."
    return "Поверхность: явного осадочного тормоза сейчас не видно."


def _physics_cloud_line(fh, metar):
    cover = _safe_float_or_none((fh or {}).get("cloud_cover"))
    low = _safe_float_or_none((fh or {}).get("cloud_low"))
    sky = " ".join(str(code or "").upper() for code in (metar or {}).get("sky", []))
    if low is not None and low >= 65:
        return f"Небо: низкая облачность {low:.0f}% — главный тормоз инсоляции."
    if cover is None:
        if "OVC" in sky or "BKN" in sky:
            return "Небо: METAR даёт BKN/OVC — есть риск блокировки солнца и редких окон."
        if "SCT" in sky:
            return "Небо: SCT — возможны солнечные окна и короткие температурные прострелы."
        return "Небо: облачность неполная, ждём следующий forecast/METAR."
    if cover <= 20:
        return f"Небо: {cover:.0f}% — солнце почти открыто, радиационный риск вверх."
    if cover <= 50:
        return f"Небо: {cover:.0f}% — прогрев рабочий, но с окнами/паузами."
    if cover <= 80:
        return f"Небо: {cover:.0f}% — облака режут ход, но возможен прострел через окна."
    return f"Небо: {cover:.0f}% — солнце в основном заблокировано."


def _physics_rounding_line(icao, ref_temp):
    distance = _distance_to_market_boundary(ref_temp, icao)
    market_value = _station_market_value_from_c(icao, ref_temp)
    unit = _station_market_unit(icao)
    if distance is None or market_value is None:
        return "Граница .5: нет опорной температуры для оценки."
    value_text = _format_market_value(market_value, icao, decimals=1)
    if distance < 0.25:
        return f"Граница .5: {value_text}, до переворота всего {distance:.2f}°{unit} — высокий риск округления."
    if distance < 0.50:
        return f"Граница .5: {value_text}, запас {distance:.2f}°{unit} — следим за одним спайком."
    return f"Граница .5: {value_text}, запас {distance:.2f}°{unit} — округление не главный риск."


def _physics_target_range_line(icao, temp, day_max, forecast_max, fh, fd):
    values = [_safe_float_or_none(value) for value in (temp, day_max, forecast_max)]
    values = [value for value in values if value is not None]
    if not values:
        return None
    observed = max([value for value in (_safe_float_or_none(temp), _safe_float_or_none(day_max)) if value is not None] or values)
    center = _safe_float_or_none(forecast_max)
    if center is None:
        center = observed
    spread = 0.7
    cloud = _safe_float_or_none((fh or {}).get("cloud_cover"))
    precip_prob = _safe_float_or_none((fd or {}).get("precip_prob"))
    if cloud is not None and cloud >= 65:
        spread += 0.3
    if precip_prob is not None and precip_prob >= 50:
        spread += 0.3
    low_c = max(observed, min(center - spread, center))
    high_c = max(low_c + 0.2, center + spread)
    low_f = _c_to_f(low_c)
    high_f = _c_to_f(high_c)
    if low_f is None or high_f is None:
        return f"Целевой диапазон max: {low_c:.1f}–{high_c:.1f}°C."
    return f"Целевой диапазон max: {low_c:.1f}–{high_c:.1f}°C ({low_f:.0f}–{high_f:.0f}°F)."


def build_physics_taf_brief(icao, *, temp, day_max, forecast_max, spread, metar, taf, fh, fd, sea_breeze_risk=None, sea_breeze_desc=None):
    """Read-only physics layer for the city card. It explains weather risk; it never grants trading permission."""
    ref_temp = _safe_float_or_none(forecast_max)
    if ref_temp is None:
        ref_temp = _safe_float_or_none(day_max)
    if ref_temp is None:
        ref_temp = _safe_float_or_none(temp)

    wind_line = _physics_taf_wind_line(taf, metar)
    if str(sea_breeze_risk or "").lower() == "high" and sea_breeze_desc:
        wind_line = f"{wind_line}; {sea_breeze_desc}"

    lines = [
        _physics_dew_line(spread),
        f"Ветер/адвекция: {wind_line}.",
        _physics_surface_line(fh, fd, metar, taf),
        _physics_cloud_line(fh, metar),
    ]
    if ref_temp is not None:
        lines.append(_physics_rounding_line(icao, ref_temp))
    range_line = _physics_target_range_line(icao, temp, day_max, forecast_max, fh, fd)
    if range_line:
        lines.append(range_line)

    risk_score = 0
    gap = _safe_float_or_none(spread)
    cloud = _safe_float_or_none((fh or {}).get("cloud_cover"))
    precip_prob = _safe_float_or_none((fd or {}).get("precip_prob"))
    if gap is not None and gap < 5:
        risk_score += 1
    if cloud is not None and cloud >= 60:
        risk_score += 1
    if precip_prob is not None and precip_prob >= 50:
        risk_score += 1
    boundary_distance = _distance_to_market_boundary(ref_temp, icao) if ref_temp is not None else None
    if boundary_distance is not None and boundary_distance < 0.35:
        risk_score += 1

    if risk_score >= 3:
        verdict = "ВЕРДИКТ: верх хрупкий; без подтверждения METAR/WU лучше WAIT."
    elif risk_score == 2:
        verdict = "ВЕРДИКТ: сценарий рабочий, но один погодный фактор может перевернуть бакет."
    elif risk_score == 1:
        verdict = "ВЕРДИКТ: базовый ход нормальный; главный риск держим на контроле."
    else:
        verdict = "ВЕРДИКТ: физика дня не спорит с обычным прогревом."
    lines.append(verdict)
    return lines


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
    dist_str = rounding_risk_str(ref_t, thrs, icao)

    lt = local_time_str(icao)
    return (
        f"{cfg['name']} 🕐{lt} | T=<b>{temp:.1f}°C</b>{age}"
        + (f" MAX={dm:.1f}°C" if dm is not None else "")
        + _market_reference_compact_note(market_reference_state, day_max=dm, icao=icao)
        + f" → <b>{out}</b> (прогноз: {pr_out})"
        + f"\n   {ph} | 💨 {wind} | {dist_str}"
    )

def _analysis_bias_label(bias):
    labels = {
        "support_upper_tail": "верх жив",
        "avoid_upper_tail": "верх не гнать",
        "neutral": "нейтр.",
        "wait_confirmation": "ждать confirm",
        "reduce_size": "снизить размер",
    }
    return labels.get(str(bias or "").strip(), str(bias or "нейтр."))


def _analysis_temp(value):
    number = _safe_float_or_none(value)
    return f"{number:.1f}°" if number is not None else "?"


def _analysis_grade_rank(grade):
    order = {"A": 0, "B": 1, "C": 2, "D": 3, "F": 4}
    return order.get(str(grade or "?").upper(), 5)


def _analysis_boundary_margin(value):
    number = _safe_float_or_none(value)
    if number is None:
        return None
    lower = math.floor(number) + 0.5
    if number < lower:
        return lower - number
    return (math.floor(number) + 1.5) - number


def _analysis_station_snapshot(icao, now_utc=None):
    st = state.get(icao) or {}
    cfg = STATIONS.get(icao) or {"name": icao}
    metar = st.get("last_metar") or st.get("last_good_metar") or {}
    temp = _safe_float_or_none(st.get("wu_temp"))
    if temp is None and metar:
        try:
            temp, _precise = get_temp(metar)
        except Exception:
            temp = None
    if temp is None:
        temp = _safe_float_or_none(st.get("pws_temp"))

    day_max = _safe_float_or_none(st.get("day_max"))
    forecast = None
    try:
        forecast = _safe_float_or_none(get_forecast_value(icao))
    except Exception:
        forecast = None
    if forecast is None:
        forecast = _safe_float_or_none(st.get("model_max_avg"))

    qc = st.get("last_source_qc_info") or {}
    day_info = st.get("last_day_state_info") or {}
    window = _trading_window_city_snapshot(icao, now_utc=now_utc)
    grade = str(qc.get("source_quality_grade") or "?").upper()
    bias = day_info.get("trading_bias") or "neutral"
    remaining_gain = _safe_float_or_none(day_info.get("remaining_gain"))
    reference = max([v for v in (day_max, temp) if v is not None], default=None)
    margin = _analysis_boundary_margin(reference)
    status = window.get("status")
    closeout = bool(day_info.get("closeout_mode")) or str(day_info.get("state") or "").upper() == "PEAK_LOCKED"

    score = 0.0
    if temp is None and day_max is None:
        score -= 10.0
    if status == "active":
        score += 4.0
    elif status == "watch":
        score += 2.0
    elif status == "closed":
        score -= 3.0
    if bias == "support_upper_tail":
        score += 2.0
    elif bias == "avoid_upper_tail":
        score -= 0.5
    if remaining_gain is not None and remaining_gain >= 0.8 and not closeout:
        score += 1.0
    if margin is not None and margin <= 0.3:
        score += 1.0
    grade_rank = _analysis_grade_rank(grade)
    if grade_rank <= 1:
        score += 0.5
    elif grade_rank >= 2:
        score -= 1.0
    if closeout:
        score -= 1.5

    return {
        "icao": icao,
        "label": UI_CITY_LABELS.get(icao, cfg.get("name", icao)),
        "short_name": _morning_brief_city_name(icao),
        "temp": temp,
        "day_max": day_max,
        "forecast": forecast,
        "grade": grade,
        "grade_rank": grade_rank,
        "bias": bias,
        "bias_label": _analysis_bias_label(bias),
        "remaining_gain": remaining_gain,
        "margin": margin,
        "status": status,
        "status_label": window.get("status_label"),
        "active_user": window.get("active_user"),
        "close_user": window.get("close_user"),
        "closeout": closeout,
        "quality_summary": qc.get("quality_summary") or qc.get("source_quality_reason"),
        "source_conflict_flags": list(qc.get("source_conflict_flags") or []),
        "has_data": temp is not None or day_max is not None,
        "score": score,
    }


def _analysis_focus_line(row):
    temp_part = _analysis_temp(row.get("temp"))
    max_part = _analysis_temp(row.get("day_max"))
    forecast_part = _analysis_temp(row.get("forecast"))
    gain = row.get("remaining_gain")
    gain_part = f", запас +{gain:.1f}°" if gain is not None and gain > 0 else ""
    status = row.get("status_label") or "?"
    return (
        f"• {html_module.escape(row['label'])}: {status}; "
        f"T {temp_part}, MAX {max_part}, ждём {forecast_part}{gain_part}; "
        f"{html_module.escape(row['bias_label'])}; src {html_module.escape(row['grade'])}"
    )


def _analysis_join_names(rows, limit=5):
    if not rows:
        return "нет"
    names = [html_module.escape(row["short_name"]) for row in rows[:limit]]
    if len(rows) > limit:
        names.append(f"+{len(rows) - limit}")
    return ", ".join(names)


def build_full_summary():
    """Compact operator analysis dashboard."""
    now_utc = datetime.now(timezone.utc)
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    rows = []
    errors = []
    for icao in iter_ui_icaos():
        try:
            rows.append(_analysis_station_snapshot(icao, now_utc=now_utc))
        except Exception as e:
            log_event("Summary", f"build_full_summary skipped {icao}: {type(e).__name__}: {e}")
            errors.append(icao)

    lines = [
        f"📊 <b>АНАЛИЗ СЕЙЧАС | {now_str}</b>",
        build_trading_window_compact_line(now_utc=now_utc),
    ]

    if not rows:
        lines.append("")
        lines.append("⏳ Данные ещё собираются, общего анализа пока нет.")
        return "\n".join(lines)

    active = [row for row in rows if row["status"] == "active"]
    watch = [row for row in rows if row["status"] == "watch"]
    closed = [row for row in rows if row["status"] == "closed" or row["closeout"]]
    data_gaps = [row for row in rows if not row["has_data"]]
    weak_sources = [row for row in rows if row["grade_rank"] >= 2]
    grade_counts = Counter(row["grade"] for row in rows)
    grade_parts = [f"{grade}:{count}" for grade, count in sorted(grade_counts.items()) if grade != "?"]

    lines.append("")
    lines.append(
        f"Режим: актив <b>{len(active)}</b> | watch <b>{len(watch)}</b> | закрыто <b>{len(closed)}</b>"
        + (f" | src {' '.join(grade_parts)}" if grade_parts else "")
    )

    focus_pool = [
        row for row in rows
        if row["has_data"] and row["status"] in ("active", "watch") and not row["closeout"]
    ]
    if not focus_pool:
        focus_pool = [row for row in rows if row["has_data"] and not row["closeout"]]
    focus = sorted(focus_pool, key=lambda row: (-row["score"], row["grade_rank"], row["short_name"]))[:5]

    lines.append("")
    lines.append("<b>Куда смотреть</b>")
    if focus:
        for row in focus:
            lines.append(_analysis_focus_line(row))
    else:
        lines.append("• активного торгового фокуса сейчас нет: большинство городов уже закрывается или ждёт данных.")

    if weak_sources:
        weak_sources.sort(key=lambda row: (row["grade_rank"], -row["score"], row["short_name"]), reverse=True)
        lines.append("")
        lines.append("<b>Осторожно по источникам</b>")
        for row in weak_sources[:4]:
            reason = row.get("quality_summary") or "качество ниже нормы"
            lines.append(f"• {html_module.escape(row['short_name'])}: src {html_module.escape(row['grade'])} — {html_module.escape(str(reason))}")

    quiet = [
        row for row in sorted(rows, key=lambda row: (row["status"] != "closed", row["short_name"]))
        if row["closeout"] or row["status"] == "closed"
    ]
    if quiet:
        lines.append("")
        lines.append(f"<b>Уже не главный фокус</b>: {_analysis_join_names(quiet, 7)}")

    if data_gaps or errors:
        gaps = _analysis_join_names(data_gaps, 5)
        error_names = ", ".join(errors[:5])
        lines.append("")
        lines.append(f"⚠️ Пробелы: данные {gaps}" + (f"; ошибки {html_module.escape(error_names)}" if errors else ""))

    lines.append("")
    lines.append("🧠 Вывод: эта карточка для выбора фокуса; детали по городу открывай отдельной кнопкой города.")
    return "\n".join(lines)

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


def _operator_weather_description_from_state(icao):
    st = state.get(str(icao or "").upper()) or {}
    metar = st.get("last_metar") or st.get("last_good_metar") or {}
    if isinstance(metar, dict):
        if metar.get("weather_description_ru"):
            return str(metar["weather_description_ru"])
        return _metar_weather_description_ru(
            metar.get("raw") or "",
            metar.get("cloud_cover_category") or _metar_cloud_cover_category(
                metar.get("raw") or "",
                metar.get("sky") or [],
                bool(metar.get("cavok")),
            ),
            metar.get("phenomena") or [],
        )
    return "данные погоды неполные"


def _legacy_operator_dashboard_footer(icao):
    code = str(icao or "").upper()
    st = state.get(code) or {}
    metar = st.get("last_metar") or st.get("last_good_metar") or {}
    ctx = {
        "icao": code,
        "current_temp": _safe_float_or_none((metar or {}).get("temp_c") if isinstance(metar, dict) else None),
        "day_max": _safe_float_or_none(st.get("day_max")),
        "bot_target": _safe_float_or_none(st.get("predicted_max") or st.get("model_max_avg") or st.get("day_max")),
        "market_strike": _safe_float_or_none(st.get("target_strike") or st.get("day_max")),
        "target_local_date": st.get("last_observation_local_date") or st.get("day_state_date"),
        "bias": (st.get("last_day_state_info") or {}).get("trading_bias"),
        "source_quality_grade": (st.get("last_source_qc_info") or {}).get("source_quality_grade"),
    }
    day_info = st.get("last_day_state_info") or {}
    factors = st.get("last_factors") or {}
    current_temp = ctx.get("current_temp")
    target_strike = ctx.get("market_strike") or ctx.get("bot_target") or ctx.get("day_max") or current_temp
    target_date = ctx.get("target_local_date")

    quant = _quant_memory_context(
        code,
        current_temp=current_temp,
        target_strike=target_strike,
        local_dt=None,
        anchor_tmax=ctx.get("bot_target"),
    )
    quant_prob = _safe_float_or_none((quant or {}).get("probability_pct"))
    quant_base = int(_safe_float_or_none((quant or {}).get("total_similar_days")) or 0)
    low_quant = quant is not None and (quant_base <= 0 or (quant_prob is not None and quant_prob < 15.0))
    dry_plateau = bool(factors.get("dry_plateau_dampener") or factors.get("dry_plateau_cap"))
    peak_locked = (
        str(day_info.get("state") or "").upper() == "PEAK_LOCKED"
        or bool(day_info.get("closeout_mode"))
    )

    if not (low_quant or dry_plateau or peak_locked):
        return ""

    force_reason = ""
    if low_quant and quant_prob is not None:
        force_reason = f"Quant Memory {quant_prob:.2f}% &lt; 15%"
    elif low_quant:
        force_reason = "Quant Memory база пустая"
    elif dry_plateau:
        force_reason = "Сухое плато: апсайд заблокирован"
    elif peak_locked:
        force_reason = "Пик зафиксирован"

    sizing = _risk_sizing_context({
        "icao": code,
        "source_quality_grade": ctx.get("source_quality_grade") or "?",
        "trading_bias": ctx.get("bias"),
        "target_strike": target_strike,
        "target_local_date": target_date,
        "force_no_trade": bool(low_quant or dry_plateau or peak_locked),
        "force_reason": force_reason,
    })
    if low_quant or dry_plateau or peak_locked:
        sizing["grade"] = "D"
        sizing["units"] = 0.0
        sizing["usd"] = 0.0

    remaining_gain = _safe_float_or_none(day_info.get("remaining_gain"))
    if peak_locked:
        remaining_gain = 0.0
    elif remaining_gain is None:
        bot_target = _safe_float_or_none(ctx.get("bot_target"))
        observed = max([v for v in (ctx.get("day_max"), current_temp) if v is not None], default=None)
        remaining_gain = max(0.0, bot_target - observed) if bot_target is not None and observed is not None else 0.0

    grade = str(sizing.get("grade") or "D").upper()
    quality_grade = str(ctx.get("source_quality_grade") or "?").upper()
    quality_icon = "🟢" if quality_grade in {"A", "B"} else "🟡" if quality_grade == "C" else "🔴"
    lines = [
        f"🌤 Погода сейчас: {_operator_weather_description_from_state(code)}",
        f"• <b>Потенциал роста:</b> ~{remaining_gain:.1f}°C",
    ]
    if dry_plateau:
        lines.append("• Сухое плато: апсайд заблокирован")
    if quant is not None:
        lines.append(f"• 🧠 <b>Quant Memory:</b> {(quant_prob or 0.0):.2f}% (База: {quant_base} похожих дней)")
    lines.extend([
        f"• <b>Рекомендуемая ставка:</b> ${float(sizing.get('usd') or 0.0):.2f} ({float(sizing.get('units') or 0.0):.1f} Юнита)",
        f"• <b>Грейд:</b> Grade {grade}",
        f"• <b>Грейд качества:</b> {quality_icon} [ {quality_grade} ]",
    ])
    if force_reason:
        lines.append(f"• Причина: {force_reason}")
    return "\n".join(lines)


def _render_operator_trader_dashboard_card(icao):
    code = str(icao or "").upper()
    footer = _legacy_operator_dashboard_footer(code)
    if code in STATIONS:
        base = build_station_analysis(code)
    else:
        base = f"{code}\nданные станции восстановлены в legacy-режиме"
    return base if not footer or footer in base else f"{base}\n\n{footer}"


def build_station_analysis(icao, detailed=False):
    legacy_footer = _legacy_operator_dashboard_footer(icao)
    snapshot = get_station_snapshot(STATIONS, state, icao)
    cfg = snapshot["config"]
    st = snapshot["state"]
    d = snapshot["last_metar"]
    dm = snapshot["day_max"]
    if not d:
        return f"⏳ {cfg['name']}: данные ещё загружаются"
    for key, default in {
        "wind_dir": None,
        "wind_kt": None,
        "wind_gust": None,
        "phenomena": [],
        "sky": [],
        "cavok": False,
        "visibility_m": None,
    }.items():
        d.setdefault(key, copy.deepcopy(default))

    temp, precise = get_temp(d)
    if st.get("wu_temp") is not None:
        temp = float(st["wu_temp"])
    taf_raw = st.get("last_taf_raw") or ""
    taf    = parse_taf(taf_raw, icao) if taf_raw else {}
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
    dist = _distance_to_market_boundary(ref_t, icao)
    dist_str = rounding_risk_str(ref_t, thrs, icao)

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
    local_now = TimeOracle.get_local_time(
        icao,
        now_utc=now_utc,
        timezone_name=cfg.get("tz"),
        fallback_utc_offset=cfg.get("utc_offset"),
    )
    temporal_gate_info = TimeOracle.temporal_gate(
        icao,
        now_utc=now_utc,
        timezone_name=cfg.get("tz"),
        fallback_utc_offset=cfg.get("utc_offset"),
    )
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
        icao=icao,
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
    if temperature_contract.get("operator_lesson_active"):
        lesson_display = _safe_float_or_none(temperature_contract.get("display_tmax"))
        if lesson_display is not None:
            fcst_val = lesson_display
            outcome = get_outcome(fcst_val, icao)
            base_upside = max(0.0, fcst_val - observed_ref) if observed_ref is not None else 0.0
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
    trading_target_strike = _trading_target_strike_from_forecast(
        temperature_contract["display_tmax"],
        observed_for_level,
    )
    if trading_target_strike is None:
        trading_target_strike = next_level_target
    target_local_date_iso = local_now.date().isoformat()
    gamma_anchor_info = _resolve_live_gamma_anchor(icao, target_local_date_iso, fd)
    gamma_anchor_tmax = gamma_anchor_info.get("anchor_tmax")
    quant_memory_info = _quant_memory_context(
        icao,
        current_temp=temp,
        target_strike=trading_target_strike,
        local_dt=local_now,
        anchor_tmax=gamma_anchor_tmax,
        wind_speed_kmh=(float(d.get("wind_kt")) * 1.852) if d.get("wind_kt") is not None else None,
        cloud_cover_pct=fh.get("cloud_cover"),
        shortwave_radiation=satellite_info.get("shortwave"),
        regime_strictness=True,
    )
    monte_carlo_info = simulate_monte_carlo_lite(
        station_id=_quant_memory_station_id(icao) or icao,
        current_month=local_now.month,
        current_hour=local_now.hour,
        current_temp=temp,
        day_max=day_max_observed,
        anchor_tmax=gamma_anchor_tmax,
        target_strikes=[trading_target_strike] if trading_target_strike is not None else [],
        current_wind_speed_kmh=(float(d.get("wind_kt")) * 1.852) if d.get("wind_kt") is not None else None,
        current_cloud_cover_pct=fh.get("cloud_cover"),
        regime_strictness=True,
    )
    bot_true_prob = (quant_memory_info or {}).get("probability_pct")
    history_matches = (quant_memory_info or {}).get("total_similar_days")
    if history_matches == 0:
        bot_true_prob = None
    if (bot_true_prob is None or history_matches == 0) and (monte_carlo_info or {}).get("available"):
        target_key = f"{float(trading_target_strike):.1f}" if trading_target_strike is not None else None
        mc_prob = ((monte_carlo_info or {}).get("strike_probabilities") or {}).get(target_key)
        if mc_prob is not None:
            bot_true_prob = mc_prob
            history_matches = (monte_carlo_info or {}).get("base_days")
    market_implied_prob, market_contract_label = _market_implied_for_target(live_odds, trading_target_strike)
    quant_market_edge_pct = _quant_market_edge_pct(bot_true_prob, market_implied_prob)
    st["target_strike"] = trading_target_strike
    st["target_local_date"] = target_local_date_iso
    st["last_market_contract_label"] = market_contract_label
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
    market_leader_info = _market_leader_bucket_context(
        live_odds,
        reference_bucket=market_reference.get("market_reference_bucket"),
    )
    raw_metar_touch_info = _raw_metar_touch_context(
        icao,
        d,
        market_reference=market_reference,
        truth_contract=truth_contract,
        market_leader_info=market_leader_info,
    )
    st["last_raw_metar_touch_info"] = raw_metar_touch_info
    boundary_risk_info = st.get("last_boundary_risk_info") or {}
    edge_info = st.get("last_edge_info") or {}
    parallel_consensus_info = st.get("last_parallel_consensus_info") or {}
    bucket_probability_context = _build_card_bucket_probability_context(
        icao,
        forecast_tmax_c=temperature_contract.get("display_tmax"),
        target_strike=trading_target_strike,
        market_contract_label=market_contract_label,
        target_local_date=target_local_date_iso,
        truth_contract=truth_contract,
        boundary_risk_info=boundary_risk_info,
        edge_info=edge_info,
    )
    last_decision_info = st.get("last_decision_info") or {}
    physics_taf_brief = build_physics_taf_brief(
        icao,
        temp=temp,
        day_max=day_max_observed,
        forecast_max=temperature_contract.get("display_tmax"),
        spread=spread,
        metar=d,
        taf=taf,
        fh=fh,
        fd=fd,
        sea_breeze_risk=sb_risk,
        sea_breeze_desc=sb_desc,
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
        "temporal_status": temporal_gate_info.get("label"),
        "temporal_phase": temporal_gate_info.get("phase"),
        "temporal_gate_passed": temporal_gate_info.get("passed"),
        "sniper_window_open_time": temporal_gate_info.get("watch_phase_end"),
        "sniper_window_close_time": temporal_gate_info.get("temporal_gate_close"),
        "sniper_window_opens_in_min": temporal_gate_info.get("minutes_until_open"),
        "sniper_window_closes_in_min": temporal_gate_info.get("minutes_until_close"),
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
        "physics_taf_brief": physics_taf_brief,
        "weather_core": _json_safe(st.get("last_weather_core") or {}),
        "model_max_avg": st.get("model_max_avg"),
        "model_max_range": list(st.get("model_max_range") or []) if st.get("model_max_range") else None,
        "model_maxes": {
            key: round(value, 1)
            for key, value in (st.get("model_maxes") or {}).items()
            if value is not None
        },
        "parallel_consensus_max_c": parallel_consensus_info.get("consensus_max"),
        "parallel_consensus_confidence": parallel_consensus_info.get("consensus_confidence"),
        "parallel_consensus_spread_c": parallel_consensus_info.get("consensus_spread"),
        "parallel_consensus_delta_vs_primary_c": parallel_consensus_info.get("delta_vs_primary"),
        "parallel_consensus_regime": parallel_consensus_info.get("consensus_regime"),
        "parallel_consensus_alignment": parallel_consensus_info.get("alignment_with_primary"),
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
        "day_state": day_state_info.get("state"),
        "day_state_title": day_state_info.get("title"),
        "day_state_summary": day_state_info.get("summary"),
        "day_state_remaining_gain_c": day_state_info.get("remaining_gain"),
        "day_state_confidence": day_state_info.get("confidence"),
        "weather_regime": context_regime_info.get("regime"),
        "weather_regime_title": context_regime_info.get("title"),
        "weather_regime_summary": context_regime_info.get("summary"),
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
        "target_strike": trading_target_strike,
        "target_strike_display": f"{trading_target_strike:.1f}°C" if trading_target_strike is not None else None,
        "target_local_date": target_local_date_iso,
        "anchor_tmax_c": gamma_anchor_tmax,
        "gamma_anchor_tmax": gamma_anchor_tmax,
        "gamma_anchor_source": gamma_anchor_info.get("anchor_source"),
        "gamma_anchor_status": gamma_anchor_info.get("anchor_status"),
        "gamma_anchor_target_local_date": gamma_anchor_info.get("target_local_date"),
        "gamma_anchor_historical_anchor_allowed": gamma_anchor_info.get("historical_anchor_allowed"),
        "bot_true_prob": bot_true_prob,
        "quant_memory_probability_pct": bot_true_prob,
        "quant_memory_base": history_matches,
        "history_matches": history_matches,
        "quant_memory_method": (quant_memory_info or {}).get("method"),
        "quant_memory_regime_fallback_used": (quant_memory_info or {}).get("regime_fallback_used"),
        "quant_memory_temperature_only_similar_days": (quant_memory_info or {}).get("temperature_only_similar_days"),
        "exact_bucket_reliability": _exact_bucket_reliability_for_city(icao),
        "monte_carlo_available": (monte_carlo_info or {}).get("available"),
        "monte_carlo_method": (monte_carlo_info or {}).get("method"),
        "monte_carlo_simulations": (monte_carlo_info or {}).get("simulations"),
        "monte_carlo_base_days": (monte_carlo_info or {}).get("base_days"),
        "monte_carlo_min_base_days": (monte_carlo_info or {}).get("min_base_days"),
        "monte_carlo_reason": (monte_carlo_info or {}).get("reason"),
        "monte_carlo_p50_tmax_c": (monte_carlo_info or {}).get("p50_tmax_c"),
        "monte_carlo_p80_tmax_c": (monte_carlo_info or {}).get("p80_tmax_c"),
        "monte_carlo_p95_tmax_c": (monte_carlo_info or {}).get("p95_tmax_c"),
        "monte_carlo_strike_probabilities": (monte_carlo_info or {}).get("strike_probabilities"),
        "market_implied_prob": market_implied_prob,
        "market_contract_label": market_contract_label,
        "edge_pct": quant_market_edge_pct,
        "herbie_model_voice": model_voice_context_for(icao, target_local_date_iso),
        "herbie_risk_filter": herbie_risk_context_for(
            icao,
            target_local_date_iso,
            target_bucket=trading_target_strike,
            current_market_probability=market_implied_prob,
        ),
        "today_strategy_desk": today_strategy_desk_context_for(
            icao,
            target_local_date_iso,
            target_bucket=trading_target_strike,
        ),
        "decision": last_decision_info.get("decision"),
        "decision_reason": last_decision_info.get("reason"),
        "decision_score": last_decision_info.get("score"),
        "contract_position": last_decision_info.get("contract_position"),
        "anti_upper_neighbor_guard_active": bool(last_decision_info.get("anti_upper_neighbor_guard_active")),
        "anti_upper_neighbor_guard_level": last_decision_info.get("anti_upper_neighbor_guard_level"),
        "anti_upper_neighbor_guard_reason": last_decision_info.get("anti_upper_neighbor_guard_reason"),
        "bucket_probability_context": bucket_probability_context,
        "boundary_risk_status": boundary_risk_info.get("status"),
        "boundary_risk_score": boundary_risk_info.get("score"),
        "boundary_risk_summary": boundary_risk_info.get("summary"),
        "boundary_gap_to_next_bucket_c": boundary_risk_info.get("gap_to_next_bucket"),
        "boundary_margin_c": bucket_probability_context.get("boundary_margin_c")
        if isinstance(bucket_probability_context, dict)
        else None,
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
        "market_leader_label": market_leader_info.get("label"),
        "market_leader_bucket": market_leader_info.get("bucket"),
        "market_leader_probability": market_leader_info.get("probability"),
        "market_leader_conflict": bool(market_leader_info.get("mismatch")),
        "raw_metar_touch_active": bool(raw_metar_touch_info.get("active")),
        "raw_metar_touch_severity": raw_metar_touch_info.get("severity"),
        "raw_metar_touch_temp_c": raw_metar_touch_info.get("raw_temp_c"),
        "raw_metar_touch_bucket": raw_metar_touch_info.get("raw_bucket"),
        "raw_metar_touch_reference_max_c": raw_metar_touch_info.get("reference_max_c"),
        "raw_metar_touch_reference_bucket": raw_metar_touch_info.get("reference_bucket"),
        "raw_metar_touch_reference_source": raw_metar_touch_info.get("reference_source"),
        "raw_metar_touch_reference_status": raw_metar_touch_info.get("reference_status"),
        "raw_metar_touch_delta_c": raw_metar_touch_info.get("delta_c"),
        "raw_metar_touch_metar_time_utc": raw_metar_touch_info.get("metar_time_utc"),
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
    st["last_weather_snapshot"] = weather_snapshot
    card_text = render_station_snapshot_card(
        weather_snapshot,
        status_label=status_label,
        mode="full" if detailed else "compact",
        allow_temporal_short_circuit=False,
    )
    if legacy_footer and legacy_footer not in card_text:
        card_text = f"{card_text}\n\n{legacy_footer}"
    return card_text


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
    """Compact model quality dashboard for the operator menu."""
    as_of = datetime.now().strftime("%d.%m.%Y")
    lines = [f"📊 <b>СТАТИСТИКА МОДЕЛИ | {as_of}</b>"]

    city_rows = []
    all_errors = []
    dates = []

    for icao in STATIONS:
        cfg = STATIONS[icao]
        logs = list((state.get(icao) or {}).get("stats_log") or [])
        errors = []
        last_valid = None

        for log in logs:
            error = _safe_float_or_none(log.get("error"))
            if error is None:
                continue
            errors.append(error)
            all_errors.append(error)
            last_valid = log
            if log.get("date"):
                dates.append(str(log["date"]))

        if not errors:
            continue

        label = UI_CITY_LABELS.get(icao, cfg.get("name", icao))
        avg_error = sum(errors) / len(errors)
        mae = sum(abs(error) for error in errors) / len(errors)
        max_error = max(abs(error) for error in errors)
        city_rows.append(
            {
                "icao": icao,
                "label": label,
                "n": len(errors),
                "bias": avg_error,
                "mae": mae,
                "max_error": max_error,
                "last_date": last_valid.get("date") if last_valid else None,
                "last_error": _safe_float_or_none((last_valid or {}).get("error")),
            }
        )

    if not city_rows or not all_errors:
        lines.append("")
        lines.append("⏳ Пока нет закрытых дней с forecast/error историей.")
        lines.append("После локального closeout карточка начнёт показывать слабые и стабильные города.")
        return "\n".join(lines)

    total_days = len(all_errors)
    station_count = len(city_rows)
    network_bias = sum(all_errors) / total_days
    network_mae = sum(abs(error) for error in all_errors) / total_days
    sample_sizes = [row["n"] for row in city_rows]
    date_line = ""
    if dates:
        first_date = min(dates)
        last_date = max(dates)
        date_line = first_date if first_date == last_date else f"{first_date} → {last_date}"

    lines.append("")
    lines.append(
        f"Сеть: <b>{total_days}</b> закрытых дней / <b>{station_count}</b> городов"
        + (f" | {date_line}" if date_line else "")
    )
    lines.append(f"Ошибка: bias <b>{network_bias:+.2f}°C</b> | MAE <b>{network_mae:.2f}°C</b>")

    min_days = min(sample_sizes)
    max_days = max(sample_sizes)
    if max_days < 10:
        lines.append(f"⚠️ Истории мало: <b>{min_days}-{max_days}</b> дней на город, выводы пока мягкие.")
    else:
        lines.append(f"История: <b>{min_days}-{max_days}</b> дней на город.")

    attention = sorted(city_rows, key=lambda row: (-row["mae"], -row["max_error"], row["label"]))[:3]
    if attention:
        lines.append("")
        lines.append("<b>Требуют внимания</b>")
        for row in attention:
            lines.append(
                f"• {row['label']}: MAE <b>{row['mae']:.2f}°C</b> "
                f"(n={row['n']}, bias {row['bias']:+.2f}°)"
            )

    stable = [
        row for row in sorted(city_rows, key=lambda row: (row["mae"], -row["n"], row["label"]))
        if row["n"] >= 3 and row["mae"] <= 0.30
    ][:4]
    if stable:
        lines.append("")
        lines.append("<b>Стабильно сейчас</b>")
        lines.append("• " + " | ".join(f"{row['label']} {row['mae']:.2f}°" for row in stable))

    recent_misses = [
        row for row in city_rows
        if row.get("last_error") is not None and abs(row["last_error"]) >= 0.6
    ]
    recent_misses.sort(key=lambda row: (-abs(row["last_error"]), row["label"]))
    if recent_misses:
        lines.append("")
        lines.append("<b>Последний closeout: заметные промахи</b>")
        for row in recent_misses[:3]:
            lines.append(f"• {row['label']}: {row['last_error']:+.1f}°C")

    center_lines = _build_scenario_center_stats_lines(_read_scenario_center_clicks(), state)
    if center_lines:
        lines.append("")
        lines.extend(center_lines)

    lines.append("")
    lines.append("🧠 Вывод: это контроль слабых городов, а не доказательство торгового edge.")
    lines.append("📈 Подробный разбор BUY / WAIT смотри в «Решения». Центр — отдельная проверка прогноза.")

    return "\n".join(lines)


def _read_scenario_center_clicks():
    path = data_file("operator_shadow_trades.jsonl")
    rows = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if str(row.get("action") or "").upper() == "CENTER":
                    rows.append(row)
    except OSError:
        return []
    return rows


def _actual_max_for_center_click(row, state_map):
    icao = str(row.get("icao") or "").upper()
    target_date = str(row.get("target_local_date") or "").strip()
    if not icao or not target_date:
        return None
    for rec in reversed((state_map.get(icao) or {}).get("stats_log") or []):
        if str(rec.get("date") or "") != target_date:
            continue
        actual = _safe_float_or_none(rec.get("real_max") or rec.get("day_max") or rec.get("actual_max"))
        if actual is not None:
            return actual
    return None


def _center_bucket_from_click(row):
    extra = row.get("extra") if isinstance(row.get("extra"), dict) else {}
    if extra.get("scenario_center_between_buckets"):
        return None
    bucket = _safe_float_or_none(extra.get("scenario_center_bucket_c"))
    if bucket is None:
        bucket = _safe_float_or_none(row.get("market_strike"))
    if bucket is None:
        raw = _safe_float_or_none(extra.get("scenario_center_raw_c") or row.get("bot_target"))
        if raw is not None:
            bucket = float(round_half_up(raw))
    if _scenario_center_is_wait_zone(bucket):
        return None
    return bucket


def _center_click_display(row):
    extra = row.get("extra") if isinstance(row.get("extra"), dict) else {}
    between = _safe_float_or_none(extra.get("scenario_center_between_c"))
    if between is None:
        raw = _safe_float_or_none(extra.get("scenario_center_raw_c") or row.get("bot_target"))
        bucketish = _scenario_center_bucket_value(raw)
        if _scenario_center_is_wait_zone(bucketish):
            between = bucketish
    if between is not None:
        return f"между {_format_scenario_center_between_buckets(between)}"
    bucket = _center_bucket_from_click(row)
    if bucket is not None:
        return f"{bucket:.0f}°C"
    return "T?"


def _build_scenario_center_stats_lines(center_rows, state_map):
    if not center_rows:
        return []
    evaluated = []
    pending = []
    for row in center_rows:
        bucket = _center_bucket_from_click(row)
        actual = _actual_max_for_center_click(row, state_map)
        if bucket is None or actual is None:
            pending.append(row)
            continue
        actual_bucket = float(round_half_up(actual))
        evaluated.append(
            {
                "row": row,
                "bucket": bucket,
                "actual": actual,
                "actual_bucket": actual_bucket,
                "hit": int(round(bucket)) == int(round(actual_bucket)),
            }
        )
    hits = sum(1 for item in evaluated if item["hit"])
    lines = ["<b>🎯 Сценарный центр</b>"]
    if evaluated:
        hit_rate = hits / len(evaluated) * 100.0
        lines.append(
            f"• Нажатий: <b>{len(center_rows)}</b> | закрыто: <b>{len(evaluated)}</b> | "
            f"совпало: <b>{hits}/{len(evaluated)}</b> ({hit_rate:.0f}%) | ждём: <b>{len(pending)}</b>"
        )
    else:
        lines.append(f"• Нажатий: <b>{len(center_rows)}</b> | закрытых совпадений пока нет | ждём: <b>{len(pending)}</b>")

    recent = []
    for item in evaluated[-3:]:
        row = item["row"]
        label = UI_CITY_LABELS.get(str(row.get("icao") or "").upper(), row.get("icao"))
        mark = "✅" if item["hit"] else "❌"
        recent.append(
            f"{mark} {label}: центр {item['bucket']:.0f}°C → факт {item['actual']:.1f}°C"
        )
    if not recent:
        for row in center_rows[-3:]:
            label = UI_CITY_LABELS.get(str(row.get("icao") or "").upper(), row.get("icao"))
            display = _center_click_display(row)
            if display != "T?":
                recent.append(f"⏳ {label}: центр {display} → ждём closeout")
    if recent:
        lines.append("• Последние: " + " | ".join(recent))
    return lines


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
    print(f"  [CALLBACK] data={data} chat={chat_id}")
    try:
        if _handle_paper_trade_ticket_callback(callback_id, chat_id, data):
            return
        if _handle_shadow_trade_callback(callback_id, data):
            return
        answer_callback(callback_id)
        if unified_signal_only_telegram_mode():
            send_signal_only_notice(chat_id)
            return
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
        elif data == "morning_brief":
            print(f"    -> build_morning_briefing_card")
            send_tg(build_morning_briefing_card(), chat_id)
        elif data == "trading_windows":
            print(f"    -> build_trading_window_schedule_card")
            send_tg(build_trading_window_schedule_card(), chat_id)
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
    if unified_signal_only_telegram_mode():
        send_signal_only_notice(chat_id)
        return
    if cmd in ["/parnight", "/nightparis"]:
        send_tg(build_paris_tmin_telegram_card(log_request=True), chat_id)
        return
    if cmd in ["/brief", "/morning", "/брифинг", "/утро"]:
        send_tg(build_morning_briefing_card(), chat_id)
        return
    if cmd in ["/windows", "/trading_windows", "/окна", "/торги"]:
        send_tg(build_trading_window_schedule_card(), chat_id)
        return
    if cmd == "/entry":
        send_tg(handle_micro_entry_command(chat_id, text), chat_id)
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
        send_signal_only_notice(chat_id)
    elif cmd in ["/hide", "/hide_menu"]:
        send_signal_only_notice(chat_id)
    elif cmd in ["/all", "/analysis", "/анализ"]:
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
        send_signal_only_notice(chat_id)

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


def iter_morning_city_brief_icaos():
    """Return cities allowed to emit automatic 09:00 local morning cards."""
    if not MORNING_CITY_BRIEFS_ENABLED:
        return ()
    if MORNING_CITY_BRIEF_ICAOS:
        allowed = set(MORNING_CITY_BRIEF_ICAOS)
        return tuple(icao for icao in iter_ui_icaos() if icao in allowed)
    return tuple(iter_ui_icaos())


_MORNING_BRIEF_PRECIP_CODES = ("RA", "DZ", "SN", "SH", "FZRA", "RASN", "GR", "GS")
_MORNING_BRIEF_THUNDER_CODES = ("TS", "TSRA", "TSSN", "TSGS")


def _morning_brief_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _morning_brief_format_temp(value):
    number = _morning_brief_float(value)
    if number is None:
        return "?"
    if abs(number - round(number)) < 0.05:
        return f"{number:.0f}°"
    return f"{number:.1f}°"


def _morning_brief_percent(value):
    number = _morning_brief_float(value)
    if number is None:
        return None
    if 0 < number <= 1:
        number *= 100
    return int(round(max(0.0, min(100.0, number))))


def _morning_brief_city_name(icao, *, with_flag=False):
    label = UI_CITY_LABELS.get(icao) or STATIONS.get(icao, {}).get("name") or icao
    if with_flag:
        return str(label)
    parts = str(label).split(" ", 1)
    if len(parts) == 2 and not parts[0].isalnum():
        return parts[1]
    return str(label)


def _morning_brief_join_names(items, limit=4):
    names = []
    for item in items[:limit]:
        name = item.get("short_name") if isinstance(item, dict) else _morning_brief_city_name(item)
        names.append(html_module.escape(str(name)))
    if len(items) > limit:
        names.append(f"+{len(items) - limit}")
    return ", ".join(names)


def _morning_brief_phenomena_codes(phenomena):
    codes = []
    for item in phenomena or []:
        if isinstance(item, (list, tuple)) and item:
            code = item[0]
        else:
            code = item
        codes.append(str(code or "").upper())
    return codes


def _morning_brief_has_code(codes, tokens):
    return any(any(token in code for token in tokens) for code in codes)


def _morning_brief_cloud_summary(fh, metar):
    cover = _morning_brief_float((fh or {}).get("cloud_cover"))
    if cover is None:
        cover = _morning_brief_float((fh or {}).get("cloud_total"))
    low = _morning_brief_float((fh or {}).get("cloud_low"))
    sky_text = " ".join(str(item or "").upper() for item in (metar or {}).get("sky", []))
    cavok = bool((metar or {}).get("cavok"))

    if low is not None and low >= 65:
        return {
            "label": "☁️ низкая облачность",
            "score": 2,
            "reason": f"низкая облачность {low:.0f}%",
            "kind": "low",
        }
    if cover is not None:
        if cover <= 20:
            return {"label": "☀️ солнце", "score": 0, "reason": None, "kind": "sunny"}
        if cover <= 50:
            return {"label": "⛅ переменная", "score": 0, "reason": None, "kind": "partly"}
        if cover <= 80:
            return {
                "label": "☁️ облачно",
                "score": 1,
                "reason": f"облачность {cover:.0f}%",
                "kind": "cloudy",
            }
        return {
            "label": "☁️ пасмурно",
            "score": 2,
            "reason": f"пасмурно {cover:.0f}%",
            "kind": "overcast",
        }

    if "OVC" in sky_text:
        return {"label": "☁️ пасмурно", "score": 2, "reason": "OVC в METAR", "kind": "overcast"}
    if "BKN" in sky_text:
        return {"label": "☁️ облачно", "score": 1, "reason": "BKN в METAR", "kind": "cloudy"}
    if "SCT" in sky_text:
        return {"label": "⛅ переменная", "score": 0, "reason": None, "kind": "partly"}
    if "FEW" in sky_text or cavok:
        return {"label": "☀️ солнце", "score": 0, "reason": None, "kind": "sunny"}
    return {"label": "🌤 небо ок", "score": 0, "reason": None, "kind": "unknown"}


def _morning_brief_precip_summary(fh, fd, metar, taf):
    metar_codes = _morning_brief_phenomena_codes((metar or {}).get("phenomena"))
    taf_codes = _morning_brief_phenomena_codes((taf or {}).get("phenomena"))
    current_precip = _morning_brief_has_code(metar_codes, _MORNING_BRIEF_PRECIP_CODES)
    taf_precip = _morning_brief_has_code(taf_codes, _MORNING_BRIEF_PRECIP_CODES)
    precip_mm = _morning_brief_float(
        (fh or {}).get("precip")
        or (fh or {}).get("precipitation")
        or (fh or {}).get("rain")
        or (fd or {}).get("precip_sum")
    )
    prob = _morning_brief_percent(
        (fd or {}).get("precip_prob")
        or (fh or {}).get("precip_probability")
        or (fh or {}).get("precip_prob")
    )

    if current_precip:
        return {"label": "🌧 идёт", "score": 3, "reason": "осадки уже идут", "attention": True}
    if precip_mm is not None and precip_mm >= 0.2:
        return {
            "label": f"🌧 {precip_mm:.1f} мм",
            "score": 2,
            "reason": f"осадки {precip_mm:.1f} мм",
            "attention": True,
        }
    if prob is not None:
        if prob >= 60:
            return {
                "label": f"🌧 {prob}% вероятно",
                "score": 2,
                "reason": f"осадки {prob}%",
                "attention": True,
            }
        if prob >= 30:
            return {
                "label": f"🌦 {prob}% возможно",
                "score": 1,
                "reason": f"осадки {prob}%",
                "attention": True,
            }
        if prob >= 10:
            return {"label": f"🌦 {prob}%", "score": 0, "reason": None, "attention": False}
    if taf_precip:
        return {"label": "🌦 TAF осадки", "score": 1, "reason": "TAF даёт осадки", "attention": True}
    return {"label": "без дождя", "score": 0, "reason": None, "attention": False}


def _morning_brief_storm_summary(fh, metar, taf):
    metar_codes = _morning_brief_phenomena_codes((metar or {}).get("phenomena"))
    taf_codes = _morning_brief_phenomena_codes((taf or {}).get("phenomena"))
    if _morning_brief_has_code(metar_codes, _MORNING_BRIEF_THUNDER_CODES):
        return {"label": "⚡ сейчас", "score": 4, "reason": "гроза сейчас", "attention": True}
    if (taf or {}).get("has_thunderstorm") or _morning_brief_has_code(taf_codes, _MORNING_BRIEF_THUNDER_CODES):
        return {"label": "⚡ TAF риск", "score": 3, "reason": "TAF даёт грозу", "attention": True}

    cape = _morning_brief_float((fh or {}).get("cape"))
    lifted_index = _morning_brief_float((fh or {}).get("lifted_index"))
    unstable = lifted_index is not None and lifted_index < 0
    if cape is not None:
        if cape > 2000 or (cape > 1000 and unstable):
            return {"label": "⚡ высокий", "score": 3, "reason": f"CAPE {cape:.0f}", "attention": True}
        if cape > 500:
            return {"label": "⚡ умеренный", "score": 1, "reason": f"CAPE {cape:.0f}", "attention": True}
    return {"label": "⚡ нет", "score": 0, "reason": None, "attention": False}


def _morning_brief_wind_summary(metar):
    wind_kt = _morning_brief_float((metar or {}).get("wind_kt"))
    gust_kt = _morning_brief_float((metar or {}).get("wind_gust"))
    if gust_kt is not None and gust_kt >= 25:
        kmh = round(gust_kt * 1.852)
        return {"label": f"💨 порывы {kmh} км/ч", "score": 1, "reason": f"порывы {kmh} км/ч"}
    if wind_kt is not None and wind_kt >= 18:
        kmh = round(wind_kt * 1.852)
        return {"label": f"💨 ветер {kmh} км/ч", "score": 1, "reason": f"ветер {kmh} км/ч"}
    return {"label": None, "score": 0, "reason": None}


def _morning_brief_city_snapshot(icao):
    st = state.get(icao, {})
    metar = st.get("last_metar") or st.get("last_good_metar") or {}
    temp = _morning_brief_float(st.get("wu_temp"))
    if temp is None and metar:
        temp, _ = get_temp(metar)
    temp = _morning_brief_float(temp)

    try:
        forecast_max = _morning_brief_float(get_forecast_value(icao))
    except Exception:
        forecast_max = None
    if forecast_max is None:
        forecast_max = _morning_brief_float(st.get("model_max_avg"))

    observed_max = _morning_brief_float(st.get("day_max"))
    max_candidates = [value for value in (forecast_max, observed_max, temp) if value is not None]
    display_max = max(max_candidates) if max_candidates else None

    try:
        fh = get_forecast_hour(icao, day=0) or {}
    except Exception:
        fh = {}
    try:
        fd = get_daily_forecast(icao, day=0) or {}
    except Exception:
        fd = {}
    try:
        taf = parse_taf(st.get("last_taf_raw"), icao) if st.get("last_taf_raw") else {}
    except Exception:
        taf = {}

    cloud = _morning_brief_cloud_summary(fh, metar)
    precip = _morning_brief_precip_summary(fh, fd, metar, taf)
    storm = _morning_brief_storm_summary(fh, metar, taf)
    wind = _morning_brief_wind_summary(metar)

    reasons = [
        reason
        for reason in (cloud.get("reason"), precip.get("reason"), storm.get("reason"), wind.get("reason"))
        if reason
    ]
    risk_score = int(cloud["score"] + precip["score"] + storm["score"] + wind["score"])
    source_flags = []
    if not metar:
        source_flags.append("нет METAR")
        risk_score += 1
    forecast_missing = not (fh or fd or forecast_max is not None)
    if forecast_missing:
        source_flags.append("нет прогноза")
        risk_score += 1

    row_parts = [cloud["label"], precip["label"], storm["label"]]
    if wind["label"]:
        row_parts.append(wind["label"])
    if source_flags:
        row_parts.append("📡 " + ", ".join(source_flags[:2]))

    label = html_module.escape(_morning_brief_city_name(icao, with_flag=True))
    line = (
        f"• {label} "
        f"{_morning_brief_format_temp(temp)}→{_morning_brief_format_temp(display_max)}: "
        + " | ".join(row_parts)
    )

    return {
        "icao": icao,
        "short_name": _morning_brief_city_name(icao),
        "line": line,
        "current_temp": temp,
        "max_temp": display_max,
        "cloud_kind": cloud["kind"],
        "precip_attention": precip["attention"],
        "storm_attention": storm["attention"],
        "risk_score": risk_score,
        "reasons": reasons,
        "wu_missing": st.get("wu_temp") is None,
        "metar_missing": not bool(metar),
        "forecast_missing": forecast_missing,
    }


def _morning_brief_headline(snapshots):
    rain = [item for item in snapshots if item["precip_attention"]]
    storm = [item for item in snapshots if item["storm_attention"]]
    sun = [
        item
        for item in snapshots
        if item["cloud_kind"] in ("sunny", "partly")
        and not item["precip_attention"]
        and not item["storm_attention"]
    ]
    temp_items = [item for item in snapshots if item["max_temp"] is not None]

    bits = []
    bits.append(f"осадки: {_morning_brief_join_names(rain)}" if rain else "осадки: без явного дождя")
    bits.append(f"грозы: {_morning_brief_join_names(storm, 3)}" if storm else "грозы: нет явных")
    if sun:
        bits.append(f"солнце: {_morning_brief_join_names(sun, 3)}")
    if temp_items:
        coolest = min(temp_items, key=lambda item: item["max_temp"])
        warmest = max(temp_items, key=lambda item: item["max_temp"])
        bits.append(
            "макс: "
            f"{html_module.escape(coolest['short_name'])} {_morning_brief_format_temp(coolest['max_temp'])} - "
            f"{html_module.escape(warmest['short_name'])} {_morning_brief_format_temp(warmest['max_temp'])}"
        )
    return "🔎 <b>Главное:</b> " + "; ".join(bits[:4])


def _morning_brief_source_summary(snapshots):
    bits = []
    wu_missing = [item for item in snapshots if item["wu_missing"]]
    metar_missing = [item for item in snapshots if item["metar_missing"]]
    forecast_missing = [item for item in snapshots if item["forecast_missing"]]
    if wu_missing:
        bits.append(f"WU нет: {_morning_brief_join_names(wu_missing)}")
    if metar_missing:
        bits.append(f"METAR нет: {_morning_brief_join_names(metar_missing)}")
    if forecast_missing:
        bits.append(f"прогноз нет: {_morning_brief_join_names(forecast_missing)}")
    return "; ".join(bits)


def _trading_window_format_clock(dt_value):
    if dt_value is None:
        return "??:??"
    return dt_value.strftime("%H:%M")


def _trading_window_user_datetime(utc_dt):
    if utc_dt is None:
        return None
    utc_dt = utc_dt if utc_dt.tzinfo else utc_dt.replace(tzinfo=timezone.utc)
    if ZoneInfo is not None and USER_TIMEZONE_NAME:
        try:
            return utc_dt.astimezone(ZoneInfo(USER_TIMEZONE_NAME))
        except Exception:
            pass
    return utc_dt.astimezone(timezone.utc) + timedelta(hours=USER_UTC_OFFSET)


def _trading_window_station_clock_to_utc(icao, local_hour, now_utc):
    hour_value = _morning_brief_float(local_hour)
    if hour_value is None:
        return None
    cfg = STATIONS[icao]
    station_now = TimeOracle.get_local_time(
        icao,
        now_utc=now_utc,
        timezone_name=cfg.get("tz"),
        fallback_utc_offset=cfg.get("utc_offset"),
    )
    hour = int(math.floor(hour_value)) % 24
    minute = int(round((hour_value - math.floor(hour_value)) * 60))
    if minute >= 60:
        hour = (hour + 1) % 24
        minute -= 60
    local_dt = station_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if local_dt.tzinfo is not None:
        return local_dt.astimezone(timezone.utc)
    return local_dt.replace(tzinfo=timezone.utc) - timedelta(hours=float(cfg.get("utc_offset") or 0))


def _trading_window_peak_hour(icao):
    cfg = STATIONS.get(icao, {})
    sniper = SNIPER_WINDOWS.get(icao) or {}
    peak_hour = _parse_clock_hour(sniper.get("average_peak_time"))
    if peak_hour is None:
        peak_hour = _parse_clock_hour(sniper.get("median_peak_time"))
    if peak_hour is None:
        peak_hour = _morning_brief_float(cfg.get("peak_local"))
    return peak_hour if peak_hour is not None else 14.0


def _trading_window_display_peak_hour(icao, active_hour):
    cfg = STATIONS.get(icao, {})
    sniper = SNIPER_WINDOWS.get(icao) or {}
    peak_hour = _parse_clock_hour(sniper.get("median_peak_time"))
    if peak_hour is None:
        peak_hour = _parse_clock_hour(sniper.get("average_peak_time"))
    if peak_hour is None:
        peak_hour = _morning_brief_float(cfg.get("peak_local"))
    if peak_hour is None:
        peak_hour = active_hour
    return max(float(active_hour), float(peak_hour))


def _trading_window_city_snapshot(icao, now_utc=None):
    now_utc = now_utc or datetime.now(timezone.utc)
    cfg = STATIONS[icao]
    gate = TimeOracle.temporal_gate(
        icao,
        now_utc=now_utc,
        timezone_name=cfg.get("tz"),
        fallback_utc_offset=cfg.get("utc_offset"),
    )
    open_hour = _morning_brief_float(gate.get("open_hour")) or 8.0
    close_hour = _morning_brief_float(gate.get("close_hour")) or 16.5
    peak_hour = _trading_window_peak_hour(icao)
    active_hour = max(open_hour, peak_hour - TRADING_WINDOW_ACTIVE_LEAD_HOURS)
    active_hour = min(active_hour, close_hour)
    display_peak_hour = _trading_window_display_peak_hour(icao, active_hour)
    local_hour = _morning_brief_float(gate.get("local_hour")) or 0.0

    open_utc = _trading_window_station_clock_to_utc(icao, open_hour, now_utc)
    active_utc = _trading_window_station_clock_to_utc(icao, active_hour, now_utc)
    peak_utc = _trading_window_station_clock_to_utc(icao, display_peak_hour, now_utc)
    close_utc = _trading_window_station_clock_to_utc(icao, close_hour, now_utc)
    open_user = _trading_window_user_datetime(open_utc)
    active_user = _trading_window_user_datetime(active_utc)
    peak_user = _trading_window_user_datetime(peak_utc)
    close_user = _trading_window_user_datetime(close_utc)

    if local_hour < open_hour:
        status = "early"
        status_label = "⚪ рано"
    elif local_hour < active_hour:
        status = "watch"
        status_label = "🟡 наблюдать"
    elif local_hour <= close_hour:
        status = "active"
        status_label = "🟢 актив"
    else:
        status = "closed"
        status_label = "🔴 поздно"

    active_minutes_from_midnight = (
        active_user.hour * 60 + active_user.minute if active_user is not None else 9999
    )
    return {
        "icao": icao,
        "city": _morning_brief_city_name(icao, with_flag=True),
        "short_name": _morning_brief_city_name(icao),
        "status": status,
        "status_label": status_label,
        "local_time": gate.get("local_time"),
        "open_hour": open_hour,
        "active_hour": active_hour,
        "peak_hour": display_peak_hour,
        "close_hour": close_hour,
        "open_user": open_user,
        "active_user": active_user,
        "peak_user": peak_user,
        "close_user": close_user,
        "active_minutes_from_midnight": active_minutes_from_midnight,
        "minutes_until_open": gate.get("minutes_until_open"),
        "minutes_until_close": gate.get("minutes_until_close"),
    }


def _trading_window_sort_key(row):
    return (row.get("active_minutes_from_midnight", 9999), row.get("short_name") or "")


def _trading_window_join(items, limit=4):
    parts = []
    for item in items[:limit]:
        parts.append(
            f"{html_module.escape(item['short_name'])} {_trading_window_format_clock(item.get('active_user'))}"
        )
    if len(items) > limit:
        parts.append(f"+{len(items) - limit}")
    return ", ".join(parts)


def _trading_window_group_label(active_minutes):
    if active_minutes < 8 * 60:
        return "🌏 Раннее утро"
    if active_minutes < 12 * 60:
        return "☕ До обеда"
    if active_minutes < 14 * 60:
        return "🌤 День"
    return "🌇 После 14:00"


def _trading_window_all_city_group_lines(rows):
    buckets = []
    by_label = {}
    for row in rows:
        label = _trading_window_group_label(row.get("active_minutes_from_midnight", 9999))
        if label not in by_label:
            by_label[label] = []
            buckets.append(label)
        by_label[label].append(row)

    lines = ["🗓 <b>Все города по времени 🟢</b>"]
    for label in buckets:
        parts = [
            f"{_trading_window_format_clock(row.get('active_user'))} {html_module.escape(row['short_name'])}"
            for row in by_label[label]
        ]
        lines.append(f"• {label}: " + " | ".join(parts))
    return lines


def build_trading_window_compact_line(now_utc=None):
    rows = [_trading_window_city_snapshot(icao, now_utc=now_utc) for icao in iter_ui_icaos()]
    active = sorted([row for row in rows if row["status"] == "active"], key=_trading_window_sort_key)
    watch = sorted([row for row in rows if row["status"] == "watch"], key=_trading_window_sort_key)
    early = sorted([row for row in rows if row["status"] == "early"], key=_trading_window_sort_key)
    bits = []
    if active:
        bits.append("сейчас " + _trading_window_join(active, 4))
    if watch:
        bits.append("скоро " + _trading_window_join(watch, 3))
    elif early:
        bits.append("следующие " + _trading_window_join(early, 3))
    if not bits:
        bits.append("активные окна на сегодня уже закрылись")
    return "⏱ <b>Окна:</b> " + "; ".join(bits[:2])


def _trading_window_session_line(row):
    status = str(row.get("status") or "")
    if status == "active":
        marker = "🟢"
    elif status == "closed":
        marker = "🔴"
    else:
        marker = "🟡"
    return (
        f"• {marker} {html_module.escape(row['city'])}: "
        f"{_trading_window_format_clock(row.get('active_user'))}"
        f" → {_trading_window_format_clock(row.get('close_user'))}"
    )


def build_trading_window_schedule_card(now_utc=None):
    now_utc = now_utc or datetime.now(timezone.utc)
    now_user = _trading_window_user_datetime(now_utc)
    rows = sorted(
        [_trading_window_city_snapshot(icao, now_utc=now_utc) for icao in iter_ui_icaos()],
        key=_trading_window_sort_key,
    )

    lines = [
        "⏱ <b>Окна торгов</b>",
        f"🕐 Сейчас: {_trading_window_format_clock(now_user)} твоё",
        "🟢 сейчас торгуется · 🟡 будет позже · 🔴 уже закрыто",
        "",
        "<b>Старт сессии → конец</b>",
    ]
    lines.extend(_trading_window_session_line(row) for row in rows)
    return "\n".join(lines)


def _morning_brief_has_weather_data(snapshot):
    return (
        snapshot["current_temp"] is not None
        or snapshot["max_temp"] is not None
        or not snapshot["metar_missing"]
        or not snapshot["forecast_missing"]
    )


def _morning_brief_has_enough_weather_data(snapshots):
    if not snapshots:
        return False
    minimum_ready = min(3, len(snapshots))
    ready_count = sum(1 for item in snapshots if _morning_brief_has_weather_data(item))
    return ready_count >= minimum_ready


def _morning_bucket_memory_names(items, limit=3):
    names = [html_module.escape(str(item)) for item in items if item]
    if not names:
        return ""
    text = ", ".join(names[:limit])
    if len(names) > limit:
        text += f" +{len(names) - limit}"
    return text


def _morning_bucket_memory_line():
    upper_trap = []
    over_center = []
    noisy = []
    stable = []
    for icao in iter_ui_icaos():
        info = _exact_bucket_reliability_for_city(icao)
        if not isinstance(info, dict):
            continue
        n = _safe_float_or_none(info.get("n"))
        if n is None or n < 20:
            continue
        hit_rate = _safe_float_or_none(info.get("hit_rate"))
        trap_rate = _safe_float_or_none(info.get("tradable_upper_neighbor_trap_rate"))
        forecast_above = _safe_float_or_none(info.get("forecast_above_truth_rate"))
        model_above = _safe_float_or_none(info.get("model_above_truth_rate"))
        city = (STATIONS.get(icao) or {}).get("name") or icao
        if trap_rate is not None and trap_rate >= 0.12:
            upper_trap.append((trap_rate, city))
        elif (
            (forecast_above is not None and forecast_above >= 0.60)
            or (model_above is not None and model_above >= 0.60)
        ):
            over_center.append((max(forecast_above or 0.0, model_above or 0.0), city))
        elif hit_rate is not None and hit_rate < 0.45:
            noisy.append((1.0 - hit_rate, city))
        elif hit_rate is not None and hit_rate >= 0.62 and (trap_rate is None or trap_rate <= 0.06):
            stable.append((hit_rate, city))

    parts = []
    if upper_trap:
        upper_trap.sort(reverse=True)
        parts.append("верхний сосед опасен: " + _morning_bucket_memory_names([city for _, city in upper_trap]))
    if over_center:
        over_center.sort(reverse=True)
        parts.append("модель завышает: " + _morning_bucket_memory_names([city for _, city in over_center]))
    if noisy:
        noisy.sort(reverse=True)
        parts.append("шумно: " + _morning_bucket_memory_names([city for _, city in noisy]))
    if stable:
        stable.sort(reverse=True)
        parts.append("ровнее: " + _morning_bucket_memory_names([city for _, city in stable], limit=2))
    if not parts:
        return None
    return "🧠 <b>Память бакетов:</b> " + "; ".join(parts[:3])


def build_morning_briefing_card(now_utc=None):
    """
    One-card morning brief: current weather, day setup, and weather risks.
    It replaces the old trading-heavy full summary in the automatic 07:00 UTC send.
    """
    now_utc = now_utc or datetime.now(timezone.utc)
    user_time = (now_utc + timedelta(hours=USER_UTC_OFFSET)).strftime("%H:%M")
    utc_time = now_utc.strftime("%H:%M")
    snapshots = [_morning_brief_city_snapshot(icao) for icao in iter_ui_icaos()]

    lines = [
        "🌅 <b>Утренний брифинг Polymeteo</b>",
        f"🕐 {user_time} твоё | {utc_time} UTC",
    ]
    if not snapshots:
        lines.append("Данные ещё загружаются.")
        return "\n".join(lines)
    if not _morning_brief_has_enough_weather_data(snapshots):
        lines.append("Данные ещё загружаются: жду METAR/WU/прогноз, чтобы не отправлять пустую карточку.")
        return "\n".join(lines)

    lines.extend([
        _morning_brief_headline(snapshots),
        build_trading_window_compact_line(now_utc=now_utc),
    ])
    bucket_memory_line = _morning_bucket_memory_line()
    if bucket_memory_line:
        lines.append(bucket_memory_line)
    lines.extend([
        "",
        "🌡 <b>Сейчас → максимум дня</b>",
    ])
    lines.extend(item["line"] for item in snapshots)

    highlights = sorted(
        [item for item in snapshots if item["risk_score"] >= 2 and item["reasons"]],
        key=lambda item: (-item["risk_score"], item["short_name"]),
    )
    lines.append("")
    if highlights:
        lines.append("⚠️ <b>Что может поменять день</b>")
        for item in highlights[:5]:
            reason = "; ".join(item["reasons"][:2])
            lines.append(f"• {html_module.escape(item['short_name'])}: {html_module.escape(reason)}")
        lines.append(
            "👀 <b>Смотреть:</b> "
            + _morning_brief_join_names(highlights, 4)
            + " — там погода сильнее всего двигает Tmax."
        )
    else:
        lines.append("✅ <b>Риски:</b> без явных осадков, гроз и сильного ветра по текущим данным.")

    source_summary = _morning_brief_source_summary(snapshots)
    if source_summary:
        lines.extend(["", f"📡 <b>Данные:</b> {source_summary}"])

    return "\n".join(lines)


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
        dist = _distance_to_market_boundary(final_pred, icao)

        lines.append(f"  🎯 <b>{final_pred:.1f}°C → {outcome}</b>{pen_str}")

        if dist < 0.5:
            market_value = _station_market_value_from_c(icao, final_pred)
            if _station_market_unit(icao) == "F" and market_value is not None:
                wu_out = _format_market_outcome_from_c(final_pred, icao)
                flip = round_half_up(market_value) + (1 if market_value - int(market_value) < 0.5 else -1)
                mgn = abs(market_value - (int(market_value) + 0.5))
                lines.append(f"  🎲 <b>ЗОНА РИСКА!</b> {market_value:.1f}°F → WU покажет <b>{wu_out}</b>")
                lines.append(f"  До смены на {_format_market_value(flip, icao)}: всего {mgn:.1f}°F — жди последних 2 часов")
            else:
                wu_out = round_half_up(final_pred)
                flip   = wu_out + 1 if (final_pred - int(final_pred)) < 0.5 else wu_out - 1
                mgn    = abs(final_pred - (int(final_pred) + 0.5))
                lines.append(f"  🎲 <b>ЗОНА РИСКА!</b> {final_pred:.1f}°C → WU покажет <b>{wu_out}°C</b>")
                lines.append(f"  До смены на {flip}°C: всего {mgn:.1f}°C — жди последних 2 часов")
        elif dist < 1.0:
            market_value = _station_market_value_from_c(icao, final_pred)
            if _station_market_unit(icao) == "F" and market_value is not None:
                lines.append(f"  ⚠️ {market_value:.1f}°F → Исход: <b>{outcome}</b>  (запас {dist:.1f}°F — следи за динамикой)")
            else:
                wu_out = round_half_up(final_pred)
                mgn    = abs(final_pred - (int(final_pred) + 0.5))
                lines.append(f"  ⚠️ {final_pred:.1f}°C → Исход: <b>{wu_out}°C</b>  (запас {mgn:.1f}°C — следи за динамикой)")
        else:
            unit = "°F" if _station_market_unit(icao) == "F" else "°C"
            lines.append(f"  ✅ Далеко от порога ({dist:.1f}{unit}) — прогноз устойчивый")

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
        outcome = get_outcome(final_pred, icao)
        our_key, market_p = _market_odds_price_for_outcome(odds, outcome, icao)
        if market_p is not None:
            display_key = _format_market_label(our_key, icao)
            lines.append("")
            if market_p < 0.25:
                lines.append(f"💹 <b>ЭДЖ:</b> рынок {display_key} = {market_p:.0%}, наш прогноз → туда!")
            elif market_p > 0.75:
                lines.append(f"⚠️ Рынок перегрет ({display_key} = {market_p:.0%}) — осторожно")
            else:
                lines.append(f"💰 Рынок: {display_key} = {market_p:.0%}")

    return "\n".join(l for l in lines if l is not None)


def morning_briefing():
    """Утренний брифинг в 7:00 UTC + расчёт 9:00 по каждому городу."""
    sent_9am = {icao: False for icao in STATIONS}

    while True:
        now_utc = datetime.now(timezone.utc)

        # 07:00 UTC — общая сводка
        if (
            MORNING_SUMMARY_ENABLED
            and now_utc.hour == MORNING_BRIEF_UTC
            and now_utc.minute < MORNING_BRIEF_SEND_WINDOW_MIN
            and not bot_state["morning_sent"]
        ):
            snapshots = [_morning_brief_city_snapshot(icao) for icao in iter_ui_icaos()]
            if _morning_brief_has_enough_weather_data(snapshots):
                print("  🌅 Утренний брифинг 07:00 UTC...")
                send_tg(build_morning_briefing_card(now_utc=now_utc))
                bot_state["morning_sent"] = True
            else:
                print("  🌅 Утренний брифинг ждёт live weather data...")
        elif now_utc.hour != MORNING_BRIEF_UTC:
            bot_state["morning_sent"] = False

        # 09:00 по местному времени каждого города — детальный расчёт
        for icao in iter_morning_city_brief_icaos():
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
    """Проверяем старт после первичной загрузки без Telegram-карточек."""
    if not telegram_outbound_enabled():
        log_event("UnifiedTG", "startup verification skipped: telegram_outbound_disabled")
        return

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
    summary_text = lines[-1] if lines else "startup verification complete"
    log_event("UnifiedTG", f"startup verification kept internal: {summary_text}")

def model_refresher():
    """Обновляем модели каждые 30 мин."""
    while True:
        time.sleep(1800)
        try:
            load_all_models()
        except Exception as exc:
            mark_source_failure(
                bot_state,
                "models",
                f"{type(exc).__name__}: {exc}",
                detail="model_refresher",
            )
            print(f"  [model_refresher] {type(exc).__name__}: {exc}")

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
        try:
            print("  🌤 Обновляю полный прогноз...")
            load_all_forecasts()
        except Exception as exc:
            mark_source_failure(
                bot_state,
                "forecast",
                f"{type(exc).__name__}: {exc}",
                detail="forecast_refresher",
            )
            print(f"  [forecast_refresher] {type(exc).__name__}: {exc}")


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


WATCHDOG_TELEGRAM_SOURCE_MIN_AGE_SEC = {
    "forecast": 4 * 3600,
    "models": 2 * 3600,
    "odds": 3600,
    "metar_pipeline": 900,
}
WATCHDOG_TELEGRAM_SOURCE_ALLOWED = set(WATCHDOG_TELEGRAM_SOURCE_MIN_AGE_SEC)


def should_send_watchdog_source_telegram(source_name, source_row):
    """Keep operator Telegram quiet: source minutiae stay in runtime logs."""
    source_name = str(source_name or "")
    source_row = dict(source_row or {})
    if source_name not in WATCHDOG_TELEGRAM_SOURCE_ALLOWED:
        return False
    if is_non_critical_source(source_name):
        return False

    status = str(source_row.get("status") or "unknown")
    health_state = str(source_row.get("health_state") or "unknown")
    age = _float_or_none(source_row.get("age_seconds")) or 0.0
    min_age = float(WATCHDOG_TELEGRAM_SOURCE_MIN_AGE_SEC.get(source_name) or 3600)

    if source_name == "metar_pipeline":
        return status == "failed" or (health_state == "down" and age >= min_age)
    if source_name == "odds":
        return status == "failed" or (status == "stale" and age >= min_age)
    if source_name == "models":
        return status == "failed" or (status == "stale" and age >= min_age)
    if source_name == "forecast":
        return status == "failed" or (status == "stale" and age >= min_age)
    return False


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
    non_critical_endpoints = {"weather-com", "aviationweather", "checkwx", "api.checkwx.com"}

    for endpoint in snapshot.get("degraded", []):
        if endpoint in non_critical_endpoints:
            continue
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
        "checkwx": "CheckWX",
        "api.checkwx.com": "CheckWX",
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
            publish_runtime_monitoring_snapshot(minute_snapshot)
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


def publish_runtime_monitoring_snapshot(minute_snapshot, trade_feed_payload=None):
    """Keep minute runtime and live monitoring outputs in lockstep."""
    write_minute_runtime_snapshot(minute_snapshot)
    write_live_monitoring_outputs(
        repo_root=BASE_DIR,
        runtime_snapshot=minute_snapshot,
        trade_feed_payload=trade_feed_payload,
    )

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
                source_row = (minute_snapshot.get("sources") or {}).get(source_name, {})
                if not should_send_watchdog_source_telegram(source_name, source_row):
                    continue
                alert_key = f"source:{source_name}"
                if not should_emit_runtime_alert(bot_state, alert_key):
                    continue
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

def persist_source_high_water_receipt(
    icao, *, local_date, old_max, new_max, persisted_at_utc, source_receipt
):
    """Append one immutable high-water receipt and update its tiny pointer.

    This artifact contains only the already-proven source observation. It is
    not a reached/model decision and cannot create a paper entry. A dedicated
    transport can publish it without waiting for the full executor snapshot.
    """

    if not isinstance(source_receipt, dict):
        return None
    station = str(icao or "").upper()
    observation_id = str(source_receipt.get("source_observation_id") or "")
    first_seen = str(source_receipt.get("source_first_seen_at_utc") or "")
    observation = source_receipt.get("observation")
    observation = (
        _json_safe(copy.deepcopy(observation))
        if isinstance(observation, dict) else {}
    )
    if (
        not station or not local_date or not observation_id or not first_seen
        or source_receipt.get("status") != "PROVEN"
    ):
        return None
    identity = {
        "station": station,
        "local_date": str(local_date),
        "previous_max_c": old_max,
        "new_max_c": new_max,
        "source_observation_id": observation_id,
        "source_first_seen_at_utc": first_seen,
        "source_persisted_at_utc": str(persisted_at_utc),
    }
    receipt_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    payload = {
        "schema_version": "source_high_water_receipt_v1",
        "receipt_id": receipt_id,
        **identity,
        "provider": source_receipt.get("provider"),
        "source_first_seen_status": source_receipt.get("status"),
        "source_observation": copy.deepcopy(observation),
        "source_observation_sha256": hashlib.sha256(
            json.dumps(
                observation, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }
    with _source_high_water_receipt_lock:
        SOURCE_HIGH_WATER_RECEIPT_JOURNAL_FILE.parent.mkdir(
            parents=True, exist_ok=True,
        )
        with SOURCE_HIGH_WATER_RECEIPT_JOURNAL_FILE.open(
            "a", encoding="utf-8",
        ) as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary = SOURCE_HIGH_WATER_RECEIPT_LATEST_FILE.with_name(
            SOURCE_HIGH_WATER_RECEIPT_LATEST_FILE.name + ".incoming"
        )
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, SOURCE_HIGH_WATER_RECEIPT_LATEST_FILE)
    return payload


def persist_station_day_max_before_slow_context(
    icao, temp, *, now_utc=None, source_receipt=None
):
    with _station_source_state_lock:
        return _persist_station_day_max_before_slow_context_locked(
            icao,
            temp,
            now_utc=now_utc,
            source_receipt=source_receipt,
        )


def _persist_station_day_max_before_slow_context_locked(
    icao, temp, *, now_utc=None, source_receipt=None
):
    """Persist an observed station-day maximum before slow enrichment.

    The authoritative observation and first-seen clock are already complete
    at this point. Forecast, market and nearby-station calls may take minutes,
    so delaying the existing day-max write behind them creates avoidable
    source-to-transition latency. This helper changes only write ordering; it
    performs no model, market, paper, owner or order action.
    """

    numeric_temp = _safe_float_or_none(temp)
    if numeric_temp is None:
        return {
            "advanced": False,
            "old_max": state[icao].get("day_max"),
            "new_max": None,
            "persisted_at_utc": None,
        }

    local_today, _ = get_station_local_day(icao, now_utc=now_utc)
    _apply_saved_day_max_floor_to_state(icao, local_today)
    st = state[icao]
    old_max = _safe_float_or_none(st.get("day_max"))
    if old_max is not None and numeric_temp <= old_max:
        return {
            "advanced": False,
            "old_max": old_max,
            "new_max": old_max,
            "persisted_at_utc": None,
        }

    observed_now = now_utc or datetime.now(timezone.utc)
    cfg = STATIONS[icao]
    max_local_dt = observed_now + timedelta(hours=cfg["utc_offset"])
    st["day_max"] = numeric_temp
    st["day_max_time_local"] = max_local_dt.strftime("%H:%M")
    st["day_max_hour_local"] = max_local_dt.hour + max_local_dt.minute / 60
    st["day_max_time_unknown"] = False
    persisted_at = observed_now.isoformat(timespec="seconds")
    st["day_max_source_persisted_at_utc"] = persisted_at
    if isinstance(source_receipt, dict):
        st["day_max_source_provider"] = source_receipt.get("provider")
        st["day_max_source_observation"] = copy.deepcopy(source_receipt.get("observation"))
        st["day_max_source_observation_id"] = source_receipt.get("source_observation_id")
        st["day_max_source_first_seen_at"] = source_receipt.get("source_first_seen_at_utc")
        st["day_max_source_first_seen_status"] = source_receipt.get("status")
        st["day_max_source_first_seen_by_id"] = dict(
            source_receipt.get("source_first_seen_by_id") or {}
        )
    save_day_state()
    receipt = persist_source_high_water_receipt(
        icao,
        local_date=local_today,
        old_max=old_max,
        new_max=numeric_temp,
        persisted_at_utc=persisted_at,
        source_receipt=source_receipt,
    )
    return {
        "advanced": True,
        "old_max": old_max,
        "new_max": numeric_temp,
        "local_date": local_today,
        "persisted_at_utc": persisted_at,
        "source_high_water_receipt_id": (
            receipt.get("receipt_id") if isinstance(receipt, dict) else None
        ),
    }


def poll_station(icao):
    cfg = STATIONS[icao]
    st  = state[icao]
    ensure_station_day_state_current(icao)
    mark_station_attempt(st, sources=["taf", "metar"])
    station_sources = []

    # TAF — сохраняем полный блок от строки "TAF ICAO..." до конца файла
    mark_source_attempt(bot_state, "taf_fetch", city=icao)
    taf_raw = fetch(
        cfg["taf_url"],
        timeout=MINUTE_CYCLE_FETCH_TIMEOUT_SEC,
        retries=MINUTE_CYCLE_FETCH_RETRIES,
        retry_delay=0,
        source="TAFFetch",
    )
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
        if (
            has_publishable_snapshot
            and not used_cached_metar
            and (not cfg.get("wu_location") or _wu_current_snapshot_fresh(st))
        ):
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

    day_max_source_receipt = {
        "provider": metar_source,
        "observation": copy.deepcopy(d),
        "source_observation_id": st.get("last_good_metar_observation_id"),
        "source_first_seen_at_utc": st.get("last_good_metar_first_seen_at"),
        "status": st.get("last_good_metar_first_seen_status"),
        "source_first_seen_by_id": dict(st.get("last_good_metar_first_seen_by_id") or {}),
    }

    # ── WU live proxy: для WU-resolution cities держим live temp станции резолюции ──
    # Важно: это live current temp, а не финализированный daily-history max для settlement.
    if cfg.get("wu_location"):
        wu = fetch_wu_current(icao)
        if wu and wu["temp"] is not None:
            st["wu_temp"]     = wu["temp"]
            st["wu_time_utc"] = wu["time_utc"]
            st["last_wu_obs"] = wu

    # Persist the already-known source fact before slow forecast, market and
    # nearby-station enrichment. The later alert block consumes this receipt
    # so its behavior remains unchanged.
    day_max_advance = persist_station_day_max_before_slow_context(
        icao, temp, source_receipt=day_max_source_receipt
    )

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
        wind_speed = _safe_float_or_none(d.get("wind_kt")) or 0.0
        wind_gust = _safe_float_or_none(d.get("wind_gust")) or 0.0
        local_hour_for_weather_alert = (datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])).hour
        if (
            old_type != new_type
            and new_type != "другой"
            and (wind_speed >= 14 or wind_gust >= 22)
            and _weather_operator_alert_allowed(icao, "wind_regime", local_hour=local_hour_for_weather_alert)
        ):
            _mark_weather_operator_alert_sent(icao, "wind_regime")
            send_city_tg(
                icao,
                f"🌪️ <b>{cfg['name']} | ВЕТЕР ИЗМЕНИЛСЯ</b>\n"
                f"Было: {old_type} → Стало: {new_type}\n"
                f"Прогноз может измениться на 2–3°C"
            )
    st["prev_wind_label"] = wind_label

    # Алерт: ОСАДКИ НАЧАЛИСЬ/ЗАКОНЧИЛИСЬ (кулдаун 30 минут)
    has_rain = _phenomena_has_precip(d.get("phenomena"))
    if st["prev_has_rain"] is not None and st["prev_has_rain"] != has_rain:
        local_hour_for_weather_alert = (datetime.now(timezone.utc) + timedelta(hours=cfg["utc_offset"])).hour
        if _weather_operator_alert_allowed(icao, "precip_start", local_hour=local_hour_for_weather_alert):
            if has_rain:
                _mark_weather_operator_alert_sent(icao, "precip_start")
                send_city_tg(
                    icao,
                    f"🌧️ <b>{cfg['name']} | ОСАДКИ НАЧАЛИСЬ</b>\n"
                    f"Температура упадёт на 2°C — проверь ставку"
                )
            else:
                print(f"  🌤 {icao} precip ended; Telegram weather-change alert suppressed")
    st["prev_has_rain"] = has_rain

    # The day maximum was persisted immediately after source acquisition.
    # Continue the existing alert/model behavior using the preserved old max.
    if day_max_advance["advanced"]:
        old_max = day_max_advance["old_max"]
        local_today_for_floor = day_max_advance["local_date"]
        # Уведомление только если реальный скачок >= 0.5°C и не было алерта последние 10 мин
        last_max_alert = st.get("last_max_alert_time", 0)
        alert_temp = round(float(temp), 1)
        alert_key = f"{local_today_for_floor}|{alert_temp:.1f}"
        persisted_alert_key = f"{str(icao).upper()}|{alert_key}"
        already_sent_same_max = (
            st.get("last_max_alert_key") == alert_key
            or _day_max_alert_already_sent(
                icao,
                local_today_for_floor,
                persisted_alert_key,
            )
        )
        if (old_max is not None
                and temp - old_max >= 0.5
                and _day_max_operator_alert_allowed(icao, old_max, temp, local_hour=st.get("day_max_hour_local"))
                and not already_sent_same_max
                and time.time() - last_max_alert > 600):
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
            semantic_alert_key = _day_max_alert_semantic_key(
                icao,
                local_today_for_floor,
                alert_temp,
                truth_contract,
            )
            semantic_duplicate = (
                st.get("last_max_alert_semantic_key") == semantic_alert_key
                or _day_max_alert_already_sent(
                    icao,
                    local_today_for_floor,
                    persisted_alert_key,
                    semantic_alert_key,
                )
            )
            if semantic_duplicate:
                print(f"  🔁 {icao} duplicate day max alert suppressed: {semantic_alert_key}")
            alert_forecast = max(
                v for v in [
                    get_forecast_value(icao),
                    pred_adj,
                    temp,
                ] if v is not None
            )
            if (
                not semantic_duplicate
                and resolution_guard.get("alert_allowed")
                and truth_contract.get("hard_max_alert_allowed")
            ):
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

            if (
                not semantic_duplicate
                and resolution_guard.get("alert_allowed")
                and truth_contract.get("hard_max_alert_allowed")
            ):
                st["last_max_alert_time"] = time.time()
                st["last_max_alert_key"] = alert_key
                st["last_max_alert_semantic_key"] = semantic_alert_key
                st["last_max_alert_temp"] = alert_temp
                _mark_day_max_alert_sent(
                    icao,
                    local_today_for_floor,
                    persisted_alert_key,
                    semantic_alert_key,
                    sent_at=st["last_max_alert_time"],
                )
                # Persist the alert key before sending. If the process restarts after
                # Telegram delivery, the same confirmed max will not be announced twice.
                save_day_state()
                send_city_tg(
                    icao,
                    f"📈 <b>{cfg['name']} | НОВЫЙ ДНЕВНОЙ MAX</b>\n"
                    f"T = <b>{temp:.1f}°C</b> (было {old_max:.1f}°C, +{temp-old_max:.1f}°C)\n"
                    f"🎯 Market truth сейчас: <b>{get_outcome(truth_contract.get('canonical_max_c'), icao)}</b>\n"
                    f"🪜 Статус: <b>{truth_contract.get('decision_ladder')}</b> | "
                    f"алерт: <b>{truth_contract.get('alert_status')}</b>"
                    + model_str + adj_str
                )
            elif not semantic_duplicate:
                print(
                    f"  🛑 {icao} provisional MAX alert suppressed: "
                    f"{resolution_guard.get('reason') or truth_contract.get('reason')} "
                    f"[{truth_contract.get('alert_status')}]"
                )
        elif old_max is not None and temp - old_max >= 0.5 and already_sent_same_max:
            print(f"  🔁 {icao} duplicate day max alert suppressed: {alert_key}")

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

def _console_card_mode():
    mode = str(os.environ.get("POLYMETEO_CONSOLE_CARD_MODE") or "operator").strip().lower()
    return mode if mode in {"operator", "full"} else "operator"


def _console_card_status_label(truth_contract):
    ladder = str((truth_contract or {}).get("decision_ladder") or "")
    alert_status = str((truth_contract or {}).get("alert_status") or "")
    divergence_status = str((truth_contract or {}).get("source_divergence_status") or "")
    if ladder == "blocked_by_source_mismatch" or divergence_status:
        return "SOURCE REVIEW"
    if alert_status == "market_confirmed_max" or ladder == "market_confirmed":
        return "CONFIRMED"
    if alert_status == "pending_settlement_confirmation" or ladder == "confirmed":
        return "REFERENCE"
    if ladder == "candidate":
        return "WATCH"
    return "INFO"


def _console_card_reasons(*, truth_contract, market_note, distance_to_boundary, forecast_outcome, reference_outcome):
    reasons = []
    ladder = str((truth_contract or {}).get("decision_ladder") or "")
    alert_status = str((truth_contract or {}).get("alert_status") or "")
    divergence_status = str((truth_contract or {}).get("source_divergence_status") or "")
    note = str(market_note or "").lower()
    if ladder == "blocked_by_source_mismatch" or divergence_status or "mismatch" in note or "source review" in note:
        reasons.append("source")
    if distance_to_boundary is not None and distance_to_boundary < 0.5:
        reasons.append("boundary")
    if forecast_outcome not in {None, "?"} and reference_outcome not in {None, "?"} and forecast_outcome != reference_outcome:
        reasons.append("forecast")
    if alert_status == "market_confirmed_max" or ladder == "market_confirmed":
        reasons.append("confirmed")
    return reasons


def _format_console_station_card(
    *,
    cfg,
    temp_str,
    age_str,
    src_str,
    day_max_str,
    weather_text,
    status_label,
    reference_outcome,
    forecast_outcome,
    distance_str,
    reasons,
    market_note,
):
    reason_text = ", ".join(reasons) if reasons else "normal"
    clean_note = str(market_note or "").strip()
    if clean_note.startswith("|"):
        clean_note = clean_note[1:].strip()
    line_1 = (
        f"  [{status_label}] {cfg['name']} | T={temp_str}{age_str} {src_str} "
        f"| MAX={day_max_str} | {weather_text}"
    )
    line_2 = (
        f"    bucket: {reference_outcome or '?'} | forecast: {forecast_outcome or '?'} "
        f"| boundary: {distance_str} | why: {reason_text}"
    )
    if clean_note:
        line_2 = f"{line_2} | note: {clean_note}"
    return line_1, line_2


def print_console():
    print("\n" + "═"*60)
    mode = _console_card_mode()
    print(f"  ⏰ {datetime.now().strftime('%H:%M:%S')} | PolymeteoX v4.0 | cards={mode}")
    print("═"*60)
    hidden = 0
    shown = 0
    for icao in STATIONS:
        cfg  = STATIONS[icao]
        st   = state[icao]
        d    = st["last_metar"]
        if not d:
            if mode == "full":
                print(f"  [NO DATA] {cfg['name']}: нет данных")
            else:
                hidden += 1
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
            dist = _distance_to_market_boundary(ref_t, icao)
            unit = "°F" if _station_market_unit(icao) == "F" else "°C"
            dist_str = f"{dist:.2f}{unit}" if dist is not None else "—"
            warn = " 🚨" if dist is not None and dist < 0.4 else ""
        else:
            dist_str = "—"
            warn = ""
        temp_str = f"{temp:.1f}°C" if temp is not None else "—"
        dm_str  = f"{dm:.1f}°C" if dm is not None else "—"
        age_str = f" ({st['metar_age_min']}мин)" if st["metar_age_min"] is not None else ""
        src_str = "✅AVX" if d.get("source") == "AviationWX" else "⚠️NOAA"
        market_note = _market_reference_compact_note(market_reference_state, day_max=dm, icao=icao)
        status_label = _console_card_status_label(truth_contract)
        reasons = _console_card_reasons(
            truth_contract=truth_contract,
            market_note=market_note,
            distance_to_boundary=dist,
            forecast_outcome=pr,
            reference_outcome=out,
        )
        if mode == "operator" and not reasons:
            hidden += 1
            continue
        line_1, line_2 = _format_console_station_card(
            cfg=cfg,
            temp_str=temp_str,
            age_str=age_str,
            src_str=src_str,
            day_max_str=dm_str,
            weather_text=ph,
            status_label=status_label,
            reference_outcome=out,
            forecast_outcome=pr,
            distance_str=f"{dist_str}{warn}",
            reasons=reasons,
            market_note=market_note,
        )
        print(line_1)
        print(line_2)
        shown += 1
    if mode == "operator":
        if shown == 0:
            print("  [QUIET] Нет активных карточек: обычные города скрыты.")
        print(f"  скрыто обычных строк: {hidden} | полный режим: POLYMETEO_CONSOLE_CARD_MODE=full")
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
    if not _operator_alert_city_allowed(icao):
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
    COOLDOWN      = 3600  # 60 минут на контракт
    MIN_MKT       = 0.01  # 1¢
    MAX_MKT       = 0.10  # 10¢
    MIN_P         = 0.50  # наш минимальный порог
    MIN_EDGE      = 0.50  # минимальный разрыв

    time.sleep(90)  # ждём пока загрузятся данные при старте

    while True:
        try:
            now_utc = datetime.now(timezone.utc)
            total_alerts = 0

            for icao in TELEGRAM_ALERT_ICAOS:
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
    initial_delay_sec = _heavy_init_initial_delay_sec()
    try:
        step_delay_sec = max(0.0, float(get_env("POLYMETEO_HEAVY_INIT_STEP_DELAY_SEC", "3")))
    except Exception:
        step_delay_sec = 3.0

    if initial_delay_sec > 0:
        time.sleep(initial_delay_sec)

    def pause_between_steps():
        if step_delay_sec > 0:
            time.sleep(step_delay_sec)

    print("  📊 Загружаю мульти-модельный прогноз (GFS + ECMWF + ICON)...")
    load_all_models()
    pause_between_steps()
    print("  🌤 Загружаю полный прогноз (влажность, UV, осадки)...")
    load_all_forecasts()
    pause_between_steps()
    print("  🛰 Загружаю спутниковую радиацию...")
    load_all_satellite_radiation()
    pause_between_steps()
    print("  💰 Загружаю котировки Polymarket...")
    fetch_all_live_odds()
    pause_between_steps()
    print("  📡 Загружаю данные PWS станций...")
    fetch_all_pws()


def heavy_refresh_enabled():
    """Whether heavy model/forecast/satellite sweeps may run in this process.

    The compute-server collector is latency-sensitive.  Its previous monolith
    ran all heavy sweeps alongside the station loop and the main thread was
    throttled by MemoryHigh for hours.  An explicit environment value wins;
    otherwise collector-only mode fails safe with heavy refresh disabled.
    """
    explicit = str(get_env("POLYMETEO_HEAVY_REFRESH_ENABLED", "") or "").strip()
    if explicit:
        return explicit.lower() in {"1", "true", "yes", "on"}
    return not SERVER_SAFE_COLLECTOR_ONLY


_HEAVY_CONTEXT_FIELDS = (
    "model_max_avg",
    "model_max_range",
    "model_maxes",
    "model_maxes_tomorrow",
    "model_maxes_by_day",
    "model_cycle_updated_at",
    "forecast_full",
    "forecast_loaded_at",
    "satellite_radiation",
    "satellite_loaded_at",
)


def apply_heavy_weather_context(payload):
    """Merge a validated short-lived worker artifact into collector state."""
    if not isinstance(payload, dict):
        return {"status": "NO_EVIDENCE", "reason": "payload_not_mapping", "applied": []}
    if payload.get("schema_version") != "executor_heavy_weather_context_v1":
        return {"status": "NO_EVIDENCE", "reason": "schema_mismatch", "applied": []}
    if payload.get("live_trading_allowed") is not False or payload.get("orders_allowed") is not False:
        return {"status": "NO_EVIDENCE", "reason": "unsafe_payload_contract", "applied": []}
    rows = payload.get("rows")
    if not isinstance(rows, dict):
        return {"status": "NO_EVIDENCE", "reason": "rows_missing", "applied": []}
    now_utc = datetime.now(timezone.utc)
    applied = []
    rejected = []
    for raw_station, row in rows.items():
        station = str(raw_station or "").upper()
        if station not in state or not isinstance(row, dict) or row.get("station") != station:
            rejected.append({"station": station, "reason": "station_identity_mismatch"})
            continue
        if row.get("status") != "PROVEN" or row.get("decision_influence") is not False:
            rejected.append({"station": station, "reason": "row_contract_not_proven"})
            continue
        try:
            refreshed_at = datetime.fromisoformat(
                str(row.get("refreshed_at_utc") or "").replace("Z", "+00:00")
            )
            if refreshed_at.tzinfo is None:
                refreshed_at = refreshed_at.replace(tzinfo=timezone.utc)
        except Exception:
            rejected.append({"station": station, "reason": "refreshed_at_invalid"})
            continue
        if refreshed_at > now_utc + timedelta(seconds=30):
            rejected.append({"station": station, "reason": "refreshed_at_future"})
            continue
        for field in _HEAVY_CONTEXT_FIELDS:
            if field in row:
                state[station][field] = copy.deepcopy(row.get(field))
        state[station]["heavy_context_loaded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        applied.append(station)
    return {
        "status": "PROVEN" if applied else "NO_EVIDENCE",
        "reason": "validated_rows_applied" if applied else "no_valid_rows",
        "applied": applied,
        "rejected": rejected,
    }


def load_heavy_weather_context_file():
    try:
        payload = json.loads(HEAVY_WEATHER_CONTEXT_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "NO_EVIDENCE", "reason": f"artifact_unavailable:{type(exc).__name__}", "applied": []}
    return apply_heavy_weather_context(payload)


def heavy_context_file_refresher():
    """Cheap file-only merge; network work belongs to the short-lived worker."""
    while True:
        result = load_heavy_weather_context_file()
        if result.get("status") == "PROVEN":
            print(f"  🧩 Heavy context merged: {len(result.get('applied') or [])} stations")
        _maintain_collector_memory("heavy_context_merge")
        time.sleep(60)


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
            runtime_cycle = bot_state.get("runtime_cycle") or {}
            if str(runtime_cycle.get("status") or "").lower() == "running":
                print("  ℹ️ Startup warmup METAR stop: main station cycle already running")
                break
            poll_station(icao)
    except Exception as e:
        print(f"  [startup warmup metar] {e}")


def should_emit_partial_trade_feed_export(
    *,
    poll_index: int,
    cycle_started_at: float,
    last_export_poll_index,
    last_export_elapsed_sec,
    refresh_every_cities: int,
    refresh_every_sec: int,
) -> bool:
    refresh_every_cities = max(1, int(refresh_every_cities or 1))
    refresh_every_sec = max(1, int(refresh_every_sec or 1))
    if poll_index <= 0:
        return False

    elapsed_sec = max(0.0, time.time() - float(cycle_started_at or time.time()))
    cities_since_export = poll_index if last_export_poll_index is None else max(0, poll_index - int(last_export_poll_index))
    secs_since_export = elapsed_sec if last_export_elapsed_sec is None else max(0.0, elapsed_sec - float(last_export_elapsed_sec))
    return cities_since_export >= refresh_every_cities or secs_since_export >= refresh_every_sec


def trade_feed_heartbeat_publisher():
    """Continuously refresh runtime trade-feed artifacts during long station cycles.

    The main station poll can take several minutes on the 1-CPU VPS, especially
    during startup or transient source/network degradation. This heartbeat keeps
    `runtime/polytrade_signals.json` and `monitoring/live_status.json` fresh
    without waiting for the full cycle to finish. It does not refresh settlement
    state, change gates, or emit trading actions.
    """
    interval_sec = _trade_feed_heartbeat_interval_sec()
    initial_delay_sec = _trade_feed_heartbeat_initial_delay_sec()

    if initial_delay_sec > 0:
        time.sleep(initial_delay_sec)

    while True:
        try:
            trade_feed_payload = export_trade_feed(STATIONS, state, refresh_settlement=False) or {}
            sync_odds_source_from_trade_feed(bot_state, trade_feed_payload)
            minute_snapshot = build_minute_runtime_snapshot(
                stations=STATIONS,
                state=state,
                bot_state=bot_state,
                network_health=summarize_runtime_network_health(),
                poll_interval=POLL_INTERVAL,
            )
            publish_runtime_monitoring_snapshot(
                minute_snapshot,
                trade_feed_payload=trade_feed_payload,
            )
            _refresh_trade_feed_odds_tail()
            _maintain_collector_memory("trade_feed_heartbeat")
        except Exception as exc:
            log_event_throttled(
                "TradeFeedHeartbeat",
                f"heartbeat export skipped: {type(exc).__name__}: {exc}",
                throttle_key="TradeFeedHeartbeat:export_skipped",
                window_sec=300,
            )
        time.sleep(interval_sec)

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

    if SERVER_SAFE_HIDE_CITY_LIST:
        print("""
╔═══════════════════════════════════════════════════════════╗
║  🌍 POLYMETEO SERVER COLLECTOR                           ║
║  Collector-only runtime · city list redacted             ║
║  Live weather / market snapshots · no strategy surfaces  ║
╚═══════════════════════════════════════════════════════════╝
""")
    else:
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
    telegram_listener_enabled = TELEGRAM_LISTENER_ENABLED and not SERVER_SAFE_COLLECTOR_ONLY
    if telegram_listener_enabled:
        threading.Thread(target=bot_listener, daemon=True).start()
    else:
        print("  ℹ️ Telegram listener disabled for this instance (collector/passive mode)")
    threading.Thread(target=init_startup_warmup, daemon=True).start()  # FAST STARTUP WARMUP
    heavy_enabled = heavy_refresh_enabled()
    if heavy_enabled:
        threading.Thread(target=init_heavy_data, daemon=True).start()  # BACKGROUND LOAD
    else:
        print("  ℹ️ Heavy model/forecast/satellite refresh disabled in collector process")
        initial_heavy_context = load_heavy_weather_context_file()
        print(
            "  🧩 Heavy context artifact: "
            f"{initial_heavy_context.get('status')} "
            f"applied={len(initial_heavy_context.get('applied') or [])}"
        )
    telegram_output_enabled = telegram_outbound_enabled()
    unified_signal_only = unified_signal_only_telegram_mode()
    if not SERVER_SAFE_COLLECTOR_ONLY and telegram_output_enabled and not unified_signal_only:
        threading.Thread(target=auto_summary,       daemon=True).start()
        threading.Thread(target=morning_briefing,   daemon=True).start()
    elif not telegram_output_enabled:
        print("  ℹ️ Telegram outbound disabled: auto summary and morning briefing not started")
    elif unified_signal_only:
        print("  ℹ️ Unified Telegram signal-only mode: legacy menu/briefing flows not started")
    if heavy_enabled:
        threading.Thread(target=model_refresher, daemon=True).start()
    # threading.Thread(target=odds_refresher,     daemon=True).start()  # disabled: quotes not needed
    threading.Thread(target=midnight_resetter,  daemon=True).start()
    if heavy_enabled:
        threading.Thread(target=forecast_refresher, daemon=True).start()
        threading.Thread(target=satellite_refresher, daemon=True).start()
    threading.Thread(target=pws_refresher,      daemon=True).start()
    if not heavy_enabled:
        threading.Thread(target=heavy_context_file_refresher, daemon=True).start()
    threading.Thread(target=trade_feed_heartbeat_publisher, daemon=True).start()
    threading.Thread(target=hourly_history_backup, daemon=True).start()  # HOURLY BACKUP
    threading.Thread(target=data_watchdog,        daemon=True).start()  # DATA WATCHDOG
    threading.Thread(target=startup_verification, daemon=True).start()  # STARTUP CHECK
    threading.Thread(target=utc_offset_updater,   daemon=True).start()  # DST UPDATER (PASS 10)
    if ALL_CITY_SOURCE_FAST_CHECK_ENABLED:
        threading.Thread(
            target=all_city_source_fast_check_loop,
            daemon=True,
            name="all-city-source-fast-check-v1",
        ).start()
        print(
            "  ⚡ All-city source fast-check enabled: "
            f"sweep<={ALL_CITY_SOURCE_FAST_CHECK_SWEEP_SEC:.1f}s "
            f"hot={ALL_CITY_SOURCE_FAST_CHECK_HOT_SEC:.1f}s"
        )
    else:
        print("  ℹ️ All-city source fast-check disabled for this instance")
    if (
        not SERVER_SAFE_DISABLE_STRATEGY_SURFACES
        and not SERVER_SAFE_COLLECTOR_ONLY
        and not unified_signal_only
    ):
        threading.Thread(target=edge_scanner,         daemon=True).start()  # EDGE ALERTS (1-10¢)
    threading.Thread(target=backtest_snapshot_logger, daemon=True).start()  # BACKTEST DATASET
    if (
        not SERVER_SAFE_DISABLE_STRATEGY_SURFACES
        and not SERVER_SAFE_COLLECTOR_ONLY
        and not unified_signal_only
    ):
        scan_cheap_no_markets()  # disabled for now

    time.sleep(1)

    while True:
        cycle_started_at = time.time()
        mark_cycle_start(bot_state, cycle_name="station_poll")
        updated_cities = []
        partial_cities = []
        failed_cities = []
        safe_preview_refresh_every = _trade_feed_refresh_every_cities_default()
        try:
            trade_feed_refresh_every_cities = max(
                1,
                int(
                    get_env(
                        "POLYMETEO_TRADE_FEED_REFRESH_EVERY_CITIES",
                        str(safe_preview_refresh_every),
                    )
                ),
            )
        except Exception:
            trade_feed_refresh_every_cities = safe_preview_refresh_every
        trade_feed_refresh_every_sec = _trade_feed_refresh_every_sec_default()
        last_partial_trade_feed_export_poll_index = None
        last_partial_trade_feed_export_elapsed_sec = None
        for poll_index, icao in enumerate(_ordered_station_poll_icaos(), start=1):
            result = poll_station(icao) or {}
            status = result.get("status")
            if status == "fresh":
                updated_cities.append(icao)
            elif status == "partial":
                partial_cities.append(icao)
            else:
                failed_cities.append(icao)
            update_cycle_progress(
                bot_state,
                updated_cities=updated_cities,
                partial_cities=partial_cities,
                failed_cities=failed_cities,
            )
            if should_emit_partial_trade_feed_export(
                poll_index=poll_index,
                cycle_started_at=cycle_started_at,
                last_export_poll_index=last_partial_trade_feed_export_poll_index,
                last_export_elapsed_sec=last_partial_trade_feed_export_elapsed_sec,
                refresh_every_cities=trade_feed_refresh_every_cities,
                refresh_every_sec=trade_feed_refresh_every_sec,
            ):
                try:
                    trade_feed_payload = export_trade_feed(STATIONS, state, refresh_settlement=False) or {}
                    sync_odds_source_from_trade_feed(bot_state, trade_feed_payload)
                    minute_snapshot = build_minute_runtime_snapshot(
                        stations=STATIONS,
                        state=state,
                        bot_state=bot_state,
                        network_health=summarize_runtime_network_health(),
                        poll_interval=POLL_INTERVAL,
                    )
                    publish_runtime_monitoring_snapshot(
                        minute_snapshot,
                        trade_feed_payload=trade_feed_payload,
                    )
                    last_partial_trade_feed_export_poll_index = poll_index
                    last_partial_trade_feed_export_elapsed_sec = max(0.0, time.time() - cycle_started_at)
                except Exception as exc:
                    log_event_throttled(
                        "TradeFeedPreview",
                        f"partial trade feed refresh skipped: {type(exc).__name__}: {exc}",
                        throttle_key="TradeFeedPreview:refresh_skipped",
                        window_sec=300,
                    )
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
        publish_runtime_monitoring_snapshot(minute_snapshot)
        trade_feed_payload = {}
        try:
            trade_feed_payload = export_trade_feed(STATIONS, state) or {}
            _record_dry_run_from_trade_feed(trade_feed_payload)
            if sync_odds_source_from_trade_feed(bot_state, trade_feed_payload):
                minute_snapshot = build_minute_runtime_snapshot(
                    stations=STATIONS,
                    state=state,
                    bot_state=bot_state,
                    network_health=summarize_runtime_network_health(),
                    poll_interval=POLL_INTERVAL,
                )
                publish_runtime_monitoring_snapshot(
                    minute_snapshot,
                    trade_feed_payload=trade_feed_payload,
                )
        except Exception as exc:
            print(f"  [TRADE FEED EXPORT] {exc}")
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
                publish_runtime_monitoring_snapshot(
                    minute_snapshot,
                    trade_feed_payload=trade_feed_payload,
                )
                trade_feed_payload = export_trade_feed(STATIONS, state) or trade_feed_payload
                _record_dry_run_from_trade_feed(trade_feed_payload)
                if sync_odds_source_from_trade_feed(bot_state, trade_feed_payload):
                    minute_snapshot = build_minute_runtime_snapshot(
                        stations=STATIONS,
                        state=state,
                        bot_state=bot_state,
                        network_health=summarize_runtime_network_health(),
                        poll_interval=POLL_INTERVAL,
                    )
                    publish_runtime_monitoring_snapshot(
                        minute_snapshot,
                        trade_feed_payload=trade_feed_payload,
                    )
        except Exception as exc:
            print(f"  [HOT MARKET FAST PASS] {exc}")
        print_console()
        memory_result = _maintain_collector_memory("station_cycle_complete")
        if memory_result.get("recycle_required"):
            save_day_state()
            log_event(
                "RuntimeMemory",
                "graceful collector recycle requested before cgroup OOM",
                detail=(
                    f"rss_after_mib={memory_result.get('rss_after_mib')} "
                    f"threshold_mib={memory_result.get('recycle_threshold_mib')}"
                ),
            )
            return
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
