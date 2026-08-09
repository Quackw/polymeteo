"""Causal city weather diagnostics for paper/shadow research.

The layer separates two failure modes that used to look identical in market
screenshots: a new station maximum after the expected peak window, and an
observed maximum materially above the forecast centre.  It records evidence
only and cannot alter probabilities, selections, risk, Telegram, or orders.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Mapping


SCHEMA_VERSION = "city_weather_adaptation_shadow_v1"
MATERIAL_AMPLITUDE_RESIDUAL_C = 1.0
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "probability_influence": False,
    "selection_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def build_city_weather_adaptation_shadow(
    event: Mapping[str, Any],
    timing_evidence: Mapping[str, Any],
    previous_event: Mapping[str, Any] | None,
) -> dict[str, Any]:
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    model = event.get("model") if isinstance(event.get("model"), Mapping) else {}
    previous = previous_event if isinstance(previous_event, Mapping) else {}
    previous_weather = (
        previous.get("weather") if isinstance(previous.get("weather"), Mapping) else {}
    )
    running = _number(weather.get("running_daily_max_c"))
    previous_running = _number(previous_weather.get("running_daily_max_c"))
    forecast_mean = _number(model.get("forecast_mean_c"))
    capture = _time(event.get("captured_at_utc"))
    source_observed = _time(weather.get("source_observed_at_utc"))
    previous_capture = _time(previous.get("captured_at_utc"))
    reasons: list[str] = []
    if station == "HKO":
        reasons.append("hko_uses_dedicated_source_contract")
    if event.get("source_status") != "complete":
        reasons.append("event_source_incomplete")
    if weather.get("date_aligned") is not True:
        reasons.append("weather_date_not_aligned")
    if timing_evidence.get("status") != "causal_available":
        reasons.append("timing_not_causal")
    if capture is None or source_observed is None:
        reasons.append("source_clock_missing")
    elif source_observed > capture:
        reasons.append("source_observation_after_capture")
    if previous and str(previous.get("local_date") or "") != local_date:
        reasons.append("previous_event_station_day_mismatch")
    if previous_capture is not None and capture is not None and previous_capture >= capture:
        reasons.append("previous_event_not_earlier")

    causal = not reasons
    max_advanced = bool(
        causal
        and running is not None
        and previous_running is not None
        and running > previous_running
    )
    phase = str(timing_evidence.get("phase") or "")
    late_heating = max_advanced and phase == "AFTER_EXPECTED_WINDOW"
    amplitude_residual = (
        running - forecast_mean
        if causal and running is not None and forecast_mean is not None else None
    )
    material_amplitude_underforecast = bool(
        amplitude_residual is not None
        and amplitude_residual >= MATERIAL_AMPLITUDE_RESIDUAL_C
    )
    signals: list[str] = []
    if late_heating:
        signals.append("late_heating_after_expected_peak_window")
    if material_amplitude_underforecast:
        signals.append("observed_max_above_forecast_center")
    if max_advanced:
        signals.append("station_day_max_advanced")

    focus = (
        "seoul_late_heating_control" if station == "RKSI" else
        "busan_forecast_amplitude_control" if station == "RKPK" else
        "generic_city_weather_adaptation"
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "station": station,
        "local_date": local_date,
        "capture_generation_id": event.get("capture_generation_id"),
        "status": "OBSERVED" if signals else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)) if reasons else (
            [] if signals else ["no_adaptation_signal_observed"]
        ),
        "signals": signals,
        "city_focus": focus,
        "running_daily_max_c": running,
        "previous_running_daily_max_c": previous_running,
        "station_day_max_advanced": max_advanced,
        "timing_phase": phase,
        "late_heating_after_expected_peak_window": late_heating,
        "forecast_mean_c": forecast_mean,
        "forecast_amplitude_residual_c": (
            round(amplitude_residual, 6) if amplitude_residual is not None else None
        ),
        "material_amplitude_residual_threshold_c": MATERIAL_AMPLITUDE_RESIDUAL_C,
        "material_amplitude_underforecast": material_amplitude_underforecast,
        "source_observed_at_utc": weather.get("source_observed_at_utc"),
        "captured_at_utc": event.get("captured_at_utc"),
        "next_research_action": (
            "capture_same_city_atomic_books_on_max_jump"
            if max_advanced else "continue_causal_city_observation"
        ),
        "all_observations_retained": True,
        "safety": dict(SAFETY),
    }
