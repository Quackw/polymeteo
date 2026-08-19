#!/usr/bin/env python3
"""Track causal next-listed-bucket paper entries through hit and settlement.

This is an isolated forward observer.  It consumes frozen station-max jump
receipts plus the current atomic snapshot.  It cannot authorize Airport
Transition, send Telegram, place orders, or mutate live/risk state.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.degree_transition_shadow_contract import taker_fee


CONTRACT_SCHEMA = "station_jump_transition_lifecycle_contract_v1"
STATE_SCHEMA = "station_jump_transition_lifecycle_state_v1"
REPORT_SCHEMA = "station_jump_transition_lifecycle_report_v1"
OBSERVATION_SCHEMA = "station_jump_transition_market_observation_v1"
MAX_TEMPERATURE_ROUNDING_EPSILON_C = 0.001
ACTION_SCHEMA = "station_jump_transition_paper_action_v1"
SOURCE_RECEIPT_SCHEMA = "station_max_jump_forward_observation_v1"
SOURCE_STATE_SCHEMA = "station_max_jump_forward_state_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(value.rstrip() + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: list[Mapping[str, Any]]) -> int:
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    with os.fdopen(descriptor, "ab") as stream:
        for row in rows:
            stream.write((canonical(row) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    return len(rows)


def read_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("unsupported transition lifecycle contract")
    if contract.get("safety") != SAFETY:
        raise ValueError("transition lifecycle safety mismatch")
    entry = contract.get("entry") or {}
    if entry.get("source_role") != "higher_step_1_yes":
        raise ValueError("transition lifecycle must remain next-listed-bucket YES")
    if entry.get("source_strategy_id") != "JUMP_PLUS_1_YES":
        raise ValueError("transition lifecycle strategy mismatch")
    if number(entry.get("maximum_average_ask")) is None:
        raise ValueError("transition maximum ask missing")
    exit_contract = contract.get("exit") or {}
    if number(exit_contract.get("fee_rate")) != 0.05:
        raise ValueError("transition exit fee must remain 5%")
    if exit_contract.get("policy_id") != "FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1":
        raise ValueError("transition exit policy changed")
    if sorted(exit_contract.get("horizon_minutes") or []) != [15, 30, 60]:
        raise ValueError("transition horizons changed")
    return contract, sha256_json(contract)


def _receipt_valid(receipt: Mapping[str, Any]) -> bool:
    if receipt.get("schema_version") != SOURCE_RECEIPT_SCHEMA:
        return False
    digest = str(receipt.get("receipt_sha256") or "")
    unsigned = {key: value for key, value in receipt.items() if key != "receipt_sha256"}
    return len(digest) == 64 and digest == sha256_json(unsigned)


def initialize_state(
    source_state: Mapping[str, Any], contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    observations = source_state.get("observations_by_id") or {}
    preexisting = sorted(str(key) for key in observations if key)
    return {
        "schema_version": STATE_SCHEMA,
        "cohort_id": "station_jump_transition_lifecycle_v1",
        "activation_boundary_utc": reference.isoformat(),
        "forward_scoring_boundary_utc": reference.isoformat(),
        "initialized_at_utc": reference.isoformat(),
        "contract_sha256": contract_sha256,
        "seen_source_observation_ids": preexisting,
        "preexisting_source_observation_count": len(preexisting),
        "evaluations_by_observation_id": {},
        "active_positions": {},
        "closed_positions": {},
        "shadow_learning_positions": {},
        "seen_market_observation_ids": [],
        "quarantined_preboundary_source_observation_ids": [],
        "all_preexisting_sources_excluded": True,
        "safety": dict(SAFETY),
    }


def migrate_contract_prospectively(
    state: Mapping[str, Any], source_state: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    """Change the research entry boundary without replaying earlier receipts."""

    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("transition lifecycle migration state schema mismatch")
    if source_state.get("schema_version") != SOURCE_STATE_SCHEMA:
        raise ValueError("transition lifecycle migration source schema mismatch")
    if state.get("active_positions") or state.get("closed_positions"):
        raise ValueError("contract migration requires an empty lifecycle portfolio")
    previous_digest = str(state.get("contract_sha256") or "")
    if not previous_digest or previous_digest == contract_sha256:
        raise ValueError("transition lifecycle contract migration is not required")
    migrated = dict(state)
    seen = set(migrated.get("seen_source_observation_ids") or [])
    seen.update(
        str(key) for key in (source_state.get("observations_by_id") or {}) if key
    )
    history = list(migrated.get("contract_migrations") or [])
    history.append({
        "migrated_at_utc": reference.isoformat(),
        "previous_contract_sha256": previous_digest,
        "new_contract_sha256": contract_sha256,
        "preexisting_source_receipts_excluded": len(seen),
        "reason": "prospective_heating_limited_forward_paper_variant",
        "decision_influence": False,
    })
    migrated.update({
        "contract_sha256": contract_sha256,
        "forward_scoring_boundary_utc": reference.isoformat(),
        "seen_source_observation_ids": sorted(seen),
        "contract_migrations": history,
        "prospective_contract_migration_no_backfill": True,
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return migrated


def _forward_scoring_boundary(state: Mapping[str, Any]) -> datetime:
    """Return the latest prospective boundary that may authorize scoring."""

    candidates = [
        parse_time(state.get("activation_boundary_utc")),
        parse_time(state.get("forward_scoring_boundary_utc")),
    ]
    candidates.extend(
        parse_time(row.get("migrated_at_utc"))
        for row in state.get("contract_migrations") or []
        if isinstance(row, Mapping)
    )
    proven = [row for row in candidates if row is not None]
    if not proven:
        raise ValueError("transition forward scoring boundary missing")
    return max(proven)


def _entry_evaluation(
    receipt: Mapping[str, Any], contract: Mapping[str, Any], activation: datetime,
) -> dict[str, Any]:
    reasons: list[str] = []
    entry = contract["entry"]
    if not _receipt_valid(receipt):
        reasons.append("source_receipt_integrity_not_proven")
    if receipt.get("safety") not in (None, SAFETY):
        reasons.append("source_safety_mismatch")
    for key, expected in SAFETY.items():
        if receipt.get(key) != expected:
            reasons.append(f"source_safety_field_mismatch:{key}")
    if receipt.get("role") != entry["source_role"]:
        reasons.append("not_transition_source_role")
    if receipt.get("strategy_id") != entry["source_strategy_id"]:
        reasons.append("transition_source_strategy_mismatch")
    source_entry_reasons = [
        str(reason) for reason in receipt.get("entry_reasons") or [] if reason
    ]
    if receipt.get("entry_status") != "PAPER_ENTRY" or source_entry_reasons:
        reasons.append("source_entry_not_executable")
        reasons.extend(f"source:{reason}" for reason in source_entry_reasons)
    entered = parse_time(receipt.get("quote_captured_at_utc"))
    if entered is None or entered < activation:
        reasons.append("source_entry_precedes_lifecycle_activation")
    if str(receipt.get("side") or "") != "YES":
        reasons.append("transition_side_not_yes")
    if not str(receipt.get("token_id") or ""):
        reasons.append("transition_token_missing")
    current_max = number(receipt.get("new_max_native"))
    candidate = number(receipt.get("bucket_market_unit"))
    if current_max is None or candidate is None or candidate <= current_max:
        reasons.append("candidate_not_above_trigger_max")
    context = receipt.get("transition_context") or {}
    if context.get("schema_version") != "station_jump_transition_context_v1":
        reasons.append("transition_context_schema_mismatch")
    if context.get("status") != "PROVEN" or context.get("reasons"):
        reasons.append("transition_context_not_proven")
    if context.get("phase") not in set(entry["allowed_phases"]):
        reasons.append("transition_phase_not_allowed")
    if context.get("fifth_layer_verdict") not in set(
        entry["allowed_fifth_layer_verdicts"]
    ):
        reasons.append("transition_heating_not_confirmed")
    average = number(receipt.get("entry_average_ask"))
    if average is None or average > float(entry["maximum_average_ask"]):
        reasons.append("transition_entry_price_above_cap")
    if entry.get("requires_entry_bid") is True and number(receipt.get("entry_best_bid")) is None:
        reasons.append("transition_entry_bid_missing")
    shares = number(receipt.get("shares"))
    total_cost = number(receipt.get("entry_total_cost_usd"))
    minimum = number(receipt.get("order_min_size"))
    if shares is None or total_cost is None or minimum is None or shares + 1e-9 < minimum:
        reasons.append("transition_entry_size_not_exchange_valid")
    evaluation_id = str(receipt.get("observation_id") or "")
    return {
        "schema_version": "station_jump_transition_entry_evaluation_v1",
        "evaluation_id": evaluation_id,
        "status": "PAPER_ENTRY" if not reasons else "REJECTED",
        "reasons": sorted(set(reasons)),
        "station": receipt.get("station"),
        "local_date": receipt.get("local_date"),
        "token_id": receipt.get("token_id"),
        "bucket_label": receipt.get("bucket_label"),
        "bucket_market_unit": receipt.get("bucket_market_unit"),
        "entry_average_ask": receipt.get("entry_average_ask"),
        "entry_best_bid": receipt.get("entry_best_bid"),
        "transition_context": context,
        "terminal_probability_reference_only": receipt.get(
            "phase_strategy_weather_probability"
        ),
        "transition_probability": None,
        "transition_probability_status": "COLLECTING_FORWARD_OUTCOMES",
        "monetary_permission": False,
        **SAFETY,
    }


def _position(receipt: Mapping[str, Any], evaluation: Mapping[str, Any]) -> dict[str, Any]:
    position_id = hashlib.sha256(
        f"{receipt.get('observation_id')}|transition_lifecycle_v1".encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": "station_jump_transition_position_v1",
        "position_id": position_id,
        "source_observation_id": receipt.get("observation_id"),
        "station": receipt.get("station"),
        "city": receipt.get("city"),
        "local_date": receipt.get("local_date"),
        "event_slug": receipt.get("event_slug"),
        "side": "YES",
        "bucket_label": receipt.get("bucket_label"),
        "bucket_market_unit": receipt.get("bucket_market_unit"),
        "market_unit": receipt.get("market_unit"),
        "token_id": receipt.get("token_id"),
        "entry_at_utc": receipt.get("quote_captured_at_utc"),
        "entry_average_ask": receipt.get("entry_average_ask"),
        "entry_best_bid": receipt.get("entry_best_bid"),
        "entry_total_cost_usd": receipt.get("entry_total_cost_usd"),
        "shares": receipt.get("shares"),
        "order_min_size": receipt.get("order_min_size"),
        "trigger_max_native": receipt.get("new_max_native"),
        "transition_context": evaluation.get("transition_context"),
        "policy_id": "FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1",
        "status": "ACTIVE",
        "first_hit_source_observed_at_utc": None,
        "first_hit_known_at_utc": None,
        "first_hit_source_request_id": None,
        "last_proven_observation": None,
        "observation_count": 0,
        "horizon_outcomes": {},
        "paper_exit": None,
        "official_settlement": None,
        "monetary_permission": False,
        **SAFETY,
    }


def _ask_fill(asks: Any, target_cost: float) -> tuple[float, float, float] | None:
    levels: list[tuple[float, float]] = []
    for row in asks if isinstance(asks, list) else []:
        if not isinstance(row, Mapping):
            continue
        price, size = number(row.get("price")), number(row.get("size"))
        if price is not None and size is not None and 0.0 < price < 1.0 and size > 0.0:
            levels.append((price, size))
    remaining, shares, cost = target_cost, 0.0, 0.0
    for price, size in sorted(levels):
        take = min(size, remaining / price)
        shares += take
        cost += take * price
        remaining -= take * price
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or shares <= 0.0:
        return None
    return shares, cost / shares, cost


def _shadow_learning_position(
    receipt: Mapping[str, Any], evaluation: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Keep an exact executable counterfactual outside paper/official PnL."""

    reasons = {str(value) for value in receipt.get("entry_reasons") or []}
    allowed = {
        "producer_validation_not_proven",
        "producer_validation:atomic_event_source_incomplete",
        "one_dollar_ask_not_fully_filled",
        "order_minimum_not_met",
    }
    if not reasons or not reasons.issubset(allowed):
        return None
    if not str(receipt.get("token_id") or "") or not str(receipt.get("book_hash") or ""):
        return None
    best_ask = number(receipt.get("entry_best_ask"))
    minimum = number(receipt.get("order_min_size"))
    if best_ask is None or minimum is None or minimum <= 0.0:
        return None
    requested = max(1.0, minimum * best_ask)
    fill = _ask_fill(receipt.get("entry_asks_top"), requested)
    if fill is None:
        return None
    shares, average, cost = fill
    if shares + 1e-9 < minimum:
        return None
    fee = taker_fee(shares, average, 0.05)
    position_id = hashlib.sha256(
        f"{receipt.get('observation_id')}|shadow_learning_v1".encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": "station_jump_transition_shadow_learning_position_v1",
        "position_id": position_id,
        "source_observation_id": receipt.get("observation_id"),
        "station": receipt.get("station"),
        "city": receipt.get("city"),
        "local_date": receipt.get("local_date"),
        "event_slug": receipt.get("event_slug"),
        "side": "YES",
        "bucket_label": receipt.get("bucket_label"),
        "bucket_market_unit": receipt.get("bucket_market_unit"),
        "market_unit": receipt.get("market_unit"),
        "token_id": receipt.get("token_id"),
        "entry_at_utc": receipt.get("quote_captured_at_utc"),
        "entry_average_ask": round(average, 8),
        "entry_best_bid": receipt.get("entry_best_bid"),
        "entry_total_cost_usd": round(cost + fee, 8),
        "shares": round(shares, 8),
        "order_min_size": minimum,
        "adaptive_minimum_order_used": requested > 1.0,
        "trigger_max_native": receipt.get("new_max_native"),
        "transition_context": evaluation.get("transition_context"),
        "canonical_rejection_reasons": evaluation.get("reasons"),
        "source_envelope_reasons": sorted(reasons),
        "status": "ACTIVE_SHADOW_LEARNING",
        "last_observation": None,
        "observation_count": 0,
        "economic_overlap_group": f"{receipt.get('station')}|{receipt.get('local_date')}",
        "official_pnl_eligible": False,
        "paper_pnl_eligible": False,
        "monetary_permission": False,
        **SAFETY,
    }


