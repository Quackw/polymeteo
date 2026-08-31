"""Read-only bridge from frozen reached evidence to both Transition V2 shadows.

This module has no execution, owner, sizing, TP, Telegram, risk, or order
imports.  Every source bundle produces one deterministic receipt: either two
probabilities calculated from the same immutable dataset row, or one explicit
rejection reason.  Receipt failures are diagnostic and fail open with respect
to the existing paper lifecycle.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Iterable, Mapping

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from core.transition_dataset_v2 import parse_time
from core.transition_historical_context_v2 import context_for_row
from core.transition_shadow_model_registry_v1 import validate_registry
from core.transition_shadow_probability_v1 import (
    score_cold_start_research, score_registered_shadows,
)
from core.transition_pnext_feature_vector_v1 import missing_required_features


SCHEMA = "transition_shadow_observation_v1"
PROFILES_SCHEMA = "transition_frozen_history_profiles_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "economic_eligible": False,
    "fail_open_for_paper_entry": True,
    "paper_entry_allowed": False,
    "owner_creation_allowed": False,
    "bucket_selection_allowed": False,
    "sizing_allowed": False,
    "tp_allowed": False,
    "live_trading_enabled": False,
    "real_orders_enabled": False,
    "production_risk_enabled": False,
    "telegram_decision_influence": False,
}


def canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def validate_frozen_profiles(
    artifact: Mapping[str, Any], registry: Mapping[str, Any]
) -> None:
    validate_registry(registry)
    if artifact.get("schema_version") != PROFILES_SCHEMA:
        raise ValueError("FROZEN_HISTORY_PROFILES_SCHEMA_MISMATCH")
    boundary = parse_time(registry.get("shadow_activation_boundary_utc"))
    frozen_at = parse_time(artifact.get("frozen_at_utc"))
    if boundary is None or frozen_at != boundary:
        raise ValueError("FROZEN_HISTORY_PROFILES_BOUNDARY_MISMATCH")
    sources = artifact.get("dataset_sources") or {}
    registry_sources = registry.get("dataset_sources") or {}
    if sources.get("labelled_sha256") != registry_sources.get("labelled_sha256"):
        raise ValueError("FROZEN_HISTORY_PROFILES_SOURCE_MISMATCH")
    safety = artifact.get("safety") or {}
    if (
        safety.get("paper_only") is not True
        or safety.get("shadow_only") is not True
        or safety.get("decision_influence") is not False
        or safety.get("economic_eligible") is not False
    ):
        raise ValueError("FROZEN_HISTORY_PROFILES_SAFETY_INVALID")
    profiles = artifact.get("daily_profiles")
    if not isinstance(profiles, list):
        raise ValueError("FROZEN_HISTORY_PROFILES_MISSING")
    for profile in profiles:
        known = parse_time((profile or {}).get("known_at_utc"))
        if known is None or known >= boundary:
            raise ValueError("FROZEN_HISTORY_PROFILE_CLOCK_INVALID")


def _identity(
    bundle: Mapping[str, Any], registry: Mapping[str, Any]
) -> dict[str, Any]:
    request = bundle.get("request") or {}
    return {
        "source_request_id": request.get("request_id"),
        "transition_event_id": request.get("transition_event_id"),
        "source_event_id": request.get("source_event_id"),
        "source_bundle_sha256": sha256_json(bundle),
        "registry_boundary_utc": registry.get("shadow_activation_boundary_utc"),
        "observer_schema": SCHEMA,
    }


def _receipt(
    *, identity: Mapping[str, Any], bundle: Mapping[str, Any],
    status: str, reason_code: str, recorded_at_utc: str,
    dataset_row: Mapping[str, Any] | None = None,
    historical_context: Mapping[str, Any] | None = None,
    probability_outputs: Iterable[Mapping[str, Any]] = (),
    feature_diagnostics: Mapping[str, Any] | None = None,
    cold_start_probability_outputs: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    request = bundle.get("request") or {}
    row = dataset_row or {}
    adapter_evidence = row.get("adapter_evidence") or {}
    outputs = [dict(output) for output in probability_outputs]
    cold_start_outputs = [dict(output) for output in cold_start_probability_outputs]
    receipt_id = hashlib.sha256(canonical(identity).encode("utf-8")).hexdigest()
    generation = adapter_evidence.get("capture_generation_id") or row.get("generation_id")
    reached_event_id = row.get("reached_event_id") or request.get("request_id")
    atomic_capture_id = sha256_json({
        "reached_event_id": reached_event_id,
        "capture_generation_id": generation,
        "source_bundle_sha256": identity["source_bundle_sha256"],
    }) if reached_event_id and generation else None
    return {
        "schema_version": SCHEMA,
        "shadow_observation_id": receipt_id,
        "observer_recorded_at_utc": recorded_at_utc,
        "status": status,
        "reason_code": reason_code,
        "source_request_id": request.get("request_id"),
        "transition_event_id": request.get("transition_event_id"),
        "source_event_id": request.get("source_event_id"),
        "source_bundle_sha256": identity["source_bundle_sha256"],
        "reached_event_id": reached_event_id,
        "capture_generation_id": generation,
        "atomic_capture_id": atomic_capture_id,
        "transition_evaluation_id": receipt_id,
        "station": row.get("station") or request.get("station"),
        "market_date": row.get("market_date") or request.get("local_date"),
        "dataset_row_id": row.get("dataset_row_id"),
        "decision_at_utc": row.get("decision_at_utc"),
        "reached_value": row.get("reached_value"),
        "target_temperature": request.get("target_temperature"),
        "exact_next": row.get("exact_next"),
        "historical_context_status": (historical_context or {}).get("status"),
        "historical_context_latest_known_at_utc": (
            historical_context or {}
        ).get("latest_history_known_at_utc"),
        "same_immutable_snapshot": len(outputs) == 2 and len({
            output.get("dataset_row_id") for output in outputs
        }) == 1,
        "probability_outputs": outputs,
        "probability_output_count": len(outputs),
        "model_roles": sorted(
            str(output.get("model_role")) for output in outputs
        ),
        "feature_diagnostics": dict(feature_diagnostics or {}),
        "cold_start_status": (
            "RESEARCH_ESTIMATE_AVAILABLE" if cold_start_outputs
            else "NOT_APPLICABLE"
        ),
        "cold_start_probability_output_count": len(cold_start_outputs),
        "cold_start_probability_outputs": cold_start_outputs,
        "safety": dict(SAFETY),
    }


def observe_bundle(
    registry: Mapping[str, Any],
    frozen_profiles: Mapping[str, Any],
    bundle: Mapping[str, Any],
    *,
    recorded_at_utc: str | None = None,
) -> dict[str, Any]:
    """Return one visible, deterministic-status receipt for one source bundle."""

    validate_frozen_profiles(frozen_profiles, registry)
    recorded = recorded_at_utc or datetime.now(timezone.utc).isoformat()
    if parse_time(recorded) is None:
        raise ValueError("SHADOW_OBSERVER_RECORDED_CLOCK_INVALID")
    identity = _identity(bundle, registry)
    adapted = adapt_station_max_jump_bundle(bundle)
    if adapted.row is None:
        return _receipt(
            identity=identity,
            bundle=bundle,
            status="REJECTED",
            reason_code=adapted.reason_code,
            recorded_at_utc=recorded,
        )
    row = adapted.row
    context = context_for_row(row, frozen_profiles["daily_profiles"])
    try:
        outputs = score_registered_shadows(registry, row, context)
    except ValueError as error:
        reason = str(error)
        diagnostics = None
        if reason == "SHADOW_PROBABILITY_FEATURES_INCOMPLETE":
            station = str(row.get("station") or "")
            diagnostics = {
                "missing_required_features": missing_required_features(row, context),
                "historical_context_status": context.get("status"),
                "historical_prior_day_count": context.get("prior_day_count"),
                "station_in_frozen_history_profiles": any(
                    str((profile or {}).get("station") or "") == station
                    for profile in frozen_profiles["daily_profiles"]
                ),
                "defaults_inserted": False,
                "late_history_used": False,
            }
        cold_start_outputs = []
        if diagnostics and set(diagnostics["missing_required_features"]) <= {
            "historical_plateau_context.rate",
            "historical_reheat_context.rate",
            "historical_reversal_context.rate",
        }:
            try:
                cold_start_outputs = score_cold_start_research(
                    registry, row, context,
                )
            except ValueError as cold_start_error:
                diagnostics["cold_start_reason_code"] = str(cold_start_error)
        return _receipt(
            identity=identity,
            bundle=bundle,
            status="REJECTED",
            reason_code=reason,
            recorded_at_utc=recorded,
            dataset_row=row,
            historical_context=context,
            feature_diagnostics=diagnostics,
            cold_start_probability_outputs=cold_start_outputs,
        )
    if (
        len(outputs) != 2
        or {output.get("model_role") for output in outputs}
        != {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}
        or len({output.get("dataset_row_id") for output in outputs}) != 1
    ):
        return _receipt(
            identity=identity,
            bundle=bundle,
            status="REJECTED",
            reason_code="SHADOW_OBSERVER_COMPARABILITY_INVALID",
            recorded_at_utc=recorded,
            dataset_row=row,
            historical_context=context,
        )
    return _receipt(
        identity=identity,
        bundle=bundle,
        status="SCORED",
        reason_code="TWO_COMPARABLE_SHADOW_OUTPUTS",
        recorded_at_utc=recorded,
        dataset_row=row,
        historical_context=context,
        probability_outputs=outputs,
    )
