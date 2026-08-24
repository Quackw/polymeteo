"""Strict post-decision NEXT_REACHED labels for Transition Trading V2."""

from __future__ import annotations

from typing import Any, Mapping

from core.transition_dataset_v2 import DatasetResult, attach_outcome_label, parse_time


def label_from_official_closeout(
    row: Mapping[str, Any], passport: Mapping[str, Any],
) -> DatasetResult:
    """Label a frozen transition without adding closeout data to its features."""
    station = str(row.get("station") or "").upper()
    market_date = str(row.get("market_date") or "")
    if str(passport.get("station") or passport.get("icao") or "").upper() != station:
        return DatasetResult("REJECTED", "LABEL_STATION_MISMATCH")
    if str(passport.get("market_date") or "") != market_date:
        return DatasetResult("REJECTED", "LABEL_DATE_MISMATCH")
    if passport.get("status") != "PROVEN" or passport.get("date_aligned") is not True:
        return DatasetResult("REJECTED", "LABEL_OFFICIAL_CLOSEOUT_NOT_PROVEN")
    if passport.get("settlement_source_identity_status") != "PROVEN":
        return DatasetResult("REJECTED", "LABEL_SETTLEMENT_IDENTITY_NOT_PROVEN")
    row_unit = str(row.get("market_units") or "").upper()
    closeout_unit = str(passport.get("market_temperature_unit") or "").upper()
    if not row_unit or row_unit != closeout_unit:
        return DatasetResult("REJECTED", "LABEL_MARKET_UNIT_MISMATCH")
    try:
        # Atomic exact-next bounds are explicitly ``bucket_interval_c`` even
        # for Fahrenheit markets.  Compare like with like; native/market-unit
        # maxima are retained only as identity evidence.
        final_max_c = float(passport["official_daily_max_c"])
        lower_c = float((row.get("exact_next") or {})["bucket_bounds"]["low"])
    except (KeyError, TypeError, ValueError):
        return DatasetResult("REJECTED", "LABEL_VALUE_OR_NEXT_BOUND_MISSING")
    known_at = passport.get("collected_at_utc")
    if parse_time(known_at) is None:
        return DatasetResult("REJECTED", "LABEL_KNOWN_TIME_MISSING")
    result = attach_outcome_label(
        row,
        next_reached=final_max_c >= lower_c,
        label_known_at_utc=str(known_at),
        label_source="official_weather_closeout:final_daily_max_crossed_next_lower_bound",
    )
    if result.row is not None:
        result.row["label_evidence"] = {
            "station": station,
            "market_date": market_date,
            "official_daily_max_c": final_max_c,
            "official_daily_max_market_unit": passport.get("official_daily_max_market_unit"),
            "market_temperature_unit": closeout_unit,
            "exact_next_lower_bound_c": lower_c,
            "closeout_passport_sha256": passport.get("passport_sha256"),
            "closeout_reason": passport.get("reason"),
            "feature_snapshot_mutated": False,
        }
    return result