def _atomic_event(
    atomic: Mapping[str, Any], position: Mapping[str, Any], *, reference: datetime,
    max_age_seconds: float,
) -> tuple[Mapping[str, Any] | None, list[str]]:
    reasons: list[str] = []
    generation = str(atomic.get("capture_generation_id") or "")
    if not generation:
        reasons.append("atomic_generation_missing")
    events = [
        event for event in atomic.get("events") or []
        if isinstance(event, Mapping)
        and str(event.get("icao") or "").upper() == str(position.get("station") or "").upper()
        and str(event.get("local_date") or "") == str(position.get("local_date") or "")
    ]
    if len(events) != 1:
        reasons.append("atomic_station_date_missing_or_duplicate")
        return None, reasons
    event = events[0]
    if event.get("source_status") != "complete":
        reasons.append("atomic_event_source_incomplete")
    if str(event.get("capture_generation_id") or "") != generation:
        reasons.append("atomic_event_generation_mismatch")
    captured = parse_time(event.get("captured_at_utc"))
    entered = parse_time(position.get("entry_at_utc"))
    if captured is None or captured > reference:
        reasons.append("atomic_event_clock_invalid")
    elif entered is None or captured < entered:
        reasons.append("atomic_event_precedes_transition_entry")
    elif (reference - captured).total_seconds() > max_age_seconds:
        reasons.append("atomic_event_stale")
    return event, sorted(set(reasons))


