#!/usr/bin/env python3
"""Assign one forward paper exposure owner per station-day and retain conflicts."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = "paper_exposure_conflict_gate_contract_v1"
STATE_SCHEMA = "paper_exposure_conflict_gate_state_v1"
REPORT_SCHEMA = "paper_exposure_conflict_gate_report_v1"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "monetary_permission": False, "orders_sent": False, "telegram_sent": False,
    "live_changed": False, "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(f"{path.name}.incoming.{os.getpid()}")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("safety") != SAFETY:
        raise ValueError("paper exposure conflict gate contract mismatch")
    if value.get("owner_identity") != "station|local_date":
        raise ValueError("paper exposure owner identity mismatch")
    if value.get("opposite_side_policy") != "BLOCKED_CONFLICT_SHADOW_ONLY":
        raise ValueError("opposite-side policy must fail closed")
    return value, digest(value)


def _open(status: Any) -> bool:
    return str(status or "").upper() in {"OPEN", "OPEN_DEPTH_PROVEN"}


def _bucket(value: Any) -> str:
    return str(value or "").strip().upper().replace("°", "")


def _proposal(source: str, row: Mapping[str, Any], *, proposal_id: str, date_key: str) -> dict[str, Any] | None:
    station = str(row.get("station") or "").upper()
    local_date = str(row.get(date_key) or "")
    side = str(row.get("side") or "").upper()
    token = str(row.get("token_id") or "")
    exposure = next(iter(row.get("exposure_keys") or []), "")
    exposure_parts = str(exposure).split("|")
    if len(exposure_parts) >= 4 and exposure_parts[3].upper() in {"YES", "NO"}:
        token, side = exposure_parts[2], exposure_parts[3].upper()
    bucket = _bucket(row.get("bucket_label") if "bucket_label" in row else row.get("bucket"))
    opened = str(row.get("opened_at_utc") or row.get("entry_at_utc") or "")
    if not station or not local_date or side not in {"YES", "NO"} or not bucket or not opened:
        return None
    return {
        "proposal_id": f"{source}|{proposal_id}", "source": source, "station": station, "local_date": local_date,
        "event_owner_id": f"{station}|{local_date}", "token_id": token, "bucket": bucket, "side": side,
        "opened_at_utc": opened, "status": str(row.get("status") or ""),
        "strategy": row.get("strategy") or row.get("strategy_id"),
        "event_slug": row.get("event_slug"), "entry_total_cost_usd": row.get("entry_total_cost_usd") or row.get("entry_cash_usd"),
    }


def scan_proposals(operator: Mapping[str, Any], ledger: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen_rows = 0
    skipped: list[dict[str, str]] = []
    for level_name, level in (operator.get("levels") or {}).items():
        if not isinstance(level, Mapping):
            continue
        for position_id, row in (level.get("active_positions") or {}).items():
            if isinstance(row, Mapping) and _open(row.get("status")):
                seen_rows += 1
                item = _proposal(f"operator:{level_name}", row, proposal_id=str(position_id), date_key="market_date")
                if item:
                    result.append(item)
                else:
                    skipped.append({"source": f"operator:{level_name}", "row_id": str(position_id)})
    for row in ledger.get("combined_trade_groups") or []:
        if not isinstance(row, Mapping) or not _open(row.get("status")):
            continue
        seen_rows += 1
        proposal_id = str(row.get("trade_group_id") or digest(row))
        item = _proposal("strategy_ledger", row, proposal_id=proposal_id, date_key="date")
        if item:
            result.append(item)
        else:
            skipped.append({"source": "strategy_ledger", "row_id": proposal_id})
    unique = {row["proposal_id"]: row for row in result}
    rows = sorted(unique.values(), key=lambda row: (row["opened_at_utc"], row["proposal_id"]))
    return rows, {
        "open_rows_seen": seen_rows,
        "normalized_proposals": len(rows),
        "skipped_open_rows": skipped,
        "coverage_status": "PROVEN" if not skipped else "PARTIAL",
    }


def proposals(operator: Mapping[str, Any], ledger: Mapping[str, Any]) -> list[dict[str, Any]]:
    return scan_proposals(operator, ledger)[0]


def classify(owner: Mapping[str, Any], proposal: Mapping[str, Any]) -> str:
    if owner.get("token_id") and owner.get("token_id") == proposal.get("token_id") and owner.get("side") == proposal.get("side"):
        return "BLOCKED_DUPLICATE_EXPOSURE"
    if owner.get("bucket") == proposal.get("bucket") and owner.get("side") != proposal.get("side"):
        return "BLOCKED_OPPOSITE_SIDE_CONFLICT"
    return "BLOCKED_EVENT_ALREADY_OWNED_REPLACEMENT_REQUIRES_CANONICAL_LIFECYCLE"


def decision_record(
    row: Mapping[str, Any], *, decision: str, decided_at: datetime,
    baseline: bool,
) -> dict[str, Any]:
    blocked = decision.startswith("BLOCKED_")
    return {
        **dict(row),
        "decision": decision,
        "decided_at_utc": decided_at.isoformat(),
        "baseline": baseline,
        "gate_status": "BLOCKED_PROPOSAL" if blocked else "ACCEPTED_OWNER",
        "accounting_eligible": not blocked,
        "position_pnl_must_not_be_computed_here": blocked,
    }


def initialize_state(contract_sha: str, current: Iterable[Mapping[str, Any]], reference: datetime) -> dict[str, Any]:
    owners: dict[str, dict[str, Any]] = {}
    decisions: dict[str, dict[str, Any]] = {}
    for row in current:
        owner = owners.get(str(row["event_owner_id"]))
        decision = "BASELINE_OWNER" if owner is None else classify(owner, row)
        if owner is None:
            owners[str(row["event_owner_id"])] = dict(row)
        decisions[str(row["proposal_id"])] = decision_record(
            row, decision=decision, decided_at=reference, baseline=True,
        )
    return {
        "schema_version": STATE_SCHEMA, "contract_sha256": contract_sha,
        "activation_boundary_utc": reference.isoformat(), "owners": owners, "decisions": decisions,
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    }


def process(state: Mapping[str, Any], current: Iterable[Mapping[str, Any]], contract_sha: str, reference: datetime) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("contract_sha256") != contract_sha or state.get("safety") != SAFETY:
        raise ValueError("paper exposure conflict gate state mismatch")
    owners = {key: dict(value) for key, value in (state.get("owners") or {}).items()}
    decisions = {key: dict(value) for key, value in (state.get("decisions") or {}).items()}
    for row in current:
        pid = str(row["proposal_id"])
        if pid in decisions:
            continue
        event_id = str(row["event_owner_id"])
        owner = owners.get(event_id)
        decision = "ACCEPTED_NEW_EVENT_OWNER" if owner is None else classify(owner, row)
        if owner is None:
            owners[event_id] = dict(row)
        decisions[pid] = decision_record(
            row, decision=decision, decided_at=reference, baseline=False,
        )
    return {**dict(state), "owners": owners, "decisions": decisions, "updated_at_utc": reference.isoformat()}


def report(state: Mapping[str, Any], reference: datetime, scan: Mapping[str, Any] | None = None) -> dict[str, Any]:
    decisions = list((state.get("decisions") or {}).values())
    post = [row for row in decisions if row.get("baseline") is False]
    counts: dict[str, int] = {}
    for row in post:
        counts[row["decision"]] = counts.get(row["decision"], 0) + 1
    baseline_conflicts = [row for row in decisions if row.get("baseline") is True and str(row.get("decision", "")).startswith("BLOCKED_")]
    return {
        "schema_version": REPORT_SCHEMA, "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state["activation_boundary_utc"], "active_event_owners": len(state.get("owners") or {}),
        "post_boundary_decision_counts": dict(sorted(counts.items())), "baseline_conflicts": baseline_conflicts,
        "post_boundary_decisions": post, "owners": state.get("owners") or {},
        "accounting": {
            "combined_pnl_usd": None,
            "official_settlement_realized_tp_open_mark_separate": True,
            "blocked_proposals_excluded": True,
            "blocked_proposal_count": sum(
                row.get("gate_status") == "BLOCKED_PROPOSAL"
                for row in decisions
            ),
        },
        "input_coverage": dict(scan or {}),
        "boundary_status": "PROVEN" if (scan or {}).get("coverage_status") == "PROVEN" else "PARTIAL",
        "ready_for_live": False, "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/paper_exposure_conflict_gate_v1.json")
    parser.add_argument("--operator", type=Path, default=ROOT / "outputs/operator_paper_portfolio_v1/latest.json")
    parser.add_argument("--strategy-ledger", type=Path, default=ROOT / "outputs/STRATEGY_LEDGER.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/paper_exposure_conflict_gate_v1")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, sha = load_contract(args.contract)
    current, scan = scan_proposals(read_json(args.operator), read_json(args.strategy_ledger))
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            raise ValueError("refusing to overwrite paper exposure conflict gate state")
        state = initialize_state(sha, current, now)
    else:
        state = process(read_json(state_path), current, sha, now)
    atomic_json(state_path, state); atomic_json(args.output_dir / "latest.json", report(state, now, scan))
    print(canonical({"proposals": len(current), "owners": len(state["owners"]), **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
