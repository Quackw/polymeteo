"""Coverage audit for the minimum causal Transition Trading V2 features."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping

from core.transition_dataset_v2 import SCHEMA, parse_time


REQUIRED_FEATURES = (
    "station", "city", "date", "season", "reached", "target_next",
    "local_time", "time_to_peak", "position_in_peak_window",
    "recent_temperature_sequence", "heating_velocity",
    "heating_acceleration", "time_since_last_high", "number_of_recent_highs",
    "cloud", "precipitation", "wind", "forecast_tmax", "forecast_range",
    "forecast_age", "forecast_minus_observed", "model_disagreement",
    "source_state", "source_latency", "source_freshness",
    "city_passport_features", "historical_plateau_context",
    "historical_reheat_context", "historical_reversal_context",
)

STRUCTURAL_PATHS = {
    "station": ("station",),
    "date": ("market_date",),
    "reached": ("reached_value",),
    "target_next": ("exact_next", "token_id"),
    "source_state": ("source_state",),
}

SNAPSHOT_ALIASES = {
    "source_latency": ("source_latency_seconds",),
}


def _nested(row: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    value: Any = row
    for part in path:
        if not isinstance(value, Mapping):
            return None
        value = value.get(part)
    return value


def audit_dataset_row(row: Mapping[str, Any]) -> dict[str, Any]:
    decision = parse_time(row.get("decision_at_utc"))
    snapshot = row.get("feature_snapshot")
    snapshot = snapshot if isinstance(snapshot, Mapping) else {}
    statuses: dict[str, dict[str, Any]] = {}
    for name in REQUIRED_FEATURES:
        if name in STRUCTURAL_PATHS:
            value = _nested(row, STRUCTURAL_PATHS[name])
            status = "PROVEN" if value is not None and value != "" else "MISSING"
            statuses[name] = {"status": status, "source": "row_identity"}
            continue
        aliases = (name,) + SNAPSHOT_ALIASES.get(name, ())
        candidates = [snapshot.get(alias) for alias in aliases if snapshot.get(alias)]
        if not candidates:
            statuses[name] = {"status": "MISSING", "source": None}
            continue
        feature = candidates[0] if isinstance(candidates[0], Mapping) else {}
        known = parse_time(feature.get("known_at_utc"))
        observed = parse_time(feature.get("observed_at_utc"))
        if decision is None or known is None or observed is None:
            status = "INVALID_CLOCK"
        elif observed > known:
            status = "INVALID_CLOCK"
        elif known > decision:
            status = "FUTURE"
        elif feature.get("evidence_grade") == "NO_EVIDENCE":
            status = "NO_EVIDENCE"
        elif feature.get("value") is None:
            status = "MISSING"
        else:
            status = "PROVEN"
        statuses[name] = {"status": status, "source": aliases[0]}
    counts = Counter(value["status"] for value in statuses.values())
    missing = [name for name, value in statuses.items() if value["status"] != "PROVEN"]
    return {
        "schema_version": "transition_feature_coverage_v2_row_v1",
        "dataset_row_id": row.get("dataset_row_id"),
        "station": row.get("station"),
        "market_date": row.get("market_date"),
        "dataset_schema_valid": row.get("schema_version") == SCHEMA,
        "required_feature_count": len(REQUIRED_FEATURES),
        "proven_feature_count": counts["PROVEN"],
        "coverage_ratio": round(counts["PROVEN"] / len(REQUIRED_FEATURES), 6),
        "model_ready": not missing and row.get("schema_version") == SCHEMA,
        "missing_or_invalid_features": missing,
        "feature_status": statuses,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
        },
    }


def summarize_coverage(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    audits = [audit_dataset_row(row) for row in rows]
    feature_counts = {
        name: Counter(audit["feature_status"][name]["status"] for audit in audits)
        for name in REQUIRED_FEATURES
    }
    return {
        "schema_version": "transition_feature_coverage_v2_summary_v1",
        "row_count": len(audits),
        "model_ready_row_count": sum(bool(audit["model_ready"]) for audit in audits),
        "feature_counts": {
            name: dict(sorted(counts.items())) for name, counts in feature_counts.items()
        },
        "rows": audits,
        "decision": "READY_FOR_BASELINE" if audits and all(
            audit["model_ready"] for audit in audits
        ) else "NOT_READY_FOR_MODEL",
        "decision_influence": False,
    }
