"""Temperature-step alert policy helpers for signal_alerter.

Pure helpers only: no runtime reads, no Telegram sends, and no state writes.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Mapping, Optional

from scripts.signal_alerter_formatting import TEMPERATURE_STEP_ALERT_C, _safe_float
from scripts.signal_alerter_observations import _observation_sample
from scripts.signal_alerter_runtime_config import (
    TEMPERATURE_STEP_MIN_SOURCE_GRADE,
    TEMPERATURE_STEP_ONLY_UPWARD,
    TEMPERATURE_STEP_SOURCE_MAX_DELTA_C,
)


def temperature_step_event(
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


def temperature_step_suppression_reason(
    event: Mapping[str, Any],
    station_payload: Mapping[str, Any],
    source_disagreement: Optional[Mapping[str, Any]],
    *,
    source_grade_rank: Callable[[Any], int],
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
    if grade is not None and source_grade_rank(grade) < source_grade_rank(TEMPERATURE_STEP_MIN_SOURCE_GRADE):
        return f"source_grade_{str(grade).upper()[:1]}"
    return None
