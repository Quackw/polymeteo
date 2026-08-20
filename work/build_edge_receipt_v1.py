#!/usr/bin/env python3
"""Passive, fail-open evidence receipts for the canonical paper lifecycle."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CONTRACT_SCHEMA = "edge_receipt_contract_v1"
STATE_SCHEMA = "edge_receipt_state_v1"
REPORT_SCHEMA = "edge_receipt_report_v1"
RECEIPT_SCHEMA = "edge_receipt_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "fail_open_for_paper_entry": True,
    "live_changed": False,
    "orders_sent": False,
    "risk_changed": False,
    "telegram_sent": False,
}
OPERATIONAL_HIGH_SCHEMA = "operational_high_edge_receipt_v1"
OPERATIONAL_HIGH_STATIONS = {"ZHHH"}
HKO_DECIMAL_PHASE_SCHEMA = "hko_decimal_phase_edge_receipt_v1"


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def append_jsonl(path: Path, rows: list[Mapping[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(canonical(row) + "\n")


def read_jsonl_tail(path: Path, offset: int) -> tuple[list[dict[str, Any]], int]:
    """Read only complete new rows; an incomplete EOF row is retried next cycle."""
    if not path.exists():
        return [], 0
    size = path.stat().st_size
    if offset < 0 or offset > size:
        offset = size
    rows: list[dict[str, Any]] = []
    cursor = offset
    with path.open("rb") as handle:
        handle.seek(offset)
        while True:
            start = handle.tell()
            raw = handle.readline()
            if not raw:
                cursor = handle.tell()
                break
            if not raw.endswith(b"\n"):
                cursor = start
                break
            cursor = handle.tell()
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(value, dict):
                rows.append(value)
    return rows, cursor


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = read_json(path)
    if not isinstance(value, dict) or value.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("edge receipt contract identity mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("edge receipt fail-open safety mismatch")
    expected = {"ENTRY", "WAITING", "REJECTED", "EXPIRED", "OBSERVATION_ONLY", "RECEIPT_ERROR"}
    if set(value.get("allowed_statuses") or []) != expected:
        raise ValueError("edge receipt visible statuses mismatch")
    return value, digest(value)


def _unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = _unsigned(state)
    return {**value, "state_integrity_sha256": digest(value)}


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("contract_sha256") != contract_sha256:
        raise ValueError("edge receipt state identity mismatch")
    if state.get("safety") != SAFETY or parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("edge receipt state safety or boundary mismatch")
    if state.get("state_integrity_sha256") != digest(_unsigned(state)):
        raise ValueError("edge receipt state integrity mismatch")
    return dict(state)


def _policy(card: Mapping[str, Any]) -> tuple[str | None, Mapping[str, Any]]:
    policies = card.get("execution_policies") or {}
    if not isinstance(policies, Mapping) or not policies:
        return None, {}
    name = sorted(policies)[0]
    value = policies.get(name)
    return name, value if isinstance(value, Mapping) else {}


def signal_id(card: Mapping[str, Any]) -> str:
    selection = card.get("selection") or {}
    return digest({
        "station": str(card.get("station") or "").upper(),
        "local_date": str(card.get("local_date") or ""),
        "event_slug": str(card.get("event_slug") or ""),
        "signal_generation_id": selection.get("capture_generation_id"),
        "target_token_id": card.get("token_id"),
        "side": card.get("side"),
    })


def economic_event_id(row: Mapping[str, Any]) -> str:
    return "|".join((
        str(row.get("station") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("event_slug") or ""),
    ))


def _owner_receipt_index(owner: Mapping[str, Any]) -> dict[tuple[str, str, str, str], Mapping[str, Any]]:
    result = {}
    for row in (owner.get("receipts") or {}).values():
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("station") or "").upper(), str(row.get("local_date") or ""),
            str(row.get("event_slug") or ""), str(row.get("token_id") or ""),
        )
        result[key] = row
    return result


def _status(card: Mapping[str, Any], owner_receipt: Mapping[str, Any] | None) -> tuple[str, str]:
    if owner_receipt:
        decision = str(owner_receipt.get("decision") or "")
        if decision in {"ACCEPTED_NEW_POSITION", "ACCEPTED_REPLACEMENT"}:
            return "ENTRY", decision
        if decision == "WAITING_OWNER_ENTRY":
            return "WAITING", str(owner_receipt.get("reason") or decision)
        if decision == "REJECTED":
            return "REJECTED", str(owner_receipt.get("reason") or decision)
    _, policy = _policy(card)
    source = str(policy.get("status") or "")
    if "EXPIRED" in source:
        return "EXPIRED", source
    if "WAITING" in source or source == "OWNER_PROPOSAL_READY":
        return "WAITING", source or "owner_decision_not_observed"
    return "OBSERVATION_ONLY", source or "no_owner_candidate_status"


def _depth(rows: Any) -> float | None:
    values = [float(row.get("size")) for row in (rows or []) if isinstance(row, Mapping) and row.get("size") is not None]
    return round(sum(values), 8) if values else None


def _best(rows: Any, *, bid: bool) -> float | None:
    values = [float(row.get("price")) for row in (rows or []) if isinstance(row, Mapping) and row.get("price") is not None]
    if not values:
        return None
    return max(values) if bid else min(values)


def _quote_index(atomic: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    result: dict[str, Mapping[str, Any]] = {}
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        for row in event.get("market_ladder") or []:
            if not isinstance(row, Mapping) or not row.get("token_id"):
                continue
            token = str(row["token_id"])
            if parse_time(row.get("captured_at_utc")) is not None:
                result[token] = row
    return result


def _executable_bid_vwap(quote: Mapping[str, Any], shares: float) -> tuple[float, float] | None:
    if shares <= 0:
        return None
    remaining, proceeds, depth = shares, 0.0, 0.0
    bids = sorted(
        (row for row in quote.get("bids_top") or [] if isinstance(row, Mapping)),
        key=lambda row: float(row.get("price") or 0), reverse=True,
    )
    for row in bids:
        price, size = float(row.get("price") or 0), float(row.get("size") or 0)
        if price <= 0 or size <= 0:
            continue
        depth += size
        take = min(remaining, size); proceeds += take * price; remaining -= take
        if remaining <= 1e-9:
            return round(proceeds / shares, 8), round(depth, 8)
    return None


def _ask_cost(quote: Mapping[str, Any], shares: float) -> dict[str, Any]:
    remaining, cost = shares, 0.0
    asks = sorted(
        (row for row in quote.get("asks_top") or [] if isinstance(row, Mapping)),
        key=lambda row: float(row.get("price") or 0),
    )
    for row in asks:
        price, size = float(row.get("price") or 0), float(row.get("size") or 0)
        if price <= 0 or size <= 0:
            continue
        take = min(remaining, size); cost += take * price; remaining -= take
        if remaining <= 1e-9:
            return {"fully_filled": True, "shares": shares, "average_ask_vwap": round(cost / shares, 8),
                    "gross_cost_usd": round(cost, 8)}
    return {"fully_filled": False, "shares": round(shares - remaining, 8),
            "average_ask_vwap": None, "gross_cost_usd": round(cost, 8)}


def _market_role(event: Mapping[str, Any], bucket: float, side: str) -> Mapping[str, Any] | None:
    matches = [row for row in event.get("market_ladder") or [] if isinstance(row, Mapping)
               and _number(row.get("bucket_normalized_c")) == bucket and str(row.get("side")) == side]
    return matches[0] if len(matches) == 1 else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _role_receipt(name: str, quote: Mapping[str, Any] | None) -> dict[str, Any]:
    if not quote:
        return {"role": name, "status": "NO_EVIDENCE", "reason": "exact_bucket_side_missing"}
    minimum = _number(quote.get("order_min_size"))
    one_dollar = dict(quote.get("fill_1usd") or {})
    min_fill = _ask_cost(quote, minimum) if minimum and minimum > 0 else None
    min_cost = (min_fill or {}).get("gross_cost_usd")
    return {
        "role": name, "status": "PROVEN_CAUSAL_BOOK", "bucket_label": quote.get("bucket_label"),
        "bucket_interval_c": quote.get("bucket_interval_c"), "side": quote.get("side"),
        "token_id": quote.get("token_id"), "quote_timestamp_utc": quote.get("captured_at_utc"),
        "capture_generation_id": quote.get("capture_generation_id"), "best_bid": quote.get("best_bid"),
        "best_ask": quote.get("best_ask"), "top_bid_ladder": quote.get("bids_top") or [],
        "top_ask_ladder": quote.get("asks_top") or [], "bid_depth_usd": quote.get("bid_depth_usd"),
        "ask_depth_usd": quote.get("ask_depth_usd"), "spread": quote.get("spread"),
        "minimum_shares": minimum, "one_dollar_fill": one_dollar,
        "minimum_shares_fill": min_fill,
        "adaptive_size_required": bool(min_cost is not None and min_cost > 1.0),
        "adaptive_size_within_frozen_cap": bool(min_cost is not None and min_cost <= 5.25),
        "book_hash": quote.get("book_hash"), "price_used_for_selection": False,
    }


def _hko_phase(observed_at_local: Any) -> str:
    observed = parse_time(observed_at_local)
    if observed is None:
        return "UNKNOWN"
    if observed.hour < 12:
        return "BEFORE_12"
    if observed.hour < 14:
        return "12_TO_14"
    return "AFTER_14"


def build_hko_decimal_phase_receipt(
    snapshot: Mapping[str, Any], previous: Mapping[str, Any] | None,
    atomic: Mapping[str, Any], *, boundary: datetime, captured_at: datetime,
) -> dict[str, Any]:
    """Freeze HKO decimal/phase evidence without selecting or owning a trade."""
    station = str(snapshot.get("station") or "").upper()
    local_date = str(snapshot.get("date") or "")
    observed = parse_time(snapshot.get("observed_at_utc"))
    observed_local = parse_time(snapshot.get("observed_at_local"))
    running_max = _number(snapshot.get("hko_running_daily_max_c"))
    current = _number(snapshot.get("hko_current_temp_c"))
    if station != "HKO" or not local_date or observed is None or observed_local is None:
        raise ValueError("HKO snapshot identity incomplete")
    if snapshot.get("bucket_rule") != "one_decimal_floor" or running_max is None or current is None:
        raise ValueError("HKO decimal source contract incomplete")
    if snapshot.get("hko_source_day_epoch_confirmed") is not True:
        raise ValueError("HKO source-day epoch is not confirmed")
    reached = float(int(running_max // 1)); exact_next = reached + 1.0
    previous_current = _number((previous or {}).get("hko_current_temp_c"))
    previous_max = _number((previous or {}).get("hko_running_daily_max_c"))
    current_delta = None if previous_current is None else round(current - previous_current, 3)
    if previous_max is None or running_max > previous_max:
        motion = "NEW_DECIMAL_HIGH"
    elif current_delta is not None and current_delta > 0:
        motion = "REHEATING_BELOW_HIGH"
    elif current_delta is not None and current_delta < 0:
        motion = "COOLING_FROM_HIGH"
    else:
        motion = "PLATEAU"
    events = [row for row in atomic.get("events") or [] if isinstance(row, Mapping)
              and str(row.get("icao") or "").upper() == "HKO"
              and str(row.get("local_date") or "") == local_date]
    event = events[0] if len(events) == 1 else {}
    roles = {
        "YES_REACHED_EXACT": _role_receipt("YES_REACHED_EXACT", _market_role(event, reached, "YES")),
        "NO_REACHED_EXACT": _role_receipt("NO_REACHED_EXACT", _market_role(event, reached, "NO")),
        "YES_EXACT_NEXT": _role_receipt("YES_EXACT_NEXT", _market_role(event, exact_next, "YES")),
        "NO_EXACT_NEXT": _role_receipt("NO_EXACT_NEXT", _market_role(event, exact_next, "NO")),
    }
    generation = str(event.get("capture_generation_id") or "") or None
    rid = digest({"schema": HKO_DECIMAL_PHASE_SCHEMA, "date": local_date,
                  "observed_at_utc": observed.isoformat(),
                  "generated_at_utc": snapshot.get("generated_at_utc")})
    return {
        "schema_version": RECEIPT_SCHEMA, "receipt_subtype": HKO_DECIMAL_PHASE_SCHEMA,
        "receipt_id": rid,
        "economic_event_id": economic_event_id({"station": "HKO", "local_date": local_date,
                                                   "event_slug": event.get("event_slug")}),
        "cohort_type": "FORWARD" if observed > boundary else "HISTORICAL_DIAGNOSTIC",
        "eligible_for_profit_proof": False, "captured_at_utc": captured_at.isoformat(),
        "identity": {"station": "HKO", "local_date": local_date,
                     "event_slug": event.get("event_slug"), "signal_observed_at_utc": observed.isoformat(),
                     "signal_received_at_utc": snapshot.get("generated_at_utc"),
                     "signal_generation_id": snapshot.get("collector_sha256"),
                     "authority_generation_id": snapshot.get("final_source_payload_sha256"),
                     "book_generation_id": generation, "target_token_id": None},
        "weather": {"settlement_station": "HKO", "support_station": "VHHH",
            "support_station_decision_influence": False, "bucket_rule": "one_decimal_floor",
            "current_temp_c": current, "previous_current_temp_c": previous_current,
            "current_delta_c": current_delta, "running_decimal_max_c": running_max,
            "previous_running_decimal_max_c": previous_max, "reached_bucket": int(reached),
            "exact_next_bucket": int(exact_next),
            "distance_to_next_boundary_c": round(exact_next - running_max, 3),
            "decimal_fraction_c": round(running_max - reached, 3),
            "local_phase": _hko_phase(snapshot.get("observed_at_local")), "motion": motion,
            "reached_truth_status": "PROVISIONAL_REACHED_OBSERVED",
            "terminal_truth_status": "PROVEN" if snapshot.get("final_published") is True else "UNPROVEN",
            "official_daily_max_c": snapshot.get("hko_final_daily_max_c"),
            "source_day_epoch_status": snapshot.get("hko_source_day_epoch_status"),
            "evidence_grade": {"source_identity": "PROVEN", "decimal_max": "PROVEN",
                "day_phase": "PROVEN", "terminal_max": (
                    "PROVEN" if snapshot.get("final_published") is True else "NO_EVIDENCE")}},
        "market_roles": roles,
        "decision": {"status": "OBSERVATION_ONLY", "reason": "hko_decimal_phase_measurement_only"},
        "economic_ownership": {"owner_created": False, "position_created": False,
            "station_day_claimed": False, "may_observe_yes_or_no": True, "pnl_combined": False},
        "outcome": {"first_market_reprice_timestamp_utc": None,
            "official_settlement": snapshot.get("hko_final_daily_max_c"),
            "realized_paper_tp_pnl_after_costs_usd": None}, "safety": dict(SAFETY),
    }


def build_operational_high_receipt(result: Mapping[str, Any], *, boundary: datetime,
                                   captured_at: datetime) -> dict[str, Any]:
    if result.get("status") != "PROVEN" or not result.get("artifact"):
        raise ValueError("operational high atomic evidence is not proven")
    artifact = Path(str(result["artifact"]))
    with gzip.open(artifact, "rt", encoding="utf-8") as handle:
        bundle = json.load(handle)
    request = bundle.get("request") or {}
    station = str(request.get("station") or "").upper()
    if station not in OPERATIONAL_HIGH_STATIONS:
        raise ValueError("station is outside operational-high receipt scope")
    events = [row for row in (bundle.get("atomic_probability_passport") or {}).get("events") or []
              if isinstance(row, Mapping) and str(row.get("icao") or "").upper() == station
              and str(row.get("local_date") or "") == str(request.get("local_date") or "")]
    if len(events) != 1:
        raise ValueError("exact station-date atomic event missing or duplicate")
    event = events[0]
    generation = str(event.get("capture_generation_id") or "")
    new_max = _number(request.get("new_max_native")); previous_max = _number(request.get("previous_max_native"))
    observed = parse_time(request.get("observed_at_utc"))
    if new_max is None or previous_max is None or observed is None or not generation:
        raise ValueError("operational high identity incomplete")
    roles = {
        "YES_REACHED_EXACT": _role_receipt("YES_REACHED_EXACT", _market_role(event, new_max, "YES")),
        "NO_PREVIOUS_EXACT": _role_receipt("NO_PREVIOUS_EXACT", _market_role(event, previous_max, "NO")),
        "YES_EXACT_NEXT": _role_receipt("YES_EXACT_NEXT", _market_role(event, new_max + 1.0, "YES")),
    }
    role_generations = {row.get("capture_generation_id") for row in roles.values() if row.get("status") == "PROVEN_CAUSAL_BOOK"}
    if role_generations != {generation}:
        raise ValueError("operational high role generation mismatch")
    forward = observed > boundary
    rid = digest({"schema": OPERATIONAL_HIGH_SCHEMA, "request_id": request.get("request_id"),
                  "capture_generation_id": generation})
    return {
        "schema_version": RECEIPT_SCHEMA, "receipt_subtype": OPERATIONAL_HIGH_SCHEMA,
        "receipt_id": rid, "economic_event_id": economic_event_id({**request, "event_slug": event.get("event_slug")}),
        "cohort_type": "FORWARD" if forward else "HISTORICAL_DIAGNOSTIC",
        "eligible_for_profit_proof": False, "captured_at_utc": captured_at.isoformat(),
        "identity": {"station": station, "local_date": request.get("local_date"),
                     "event_slug": event.get("event_slug"), "signal_observed_at_utc": request.get("observed_at_utc"),
                     "signal_received_at_utc": request.get("captured_at_utc"),
                     "signal_generation_id": request.get("request_id"), "authority_generation_id": None,
                     "book_generation_id": generation, "target_token_id": None},
        "weather": {"operational_source": request.get("trigger_source"),
                    "operational_source_role": "observation_only",
                    "previous_operational_max_c": previous_max, "reached_operational_max_c": new_max,
                    "reached_truth_status": "PROVISIONAL_REACHED_OBSERVED",
                    "terminal_truth_status": "UNPROVEN", "official_daily_max_c": None,
                    "local_day_max_provenance": request.get("local_day_max_provenance"),
                    "strict_authority_confirmed_at_utc": None},
        "market_roles": roles,
        "decision": {"status": "OBSERVATION_ONLY", "reason": "operational_high_measurement_only"},
        "economic_ownership": {"owner_created": False, "position_created": False,
                               "may_observe_yes_or_no": True, "pnl_combined": False},
        "outcome": {"first_market_reprice_timestamp_utc": None, "official_settlement": None,
                    "realized_paper_tp_pnl_after_costs_usd": None},
        "safety": dict(SAFETY),
    }


def update_market_outcome(
    receipt: dict[str, Any], previous: Mapping[str, Any] | None,
    quote: Mapping[str, Any] | None,
) -> dict[str, Any]:
    outcome = dict(receipt.get("outcome") or {})
    prior = (previous or {}).get("outcome") or {}
    for key, value in prior.items():
        if outcome.get(key) is None and value is not None:
            outcome[key] = value
    if not quote:
        receipt["outcome"] = outcome
        return receipt
    quote_at = parse_time(quote.get("captured_at_utc"))
    observed_at = parse_time((receipt.get("identity") or {}).get("signal_observed_at_utc"))
    if quote_at is None or observed_at is None or quote_at <= observed_at:
        receipt["outcome"] = outcome
        return receipt
    shares = (receipt.get("causal_book") or {}).get("shares")
    entry_vwap = (receipt.get("causal_book") or {}).get("average_ask_vwap")
    if shares is None or entry_vwap is None:
        receipt["outcome"] = outcome
        return receipt
    fill = _executable_bid_vwap(quote, float(shares))
    if fill is None:
        receipt["outcome"] = outcome
        return receipt
    bid_vwap, depth = fill
    if outcome.get("first_market_reprice_timestamp_utc") is None:
        outcome["first_market_reprice_timestamp_utc"] = quote_at.isoformat()
        outcome["lead_time_seconds"] = round((quote_at - observed_at).total_seconds(), 3)
        outcome["price_at_first_reprice"] = bid_vwap
        outcome["first_reprice_book_hash"] = quote.get("book_hash")
    previous_max = outcome.get("maximum_executable_bid")
    outcome["maximum_executable_bid"] = max(float(previous_max), bid_vwap) if previous_max is not None else bid_vwap
    return_ratio = round(bid_vwap / float(entry_vwap) - 1.0, 8)
    previous_tp = outcome.get("maximum_executable_tp")
    outcome["maximum_executable_tp"] = max(float(previous_tp), return_ratio) if previous_tp is not None else return_ratio
    outcome["exit_depth"] = depth
    previous_mfe = outcome.get("maximum_favorable_excursion")
    previous_mae = outcome.get("maximum_adverse_excursion")
    outcome["maximum_favorable_excursion"] = max(float(previous_mfe), return_ratio) if previous_mfe is not None else return_ratio
    outcome["maximum_adverse_excursion"] = min(float(previous_mae), return_ratio) if previous_mae is not None else return_ratio
    outcome["executable_reprice_evidence"] = "PROVEN_BID_DEPTH"
    receipt["outcome"] = outcome
    return receipt


def build_receipt(
    card: Mapping[str, Any], owner: Mapping[str, Any], *, boundary: datetime,
    baseline_signal_ids: set[str], captured_at: datetime,
) -> dict[str, Any]:
    required = ("station", "local_date", "event_slug", "token_id")
    if any(not card.get(key) for key in required):
        raise ValueError("signal identity incomplete")
    selection = card.get("selection") or {}
    authority = selection.get("source_authority_receipt") or {}
    evidence = card.get("proposal_evidence") or {}
    crossing = evidence.get("crossing_assessment") or {}
    remaining = crossing.get("remaining_gain") or {}
    policy_name, policy = _policy(card)
    proposal_entry = policy.get("entry") or {}
    key = (
        str(card.get("station") or "").upper(), str(card.get("local_date") or ""),
        str(card.get("event_slug") or ""), str(card.get("token_id") or ""),
    )
    owner_receipt = _owner_receipt_index(owner).get(key)
    status, reason = _status(card, owner_receipt)
    entry = (owner_receipt or {}).get("entry") or proposal_entry
    observed_at = parse_time(selection.get("weather_observed_at_utc"))
    sid = signal_id(card)
    forward = sid not in baseline_signal_ids and observed_at is not None and observed_at > boundary
    cohort = "FORWARD" if forward else "HISTORICAL_DIAGNOSTIC"
    asks = list(entry.get("asks_top") or proposal_entry.get("asks_top") or [])
    bids = list(entry.get("bids_top") or proposal_entry.get("bids_top") or [])
    best_ask, best_bid = _best(asks, bid=False), _best(bids, bid=True)
    shares = entry.get("shares")
    minimum = entry.get("order_min_size") or proposal_entry.get("order_min_size")
    total = entry.get("total_cost_usd")
    positions = owner.get("positions") or {}
    position = positions.get(f"{key[0]}|{key[1]}") or {}
    if position and str(position.get("token_id") or "") != key[3]:
        position = {}
    tranches = position.get("tranches") or {}
    official = position.get("official_settlement")
    return {
        "schema_version": RECEIPT_SCHEMA,
        "receipt_id": sid,
        "economic_event_id": economic_event_id(card),
        "cohort_type": cohort,
        "eligible_for_profit_proof": forward,
        "captured_at_utc": captured_at.isoformat(),
        "identity": {
            "station": key[0], "local_date": key[1], "event_slug": key[2],
            "signal_observed_at_utc": selection.get("weather_observed_at_utc"),
            "signal_received_at_utc": selection.get("source_received_at_utc"),
            "signal_generation_id": selection.get("capture_generation_id"),
            "authority_generation_id": authority.get("capture_generation_id"),
            "book_generation_id": entry.get("capture_generation_id") or proposal_entry.get("capture_generation_id"),
            "target_token_id": key[3],
        },
        "weather": {
            "authorized_maximum_c": authority.get("authorized_max_c"),
            "authorized_maximum_basis": authority.get("basis"),
            "current_temperature_c": crossing.get("observed_max_c"),
            "previous_temperature_c": None,
            "elapsed_seconds": None,
            "temperature_delta_c": None,
            "heating_rate_c_per_hour": None,
            "heating_verdict": crossing.get("heating_verdict"),
            "running_maximum_c": crossing.get("observed_max_c"),
            "remaining_heat_low_c": remaining.get("low_c"),
            "remaining_heat_median_c": remaining.get("median_c"),
            "remaining_heat_high_c": remaining.get("high_c"),
            "remaining_heat_source_timestamp_utc": remaining.get("source_observed_at_utc"),
            "causal_clock_utc": remaining.get("computed_at_utc") or selection.get("selected_at_utc"),
            "local_day_phase": remaining.get("phase_band"),
            "evidence_grade": {
                "authorized_maximum": "PROVEN" if authority.get("authorized_max_c") is not None else "NO_EVIDENCE",
                "heating_verdict": "PROVEN" if crossing.get("heating_verdict") else "NO_EVIDENCE",
                "previous_temperature_and_rate": "NO_EVIDENCE",
                "remaining_heat": remaining.get("status") or "NO_EVIDENCE",
            },
        },
        "selection": {
            "current_reached_bucket_interval_c": crossing.get("current_bucket_interval_c"),
            "exact_next_bucket": card.get("target_bucket_label"),
            "exact_next_bucket_interval_c": crossing.get("next_bucket_interval_c") or card.get("target_bucket_interval_c"),
            "distance_to_next_boundary_c": crossing.get("exact_boundary_distance_c"),
            "target_token_id": key[3], "side": card.get("side"),
            "crossing_status": crossing.get("status"),
            "selection_reasons": list(crossing.get("reasons") or []),
            "price_used_for_selection": False,
            "proposal_class": selection.get("proposal_class"),
            "formula_version": selection.get("formula_version"),
        },
        "causal_book": {
            "quote_timestamp_utc": entry.get("quote_captured_at_utc") or proposal_entry.get("quote_captured_at_utc"),
            "best_bid": best_bid, "best_ask": best_ask,
            "top_bid_ladder": bids, "top_ask_ladder": asks,
            "bid_depth_shares": _depth(bids), "ask_depth_shares": _depth(asks),
            "spread": round(best_ask - best_bid, 8) if best_ask is not None and best_bid is not None else None,
            "minimum_shares": minimum,
            "adaptive_size_used": bool(total is not None and float(total) > 1.0 and shares is not None and minimum is not None and float(shares) >= float(minimum)),
            "shares": shares, "average_ask_vwap": entry.get("average_price"),
            "fee_usd": entry.get("fee_usd"), "slippage_usd": entry.get("slippage_usd"),
            "total_paper_cost_usd": total, "book_hash": entry.get("book_hash") or proposal_entry.get("book_hash"),
            "execution_policy": policy_name,
        },
        "decision": {"status": status, "reason": reason, "owner_receipt_id": (owner_receipt or {}).get("receipt_id")},
        "outcome": {
            "first_market_reprice_timestamp_utc": position.get("first_market_reprice_timestamp_utc"),
            "lead_time_seconds": position.get("lead_time_seconds"),
            "price_at_first_reprice": position.get("price_at_first_reprice"),
            "maximum_executable_bid": position.get("maximum_executable_bid"),
            "maximum_executable_tp": position.get("maximum_executable_tp"),
            "exit_depth": position.get("exit_depth"),
            "tp25_timestamp_utc": (tranches.get("TP25") or {}).get("closed_at_utc"),
            "tp50_timestamp_utc": (tranches.get("TP50") or {}).get("closed_at_utc"),
            "tp90_timestamp_utc": (tranches.get("TP90") or {}).get("closed_at_utc"),
            "paper_exit": position.get("upgrade_history"),
            "realized_paper_tp_pnl_after_costs_usd": position.get("realized_paper_tp_usd"),
            "maximum_favorable_excursion": position.get("maximum_favorable_excursion"),
            "maximum_adverse_excursion": position.get("maximum_adverse_excursion"),
            "official_settlement": official,
            "winning_bucket": (official or {}).get("official_daily_max_c") if isinstance(official, Mapping) else None,
            "official_hold_result_usd": (official or {}).get("realized_pnl_usd") if isinstance(official, Mapping) else None,
            "executable_tp_requires_bid_depth": True,
        },
        "safety": dict(SAFETY),
    }


def _receipt_error(card: Mapping[str, Any], error: Exception, captured_at: datetime) -> dict[str, Any]:
    identity = {key: card.get(key) for key in ("station", "local_date", "event_slug", "token_id")}
    return {
        "schema_version": RECEIPT_SCHEMA,
        "receipt_id": digest({"error": identity, "at": captured_at.isoformat()}),
        "economic_event_id": economic_event_id(card),
        "cohort_type": "FORWARD",
        "eligible_for_profit_proof": False,
        "captured_at_utc": captured_at.isoformat(),
        "identity": identity,
        "decision": {"status": "RECEIPT_ERROR", "reason": f"{type(error).__name__}: {error}"},
        "safety": dict(SAFETY),
    }


def _authority_controls(authority: Mapping[str, Any], signal_events: set[str], *, boundary: datetime) -> list[dict[str, Any]]:
    generated = parse_time(authority.get("generated_at_utc"))
    forward = generated is not None and generated > boundary
    controls = []
    for row in authority.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        event_id = economic_event_id(row)
        if not all(event_id.split("|")) or event_id in signal_events:
            continue
        source = row.get("source_authority") or {}
        controls.append({
            "schema_version": RECEIPT_SCHEMA,
            "receipt_id": digest({"control": event_id, "boundary": boundary.isoformat()}),
            "economic_event_id": event_id,
            "cohort_type": "NO_SIGNAL_CONTROL" if forward else "HISTORICAL_DIAGNOSTIC",
            "eligible_for_profit_proof": forward,
            "captured_at_utc": authority.get("generated_at_utc"),
            "identity": {
                "station": row.get("station"), "local_date": row.get("local_date"),
                "event_slug": row.get("event_slug"), "signal_observed_at_utc": None,
                "signal_generation_id": None, "authority_generation_id": row.get("capture_generation_id"),
                "book_generation_id": (row.get("book_coverage") or {}).get("capture_generation_id"),
                "target_token_id": None,
            },
            "weather": {
                "authorized_maximum_c": source.get("authorized_max_c"),
                "authorized_maximum_basis": source.get("basis"),
                "running_maximum_c": source.get("running_max_c"),
                "evidence_grade": row.get("verdict") or "NO_EVIDENCE",
            },
            "selection": None, "causal_book": None,
            "decision": {"status": "OBSERVATION_ONLY", "reason": "no_canonical_signal_observed"},
            "outcome": {"official_settlement": None, "realized_paper_tp_pnl_after_costs_usd": None},
            "safety": dict(SAFETY),
        })
    return controls


def initialize_state(contract_sha256: str, proposal_board: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    baseline = sorted(signal_id(card) for card in proposal_board.get("cards") or [] if isinstance(card, Mapping))
    return seal({
        "schema_version": STATE_SCHEMA, "contract_sha256": contract_sha256,
        "activation_boundary_utc": reference.isoformat(), "baseline_signal_ids": baseline,
        "receipts": {}, "seen_event_ids": [], "recent_errors": [],
        "cumulative": {"signals_seen": 0, "controls_seen": 0, "receipt_errors": 0, "status_counts": {}},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    })


def process_cycle(
    proposal_board: Mapping[str, Any], owner: Mapping[str, Any], authority: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str, *, reference: datetime,
    atomic: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = parse_time(current["activation_boundary_utc"]); assert boundary
    baseline = set(current.get("baseline_signal_ids") or [])
    receipts = dict(current.get("receipts") or {})
    seen = list(current.get("seen_event_ids") or [])
    seen_set = set(seen)
    errors = list(current.get("recent_errors") or [])
    cumulative = dict(current.get("cumulative") or {})
    statuses = Counter(cumulative.get("status_counts") or {})
    journal: list[dict[str, Any]] = []
    signal_events = set()
    candidates = [card for card in proposal_board.get("cards") or [] if isinstance(card, Mapping)]
    quotes = _quote_index(atomic or {})
    for card in candidates:
        signal_events.add(economic_event_id(card))
        try:
            receipt = build_receipt(card, owner, boundary=boundary, baseline_signal_ids=baseline, captured_at=reference)
        except Exception as error:
            receipt = _receipt_error(card, error, reference)
            errors.append(receipt)
            cumulative["receipt_errors"] = int(cumulative.get("receipt_errors") or 0) + 1
        rid = receipt["receipt_id"]
        previous = receipts.get(rid)
        receipt = update_market_outcome(receipt, previous, quotes.get(str(card.get("token_id") or "")))
        if previous is not None:
            receipt["captured_at_utc"] = previous.get("captured_at_utc") or receipt["captured_at_utc"]
        receipts[rid] = receipt
        fingerprint_receipt = {key: value for key, value in receipt.items() if key != "captured_at_utc"}
        fingerprint = digest(fingerprint_receipt)
        event_id = digest({"receipt_id": rid, "fingerprint": fingerprint})
        if event_id not in seen_set:
            seen.append(event_id); seen_set.add(event_id)
            event_name = "CONTROL_CAPTURED" if receipt.get("cohort_type") == "NO_SIGNAL_CONTROL" else (
                "ENTRY_FILLED" if (receipt.get("decision") or {}).get("status") == "ENTRY" else "PROPOSAL_CREATED")
            journal.append({"event_id": event_id, "event": event_name, "recorded_at_utc": reference.isoformat(), "receipt": receipt})
            if previous is None:
                cumulative["signals_seen"] = int(cumulative.get("signals_seen") or 0) + 1
                statuses[(receipt.get("decision") or {}).get("status") or "RECEIPT_ERROR"] += 1
    for receipt in _authority_controls(authority, signal_events, boundary=boundary):
        rid = receipt["receipt_id"]
        if rid in receipts:
            continue
        receipts[rid] = receipt
        event_id = digest({"receipt_id": rid, "cohort": receipt["cohort_type"]})
        if event_id not in seen_set:
            seen.append(event_id); seen_set.add(event_id)
            journal.append({"event_id": event_id, "event": "CONTROL_CAPTURED", "recorded_at_utc": reference.isoformat(), "receipt": receipt})
        cumulative["controls_seen"] = int(cumulative.get("controls_seen") or 0) + 1
        statuses["OBSERVATION_ONLY"] += 1
    limits = contract["state_limits"]
    ordered = sorted(receipts.values(), key=lambda row: str(row.get("captured_at_utc") or ""))[-int(limits["recent_receipts"]):]
    next_state = seal({
        **_unsigned(current), "receipts": {row["receipt_id"]: row for row in ordered},
        "seen_event_ids": seen[-int(limits["seen_event_ids"]):],
        "recent_errors": errors[-int(limits["recent_errors"]):],
        "cumulative": {**cumulative, "status_counts": dict(sorted(statuses.items()))},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY),
    })
    return next_state, journal


def process_operational_high_results(
    rows: list[Mapping[str, Any]], state: Mapping[str, Any], contract: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = parse_time(current.get("operational_high_activation_boundary_utc")
                          or current["activation_boundary_utc"]); assert boundary
    receipts = dict(current.get("receipts") or {})
    seen = list(current.get("seen_event_ids") or []); seen_set = set(seen)
    errors = list(current.get("recent_errors") or [])
    cumulative = dict(current.get("cumulative") or {})
    statuses = Counter(cumulative.get("status_counts") or {})
    events: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("station") or "").upper() not in OPERATIONAL_HIGH_STATIONS:
            continue
        try:
            receipt = build_operational_high_receipt(row, boundary=boundary, captured_at=reference)
        except Exception as error:
            identity = {key: row.get(key) for key in ("station", "local_date", "request_id", "artifact")}
            receipt = {
                "schema_version": RECEIPT_SCHEMA, "receipt_subtype": OPERATIONAL_HIGH_SCHEMA,
                "receipt_id": digest({"operational_high_error": identity}),
                "economic_event_id": "|".join((str(row.get("station") or "").upper(),
                                                str(row.get("local_date") or ""), "")),
                "cohort_type": "FORWARD", "eligible_for_profit_proof": False,
                "captured_at_utc": reference.isoformat(), "identity": identity,
                "decision": {"status": "RECEIPT_ERROR", "reason": f"{type(error).__name__}: {error}"},
                "paper_entry_blocked": False, "safety": dict(SAFETY),
            }
            errors.append(receipt)
            cumulative["receipt_errors"] = int(cumulative.get("receipt_errors") or 0) + 1
        rid = receipt["receipt_id"]
        if rid in receipts:
            continue
        receipts[rid] = receipt
        event_id = digest({"operational_high_receipt_id": rid})
        if event_id not in seen_set:
            seen.append(event_id); seen_set.add(event_id)
            events.append({"event_id": event_id, "event": "OPERATIONAL_HIGH_OBSERVED",
                           "recorded_at_utc": reference.isoformat(), "receipt": receipt})
        cumulative["operational_highs_seen"] = int(cumulative.get("operational_highs_seen") or 0) + 1
        statuses[(receipt.get("decision") or {}).get("status") or "RECEIPT_ERROR"] += 1
    limits = contract["state_limits"]
    ordered = sorted(receipts.values(), key=lambda value: str(value.get("captured_at_utc") or ""))[-int(limits["recent_receipts"]):]
    next_state = seal({**_unsigned(current), "receipts": {row["receipt_id"]: row for row in ordered},
                       "seen_event_ids": seen[-int(limits["seen_event_ids"]):],
                       "recent_errors": errors[-int(limits["recent_errors"]):],
                       "cumulative": {**cumulative, "status_counts": dict(sorted(statuses.items()))},
                       "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY)})
    return next_state, events


def process_hko_decimal_snapshots(
    rows: list[Mapping[str, Any]], state: Mapping[str, Any], contract: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime, atomic: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    boundary = parse_time(current.get("hko_decimal_phase_activation_boundary_utc")
                          or current["activation_boundary_utc"]); assert boundary
    receipts = dict(current.get("receipts") or {}); seen = list(current.get("seen_event_ids") or [])
    seen_set = set(seen); errors = list(current.get("recent_errors") or [])
    cumulative = dict(current.get("cumulative") or {}); statuses = Counter(cumulative.get("status_counts") or {})
    last = dict(current.get("hko_last_observation_by_date") or {}); events: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda value: str(value.get("observed_at_utc") or "")):
        if str(row.get("station") or "").upper() != "HKO":
            continue
        local_date = str(row.get("date") or ""); previous = last.get(local_date)
        fingerprint = (row.get("observed_at_utc"), row.get("hko_current_temp_c"), row.get("hko_running_daily_max_c"))
        prior_fingerprint = ((previous or {}).get("observed_at_utc"), (previous or {}).get("hko_current_temp_c"),
                             (previous or {}).get("hko_running_daily_max_c"))
        if fingerprint == prior_fingerprint:
            continue
        try:
            receipt = build_hko_decimal_phase_receipt(row, previous, atomic or {}, boundary=boundary,
                                                       captured_at=reference)
        except Exception as error:
            identity = {key: row.get(key) for key in ("station", "date", "observed_at_utc")}
            receipt = {"schema_version": RECEIPT_SCHEMA, "receipt_subtype": HKO_DECIMAL_PHASE_SCHEMA,
                "receipt_id": digest({"hko_decimal_error": identity}), "economic_event_id": f"HKO|{local_date}|",
                "cohort_type": "FORWARD", "eligible_for_profit_proof": False,
                "captured_at_utc": reference.isoformat(), "identity": identity,
                "decision": {"status": "RECEIPT_ERROR", "reason": f"{type(error).__name__}: {error}"},
                "paper_entry_blocked": False, "safety": dict(SAFETY)}
            errors.append(receipt); cumulative["receipt_errors"] = int(cumulative.get("receipt_errors") or 0) + 1
        rid = receipt["receipt_id"]
        if rid not in receipts:
            receipts[rid] = receipt; event_id = digest({"hko_decimal_phase_receipt_id": rid})
            if event_id not in seen_set:
                seen.append(event_id); seen_set.add(event_id)
                events.append({"event_id": event_id, "event": "HKO_DECIMAL_PHASE_OBSERVED",
                               "recorded_at_utc": reference.isoformat(), "receipt": receipt})
            cumulative["hko_decimal_phase_seen"] = int(cumulative.get("hko_decimal_phase_seen") or 0) + 1
            statuses[(receipt.get("decision") or {}).get("status") or "RECEIPT_ERROR"] += 1
        last[local_date] = dict(row)
    limits = contract["state_limits"]; compact_last = dict(sorted(last.items())[-7:])
    ordered = sorted(receipts.values(), key=lambda value: str(value.get("captured_at_utc") or ""))[-int(limits["recent_receipts"]):]
    next_state = seal({**_unsigned(current), "receipts": {row["receipt_id"]: row for row in ordered},
        "seen_event_ids": seen[-int(limits["seen_event_ids"]):], "recent_errors": errors[-int(limits["recent_errors"]):],
        "hko_last_observation_by_date": compact_last,
        "cumulative": {**cumulative, "status_counts": dict(sorted(statuses.items()))},
        "updated_at_utc": reference.isoformat(), "safety": dict(SAFETY)})
    return next_state, events


def report(state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    receipts = list((state.get("receipts") or {}).values())
    forward = [row for row in receipts if row.get("cohort_type") == "FORWARD"]
    controls = [row for row in receipts if row.get("cohort_type") == "NO_SIGNAL_CONTROL"]
    historical = [row for row in receipts if row.get("cohort_type") == "HISTORICAL_DIAGNOSTIC"]
    statuses = Counter((row.get("decision") or {}).get("status") for row in receipts)
    return {
        "schema_version": REPORT_SCHEMA, "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "summary": {
            "recent_receipts": len(receipts), "forward": len(forward),
            "no_signal_controls": len(controls), "historical_diagnostics": len(historical),
            "status_counts": dict(sorted(statuses.items())),
            "receipt_errors": statuses.get("RECEIPT_ERROR", 0),
        },
        "forward_receipts": forward, "no_signal_controls": controls,
        "historical_diagnostics": historical, "health": {
            "status": "PROVEN" if not statuses.get("RECEIPT_ERROR") else "NO_EVIDENCE",
            "fail_open_for_paper_entry": True,
            "decision_influence": False,
            "recent_errors": state.get("recent_errors") or [],
        }, "safety": dict(SAFETY),
    }


def markdown(value: Mapping[str, Any]) -> str:
    summary = value["summary"]
    lines = [
        "# Edge Receipt v1", "",
        f"Граница активации: `{value.get('activation_boundary_utc')}`", "",
        f"Новых forward-карточек: **{summary['forward']}**", 
        f"Контрольных дней без сигнала: **{summary['no_signal_controls']}**",
        f"Исторических диагностик: **{summary['historical_diagnostics']}**",
        f"Ошибок записи: **{summary['receipt_errors']}**", "",
        "Карточка только измеряет уже принятое решение. Она не выбирает корзину, не меняет размер и не блокирует paper-вход.",
    ]
    return "\n".join(lines) + "\n"


def record_global_error(output_dir: Path, error: Exception, *, reference: datetime) -> None:
    row = {
        "event_id": digest({"global_error": str(error), "at": reference.isoformat()}),
        "event": "RECEIPT_ERROR", "recorded_at_utc": reference.isoformat(),
        "status": "RECEIPT_ERROR", "reason": f"{type(error).__name__}: {error}",
        "paper_entry_blocked": False, "safety": dict(SAFETY),
    }
    append_jsonl(output_dir / f"errors_{reference.date().isoformat()}.jsonl", [row])
    atomic_json(output_dir / "health.json", row)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/edge_receipt_v1.json")
    parser.add_argument("--proposal-board", type=Path, default=ROOT / "outputs/single_owner_proposal_board_v2/latest.json")
    parser.add_argument("--owner-state", type=Path, default=ROOT / "outputs/single_owner_lifecycle_v2/state.json")
    parser.add_argument("--authority", type=Path, default=ROOT / "outputs/weather_source_authority_audit_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--operational-high-results", type=Path,
                        default=ROOT / "outputs/station_max_jump_atomic_v1/results.jsonl")
    parser.add_argument("--hko-snapshot-dir", type=Path,
                        default=ROOT / "outputs/hko_official_temperature_archive")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/edge_receipt_v1")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args(); now = datetime.now(timezone.utc)
    try:
        contract, contract_sha = load_contract(args.contract)
        proposal = read_json(args.proposal_board, {"cards": []})
        owner = read_json(args.owner_state, {"receipts": {}, "positions": {}})
        authority = read_json(args.authority, {"rows": []})
        atomic = read_json(args.atomic, {"events": []})
        state_path = args.output_dir / "state.json"
        if args.initialize:
            if state_path.exists():
                raise ValueError("refusing to overwrite edge receipt state")
            state = initialize_state(contract_sha, proposal, reference=now)
        else:
            state = read_json(state_path)
            if not isinstance(state, Mapping):
                raise ValueError("edge receipt state missing; initialize first")
        # Upgrading an existing runtime starts at EOF. Historical bundles stay
        # diagnostics and are never silently relabelled as forward evidence.
        if "operational_high_results_offset" not in state:
            state = seal({**_unsigned(validate_state(state, contract_sha)),
                          "operational_high_results_offset": (
                              args.operational_high_results.stat().st_size
                              if args.operational_high_results.exists() else 0),
                          "operational_high_activation_boundary_utc": now.isoformat()})
        if "hko_snapshot_offsets" not in state:
            existing_hko = {path.name: path.stat().st_size for path in args.hko_snapshot_dir.glob("snapshots_*.jsonl")}
            state = seal({**_unsigned(validate_state(state, contract_sha)),
                          "hko_snapshot_offsets": existing_hko,
                          "hko_decimal_phase_activation_boundary_utc": now.isoformat()})
        state, events = process_cycle(proposal, owner, authority, state, contract, contract_sha,
                                      reference=now, atomic=atomic)
        operational_rows, operational_offset = read_jsonl_tail(
            args.operational_high_results, int(state.get("operational_high_results_offset") or 0))
        state, operational_events = process_operational_high_results(
            operational_rows, state, contract, contract_sha, reference=now)
        state = seal({**_unsigned(state), "operational_high_results_offset": operational_offset})
        events.extend(operational_events)
        hko_rows: list[dict[str, Any]] = []; hko_offsets = dict(state.get("hko_snapshot_offsets") or {})
        for path in sorted(args.hko_snapshot_dir.glob("snapshots_*.jsonl")):
            new_rows, new_offset = read_jsonl_tail(path, int(hko_offsets.get(path.name) or 0))
            hko_rows.extend(new_rows); hko_offsets[path.name] = new_offset
        state, hko_events = process_hko_decimal_snapshots(
            hko_rows, state, contract, contract_sha, reference=now, atomic=atomic)
        state = seal({**_unsigned(state), "hko_snapshot_offsets": hko_offsets})
        events.extend(hko_events)
        latest = report(state, reference=now)
        append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
        atomic_json(state_path, state); atomic_json(args.output_dir / "latest.json", latest)
        (args.output_dir / "latest.md").write_text(markdown(latest), encoding="utf-8")
        atomic_json(args.output_dir / "health.json", latest["health"])
        print(canonical({"events": len(events), **latest["summary"], **SAFETY}))
        return 0
    except Exception as error:
        record_global_error(args.output_dir, error, reference=now)
        print(canonical({"status": "RECEIPT_ERROR", "paper_entry_blocked": False, "reason": str(error), **SAFETY}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
