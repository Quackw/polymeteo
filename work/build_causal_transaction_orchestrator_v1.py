#!/usr/bin/env python3
"""Event-driven exact-epoch paper transaction orchestrator with bounded retry."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_exact_bucket_boundary_remaining_heat_v1 as selector  # noqa: E402
from work import build_generic_invalidated_target_reopen_v1 as reopen  # noqa: E402
from work import build_pre_reached_next_degree_flip_shadow_v1 as engine  # noqa: E402
from work import build_weather_first_adaptive_bridge_v1 as bridge  # noqa: E402

CONTRACT_SCHEMA = "causal_transaction_orchestrator_contract_v1"
STATE_SCHEMA = "causal_transaction_orchestrator_state_v1"
REPORT_SCHEMA = "causal_transaction_orchestrator_report_v1"
OPPORTUNITY_SCHEMA = "causal_transaction_orchestrator_opportunity_v1"
COHORT_ID = "CAUSAL_TRANSACTION_ORCHESTRATOR_V1"
POLICY = selector.POLICY
SAFETY = dict(selector.SAFETY)


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = engine.read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA or value.get("cohort_id") != COHORT_ID:
        raise ValueError("causal orchestrator contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("causal orchestrator safety mismatch")
    selection = value.get("selection") or {}
    if selection.get("selected_role") != "higher_step_1_yes" or selection.get("price_used_for_selection") is not False:
        raise ValueError("causal orchestrator selection guards missing")
    retry = value.get("retry") or {}
    if not 0 < int(retry.get("ttl_seconds_from_first_causal_quote") or 0) <= 600:
        raise ValueError("causal orchestrator retry ttl invalid")
    if not 0 < int(retry.get("maximum_attempts") or 0) <= 20:
        raise ValueError("causal orchestrator retry attempts invalid")
    allowed = set((value.get("execution") or {}).get("allowed_sizing_only_reasons") or [])
    if allowed != {"order_minimum_not_met", "one_dollar_ask_not_fully_filled"}:
        raise ValueError("causal orchestrator sizing compatibility mismatch")
    if (value.get("reporting") or {}).get("model_promotion_allowed") is not False:
        raise ValueError("causal orchestrator automatic promotion forbidden")
    return value, engine.digest(value)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": engine.digest(value)}


def initialize_state(contract_sha256: str, baseline_ids: set[str], *, reference: datetime) -> dict[str, Any]:
    baseline = sorted(baseline_ids)
    return seal({
        "schema_version": STATE_SCHEMA, "cohort_id": COHORT_ID,
        "contract_sha256": contract_sha256, "activation_boundary_utc": reference.isoformat(),
        "baseline_observation_ids": [], "baseline_observation_count": len(baseline),
        "baseline_observation_ids_sha256": engine.digest(baseline), "terminal_observation_ids": [],
        "pending": {}, "opportunities": {}, "last_atomic_generation_id": None,
        "heating_epoch_store": {}, "heating_journal_offset_bytes": 0,
        "cumulative_diagnostics": {"entries": 0, "pending_created": 0, "pending_recovered": 0, "terminal_rejections": {}, "timing_no_evidence": 0},
        "last_diagnostics": {"status": "INITIALIZED_FORWARD_ONLY"},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    })


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("cohort_id") != COHORT_ID:
        raise ValueError("causal orchestrator state identity mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("causal orchestrator frozen contract changed")
    if state.get("state_integrity_sha256") != engine.digest(unsigned(state)):
        raise ValueError("causal orchestrator state integrity mismatch")
    if state.get("safety") != SAFETY or engine.parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("causal orchestrator state boundary or safety mismatch")
    return dict(state)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                value = json.loads(line)
            except Exception:
                continue
            if isinstance(value, dict):
                rows.append(value)
    return rows


def load_actionable_jump_rows(
    journal_dir: Path,
    *,
    boundary: datetime,
    state: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Load every non-terminal forward observation, including pending retries."""
    terminal_ids = {
        str(value)
        for value in (state.get("terminal_observation_ids") or [])
        if value
    }
    return list(
        bridge.load_jump_journal_rows(
            journal_dir,
            boundary=boundary,
            processed_ids=terminal_ids,
        ).values()
    )


