#!/usr/bin/env python3
"""Forward-only paper comparison for a causal pre-reached next-degree flip.

The observer never changes Cycle 4 or the terminal reached receiver.  It uses
the architecture repair signal for weather/source/timing authority and the
same-generation atomic ladder for execution.  Market and limit entries are
alternative policies for one economic opportunity; TP25/50/90 and official
hold are alternative exits, never additive capital.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import paper_execution_engine_v1 as paper_execution
CONTRACT_SCHEMA = "pre_reached_next_degree_flip_contract_v1"
STATE_SCHEMA = "pre_reached_next_degree_flip_state_v1"
REPORT_SCHEMA = "pre_reached_next_degree_flip_report_v1"
ARCHITECTURE_SCHEMA = "weather_architecture_repair_shadow_report_v4"
ATOMIC_SCHEMA = "atomic_probability_passport_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "monetary_permission": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


class GenerationAlignmentPending(ValueError):
    """The two causal inputs are valid but have not reached the same generation yet."""
EXECUTION_ONLY_REASONS = {
    "adaptive_after_cost_edge_not_positive",
    "adaptive_cash_above_cap",
    "book_generation_mismatch",
    "exact_yes_book_missing_or_duplicate",
    "fixed_one_dollar_not_fully_filled",
    "fixed_one_dollar_order_minimum_not_met",
    "minimum_size_not_fully_filled",
    "order_minimum_missing",
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any) -> datetime | None:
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
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    with os.fdopen(descriptor, "ab") as stream:
        for row in materialized:
            stream.write((canonical(row) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": digest(value)}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA or contract.get("safety") != SAFETY:
        raise ValueError("pre-reached flip contract mismatch")
    entry = contract.get("entry") or {}
    exit_contract = contract.get("exit") or {}
    reporting = contract.get("reporting") or {}
    if entry.get("required_fifth_layer_verdict") != "HEATING_CONTINUES":
        raise ValueError("pre-reached flip heating contract mismatch")
    if entry.get("requires_exact_next_listed_bucket") is not True:
        raise ValueError("pre-reached flip next bucket contract mismatch")
    if sorted(number(value) for value in exit_contract.get("take_profit_returns") or []) != [0.25, 0.5, 0.9]:
        raise ValueError("pre-reached flip TP contract mismatch")
    if reporting.get("execution_policies_are_alternatives") is not True:
        raise ValueError("pre-reached flip execution aggregation mismatch")
    if reporting.get("exit_policies_are_alternatives") is not True:
        raise ValueError("pre-reached flip exit aggregation mismatch")
    if set(reporting.get("not_additive_with") or []) != {
        "weather_reprice_strategy_lab_cycle4", "terminal_reached_receiver_shadow_v1",
    }:
        raise ValueError("pre-reached flip cross-strategy aggregation mismatch")
    return contract, digest(contract)


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("pre-reached flip state contract mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("pre-reached flip contract changed after activation")
    if state.get("state_integrity_sha256") != digest(unsigned(state)):
        raise ValueError("pre-reached flip state integrity mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("pre-reached flip activation boundary invalid")
    if not isinstance(state.get("opportunities"), Mapping):
        raise ValueError("pre-reached flip opportunities invalid")
    return dict(state)


def validate_inputs(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], *, reference: datetime, fresh: bool,
) -> tuple[str, datetime]:
    if architecture.get("schema_version") != ARCHITECTURE_SCHEMA:
        raise ValueError("pre-reached flip architecture schema mismatch")
    if atomic.get("schema_version") != ATOMIC_SCHEMA or atomic.get("snapshot_status") != "complete":
        raise ValueError("pre-reached flip atomic snapshot incomplete")
    generation = str(atomic.get("capture_generation_id") or "")
    if not generation or str(architecture.get("capture_generation_id") or "") != generation:
        raise GenerationAlignmentPending("pre-reached flip generation mismatch")
    captured = parse_time(atomic.get("captured_at_utc"))
    architecture_at = parse_time(architecture.get("generated_at_utc"))
    if captured is None or architecture_at is None or captured > architecture_at or architecture_at > reference:
        raise ValueError("pre-reached flip causal clocks invalid")
    if fresh and (reference - architecture_at).total_seconds() > 900:
        raise ValueError("pre-reached flip architecture stale")
    architecture_safety = architecture.get("safety") or {}
    atomic_safety = atomic.get("safety") or {}
    if architecture_safety.get("paper_only") is not True or architecture_safety.get("shadow_only") is not True:
        raise ValueError("pre-reached flip architecture safety mismatch")
    if atomic_safety.get("paper_only") is not True:
        raise ValueError("pre-reached flip atomic safety mismatch")
    for source in (architecture_safety, atomic_safety):
        for key in ("decision_influence", "orders_sent", "telegram_sent", "live_changed", "risk_changed"):
            if source.get(key) is not False:
                raise ValueError(f"pre-reached flip upstream safety mismatch:{key}")
    return generation, captured


def initialize_state(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime,
) -> dict[str, Any]:
    generation, _ = validate_inputs(architecture, atomic, reference=reference, fresh=True)
    return seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": "pre_reached_next_degree_flip_shadow_v1",
        "activation_boundary_utc": reference.isoformat(),
        "contract_sha256": contract_sha256,
        "baseline_capture_generation_id": generation,
        "last_processed_capture_generation_id": generation,
        "opportunities": {},
        "last_generation_diagnostics": {
            "capture_generation_id": generation,
            "status": "BASELINED_NO_BACKFILL",
        },
        "reporting_contract": {
            "one_economic_opportunity_per_station_day": True,
            "execution_policies_are_alternatives": True,
            "exit_policies_are_alternatives": True,
            "cross_strategy_totals_forbidden": True,
        },
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def contains(interval: Mapping[str, Any], value: float) -> bool:
    low, high = number(interval.get("low")), number(interval.get("high"))
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def intervals_equal(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    return number(left.get("low")) == number(right.get("low")) and number(left.get("high")) == number(right.get("high"))


def clean_authority(row: Mapping[str, Any]) -> bool:
    receipt = row.get("source_authority_receipt") or {}
    return (
        receipt.get("audit_verdict") == "GREEN"
        and receipt.get("source_conflict") is False
        and receipt.get("potential_stale_source_conflict") is False
        and number(receipt.get("authorized_max_c")) is not None
    )


def event_index(atomic: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    result: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    duplicates: set[tuple[str, str, str]] = set()
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        key = (
            str(event.get("icao") or "").upper(),
            str(event.get("local_date") or ""),
            str(event.get("event_slug") or ""),
        )
        if key in result:
            duplicates.add(key)
        result[key] = event
    for key in duplicates:
        result.pop(key, None)
    return result


def yes_quotes(event: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping) and str(row.get("side") or "").upper() == "YES"
    ]


def sorted_unique_yes_quotes(event: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = yes_quotes(event)
    return sorted(rows, key=lambda row: (
        float("-inf") if number((row.get("bucket_interval_c") or {}).get("low")) is None
        else float(number((row.get("bucket_interval_c") or {}).get("low"))),
        float("inf") if number((row.get("bucket_interval_c") or {}).get("high")) is None
        else float(number((row.get("bucket_interval_c") or {}).get("high"))),
    ))


def exact_next_quote(
    event: Mapping[str, Any], authorized_max_c: float, candidate: Mapping[str, Any],
) -> tuple[Mapping[str, Any] | None, str]:
    rows = sorted_unique_yes_quotes(event)
    current_indexes = [index for index, row in enumerate(rows) if contains(row.get("bucket_interval_c") or {}, authorized_max_c)]
    if len(current_indexes) != 1 or current_indexes[0] + 1 >= len(rows):
        return None, "authorized_current_or_next_bucket_missing"
    quote = rows[current_indexes[0] + 1]
    interval = quote.get("bucket_interval_c") or {}
    candidate_interval = candidate.get("bucket_interval_c") or {}
    if number(interval.get("low")) is None or number(interval.get("high")) is None:
        return None, "next_bucket_is_open_tail"
    if not intervals_equal(interval, candidate_interval):
        return None, "architecture_candidate_not_exact_next_listed_bucket"
    if str(quote.get("token_id") or "") != str(candidate.get("token_id") or ""):
        return None, "architecture_atomic_token_mismatch"
    return quote, "exact_next_listed_bucket"


def fee(shares: float, price: float, rate: float) -> float:
    return paper_execution.fee(shares, price, rate)


def market_entry(
    quote: Mapping[str, Any], probability: float, contract: Mapping[str, Any], *, observed_at: str,
) -> dict[str, Any]:
    entry = contract["entry"]
    minimum = number(quote.get("order_min_size"))
    reasons: list[str] = []
    adaptive = entry.get("stake_mode") == "BASE_CASH_OR_EXACT_MINIMUM"
    if adaptive and minimum is not None and minimum > 0:
        fill = paper_execution.adaptive_minimum_ask_fill(
            quote,
            base_cash_usd=float(entry["stake_usd"]),
            order_min_size=minimum,
            fee_rate=float(entry["fee_rate"]),
            maximum_total_cost_usd=float(entry["maximum_total_cost_usd"]),
        )
        shares = number(fill.get("shares"))
        average = number(fill.get("average_ask"))
        cost = number(fill.get("cost_usd"))
        if fill.get("fully_filled") is not True:
            reasons.append("market_adaptive_minimum_not_fully_filled")
        if fill.get("within_total_cost_cap") is not True:
            reasons.append("market_adaptive_total_cost_above_cap")
    else:
        fill = quote.get("fill_1usd") if isinstance(quote.get("fill_1usd"), Mapping) else {}
        shares = number(fill.get("shares"))
        average = number(fill.get("avg_price"))
        cost = number(fill.get("cost_usd"))
        if fill.get("fully_filled") is not True or cost is None or abs(cost - float(entry["stake_usd"])) > 1e-6:
            reasons.append("market_one_dollar_not_fully_filled")
    if shares is None or minimum is None or shares + 1e-9 < minimum:
        reasons.append("market_order_minimum_not_met")
    if average is None or not float(entry["minimum_entry_price"]) <= average <= float(entry["maximum_entry_price"]):
        reasons.append("market_average_price_outside_band")
    entry_fee = fee(shares, average, float(entry["fee_rate"])) if shares is not None and average is not None else None
    total = cost + entry_fee if cost is not None and entry_fee is not None else None
    expected = probability * shares - total if shares is not None and total is not None else None
    if expected is None or expected <= 0:
        reasons.append("market_after_cost_edge_not_positive")
    return {
        "policy": entry["market_policy"],
        "status": "FILLED" if not reasons else "NO_ENTRY",
        "reasons": sorted(set(reasons)),
        "entered_at_utc": observed_at if not reasons else None,
        "shares": shares,
        "average_price": average,
        "entry_cash_usd": cost,
        "entry_fee_usd": entry_fee,
        "entry_total_cost_usd": total,
        "stake_mode": "BASE_CASH_OR_EXACT_MINIMUM" if adaptive else "FIXED_CASH",
        "fill_mode": fill.get("mode") if adaptive else "FIXED_CASH",
        "maximum_total_cost_usd": entry.get("maximum_total_cost_usd") if adaptive else None,
        "expected_official_hold_pnl_usd": expected,
        "book_hash": quote.get("book_hash"),
        "quote_captured_at_utc": quote.get("captured_at_utc"),
    }


def limit_entry(
    quote: Mapping[str, Any], probability: float, contract: Mapping[str, Any], *, observed_at: datetime,
) -> dict[str, Any]:
    entry = contract["entry"]
    bid, ask, tick = number(quote.get("best_bid")), number(quote.get("best_ask")), number(quote.get("min_tick"))
    minimum = number(quote.get("order_min_size"))
    reasons: list[str] = []
    limit = None
    if bid is None or ask is None or tick is None or tick <= 0 or not 0 < bid < ask <= 1:
        reasons.append("limit_two_sided_book_missing")
    else:
        limit = round(min(bid + tick, ask - tick), 8)
        if limit <= bid + 1e-12 or limit >= ask - 1e-12:
            reasons.append("limit_improvement_not_placeable")
    adaptive = entry.get("stake_mode") == "BASE_CASH_OR_EXACT_MINIMUM"
    base_shares = float(entry["stake_usd"]) / limit if limit is not None and limit > 0 else None
    shares = max(base_shares, minimum) if adaptive and base_shares is not None and minimum is not None else base_shares
    cash = shares * limit if shares is not None and limit is not None else None
    if limit is None or not float(entry["minimum_entry_price"]) <= limit <= float(entry["maximum_entry_price"]):
        reasons.append("limit_price_outside_band")
    if shares is None or minimum is None or shares + 1e-9 < minimum:
        reasons.append("limit_order_minimum_not_met")
    entry_fee = fee(shares, limit, float(entry["fee_rate"])) if shares is not None and limit is not None else None
    total = cash + entry_fee if cash is not None and entry_fee is not None else None
    if adaptive and (total is None or total > float(entry["maximum_total_cost_usd"]) + 1e-9):
        reasons.append("limit_adaptive_total_cost_above_cap")
    expected = probability * shares - total if shares is not None and total is not None else None
    if expected is None or expected <= 0:
        reasons.append("limit_after_cost_edge_not_positive")
    expires = observed_at + timedelta(seconds=float(entry["limit_ttl_seconds"]))
    return {
        "policy": entry["limit_policy"],
        "status": "RESTING" if not reasons else "NOT_PLACED",
        "reasons": sorted(set(reasons)),
        "placed_at_utc": observed_at.isoformat() if not reasons else None,
        "expires_at_utc": expires.isoformat() if not reasons else None,
        "limit_price": limit,
        "requested_shares": shares,
        "entry_cash_usd": cash if not reasons else None,
        "conservative_entry_fee_usd": entry_fee,
        "conservative_entry_total_cost_usd": total,
        "expected_official_hold_pnl_usd": expected,
        "placement_book_hash": quote.get("book_hash"),
        "stake_mode": "BASE_CASH_OR_EXACT_MINIMUM" if adaptive else "FIXED_CASH",
        "maximum_total_cost_usd": entry.get("maximum_total_cost_usd") if adaptive else None,
    }


def signal_candidate(
    row: Mapping[str, Any], event: Mapping[str, Any] | None, contract: Mapping[str, Any],
    *, boundary: datetime,
) -> tuple[dict[str, Any] | None, str]:
    if row.get("family") != "CONDITIONAL_OVERSHOOT":
        return None, "not_conditional_overshoot"
    observed = parse_time(row.get("observed_at_utc"))
    if observed is None or observed <= boundary:
        return None, "pre_boundary_or_invalid_clock"
    entry = contract["entry"]
    if row.get("phase") not in set(entry["allowed_phases"]):
        return None, "phase_not_allowed"
    if row.get("fifth_layer_verdict") != entry["required_fifth_layer_verdict"]:
        return None, "heating_not_proven"
    if not clean_authority(row):
        return None, "settlement_authority_not_clean"
    upstream = sorted(set(str(value) for value in row.get("reasons") or []) - EXECUTION_ONLY_REASONS)
    if upstream:
        return None, "non_execution_upstream_rejection"
    candidate = row.get("candidate") or {}
    execution_receipt = row.get("execution_receipt") or {}
    probability = number(candidate.get("weather_probability"))
    if probability is None or probability < float(entry["minimum_weather_probability"]):
        return None, "next_degree_probability_below_floor"
    if event is None:
        return None, "exact_atomic_event_missing_or_duplicate"
    authorized = number((row.get("source_authority_receipt") or {}).get("authorized_max_c"))
    candidate_identity = {**dict(candidate), "token_id": execution_receipt.get("token_id")}
    quote, reason = exact_next_quote(event, float(authorized), candidate_identity) if authorized is not None else (None, "authorized_max_missing")
    if quote is None:
        return None, reason
    if str(quote.get("capture_generation_id") or "") != str(row.get("capture_generation_id") or ""):
        return None, "quote_generation_mismatch"
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    event_slug = str(row.get("event_slug") or "")
    if not station or not local_date or not event_slug:
        return None, "signal_identity_missing"
    return {
        "economic_opportunity_id": f"{station}|{local_date}",
        "station": station,
        "local_date": local_date,
        "event_slug": event_slug,
        "capture_generation_id": row.get("capture_generation_id"),
        "signal_observation_id": row.get("observation_id"),
        "signal_at_utc": observed.isoformat(),
        "phase": row.get("phase"),
        "fifth_layer_verdict": row.get("fifth_layer_verdict"),
        "settlement_authorized_max_c": authorized,
        "target_bucket_label": candidate.get("bucket_label"),
        "target_bucket_market_unit": candidate.get("bucket_market_unit"),
        "target_bucket_interval_c": dict(candidate.get("bucket_interval_c") or {}),
        "target_token_id": quote.get("token_id"),
        "weather_probability": probability,
        "source_authority_receipt": dict(row.get("source_authority_receipt") or {}),
        "entry_quote": dict(quote),
    }, "eligible"


def all_current_quotes(atomic: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    chosen: dict[str, Mapping[str, Any]] = {}
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        containers = [event.get("market_ladder"), event.get("retained_position_quotes")]
        exit_observation = event.get("active_position_exit_observation")
        if isinstance(exit_observation, Mapping):
            containers.append(exit_observation.get("quotes") or [exit_observation])
        for container in containers:
            rows = container if isinstance(container, list) else []
            for row in rows:
                if not isinstance(row, Mapping) or str(row.get("side") or "").upper() != "YES":
                    continue
                token = str(row.get("token_id") or "")
                if not token:
                    continue
                current_at = parse_time(row.get("captured_at_utc"))
                previous_at = parse_time((chosen.get(token) or {}).get("captured_at_utc"))
                if current_at is not None and (previous_at is None or current_at > previous_at):
                    chosen[token] = row
    return chosen


def asks_at_or_below(quote: Mapping[str, Any], limit: float) -> float:
    total = 0.0
    for level in quote.get("asks_top") or []:
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and price <= limit + 1e-12 and size > 0:
            total += size
    return total


def full_bid_fill(quote: Mapping[str, Any], shares: float, fee_rate: float) -> dict[str, Any] | None:
    return paper_execution.bid_fill_shares(quote, shares, fee_rate)


def entry_fill_view(policy: Mapping[str, Any]) -> tuple[float | None, float | None, datetime | None]:
    if policy.get("status") != "FILLED":
        return None, None, None
    shares = number(policy.get("shares"))
    total = number(policy.get("entry_total_cost_usd"))
    entered = parse_time(policy.get("entered_at_utc"))
    return shares, total, entered


def make_exit_lanes() -> dict[str, dict[str, Any]]:
    return {
        "TP25": {"policy": "TP25", "target_return": 0.25, "status": "WAITING_TARGET_REACHED"},
        "TP50": {"policy": "TP50", "target_return": 0.5, "status": "WAITING_TARGET_REACHED"},
        "TP90": {"policy": "TP90", "target_return": 0.9, "status": "WAITING_TARGET_REACHED"},
        "HOLD_OFFICIAL": {"policy": "HOLD_OFFICIAL", "status": "PENDING_OFFICIAL_SETTLEMENT"},
    }


def make_opportunity(candidate: Mapping[str, Any], contract: Mapping[str, Any]) -> dict[str, Any]:
    observed = parse_time(candidate.get("signal_at_utc"))
    assert observed is not None
    market = market_entry(
        candidate["entry_quote"], float(candidate["weather_probability"]), contract,
        observed_at=observed.isoformat(),
    )
    limit = limit_entry(
        candidate["entry_quote"], float(candidate["weather_probability"]), contract,
        observed_at=observed,
    )
    if market.get("status") == "FILLED":
        market["exit_lanes"] = make_exit_lanes()
    if limit.get("status") == "FILLED":
        limit["exit_lanes"] = make_exit_lanes()
    return {
        "schema_version": "pre_reached_next_degree_flip_opportunity_v1",
        **{key: value for key, value in candidate.items() if key != "entry_quote"},
        "status": "ENTRY_POLICIES_OPEN",
        "target_reached_at_utc": None,
        "target_invalidated_at_utc": None,
        "execution_policies": {
            "MARKET_TAKER": market,
            "LIMIT_IMPROVE_ONE_TICK": limit,
        },
        "economic_aggregation": {
            "execution_policies_are_alternatives": True,
            "exit_policies_are_alternatives": True,
            "not_additive_with_cycle4_or_terminal_reached": True,
        },
        "safety": dict(SAFETY),
    }


def update_limit(policy: dict[str, Any], quote: Mapping[str, Any] | None, contract: Mapping[str, Any], reference: datetime) -> dict[str, Any] | None:
    if policy.get("status") != "RESTING":
        return None
    placed, expires = parse_time(policy.get("placed_at_utc")), parse_time(policy.get("expires_at_utc"))
    if placed is None or expires is None:
        policy.update({"status": "BROKEN", "reasons": ["limit_order_clock_invalid"]})
        return {"event": "limit_order_broken"}
    captured = parse_time((quote or {}).get("captured_at_utc"))
    limit = number(policy.get("limit_price"))
    requested = number(policy.get("requested_shares"))
    if quote and captured is not None and placed < captured <= expires and limit is not None and requested is not None:
        best_ask = number(quote.get("best_ask"))
        if best_ask is not None and best_ask < limit - 1e-12 and asks_at_or_below(quote, limit) + 1e-9 >= requested:
            entry_fee = number(policy.get("conservative_entry_fee_usd")) or 0.0
            policy.update({
                "status": "FILLED",
                "filled_at_utc": captured.isoformat(),
                "entered_at_utc": captured.isoformat(),
                "shares": requested,
                "average_price": limit,
                "entry_cash_usd": requested * limit,
                "entry_fee_usd": entry_fee,
                "entry_total_cost_usd": requested * limit + entry_fee,
                "fill_book_hash": quote.get("book_hash"),
                "fill_proof": "later_best_ask_strictly_below_limit_with_full_visible_depth",
                "exit_lanes": make_exit_lanes(),
            })
            return {"event": "limit_entry_filled", "filled_at_utc": captured.isoformat()}
    if reference > expires:
        policy.update({"status": "EXPIRED_UNFILLED", "expired_at_utc": expires.isoformat()})
        return {"event": "limit_order_expired", "expired_at_utc": expires.isoformat()}
    return None


def authority_highs(architecture: Mapping[str, Any]) -> dict[tuple[str, str], float]:
    values: dict[tuple[str, str], set[float]] = {}
    for row in architecture.get("observations") or []:
        if not isinstance(row, Mapping):
            continue
        station, local_date = str(row.get("station") or "").upper(), str(row.get("local_date") or "")
        receipt = row.get("source_authority_receipt") or {}
        high = number(receipt.get("authorized_max_c"))
        if station and local_date and high is not None and clean_authority(row):
            values.setdefault((station, local_date), set()).add(high)
    return {key: next(iter(rows)) for key, rows in values.items() if len(rows) == 1}


def update_target_status(opportunity: dict[str, Any], high: float | None, reference: datetime) -> dict[str, Any] | None:
    if high is None or opportunity.get("target_invalidated_at_utc"):
        return None
    interval = opportunity.get("target_bucket_interval_c") or {}
    upper = number(interval.get("high"))
    if contains(interval, high) and opportunity.get("target_reached_at_utc") is None:
        opportunity["target_reached_at_utc"] = reference.isoformat()
        for policy in opportunity.get("execution_policies", {}).values():
            for lane in policy.get("exit_lanes", {}).values():
                if str(lane.get("policy") or "").startswith("TP") and lane.get("status") == "WAITING_TARGET_REACHED":
                    lane["status"] = "ACTIVE"
        return {"event": "target_degree_reached", "at_utc": reference.isoformat()}
    if upper is not None and high >= upper - 1e-9:
        opportunity["target_invalidated_at_utc"] = reference.isoformat()
        return {"event": "target_degree_invalidated_by_higher_authorized_max", "at_utc": reference.isoformat()}
    return None


def update_tp_lanes(policy: dict[str, Any], quote: Mapping[str, Any] | None, contract: Mapping[str, Any]) -> list[dict[str, Any]]:
    shares, total, entered = entry_fill_view(policy)
    if shares is None or total is None or entered is None or quote is None:
        return []
    captured = parse_time(quote.get("captured_at_utc"))
    if captured is None or captured <= entered:
        return []
    fill = full_bid_fill(quote, shares, float(contract["entry"]["fee_rate"]))
    if fill is None:
        return []
    pnl = float(fill["net_proceeds_usd"]) - total
    policy["latest_executable_mark"] = {
        **fill, "pnl_after_all_costs_usd": pnl,
    }
    events = []
    for lane in policy.get("exit_lanes", {}).values():
        if lane.get("status") != "ACTIVE":
            continue
        target = number(lane.get("target_return"))
        if target is not None and pnl + 1e-9 >= total * target:
            lane.update({
                "status": "CLOSED_TP_DEPTH_PROVEN",
                "closed_at_utc": captured.isoformat(),
                "realized_pnl_usd": pnl,
                "exit_fill": fill,
            })
            events.append({"event": f"{str(lane['policy']).lower()}_closed", "at_utc": captured.isoformat(), "pnl_usd": pnl})
    return events


def passport_index(closeouts: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    passports = closeouts.get("passports")
    return {str(key): value for key, value in (passports or {}).items() if isinstance(value, Mapping)}


def apply_official(opportunity: dict[str, Any], passport: Mapping[str, Any], reference: datetime) -> list[dict[str, Any]]:
    if not passport or passport.get("status") != "PROVEN" or passport.get("source_finalized") is not True:
        return []
    if passport.get("station_aligned") is not True or passport.get("date_aligned") is not True:
        return []
    if str(passport.get("station") or "").upper() != opportunity["station"]:
        return []
    if str(passport.get("market_date") or "") != opportunity["local_date"]:
        return []
    collected = parse_time(passport.get("collected_at_utc"))
    maximum = number(passport.get("official_daily_max_c"))
    if collected is None or collected > reference or maximum is None:
        return []
    events = []
    winner = contains(opportunity.get("target_bucket_interval_c") or {}, maximum)
    for name, policy in opportunity.get("execution_policies", {}).items():
        shares, total, _ = entry_fill_view(policy)
        lane = policy.get("exit_lanes", {}).get("HOLD_OFFICIAL") if isinstance(policy.get("exit_lanes"), Mapping) else None
        if shares is None or total is None or not isinstance(lane, dict) or lane.get("status") != "PENDING_OFFICIAL_SETTLEMENT":
            continue
        pnl = shares * (1.0 if winner else 0.0) - total
        lane.update({
            "status": "CLOSED_OFFICIAL",
            "closed_at_utc": collected.isoformat(),
            "winner": winner,
            "official_daily_max_c": maximum,
            "realized_pnl_usd": pnl,
            "passport_sha256": passport.get("passport_sha256"),
        })
        events.append({"event": "official_hold_closed", "execution_policy": name, "pnl_usd": pnl})
    return events


def lane_summary(opportunities: Iterable[Mapping[str, Any]], execution_name: str) -> dict[str, Any]:
    policies = [
        row.get("execution_policies", {}).get(execution_name) or {}
        for row in opportunities
    ]
    filled = [row for row in policies if row.get("status") == "FILLED"]
    capital = sum(number(row.get("entry_total_cost_usd")) or 0.0 for row in filled)
    result: dict[str, Any] = {
        "opportunities": len(policies),
        "filled_entries": len(filled),
        "entry_capital_usd": round(capital, 8),
        "resting_orders": sum(row.get("status") == "RESTING" for row in policies),
        "expired_unfilled": sum(row.get("status") == "EXPIRED_UNFILLED" for row in policies),
        "no_entry": sum(row.get("status") in {"NO_ENTRY", "NOT_PLACED"} for row in policies),
    }
    for lane_name in ("TP25", "TP50", "TP90", "HOLD_OFFICIAL"):
        lanes = [row.get("exit_lanes", {}).get(lane_name) or {} for row in filled]
        closed = [row for row in lanes if str(row.get("status") or "").startswith("CLOSED")]
        pnls = [number(row.get("realized_pnl_usd")) or 0.0 for row in closed]
        largest = max([value for value in pnls if value > 0], default=0.0)
        result[lane_name] = {
            "closed": len(closed),
            "pending": len(lanes) - len(closed),
            "realized_pnl_usd": round(sum(pnls), 8),
            "largest_positive_case_usd": round(largest, 8),
            "pnl_without_largest_positive_case_usd": round(sum(pnls) - largest, 8),
        }
    return result


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    opportunities = list((state.get("opportunities") or {}).values())
    official_closed_ids = {
        row.get("economic_opportunity_id") for row in opportunities
        if any(
            (policy.get("exit_lanes", {}).get("HOLD_OFFICIAL") or {}).get("status") == "CLOSED_OFFICIAL"
            for policy in row.get("execution_policies", {}).values()
        )
    }
    minimum = int(contract["reporting"]["minimum_independent_official_closes_for_review"])
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "last_processed_capture_generation_id": state.get("last_processed_capture_generation_id"),
        "last_generation_diagnostics": dict(state.get("last_generation_diagnostics") or {}),
        "entry_mode": state.get("entry_mode") or "FORWARD_ENTRIES_ENABLED",
        "economic_opportunities": len(opportunities),
        "target_reached": sum(row.get("target_reached_at_utc") is not None for row in opportunities),
        "target_invalidated": sum(row.get("target_invalidated_at_utc") is not None for row in opportunities),
        "execution_lines": {
            "MARKET_TAKER": lane_summary(opportunities, "MARKET_TAKER"),
            "LIMIT_IMPROVE_ONE_TICK": lane_summary(opportunities, "LIMIT_IMPROVE_ONE_TICK"),
        },
        "review": {
            "independent_official_opportunities_closed": len(official_closed_ids),
            "minimum_required": minimum,
            "status": "REVIEWABLE_NOT_PROMOTED" if len(official_closed_ids) >= minimum else "COLLECTING",
            "profit_proven": False,
        },
        "aggregation_contract": {
            "market_and_limit_are_alternatives": True,
            "tp25_tp50_tp90_and_hold_are_alternatives": True,
            "cycle4_terminal_reached_and_preflip_never_summed": True,
        },
        "recent_opportunities": sorted(
            opportunities, key=lambda row: str(row.get("signal_at_utc") or ""), reverse=True,
        )[:50],
        "safety": dict(SAFETY),
    }


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, new_entries_allowed: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    try:
        generation, _ = validate_inputs(architecture, atomic, reference=reference, fresh=False)
    except GenerationAlignmentPending:
        current["last_generation_diagnostics"] = {
            "status": "WAITING_FOR_ALIGNED_GENERATION",
            "architecture_capture_generation_id": architecture.get("capture_generation_id"),
            "atomic_capture_generation_id": atomic.get("capture_generation_id"),
        }
        waiting_state = seal({
            **unsigned(current),
            "updated_at_utc": reference.isoformat(),
            "safety": dict(SAFETY),
        })
        return waiting_state, build_report(waiting_state, contract, reference), []
    boundary = parse_time(current["activation_boundary_utc"])
    assert boundary is not None
    opportunities = {
        str(key): dict(value) for key, value in current["opportunities"].items()
        if isinstance(value, Mapping)
    }
    events: list[dict[str, Any]] = []
    quote_by_token = all_current_quotes(atomic)
    highs = authority_highs(architecture)
    if generation != current.get("last_processed_capture_generation_id"):
        if parse_time(architecture.get("generated_at_utc")) <= boundary:
            raise ValueError("pre-reached flip new generation precedes activation")
        indexed_events = event_index(atomic)
        rejection_counts: Counter[str] = Counter()
        signal_rows = 0
        eligible = 0
        candidate_rows = architecture.get("observations") or [] if new_entries_allowed else []
        for row in candidate_rows:
            if not isinstance(row, Mapping) or row.get("family") != "CONDITIONAL_OVERSHOOT":
                continue
            signal_rows += 1
            key = (
                str(row.get("station") or "").upper(),
                str(row.get("local_date") or ""),
                str(row.get("event_slug") or ""),
            )
            candidate, reason = signal_candidate(row, indexed_events.get(key), contract, boundary=boundary)
            if candidate is None:
                rejection_counts[reason] += 1
                continue
            eligible += 1
            opportunity_id = candidate["economic_opportunity_id"]
            if opportunity_id in opportunities:
                rejection_counts["station_day_opportunity_already_exists"] += 1
                continue
            opportunity = make_opportunity(candidate, contract)
            opportunities[opportunity_id] = opportunity
            events.append({"event": "pre_reached_flip_opportunity_frozen", "opportunity": opportunity})
        current["last_generation_diagnostics"] = {
            "capture_generation_id": generation,
            "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY_CYCLE5_CUTOFF",
            "conditional_overshoot_rows_seen": signal_rows,
            "eligible_signals": eligible,
            "new_opportunities": sum(event.get("event") == "pre_reached_flip_opportunity_frozen" for event in events),
            "rejection_counts": dict(sorted(rejection_counts.items())),
        }
        current["last_processed_capture_generation_id"] = generation
    passports = passport_index(closeouts)
    for opportunity in opportunities.values():
        token = str(opportunity.get("target_token_id") or "")
        quote = quote_by_token.get(token)
        limit_policy = opportunity.get("execution_policies", {}).get("LIMIT_IMPROVE_ONE_TICK")
        if isinstance(limit_policy, dict):
            event = update_limit(limit_policy, quote, contract, reference)
            if event:
                events.append({**event, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
        target_event = update_target_status(
            opportunity, highs.get((opportunity["station"], opportunity["local_date"])), reference,
        )
        if target_event:
            events.append({**target_event, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
        if opportunity.get("target_reached_at_utc") and not opportunity.get("target_invalidated_at_utc"):
            for name, policy in opportunity.get("execution_policies", {}).items():
                for event in update_tp_lanes(policy, quote, contract):
                    events.append({**event, "execution_policy": name, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
        for event in apply_official(
            opportunity, passports.get(opportunity["economic_opportunity_id"]) or {}, reference,
        ):
            events.append({**event, "economic_opportunity_id": opportunity["economic_opportunity_id"]})
    next_state = seal({
        **unsigned(current),
        "opportunities": opportunities,
        "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY_CYCLE5_CUTOFF",
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/pre_reached_next_degree_flip_shadow_v1.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/pre_reached_next_degree_flip_shadow_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture, atomic = read_json(args.architecture), read_json(args.atomic)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        state = initialize_state(architecture, atomic, contract_sha256, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", build_report(state, contract, now))
        print(canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        architecture, atomic, read_json(args.official_closeouts), read_json(state_path),
        contract, contract_sha256, reference=now,
        new_entries_allowed=not args.closeout_only,
    )
    append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({
        "journal_events": len(events),
        "economic_opportunities": report["economic_opportunities"],
        "execution_lines": report["execution_lines"],
        **SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
