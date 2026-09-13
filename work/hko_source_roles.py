#!/usr/bin/env python3
"""Keep Hong Kong settlement temperature separate from VHHH aviation context."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def hko_official_is_aligned(payload: Any, market_date: str) -> bool:
    return bool(
        isinstance(payload, dict)
        and str(payload.get("station") or "").upper() == "HKO"
        and str(payload.get("actual_observation_station") or "").upper() == "HKO"
        and str(payload.get("date") or "") == str(market_date or "")
    )


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def vhhh_observation_fields(
    payload: Any,
    *,
    market_date: str | None = None,
    hko_aligned: bool = True,
) -> dict[str, Any]:
    """Retain VHHH evidence without granting it decision influence."""

    source = payload if isinstance(payload, dict) else {}
    date_aligned = source.get("vhhh_date_aligned")
    aviation = (
        source.get("aviation_context")
        if isinstance(source.get("aviation_context"), dict)
        else {}
    )
    vhhh_local_date = (
        source.get("vhhh_observation_local_date")
        or aviation.get("observation_local_date")
    )
    if market_date and vhhh_local_date:
        date_aligned = str(vhhh_local_date) == str(market_date)
    elif market_date and str(source.get("date") or "") != str(market_date):
        # The collector-level flag is relative to the collector's requested
        # date.  It cannot be copied unchanged into another market date.
        date_aligned = False
    vhhh_aligned = date_aligned if isinstance(date_aligned, bool) else None
    deltas_aligned = bool(hko_aligned and vhhh_aligned is True)
    return {
        "vhhh_current_temp_c": number(source.get("vhhh_current_temp_c")),
        "vhhh_running_daily_max_c": number(
            source.get("vhhh_running_daily_max_c")
        ),
        "vhhh_date_aligned": vhhh_aligned,
        "vhhh_observed_at_utc": source.get("vhhh_observed_at_utc"),
        "vhhh_running_max_contract_version": source.get(
            "vhhh_running_max_contract_version"
        ),
        "vhhh_legacy_contamination_evidence": deepcopy(
            source.get("vhhh_legacy_contamination_evidence")
        ),
        "hko_vhhh_delta_c": (
            number(source.get("hko_vhhh_delta_c"))
            if deltas_aligned else None
        ),
        "hko_vhhh_running_max_delta_c": (
            number(source.get("hko_vhhh_running_max_delta_c"))
            if deltas_aligned else None
        ),
        "vhhh_decision_influence": False,
    }


def apply_hko_official_weather(
    snapshot: dict[str, Any],
    *,
    station: str,
    market_date: str,
    official_payload: Any,
    reference_utc: Any = None,
) -> dict[str, Any]:
    """Overlay only official HKO temperature fields.

    VHHH remains useful for clouds, wind and aviation phenomena, but it must
    never set HKO current temperature, daily maximum or physical confirmation.
    """
    result = deepcopy(snapshot)
    if str(station or "").upper() != "HKO":
        return result

    result["temperature_reference_station"] = "HKO"
    result["market_station"] = "HKO"
    result["settlement_station"] = "HKO"
    result["physical_pass_station"] = "HKO"
    result["aviation_context_station"] = "VHHH"
    result["aviation_context_can_set_temperature"] = False
    result["bucket_rule"] = "one_decimal_floor"
    result["source_roles"] = {
        "HKO": "official_temperature_and_settlement",
        "VHHH": "aviation_context_only",
    }

    # The generic weather snapshot is historically keyed by HKO but built
    # from VHHH METAR.  Move every one of those fields into an explicitly
    # non-decision context before overlaying HKO.  This is important on the
    # source-missing path too: a missing HKO observation must not silently
    # fall back to the airport under a truthful-looking source label.
    legacy_aviation = {
        "source": result.get("source"),
        "source_snapshot_utc": result.get("source_snapshot_utc"),
        "observation_utc": result.get("observation_utc"),
        "current_temp_c": result.get("current_temp_c"),
        "observed_max_c": result.get("observed_max_c"),
        "day_state": result.get("day_state"),
        "temperature_phase": result.get("temperature_phase"),
        "remaining_gain_c": result.get("remaining_gain_c"),
        "closeout_mode": result.get("closeout_mode"),
        "trading_bias": result.get("trading_bias"),
        "phenomena": deepcopy(result.get("phenomena") or []),
        "cloud_cover_category": result.get("cloud_cover_category"),
        "wind_speed_knots": result.get("wind_speed_knots"),
        "wind_gust_knots": result.get("wind_gust_knots"),
        "wind_direction_deg": result.get("wind_direction_deg"),
        "dewpoint_c": result.get("dewpoint_c"),
        "decision_influence": False,
        "station": "VHHH",
        "role": "nearby_aviation_reference",
    }

    for key, value in {
        "source": None,
        "source_snapshot_utc": None,
        "observation_utc": None,
        "source_quality_grade": None,
        "observation_trust_score": None,
        "source_consistency_score": None,
        "observation_preference": "hko_regional_weather",
        "verification_ready": False,
        "wu_present": False,
        "wu_age_minutes": None,
        "wu_metar_delta_c": None,
        "source_conflict_flags": [],
        "stale_flags": [],
        "us_official_sources": None,
        "day_state": None,
        "temperature_phase": None,
        "remaining_gain_c": None,
        "closeout_mode": None,
        "trading_bias": None,
        "phenomena": [],
        "cloud_cover_category": None,
        "wind_speed_knots": None,
        "wind_gust_knots": None,
        "wind_direction_deg": None,
        "dewpoint_c": None,
    }.items():
        result[key] = value

    official_generated = (
        parse_time(official_payload.get("generated_at_utc"))
        if isinstance(official_payload, dict)
        else None
    )
    reference = parse_time(reference_utc)
    future_snapshot = bool(
        official_generated is not None
        and reference is not None
        and official_generated > reference
    )
    if not hko_official_is_aligned(official_payload, market_date) or future_snapshot:
        result["date_aligned"] = False
        result["hko_official_status"] = (
            "future_official_snapshot_rejected"
            if future_snapshot
            else "missing_or_date_mismatch"
        )
        result["current_temp_c"] = None
        result["observed_max_c"] = None
        result["current_temp_market_unit"] = None
        result["observed_max_market_unit"] = None
        result["fresh"] = False
        result["source_role"] = "hko_source_missing"
        result["observation_source_station"] = None
        result["source_station"] = None
        result.update({
            "hko_current_temp_c": None,
            "hko_running_daily_max_c": None,
            "hko_final_daily_max_c": None,
        })
        result.update(vhhh_observation_fields(
            official_payload,
            market_date=market_date,
            hko_aligned=False,
        ))
        aviation_context = (
            deepcopy(official_payload.get("aviation_context") or {})
            if isinstance(official_payload, dict)
            else {}
        )
        aviation_context.setdefault("legacy_day_state_context", legacy_aviation)
        aviation_context["decision_influence"] = False
        result["aviation_context"] = aviation_context
        if isinstance(official_payload, dict):
            result["hko_live_source_status"] = official_payload.get(
                "live_source_status"
            )
            result["hko_final_source_status"] = official_payload.get(
                "final_source_status"
            )
        return result

    current = number(
        official_payload.get(
            "hko_current_temp_c", official_payload.get("current_temp_c")
        )
    )
    observed_max = number(
        official_payload.get("hko_final_daily_max_c")
        if official_payload.get("hko_final_daily_max_c") is not None
        else official_payload.get(
            "hko_running_daily_max_c", official_payload.get("daily_max_c")
        )
    )
    aviation_context = deepcopy(official_payload.get("aviation_context") or {})
    observation_age = number(official_payload.get("age_minutes"))
    final_published = bool(official_payload.get("final_published"))
    hko_fresh = bool(
        final_published
        or (
            observation_age is not None
            and -5 <= observation_age <= 35
            and official_payload.get("live_source_status")
            == "live_provisional_available"
        )
    )
    observed_at = official_payload.get("observed_at_utc")
    max_observation_id = (
        f"HKO|{market_date}|{observed_max:g}|{observed_at}"
        if observed_max is not None and observed_at
        else None
    )
    aviation_context.setdefault("legacy_day_state_context", legacy_aviation)
    aviation_context["decision_influence"] = False
    result.update({
        "date_aligned": True,
        "fresh": hko_fresh,
        "current_temp_c": current,
        "observed_max_c": observed_max,
        "current_temp_market_unit": current,
        "observed_max_market_unit": observed_max,
        "hko_current_temp_c": current,
        "hko_running_daily_max_c": number(
            official_payload.get("hko_running_daily_max_c")
        ),
        "hko_reported_running_daily_max_c": number(
            official_payload.get("hko_reported_running_daily_max_c")
        ),
        "hko_observation_derived_daily_max_c": number(
            official_payload.get("hko_observation_derived_daily_max_c")
        ),
        "hko_rollover_baseline_reported_max_c": number(
            official_payload.get("hko_rollover_baseline_reported_max_c")
        ),
        "hko_source_day_epoch_status": official_payload.get(
            "hko_source_day_epoch_status"
        ),
        "hko_source_day_epoch_confirmed": official_payload.get(
            "hko_source_day_epoch_confirmed"
        ),
        "hko_final_daily_max_c": number(
            official_payload.get("hko_final_daily_max_c")
        ),
        **vhhh_observation_fields(
            official_payload,
            market_date=market_date,
        ),
        "vhhh_reported_running_daily_max_c": number(
            official_payload.get("vhhh_reported_running_daily_max_c")
        ),
        "vhhh_observation_derived_daily_max_c": number(
            official_payload.get("vhhh_observation_derived_daily_max_c")
        ),
        "vhhh_source_day_epoch_status": official_payload.get(
            "vhhh_source_day_epoch_status"
        ),
        "vhhh_source_day_epoch_confirmed": official_payload.get(
            "vhhh_source_day_epoch_confirmed"
        ),
        "observation_utc": official_payload.get("observed_at_utc"),
        "source_snapshot_utc": official_payload.get("generated_at_utc"),
        "source_cutoff_utc": official_payload.get("generated_at_utc"),
        "observation_age_minutes": observation_age,
        "source": official_payload.get("live_source"),
        "temperature_source": official_payload.get("live_source"),
        "settlement_source": official_payload.get("settlement_source"),
        "hko_official_status": official_payload.get("settlement_source_status")
        or "official_temperature_loaded",
        "hko_live_source_status": official_payload.get("live_source_status"),
        "hko_final_source_status": official_payload.get("final_source_status"),
        "official_market_bucket": official_payload.get("market_bucket"),
        "official_final_published": final_published,
        "observed_max_observation_id": max_observation_id,
        "observed_max_at_utc": observed_at,
        "observed_max_time_local": None,
        "observed_max_confirmation": (
            "official" if final_published else "provisional"
        ),
        "observed_max_semantic_key": None,
        "observation_source_station": "HKO",
        "source_station": "HKO",
        "source_role": "exclusive_physical_pass_source",
        "source_quality_grade": "official_hko",
        "observation_preference": "hko_regional_weather",
        "verification_ready": hko_fresh,
        "hko_observation_context": [
            {"station": "HKO", "source": "hko_regional_weather", "observation_utc": official_payload.get("observed_at_utc"),
             "received_at_utc": official_payload.get("generated_at_utc"), "temperature_c": official_payload.get("hko_current_temp_c"),
             "relative_humidity_pct": official_payload.get("relative_humidity_pct")},
            {"station": "HKO", "source": "hko_hourly_rainfall_RF023", "observation_utc": (official_payload.get("official_rainfall") or {}).get("observed_at_utc"),
             "received_at_utc": official_payload.get("generated_at_utc"), "rainfall_last_hour_mm": (official_payload.get("official_rainfall") or {}).get("rainfall_last_hour_mm")},
        ],
        "aviation_context": aviation_context,
    })
    return result