def read_jsonl_since(path: Path, offset: int, *, boundary: datetime) -> tuple[list[dict[str, Any]], int]:
    """Read only newly appended complete JSONL rows and return the safe next offset."""
    if not path.exists():
        return [], 0
    size = path.stat().st_size
    start = offset if 0 <= offset <= size else 0
    rows: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        handle.seek(start)
        while True:
            line_start = handle.tell()
            line = handle.readline()
            if not line:
                return rows, handle.tell()
            if not line.endswith(b"\n"):
                return rows, line_start
            try:
                value = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(value, dict):
                continue
            epoch = engine.parse_time(value.get("station_observed_at_utc"))
            computed = engine.parse_time(value.get("computed_at_utc"))
            if (epoch and epoch > boundary) or (computed and computed > boundary):
                rows.append(value)


def heating_epoch_index(rows: list[Mapping[str, Any]]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    result = {}
    for row in rows:
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""), str(row.get("station_observed_at_utc") or ""))
        if all(key):
            result[key] = row
    return result


def heating_epoch_store_key(row: Mapping[str, Any]) -> str:
    return "|".join((str(row.get("station") or "").upper(), str(row.get("local_date") or ""), str(row.get("station_observed_at_utc") or "")))


def atomic_input_for_cycle(path: Path, opportunities: Mapping[str, Mapping[str, Any]], jump_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Avoid decoding the multi-megabyte passport until an open leg can use TP quotes."""
    highs: dict[tuple[str, str], float] = {}
    for row in jump_rows:
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        value = engine.number(row.get("new_max_native"))
        if all(key) and value is not None:
            highs[key] = max(highs.get(key, value), value)
    needs_quotes = any(
        opportunity.get("status") != "CLOSED_OFFICIAL"
        and (
            opportunity.get("target_reached_at_utc")
            or highs.get((str(opportunity.get("station") or "").upper(), str(opportunity.get("local_date") or "")), float("-inf"))
            >= float(opportunity.get("target_bucket_market_unit") or float("inf"))
        )
        for opportunity in opportunities.values()
    )
    if needs_quotes:
        return engine.read_json(path)
    stat = path.stat()
    return {"capture_generation_id": f"metadata-only:{stat.st_mtime_ns}:{stat.st_size}", "events": []}


def normalized_sizing_rows(rows: list[Mapping[str, Any]], contract: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    allowed = set(contract["execution"]["allowed_sizing_only_reasons"])
    normalized = []
    for raw in rows:
        row = dict(raw)
        reasons = set(row.get("entry_reasons") or [])
        if reasons and not reasons - allowed:
            row["entry_reasons"] = ["order_minimum_not_met"]
        normalized.append(row)
    return normalized


def first_quote_time(rows: list[Mapping[str, Any]]) -> datetime | None:
    values = [engine.parse_time(row.get("quote_captured_at_utc")) for row in rows]
    values = [value for value in values if value is not None]
    return min(values) if values else None


def exact_assessment(rows: list[Mapping[str, Any]], index: Mapping[tuple[str, str, str], Mapping[str, Any]]) -> Mapping[str, Any] | None:
    anchor = next((row for row in rows if row.get("role") == "current_yes"), {})
    key = (str(anchor.get("station") or "").upper(), str(anchor.get("local_date") or ""), str(anchor.get("trigger_observed_at_utc") or ""))
    return index.get(key)


def make_leg(candidate: Mapping[str, Any], predecessor: str | None, *, decision_at: datetime,
             assessment: Mapping[str, Any], owner_proposal_only: bool = False) -> dict[str, Any]:
    row = selector.make_opportunity(candidate)
    leg_id = f"{candidate['economic_opportunity_id']}|{candidate['target_token_id']}"
    dependency_times = [engine.parse_time(candidate.get("entry_quote_captured_at_utc")), engine.parse_time(assessment.get("computed_at_utc"))]
    dependency_times = [value for value in dependency_times if value is not None]
    ready = max(dependency_times) if dependency_times else decision_at
    row.update({
        "schema_version": OPPORTUNITY_SCHEMA, "cohort_id": COHORT_ID, "leg_id": leg_id,
        "replacement_of_leg_id": predecessor, "selection_status": "ACTIVE_SELECTION",
        "target_invalidated_at_utc": None, "decision_at_utc": decision_at.isoformat(),
        "last_dependency_ready_at_utc": ready.isoformat(),
        "ready_to_decision_seconds": max(0.0, (decision_at - ready).total_seconds()),
    })
    if owner_proposal_only:
        policy = row["execution_policies"][POLICY]
        policy["status"] = "OWNER_PROPOSAL_READY"
        row["status"] = "OWNER_PROPOSAL_PENDING"
        row["selection_status"] = "OWNER_PROPOSAL_READY"
    return row


def report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    rows = list((state.get("opportunities") or {}).values())
    line = engine.lane_summary(rows, POLICY)
    risks = {str(row.get("economic_opportunity_id") or "") for row in rows}
    latencies = sorted(float(row.get("ready_to_decision_seconds") or 0) for row in rows)
    return {
        "schema_version": REPORT_SCHEMA, "cohort_id": COHORT_ID,
        "activation_boundary_utc": state["activation_boundary_utc"], "generated_at_utc": reference.isoformat(),
        "economic_station_day_risks": len(risks), "paper_legs": len(rows), "pending": len(state.get("pending") or {}),
        "execution_line": line, "official_settlement": line["HOLD_OFFICIAL"],
        "realized_paper_tp": {name: line[name] for name in ("TP25", "TP50", "TP90")},
        "open_mark": {"positions": sum(row.get("status") == "OPEN" for row in rows), "not_added_to_official_or_tp": True},
        "latency": {"samples": len(latencies), "median_ready_to_decision_seconds": latencies[len(latencies)//2] if latencies else None, "max_ready_to_decision_seconds": latencies[-1] if latencies else None},
        "cumulative_diagnostics": state.get("cumulative_diagnostics"), "last_diagnostics": state.get("last_diagnostics"),
        "review": {"status": "COLLECTING", "profit_proven": False, "reasons": ["minimum_independent_official_closes_not_reached", "official_pnl_without_largest_winner_not_positive"]},
        "aggregation_contract": {"legs_share_station_day_economic_risk": True, "cross_strategy_totals_forbidden": True, "not_additive_with": contract["reporting"]["not_additive_with"]},
        "safety": dict(SAFETY),
    }


def proposal_hot_state(state: Mapping[str, Any]) -> dict[str, Any]:
    """Publish only active owner proposals for the downstream hot path.

    The sealed full state remains the evidence/history source of truth.  The
    proposal board does not need historical heating epochs, terminal IDs, or
    filled/closed positions on every run.
    """
    opportunities = {
        key: dict(value)
        for key, value in (state.get("opportunities") or {}).items()
        if isinstance(value, Mapping)
        and ((value.get("execution_policies") or {}).get(POLICY) or {}).get("status")
        == "OWNER_PROPOSAL_READY"
    }
    return {
        "schema_version": "causal_transaction_orchestrator_state_v1",
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "state_integrity_sha256": state.get("state_integrity_sha256"),
        "opportunities": opportunities,
        "summary": {"owner_proposal_ready": len(opportunities)},
        "safety": dict(SAFETY),
    }


def process_cycle(jump_rows: list[Mapping[str, Any]], heating_rows: list[Mapping[str, Any]], atomic: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str, *, reference: datetime, new_entries_allowed: bool = True, owner_proposal_only: bool = False, token_settlements: Mapping[str, tuple[float, str | None]] | None = None) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = engine.parse_time(current["activation_boundary_utc"]); assert boundary
    baseline_ids = set(current.get("baseline_observation_ids") or [])
    terminal = set(current.get("terminal_observation_ids") or []) - baseline_ids
    pending = {key: dict(value) for key, value in (current.get("pending") or {}).items()}
    opportunities = {key: dict(value) for key, value in (current.get("opportunities") or {}).items()}
    cumulative = dict(current.get("cumulative_diagnostics") or {})
    cumulative["terminal_rejections"] = dict(cumulative.get("terminal_rejections") or {})
    events: list[dict[str, Any]] = []
    rejection_counts: Counter[str] = Counter()
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in jump_rows:
        oid = str(row.get("observation_id") or "")
        signal = engine.parse_time(row.get("trigger_observed_at_utc"))
        if oid and oid not in terminal and signal and signal > boundary:
            groups[str(row.get("request_id") or "")].append(row)
    highs: dict[tuple[str, str], float] = {}
    for row in jump_rows:
        key = (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        high = engine.number(row.get("new_max_native"))
        if all(key) and high is not None:
            highs[key] = max(highs.get(key, high), high)
    for leg_id, opportunity in opportunities.items():
        high = highs.get((opportunity["station"], opportunity["local_date"]))
        if high is not None and high >= float(opportunity["target_bucket_market_unit"]) and opportunity.get("target_reached_at_utc") is None:
            opportunity["target_reached_at_utc"] = reference.isoformat(); opportunity["selection_status"] = "TARGET_REACHED_AVAILABLE_FOR_REOPEN"
            events.append({"event": "TARGET_REACHED", "leg_id": leg_id, "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
    heating_store = {key: dict(value) for key, value in (current.get("heating_epoch_store") or {}).items() if isinstance(value, Mapping)}
    for row in heating_rows:
        key = heating_epoch_store_key(row)
        if key.count("|") == 2 and not key.startswith("|") and not key.endswith("|"):
            heating_store[key] = dict(row)
    epoch_index = heating_epoch_index(list(heating_store.values()))
    transient = set(contract["retry"]["transient_reasons"])
    ttl = timedelta(seconds=int(contract["retry"]["ttl_seconds_from_first_causal_quote"]))
    max_attempts = int(contract["retry"]["maximum_attempts"])
    if new_entries_allowed:
        for request_id, raw_rows in groups.items():
            rows = normalized_sizing_rows(raw_rows, contract)
            assessment = exact_assessment(rows, epoch_index)
            candidate, reason = selector.candidate_from_group(rows, assessment, contract, boundary)
            ids = {str(row.get("observation_id") or "") for row in rows if row.get("observation_id")}
            first_quote = first_quote_time(rows)
            slot = pending.get(request_id) or {"request_id": request_id, "first_seen_at_utc": reference.isoformat(), "first_causal_quote_at_utc": first_quote.isoformat() if first_quote else None, "attempts": 0}
            slot["attempts"] = int(slot.get("attempts") or 0) + 1; slot["last_attempt_at_utc"] = reference.isoformat(); slot["last_reason"] = reason
            expires = first_quote + ttl if first_quote else reference + ttl
            exhausted = reference > expires or slot["attempts"] >= max_attempts
            if candidate is None and reason in transient and not exhausted:
                created = request_id not in pending; pending[request_id] = slot
                if created: cumulative["pending_created"] = int(cumulative.get("pending_created") or 0) + 1
                events.append({"event": "PENDING_DEPENDENCY_CREATED" if created else "PENDING_RETRIED", "request_id": request_id, "reason": reason, "attempt": slot["attempts"], "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
                continue
            if candidate is None:
                final_reason = "TIMING_NO_EVIDENCE" if reason in transient else reason
                terminal |= ids; pending.pop(request_id, None); rejection_counts[final_reason] += 1
                cumulative["terminal_rejections"][final_reason] = int(cumulative["terminal_rejections"].get(final_reason) or 0) + 1
                if final_reason == "TIMING_NO_EVIDENCE": cumulative["timing_no_evidence"] = int(cumulative.get("timing_no_evidence") or 0) + 1
                events.append({"event": final_reason, "request_id": request_id, "reason": reason, "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
                continue
            prior = reopen.station_day_rows(opportunities, candidate["economic_opportunity_id"])
            predecessor, replacement_reason = reopen.replacement_predecessor(prior, candidate)
            if replacement_reason not in {"initial_leg", "replacement_allowed"}:
                terminal |= ids; pending.pop(request_id, None); rejection_counts[replacement_reason] += 1
                cumulative["terminal_rejections"][replacement_reason] = int(cumulative["terminal_rejections"].get(replacement_reason) or 0) + 1
                events.append({"event": "TERMINAL_REJECTION", "request_id": request_id, "reason": replacement_reason, "at_utc": reference.isoformat(), "cohort_id": COHORT_ID})
                continue
            if predecessor:
                opportunities[predecessor]["selection_status"] = "SUPERSEDED_INVALIDATED"
            leg = make_leg(candidate, predecessor, decision_at=reference, assessment=assessment or {},
                           owner_proposal_only=owner_proposal_only)
            opportunities[leg["leg_id"]] = leg; terminal |= ids
            if request_id in pending: cumulative["pending_recovered"] = int(cumulative.get("pending_recovered") or 0) + 1
            pending.pop(request_id, None)
            counter = "owner_proposals" if owner_proposal_only else "entries"
            cumulative[counter] = int(cumulative.get(counter) or 0) + 1
            events.append({"event": "OWNER_PROPOSAL_FROZEN" if owner_proposal_only else "ENTRY_FROZEN",
                           "request_id": request_id, "leg_id": leg["leg_id"],
                           "replacement_of_leg_id": predecessor, "at_utc": reference.isoformat(),
                           "cohort_id": COHORT_ID})
    quotes = engine.all_current_quotes(atomic)
    for leg_id, opportunity in opportunities.items():
        policy = opportunity["execution_policies"][POLICY]
        if policy.get("status") != "FILLED":
            continue
        if opportunity.get("target_reached_at_utc"):
            for lane in policy.get("exit_lanes", {}).values():
                if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED": lane["status"] = "ACTIVE"
            for event in engine.update_tp_lanes(policy, quotes.get(str(opportunity.get("target_token_id") or "")), bridge.exit_engine_contract(contract)):
                events.append({**event, "event": "TP_EXECUTED", "leg_id": leg_id, "cohort_id": COHORT_ID})
        settlement = (token_settlements or {}).get(str(opportunity.get("target_token_id") or ""))
        if settlement and opportunity.get("status") != "CLOSED_OFFICIAL":
            payout, closed_at = settlement; closed = engine.parse_time(closed_at); entered = engine.parse_time(policy.get("entered_at_utc"))
            if payout in {0.0, 1.0} and closed and entered and entered <= closed <= reference:
                shares = engine.number(policy.get("shares")); total = engine.number(policy.get("entry_total_cost_usd"))
                if shares is not None and total is not None:
                    pnl = shares * payout - total; policy["exit_lanes"]["HOLD_OFFICIAL"].update({"status": "CLOSED_OFFICIAL", "closed_at_utc": closed.isoformat(), "winner": payout == 1.0, "official_token_payout": payout, "realized_pnl_usd": round(pnl, 8), "settlement_identity": "EXACT_TARGET_TOKEN"}); opportunity["status"] = "CLOSED_OFFICIAL"
                    events.append({"event": "OFFICIAL_CLOSED", "leg_id": leg_id, "pnl_usd": round(pnl, 8), "at_utc": closed.isoformat(), "cohort_id": COHORT_ID})
    baseline_count = int(current.get("baseline_observation_count") or len(baseline_ids))
    baseline_sha = current.get("baseline_observation_ids_sha256") or engine.digest(sorted(baseline_ids))
    entry_mode = "CLOSEOUT_ONLY" if not new_entries_allowed else (
        "OWNER_PROPOSAL_ONLY" if owner_proposal_only else "FORWARD_ENTRIES_ENABLED")
    next_state = seal({**unsigned(current), "baseline_observation_ids": [], "baseline_observation_count": baseline_count, "baseline_observation_ids_sha256": baseline_sha, "terminal_observation_ids": sorted(terminal), "pending": pending, "opportunities": opportunities, "heating_epoch_store": heating_store, "last_atomic_generation_id": atomic.get("capture_generation_id"), "cumulative_diagnostics": cumulative, "last_diagnostics": {"status": "PROCESSED", "candidate_groups": len(groups), "pending": len(pending), "new_events": len(events), "rejection_counts": dict(sorted(rejection_counts.items()))}, "updated_at_utc": reference.isoformat(), "entry_mode": entry_mode, "safety": dict(SAFETY)})
    return next_state, report(next_state, contract, reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/causal_transaction_orchestrator_v1.json")
    parser.add_argument("--jump-journal-dir", type=Path, default=ROOT / "outputs/station_max_jump_forward_cohort_v1")
    parser.add_argument("--heating-journal", type=Path, default=ROOT / "outputs/fast_causal_heating_v1/journal.jsonl")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--settlement-cache", type=Path, default=ROOT / "outputs/pair_market_settlement_cache.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/causal_transaction_orchestrator_v1")
    parser.add_argument("--initialize", action="store_true"); parser.add_argument("--closeout-only", action="store_true")
    parser.add_argument("--owner-proposal-only", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    contract, digest = load_contract(args.contract); state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists(): raise ValueError("refusing to overwrite causal orchestrator state")
        state = initialize_state(digest, bridge.load_all_jump_journal_ids(args.jump_journal_dir), reference=now)
        engine.atomic_json(args.output_dir / "proposal_hot_state.json", proposal_hot_state(state)); engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", report(state, contract, now))
        print(engine.canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY})); return 0
    current = engine.read_json(state_path); boundary = engine.parse_time(current.get("activation_boundary_utc"))
    if boundary is None: raise ValueError("causal orchestrator activation boundary invalid")
    rows = load_actionable_jump_rows(
        args.jump_journal_dir,
        boundary=boundary,
        state=current,
    )
    wanted = {str(row.get("target_token_id") or "") for row in (current.get("opportunities") or {}).values() if isinstance(row, Mapping) and row.get("status") != "CLOSED_OFFICIAL"}
    settlement_mtime = args.settlement_cache.stat().st_mtime_ns if args.settlement_cache.exists() else None
    settlement_changed = settlement_mtime != current.get("settlement_cache_mtime_ns")
    heating_rows, heating_offset = read_jsonl_since(
        args.heating_journal,
        int(current.get("heating_journal_offset_bytes") or 0),
        boundary=boundary,
    )
    atomic = atomic_input_for_cycle(args.atomic, current.get("opportunities") or {}, rows)
    settlements = bridge.load_token_settlements(args.settlement_cache, wanted) if settlement_changed else {}
    if args.closeout_only and args.owner_proposal_only:
        raise ValueError("closeout-only and owner-proposal-only are mutually exclusive")
    state, latest, events = process_cycle(rows, heating_rows, atomic, current, contract, digest,
        reference=now, new_entries_allowed=not args.closeout_only,
        owner_proposal_only=args.owner_proposal_only, token_settlements=settlements)
    state = seal({**unsigned(state), "heating_journal_offset_bytes": heating_offset, "settlement_cache_mtime_ns": settlement_mtime})
    engine.append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events); engine.atomic_json(args.output_dir / "proposal_hot_state.json", proposal_hot_state(state)); engine.atomic_json(state_path, state); engine.atomic_json(args.output_dir / "latest.json", latest)
    print(engine.canonical({"journal_events": len(events), "paper_legs": latest["paper_legs"], "pending": latest["pending"], **SAFETY})); return 0


if __name__ == "__main__":
    raise SystemExit(main())
