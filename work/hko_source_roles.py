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
    result["settlement_station"] = "HKO"
    result["aviation_context_station"] = "VHHH"
    result["aviation_context_can_set_temperature"] = False
    result["source_roles"] = {
        "HKO": "official_temperature_and_settlement",
        "VHHH": "aviation_context_only",
    }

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
        return result

    current = number(official_payload.get("current_temp_c"))
    observed_max = number(
        official_payload.get("final_daily_max_c")
        if official_payload.get("final_daily_max_c") is not None
        else official_payload.get("daily_max_c")
    )
    result.update({
        "date_aligned": True,
        "current_temp_c": current,
        "observed_max_c": observed_max,
        "observation_utc": official_payload.get("observed_at_utc"),
        "source_cutoff_utc": official_payload.get("generated_at_utc"),
        "observation_age_minutes": number(official_payload.get("age_minutes")),
        "temperature_source": official_payload.get("live_source"),
        "settlement_source": official_payload.get("settlement_source"),
        "hko_official_status": official_payload.get("settlement_source_status")
        or "official_temperature_loaded",
        "official_market_bucket": official_payload.get("market_bucket"),
        "official_final_published": bool(official_payload.get("final_published")),
        "aviation_context": deepcopy(official_payload.get("aviation_context") or {}),
    })
    return result
