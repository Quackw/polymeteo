"""Source sanity helpers for signal_alerter.

This module contains source/QC parsing and fallback logic only. It does not send
Telegram messages, write runtime state, or decide whether an alert is published.
"""

from __future__ import annotations

import json
import subprocess
import urllib.request
from typing import Any, Callable, Dict, Mapping, Optional

from scripts.signal_alerter_formatting import _safe_float
from scripts.signal_alerter_observations import _metar_air_temp
from scripts.signal_alerter_runtime_config import (
    NOAA_AWC_METAR_URL,
    NOAA_AWC_TIMEOUT_SEC,
    SOURCE_DISAGREEMENT_FLAG,
    SOURCE_DISAGREEMENT_THRESHOLD_C,
    SOURCE_METAR_MISSING_FLAG,
    SOURCE_QC_FALLBACK_C_GRADE_MAX_DELTA_C,
    SOURCE_QC_FALLBACK_MAX_DELTA_C,
    SOURCE_QC_FALLBACK_MAX_METAR_AGE_MIN,
    SOURCE_QC_FALLBACK_MAX_WU_AGE_MIN,
    SOURCE_QC_FALLBACK_MIN_SOURCE_GRADE,
    SOURCE_WU_MISSING_FLAG,
)


def _source_qc(station_payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = station_payload.get("last_source_qc_info")
    return value if isinstance(value, Mapping) else {}


def _source_grade_rank(value: Any) -> int:
    grade = str(value or "").strip().upper()[:1]
    return {"A": 4, "B": 3, "C": 2, "D": 1}.get(grade, 0)


def _noaa_temp_from_row(row: Mapping[str, Any]) -> Optional[float]:
    for key in ("temp", "tempC", "temp_c", "temperature", "temperature_c"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    return _metar_air_temp(row.get("rawOb") or row.get("raw") or row.get("metar"))


def fetch_noaa_awc_metar_temp(
    icao: str,
    *,
    timeout_sec: float = NOAA_AWC_TIMEOUT_SEC,
    log_manual_silent: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Fetch live official NOAA AWC METAR temperature. No API key required."""
    code = str(icao or "").strip().upper()
    log_manual = log_manual_silent or (lambda _message: None)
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
                log_manual(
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
            log_manual(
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

    log_manual(f"NOAA_AWC_METAR_TEMP_MISSING icao={code}")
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


def evaluate_source_disagreement_event(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    noaa_timeout_sec: float,
    fetch_noaa: Callable[[str, float], Mapping[str, Any]],
    log_manual_silent: Callable[[str], None],
) -> Optional[Dict[str, Any]]:
    """Freeze edge evaluation when WU and official NOAA METAR disagree.

    This is the policy core for the source gate. Callers inject fetch/log
    functions so legacy monkeypatch points and runtime side effects remain in
    the entry script.
    """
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
        noaa = fetch_noaa(icao, noaa_timeout_sec)
    except Exception as exc:
        log_manual_silent(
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
