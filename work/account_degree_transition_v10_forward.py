#!/usr/bin/env python3
"""Append-only, station-specific accounting for the frozen v10 paper board.

The accountant never ranks markets and never changes the v10 selection
formula.  It freezes the first selected paper position for each settlement
station/date, retains all four entry alternatives, and closes positions only
from the existing resolved Polymarket settlement cache.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
SCHEMA_VERSION = "degree_transition_v10_forward_state_v1"
PASSPORT_SCHEMA_VERSION = "degree_transition_v10_station_passport_v1"
REPORT_SCHEMA_VERSION = "degree_transition_v10_forward_report_v1"
EVENT_SCHEMA_VERSION = "degree_transition_v10_forward_event_v1"
ROLES = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)
NEW_POSITION_MODES = ("observation_only", "open")
DEFAULT_QUARANTINE_REASON = "v10_unfitted_probability_forward_failure_0_of_26"
SAFETY = {
    "paper_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def payload_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_event(path: Path, event: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "at_utc": utc_now(),
        **event,
        "safety": SAFETY,
    }
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def read_json(path: Path, *, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def valid_version_manifest(manifest: Any) -> bool:
    if not isinstance(manifest, dict):
        return False
    bundle = str(manifest.get("version_bundle_sha256") or "")
    body = {key: value for key, value in manifest.items() if key != "version_bundle_sha256"}
    required_hashes = (
        "board_builder_code_sha256",
        "selection_contract_code_sha256",
        "source_evidence_builder_sha256",
    )
    return (
        len(bundle) == 64
        and bundle == payload_sha256(body)
        and all(len(str(manifest.get(key) or "")) == 64 for key in required_hashes)
        and manifest.get("selection_formula_changed") is False
    )


def accounting_version_manifest(board: dict[str, Any]) -> dict[str, Any]:
    board_manifest = board.get("version_manifest") or {}
    manifest = {
        "schema_version": "degree_transition_v10_accounting_version_manifest_v1",
        "board_version_bundle_sha256": board_manifest.get(
            "version_bundle_sha256"
        ),
        "board_version_manifest": board_manifest,
        "accountant_code_sha256": file_sha256(Path(__file__).resolve()),
        "position_schema_version": "degree_transition_v10_forward_position_v1",
        "passport_schema_version": PASSPORT_SCHEMA_VERSION,
        "settlement_policy": "resolved_token_values_after_official_or_exchange_close",
        "selection_formula_changed": False,
    }
    return {**manifest, "version_bundle_sha256": payload_sha256(manifest)}


def valid_accounting_version_manifest(manifest: Any) -> bool:
    if not isinstance(manifest, dict):
        return False
    bundle = str(manifest.get("version_bundle_sha256") or "")
    body = {key: value for key, value in manifest.items() if key != "version_bundle_sha256"}
    return (
        len(bundle) == 64
        and bundle == payload_sha256(body)
        and len(str(manifest.get("accountant_code_sha256") or "")) == 64
        and valid_version_manifest(manifest.get("board_version_manifest"))
        and manifest.get("selection_formula_changed") is False
    )


def new_state(board: dict[str, Any]) -> dict[str, Any]:
    board_manifest = board.get("version_manifest") or {}
    manifest = accounting_version_manifest(board)
    return {
        "schema_version": SCHEMA_VERSION,
        "created_at_utc": utc_now(),
        "updated_at_utc": utc_now(),
        "frozen_version_manifest": manifest,
        "frozen_version_bundle_sha256": manifest.get("version_bundle_sha256"),
        "frozen_board_version_manifest": board_manifest,
        "frozen_board_version_bundle_sha256": board_manifest.get(
            "version_bundle_sha256"
        ),
        "seen_capture_generation_ids": [],
        "version_mismatch_generations": [],
        "active": {},
        "closed": {},
        "safety": SAFETY,
    }


def load_state(path: Path, board: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return new_state(board)
    state = read_json(path, default={})
    if not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported v10 forward state")
    state.setdefault("seen_capture_generation_ids", [])
    state.setdefault("version_mismatch_generations", [])
    state.setdefault("active", {})
    state.setdefault("closed", {})
    state["safety"] = SAFETY
    return state


def selected_alternative(case: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
    selection = case.get("single_monetary_paper_selection") or {}
    role = str(selection.get("comparison_role") or "")
    alternative = (case.get("alternatives") or {}).get(role)
    return (role or None, alternative if isinstance(alternative, dict) else None)


def station_contract(case: dict[str, Any]) -> dict[str, Any]:
    _, alternative = selected_alternative(case)
    value = (alternative or {}).get("source_contract")
    return value if isinstance(value, dict) else {}


def station_for_case(case: dict[str, Any]) -> str:
    contract = station_contract(case)
    return str(
        contract.get("settlement_station")
        or contract.get("market_station")
        or case.get("icao")
        or "source_missing"
    )


def case_key(case: dict[str, Any]) -> str:
    return f"{station_for_case(case)}|{case.get('market_date') or 'date_missing'}"


def comparison_track(alternative: Any) -> dict[str, Any]:
    if not isinstance(alternative, dict):
        return {
            "availability_status": "missing_observation",
            "entry_execution_status": "unavailable",
            "entry_rejection": "missing_observation",
        }
    execution = alternative.get("execution") or {}
    return {
        "availability_status": alternative.get("availability_status"),
        "comparison_role": alternative.get("comparison_role"),
        "token_id": alternative.get("token_id"),
        "bucket": alternative.get("bucket"),
        "side": alternative.get("side"),
        "market_identity": alternative.get("market_identity") or {},
        "book_snapshot": alternative.get("book_snapshot") or {},
        "source_contract": alternative.get("source_contract") or {},
        "entry_execution_status": execution.get("entry_execution_status"),
        "entry_rejection": execution.get("entry_rejection"),
        "stake_usd": execution.get("stake_usd"),
        "shares": execution.get("shares"),
        "entry_price": execution.get("average_executable_ask"),
        "entry_fee_usd": execution.get("entry_fee_usd"),
        "entry_best_bid": execution.get("best_bid"),
        "entry_best_ask": execution.get("best_ask"),
        "entry_bid_depth_usd": execution.get("bid_depth_usd"),
        "entry_ask_depth_usd": execution.get("ask_depth_usd"),
        "entry_spread": execution.get("spread"),
        "selected_side_probability": execution.get("selected_side_probability"),
        "expected_pnl_after_entry_costs_usd": execution.get(
            "expected_pnl_after_entry_costs_usd"
        ),
        "soft_probability": execution.get("soft_probability") or {},
    }


def passport_status(passport: dict[str, Any]) -> str:
    manifest = passport.get("version_manifest") or {}
    station = passport.get("station_contract") or {}
    tracks = passport.get("comparison_tracks") or {}
    complete_roles = all(
        isinstance(tracks.get(role), dict)
        and tracks[role].get("availability_status") == "captured"
        and tracks[role].get("token_id")
        and tracks[role].get("book_snapshot")
        for role in ROLES
    )
    station_complete = all(
        station.get(key)
        for key in (
            "market_station",
            "physical_pass_station",
            "settlement_station",
            "bucket_rule",
        )
    )
    capture_complete = bool(
        (passport.get("capture_identity") or {}).get("capture_generation_id")
    )
    return (
        "complete"
        if complete_roles
        and station_complete
        and capture_complete
        and valid_accounting_version_manifest(manifest)
        else "partial"
    )


def build_position(
    case: dict[str, Any],
    board: dict[str, Any],
    accounting_manifest: dict[str, Any],
) -> dict[str, Any] | None:
    role, alternative = selected_alternative(case)
    if role is None or alternative is None:
        return None
    execution = alternative.get("execution") or {}
    if execution.get("entry_execution_status") != "executable":
        return None
    tracks = {
        name: comparison_track((case.get("alternatives") or {}).get(name))
        for name in ROLES
    }
    passport = {
        "schema_version": PASSPORT_SCHEMA_VERSION,
        "captured_at_utc": board.get("generated_at_utc"),
        "version_manifest": accounting_manifest,
        "board_version_manifest": board.get("version_manifest") or {},
        "capture_identity": {
            "capture_generation_id": case.get("capture_generation_id"),
            "source_capture_generation_id": board.get(
                "source_capture_generation_id"
            ),
            "source_schema_version": board.get("source_schema_version"),
            "source_evidence_builder_sha256": board.get(
                "source_evidence_builder_sha256"
            ),
            "observations_preserved": case.get("observations_preserved"),
        },
        "station_contract": station_contract(case),
        "selection": case.get("single_monetary_paper_selection") or {},
        "selection_formula_changed": False,
        "required_roles": list(ROLES),
        "missing_roles": list(case.get("missing_roles") or []),
        "comparison_tracks": tracks,
        "forward_hypotheses": case.get("forward_hypotheses") or {},
        "all_alternatives_retained": True,
    }
    status = passport_status(passport)
    selection = case.get("single_monetary_paper_selection") or {}
    return {
        "schema_version": "degree_transition_v10_forward_position_v1",
        "position_key": case_key(case),
        "status": "active",
        "opened_at_utc": utc_now(),
        "board_generated_at_utc": board.get("generated_at_utc"),
        "market_date": case.get("market_date"),
        "city": case.get("city"),
        "icao": case.get("icao"),
        "market_station": station_contract(case).get("market_station"),
        "settlement_station": station_for_case(case),
        "selected_role": role,
        "token_id": alternative.get("token_id"),
        "bucket": alternative.get("bucket"),
        "side": alternative.get("side"),
        "stake_usd": execution.get("stake_usd"),
        "shares": execution.get("shares"),
        "entry_price": execution.get("average_executable_ask"),
        "entry_fee_usd": execution.get("entry_fee_usd"),
        "entry_best_bid": execution.get("best_bid"),
        "entry_best_ask": execution.get("best_ask"),
        "entry_bid_depth_usd": execution.get("bid_depth_usd"),
        "entry_ask_depth_usd": execution.get("ask_depth_usd"),
        "entry_spread": execution.get("spread"),
        "expected_pnl_after_entry_costs_usd": selection.get(
            "expected_pnl_after_entry_costs_usd"
        ),
        "version_bundle_sha256": accounting_manifest.get(
            "version_bundle_sha256"
        ),
        "entry_passport": passport,
        "entry_passport_sha256": payload_sha256(passport),
        "entry_passport_status": status,
        "comparison_tracks": tracks,
        "safety": SAFETY,
    }


def settlement_index(cache: Any) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for event_slug, event in (cache.items() if isinstance(cache, dict) else []):
        if not isinstance(event, dict) or event.get("resolution_status") != "resolved":
            continue
        explicit_official = (
            event.get("official_result_confirmed") is True
            and event.get("local_day_finished") is True
        )
        exchange_closed = bool(event.get("closed_time"))
        if not (explicit_official or exchange_closed):
            continue
        evidence = {
            "event_slug": event_slug,
            "resolution_status": event.get("resolution_status"),
            "checked_at_utc": event.get("checked_at_utc"),
            "closed_time": event.get("closed_time"),
            "official_result_confirmed_in_cache": event.get(
                "official_result_confirmed"
            ),
            "local_day_finished_in_cache": event.get("local_day_finished"),
            "confirmation_basis": (
                "official_source_and_exchange"
                if explicit_official
                else "polymarket_resolved_closed"
            ),
        }
        for token_id, value in (event.get("token_settlements") or {}).items():
            index[str(token_id)] = {
                "final_value_per_share": float(value),
                "evidence": evidence,
            }
    return index


def result_for_track(
    track: dict[str, Any],
    settlements: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if track.get("entry_execution_status") != "executable":
        return {
            "status": "entry_unavailable",
            "reason": track.get("entry_rejection") or "not_executable",
        }
    token_id = str(track.get("token_id") or "")
    settlement = settlements.get(token_id)
    if settlement is None:
        return {
            "status": "awaiting_official_settlement",
            "token_id": token_id,
        }
    stake = float(track.get("stake_usd") or 0.0)
    shares = float(track.get("shares") or 0.0)
    entry_fee = float(track.get("entry_fee_usd") or 0.0)
    final_value = float(settlement["final_value_per_share"])
    hold_pnl = shares * final_value - stake - entry_fee
    return {
        "status": "officially_settled",
        "token_id": token_id,
        "bucket": track.get("bucket"),
        "side": track.get("side"),
        "stake_usd": stake,
        "shares": shares,
        "entry_price": track.get("entry_price"),
        "entry_fee_usd": entry_fee,
        "final_value_per_share": final_value,
        "hold_pnl_after_entry_costs_usd": round(hold_pnl, 6),
        "settlement_evidence": settlement["evidence"],
    }


def comparison_results(
    position: dict[str, Any],
    settlements: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    tracks = position.get("comparison_tracks") or {}
    return {
        role: result_for_track(tracks.get(role) or {}, settlements)
        for role in ROLES
    }


def settle_positions(
    state: dict[str, Any],
    settlements: dict[str, dict[str, Any]],
    *,
    journal: Path,
) -> None:
    for key, position in list((state.get("active") or {}).items()):
        settlement = settlements.get(str(position.get("token_id") or ""))
        if settlement is None:
            continue
        selected_track = (position.get("comparison_tracks") or {}).get(
            position.get("selected_role")
        ) or {}
        selected_result = result_for_track(selected_track, settlements)
        closed = {
            **position,
            "status": "officially_settled",
            "closed_at_utc": utc_now(),
            "official_result_confirmed": True,
            "local_day_finished": True,
            "selected_result": selected_result,
            "comparison_results": comparison_results(position, settlements),
            "settlement_evidence": settlement["evidence"],
        }
        state["closed"][key] = closed
        del state["active"][key]
        append_event(
            journal,
            {"event": "position_officially_settled", "position_key": key, "position": closed},
        )
    for key, position in (state.get("closed") or {}).items():
        refreshed = comparison_results(position, settlements)
        if refreshed != position.get("comparison_results"):
            position["comparison_results"] = refreshed
            append_event(
                journal,
                {
                    "event": "comparison_results_refreshed",
                    "position_key": key,
                    "comparison_results": refreshed,
                },
            )


def compact_case_observation(case: dict[str, Any], action: str) -> dict[str, Any]:
    selection = case.get("single_monetary_paper_selection") or {}
    return {
        "position_key": case_key(case),
        "icao": case.get("icao"),
        "settlement_station": station_for_case(case),
        "market_date": case.get("market_date"),
        "selected_role": selection.get("comparison_role"),
        "selected_token_id": selection.get("token_id"),
        "missing_roles": list(case.get("missing_roles") or []),
        "observations_preserved": case.get("observations_preserved"),
        "action": action,
    }


def process_board(
    state: dict[str, Any],
    board: dict[str, Any],
    *,
    journal: Path,
    new_position_mode: str,
) -> None:
    generation_id = str(board.get("source_capture_generation_id") or "")
    if not generation_id or generation_id in state["seen_capture_generation_ids"]:
        return
    board_bundle = str(board.get("version_bundle_sha256") or "")
    frozen_bundle = str(
        state.get("frozen_board_version_bundle_sha256") or ""
    )
    board_version_match = (
        bool(board_bundle)
        and board_bundle == frozen_bundle
        and valid_version_manifest(board.get("version_manifest"))
    )
    current_accounting_manifest = accounting_version_manifest(board)
    current_accounting_bundle = str(
        current_accounting_manifest.get("version_bundle_sha256") or ""
    )
    frozen_accounting_bundle = str(
        state.get("frozen_version_bundle_sha256") or ""
    )
    accounting_version_match = (
        bool(current_accounting_bundle)
        and current_accounting_bundle == frozen_accounting_bundle
        and valid_accounting_version_manifest(current_accounting_manifest)
    )
    version_match = board_version_match and accounting_version_match
    observations: list[dict[str, Any]] = []
    for case in board.get("cases") or []:
        if not isinstance(case, dict):
            continue
        key = case_key(case)
        action = "observation_only"
        if case.get("single_monetary_paper_selection") is not None:
            if key in state["active"] or key in state["closed"]:
                action = "existing_station_date_position_retained"
            elif new_position_mode == "observation_only":
                action = "new_position_quarantined_observation_retained"
            elif not version_match:
                action = "version_mismatch_observed_not_mixed"
            else:
                position = build_position(
                    case,
                    board,
                    state.get("frozen_version_manifest") or {},
                )
                if position is not None:
                    state["active"][key] = position
                    action = "position_opened"
                    append_event(
                        journal,
                        {"event": "position_opened", "position_key": key, "position": position},
                    )
        observations.append(compact_case_observation(case, action))
    state["seen_capture_generation_ids"].append(generation_id)
    if not version_match:
        state["version_mismatch_generations"].append(generation_id)
    append_event(
        journal,
        {
            "event": "capture_generation_observed",
            "capture_generation_id": generation_id,
            "board_generated_at_utc": board.get("generated_at_utc"),
            "board_version_bundle_sha256": board_bundle or None,
            "accounting_version_bundle_sha256": current_accounting_bundle or None,
            "board_version_match": board_version_match,
            "accounting_version_match": accounting_version_match,
            "frozen_version_match": version_match,
            "case_observations": observations,
            "all_source_observations_retained_by_capture": True,
        },
    )


def build_report(
    state: dict[str, Any],
    *,
    required_closed: int,
    required_days: int,
) -> dict[str, Any]:
    active = list((state.get("active") or {}).values())
    closed = list((state.get("closed") or {}).values())
    frozen_bundle = state.get("frozen_version_bundle_sha256")
    eligible = [
        position
        for position in closed
        if position.get("entry_passport_status") == "complete"
        and position.get("version_bundle_sha256") == frozen_bundle
        and position.get("official_result_confirmed") is True
    ]
    dates = sorted({str(position.get("market_date")) for position in eligible})
    selected_pnl = [
        float((position.get("selected_result") or {}).get("hold_pnl_after_entry_costs_usd") or 0.0)
        for position in eligible
    ]
    role_reports: dict[str, Any] = {}
    for role in ROLES:
        results = [
            (position.get("comparison_results") or {}).get(role) or {}
            for position in eligible
        ]
        statuses = Counter(str(result.get("status") or "missing") for result in results)
        settled_pnl = [
            float(result.get("hold_pnl_after_entry_costs_usd") or 0.0)
            for result in results
            if result.get("status") == "officially_settled"
        ]
        role_reports[role] = {
            "positions_considered": len(results),
            "status_counts": dict(statuses),
            "officially_settled": statuses.get("officially_settled", 0),
            "hold_pnl_after_entry_costs_usd": round(sum(settled_pnl), 6),
        }
    gate_met = len(eligible) >= required_closed and len(dates) >= required_days
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at_utc": utc_now(),
        "decision": "frozen_forward_evidence_complete" if gate_met else "collect_frozen_forward_evidence",
        "frozen_version_manifest": state.get("frozen_version_manifest"),
        "frozen_version_bundle_sha256": frozen_bundle,
        "frozen_board_version_manifest": state.get(
            "frozen_board_version_manifest"
        ),
        "frozen_board_version_bundle_sha256": state.get(
            "frozen_board_version_bundle_sha256"
        ),
        "positions": {
            "total": len(active) + len(closed),
            "active": len(active),
            "officially_settled": len(closed),
            "complete_entry_passports": sum(
                position.get("entry_passport_status") == "complete"
                for position in [*active, *closed]
            ),
            "partial_entry_passports": sum(
                position.get("entry_passport_status") != "complete"
                for position in [*active, *closed]
            ),
            "eligible_officially_closed": len(eligible),
        },
        "selected_portfolio": {
            "officially_settled": len(eligible),
            "wins": sum(value > 0.0 for value in selected_pnl),
            "losses": sum(value <= 0.0 for value in selected_pnl),
            "hold_pnl_after_entry_costs_usd": round(sum(selected_pnl), 6),
        },
        "comparison_portfolios": {"roles": role_reports},
        "evidence_gate": {
            "eligible_officially_closed": len(eligible),
            "independent_days": len(dates),
            "market_dates": dates,
            "required_closed": int(required_closed),
            "required_days": int(required_days),
            "met": gate_met,
        },
        "observations": {
            "capture_generations": len(state.get("seen_capture_generation_ids") or []),
            "version_mismatch_generations": len(
                state.get("version_mismatch_generations") or []
            ),
            "all_observations_preserved": True,
        },
        "operational_control": state.get("operational_control") or {},
        "formula_changed": False,
        "decision_influence": False,
        "safety": SAFETY,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    board = read_json(args.board, default={})
    if not isinstance(board, dict):
        raise ValueError("v10 board must be a JSON object")
    state = load_state(args.state, board)
    new_position_mode = str(
        getattr(args, "new_position_mode", "observation_only")
    )
    if new_position_mode not in NEW_POSITION_MODES:
        raise ValueError(f"unsupported new position mode: {new_position_mode}")
    quarantine_reason = str(
        getattr(args, "quarantine_reason", DEFAULT_QUARANTINE_REASON)
    )
    previous_control = state.get("operational_control") or {}
    if previous_control.get("new_position_mode") != new_position_mode:
        effective_at_utc = utc_now()
    else:
        effective_at_utc = previous_control.get("effective_at_utc") or utc_now()
    state["operational_control"] = {
        "new_position_mode": new_position_mode,
        "new_positions_quarantined": new_position_mode == "observation_only",
        "quarantine_reason": (
            quarantine_reason if new_position_mode == "observation_only" else None
        ),
        "effective_at_utc": effective_at_utc,
        "all_observations_retained": True,
        "existing_positions_continue_settlement": True,
    }
    process_board(
        state,
        board,
        journal=args.journal,
        new_position_mode=new_position_mode,
    )
    cache = read_json(args.settlement_cache, default={})
    settle_positions(state, settlement_index(cache), journal=args.journal)
    state["updated_at_utc"] = utc_now()
    report = build_report(
        state,
        required_closed=args.required_closed,
        required_days=args.required_days,
    )
    atomic_json(args.state, state)
    atomic_json(args.report, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--board",
        type=Path,
        default=ROOT / "outputs" / "degree_transition_v10_shadow" / "latest.json",
    )
    parser.add_argument(
        "--settlement-cache",
        type=Path,
        default=ROOT / "outputs" / "pair_market_settlement_cache.json",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=ROOT / "outputs" / "degree_transition_v10_forward" / "state.json",
    )
    parser.add_argument(
        "--journal",
        type=Path,
        default=ROOT / "outputs" / "degree_transition_v10_forward" / "journal.jsonl",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "outputs" / "degree_transition_v10_forward" / "report.json",
    )
    parser.add_argument("--required-closed", type=int, default=20)
    parser.add_argument("--required-days", type=int, default=3)
    parser.add_argument(
        "--new-position-mode",
        choices=NEW_POSITION_MODES,
        default="observation_only",
        help="Keep v10 observation-only unless an explicit replay opens positions.",
    )
    parser.add_argument(
        "--quarantine-reason",
        default=DEFAULT_QUARANTINE_REASON,
    )
    args = parser.parse_args()
    report = run(args)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
