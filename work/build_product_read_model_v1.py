#!/usr/bin/env python3
"""Build the single read-only product boundary for Polymeteo consumers."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = "polymeteo_product_read_model_contract_v1"
REPORT_SCHEMA = "polymeteo_product_read_model_v1"
LIFECYCLE_SCHEMA = "unified_opportunity_lifecycle_report_v2"
CONFLICT_GATE_SCHEMA = "paper_exposure_conflict_gate_report_v1"


def read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid required JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_object(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("product read model contract identity mismatch")
    evidence = contract.get("evidence") or {}
    consumers = contract.get("consumers") or {}
    safety = contract.get("safety") or {}
    if evidence.get("overlapping_strategy_totals_forbidden") is not True:
        raise ValueError("overlapping strategy totals must be forbidden")
    if evidence.get("official_tp_and_open_mark_must_remain_separate") is not True:
        raise ValueError("economic result lanes must remain separate")
    if any(consumers.get(key) is not False for key in ("may_place_orders", "may_change_risk", "may_promote_model")):
        raise ValueError("product consumers must be read-only")
    if safety.get("orders_sent") is not False or safety.get("live_changed") is not False:
        raise ValueError("unsafe product contract")
    boundary = contract.get("execution_boundary") or {}
    if any(boundary.get(key) is not True for key in (
        "paper_exposure_conflict_gate_required", "one_station_day_owner_required",
        "replacement_requires_canonical_lifecycle",
    )):
        raise ValueError("paper exposure conflict gate must be mandatory")
    return contract, digest(contract)


def evidence_status(lifecycle: Mapping[str, Any], contract: Mapping[str, Any]) -> tuple[str, list[str]]:
    reasons: list[str] = []
    official = lifecycle.get("official_settlement") or {}
    closed = int(number(official.get("closed")) or 0)
    minimum = int(contract["evidence"]["minimum_independent_official_closes"])
    if closed < minimum:
        reasons.append(f"independent_official_closes_{closed}_of_{minimum}")
    if lifecycle.get("profit_proven") is not True:
        reasons.append("canonical_lifecycle_profit_not_proven")
    # The lifecycle must eventually publish this statistic before promotion.
    without_largest = number(official.get("pnl_without_largest_winner_usd"))
    if contract["evidence"]["require_positive_result_without_largest_winner"] and (
        without_largest is None or without_largest <= 0
    ):
        reasons.append("positive_result_without_largest_winner_not_proven")
    return ("PROVEN" if not reasons else "NO_EVIDENCE"), reasons


def build_report(
    contract: Mapping[str, Any], contract_sha256: str, lifecycle: Mapping[str, Any],
    runtime_identity: Mapping[str, Any], runtime_topology: Mapping[str, Any],
    conflict_gate: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    if lifecycle.get("schema_version") != LIFECYCLE_SCHEMA:
        raise ValueError("canonical lifecycle schema mismatch")
    if lifecycle.get("safety") != contract.get("safety"):
        raise ValueError("canonical lifecycle safety mismatch")
    if conflict_gate.get("schema_version") != CONFLICT_GATE_SCHEMA:
        raise ValueError("paper exposure conflict gate schema mismatch")
    if conflict_gate.get("boundary_status") != "PROVEN":
        raise ValueError("paper exposure conflict gate coverage is not proven")
    if conflict_gate.get("safety") != contract.get("safety"):
        raise ValueError("paper exposure conflict gate safety mismatch")
    status, reasons = evidence_status(lifecycle, contract)
    identity_status = str(runtime_identity.get("status") or "NO_EVIDENCE")
    topology_status = str(runtime_topology.get("status") or "NO_EVIDENCE")
    system_status = "PROVEN" if identity_status == "PROVEN" and topology_status == "PROVEN" else "PARTIAL"
    official = dict(lifecycle.get("official_settlement") or {})
    paper_tp = dict(lifecycle.get("realized_paper_tp") or {})
    open_mark = dict(lifecycle.get("open_mark") or {})
    return {
        "schema_version": REPORT_SCHEMA,
        "contract_id": contract["contract_id"],
        "contract_sha256": contract_sha256,
        "generated_at_utc": reference.astimezone(timezone.utc).isoformat(),
        "system": {
            "status": system_status,
            "runtime_identity": identity_status,
            "runtime_topology": topology_status,
            "live_trading": "DISABLED",
            "orders": "DISABLED",
            "risk_mutation": "DISABLED",
            "telegram_outbound": "DISABLED"
        },
        "strategy": {
            "canonical_owner": lifecycle.get("cohort_id"),
            "activation_boundary_utc": lifecycle.get("activation_boundary_utc"),
            "economic_events": lifecycle.get("economic_events", 0),
            "open_positions": lifecycle.get("open_positions", 0),
            "accepted_receipts": lifecycle.get("accepted_receipts", 0),
            "positions": list(lifecycle.get("positions") or []),
            "last_diagnostics": lifecycle.get("last_diagnostics")
        },
        "execution_boundary": {
            "paper_exposure_conflict_gate": "PROVEN",
            "activation_boundary_utc": conflict_gate.get("activation_boundary_utc"),
            "active_event_owners": conflict_gate.get("active_event_owners", 0),
            "post_boundary_decision_counts": dict(conflict_gate.get("post_boundary_decision_counts") or {}),
            "opposite_side_and_duplicate_exposure_blocked": True,
            "replacement_requires_canonical_lifecycle": True
        },
        "results": {
            "official_settlement": official,
            "realized_paper_tp": {**paper_tp, "excluded_from_official_total": True},
            "open_mark": {**open_mark, "excluded_from_official_and_tp_totals": True},
            "combined_cross_strategy_pnl": None,
            "combined_cross_strategy_pnl_forbidden": True
        },
        "profit_evidence": {"status": status, "reasons": reasons, "profit_proven": status == "PROVEN"},
        "consumers": dict(contract["consumers"]),
        "safety": dict(contract["safety"])
    }


def atomic_write(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/product_read_model_v1.json")
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/product_read_model_v1/latest.json")
    args = parser.parse_args()
    contract, contract_sha = load_contract(args.contract)
    sources = contract["sources"]
    report = build_report(
        contract, contract_sha,
        read_object(args.project_root / sources["canonical_lifecycle"]),
        read_object(args.project_root / sources["runtime_identity"]),
        read_object(args.project_root / sources["runtime_topology"]),
        read_object(args.project_root / sources["paper_exposure_conflict_gate"]),
        reference=datetime.now(timezone.utc),
    )
    atomic_write(args.output, report)
    print(canonical({"status": report["system"]["status"], "profit_evidence": report["profit_evidence"]["status"], **report["safety"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