def _bid_fill(bids: Any, shares: float) -> tuple[float, float] | None:
    if not isinstance(bids, list) or shares <= 0.0:
        return None
    remaining = shares
    proceeds = 0.0
    filled = 0.0
    levels: list[tuple[float, float]] = []
    for row in bids:
        if not isinstance(row, Mapping):
            continue
        price = number(row.get("price"))
        size = number(row.get("size"))
        if price is None or size is None or not (0.0 < price < 1.0) or size <= 0.0:
            continue
        levels.append((price, size))
    for price, size in sorted(levels, reverse=True):
        take = min(size, remaining)
        proceeds += take * price
        filled += take
        remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or filled <= 0.0:
        return None
    return proceeds / filled, proceeds


def _observe(
    atomic: Mapping[str, Any], position: Mapping[str, Any], contract: Mapping[str, Any],
    *, reference: datetime,
) -> dict[str, Any]:
    event, reasons = _atomic_event(
        atomic, position, reference=reference,
        max_age_seconds=float(contract["exit"]["maximum_atomic_age_seconds"]),
    )
    event = event or {}
    generation = str(event.get("capture_generation_id") or atomic.get("capture_generation_id") or "")
    rows = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping)
        and str(row.get("token_id") or "") == str(position.get("token_id") or "")
        and str(row.get("side") or "") == "YES"
        and str(row.get("bucket_label") or "") == str(position.get("bucket_label") or "")
    ]
    if len(rows) != 1:
        reasons.append("exact_token_book_missing_or_duplicate")
        quote: Mapping[str, Any] = {}
    else:
        quote = rows[0]
        if str(quote.get("capture_generation_id") or "") != generation:
            reasons.append("quote_generation_mismatch")
        quote_capture = parse_time(quote.get("captured_at_utc"))
        event_capture = parse_time(event.get("captured_at_utc"))
        entered = parse_time(position.get("entry_at_utc"))
        if (
            quote_capture is None or event_capture is None or entered is None
            or quote_capture < entered or quote_capture > event_capture
        ):
            reasons.append("quote_clock_outside_entry_event_window")
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    running_c = number(
        weather.get("operational_running_daily_max_c")
        if weather.get("operational_running_daily_max_c") is not None
        else weather.get("running_daily_max_c")
    )
    source_observed = parse_time(weather.get("source_observed_at_utc"))
    event_capture = parse_time(event.get("captured_at_utc"))
    if running_c is None:
        reasons.append("running_station_max_missing")
    if source_observed is None or event_capture is None or source_observed > event_capture:
        reasons.append("station_source_clock_noncausal")
    unit = str(position.get("market_unit") or "")
    running_native = (
        running_c * 9.0 / 5.0 + 32.0 if running_c is not None and unit == "F"
        else running_c
    )
    candidate = number(position.get("bucket_market_unit"))
    rounding_epsilon_native = (
        MAX_TEMPERATURE_ROUNDING_EPSILON_C * 9.0 / 5.0
        if unit == "F"
        else MAX_TEMPERATURE_ROUNDING_EPSILON_C
    )
    reached = (
        running_native is not None and candidate is not None
        and running_native + rounding_epsilon_native >= candidate
    )
    shares = number(position.get("shares"))
    bid_fill = _bid_fill(quote.get("bids_top"), shares or 0.0)
    best_bid = number(quote.get("best_bid"))
    bid_prices = [
        number(row.get("price"))
        for row in quote.get("bids_top") or []
        if isinstance(row, Mapping) and number(row.get("price")) is not None
    ]
    if best_bid is None or not bid_prices or abs(best_bid - max(bid_prices)) > 1e-9:
        reasons.append("bid_ladder_inconsistent")
    average_bid = bid_fill[0] if bid_fill else None
    gross = bid_fill[1] if bid_fill else None
    exit_fee = (
        taker_fee(shares, average_bid, float(contract["exit"]["fee_rate"]))
        if shares is not None and average_bid is not None
        else None
    )
    total_cost = number(position.get("entry_total_cost_usd"))
    pnl = (
        gross - exit_fee - total_cost
        if gross is not None and exit_fee is not None and total_cost is not None
        else None
    )
    captured_at = event.get("captured_at_utc")
    observation_id = hashlib.sha256(
        f"{position.get('position_id')}|{generation}|{captured_at}".encode("utf-8")
    ).hexdigest()
    return {
        "schema_version": OBSERVATION_SCHEMA,
        "observation_id": observation_id,
        "position_id": position.get("position_id"),
        "station": position.get("station"),
        "local_date": position.get("local_date"),
        "token_id": position.get("token_id"),
        "capture_generation_id": generation or None,
        "captured_at_utc": captured_at,
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "running_station_max_c": running_c,
        "running_station_max_market_unit": running_native,
        "candidate_bucket_market_unit": candidate,
        "candidate_degree_reached": reached,
        "source_observed_at_utc": weather.get("source_observed_at_utc"),
        "best_bid": best_bid,
        "bids_top": quote.get("bids_top") if isinstance(quote.get("bids_top"), list) else [],
        "exit_fully_filled": bid_fill is not None,
        "exit_average_bid": average_bid,
        "exit_gross_proceeds_usd": gross,
        "exit_fee_usd": exit_fee,
        "exit_pnl_after_all_costs_usd": pnl,
        "observed_at_utc": reference.isoformat(),
        "decision_influence": False,
        **SAFETY,
    }


