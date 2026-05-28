#!/usr/bin/env python3
from __future__ import annotations

"""
Shadow-mode signal transition alerter for Polymeteo.

Reads live day_state snapshots and sends a Telegram push only when a station
transitions into ACCELERATING, or when an ACCELERATING signal is lost. The
script is intentionally isolated from polymeteo_unified.py to avoid starting a
second bot or touching live forecast logic.
"""

import argparse
import json
import math
import os
import sys
import time
import re
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_config import (  # noqa: E402
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TRADING_TELEGRAM_BOT_TOKEN,
    TRADING_TELEGRAM_CHAT_ID,
)
from project_paths import BASE_DIR, DATA_DIR, RUNTIME_DIR  # noqa: E402
from project_runtime import project_alerts_enabled, telegram_outbound_enabled  # noqa: E402
from core.time_oracle import TimeOracle  # noqa: E402


DEFAULT_ICAOS = (
    "UUWW",
    "LLBG",
    "LTFM",
    "EGLC",
    "ZSPD",
    "RJTT",
    "EDDM",
    "LFPB",
    "EPWA",
    "EHAM",
    "LEMD",
    "LTAC",
    "EFHK",
)
ICAO_CITY_NAMES_RU = {
    "EDDM": "Мюнхен",
    "EFHK": "Хельсинки",
    "LFPB": "Париж",
    "UUWW": "Москва",
    "RKSI": "Сеул",
    "RKPK": "Пусан",
    "ZGSZ": "Шэньчжэнь",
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
ACCELERATING_STATE = "ACCELERATING"
DEFAULT_INTERVAL_SEC = 15 * 60
DEFAULT_STATE_FILE = RUNTIME_DIR / "signal_alerter_state.json"
DEFAULT_DAY_STATE_FILE = DATA_DIR / "day_state.json"
DEFAULT_SIGNALS_FILE = RUNTIME_DIR / "polytrade_signals.json"
NOAA_AWC_METAR_URL = "https://aviationweather.gov/api/data/metar?ids={icao}&format=json"
NOAA_AWC_TIMEOUT_SEC = 3.0
THERMAL_BREAKOUT_VELOCITY_C_PER_HOUR = 1.5
TEMPERATURE_STEP_ALERT_C = 1.0
TELEGRAM_TEMPERATURE_STEP_ALERTS_ENABLED = False
TELEGRAM_THERMAL_BREAKOUT_ALERTS_ENABLED = False
ALERT_LEVEL_INFO = "INFO"
ALERT_LEVEL_WATCH = "WATCH"
ALERT_LEVEL_ACTIONABLE = "ACTIONABLE"
TELEGRAM_THERMAL_BREAKOUT_WATCH_ENABLED = True
THERMAL_BREAKOUT_WATCH_MIN_EDGE_PCT = 15.0
THERMAL_BREAKOUT_WATCH_COOLDOWN_MIN = 90
TEMPERATURE_STEP_SOURCE_MAX_DELTA_C = 1.0
TEMPERATURE_STEP_MIN_SOURCE_GRADE = "B"
TEMPERATURE_STEP_ONLY_UPWARD = True
TEMPERATURE_STEP_DIGEST_MIN_COUNT = 2
THERMAL_BREAKOUT_PHASES = {"morning", "midday"}
MORNING_MOMENTUM_LOSS_SUPPRESSION_PHASES = {"dawn", "morning", "morning_build", "pre_sunrise"}
COASTAL_VOLATILITY_ROSTER = ("EFHK", "EHAM", "LLBG", "RJTT", "RKPK")
FALSE_CAP_PHASES = {"morning", "midday", "afternoon"}
FALSE_CAP_CLEAR_SKY_CODES = {"CAVOK", "CLR", "SKC", "NSC", "NCD", "FEW"}
FALSE_CAP_TEMP_PLATEAU_MAX_C = 0.3
FALSE_CAP_TEMP_DIP_LIMIT_C = -1.0
FALSE_CAP_DEWPOINT_DROP_C = 1.0
FALSE_CAP_WIND_INCREASE_KT = 2.0
SOURCE_DISAGREEMENT_THRESHOLD_C = 1.5
SOURCE_QC_FALLBACK_MAX_METAR_AGE_MIN = 20.0
SOURCE_QC_FALLBACK_MAX_WU_AGE_MIN = 20.0
SOURCE_QC_FALLBACK_MAX_DELTA_C = 1.0
SOURCE_QC_FALLBACK_C_GRADE_MAX_DELTA_C = 0.3
SOURCE_QC_FALLBACK_MIN_SOURCE_GRADE = "B"
SOURCE_DISAGREEMENT_FLAG = "[⚠️ SOURCE DISAGREEMENT: WU vs METAR]"
SOURCE_WU_MISSING_FLAG = "[⚠️ SOURCE DISAGREEMENT: WU LIVE FEED MISSING]"
SOURCE_METAR_MISSING_FLAG = "[⚠️ SOURCE DISAGREEMENT: METAR LIVE FEED MISSING]"
LEGACY_TELEGRAM_SPAM_PATTERNS = (
    "Температура изменилась",
    "EDGE ALERT",
    "ТЕРМАЛЬНЫЙ ПРОБОЙ",
    "SOURCE DISAGREEMENT: WU vs METAR",
    "market edge скрыт",
)
BUY_THE_DIP_WATCH_MIN_SOURCE_DELTA_C = 1.5
BUY_THE_DIP_WATCH_MAX_STRIKE_DISTANCE_C = 2.0
BUY_THE_DIP_WATCH_PHASES = {"morning", "midday", "afternoon"}
BUY_THE_DIP_WATCH_BLOCKING_CLOUDS = {"OVC"}
BUY_THE_DIP_WATCH_BLOCKING_WEATHER = ("TS", "+RA", "SHRA", "SN", "GR", "GS")
THERMAL_WATCH_BLOCKING_CLOUDS = {"OVC"}
THERMAL_WATCH_BLOCKING_WEATHER = ("TS", "+RA", "-RA", " RA", "SHRA", "SN", "GR", "GS")
TELEGRAM_EXACT_BUCKET_WATCH_ENABLED = True
EXACT_BUCKET_WATCH_PHASES = {"morning", "midday", "afternoon"}
EXACT_BUCKET_WATCH_BLOCKING_WEATHER = ("TS", "+RA", "SHRA", "SN", "GR", "GS")
BOT_MANUAL_LOG_PATH = BASE_DIR / "logs" / "bot_manual.log"


def _log_manual_silent(message: str) -> None:
    try:
        BOT_MANUAL_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with BOT_MANUAL_LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"{_utc_now_iso()} signal_alerter {message}\n")
    except Exception:
        return


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def _load_day_state(path: Path) -> Dict[str, Any]:
    payload = _read_json(path)
    return payload if isinstance(payload, dict) else {}


def _load_signal_context(path: Path) -> Dict[str, Mapping[str, Any]]:
    payload = _read_json(path)
    if not isinstance(payload, Mapping):
        return {}
    rows = payload.get("cities")
    if not isinstance(rows, list):
        return {}
    contexts: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or row.get("station") or "").strip().upper()
        if icao:
            contexts[icao] = row
    return contexts


