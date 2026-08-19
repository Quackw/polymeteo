#!/usr/bin/env python3
"""Observe one common forward lifecycle contract across the City DNA triplet."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_opportunity_lifecycle_v1 as common
from work import build_pre_reached_next_degree_flip_shadow_v1 as weather

CONTRACT_SCHEMA = "city_dna_forward_triplet_contract_v1"
STATE_SCHEMA = "city_dna_forward_triplet_state_v1"
REPORT_SCHEMA = "city_dna_forward_triplet_report_v1"
COHORT_ID = "city_dna_forward_triplet_v1"
SAFETY = {
    "paper_only": True, "shadow_only": True, "read_only": True,
    "decision_influence": False, "new_entries": False,
    "monetary_permission": False, "orders_sent": False,
    "telegram_sent": False, "live_changed": False, "risk_changed": False,
}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = common.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("city DNA forward contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("city DNA forward safety mismatch")
    stations = value.get("stations") or {}
    if stations != {"LTFM": "CAPTURED_CONTROL", "MPMG": "CONVERSION_LOSS_TARGET", "ZGGG": "NOISY_CONTROL"}:
        raise ValueError("city DNA triplet must remain frozen")
    if (value.get("evidence") or {}).get("city_features_are_observation_only") is not True:
        raise ValueError("city features must remain observation-only")
    return value, common.digest(value)


def card_id(card: Mapping[str, Any]) -> str:
    return str(card.get("lifecycle_id") or common.digest({
        "strategy": card.get("strategy_id"), "station": card.get("station"),
        "date": card.get("local_date"), "token": card.get("token_id"),
    }))


def cards(source: Mapping[str, Any], stations: set[str]) -> list[Mapping[str, Any]]:
    return [row for row in (source.get("cards") or []) if isinstance(row, Mapping)
            and str(row.get("station") or "").upper() in stations]


def dna_index(dna: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("station_icao") or "").upper(): row for row in (dna.get("rows") or [])
            if isinstance(row, Mapping) and row.get("station_icao")}


def initialize_state(contract_sha: str, source: Mapping[str, Any], contract: Mapping[str, Any], *, now: datetime) -> dict[str, Any]:
    station_set = set(contract["stations"])
    state = {
        "schema_version": STATE_SCHEMA, "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha, "activation_boundary_utc": now.isoformat(),
        "baseline_card_ids": sorted(card_id(row) for row in cards(source, station_set)),
        "observations": {}, "updated_at_utc": now.isoformat(), "safety": dict(SAFETY),
    }
    return {**state, "state_integrity_sha256": common.digest(state)}


def validate_state(state: Mapping[str, Any], contract_sha: str) -> None:
    unsigned = {k: v for k, v in state.items() if k != "state_integrity_sha256"}
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("city DNA forward state identity mismatch")
    if state.get("contract_sha256") != contract_sha:
        raise ValueError("frozen city DNA contract changed")
    if state.get("safety") != SAFETY or state.get("state_integrity_sha256") != common.digest(unsigned):
        raise ValueError("city DNA forward state integrity mismatch")


def execution_snapshot(card: Mapping[str, Any]) -> dict[str, Any]:
    policies = card.get("execution_policies") or {}
    statuses = {str(k): str(v.get("status") or "UNKNOWN") for k, v in policies.items() if isinstance(v, Mapping)}
    filled = [str(k) for k, status in statuses.items() if status == "FILLED"]
    return {"policy_statuses": statuses, "filled_policy_ids": filled, "any_filled": bool(filled)}


def economic_owner_identity_gaps(receipt: Mapping[str, Any]) -> list[str]:
    """Expose fail-closed evidence gaps without second-guessing the owner."""
    gaps: list[str] = []
    if not receipt.get("authority_receipt"):
        gaps.append("settlement_authority_receipt_missing")
    if not receipt.get("capture_generation_id"):
        gaps.append("capture_generation_id_missing")
    entry = receipt.get("entry") or {}
    if not isinstance(entry, Mapping) or not entry.get("book_hash"):
        gaps.append("entry_book_hash_missing")
    if not receipt.get("bucket_interval") and not receipt.get("bucket_interval_c"):
        gaps.append("bucket_interval_missing")
    return gaps


def process(source: Mapping[str, Any], owner: Mapping[str, Any], dna: Mapping[str, Any], state: Mapping[str, Any],
            contract: Mapping[str, Any], contract_sha: str, *, now: datetime) -> dict[str, Any]:
    validate_state(state, contract_sha)
    if source.get("schema_version") != contract["input"]["source_board_schema"]:
        raise ValueError("source board schema mismatch")
    if owner.get("schema_version") != contract["input"]["economic_owner_state_schema"]:
        raise ValueError("economic owner state schema mismatch")
    if dna.get("schema_version") != contract["input"]["city_dna_schema"]:
        raise ValueError("city DNA schema mismatch")
    boundary = weather.parse_time(state.get("activation_boundary_utc")); assert boundary is not None
    baseline = set(state.get("baseline_card_ids") or [])
    observations = {k: dict(v) for k, v in (state.get("observations") or {}).items()}
    receipts = owner.get("receipts") or {}; positions = owner.get("events") or {}
    by_lifecycle: dict[str, list[Mapping[str, Any]]] = {}
    for receipt in receipts.values():
        if isinstance(receipt, Mapping):
            by_lifecycle.setdefault(str(receipt.get("source_lifecycle_id") or ""), []).append(receipt)
    station_set = set(contract["stations"]); dnas = dna_index(dna)
    for card in cards(source, station_set):
        cid = card_id(card)
        if cid in baseline:
            continue
        station = str(card.get("station") or "").upper()
        related = by_lifecycle.get(cid, [])
        decisions = sorted({str(row.get("decision") or "UNKNOWN") for row in related})
        identity_gaps = sorted({gap for row in related for gap in economic_owner_identity_gaps(row)})
        rejected_only = bool(decisions) and all(decision == "REJECTED" for decision in decisions)
        event_id = f"{station}|{card.get('local_date')}|{card.get('event_slug') or ''}"
        position = positions.get(event_id) if isinstance(positions, Mapping) else None
        dna_row = dnas.get(station) or {}
        observations[cid] = {
            "card_id": cid, "station": station, "role": contract["stations"][station],
            "local_date": card.get("local_date"), "event_slug": card.get("event_slug"),
            "strategy_id": card.get("strategy_id"), "target_bucket_label": card.get("target_bucket_label"),
            "token_id": card.get("token_id"), "execution": execution_snapshot(card),
            "economic_owner_decisions": decisions,
            "economic_owner_identity_gaps_observed": identity_gaps,
            "economic_owner_diagnostic_class": (
                "EXPECTED_FAIL_CLOSED_IDENTITY_GAP" if rejected_only and identity_gaps
                else "REJECTED_OTHER_OR_UNPROVEN" if rejected_only
                else "ACCEPTED_OR_NOT_EVALUATED"
            ),
            "economic_owner_position_status": (position or {}).get("status") if isinstance(position, Mapping) else None,
            "realized_paper_tp_usd": (position or {}).get("realized_paper_tp_usd") if isinstance(position, Mapping) else None,
            "official_settlement": (position or {}).get("official_settlement") if isinstance(position, Mapping) else None,
            "city_features_observed_only": {
                "primary_class": dna_row.get("primary_class"), "evidence_grade": dna_row.get("evidence_grade"),
                "traits": list(dna_row.get("traits") or []),
            },
            "first_seen_at_utc": observations.get(cid, {}).get("first_seen_at_utc") or now.isoformat(),
            "last_seen_at_utc": now.isoformat(),
        }
    unsigned = {**{k: v for k, v in state.items() if k != "state_integrity_sha256"},
                "observations": observations, "updated_at_utc": now.isoformat(), "safety": dict(SAFETY)}
    return {**unsigned, "state_integrity_sha256": common.digest(unsigned)}


def report(state: Mapping[str, Any], contract: Mapping[str, Any], *, now: datetime) -> dict[str, Any]:
    rows = list((state.get("observations") or {}).values())
    by_station = {}
    for station, role in contract["stations"].items():
        selected = [r for r in rows if r.get("station") == station]
        by_station[station] = {
            "role": role, "cards": len(selected),
            "filled_cards": sum(bool((r.get("execution") or {}).get("any_filled")) for r in selected),
            "owner_accepted_cards": sum(any(str(x).startswith("ACCEPTED") for x in r.get("economic_owner_decisions") or []) for r in selected),
            "official_closes": sum(r.get("official_settlement") is not None for r in selected),
        }
    independent = {(r.get("station"), r.get("local_date")) for r in rows if r.get("official_settlement") is not None}
    return {
        "schema_version": REPORT_SCHEMA, "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"], "generated_at_utc": now.isoformat(),
        "summary": {"cards": len(rows), "independent_official_station_days": len(independent), "by_station": by_station},
        "official_settlement": {"closed_station_days": len(independent)},
        "realized_paper_tp": {"pnl_usd": sum(float(r.get("realized_paper_tp_usd") or 0) for r in rows), "not_added_to_official": True},
        "open_mark": {"pnl_usd": None, "not_added_to_official_or_tp": True},
        "profit_proven": False, "observations": rows, "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/city_dna_forward_triplet_v1.json")
    parser.add_argument("--source-board", type=Path, required=True)
    parser.add_argument("--economic-owner-state", type=Path, required=True)
    parser.add_argument("--city-dna", type=Path, default=ROOT / "docs/control_cases/city_dna_audit_v1.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, sha = load_contract(args.contract); source = common.read_json(args.source_board)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists(): raise ValueError("refusing to overwrite City DNA forward state")
        state = initialize_state(sha, source, contract, now=now)
    else:
        state = process(source, common.read_json(args.economic_owner_state), common.read_json(args.city_dna),
                        common.read_json(state_path), contract, sha, now=now)
    common.atomic_json(state_path, state); common.atomic_json(args.output_dir / "latest.json", report(state, contract, now=now))
    print(common.canonical({"observations": len(state["observations"]), **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
