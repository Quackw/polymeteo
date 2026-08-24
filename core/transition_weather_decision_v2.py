"""Immutable, non-economic Weather Decision Object for Transition V2 shadows."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping


SCHEMA = "transition_weather_decision_v2_v1"
ALLOWED_SOURCE_STATES = {"ALIGNED", "FAST_LEADS"}


def _finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def build_observed_heating_receipt(row: Mapping[str, Any]) -> dict[str, Any]:
    """Prove heating from the immutable reached transition, never a forecast.

    A station-max-jump row already freezes the physical transition from the
    previous running maximum to the newly observed maximum.  This receipt
    verifies that both values and their provenance survived into the same
    causal row/generation.  It does not infer heating from local time, a model
    forecast, price, or a later weather observation.
    """

    previous = _finite(row.get("previous_reached_value"))
    reached = _finite(row.get("reached_value"))
    snapshot = row.get("feature_snapshot") or {}
    previous_feature = snapshot.get("operational_previous_max_native") or {}
    reached_feature = snapshot.get("operational_reached_native") or {}
    if previous is None or reached is None or reached <= previous:
        raise ValueError("WEATHER_DECISION_OBSERVED_HEATING_TRANSITION_INVALID")
    if (
        previous_feature.get("evidence_grade") != "PROVEN"
        or reached_feature.get("evidence_grade") != "PROVEN"
        or _finite(previous_feature.get("value")) != previous
        or _finite(reached_feature.get("value")) != reached
        or not row.get("generation_id")
        or not row.get("reached_event_id")
    ):
        raise ValueError("WEATHER_DECISION_OBSERVED_HEATING_EVIDENCE_INCOMPLETE")
    return {
        "status": "PROVEN",
        "reason_code": "OBSERVED_RUNNING_MAX_ADVANCE_PROVEN",
        "heating_state": "HEATING_CONFIRMED",
        "previous_reached_value": previous,
        "reached_value": reached,
        "generation_id": row["generation_id"],
        "reached_event_id": row["reached_event_id"],
        "dataset_row_id": row["dataset_row_id"],
        "observed_at_utc": row.get("observed_at_utc"),
        "decision_at_utc": row["decision_at_utc"],
        "evidence_provenance": [
            previous_feature.get("provenance"),
            reached_feature.get("provenance"),
        ],
        "derived_from_clock_or_forecast_only": False,
        "decision_influence": False,
    }


def build_shadow_weather_decision(
    row: Mapping[str, Any], probability: Mapping[str, Any], *, heating_state: str,
) -> dict[str, Any]:
    if probability.get("schema_version") != "transition_shadow_probability_output_v1":
        raise ValueError("WEATHER_DECISION_PROBABILITY_SCHEMA_INVALID")
    if probability.get("status") != "SHADOW_PROBABILITY_ONLY":
        raise ValueError("WEATHER_DECISION_PROBABILITY_STATUS_INVALID")
    if probability.get("dataset_row_id") != row.get("dataset_row_id"):
        raise ValueError("WEATHER_DECISION_CAUSAL_ROW_MISMATCH")
    for name in ("station", "market_date", "decision_at_utc"):
        if probability.get(name) != row.get(name):
            raise ValueError(f"WEATHER_DECISION_IDENTITY_MISMATCH:{name}")
    if probability.get("exact_next") != row.get("exact_next"):
        raise ValueError("WEATHER_DECISION_EXACT_NEXT_MISMATCH")
    if row.get("source_state") not in ALLOWED_SOURCE_STATES:
        raise ValueError("WEATHER_DECISION_SOURCE_NOT_ACTIONABLE")
    if heating_state != "HEATING_CONFIRMED":
        raise ValueError("WEATHER_DECISION_HEATING_NOT_CONFIRMED")
    if not row.get("generation_id") or not row.get("reached_event_id"):
        raise ValueError("WEATHER_DECISION_REACHED_IDENTITY_INCOMPLETE")
    exact_next = row.get("exact_next") or {}
    if not exact_next.get("token_id") or not exact_next.get("bucket_label"):
        raise ValueError("WEATHER_DECISION_EXACT_NEXT_IDENTITY_INCOMPLETE")
    heating_receipt = build_observed_heating_receipt(row)
    identity = {
        "dataset_row_id": row["dataset_row_id"],
        "generation_id": row["generation_id"],
        "probability_output_id": probability["probability_output_id"],
        "exact_next_token_id": exact_next["token_id"],
    }
    weather_decision_id = hashlib.sha256(json.dumps(
        identity, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    snapshot_hash = hashlib.sha256(json.dumps(
        row.get("feature_snapshot") or {}, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    return {
        "schema_version": SCHEMA,
        "weather_decision_id": weather_decision_id,
        "probability_output_id": probability["probability_output_id"],
        "generation_id": row["generation_id"],
        "reached_event_id": row["reached_event_id"],
        "dataset_row_id": row["dataset_row_id"],
        "station": row["station"],
        "market_date": row["market_date"],
        "reached": row["reached_value"],
        "exact_next": dict(exact_next),
        "p_next_raw": probability["transition_probability_raw"],
        "p_next_calibrated_candidate": probability["calibrated_p_next"],
        "continuation_class": "UNASSIGNED_UNTIL_PROBABILITY_BANDS_PROVEN",
        "observed_at_utc": row.get("observed_at_utc"),
        "decision_at_utc": row["decision_at_utc"],
        "source_state": row["source_state"],
        "heating_state": heating_state,
        "heating_evidence_receipt": heating_receipt,
        "feature_snapshot_sha256": snapshot_hash,
        "model_version": probability["model_version"],
        "feature_schema_version": probability["feature_schema_version"],
        "calibration_version": probability["calibration_version"],
        "evidence_grade": "PARTIAL_FORWARD_UNVALIDATED",
        "status": "SHADOW_WEATHER_DECISION_ONLY",
        "price_used_for_selection": False,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "economic_eligible": False,
            "owner_creation_allowed": False,
            "paper_entry_allowed": False,
        },
    }
