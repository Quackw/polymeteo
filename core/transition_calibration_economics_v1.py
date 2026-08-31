"""Non-economic eligibility and hold-to-settlement research records V1.

These records are counterfactual research artifacts.  They deliberately do
not import or mutate owners, positions, portfolios, orders, sizing, TP or risk.
Eligibility is frozen before outcome evidence is accepted.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Any, Mapping

from core.transition_dataset_v2 import parse_time


ELIGIBILITY_SCHEMA = "transition_edge_research_eligibility_v1"
ECONOMICS_SCHEMA = "transition_hold_shadow_economics_v1"
SAFETY = {
    "shadow_only": True,
    "economic_authority": False,
    "paper_entry_allowed": False,
    "position_creation_allowed": False,
    "owner_creation_allowed": False,
    "order_path_allowed": False,
    "portfolio_mutation_allowed": False,
    "risk_mutation_allowed": False,
}


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def freeze_edge_eligibility(edge: Mapping[str, Any]) -> dict[str, Any]:
    """Freeze raw/calibrated research cohorts before the outcome is known."""

    identity = {
        "edge_observation_id": edge.get("observation_id"),
        "probability_observation_id": edge.get("probability_observation_id"),
        "station": edge.get("station"),
        "station_local_date": edge.get("station_local_date"),
        "generation_id": edge.get("generation_id"),
        "target_token_id": edge.get("target_token_id"),
        "edge_contract_version": edge.get("contract_version"),
    }
    record_id = _digest({"schema": ELIGIBILITY_SCHEMA, **identity})
    base = {
        "schema_version": ELIGIBILITY_SCHEMA,
        "eligibility_id": record_id,
        **identity,
        "economic_action": "NONE",
        "safety": dict(SAFETY),
    }
    if edge.get("status") != "ACCEPTED":
        return {**base, "status": "REJECTED", "reason_code": "EDGE_NOT_CAUSAL_EXECUTABLE"}
    market = edge.get("market") if isinstance(edge.get("market"), Mapping) else {}
    execution = edge.get("execution") if isinstance(edge.get("execution"), Mapping) else {}
    earliest = parse_time(market.get("book_received_at"))
    quantity = _decimal(execution.get("filled_quantity"))
    gross_cost = _decimal(execution.get("gross_cost"))
    if earliest is None or quantity is None or quantity <= 0 or gross_cost is None or gross_cost <= 0:
        return {**base, "status": "INVALID", "reason_code": "EXECUTION_RECORD_INCOMPLETE"}
    raw = edge.get("raw_edge") if isinstance(edge.get("raw_edge"), Mapping) else {}
    lines: dict[str, dict[str, Any]] = {}
    for role in ("FULL_CONTROL", "SIMPLIFIED_SHADOW"):
        value = _decimal(raw.get(role))
        if value is None:
            return {**base, "status": "INVALID", "reason_code": "RAW_EDGE_INVALID"}
        lines[role] = {
            "cohort": "RAW_POSITIVE_EDGE",
            "raw_edge": str(value),
            "eligible": value > 0,
            "eligibility_reason": "RAW_EDGE_POSITIVE" if value > 0 else "RAW_EDGE_NOT_POSITIVE",
        }
    calibrated_lines_status = (
        "NOT_ELIGIBLE_NET_COST_UNKNOWN"
        if edge.get("net_edge_status") != "AVAILABLE"
        else "NOT_IMPLEMENTED_WITHOUT_CALIBRATED_NET_EDGE"
    )
    frozen = {
        **base,
        "status": "FROZEN",
        "reason_code": "PRE_OUTCOME_RESEARCH_ELIGIBILITY_FROZEN",
        "earliest_shadow_execution_at_utc": earliest.isoformat(),
        "research_quantity_shares": str(quantity),
        "gross_cost": str(gross_cost),
        "execution": dict(execution),
        "raw_lines": lines,
        "calibrated_positive_edge_status": calibrated_lines_status,
        "fee_status": edge.get("fee_status"),
        "net_edge_status": edge.get("net_edge_status"),
    }
    frozen["frozen_input_sha256"] = _digest({
        "identity": identity,
        "earliest_shadow_execution_at_utc": frozen["earliest_shadow_execution_at_utc"],
        "research_quantity_shares": frozen["research_quantity_shares"],
        "gross_cost": frozen["gross_cost"],
        "raw_lines": lines,
        "fee_status": frozen["fee_status"],
        "net_edge_status": frozen["net_edge_status"],
    })
    return frozen


def settle_hold_shadow(
    eligibility: Mapping[str, Any], official_outcome: Mapping[str, Any],
) -> dict[str, Any]:
    """Attach a later official outcome without changing frozen eligibility."""

    identity = {
        "eligibility_id": eligibility.get("eligibility_id"),
        "target_token_id": eligibility.get("target_token_id"),
        "station": eligibility.get("station"),
        "station_local_date": eligibility.get("station_local_date"),
    }
    economics_id = _digest({"schema": ECONOMICS_SCHEMA, **identity})
    base = {
        "schema_version": ECONOMICS_SCHEMA,
        "economics_id": economics_id,
        **identity,
        "economic_action": "NONE",
        "safety": dict(SAFETY),
    }
    if eligibility.get("status") != "FROZEN":
        return {**base, "status": "REJECTED", "reason_code": "ELIGIBILITY_NOT_FROZEN"}
    if official_outcome.get("status") != "PROVEN":
        return {**base, "status": "WAITING", "reason_code": "OFFICIAL_OUTCOME_NOT_PROVEN"}
    if str(official_outcome.get("token_id") or "") != str(eligibility.get("target_token_id") or ""):
        return {**base, "status": "INVALID", "reason_code": "OUTCOME_TOKEN_MISMATCH"}
    earliest = parse_time(eligibility.get("earliest_shadow_execution_at_utc"))
    known = parse_time(official_outcome.get("outcome_known_at_utc"))
    if earliest is None or known is None or known <= earliest:
        return {**base, "status": "INVALID", "reason_code": "OUTCOME_CLOCK_INVALID"}
    won = official_outcome.get("target_won")
    if not isinstance(won, bool):
        return {**base, "status": "INVALID", "reason_code": "OUTCOME_VALUE_INVALID"}
    quantity = _decimal(eligibility.get("research_quantity_shares"))
    gross_cost = _decimal(eligibility.get("gross_cost"))
    if quantity is None or gross_cost is None:
        return {**base, "status": "INVALID", "reason_code": "FROZEN_MONEY_INVALID"}
    payout = quantity if won else Decimal("0")
    lines = {}
    for role, line in (eligibility.get("raw_lines") or {}).items():
        eligible = line.get("eligible") is True
        lines[role] = {
            "cohort": "RAW_POSITIVE_EDGE",
            "hypothetical_entry": eligible,
            "gross_cost": str(gross_cost) if eligible else None,
            "gross_proceeds": str(payout) if eligible else None,
            "gross_pnl": str(payout - gross_cost) if eligible else None,
            "net_pnl_status": (
                "NET_ECONOMICS_UNKNOWN" if eligible and eligibility.get("fee_status") != "PROVEN"
                else "NOT_APPLICABLE" if not eligible else "AWAITING_PROVEN_FEE_ADAPTER"
            ),
        }
    return {
        **base,
        "status": "SETTLED_SHADOW",
        "reason_code": "OFFICIAL_HOLD_SHADOW_CALCULATED",
        "outcome_known_at_utc": known.isoformat(),
        "target_won": won,
        "official_outcome_source": official_outcome.get("source"),
        "raw_lines": lines,
        "calibrated_positive_edge_status": eligibility.get("calibrated_positive_edge_status"),
        "eligibility_frozen_input_sha256": eligibility.get("frozen_input_sha256"),
    }