def _merge_station_and_signal_context(
    station_payload: Mapping[str, Any],
    signal_context: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    if not isinstance(signal_context, Mapping):
        return dict(station_payload)
    merged = dict(station_payload)
    for key in (
        "target_strike",
        "market_strike",
        "market_implied_prob",
        "bot_true_prob",
        "quant_memory_probability_pct",
        "history_matches",
        "edge_pct",
        "live_odds",
        "odds",
        "raw_tmr_odds",
        "last_signal_snapshot",
        "best_signal_snapshot",
    ):
        if key in signal_context and merged.get(key) in (None, "", {}, []):
            merged[key] = signal_context.get(key)

    if merged.get("target_strike") in (None, ""):
        contract_target = _numeric_outcome(signal_context.get("contract_label"))
        merged["target_strike"] = contract_target or signal_context.get("next_level_target_c")
    if merged.get("market_implied_prob") in (None, ""):
        merged["market_implied_prob"] = signal_context.get("market_prob")
    if merged.get("bot_true_prob") in (None, ""):
        merged["bot_true_prob"] = signal_context.get("our_prob")
    if merged.get("live_odds") in (None, {}, []):
        label = signal_context.get("contract_label")
        market_prob = signal_context.get("market_prob")
        if label not in (None, "") and market_prob not in (None, ""):
            merged["live_odds"] = {_ensure_market_label_unit(label): market_prob}
    merged["signal_context"] = dict(signal_context)
    return merged


def _load_memory(path: Path) -> Dict[str, Any]:
    payload = _read_json(path)
    if not isinstance(payload, dict):
        return {
            "updated_at": None,
            "previous_states": {},
            "last_alerts": {},
            "previous_observations": {},
            "last_breakout_alerts": {},
            "last_false_cap_alerts": {},
            "last_buy_dip_alerts": {},
            "last_thermal_watch_alerts": {},
            "last_exact_bucket_watch_alerts": {},
            "last_city_alerts": {},
            "last_alerted_temps": {},
            "last_temp_step_alerts": {},
        }
    previous_states = payload.get("previous_states")
    last_alerts = payload.get("last_alerts")
    previous_observations = payload.get("previous_observations")
    last_breakout_alerts = payload.get("last_breakout_alerts")
    last_false_cap_alerts = payload.get("last_false_cap_alerts")
    last_buy_dip_alerts = payload.get("last_buy_dip_alerts")
    last_thermal_watch_alerts = payload.get("last_thermal_watch_alerts")
    last_exact_bucket_watch_alerts = payload.get("last_exact_bucket_watch_alerts")
    last_city_alerts = payload.get("last_city_alerts")
    last_alerted_temps = payload.get("last_alerted_temps")
    last_temp_step_alerts = payload.get("last_temp_step_alerts")
    return {
        "updated_at": payload.get("updated_at"),
        "previous_states": previous_states if isinstance(previous_states, dict) else {},
        "last_alerts": last_alerts if isinstance(last_alerts, dict) else {},
        "previous_observations": previous_observations if isinstance(previous_observations, dict) else {},
        "last_breakout_alerts": last_breakout_alerts if isinstance(last_breakout_alerts, dict) else {},
        "last_false_cap_alerts": last_false_cap_alerts if isinstance(last_false_cap_alerts, dict) else {},
        "last_buy_dip_alerts": last_buy_dip_alerts if isinstance(last_buy_dip_alerts, dict) else {},
        "last_thermal_watch_alerts": last_thermal_watch_alerts if isinstance(last_thermal_watch_alerts, dict) else {},
        "last_exact_bucket_watch_alerts": (
            last_exact_bucket_watch_alerts if isinstance(last_exact_bucket_watch_alerts, dict) else {}
        ),
        "last_city_alerts": last_city_alerts if isinstance(last_city_alerts, dict) else {},
        "last_alerted_temps": last_alerted_temps if isinstance(last_alerted_temps, dict) else {},
        "last_temp_step_alerts": last_temp_step_alerts if isinstance(last_temp_step_alerts, dict) else {},
    }


def _memory_is_stale(memory: Mapping[str, Any], *, max_age_sec: int) -> bool:
    updated_at = _parse_iso_datetime(memory.get("updated_at"))
    if updated_at is None:
        return False
    age_sec = (datetime.now(timezone.utc) - updated_at).total_seconds()
    return age_sec > max_age_sec


def _state_for_station(station_payload: Mapping[str, Any]) -> str:
    day_info = station_payload.get("last_day_state_info")
    if isinstance(day_info, Mapping):
        state = str(day_info.get("state") or "").strip().upper()
        if state:
            return state
    return str(station_payload.get("temperature_phase") or "UNKNOWN").strip().upper() or "UNKNOWN"


def _day_info(station_payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = station_payload.get("last_day_state_info")
    return value if isinstance(value, Mapping) else {}


def _source_qc(station_payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = station_payload.get("last_source_qc_info")
    return value if isinstance(value, Mapping) else {}


def _noaa_temp_from_row(row: Mapping[str, Any]) -> Optional[float]:
    for key in ("temp", "tempC", "temp_c", "temperature", "temperature_c"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    return _metar_air_temp(row.get("rawOb") or row.get("raw") or row.get("metar"))


def fetch_noaa_awc_metar_temp(icao: str, *, timeout_sec: float = NOAA_AWC_TIMEOUT_SEC) -> Dict[str, Any]:
    """Fetch live official NOAA AWC METAR temperature. No API key required."""
    code = str(icao or "").strip().upper()
    if not code:
        return {"ok": False, "source": "NOAA_AWC", "error": "missing_icao", "temp_c": None}
    if timeout_sec <= 0:
        return {"ok": False, "source": "NOAA_AWC", "error": "disabled_timeout", "temp_c": None}

    url = NOAA_AWC_METAR_URL.format(icao=code)
    request = urllib.request.Request(url, headers={"User-Agent": "Polymeteo/1.0 source-sanity-gate"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_sec) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        urllib_error = f"{type(exc).__name__}: {exc}"
        try:
            completed = subprocess.run(
                ["curl", "-fsSL", "--max-time", str(max(1, int(timeout_sec))), url],
                check=False,
                capture_output=True,
                text=True,
                timeout=max(2.0, float(timeout_sec) + 1.0),
            )
            if completed.returncode == 0 and completed.stdout.strip():
                payload = json.loads(completed.stdout)
            else:
                curl_error = (completed.stderr or completed.stdout or f"curl_exit_{completed.returncode}").strip()
                _log_manual_silent(
                    f"NOAA_AWC_METAR_FETCH_FAILED icao={code} "
                    f"urllib={urllib_error[:180]} curl={curl_error[:180]}"
                )
                return {
                    "ok": False,
                    "source": "NOAA_AWC",
                    "error": f"{urllib_error[:160]} | curl: {curl_error[:120]}",
                    "temp_c": None,
                    "url": url,
                }
        except Exception as curl_exc:
            _log_manual_silent(
                f"NOAA_AWC_METAR_FETCH_FAILED icao={code} "
                f"urllib={urllib_error[:180]} curl={type(curl_exc).__name__}: {curl_exc}"
            )
            return {
                "ok": False,
                "source": "NOAA_AWC",
                "error": f"{urllib_error[:160]} | curl: {type(curl_exc).__name__}: {str(curl_exc)[:120]}",
                "temp_c": None,
                "url": url,
            }

    rows = payload if isinstance(payload, list) else [payload]
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        temp = _noaa_temp_from_row(row)
        if temp is None:
            continue
        return {
            "ok": True,
            "source": "NOAA_AWC",
            "temp_c": round(float(temp), 1),
            "raw": row.get("rawOb") or row.get("raw") or row.get("metar"),
            "obs_time": row.get("obsTime") or row.get("reportTime") or row.get("receiptTime"),
            "url": url,
        }

    _log_manual_silent(f"NOAA_AWC_METAR_TEMP_MISSING icao={code}")
    return {"ok": False, "source": "NOAA_AWC", "error": "temp_missing", "temp_c": None, "url": url}


def _fallback_metar_temp(station_payload: Mapping[str, Any]) -> Optional[float]:
    metar = station_payload.get("last_metar")
    if not isinstance(metar, Mapping):
        metar = station_payload.get("last_good_metar")
    if not isinstance(metar, Mapping):
        metar = {}
    value = _safe_float(metar.get("temp_c_precise") if metar.get("temp_c_precise") is not None else metar.get("temp_c"))
    if value is not None:
        return value
    return _metar_air_temp(
        metar.get("raw") or station_payload.get("last_good_metar_raw") or station_payload.get("last_metar_raw")
    )


def _wu_temp_candidate(station_payload: Mapping[str, Any]) -> tuple[Optional[float], str]:
    direct = _safe_float(station_payload.get("wu_temp"))
    if direct is not None:
        return round(float(direct), 1), "wu_temp"

    obs = station_payload.get("last_wu_obs")
    if isinstance(obs, Mapping):
        for path in (
            ("metric", "temp"),
            ("metric_si", "temp"),
            ("imperial", "temp"),
            ("temp_c",),
            ("temperature_c",),
            ("temp",),
        ):
            cursor: Any = obs
            for key in path:
                if not isinstance(cursor, Mapping):
                    cursor = None
                    break
                cursor = cursor.get(key)
            value = _safe_float(cursor)
            if value is not None:
                return round(float(value), 1), "last_wu_obs"

    qc = _source_qc(station_payload)
    observation_key = str(qc.get("wu_observation_key") or "").strip()
    if observation_key and "|" in observation_key:
        value = _safe_float(observation_key.rsplit("|", 1)[-1])
        if value is not None:
            return round(float(value), 1), "source_qc.wu_observation_key"

    if qc.get("wu_present") is True:
        delta = _safe_float(qc.get("wu_metar_delta"))
        metar_temp = _fallback_metar_temp(station_payload)
        if delta is not None and metar_temp is not None:
            return round(float(metar_temp) + float(delta), 1), "source_qc.wu_metar_delta"

    return None, "missing"


def _source_qc_live_fallback(station_payload: Mapping[str, Any], wu_temp: float) -> Optional[Dict[str, Any]]:
    """Return a clean METAR/WU fallback when live NOAA is temporarily unreachable."""
    qc = _source_qc(station_payload)
    if not qc:
        return None
    if qc.get("wu_present") is not True or qc.get("metar_parse_ok") is not True:
        return None

    metar_age = _safe_float(qc.get("metar_age_min"))
    wu_age = _safe_float(qc.get("wu_age_min"))
    if metar_age is None or metar_age > SOURCE_QC_FALLBACK_MAX_METAR_AGE_MIN:
        return None
    if wu_age is None or wu_age > SOURCE_QC_FALLBACK_MAX_WU_AGE_MIN:
        return None

    cached_delta = _safe_float(qc.get("wu_metar_delta"))
    metar_temp = _fallback_metar_temp(station_payload)
    if cached_delta is None or metar_temp is None:
        observation_key = str(qc.get("metar_observation_key") or "").strip()
        if observation_key and "|" in observation_key:
            metar_temp = _safe_float(observation_key.rsplit("|", 1)[-1])
        if cached_delta is None and metar_temp is not None:
            cached_delta = float(wu_temp) - float(metar_temp)

    if cached_delta is None or metar_temp is None:
        return None
    if abs(float(cached_delta)) > SOURCE_QC_FALLBACK_MAX_DELTA_C:
        return None

    grade = str(qc.get("source_quality_grade") or "").strip().upper()[:1]
    grade_rank = _source_grade_rank(grade)
    min_rank = _source_grade_rank(SOURCE_QC_FALLBACK_MIN_SOURCE_GRADE)
    c_grade_clean_enough = grade == "C" and abs(float(cached_delta)) <= SOURCE_QC_FALLBACK_C_GRADE_MAX_DELTA_C
    if grade_rank < min_rank and not c_grade_clean_enough:
        return None

    return {
        "ok": True,
        "source": "cached_source_qc",
        "temp_c": round(float(metar_temp), 1),
        "delta_c": round(abs(float(cached_delta)), 1),
        "signed_delta_c": round(float(cached_delta), 1),
        "metar_age_min": metar_age,
        "wu_age_min": wu_age,
        "source_quality_grade": grade,
        "basis": "cached_source_qc_live_fallback",
    }


def _source_disagreement_event(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    noaa_timeout_sec: float = NOAA_AWC_TIMEOUT_SEC,
) -> Optional[Dict[str, Any]]:
    """Freeze edge evaluation when WU and official NOAA METAR disagree."""
    wu_temp, wu_basis = _wu_temp_candidate(station_payload)
    if wu_temp is None:
        return {
            "delta_c": None,
            "signed_delta_c": None,
            "wu_temp_c": None,
            "metar_temp_c": None,
            "wu_basis": wu_basis,
            "basis": "wu_live_missing",
            "threshold_c": SOURCE_DISAGREEMENT_THRESHOLD_C,
            "flag": SOURCE_WU_MISSING_FLAG,
            "risk_grade": "D",
            "trade_blocked": True,
        }

    try:
        noaa = fetch_noaa_awc_metar_temp(icao, timeout_sec=noaa_timeout_sec)
    except Exception as exc:
        _log_manual_silent(
            f"NOAA_AWC_METAR_FETCH_UNHANDLED icao={str(icao or '').upper()} "
            f"error={type(exc).__name__}: {exc}"
        )
        noaa = {
            "ok": False,
            "source": "NOAA_AWC",
            "error": f"{type(exc).__name__}: {str(exc)[:220]}",
            "temp_c": None,
        }
    noaa_temp = _safe_float(noaa.get("temp_c"))
    basis = "NOAA_AWC"
    metar_temp = noaa_temp

    if metar_temp is None:
        fallback = _source_qc_live_fallback(station_payload, wu_temp)
        if fallback:
            return None
        return {
            "delta_c": None,
            "signed_delta_c": None,
            "wu_temp_c": round(float(wu_temp), 1),
            "metar_temp_c": None,
            "wu_basis": wu_basis,
            "basis": "noaa_metar_missing",
            "noaa": noaa,
            "threshold_c": SOURCE_DISAGREEMENT_THRESHOLD_C,
            "flag": SOURCE_METAR_MISSING_FLAG,
            "risk_grade": "D",
            "trade_blocked": True,
        }

    delta = wu_temp - metar_temp
    abs_delta = abs(float(delta))
    if abs_delta < SOURCE_DISAGREEMENT_THRESHOLD_C:
        return None
    return {
        "delta_c": round(abs_delta, 1),
        "signed_delta_c": round(float(delta), 1),
        "wu_temp_c": round(float(wu_temp), 1),
        "metar_temp_c": round(float(metar_temp), 1),
        "wu_basis": wu_basis,
        "basis": basis,
        "noaa": noaa,
        "threshold_c": SOURCE_DISAGREEMENT_THRESHOLD_C,
        "flag": SOURCE_DISAGREEMENT_FLAG,
        "risk_grade": "D",
        "trade_blocked": True,
    }


def _cached_source_disagreement_event(station_payload: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Compatibility wrapper for callers that only have persisted source QC."""
    qc = _source_qc(station_payload)
    delta = _safe_float(qc.get("wu_metar_delta"))
    if delta is None:
        wu_temp = _safe_float(station_payload.get("wu_temp"))
        metar_temp = _fallback_metar_temp(station_payload)
        if wu_temp is not None and metar_temp is not None:
            delta = wu_temp - metar_temp
    if delta is None:
        return None
    abs_delta = abs(float(delta))
    if abs_delta < SOURCE_DISAGREEMENT_THRESHOLD_C:
        return None
    return {
        "delta_c": round(abs_delta, 1),
        "signed_delta_c": round(float(delta), 1),
        "threshold_c": SOURCE_DISAGREEMENT_THRESHOLD_C,
        "flag": SOURCE_DISAGREEMENT_FLAG,
        "basis": "cached_source_qc_fallback",
        "risk_grade": "D",
        "trade_blocked": True,
    }


def _expected_peak(station_payload: Mapping[str, Any]) -> Optional[float]:
    day_info = _day_info(station_payload)
    day_max = _safe_float(station_payload.get("day_max"))
    remaining_gain = _safe_float(day_info.get("remaining_gain"))
    if day_max is not None and remaining_gain is not None:
        return day_max + remaining_gain

    for key in ("forecast_max", "predicted_max", "consensus_max", "model_consensus_max"):
        value = _safe_float(station_payload.get(key))
        if value is not None:
            return value
    return None


def _remaining_gain(station_payload: Mapping[str, Any]) -> Optional[float]:
    return _safe_float(_day_info(station_payload).get("remaining_gain"))


def _numeric_outcome(value: Any) -> Optional[float]:
    match = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
    if not match:
        return None
    return _safe_float(match.group(0))


def _ensure_market_label_unit(label: Any) -> str:
    text = str(label or "").strip()
    if not text:
        return "—"
    if "°C" in text or "°F" in text:
        return text
    if re.search(r"(?i)(^|[^A-ZА-Я])\d+(?:\.\d+)?\s*[CF](?:\b|$)", text):
        return text
    return f"{text}°C"


def _market_target(station_payload: Mapping[str, Any]) -> tuple[Optional[float], str]:
    """Pick the highest-probability numeric market bucket from persisted odds."""
    candidates = []
    for source_key in ("live_odds", "odds", "raw_tmr_odds"):
        odds = station_payload.get(source_key)
        if not isinstance(odds, Mapping):
            continue
        for outcome, price in odds.items():
            target = _numeric_outcome(outcome)
            price_value = _safe_float(price)
            if target is None or price_value is None:
                continue
            candidates.append((price_value, target, str(outcome)))

    if not candidates:
        return None, "—"

    _price, target, label = max(candidates, key=lambda row: row[0])
    return target, _ensure_market_label_unit(label)


def _market_target_with_price(station_payload: Mapping[str, Any]) -> tuple[Optional[float], str, Optional[float]]:
    """Pick the highest-probability numeric market bucket and preserve its price."""
    candidates = []
    for source_key in ("live_odds", "odds", "raw_tmr_odds"):
        odds = station_payload.get(source_key)
        if not isinstance(odds, Mapping):
            continue
        for outcome, price in odds.items():
            target = _numeric_outcome(outcome)
            price_value = _safe_float(price)
            if target is None or price_value is None:
                continue
            candidates.append((price_value, target, str(outcome)))

    if not candidates:
        return None, "—", None

    price, target, label = max(candidates, key=lambda row: row[0])
    return target, _ensure_market_label_unit(label), price


def _percent_value(value: Any) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    if abs(number) <= 1.0:
        return number * 100.0
    return number


def _nested_values(station_payload: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    yield station_payload
    for key in (
        "last_signal_snapshot",
        "best_signal_snapshot",
        "last_edge_info",
        "live_snapshot",
        "last_card_snapshot",
        "last_quant_context",
        "quant_memory_info",
        "market_context",
        "signal_context",
    ):
        value = station_payload.get(key)
        if isinstance(value, Mapping):
            yield value


def _first_percent(station_payload: Mapping[str, Any], keys: Iterable[str]) -> Optional[float]:
    for source in _nested_values(station_payload):
        for key in keys:
            value = _percent_value(source.get(key))
            if value is not None:
                return value
    return None


def _first_float_from_payload(station_payload: Mapping[str, Any], keys: Iterable[str]) -> Optional[float]:
    for source in _nested_values(station_payload):
        for key in keys:
            value = _safe_float(source.get(key))
            if value is not None:
                return value
    return None


def _market_price_for_target(station_payload: Mapping[str, Any], target: Optional[float]) -> tuple[Optional[float], str]:
    if target is None:
        return None, "—"
    for source_key in ("live_odds", "odds", "raw_tmr_odds"):
        odds = station_payload.get(source_key)
        if not isinstance(odds, Mapping):
            continue
        for outcome, price in odds.items():
            outcome_target = _numeric_outcome(outcome)
            price_value = _safe_float(price)
            if outcome_target is None or price_value is None:
                continue
            if abs(float(outcome_target) - float(target)) <= 0.05:
                return price_value, _ensure_market_label_unit(outcome)
    return None, "—"


def _expected_peak_ceiling(station_payload: Mapping[str, Any]) -> Optional[float]:
    candidates = []
    day_info = _day_info(station_payload)
    day_max = _safe_float(station_payload.get("day_max"))
    remaining_gain = _safe_float(day_info.get("remaining_gain"))
    if day_max is not None and remaining_gain is not None:
        candidates.append(day_max + remaining_gain)

    for source in _nested_values(station_payload):
        for key in (
            "forecast_max",
            "predicted_max",
            "consensus_max",
            "model_consensus_max",
            "model_max_avg",
            "parallel_consensus_max_c",
            "range_ceiling_c",
            "model_range_high_c",
        ):
            value = _safe_float(source.get(key))
            if value is not None:
                candidates.append(value)
        consensus_summary = source.get("consensus_summary")
        if isinstance(consensus_summary, Mapping):
            value = _safe_float(consensus_summary.get("consensus_max"))
            if value is not None:
                candidates.append(value)

    return max(candidates) if candidates else None


def _round_half_up_bucket(value: Any) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    if number >= 0:
        return float(math.floor(number + 0.5))
    return float(math.ceil(number - 0.5))


def _is_exact_bucket_label(label: Any) -> bool:
    text = str(label or "").strip().lower()
    if not text or text == "—":
        return False
    tail_markers = (">", "<", "≥", "≤", "above", "below", "higher", "lower", "or more", "or less", "+")
    return not any(marker in text for marker in tail_markers)


def _thermal_watch_market_context(station_payload: Mapping[str, Any]) -> Dict[str, Any]:
    target = _first_float_from_payload(
        station_payload,
        ("target_strike", "market_strike", "target_strike_c", "market_target_c"),
    )
    target_label = "—"
    market_price = None
    if target is not None:
        market_price, target_label = _market_price_for_target(station_payload, target)
    if target is None or market_price is None:
        fallback_target, fallback_label, fallback_price = _market_target_with_price(station_payload)
        if target is None:
            target = fallback_target
            target_label = fallback_label
        if market_price is None:
            market_price = fallback_price
            if target_label == "—":
                target_label = fallback_label

    market_implied = _first_percent(
        station_payload,
        ("market_implied_prob", "implied_prob", "polymarket_implied_prob", "market_prob"),
    )
    if market_implied is None and market_price is not None:
        market_implied = _percent_value(market_price)

    bot_true_prob = _first_percent(
        station_payload,
        (
            "bot_true_prob",
            "true_prob",
            "quant_memory_probability_pct",
            "quant_prob",
            "probability_pct",
        ),
    )
    edge_pct = _first_percent(station_payload, ("edge_pct", "quant_market_edge_pct", "edge"))
    if edge_pct is None and bot_true_prob is not None and market_implied is not None:
        edge_pct = bot_true_prob - market_implied

    return {
        "target_strike": target,
        "target_label": target_label,
        "market_price": market_price,
        "market_implied_prob": market_implied,
        "bot_true_prob": bot_true_prob,
        "edge_pct": edge_pct,
        "active_market": market_price is not None or market_implied is not None,
    }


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


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _metar_observation_time(raw_metar: Any, reference_time: Optional[datetime]) -> Optional[datetime]:
    match = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", str(raw_metar or ""))
    if not match:
        return None
    reference = reference_time or datetime.now(timezone.utc)
    day = int(match.group(1))
    hour = int(match.group(2))
    minute = int(match.group(3))
    try:
        observed = reference.replace(day=day, hour=hour, minute=minute, second=0, microsecond=0)
    except ValueError:
        return None

    # METAR day stamps can cross month boundaries around UTC midnight.
    if observed - reference > timedelta(days=15):
        observed = observed - timedelta(days=31)
    elif reference - observed > timedelta(days=15):
        observed = observed + timedelta(days=31)
    return observed.astimezone(timezone.utc)


def _parse_metar_temp_token(value: str) -> Optional[float]:
    value = str(value or "").strip().upper()
    if not value:
        return None
    sign = -1.0 if value.startswith("M") else 1.0
    digits = value[1:] if value.startswith("M") else value
    if not digits.isdigit():
        return None
    return sign * float(int(digits))


def _metar_air_temp(raw_metar: Any) -> Optional[float]:
    match = re.search(r"\b(M?\d{2})/(M?\d{2})\b", str(raw_metar or "").upper())
    if not match:
        return None
    return _parse_metar_temp_token(match.group(1))


def _metar_dew_point(raw_metar: Any) -> Optional[float]:
    match = re.search(r"\b(M?\d{2})/(M?\d{2})\b", str(raw_metar or "").upper())
    if not match:
        return None
    return _parse_metar_temp_token(match.group(2))


def _metar_wind_kt(raw_metar: Any) -> Optional[float]:
    match = re.search(r"\b(?:\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?KT\b", str(raw_metar or "").upper())
    if not match:
        return None
    return _safe_float(match.group(1))


def _metar_cloud_category(raw_metar: Any) -> str:
    raw = str(raw_metar or "").upper()
    if "CAVOK" in raw:
        return "CAVOK"
    for code in ("CLR", "SKC", "NSC", "NCD", "FEW", "SCT", "BKN", "OVC"):
        if re.search(rf"\b{code}\d{{0,3}}\b", raw):
            return code
    return ""


def _metar_value(metar: Mapping[str, Any], keys: Iterable[str]) -> Optional[float]:
    for key in keys:
        value = _safe_float(metar.get(key))
        if value is not None:
            return value
    return None


def _metar_cloud_value(metar: Mapping[str, Any], raw_metar: Any) -> str:
    value = str(metar.get("cloud_cover_category") or "").strip().upper()
    if not value and metar.get("cavok"):
        value = "CAVOK"
    if not value:
        sky = metar.get("sky")
        if isinstance(sky, list) and sky:
            value = str(sky[0] or "").strip().upper()[:3]
    return value or _metar_cloud_category(raw_metar)


def _first_non_null(*values: Optional[float]) -> Optional[float]:
    for value in values:
        if value is not None:
            return value
    return None


def _is_clear_sky_category(value: Any) -> bool:
    return str(value or "").strip().upper() in FALSE_CAP_CLEAR_SKY_CODES


def _observation_sample(station_payload: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    metar = station_payload.get("last_good_metar")
    if not isinstance(metar, Mapping):
        metar = station_payload.get("last_metar")
    if not isinstance(metar, Mapping):
        metar = {}

    temp = None
    for candidate in (
        metar.get("temp_c_precise"),
        metar.get("temp_c"),
        station_payload.get("current_temp"),
        station_payload.get("temperature_c"),
        station_payload.get("temp_c"),
    ):
        temp = _safe_float(candidate)
        if temp is not None:
            break
    if temp is None:
        return None

    fetched_at = _parse_iso_datetime(station_payload.get("last_good_metar_at"))
    raw_metar = metar.get("raw") or station_payload.get("last_good_metar_raw") or station_payload.get("last_metar_raw")
    observed_at = _metar_observation_time(raw_metar, fetched_at) or fetched_at
    if observed_at is None:
        return None

    raw_key = str(raw_metar or "").strip()
    key = raw_key or f"{observed_at.isoformat(timespec='minutes')}|{temp:.1f}"
    return {
        "temp": temp,
        "dew_point": _first_non_null(
            _metar_value(metar, ("dew_point_c", "dewpoint_c", "dew_point")),
            _metar_dew_point(raw_metar),
        ),
        "wind_kt": _first_non_null(
            _metar_value(metar, ("wind_speed_knots", "wind_kt")),
            _metar_wind_kt(raw_metar),
        ),
        "cloud_category": _metar_cloud_value(metar, raw_metar),
        "timestamp": observed_at.isoformat(timespec="seconds"),
        "key": key,
    }


def compute_temperature_velocity(
    previous: Optional[Mapping[str, Any]],
    current: Optional[Mapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Return temperature momentum metrics, or None when samples are not comparable."""
    if not isinstance(previous, Mapping) or not isinstance(current, Mapping):
        return None

    current_time = _parse_iso_datetime(current.get("timestamp"))
    previous_time = _parse_iso_datetime(previous.get("timestamp"))
    current_temp = _safe_float(current.get("temp"))
    previous_temp = _safe_float(previous.get("temp"))
    if current_time is None or previous_time is None or current_temp is None or previous_temp is None:
        return None

    minutes = (current_time - previous_time).total_seconds() / 60.0
    if minutes <= 0:
        return None

    delta_t = current_temp - previous_temp
    return {
        "delta_t": delta_t,
        "minutes": minutes,
        "temp_velocity": delta_t / (minutes / 60.0),
    }


def _time_of_day_phase(station_payload: Mapping[str, Any]) -> str:
    day_info = _day_info(station_payload)
    time_info = station_payload.get("last_time_of_day_info")
    if not isinstance(time_info, Mapping):
        time_info = {}
    phase = (
        day_info.get("time_of_day_phase")
        or station_payload.get("time_of_day_phase")
        or time_info.get("phase")
    )
    return str(phase or "").strip().lower()


def _suppress_morning_momentum_loss(station_payload: Mapping[str, Any]) -> bool:
    """Avoid false 'signal lost' pages while the day is still warming up."""
    return _time_of_day_phase(station_payload) in MORNING_MOMENTUM_LOSS_SUPPRESSION_PHASES


def _thermal_breakout(
    icao: str,
    station_payload: Mapping[str, Any],
    previous_observations: Mapping[str, Any],
    *,
    threshold: float = THERMAL_BREAKOUT_VELOCITY_C_PER_HOUR,
) -> Optional[Dict[str, Any]]:
    phase = _time_of_day_phase(station_payload)
    if phase not in THERMAL_BREAKOUT_PHASES:
        return None

    current = _observation_sample(station_payload)
    previous = previous_observations.get(icao)
    if not current or not isinstance(previous, Mapping):
        return None
    if previous.get("key") == current.get("key"):
        return None

    velocity_metrics = compute_temperature_velocity(previous, current)
    if not velocity_metrics:
        return None
    delta_t = velocity_metrics["delta_t"]
    minutes = velocity_metrics["minutes"]
    velocity = velocity_metrics["temp_velocity"]
    if delta_t <= 0 or velocity < threshold:
        return None

    return {
        "icao": icao,
        "phase": phase,
        "delta_t": delta_t,
        "minutes": minutes,
        "temp_velocity": velocity,
        "current_observation": current,
        "previous_observation": dict(previous),
    }


def _local_day_key(icao: str) -> str:
    try:
        return TimeOracle.get_local_time(icao).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def _city_alert_cooldown_open(
    icao: str,
    last_city_alerts: Mapping[str, Any],
    *,
    now: Optional[datetime] = None,
    cooldown_min: int = THERMAL_BREAKOUT_WATCH_COOLDOWN_MIN,
) -> bool:
    timestamp = _parse_iso_datetime(last_city_alerts.get(str(icao or "").strip().upper()))
    if timestamp is None:
        return True
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return (now_utc - timestamp).total_seconds() >= float(cooldown_min) * 60.0


def _thermal_breakout_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    breakout: Mapping[str, Any],
    *,
    temporal_gate: Mapping[str, Any],
    last_thermal_watch_alerts: Mapping[str, Any],
    last_city_alerts: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    """Upgrade a raw heat jump to a rare market watch only when all gates align."""
    code = str(icao or "").strip().upper()
    if not TELEGRAM_THERMAL_BREAKOUT_WATCH_ENABLED:
        return None
    if not bool(temporal_gate.get("passed")) or str(temporal_gate.get("phase") or "") != "SNIPER_WINDOW":
        return None
    if not _city_alert_cooldown_open(code, last_city_alerts):
        return None

    current = breakout.get("current_observation")
    if not isinstance(current, Mapping):
        return None
    if _has_thermal_watch_blocking_weather(station_payload, current):
        return None
    current_temp = _safe_float(current.get("temp"))
    day_max = _first_float_from_payload(station_payload, ("day_max", "wu_daily_max", "daily_max_c"))
    context = _thermal_watch_market_context(station_payload)
    target = _safe_float(context.get("target_strike"))
    market_implied = _safe_float(context.get("market_implied_prob"))
    bot_true_prob = _safe_float(context.get("bot_true_prob"))
    edge_pct = _safe_float(context.get("edge_pct"))

    if not bool(context.get("active_market")):
        return None
    if current_temp is None or day_max is None or target is None:
        return None
    if current_temp >= target or day_max >= target:
        return None
    if market_implied is None or bot_true_prob is None or edge_pct is None:
        return None
    if edge_pct < THERMAL_BREAKOUT_WATCH_MIN_EDGE_PCT:
        return None

    day_key = _local_day_key(code)
    strike_key = f"{code}:{day_key}:{target:.1f}:thermal_watch"
    if last_thermal_watch_alerts.get(strike_key):
        return None

    return {
        **dict(breakout),
        "alert_level": ALERT_LEVEL_WATCH,
        "watch_type": "THERMAL_BREAKOUT_WATCH",
        "target_strike": round(float(target), 1),
        "target_label": context.get("target_label") or f"≥{float(target):.1f}°C",
        "market_implied_prob": round(float(market_implied), 1),
        "bot_true_prob": round(float(bot_true_prob), 1),
        "edge_pct": round(float(edge_pct), 1),
        "day_max": round(float(day_max), 1),
        "current_temp": round(float(current_temp), 1),
        "dedupe_key": strike_key,
        "cooldown_min": THERMAL_BREAKOUT_WATCH_COOLDOWN_MIN,
    }


def _false_cap_dry_mixing(
    icao: str,
    station_payload: Mapping[str, Any],
    previous_observations: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    code = str(icao or "").strip().upper()
    if code not in COASTAL_VOLATILITY_ROSTER:
        return None

    phase = _time_of_day_phase(station_payload)
    if phase not in FALSE_CAP_PHASES:
        return None

    current = _observation_sample(station_payload)
    previous = previous_observations.get(code)
    if not current or not isinstance(previous, Mapping):
        return None
    if previous.get("key") == current.get("key"):
        return None

    current_temp = _safe_float(current.get("temp"))
    previous_temp = _safe_float(previous.get("temp"))
    current_dew = _safe_float(current.get("dew_point"))
    previous_dew = _safe_float(previous.get("dew_point"))
    current_wind = _safe_float(current.get("wind_kt"))
    previous_wind = _safe_float(previous.get("wind_kt"))
    if None in (current_temp, previous_temp, current_dew, previous_dew, current_wind, previous_wind):
        return None

    temp_delta = current_temp - previous_temp
    dew_delta = current_dew - previous_dew
    wind_delta = current_wind - previous_wind
    temp_plateau = FALSE_CAP_TEMP_DIP_LIMIT_C <= temp_delta <= FALSE_CAP_TEMP_PLATEAU_MAX_C
    dew_drop = dew_delta <= -FALSE_CAP_DEWPOINT_DROP_C
    wind_increase = wind_delta >= FALSE_CAP_WIND_INCREASE_KT
    clear_sky = _is_clear_sky_category(current.get("cloud_category"))
    if not (temp_plateau and dew_drop and wind_increase and clear_sky):
        return None

    return {
        "icao": code,
        "phase": phase,
        "temp_delta": temp_delta,
        "dew_delta": dew_delta,
        "wind_delta": wind_delta,
        "cloud_category": current.get("cloud_category"),
        "current_observation": current,
        "previous_observation": dict(previous),
    }


def _has_blocking_weather(station_payload: Mapping[str, Any], observation: Mapping[str, Any]) -> bool:
    metar = station_payload.get("last_good_metar")
    if not isinstance(metar, Mapping):
        metar = station_payload.get("last_metar")
    raw = str((metar or {}).get("raw") or station_payload.get("last_good_metar_raw") or "").upper()
    phenomena = " ".join(str(item).upper() for item in (station_payload.get("phenomena") or []))
    cloud_category = str(observation.get("cloud_category") or "").strip().upper()
    if cloud_category in BUY_THE_DIP_WATCH_BLOCKING_CLOUDS:
        return True
    return any(token in raw or token in phenomena for token in BUY_THE_DIP_WATCH_BLOCKING_WEATHER)


def _has_thermal_watch_blocking_weather(station_payload: Mapping[str, Any], observation: Mapping[str, Any]) -> bool:
    metar = station_payload.get("last_good_metar")
    if not isinstance(metar, Mapping):
        metar = station_payload.get("last_metar")
    raw = f" {str((metar or {}).get('raw') or station_payload.get('last_good_metar_raw') or '').upper()} "
    phenomena = f" {' '.join(str(item).upper() for item in (station_payload.get('phenomena') or []))} "
    cloud_category = str(observation.get("cloud_category") or "").strip().upper()
    if cloud_category in THERMAL_WATCH_BLOCKING_CLOUDS:
        return True
    return any(token in raw or token in phenomena for token in THERMAL_WATCH_BLOCKING_WEATHER)


def _has_exact_bucket_blocking_weather(station_payload: Mapping[str, Any]) -> bool:
    metar = station_payload.get("last_good_metar")
    if not isinstance(metar, Mapping):
        metar = station_payload.get("last_metar")
    raw = f" {str((metar or {}).get('raw') or station_payload.get('last_good_metar_raw') or '').upper()} "
    phenomena = f" {' '.join(str(item).upper() for item in (station_payload.get('phenomena') or []))} "
    return any(token in raw or token in phenomena for token in EXACT_BUCKET_WATCH_BLOCKING_WEATHER)


def _exact_bucket_opportunity_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    temporal_gate: Mapping[str, Any],
    last_exact_bucket_watch_alerts: Mapping[str, Any],
    last_city_alerts: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    """Surface exact bucket holds when the next degree is not model-supported."""
    code = str(icao or "").strip().upper()
    if not TELEGRAM_EXACT_BUCKET_WATCH_ENABLED:
        return None
    if not bool(temporal_gate.get("passed")) or str(temporal_gate.get("phase") or "") != "SNIPER_WINDOW":
        return None
    if not _city_alert_cooldown_open(code, last_city_alerts):
        return None

    phase = _time_of_day_phase(station_payload)
    if phase and phase not in EXACT_BUCKET_WATCH_PHASES:
        return None
    if _has_exact_bucket_blocking_weather(station_payload):
        return None

    observation = _observation_sample(station_payload)
    current_temp = _safe_float((observation or {}).get("temp"))
    day_max = _first_float_from_payload(station_payload, ("day_max", "wu_daily_max", "daily_max_c"))
    if current_temp is None or day_max is None:
        return None

    context = _thermal_watch_market_context(station_payload)
    target = _safe_float(context.get("target_strike"))
    target_label = str(context.get("target_label") or "").strip()
    if not bool(context.get("active_market")) or target is None or not _is_exact_bucket_label(target_label):
        return None

    observed_peak = max(float(current_temp), float(day_max))
    observed_bucket = _round_half_up_bucket(observed_peak)
    target_bucket = _round_half_up_bucket(target)
    if observed_bucket is None or target_bucket is None or abs(observed_bucket - target_bucket) > 0.05:
        return None

    expected_peak = _expected_peak_ceiling(station_payload)
    expected_bucket = _round_half_up_bucket(expected_peak)
    if expected_peak is None or expected_bucket is None or expected_bucket > target_bucket:
        return None

    upper_bucket_threshold = target_bucket + 0.5
    upper_risk_margin_c = float(expected_peak) - float(upper_bucket_threshold)
    if upper_risk_margin_c >= 0:
        return None

    market_price = _safe_float(context.get("market_price"))
    market_implied = _safe_float(context.get("market_implied_prob"))
    bot_true_prob = _safe_float(context.get("bot_true_prob"))
    edge_pct = _safe_float(context.get("edge_pct"))
    next_bucket = target_bucket + 1.0
    next_bucket_price, next_bucket_label = _market_price_for_target(station_payload, next_bucket)

    day_key = _local_day_key(code)
    strike_key = f"{code}:{day_key}:{target_bucket:.1f}:exact_bucket"
    if last_exact_bucket_watch_alerts.get(strike_key):
        return None

    return {
        "icao": code,
        "alert_level": ALERT_LEVEL_WATCH,
        "watch_type": "EXACT_BUCKET_WATCH",
        "phase": phase,
        "target_strike": round(float(target_bucket), 1),
        "target_label": target_label or f"{target_bucket:.1f}°C",
        "market_price": market_price,
        "market_implied_prob": None if market_implied is None else round(float(market_implied), 1),
        "bot_true_prob": None if bot_true_prob is None else round(float(bot_true_prob), 1),
        "edge_pct": None if edge_pct is None else round(float(edge_pct), 1),
        "next_bucket_c": round(float(next_bucket), 1),
        "next_bucket_label": next_bucket_label,
        "next_bucket_price": next_bucket_price,
        "current_temp": round(float(current_temp), 1),
        "day_max": round(float(day_max), 1),
        "observed_bucket": round(float(observed_bucket), 1),
        "expected_peak_c": round(float(expected_peak), 1),
        "expected_bucket": round(float(expected_bucket), 1),
        "upper_risk_margin_c": round(float(upper_risk_margin_c), 1),
        "dedupe_key": strike_key,
        "cooldown_min": THERMAL_BREAKOUT_WATCH_COOLDOWN_MIN,
        "current_observation": observation,
    }


def _buy_the_dip_watch(
    icao: str,
    station_payload: Mapping[str, Any],
    source_disagreement: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    """Surface source disagreement as a manual buy-the-dip watch, never as auto-trade."""
    if source_disagreement.get("flag") != SOURCE_DISAGREEMENT_FLAG:
        return None
    signed_delta = _safe_float(source_disagreement.get("signed_delta_c"))
    if signed_delta is None or signed_delta > -BUY_THE_DIP_WATCH_MIN_SOURCE_DELTA_C:
        return None

    phase = _time_of_day_phase(station_payload)
    if phase and phase not in BUY_THE_DIP_WATCH_PHASES:
        return None

    observation = _observation_sample(station_payload)
    if not observation or _has_blocking_weather(station_payload, observation):
        return None

    metar_temp = _safe_float(source_disagreement.get("metar_temp_c"))
    wu_temp = _safe_float(source_disagreement.get("wu_temp_c"))
    if metar_temp is None or wu_temp is None or metar_temp <= wu_temp:
        return None

    market_target, market_label, market_price = _market_target_with_price(station_payload)
    if market_target is None:
        return None
    strike_distance = market_target - metar_temp
    if strike_distance < -0.2 or strike_distance > BUY_THE_DIP_WATCH_MAX_STRIKE_DISTANCE_C:
        return None

    expected_peak = _expected_peak(station_payload)
    if expected_peak is not None and expected_peak < market_target - 0.2:
        return None

    return {
        "icao": str(icao or "").strip().upper(),
        "phase": phase,
        "watch_type": "BUY_THE_DIP_WATCH",
        "wu_temp_c": round(float(wu_temp), 1),
        "metar_temp_c": round(float(metar_temp), 1),
        "source_delta_c": round(abs(float(signed_delta)), 1),
        "signed_delta_c": round(float(signed_delta), 1),
        "market_target_c": round(float(market_target), 1),
        "market_label": market_label,
        "market_price": market_price,
        "strike_distance_c": round(float(strike_distance), 1),
        "expected_peak_c": None if expected_peak is None else round(float(expected_peak), 1),
        "cloud_category": observation.get("cloud_category"),
        "wind_kt": observation.get("wind_kt"),
        "current_observation": observation,
        "source_disagreement": dict(source_disagreement),
    }


def _temperature_step_event(
    icao: str,
    station_payload: Mapping[str, Any],
    last_alerted_temps: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    """Detect full-degree temperature steps independently of market availability."""
    current = _observation_sample(station_payload)
    if not current:
        return None

    current_temp = _safe_float(current.get("temp"))
    previous_temp = _safe_float(last_alerted_temps.get(icao))
    if current_temp is None or previous_temp is None:
        return None

    delta_t = current_temp - previous_temp
    if abs(delta_t) < TEMPERATURE_STEP_ALERT_C:
        return None

    return {
        "icao": icao,
        "delta_t": delta_t,
        "current_temp": current_temp,
        "previous_alerted_temp": previous_temp,
        "current_observation": current,
    }


def _source_grade_rank(value: Any) -> int:
    grade = str(value or "").strip().upper()[:1]
    return {"A": 4, "B": 3, "C": 2, "D": 1}.get(grade, 0)


def _temperature_step_suppression_reason(
    event: Mapping[str, Any],
    station_payload: Mapping[str, Any],
    source_disagreement: Optional[Mapping[str, Any]],
) -> Optional[str]:
    """Return a reason when a degree-step alert is too noisy to notify."""
    delta_t = _safe_float(event.get("delta_t"))
    if TEMPERATURE_STEP_ONLY_UPWARD and delta_t is not None and delta_t < 0:
        return "downward_step_suppressed"
    if source_disagreement:
        return str(source_disagreement.get("basis") or source_disagreement.get("flag") or "source_disagreement")

    qc = station_payload.get("last_source_qc_info")
    qc = qc if isinstance(qc, Mapping) else {}
    wu_present = qc.get("wu_present")
    metar_ok = qc.get("metar_parse_ok")
    if wu_present is False:
        return "wu_missing"
    if metar_ok is False:
        return "metar_parse_failed"

    source_delta = _safe_float(qc.get("wu_metar_delta"))
    if source_delta is not None and source_delta >= TEMPERATURE_STEP_SOURCE_MAX_DELTA_C:
        return f"wu_metar_delta_{source_delta:.1f}"

    grade = qc.get("source_quality_grade")
    if grade is not None and _source_grade_rank(grade) < _source_grade_rank(TEMPERATURE_STEP_MIN_SOURCE_GRADE):
        return f"source_grade_{str(grade).upper()[:1]}"
    return None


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


def _alert_message(icao: str, station_payload: Mapping[str, Any], *, lost_from: Optional[str] = None) -> str:
    city_label = city_label_for_icao(icao)
    current_state = _state_for_station(station_payload)
    peak = _expected_peak(station_payload)
    gain = _remaining_gain(station_payload)
    market_target, market_label = _market_target(station_payload)
    edge = None if peak is None or market_target is None else peak - market_target

    if lost_from:
        return f"⚠️ [{city_label}] Темп роста ослаб: {_state_label(lost_from)} → {_state_label(current_state)}"

    lines = [
        f"🚀 [{city_label}] Сигнал усилился: {_state_label(current_state)}",
        f"🧠 Наш расчетный пик: {_format_c(peak)}",
        f"⏱ Ход до пика: {_format_plain_c(gain)}",
    ]
    if market_target is not None:
        lines.append(f"🎯 Цель рынка: {market_label}")
        lines.append(f"💰 EDGE: {_format_plain_c(edge, signed=True)}")
    return "\n".join(lines)


def _temperature_step_message(
    event: Mapping[str, Any],
    station_payload: Mapping[str, Any],
    source_disagreement: Optional[Mapping[str, Any]] = None,
) -> str:
    city_label = city_label_for_icao(event.get("icao"))
    current_temp = _safe_float(event.get("current_temp"))
    delta_t = _safe_float(event.get("delta_t"))
    peak = _expected_peak(station_payload)
    market_target, market_label = _market_target(station_payload)
    edge = None if peak is None or market_target is None else peak - market_target

    arrow = "📈" if (delta_t or 0.0) > 0 else "📉"
    lines = [
        f"🌡 [{city_label}] Температура изменилась!",
        f"{arrow} Текущая: {_format_plain_c(current_temp)} ({_format_step(delta_t)})",
        f"🧠 Наш расчетный пик: {_format_c(peak)}",
    ]
    if source_disagreement:
        lines.append(
            f"{SOURCE_DISAGREEMENT_FLAG} Δ {source_disagreement.get('delta_c')}°C — market edge скрыт, только наблюдение."
        )
    elif market_target is not None:
        lines.append(f"🎯 Цель рынка: {market_label}")
        lines.append(f"💰 EDGE: {_format_plain_c(edge, signed=True)}")
    return "\n".join(lines)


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


def _telegram_credentials(args: argparse.Namespace) -> tuple[str, str]:
    token = (
        args.token
        or os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        or os.getenv("TELEGRAM_ADMIN_BOT_TOKEN", "").strip()
        or os.getenv("ADMIN_TELEGRAM_BOT_TOKEN", "").strip()
        or TRADING_TELEGRAM_BOT_TOKEN
        or TELEGRAM_BOT_TOKEN
    )
    chat_id = (
        args.chat_id
        or os.getenv("ADMIN_CHAT_ID", "").strip()
        or os.getenv("TELEGRAM_ADMIN_ID", "").strip()
        or os.getenv("ADMIN_TELEGRAM_CHAT_ID", "").strip()
        or TRADING_TELEGRAM_CHAT_ID
        or TELEGRAM_CHAT_ID
    )
    return str(token or ""), str(chat_id or "")


def _send_telegram(message: str, *, token: str, chat_id: str, dry_run: bool) -> bool:
    if dry_run:
        print("[DRY-RUN] Telegram alert:")
        print(message)
        return True
    if not telegram_outbound_enabled():
        _log_manual_silent("telegram_suppressed outbound_disabled")
        return False
    if not project_alerts_enabled():
        _log_manual_silent("telegram_suppressed alerts_disabled")
        return False
    if any(pattern in str(message or "") for pattern in LEGACY_TELEGRAM_SPAM_PATTERNS):
        _log_manual_silent("telegram_suppressed legacy_alert_spam")
        return False
    if not token or not chat_id:
        print("[ERROR] Telegram credentials missing: set TELEGRAM_BOT_TOKEN and ADMIN_CHAT_ID, or pass --token/--chat-id.")
        return False

    payload = json.dumps({"chat_id": chat_id, "text": message}).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        response = json.loads(urllib.request.urlopen(request, timeout=12).read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"[ERROR] Telegram HTTP {exc.code}: {body[:200]}")
        return False
    except Exception as exc:
        print(f"[ERROR] Telegram send failed: {exc}")
        return False
    ok = bool(response.get("ok"))
    if not ok:
        print(f"[ERROR] Telegram response not ok: {response}")
    return ok


def check_once(args: argparse.Namespace) -> Dict[str, Any]:
    day_state = _load_day_state(args.day_state)
    signal_contexts = _load_signal_context(getattr(args, "signals_file", DEFAULT_SIGNALS_FILE))
    memory = _load_memory(args.state_file)
    previous_states = dict(memory["previous_states"])
    last_alerts = dict(memory["last_alerts"])
    previous_observations = dict(memory["previous_observations"])
    last_breakout_alerts = dict(memory["last_breakout_alerts"])
    last_false_cap_alerts = dict(memory["last_false_cap_alerts"])
    last_buy_dip_alerts = dict(memory["last_buy_dip_alerts"])
    last_thermal_watch_alerts = dict(memory["last_thermal_watch_alerts"])
    last_exact_bucket_watch_alerts = dict(memory["last_exact_bucket_watch_alerts"])
    last_city_alerts = dict(memory["last_city_alerts"])
    last_alerted_temps = dict(memory["last_alerted_temps"])
    last_temp_step_alerts = dict(memory["last_temp_step_alerts"])
    token, chat_id = _telegram_credentials(args)

    alerts_sent = 0
    alerts_failed = 0
    transitions = []
    thermal_breakouts = []
    thermal_watches = []
    exact_bucket_watches = []
    false_caps = []
    buy_dip_watches = []
    temperature_steps = []
    skipped_temperature_steps = []
    source_blocks = []
    pending_temperature_step_notifications = []
    current_states: Dict[str, str] = {}
    current_observations: Dict[str, Dict[str, Any]] = {}

    icaos = args.icaos or sorted(k for k in day_state if isinstance(day_state.get(k), Mapping)) or list(DEFAULT_ICAOS)
    first_run = not bool(previous_states)
    stale_memory = (not first_run) and _memory_is_stale(
        memory,
        max_age_sec=max(1800, int(getattr(args, "interval_sec", DEFAULT_INTERVAL_SEC)) * 2),
    )

    for icao in icaos:
        station_payload = day_state.get(icao)
        if not isinstance(station_payload, Mapping):
            continue
        station_payload = _merge_station_and_signal_context(station_payload, signal_contexts.get(str(icao).upper()))

        temporal_gate = TimeOracle.temporal_gate(icao)
        sniper_open = bool(temporal_gate.get("passed"))
        current_state = _state_for_station(station_payload)
        previous_state = str(previous_states.get(icao) or "").strip().upper() or None
        current_states[icao] = current_state
        source_block = _source_disagreement_event(
            icao,
            station_payload,
            noaa_timeout_sec=float(getattr(args, "noaa_timeout_sec", NOAA_AWC_TIMEOUT_SEC)),
        )
        if source_block:
            source_blocks.append({**source_block, "icao": icao, "timestamp": _utc_now_iso()})
            buy_dip_watch = _buy_the_dip_watch(icao, station_payload, source_block)
            if sniper_open and buy_dip_watch and _city_alert_cooldown_open(icao, last_city_alerts):
                dedupe_key = (
                    f"{icao}:{buy_dip_watch['current_observation'].get('key')}:"
                    f"buy_dip:{buy_dip_watch.get('market_label')}"
                )
                if last_buy_dip_alerts.get(icao) != dedupe_key:
                    ok = _send_telegram(
                        _buy_the_dip_watch_message(buy_dip_watch),
                        token=token,
                        chat_id=chat_id,
                        dry_run=args.dry_run,
                    )
                    buy_dip_watch = {**buy_dip_watch, "sent": ok, "timestamp": _utc_now_iso()}
                    buy_dip_watches.append(buy_dip_watch)
                    last_buy_dip_alerts[icao] = dedupe_key
                    if ok:
                        alerts_sent += 1
                        last_city_alerts[icao] = _utc_now_iso()
                    else:
                        alerts_failed += 1
        observation = _observation_sample(station_payload)
        if observation:
            current_observations[icao] = observation
            if stale_memory or _safe_float(last_alerted_temps.get(icao)) is None:
                last_alerted_temps[icao] = observation.get("temp")
            else:
                temp_step = _temperature_step_event(icao, station_payload, last_alerted_temps)
                if sniper_open and temp_step:
                    current_temp = _safe_float(temp_step.get("current_temp"))
                    suppression_reason = _temperature_step_suppression_reason(temp_step, station_payload, source_block)
                    if not suppression_reason and not TELEGRAM_TEMPERATURE_STEP_ALERTS_ENABLED:
                        suppression_reason = "telegram_temperature_step_alerts_disabled"
                    if suppression_reason:
                        temp_step = {
                            **temp_step,
                            "sent": False,
                            "suppressed": True,
                            "suppression_reason": suppression_reason,
                            "timestamp": _utc_now_iso(),
                        }
                        skipped_temperature_steps.append(temp_step)
                        last_alerted_temps[icao] = current_temp
                    else:
                        dedupe_key = f"{icao}:{temp_step['current_observation'].get('key')}:temp_step:{current_temp:.1f}"
                        if last_temp_step_alerts.get(icao) != dedupe_key:
                            temp_step = {
                                **temp_step,
                                "sent": None,
                                "timestamp": _utc_now_iso(),
                                "message": _temperature_step_message(temp_step, station_payload, source_block),
                            }
                            pending_temperature_step_notifications.append(temp_step)
                            temperature_steps.append(temp_step)
                            last_temp_step_alerts[icao] = dedupe_key
                            last_alerted_temps[icao] = current_temp

        if source_block:
            previous_states[icao] = current_state
            continue

        if not sniper_open:
            previous_states[icao] = current_state
            continue

        if stale_memory:
            previous_states[icao] = current_state
            continue

        exact_bucket_watch = _exact_bucket_opportunity_watch(
            icao,
            station_payload,
            temporal_gate=temporal_gate,
            last_exact_bucket_watch_alerts=last_exact_bucket_watch_alerts,
            last_city_alerts=last_city_alerts,
        )
        if exact_bucket_watch:
            ok = _send_telegram(
                _exact_bucket_watch_message(exact_bucket_watch),
                token=token,
                chat_id=chat_id,
                dry_run=args.dry_run,
            )
            now_iso = _utc_now_iso()
            exact_bucket_watch = {**exact_bucket_watch, "sent": ok, "timestamp": now_iso}
            exact_bucket_watches.append(exact_bucket_watch)
            last_exact_bucket_watch_alerts[str(exact_bucket_watch["dedupe_key"])] = now_iso
            if ok:
                alerts_sent += 1
                last_city_alerts[icao] = now_iso
            else:
                alerts_failed += 1

        false_cap = _false_cap_dry_mixing(icao, station_payload, previous_observations)
        if false_cap and _city_alert_cooldown_open(icao, last_city_alerts):
            dedupe_key = f"{icao}:{false_cap['current_observation'].get('key')}:false_cap"
            if last_false_cap_alerts.get(icao) != dedupe_key:
                ok = _send_telegram(_false_cap_message(false_cap), token=token, chat_id=chat_id, dry_run=args.dry_run)
                false_cap = {**false_cap, "sent": ok, "timestamp": _utc_now_iso()}
                false_caps.append(false_cap)
                last_false_cap_alerts[icao] = dedupe_key
                if ok:
                    alerts_sent += 1
                    last_city_alerts[icao] = _utc_now_iso()
                else:
                    alerts_failed += 1

        breakout = _thermal_breakout(
            icao,
            station_payload,
            previous_observations,
            threshold=float(args.thermal_velocity_threshold),
        )
        if breakout:
            dedupe_key = f"{icao}:{breakout['current_observation'].get('key')}:thermal_breakout"
            if last_breakout_alerts.get(icao) != dedupe_key:
                thermal_watch = _thermal_breakout_watch(
                    icao,
                    station_payload,
                    breakout,
                    temporal_gate=temporal_gate,
                    last_thermal_watch_alerts=last_thermal_watch_alerts,
                    last_city_alerts=last_city_alerts,
                )
                if thermal_watch:
                    ok = _send_telegram(
                        _thermal_breakout_watch_message(thermal_watch),
                        token=token,
                        chat_id=chat_id,
                        dry_run=args.dry_run,
                    )
                    now_iso = _utc_now_iso()
                    thermal_watch = {**thermal_watch, "sent": ok, "timestamp": now_iso}
                    thermal_watches.append(thermal_watch)
                    last_thermal_watch_alerts[str(thermal_watch["dedupe_key"])] = now_iso
                    if ok:
                        alerts_sent += 1
                        last_city_alerts[icao] = now_iso
                    else:
                        alerts_failed += 1
                    breakout = {
                        **breakout,
                        "alert_level": ALERT_LEVEL_WATCH,
                        "watch_type": "THERMAL_BREAKOUT_WATCH",
                        "sent": ok,
                        "suppressed": False,
                        "suppression_reason": None,
                        "timestamp": now_iso,
                    }
                else:
                    breakout = {
                        **breakout,
                        "alert_level": ALERT_LEVEL_INFO,
                        "sent": False,
                        "suppressed": True,
                        "suppression_reason": "thermal_watch_conditions_not_met",
                        "timestamp": _utc_now_iso(),
                    }
                thermal_breakouts.append(breakout)
                last_breakout_alerts[icao] = dedupe_key

        accelerating_transition = (
            current_state == ACCELERATING_STATE
            and previous_state != ACCELERATING_STATE
            and (previous_state is not None or args.alert_on_first_seen)
        )
        lost_transition = (
            previous_state == ACCELERATING_STATE
            and current_state != previous_state
        )
        if lost_transition and _suppress_morning_momentum_loss(station_payload):
            lost_transition = False

        if first_run and not args.alert_on_first_seen:
            continue

        if accelerating_transition or lost_transition:
            if not _city_alert_cooldown_open(icao, last_city_alerts):
                previous_states[icao] = current_state
                continue
            alert_kind = "accelerating" if accelerating_transition else "lost"
            dedupe_key = f"{icao}:{previous_state}->{current_state}:{alert_kind}"
            if last_alerts.get(icao) == dedupe_key:
                continue

            message = _alert_message(
                icao,
                station_payload,
                lost_from=previous_state if lost_transition else None,
            )
            ok = _send_telegram(message, token=token, chat_id=chat_id, dry_run=args.dry_run)
            transitions.append(
                {
                    "icao": icao,
                    "previous_state": previous_state,
                    "current_state": current_state,
                    "alert_kind": alert_kind,
                    "sent": ok,
                    "timestamp": _utc_now_iso(),
                }
            )
            last_alerts[icao] = dedupe_key
            if ok:
                alerts_sent += 1
                last_city_alerts[icao] = _utc_now_iso()
            else:
                alerts_failed += 1

    if pending_temperature_step_notifications:
        if len(pending_temperature_step_notifications) >= TEMPERATURE_STEP_DIGEST_MIN_COUNT:
            ok = _send_telegram(
                _temperature_step_digest_message(pending_temperature_step_notifications),
                token=token,
                chat_id=chat_id,
                dry_run=args.dry_run,
            )
            for event in pending_temperature_step_notifications:
                event["sent"] = ok
            if ok:
                alerts_sent += 1
            else:
                alerts_failed += 1
        else:
            event = pending_temperature_step_notifications[0]
            ok = _send_telegram(
                str(event.get("message") or ""),
                token=token,
                chat_id=chat_id,
                dry_run=args.dry_run,
            )
            event["sent"] = ok
            if ok:
                alerts_sent += 1
            else:
                alerts_failed += 1

    _write_json(
        args.state_file,
        {
            "updated_at": _utc_now_iso(),
            "day_state_path": str(args.day_state),
            "previous_states": current_states,
            "last_alerts": last_alerts,
            "previous_observations": current_observations,
            "last_breakout_alerts": last_breakout_alerts,
            "last_false_cap_alerts": last_false_cap_alerts,
            "last_buy_dip_alerts": last_buy_dip_alerts,
            "last_thermal_watch_alerts": last_thermal_watch_alerts,
            "last_exact_bucket_watch_alerts": last_exact_bucket_watch_alerts,
            "last_city_alerts": last_city_alerts,
            "last_alerted_temps": last_alerted_temps,
            "last_temp_step_alerts": last_temp_step_alerts,
            "last_transitions": transitions[-25:],
            "last_thermal_breakouts": thermal_breakouts[-25:],
            "last_thermal_watches": thermal_watches[-25:],
            "last_exact_bucket_watches": exact_bucket_watches[-25:],
            "last_false_caps": false_caps[-25:],
            "last_buy_dip_watches": buy_dip_watches[-25:],
            "last_temperature_steps": temperature_steps[-25:],
            "last_skipped_temperature_steps": skipped_temperature_steps[-25:],
            "last_source_blocks": source_blocks[-25:],
        },
    )

    return {
        "checked": len(current_states),
        "first_run": first_run,
        "stale_memory": stale_memory,
        "alerts_sent": alerts_sent,
        "alerts_failed": alerts_failed,
        "transitions": transitions,
        "thermal_breakouts": thermal_breakouts,
        "thermal_watches": thermal_watches,
        "exact_bucket_watches": exact_bucket_watches,
        "false_caps": false_caps,
        "buy_dip_watches": buy_dip_watches,
        "temperature_steps": temperature_steps,
        "skipped_temperature_steps": skipped_temperature_steps,
        "source_blocks": source_blocks,
        "source_block_breakdown": _source_block_breakdown(source_blocks),
    }


def _source_block_breakdown(source_blocks: Iterable[Mapping[str, Any]]) -> Dict[str, int]:
    breakdown = {
        "wu_live_missing": 0,
        "noaa_metar_missing": 0,
        "delta_block": 0,
        "other": 0,
    }
    for block in source_blocks:
        basis = str(block.get("basis") or "").strip()
        flag = str(block.get("flag") or "")
        if basis == "wu_live_missing" or "WU LIVE FEED MISSING" in flag:
            breakdown["wu_live_missing"] += 1
        elif basis == "noaa_metar_missing" or "METAR LIVE FEED MISSING" in flag:
            breakdown["noaa_metar_missing"] += 1
        elif _safe_float(block.get("delta_c")) is not None:
            breakdown["delta_block"] += 1
        else:
            breakdown["other"] += 1
    return breakdown


def _source_gate_diagnostic_row(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    noaa_timeout_sec: float = NOAA_AWC_TIMEOUT_SEC,
) -> Dict[str, Any]:
    wu_temp, wu_basis = _wu_temp_candidate(station_payload)
    try:
        noaa = fetch_noaa_awc_metar_temp(icao, timeout_sec=noaa_timeout_sec)
    except Exception as exc:
        noaa = {
            "ok": False,
            "source": "NOAA_AWC",
            "error": f"{type(exc).__name__}: {str(exc)[:180]}",
            "temp_c": None,
        }
    noaa_temp = _safe_float(noaa.get("temp_c"))
    qc = _source_qc(station_payload)

    delta = None
    blocked = True
    reason = "unknown"
    if wu_temp is None:
        reason = "wu_live_missing"
    elif noaa_temp is None:
        reason = "noaa_metar_missing"
    else:
        delta = round(float(wu_temp) - float(noaa_temp), 1)
        blocked = abs(delta) >= SOURCE_DISAGREEMENT_THRESHOLD_C
        reason = "delta_block" if blocked else "pass"

    return {
        "icao": str(icao or "").upper(),
        "city": city_label_for_icao(icao),
        "blocked": blocked,
        "reason": reason,
        "wu_temp_c": round(float(wu_temp), 1) if wu_temp is not None else None,
        "wu_basis": wu_basis,
        "wu_present_qc": qc.get("wu_present"),
        "wu_age_min": qc.get("wu_age_min"),
        "noaa_temp_c": round(float(noaa_temp), 1) if noaa_temp is not None else None,
        "noaa_ok": bool(noaa.get("ok")),
        "noaa_error": noaa.get("error"),
        "delta_c": delta,
        "metar_age_min": qc.get("metar_age_min"),
        "qc_delta_c": qc.get("wu_metar_delta"),
        "qc_status": qc.get("consensus_status"),
    }


def diagnose_source_gate(args: argparse.Namespace) -> Dict[str, Any]:
    day_state = _load_day_state(args.day_state)
    icaos = args.icaos or sorted(k for k in day_state if isinstance(day_state.get(k), Mapping)) or list(DEFAULT_ICAOS)
    rows = []
    for icao in icaos:
        station_payload = day_state.get(icao)
        if isinstance(station_payload, Mapping):
            rows.append(
                _source_gate_diagnostic_row(
                    icao,
                    station_payload,
                    noaa_timeout_sec=float(getattr(args, "noaa_timeout_sec", NOAA_AWC_TIMEOUT_SEC)),
                )
            )
        else:
            rows.append(
                {
                    "icao": str(icao or "").upper(),
                    "city": city_label_for_icao(icao),
                    "blocked": True,
                    "reason": "station_missing",
                    "wu_temp_c": None,
                    "wu_basis": "missing",
                    "wu_present_qc": None,
                    "wu_age_min": None,
                    "noaa_temp_c": None,
                    "noaa_ok": False,
                    "noaa_error": "station_missing",
                    "delta_c": None,
                    "metar_age_min": None,
                    "qc_delta_c": None,
                    "qc_status": None,
                }
            )

    counts: Dict[str, int] = {"pass": 0, "wu_live_missing": 0, "noaa_metar_missing": 0, "delta_block": 0, "station_missing": 0, "unknown": 0}
    for row in rows:
        reason = str(row.get("reason") or "unknown")
        counts[reason if reason in counts else "unknown"] += 1
    return {"day_state": str(args.day_state), "checked": len(rows), "counts": counts, "rows": rows}


def _format_diag_value(value: Any, suffix: str = "") -> str:
    if value in (None, "", "—"):
        return "—"
    return f"{value}{suffix}"


def render_source_gate_diagnostics(report: Mapping[str, Any]) -> str:
    lines = [
        "SOURCE GATE DIAGNOSTIC",
        f"day_state={report.get('day_state')}",
        f"checked={report.get('checked')} counts={json.dumps(report.get('counts') or {}, ensure_ascii=False, sort_keys=True)}",
        "",
        "| ICAO | City | Status | Reason | WU | WU basis | WU age | NOAA | Delta | QC delta | METAR age | QC status |",
        "|---|---|---:|---|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in report.get("rows") or []:
        status = "BLOCK" if row.get("blocked") else "PASS"
        lines.append(
            "| {icao} | {city} | {status} | {reason} | {wu} | {wu_basis} | {wu_age} | {noaa} | {delta} | {qc_delta} | {metar_age} | {qc_status} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                status=status,
                reason=row.get("reason") or "—",
                wu=_format_diag_value(row.get("wu_temp_c"), "°C"),
                wu_basis=row.get("wu_basis") or "—",
                wu_age=_format_diag_value(row.get("wu_age_min"), "m"),
                noaa=_format_diag_value(row.get("noaa_temp_c"), "°C"),
                delta=_format_diag_value(row.get("delta_c"), "°C"),
                qc_delta=_format_diag_value(row.get("qc_delta_c"), "°C"),
                metar_age=_format_diag_value(row.get("metar_age_min"), "m"),
                qc_status=row.get("qc_status") or "—",
            )
        )
    return "\n".join(lines)


def _parse_icaos(raw: Optional[str]) -> Optional[list[str]]:
    if not raw:
        return None
    values = [item.strip().upper() for item in raw.split(",") if item.strip()]
    return values or None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Polymeteo ACCELERATING signal transition alerter.")
    parser.add_argument("--day-state", type=Path, default=DEFAULT_DAY_STATE_FILE, help="Path to day_state.json.")
    parser.add_argument("--signals-file", type=Path, default=DEFAULT_SIGNALS_FILE, help="Path to runtime/polytrade_signals.json.")
    parser.add_argument("--state-file", type=Path, default=DEFAULT_STATE_FILE, help="Persistent alerter memory path.")
    parser.add_argument("--interval-sec", type=int, default=DEFAULT_INTERVAL_SEC, help="Loop interval in seconds.")
    parser.add_argument("--once", action="store_true", help="Run one check and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print alerts instead of sending Telegram messages.")
    parser.add_argument(
        "--diagnose-source-gate",
        action="store_true",
        help="Print WU/NOAA Sanity Gate diagnostics and exit without sending Telegram messages.",
    )
    parser.add_argument("--alert-on-first-seen", action="store_true", help="Alert if first observed state is already ACCELERATING.")
    parser.add_argument(
        "--noaa-timeout-sec",
        type=float,
        default=NOAA_AWC_TIMEOUT_SEC,
        help="Timeout for official NOAA AWC METAR sanity checks. Set 0 in tests to use cached fallback only.",
    )
    parser.add_argument(
        "--thermal-velocity-threshold",
        type=float,
        default=THERMAL_BREAKOUT_VELOCITY_C_PER_HOUR,
        help="Thermal breakout threshold in °C/hour.",
    )
    parser.add_argument("--icaos", type=_parse_icaos, default=None, help="Comma-separated ICAO allowlist.")
    parser.add_argument("--token", default="", help="Override Telegram bot token.")
    parser.add_argument("--chat-id", default="", help="Override Telegram chat ID.")
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    args.day_state = args.day_state.expanduser()
    args.signals_file = args.signals_file.expanduser()
    args.state_file = args.state_file.expanduser()

    if args.diagnose_source_gate:
        print(render_source_gate_diagnostics(diagnose_source_gate(args)))
        return 0

    print(
        f"Signal alerter started | day_state={args.day_state} | "
        f"signals_file={args.signals_file} | state_file={args.state_file} | "
        f"interval={args.interval_sec}s | dry_run={args.dry_run}"
    )

    while True:
        result = check_once(args)
        print(
            f"[{_utc_now_iso()}] checked={result['checked']} "
            f"alerts_sent={result['alerts_sent']} alerts_failed={result['alerts_failed']} "
            f"temp_steps={len(result['temperature_steps'])} "
            f"source_blocks={len(result['source_blocks'])} "
            f"source_breakdown={json.dumps(result['source_block_breakdown'], sort_keys=True)} "
            f"buy_dip_watches={len(result['buy_dip_watches'])} "
            f"false_caps={len(result['false_caps'])} "
            f"thermal_breakouts={len(result['thermal_breakouts'])} "
            f"thermal_watches={len(result['thermal_watches'])} "
            f"first_run={result['first_run']} "
            f"stale_memory={result['stale_memory']}"
        )
        if args.once:
            return 0 if result["alerts_failed"] == 0 else 1
        time.sleep(max(5, int(args.interval_sec)))


if __name__ == "__main__":
    raise SystemExit(main())
