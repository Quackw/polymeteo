"""Source-gate diagnostic builders for signal_alerter.

These helpers build read-only diagnostic rows/reports. They do not send
Telegram messages, write state, or change alert decisions.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, Mapping, Optional


def source_block_breakdown(
    source_blocks: Iterable[Mapping[str, Any]],
    *,
    safe_float: Callable[[Any], Optional[float]],
) -> Dict[str, int]:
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
        elif safe_float(block.get("delta_c")) is not None:
            breakdown["delta_block"] += 1
        else:
            breakdown["other"] += 1
    return breakdown


def station_missing_source_gate_row(icao: str, city_label: Callable[[str], str]) -> Dict[str, Any]:
    return {
        "icao": str(icao or "").upper(),
        "city": city_label(icao),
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


def source_gate_diagnostic_row(
    icao: str,
    station_payload: Mapping[str, Any],
    *,
    fetch_noaa_temp: Callable[..., Mapping[str, Any]],
    noaa_timeout_sec: float,
    safe_float: Callable[[Any], Optional[float]],
    source_qc: Callable[[Mapping[str, Any]], Mapping[str, Any]],
    wu_temp_candidate: Callable[[Mapping[str, Any]], tuple[Optional[float], str]],
    city_label: Callable[[str], str],
    source_disagreement_threshold_c: float,
) -> Dict[str, Any]:
    wu_temp, wu_basis = wu_temp_candidate(station_payload)
    try:
        noaa = fetch_noaa_temp(icao, timeout_sec=noaa_timeout_sec)
    except Exception as exc:
        noaa = {
            "ok": False,
            "source": "NOAA_AWC",
            "error": f"{type(exc).__name__}: {str(exc)[:180]}",
            "temp_c": None,
        }
    noaa_temp = safe_float(noaa.get("temp_c"))
    qc = source_qc(station_payload)

    delta = None
    blocked = True
    reason = "unknown"
    if wu_temp is None:
        reason = "wu_live_missing"
    elif noaa_temp is None:
        reason = "noaa_metar_missing"
    else:
        delta = round(float(wu_temp) - float(noaa_temp), 1)
        blocked = abs(delta) >= source_disagreement_threshold_c
        reason = "delta_block" if blocked else "pass"

    return {
        "icao": str(icao or "").upper(),
        "city": city_label(icao),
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


def source_gate_counts(rows: Iterable[Mapping[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {
        "pass": 0,
        "wu_live_missing": 0,
        "noaa_metar_missing": 0,
        "delta_block": 0,
        "station_missing": 0,
        "unknown": 0,
    }
    for row in rows:
        reason = str(row.get("reason") or "unknown")
        counts[reason if reason in counts else "unknown"] += 1
    return counts
