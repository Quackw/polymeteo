#!/usr/bin/env python3
"""Append-only mirror of canonical paper state; never participates in decisions."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import canonical_core_contracts_v1 as core  # noqa: E402

CONTRACT_SCHEMA = "canonical_event_ledger_contract_v1"
STATE_SCHEMA = "canonical_event_ledger_state_v1"
EVENT_SCHEMA = "canonical_event_ledger_event_v1"
REPORT_SCHEMA = "canonical_event_ledger_report_v1"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "fail_open_for_paper_entry": True, "canonical_owner": False,
    "source_state_rewrite": False, "live_changed": False, "orders_sent": False,
    "risk_changed": False, "telegram_sent": False,
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"object expected: {path}")
    return value


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        handle.flush(); os.fsync(handle.fileno())
    temporary.replace(path)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("contract_id") != "CANONICAL_EVENT_LEDGER_V1":
        raise ValueError("canonical ledger contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("canonical ledger safety mismatch")
    if set(value.get("projection_names") or []) != {"proposals", "owner_decisions", "positions", "evidence"}:
        raise ValueError("canonical ledger projection contract mismatch")
    return value, digest(value)


def initialize_state(contract_sha: str, core_registry_sha: str, *, reference: datetime) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA, "contract_sha256": contract_sha,
        "core_registry_sha256": core_registry_sha, "activation_boundary_utc": reference.isoformat(),
        "initialized": False,
        "projections": {name: {} for name in ("proposals", "owner_decisions", "positions", "evidence")},
        "entity_hashes": {name: {} for name in ("proposals", "owner_decisions", "positions", "evidence")},
        "recent_event_ids": [], "event_count": 0, "duplicate_events_suppressed": 0,
        "last_source_sha256": {}, "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    }


def validate_state(state: Mapping[str, Any], contract_sha: str, core_sha: str) -> None:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("canonical ledger state identity mismatch")
    if state.get("contract_sha256") != contract_sha or state.get("core_registry_sha256") != core_sha:
        raise ValueError("canonical ledger frozen contract mismatch")
    if state.get("safety") != SAFETY:
        raise ValueError("canonical ledger state safety mismatch")


def _owner_receipts(owner: Mapping[str, Any]) -> dict[str, Any]:
    result = {}
    for key, raw in (owner.get("receipts") or {}).items():
        if not isinstance(raw, Mapping):
            continue
        receipt_id = str(raw.get("receipt_id") or key)
        result[receipt_id] = {
            "receipt_id": receipt_id, "economic_event_id": raw.get("economic_event_id") or
                f"{str(raw.get('station') or '').upper()}|{raw.get('local_date') or ''}",
            "station": str(raw.get("station") or "").upper(), "local_date": raw.get("local_date"),
            "event_slug": raw.get("event_slug"), "target_token": raw.get("token_id"),
            "side": raw.get("side"), "decision": raw.get("decision"), "reason": raw.get("reason"),
            "recorded_at_utc": raw.get("recorded_at_utc"), "selected_at_utc": raw.get("selected_at_utc"),
            "proposal_generation_id": raw.get("proposal_capture_generation_id") or raw.get("capture_generation_id"),
            "authority_generation_id": raw.get("authority_capture_generation_id"),
            "entry": deepcopy(raw.get("entry") or {}),
        }
    return result


def _positions(owner: Mapping[str, Any]) -> dict[str, Any]:
    result = {}
    for key, raw in (owner.get("positions") or {}).items():
        if not isinstance(raw, Mapping):
            continue
        event_id = str(raw.get("economic_event_id") or key)
        result[event_id] = {
            "economic_event_id": event_id, "station": raw.get("station"), "local_date": raw.get("local_date"),
            "event_slug": raw.get("event_slug"), "target_token": raw.get("token_id"), "side": raw.get("side"),
            "status": raw.get("status"), "entry_at_utc": raw.get("entry_at_utc"),
            "entry_shares": raw.get("entry_shares"), "entry_total_cost_usd": raw.get("entry_total_cost_usd"),
            "remaining_shares": raw.get("remaining_shares"), "tranches": deepcopy(raw.get("tranches") or {}),
            "realized_paper_tp_usd": raw.get("realized_paper_tp_usd"),
            "realized_upgrade_exit_usd": raw.get("realized_upgrade_exit_usd"),
            "official_settlement": deepcopy(raw.get("official_settlement")),
        }
    return result


def _evidence(edge: Mapping[str, Any]) -> dict[str, Any]:
    result = {}
    rows = list(edge.get("forward_receipts") or []) + list(edge.get("historical_diagnostics") or []) + list(edge.get("no_signal_controls") or [])
    for raw in rows:
        if not isinstance(raw, Mapping) or not raw.get("receipt_id"):
            continue
        rid = str(raw["receipt_id"])
        result[rid] = {
            "receipt_id": rid, "cohort_type": raw.get("cohort_type"),
            "eligible_for_profit_proof": raw.get("eligible_for_profit_proof"),
            "identity": deepcopy(raw.get("identity") or {}), "decision": deepcopy(raw.get("decision") or {}),
            "outcome": deepcopy(raw.get("outcome") or {}),
        }
    return result


def desired_projections(proposal: Mapping[str, Any], owner: Mapping[str, Any], edge: Mapping[str, Any], registry: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    before = core.digest({"proposal": proposal, "owner": owner, "edge": edge})
    proposals = {}
    for card in proposal.get("cards") or []:
        if not isinstance(card, Mapping):
            continue
        bundle = core.adapt_bundle(card, owner, edge, registry, verify_input_immutability=False)
        proposal_id = str(bundle["proposal"]["proposal_id"])
        # Proposal history stops at the proposal boundary. Owner/execution changes
        # are recorded independently, so one lifecycle transition cannot rewrite
        # two semantic projections or blur selection with execution.
        proposals[proposal_id] = {name: deepcopy(bundle[name]) for name in ("source", "authority", "heating", "selector", "proposal")}
    projections = {"proposals": proposals, "owner_decisions": _owner_receipts(owner), "positions": _positions(owner), "evidence": _evidence(edge)}
    after = core.digest({"proposal": proposal, "owner": owner, "edge": edge})
    if before != after:
        raise core.CoreContractError("canonical ledger batch mutated input")
    return projections


def process_cycle(proposal: Mapping[str, Any], owner: Mapping[str, Any], edge: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any], registry: Mapping[str, Any], *, reference: datetime, source_sha256: Mapping[str, str]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    projections = desired_projections(proposal, owner, edge, registry)
    cohort = "FORWARD" if state.get("initialized") else "HISTORICAL_BASELINE"
    next_hashes = deepcopy(state.get("entity_hashes") or {})
    next_projections = deepcopy(state.get("projections") or {})
    events = []
    for projection_name in contract["projection_names"]:
        for entity_id, payload in sorted(projections[projection_name].items()):
            payload_sha = digest(payload)
            if (next_hashes.get(projection_name) or {}).get(entity_id) == payload_sha:
                continue
            event_type = contract["event_types"][projection_name]
            event_id = digest({"event_type": event_type, "entity_id": entity_id, "payload_sha256": payload_sha})
            events.append({
                "schema_version": EVENT_SCHEMA, "event_id": event_id, "event_type": event_type,
                "projection": projection_name, "entity_id": entity_id, "payload_sha256": payload_sha,
                "payload": payload, "cohort_type": cohort,
                "eligible_for_profit_proof": cohort == "FORWARD",
                "recorded_at_utc": reference.isoformat(), "safety": dict(SAFETY),
            })
            next_hashes.setdefault(projection_name, {})[entity_id] = payload_sha
            next_projections.setdefault(projection_name, {})[entity_id] = payload
    limits = contract["limits"]
    recent = (list(state.get("recent_event_ids") or []) + [row["event_id"] for row in events])[-int(limits["recent_event_ids"]):]
    next_state = {
        **dict(state), "initialized": True, "projections": next_projections, "entity_hashes": next_hashes,
        "recent_event_ids": recent, "event_count": int(state.get("event_count") or 0) + len(events),
        "last_source_sha256": dict(source_sha256), "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    }
    return next_state, events


def journal_event_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    result = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                result.add(str(json.loads(line).get("event_id") or ""))
    return result


def append_events(path: Path, events: Iterable[Mapping[str, Any]], *, max_bytes: int) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    known = journal_event_ids(path)
    pending = [row for row in events if str(row.get("event_id")) not in known]
    encoded = [canonical(row) + "\n" for row in pending]
    if (path.stat().st_size if path.exists() else 0) + sum(len(row.encode()) for row in encoded) > max_bytes:
        raise ValueError("daily canonical ledger size limit exceeded")
    if encoded:
        with path.open("a", encoding="utf-8") as handle:
            handle.writelines(encoded); handle.flush(); os.fsync(handle.fileno())
    return len(pending)


def replay_journals(paths: Iterable[Path]) -> dict[str, Any]:
    projections = {name: {} for name in ("proposals", "owner_decisions", "positions", "evidence")}
    seen, duplicates, count = set(), 0, 0
    for path in sorted(paths):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                event = json.loads(line); count += 1
                if event.get("schema_version") != EVENT_SCHEMA or event.get("safety") != SAFETY:
                    raise ValueError("invalid canonical ledger event")
                event_id = str(event.get("event_id") or "")
                if event_id in seen:
                    duplicates += 1; continue
                seen.add(event_id)
                payload = event.get("payload") or {}
                if digest(payload) != event.get("payload_sha256"):
                    raise ValueError("canonical ledger payload hash mismatch")
                projections[event["projection"]][str(event["entity_id"])] = payload
    return {"projections": projections, "unique_events": len(seen), "journal_rows": count, "duplicate_event_ids": duplicates}


def report(state: Mapping[str, Any], recent_events: list[Mapping[str, Any]], *, reference: datetime) -> dict[str, Any]:
    return {
        "schema_version": REPORT_SCHEMA, "generated_at_utc": reference.isoformat(), "status": "PROVEN",
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "summary": {name: len((state.get("projections") or {}).get(name) or {}) for name in ("proposals", "owner_decisions", "positions", "evidence")},
        "event_count": state.get("event_count"), "events_this_cycle": len(recent_events),
        "recent_events": list(recent_events), "source_state_rewritten": False,
        "paper_entry_blocked": False, "safety": dict(SAFETY),
    }


def record_error(output_dir: Path, error: Exception, *, reference: datetime) -> None:
    row = {"schema_version": EVENT_SCHEMA, "event_id": digest({"error": str(error), "at": reference.isoformat()}),
           "event_type": "LEDGER_ERROR", "recorded_at_utc": reference.isoformat(),
           "reason": f"{type(error).__name__}: {error}", "paper_entry_blocked": False, "safety": dict(SAFETY)}
    path = output_dir / f"errors_{reference.date().isoformat()}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(canonical(row) + "\n")
    atomic_json(output_dir / "health.json", row)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/canonical_event_ledger_v1.json")
    parser.add_argument("--core-registry", type=Path, default=ROOT / "config/canonical_core_contracts_v1.json")
    parser.add_argument("--proposal-board", type=Path, default=ROOT / "outputs/single_owner_proposal_board_v2/latest.json")
    parser.add_argument("--owner-state", type=Path, default=ROOT / "outputs/single_owner_lifecycle_v2/state.json")
    parser.add_argument("--edge", type=Path, default=ROOT / "outputs/edge_receipt_v1/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/canonical_event_ledger_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    try:
        contract, contract_sha = load_contract(args.contract)
        registry, registry_sha = core.load_registry(args.core_registry)
        if args.replay:
            state = read_json(args.output_dir / "state.json")
            rebuilt = replay_journals(args.output_dir.glob("journal_*.jsonl"))
            matches = rebuilt["projections"] == state.get("projections")
            value = {"schema_version": "canonical_event_ledger_replay_v1", **rebuilt,
                     "matches_compact_state": matches, "status": "PROVEN" if matches and rebuilt["duplicate_event_ids"] == 0 else "CONTRADICTED",
                     "safety": dict(SAFETY)}
            atomic_json(args.output_dir / "replay.json", value); print(canonical({key: value[key] for key in ("status", "unique_events", "duplicate_event_ids", "matches_compact_state")}))
            return 0 if value["status"] == "PROVEN" else 1
        inputs = {"proposal": args.proposal_board, "owner": args.owner_state, "edge": args.edge}
        before = {name: file_sha256(path) for name, path in inputs.items()}
        state_path = args.output_dir / "state.json"
        if args.initialize:
            if state_path.exists():
                raise ValueError("refusing to overwrite canonical ledger state")
            state = initialize_state(contract_sha, registry_sha, reference=now)
        else:
            state = read_json(state_path)
        validate_state(state, contract_sha, registry_sha)
        state, events = process_cycle(read_json(args.proposal_board), read_json(args.owner_state), read_json(args.edge), state, contract, registry, reference=now, source_sha256=before)
        journal = args.output_dir / f"journal_{now.date().isoformat()}.jsonl"
        appended = append_events(journal, events, max_bytes=int(contract["limits"]["max_daily_journal_bytes"]))
        state["duplicate_events_suppressed"] = int(state.get("duplicate_events_suppressed") or 0) + len(events) - appended
        atomic_json(state_path, state)
        latest = report(state, events[-int(contract["limits"]["recent_events_report"]):], reference=now)
        atomic_json(args.output_dir / "latest.json", latest); atomic_json(args.output_dir / "health.json", {"status": "PROVEN", "paper_entry_blocked": False, "safety": dict(SAFETY)})
        after = {name: file_sha256(path) for name, path in inputs.items()}
        if before != after:
            raise ValueError("canonical ledger mutated source state")
        print(canonical({"status": "PROVEN", "events": len(events), "appended": appended, **latest["summary"], **SAFETY}))
        return 0
    except Exception as error:
        args.output_dir.mkdir(parents=True, exist_ok=True); record_error(args.output_dir, error, reference=now)
        print(canonical({"status": "LEDGER_ERROR", "reason": str(error), "paper_entry_blocked": False, **SAFETY}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