def _update_horizons(position: dict[str, Any], *, reference: datetime) -> None:
    entered = parse_time(position.get("entry_at_utc"))
    last = position.get("last_proven_observation") or {}
    last_at = parse_time(last.get("captured_at_utc"))
    hit_at = parse_time(position.get("first_hit_source_observed_at_utc"))
    if entered is None:
        return
    outcomes = dict(position.get("horizon_outcomes") or {})
    for minutes in (15, 30, 60):
        key = str(minutes)
        deadline = entered + timedelta(minutes=minutes)
        if key in outcomes or reference < deadline:
            continue
        if last_at is None or last_at < deadline:
            outcomes[key] = {
                "status": "NO_EVIDENCE",
                "reason": "no_proven_observation_at_or_after_horizon",
                "deadline_utc": deadline.isoformat(),
            }
        else:
            outcomes[key] = {
                "status": "PROVEN",
                "deadline_utc": deadline.isoformat(),
                "candidate_degree_reached": hit_at is not None and hit_at <= deadline,
            }
    position["horizon_outcomes"] = outcomes


def _scorecards(positions: list[Mapping[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for minutes in (15, 30, 60):
        values = [
            (row.get("horizon_outcomes") or {}).get(str(minutes)) or {}
            for row in positions
        ]
        proven = [row for row in values if row.get("status") == "PROVEN"]
        hits = sum(row.get("candidate_degree_reached") is True for row in proven)
        result[str(minutes)] = {
            "status": "PROVEN" if proven else "NO_EVIDENCE",
            "scored": len(proven),
            "hits": hits,
            "misses": len(proven) - hits,
            "empirical_hit_rate": round(hits / len(proven), 8) if proven else None,
            "decision_influence": False,
        }
    return result


def _source_hit(
    source_state: Mapping[str, Any], position: Mapping[str, Any],
    *, receipt_index: Mapping[
        tuple[str, str, str],
        list[tuple[datetime, datetime, float, Mapping[str, Any]]],
    ] | None = None,
) -> dict[str, Any] | None:
    """Find the first later max-jump receipt that causally reaches the bucket."""

    entered = parse_time(position.get("entry_at_utc"))
    candidate = number(position.get("bucket_market_unit"))
    if entered is None or candidate is None:
        return None
    if receipt_index is None:
        receipt_index = _build_source_hit_index(source_state)
    key = (
        str(position.get("station") or "").upper(),
        str(position.get("local_date") or ""),
        str(position.get("market_unit") or ""),
    )
    matches = [
        (known, observed, receipt)
        for known, observed, reached_max, receipt in receipt_index.get(key, [])
        if reached_max + 1e-6 >= candidate and known >= entered
    ]
    if not matches:
        return None
    known, observed, receipt = min(matches, key=lambda row: (row[0], row[1]))
    return {
        "source_observed_at_utc": observed.isoformat(),
        "known_at_utc": known.isoformat(),
        "source_request_id": receipt.get("request_id"),
        "reached_max_native": receipt.get("new_max_native"),
    }


def _build_source_hit_index(
    source_state: Mapping[str, Any],
) -> dict[
    tuple[str, str, str],
    list[tuple[datetime, datetime, float, Mapping[str, Any]]],
]:
    """Verify each source receipt once and index its causal hit identity.

    The previous lifecycle verified every receipt again for every active
    position.  That was evidence-equivalent but quadratic as the append-only
    source state grew.  This index preserves fail-closed receipt validation
    while bounding it to one verification per source receipt per cycle.
    """

    index: dict[
        tuple[str, str, str],
        list[tuple[datetime, datetime, float, Mapping[str, Any]]],
    ] = defaultdict(list)
    for receipt in (source_state.get("observations_by_id") or {}).values():
        if not isinstance(receipt, Mapping) or not _receipt_valid(receipt):
            continue
        reached_max = number(receipt.get("new_max_native"))
        observed = parse_time(receipt.get("trigger_observed_at_utc"))
        known = parse_time(receipt.get("trigger_captured_at_utc"))
        if (
            reached_max is None or observed is None or known is None
            or observed > known
        ):
            continue
        key = (
            str(receipt.get("station") or "").upper(),
            str(receipt.get("local_date") or ""),
            str(receipt.get("market_unit") or ""),
        )
        index[key].append((known, observed, reached_max, receipt))
    for rows in index.values():
        rows.sort(key=lambda row: (row[0], row[1]))
    return dict(index)


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    active = state.get("active_positions") or {}
    closed = state.get("closed_positions") or {}
    shadow_learning = state.get("shadow_learning_positions") or {}
    evaluations = state.get("evaluations_by_observation_id") or {}
    all_positions = [*active.values(), *closed.values()]
    exits = [
        row for row in closed.values()
        if isinstance(row.get("paper_exit"), Mapping)
    ]
    realized = sum(
        float(row["paper_exit"]["pnl_after_all_costs_usd"])
        for row in exits
    )
    official = [
        row for row in closed.values()
        if isinstance(row.get("official_settlement"), Mapping)
    ]
    official_pnl = sum(
        float(row["official_settlement"].get("hold_pnl_after_entry_costs_usd") or 0.0)
        for row in official
    )
    rejection_counts = Counter(
        reason
        for row in evaluations.values()
        if row.get("status") == "REJECTED"
        for reason in row.get("reasons") or []
    )
    closed_pnls = [
        float((row.get("paper_exit") or {}).get("pnl_after_all_costs_usd"))
        if row.get("paper_exit")
        else float((row.get("official_settlement") or {}).get("hold_pnl_after_entry_costs_usd") or 0.0)
        for row in closed.values()
    ]
    dates = {str(row.get("local_date") or "") for row in closed.values()} - {""}
    variant_rows: dict[str, list[Mapping[str, Any]]] = {}
    for row in all_positions:
        verdict = str(
            (row.get("transition_context") or {}).get("fifth_layer_verdict")
            or "UNKNOWN"
        )
        variant_rows.setdefault(verdict, []).append(row)
    acceptance = contract["acceptance"]
    promotion_reasons: list[str] = []
    if len(closed) < int(acceptance["minimum_closed_positions"]):
        promotion_reasons.append("minimum_closed_positions_not_reached")
    if len(dates) < int(acceptance["minimum_independent_local_dates"]):
        promotion_reasons.append("minimum_independent_dates_not_reached")
    if sum(row.get("first_hit_known_at_utc") is not None for row in all_positions) < int(
        acceptance["minimum_hits"]
    ):
        promotion_reasons.append("minimum_causal_hits_not_reached")
    if not closed_pnls or sum(closed_pnls) <= 0.0 or sum(closed_pnls) - max(closed_pnls) <= 0.0:
        promotion_reasons.append("pnl_not_positive_without_best_case")
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "cohort_id": contract.get("cohort_id"),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "summary": {
            "source_evaluations": len(evaluations),
            "preboundary_sources_quarantined": len(
                state.get("quarantined_preboundary_source_observation_ids") or []
            ),
            "entry_rejections": sum(row.get("status") == "REJECTED" for row in evaluations.values()),
            "entry_rejection_counts": dict(sorted(rejection_counts.items())),
            "active_paper_positions": len(active),
            "closed_paper_positions": len(closed),
            "active_shadow_learning_positions": len(shadow_learning),
            "causal_degree_hits": sum(row.get("first_hit_known_at_utc") is not None for row in all_positions),
            "tp25_causal_exits": len(exits),
            "official_hold_closes": len(official),
            "paper_exit_realized_pnl_usd": round(realized, 8),
            "official_hold_realized_pnl_usd": round(official_pnl, 8),
            "independent_closed_local_dates": len(dates),
            "promotion_evidence_status": "PROVEN" if not promotion_reasons else "NO_EVIDENCE",
            "promotion_evidence_reasons": sorted(set(promotion_reasons)),
            "promotion_authorized": False,
        },
        "entry_rejection_counts": dict(sorted(rejection_counts.items())),
        "intraday_hit_scorecards": _scorecards(all_positions),
        "heating_variant_scorecards": {
            verdict: {
                "positions": len(rows),
                "active_positions": sum(
                    row.get("status") == "ACTIVE" for row in rows
                ),
                "closed_positions": sum(
                    row.get("status") == "CLOSED" for row in rows
                ),
                "causal_degree_hits": sum(
                    row.get("first_hit_known_at_utc") is not None for row in rows
                ),
                "tp25_causal_exits": sum(
                    isinstance(row.get("paper_exit"), Mapping) for row in rows
                ),
                "intraday_hit_scorecards": _scorecards(rows),
            }
            for verdict, rows in sorted(variant_rows.items())
        },
        "active_positions": active,
        "closed_positions": closed,
        "shadow_learning_positions": shadow_learning,
        "research_contract": {
            "terminal_probability_used_for_entry_permission": False,
            "transition_probability_status": "FORWARD_CALIBRATION_ONLY",
            "exit_requires_causal_degree_hit": True,
            "exit_requires_real_bid_depth": True,
            "overlapping_positions_are_forbidden_per_station_date": True,
            "shadow_learning_positions_are_excluded_from_all_pnl": True,
            "strict_airport_filters_unchanged": True,
        },
        "monetary_permission": False,
        **SAFETY,
    }


def render_markdown(report: Mapping[str, Any]) -> str:
    summary = report.get("summary") or {}
    lines = [
        "# Intraday transition forward-paper",
        "",
        f"Обновлено: `{report.get('generated_at_utc')}`",
        "",
        "## Коротко",
        "",
        f"- Активные причинные paper-позиции: **{summary.get('active_paper_positions', 0)}**.",
        f"- Закрытые: **{summary.get('closed_paper_positions', 0)}**.",
        f"- Доказанные достижения следующего градуса: **{summary.get('causal_degree_hits', 0)}**.",
        f"- TP25 после достижения: **{summary.get('tp25_causal_exits', 0)}**.",
        f"- Реализованный paper-exit PnL: **${float(summary.get('paper_exit_realized_pnl_usd') or 0):+.4f}**.",
        f"- Promotion: **{summary.get('promotion_evidence_status')}** — автоматически ничего не включает.",
        "",
        "## Активные позиции",
        "",
    ]
    active = report.get("active_positions") or {}
    if not active:
        lines.append("Новых forward-позиций после activation boundary пока нет.")
    else:
        lines.extend([
            "| Станция/дата | Корзина | Вход ask/bid | Фаза | Hit | Текущий bid/PnL |",
            "|---|---|---|---|---|---|",
        ])
        for row in active.values():
            context = row.get("transition_context") or {}
            mark = row.get("last_proven_observation") or {}
            lines.append(
                f"| {row.get('station')} / {row.get('local_date')} | YES {row.get('bucket_label')} | "
                f"{row.get('entry_average_ask')} / {row.get('entry_best_bid')} | "
                f"{context.get('phase')} · {context.get('fifth_layer_verdict')} | "
                f"{'да' if row.get('first_hit_known_at_utc') else 'нет'} | "
                f"{mark.get('best_bid', 'NO_EVIDENCE')} / "
                f"{mark.get('exit_pnl_after_all_costs_usd', 'NO_EVIDENCE')} |"
            )
    lines.extend([
        "",
        "## Почему что-то не вошло",
        "",
    ])
    for reason, count in list((report.get("entry_rejection_counts") or {}).items())[:12]:
        lines.append(f"- `{reason}`: {count}")
    lines.extend([
        "",
        "## Безопасность",
        "",
        "Это отдельный paper/shadow-контур. Основная Airport формула, live, orders, risk и Telegram не изменяются.",
    ])
    return "\n".join(lines)


def process_cycle(
    *, source_state: Mapping[str, Any], atomic: Mapping[str, Any], state: dict[str, Any],
    contract: Mapping[str, Any], contract_sha256: str, reference: datetime,
    new_entries_allowed: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("transition lifecycle must be explicitly initialized")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("transition lifecycle contract changed after activation")
    if source_state.get("schema_version") != SOURCE_STATE_SCHEMA:
        raise ValueError("station jump source state schema mismatch")
    activation = parse_time(state.get("activation_boundary_utc"))
    if activation is None:
        raise ValueError("transition activation boundary missing")
    scoring_boundary = _forward_scoring_boundary(state)
    seen = set(state.get("seen_source_observation_ids") or [])
    seen_market = set(state.get("seen_market_observation_ids") or [])
    quarantined_preboundary = set(
        state.get("quarantined_preboundary_source_observation_ids") or []
    )
    evaluations = dict(state.get("evaluations_by_observation_id") or {})
    active = dict(state.get("active_positions") or {})
    closed = dict(state.get("closed_positions") or {})
    shadow_learning = dict(state.get("shadow_learning_positions") or {})
    actions: list[dict[str, Any]] = []
    market_rows: list[dict[str, Any]] = []
    exposure_keys = {
        f"{row.get('station')}|{row.get('local_date')}"
        for row in [*active.values(), *closed.values()]
    }
    source_observations = source_state.get("observations_by_id") or {}
    exposure_source_ids = {
        str(row.get("source_observation_id") or "")
        for row in [*active.values(), *closed.values()]
    } - {""}
    # A source builder may materialize a new receipt ID after a prospective
    # migration even though the underlying station trigger predates it.  Keep
    # that receipt in the append-only source journal, but do not let it pollute
    # the forward cohort merely because its derived ID appeared later.
    for observation_id in list(evaluations):
        receipt = source_observations.get(observation_id)
        trigger_at = (
            parse_time(receipt.get("trigger_captured_at_utc"))
            if isinstance(receipt, Mapping)
            else None
        )
        if trigger_at is not None and trigger_at >= scoring_boundary:
            continue
        if observation_id in exposure_source_ids:
            raise ValueError("preboundary transition exposure cannot be quarantined")
        evaluations.pop(observation_id, None)
        quarantined_preboundary.add(str(observation_id))
    for observation_id, receipt in sorted(
        source_observations.items()
    ):
        if observation_id in seen or not isinstance(receipt, Mapping):
            continue
        seen.add(str(observation_id))
        if receipt.get("role") != contract["entry"]["source_role"]:
            continue
        trigger_at = parse_time(receipt.get("trigger_captured_at_utc"))
        if trigger_at is None or trigger_at < scoring_boundary:
            quarantined_preboundary.add(str(observation_id))
            continue
        evaluation = _entry_evaluation(receipt, contract, scoring_boundary)
        if not new_entries_allowed and evaluation["status"] == "PAPER_ENTRY":
            evaluation = {
                **evaluation,
                "status": "OBSERVATION_ONLY",
                "reasons": ["single_owner_forward_cutoff"],
            }
        evaluations[str(observation_id)] = evaluation
        exposure = f"{receipt.get('station')}|{receipt.get('local_date')}"
        if evaluation["status"] != "PAPER_ENTRY":
            shadow = _shadow_learning_position(receipt, evaluation)
            if shadow is not None:
                shadow_learning.setdefault(shadow["position_id"], shadow)
            continue
        if exposure in exposure_keys:
            evaluation["status"] = "REJECTED"
            evaluation["reasons"] = ["one_transition_position_per_station_date"]
            continue
        position = _position(receipt, evaluation)
        active[position["position_id"]] = position
        exposure_keys.add(exposure)
        actions.append({
            "schema_version": ACTION_SCHEMA,
            "action_id": hashlib.sha256(
                f"OPEN|{position['position_id']}".encode("utf-8")
            ).hexdigest(),
            "action": "OPEN_PAPER",
            "position_id": position["position_id"],
            "station": position["station"],
            "local_date": position["local_date"],
            "token_id": position["token_id"],
            "bucket_label": position["bucket_label"],
            "entry_total_cost_usd": position["entry_total_cost_usd"],
            "created_at_utc": reference.isoformat(),
            **SAFETY,
        })

    settlements = source_state.get("settlements_by_observation_id") or {}
    source_hit_index = _build_source_hit_index(source_state)
    for position_id, original in list(active.items()):
        position = dict(original)
        source_hit = _source_hit(
            source_state, position, receipt_index=source_hit_index,
        )
        if source_hit and not position.get("first_hit_known_at_utc"):
            position["first_hit_source_observed_at_utc"] = source_hit[
                "source_observed_at_utc"
            ]
            position["first_hit_known_at_utc"] = source_hit["known_at_utc"]
            position["first_hit_source_request_id"] = source_hit[
                "source_request_id"
            ]
        observation = _observe(atomic, position, contract, reference=reference)
        observation_id = observation["observation_id"]
        if observation_id not in seen_market:
            seen_market.add(observation_id)
            market_rows.append(observation)
            if observation["status"] == "PROVEN":
                position["observation_count"] = int(position.get("observation_count") or 0) + 1
                position["last_proven_observation"] = observation
        _update_horizons(position, reference=reference)
        total_cost = number(position.get("entry_total_cost_usd")) or 0.0
        pnl = number(observation.get("exit_pnl_after_all_costs_usd"))
        hit = position.get("first_hit_known_at_utc") is not None
        tp = float(contract["exit"]["take_profit_return_fraction"])
        if (
            observation["status"] == "PROVEN"
            and observation.get("candidate_degree_reached") is True
            and hit and pnl is not None and pnl >= total_cost * tp
        ):
            position["status"] = "CLOSED_TP25_AFTER_CAUSAL_HIT"
            position["paper_exit"] = {
                "status": "PROVEN",
                "policy_id": contract["exit"]["policy_id"],
                "closed_at_utc": observation.get("captured_at_utc"),
                "observation_id": observation_id,
                "average_bid": observation.get("exit_average_bid"),
                "gross_proceeds_usd": observation.get("exit_gross_proceeds_usd"),
                "exit_fee_usd": observation.get("exit_fee_usd"),
                "pnl_after_all_costs_usd": round(pnl, 8),
            }
        else:
            settlement = settlements.get(str(position.get("source_observation_id"))) or {}
            if settlement.get("status") == "PROVEN":
                position["status"] = "CLOSED_OFFICIAL_FALLBACK"
                position["official_settlement"] = dict(settlement)
        if position["status"] != "ACTIVE":
            active.pop(position_id, None)
            closed[position_id] = position
            actions.append({
                "schema_version": ACTION_SCHEMA,
                "action_id": hashlib.sha256(
                    f"CLOSE|{position_id}|{position['status']}".encode("utf-8")
                ).hexdigest(),
                "action": position["status"],
                "position_id": position_id,
                "station": position["station"],
                "local_date": position["local_date"],
                "paper_exit": position.get("paper_exit"),
                "official_settlement": position.get("official_settlement"),
                "created_at_utc": reference.isoformat(),
                **SAFETY,
            })
        else:
            active[position_id] = position

    for position_id, original in list(shadow_learning.items()):
        position = dict(original)
        observation = _observe(atomic, position, contract, reference=reference)
        position["last_observation"] = observation
        position["observation_count"] = int(position.get("observation_count") or 0) + 1
        shadow_learning[position_id] = position

    next_state = dict(state)
    next_state.update({
        "updated_at_utc": reference.isoformat(),
        "seen_source_observation_ids": sorted(seen),
        "seen_market_observation_ids": sorted(seen_market)[-20000:],
        "forward_scoring_boundary_utc": scoring_boundary.isoformat(),
        "quarantined_preboundary_source_observation_ids": sorted(
            quarantined_preboundary
        ),
        "evaluations_by_observation_id": evaluations,
        "active_positions": active,
        "closed_positions": closed,
        "shadow_learning_positions": shadow_learning,
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference=reference), market_rows, actions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/station_jump_transition_lifecycle_v1.json")
    parser.add_argument("--source-state", type=Path, default=ROOT / "outputs/station_max_jump_forward_cohort_v1/state.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/station_jump_transition_lifecycle_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--migrate-contract", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, digest = read_contract(args.config)
    source = read_json(args.source_state)
    state_path = args.output_dir / "state.json"
    if args.initialize and args.migrate_contract:
        raise ValueError("choose initialize or migrate-contract, not both")
    if args.initialize:
        if state_path.exists():
            state = read_json(state_path)
            if state.get("schema_version") != STATE_SCHEMA:
                raise ValueError("refusing to overwrite incompatible transition state")
        else:
            if source.get("schema_version") != SOURCE_STATE_SCHEMA:
                raise ValueError("source forward state missing during initialization")
            state = initialize_state(source, digest, reference=now)
            atomic_json(state_path, state)
        report = build_report(state, contract, reference=now)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({"initialized": True, "activation_boundary_utc": state.get("activation_boundary_utc"), "paper_only": True}))
        return 0
    if args.migrate_contract:
        state = migrate_contract_prospectively(
            read_json(state_path), source, digest, reference=now,
        )
        atomic_json(state_path, state)
        report = build_report(state, contract, reference=now)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "migrated": True,
            "contract_sha256": digest,
            "preexisting_source_receipts_excluded": len(
                state.get("seen_source_observation_ids") or []
            ),
            "paper_only": True,
        }))
        return 0
    atomic = read_json(args.atomic)
    state = read_json(state_path)
    next_state, report, observations, actions = process_cycle(
        source_state=source, atomic=atomic, state=state, contract=contract,
        contract_sha256=digest, reference=now,
        new_entries_allowed=not args.closeout_only,
    )
    append_jsonl(args.output_dir / f"market_observations_{now.date().isoformat()}.jsonl", observations)
    append_jsonl(args.output_dir / "actions.jsonl", actions)
    atomic_json(state_path, next_state)
    atomic_json(args.output_dir / "latest.json", report)
    atomic_text(args.output_dir / "latest.md", render_markdown(report))
    print(canonical({"active": report["summary"]["active_paper_positions"], "closed": report["summary"]["closed_paper_positions"], "new_observations": len(observations), "new_actions": len(actions), "decision_influence": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
