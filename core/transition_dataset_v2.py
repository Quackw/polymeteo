"""Causal reached-to-next dataset contract for Transition Trading V2.

The builder freezes only information known at ``decision_at_utc``.  Later
strict history and official closeout may label a frozen row, but can never be
inserted into its feature snapshot.  The module has no economic authority.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Iterable, Mapping

from core.transition_exact_next_semantics_v1 import exact_next_is_adjacent
from core.transition_market_interval_v1 import (
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
    bucket_identity_matches,
)


SCHEMA = "transition_trading_v2_dataset_row_v1"
VALID_SOURCE_STATES = frozenset({"ALIGNED", "FAST_LEADS", "STALE", "CONFLICT", "INVALID"})
ECONOMIC_SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "eligible_for_profit_proof": False,
}


def parse_time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def _finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DatasetResult:
    status: str
    reason_code: str
    row: dict[str, Any] | None = None


def freeze_feature_snapshot(
    features: Iterable[Mapping[str, Any]], *, decision_at: datetime,
) -> tuple[dict[str, Any] | None, str]:
    """Return an immutable feature map or a precise causal rejection."""
    frozen: dict[str, Any] = {}
    for feature in features:
        name = str(feature.get("name") or "")
        if not name or name in frozen:
            return None, "CAUSAL_FEATURE_NAME_INVALID_OR_DUPLICATE"
        observed = parse_time(feature.get("observed_at_utc"))
        known = parse_time(feature.get("known_at_utc"))
        if observed is None or known is None:
            return None, f"CAUSAL_FEATURE_TIME_MISSING:{name}"
        if observed > known:
            return None, f"CAUSAL_FEATURE_KNOWN_BEFORE_OBSERVED:{name}"
        if known > decision_at:
            return None, f"CAUSAL_FEATURE_FROM_FUTURE:{name}"
        frozen[name] = {
            "value": feature.get("value"),
            "observed_at_utc": observed.isoformat(),
            "known_at_utc": known.isoformat(),
            "provenance": feature.get("provenance"),
            "evidence_grade": feature.get("evidence_grade"),
        }
    return dict(sorted(frozen.items())), "CAUSAL_FEATURES_PROVEN"


def build_dataset_row(
    reached_event: Mapping[str, Any],
    *,
    exact_next: Mapping[str, Any],
    features: Iterable[Mapping[str, Any]],
    decision_at_utc: str,
    model_scope: str = "UNASSIGNED",
) -> DatasetResult:
    decision_at = parse_time(decision_at_utc)
    observed = parse_time(reached_event.get("observed_at_utc"))
    received = parse_time(reached_event.get("received_at_utc"))
    if decision_at is None or observed is None or received is None:
        return DatasetResult("REJECTED", "CAUSAL_REACHED_TIME_MISSING")
    if observed > received or received > decision_at:
        return DatasetResult("REJECTED", "CAUSAL_REACHED_CLOCK_INVALID")
    station = str(reached_event.get("station") or "").upper()
    market_date = str(reached_event.get("market_date") or "")
    generation = str(reached_event.get("generation_id") or "")
    event_id = str(reached_event.get("reached_event_id") or "")
    source_state = str(reached_event.get("source_state") or "")
    reached_value = _finite(reached_event.get("reached_value"))
    if not station or not market_date or not generation or not event_id or reached_value is None:
        return DatasetResult("REJECTED", "REACHED_IDENTITY_INCOMPLETE")
    if source_state not in VALID_SOURCE_STATES:
        return DatasetResult("REJECTED", "SOURCE_STATE_INVALID")
    if source_state in {"CONFLICT", "INVALID"}:
        return DatasetResult("REJECTED", f"SOURCE_{source_state}")
    token_id = str(exact_next.get("token_id") or "")
    bucket_label = str(exact_next.get("bucket_label") or "")
    if not token_id or not bucket_label:
        return DatasetResult("REJECTED", "TRANSITION_EXACT_NEXT_IDENTITY_INCOMPLETE")
    source_evidence = reached_event.get("source_evidence")
    source_evidence = source_evidence if isinstance(source_evidence, Mapping) else {}
    interval_semantics = (
        source_evidence.get("transition_identity_schema_version")
        == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
    )
    exact_next_ok = (
        bucket_identity_matches(source_evidence.get("target_bucket"), exact_next)
        if interval_semantics
        else exact_next_is_adjacent(reached_value, exact_next)
    )
    if not exact_next_ok:
        return DatasetResult("REJECTED", "TRANSITION_EXACT_NEXT_NOT_ADJACENT")
    snapshot, reason = freeze_feature_snapshot(features, decision_at=decision_at)
    if snapshot is None:
        return DatasetResult("REJECTED", reason)
    identity = {
        "station": station,
        "market_date": market_date,
        "generation_id": generation,
        "reached_event_id": event_id,
        "exact_next_token_id": token_id,
    }
    row = {
        "schema_version": SCHEMA,
        "dataset_row_id": _digest(identity),
        **identity,
        "timezone": reached_event.get("timezone"),
        "market_units": reached_event.get("market_units"),
        "reached_value": reached_value,
        "previous_reached_value": _finite(reached_event.get("previous_reached_value")),
        "source_state": source_state,
        "source_evidence": reached_event.get("source_evidence"),
        "observed_at_utc": observed.isoformat(),
        "received_at_utc": received.isoformat(),
        "decision_at_utc": decision_at.isoformat(),
        "exact_next": {
            "bucket_label": bucket_label,
            "bucket_native_value": exact_next.get("bucket_native_value"),
            "token_id": token_id,
            "market_id": exact_next.get("market_id"),
            "condition_id": exact_next.get("condition_id"),
            "side": exact_next.get("side"),
            "bucket_bounds": exact_next.get("bucket_bounds"),
        },
        "feature_snapshot": snapshot,
        "model_scope": model_scope,
        "target_next_reached": None,
        "label_known_at_utc": None,
        "label_source": None,
        "status": "FROZEN_PENDING_LABEL",
        "safety": dict(ECONOMIC_SAFETY),
    }
    return DatasetResult("FROZEN_PENDING_LABEL", "CAUSAL_ROW_FROZEN", row)


def attach_outcome_label(
    row: Mapping[str, Any], *, next_reached: bool, label_known_at_utc: str,
    label_source: str,
) -> DatasetResult:
    """Attach a later outcome without mutating the frozen feature snapshot."""
    if row.get("schema_version") != SCHEMA:
        return DatasetResult("REJECTED", "SYSTEM_DATASET_SCHEMA_MISMATCH")
    decision = parse_time(row.get("decision_at_utc"))
    known = parse_time(label_known_at_utc)
    if decision is None or known is None or known <= decision:
        return DatasetResult("REJECTED", "CAUSAL_LABEL_NOT_AFTER_DECISION")
    labelled = dict(row)
    labelled["feature_snapshot"] = dict(row.get("feature_snapshot") or {})
    labelled["target_next_reached"] = bool(next_reached)
    labelled["label_known_at_utc"] = known.isoformat()
    labelled["label_source"] = str(label_source or "")
    labelled["status"] = "LABELLED"
    labelled["label_receipt_id"] = _digest({
        "dataset_row_id": row.get("dataset_row_id"),
        "target_next_reached": bool(next_reached),
        "known_at": known.isoformat(),
        "source": label_source,
    })
    return DatasetResult("LABELLED", "OUTCOME_LABEL_ATTACHED", labelled)


def validate_training_cutoff(rows: Iterable[Mapping[str, Any]], *, cutoff_utc: str) -> None:
    cutoff = parse_time(cutoff_utc)
    if cutoff is None:
        raise ValueError("CAUSAL_TRAINING_CUTOFF_INVALID")
    for row in rows:
        label_known = parse_time(row.get("label_known_at_utc"))
        if row.get("status") != "LABELLED" or label_known is None:
            raise ValueError("CAUSAL_TRAINING_ROW_UNLABELLED")
        if label_known >= cutoff:
            raise ValueError("CAUSAL_TRAINING_LABEL_AT_OR_AFTER_CUTOFF")
