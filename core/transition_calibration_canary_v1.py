"""Natural canary lifecycle for read-only Calibration/Edge V1."""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from core.transition_dataset_v2 import parse_time


SAFETY_ZERO_KEYS = (
    "live_orders", "new_canonical_paper_positions", "owner_mutations",
    "canonical_portfolio_mutations", "risk_mutations",
)


def build_canary_readiness(
    events: Iterable[Mapping[str, Any]], *, activation_boundary_utc: str | None,
) -> dict[str, Any]:
    boundary = parse_time(activation_boundary_utc)
    base = {
        "schema_version": "transition_calibration_edge_canary_state_v1",
        "activation_boundary_utc": boundary.isoformat() if boundary else None,
        "economic_action": "NONE",
        "safety": {
            "shadow_only": True, "economic_authority": False,
            "paper_entry_allowed": False, "order_path_allowed": False,
        },
    }
    if boundary is None:
        return {
            **base, "status": "NOT_STARTED", "reason_code": "READ_ONLY_DEPLOYMENT_BOUNDARY_MISSING",
            "canary_1": {"status": "NOT_STARTED"},
            "canary_2": {"status": "NOT_STARTED"},
        }
    accepted = []
    failures = []
    pending = []
    for raw in events:
        row = dict(raw)
        observed = parse_time(row.get("edge_observed_at_utc"))
        decision = parse_time(row.get("decision_at_utc"))
        if observed is None or observed < boundary or decision is None or decision < boundary:
            continue
        if row.get("event_kind") != "NATURAL_FORWARD":
            continue
        zero = row.get("mutation_counters") if isinstance(row.get("mutation_counters"), Mapping) else {}
        mutations_clean = all(zero.get(key) == 0 for key in SAFETY_ZERO_KEYS)
        waiting = row.get("edge_status") == "WAITING" or row.get("latency_status") == "WAITING"
        valid = (
            row.get("edge_status") == "ACCEPTED"
            and row.get("latency_status") == "ACCEPTED"
            and row.get("economic_action") == "NONE"
            and mutations_clean
        )
        record = {
            "station": row.get("station"),
            "station_local_date": row.get("station_local_date"),
            "edge_observation_id": row.get("edge_observation_id"),
            "decision_at_utc": decision.isoformat(),
            "edge_observed_at_utc": observed.isoformat(),
            "status": "VALIDATED" if valid else ("WAITING_EVIDENCE" if waiting else "FAILED"),
            "mutation_counters": dict(zero),
        }
        (accepted if valid else (pending if waiting else failures)).append(record)
    accepted.sort(key=lambda value: value["edge_observed_at_utc"])
    independent = []
    seen_days = set()
    for row in accepted:
        key = (row["station"], row["station_local_date"])
        if key in seen_days:
            continue
        seen_days.add(key)
        independent.append(row)
    canary_1 = independent[0] if independent else {"status": "WAITING_NATURAL_EVENT"}
    canary_2 = independent[1] if len(independent) > 1 else {"status": "WAITING_NATURAL_EVENT"}
    return {
        **base,
        "status": "VALIDATED" if len(independent) >= 2 else "WAITING_NATURAL_EVENT",
        "reason_code": (
            "TWO_INDEPENDENT_NATURAL_CANARIES_VALIDATED"
            if len(independent) >= 2 else "SECOND_INDEPENDENT_NATURAL_CANARY_MISSING"
        ),
        "canary_1": canary_1,
        "canary_2": canary_2,
        "failed_natural_events": failures,
        "pending_natural_events": pending,
        "validated_independent_station_days": len(independent),
    }
