"""Forward-only FAST vs strict CONTROL paper-shadow experiment.

The experiment freezes one Transition V2 model/card identity and changes only
the weather-confirmation/book clock.  It owns no main paper owner, cannot write
main PnL and never sends an order.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Mapping

from core.degree_transition_shadow_contract import taker_fee
from core.paper_entry_normalization_v1 import size_paper_entry_from_ask_levels
from core.transition_natural_paper_bridge_v1 import card_candidate
from core.transition_natural_paper_lifecycle_v1 import evaluate_book


CONTRACT_SCHEMA = "operational_edge_shadow_contract_v1"
STATE_SCHEMA = "operational_edge_shadow_state_v1"
PAIR_SCHEMA = "operational_edge_shadow_pair_v1"
REPORT_SCHEMA = "operational_edge_shadow_report_v1"
CARD_SCHEMA = "transition_v2_canary1_card_v2"
SOURCE_LEAD_CARD_SCHEMA = "source_lead_causal_model_card_v1"
DIVERGENCE_EVENT_SCHEMA = "source_divergence_shadow_event_v1"


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _state_digest(state: Mapping[str, Any]) -> str:
    return _digest({key: value for key, value in state.items() if key != "integrity_sha256"})


def validate_contract(contract: Mapping[str, Any]) -> tuple[datetime, float]:
    safety = _mapping(contract.get("safety"))
    boundary = _time(contract.get("activated_at_utc"))
    fee_rate = _number(contract.get("fee_rate"))
    delivery_grace = _number(contract.get("model_card_delivery_grace_seconds"))
    if not (
        contract.get("schema_version") == CONTRACT_SCHEMA
        and contract.get("status") == "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
        and contract.get("mode") == "FORWARD_ONLY_FAST_VS_STRICT_CONTROL"
        and contract.get("independent_sample_policy")
        == "FIRST_VALID_PAIR_PER_STATION_DAY"
        and contract.get("model_policy")
        == "FREEZE_FAST_CARD_MODEL_FOR_BOTH_BRANCHES"
        and contract.get("control_book_policy")
        == "FETCH_NEW_EXACT_TOKEN_BOOK_AT_STRICT_CONFIRMATION_NO_FALLBACK"
        and contract.get("fast_input_policy")
        == "PROOF_ELIGIBLE_SOURCE_DIVERGENCE_FAST_OPEN_EXACT_BOOK"
        and contract.get("paper_only") is True
        and boundary is not None
        and fee_rate is not None
        and 0 <= fee_rate <= 1
        and delivery_grace is not None
        and 0 <= delivery_grace <= 900
        and safety.get("main_owner_mutations") is False
        and safety.get("main_position_mutations") is False
        and safety.get("main_pnl_influence") is False
        and safety.get("owner_blocked_shadow_influence") is False
        and safety.get("live_trading_enabled") is False
        and safety.get("real_orders_enabled") is False
        and safety.get("production_risk_enabled") is False
        and safety.get("telegram_sent") is False
    ):
        raise ValueError("OPERATIONAL_EDGE_SHADOW_CONTRACT_INVALID")
    return boundary, fee_rate


def new_state(contract: Mapping[str, Any]) -> dict[str, Any]:
    boundary, _fee = validate_contract(contract)
    state = {
        "schema_version": STATE_SCHEMA,
        "contract_id": contract.get("contract_id"),
        "activated_at_utc": boundary.isoformat(),
        "processed_card_ids": [],
        "processed_divergence_event_ids": [],
        "pairs": {},
        "receipts": [],
    }
    state["integrity_sha256"] = _state_digest(state)
    return state


def validate_state(state: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    validate_contract(contract)
    if (
        state.get("schema_version") != STATE_SCHEMA
        or state.get("contract_id") != contract.get("contract_id")
        or state.get("integrity_sha256") != _state_digest(state)
    ):
        raise ValueError("OPERATIONAL_EDGE_SHADOW_STATE_INVALID")


def seal_state(state: Mapping[str, Any]) -> dict[str, Any]:
    updated = deepcopy(dict(state))
    updated["integrity_sha256"] = _state_digest(updated)
    return updated


def _bundle_role(bundle: Mapping[str, Any]) -> Mapping[str, Any]:
    passport = _mapping(bundle.get("atomic_probability_passport"))
    events = passport.get("events") if isinstance(passport.get("events"), list) else []
    event = _mapping(events[0]) if len(events) == 1 else {}
    return _mapping(_mapping(event.get("ladder_roles")).get("higher_step_1_yes"))


def _full_observation(card: Mapping[str, Any]) -> Mapping[str, Any]:
    if card.get("schema_version") == SOURCE_LEAD_CARD_SCHEMA:
        rows = [
            row for row in card.get("probability_outputs") or []
            if isinstance(row, Mapping) and row.get("model_role") == "FULL_CONTROL"
        ]
        return _mapping(rows[0]) if len(rows) == 1 else {}
    value = _mapping(_mapping(_mapping(card.get("stages")).get("value")).get("evidence"))
    rows = [
        row for row in value.get("observations") or []
        if isinstance(row, Mapping) and row.get("model_role") == "FULL_CONTROL"
    ]
    return _mapping(rows[0]) if len(rows) == 1 else {}


def _book_snapshot(role: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "token_id": role.get("token_id"),
        "market": role.get("market"),
        "captured_at_utc": role.get("captured_at_utc"),
        "request_started_at_utc": role.get("request_started_at_utc"),
        "request_duration_ms": role.get("request_duration_ms"),
        "exchange_timestamp": role.get("exchange_timestamp"),
        "book_hash": role.get("book_hash"),
        "best_bid": role.get("best_bid"),
        "best_ask": role.get("best_ask"),
        "bids": deepcopy(role.get("bids_top") or role.get("bids") or []),
        "asks": deepcopy(role.get("asks_top") or role.get("asks") or []),
        "min_order_size": role.get("order_min_size") or role.get("min_order_size"),
        "tick_size": role.get("tick_size"),
    }


def _branch_no_entry(reason: str, *, book: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "status": "NO_ENTRY",
        "reason_code": reason,
        "entry": None,
        "entry_book": deepcopy(dict(book or {})) if book else None,
        "realized_tp_usd": None,
        "open_mark_usd": None,
        "official_settlement": None,
        "lifecycle_event_ids": [],
    }


def _divergence_fast_book(event: Mapping[str, Any], target: float) -> Mapping[str, Any]:
    snapshots = event.get("snapshots") if isinstance(event.get("snapshots"), list) else []
    opened = _mapping(snapshots[0]) if snapshots else {}
    if opened.get("checkpoint") != "FAST_OPEN":
        return {}
    rows = [
        row for row in opened.get("books") or []
        if isinstance(row, Mapping) and _number(row.get("bucket")) == target
    ]
    return _mapping(rows[0]) if len(rows) == 1 else {}


def create_fast_pair_from_divergence(
    event: Mapping[str, Any], card: Mapping[str, Any] | None,
    state: Mapping[str, Any], contract: Mapping[str, Any], *, recorded_at_utc: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create FAST only from a proof divergence and a model frozen by FAST_OPEN.

    The divergence event owns the causal book.  The Canary card contributes only
    the already-computed FULL probability and must itself have existed no later
    than FAST_OPEN.  A later card can therefore never repair the entry hindsight.
    """
    boundary, fee_rate = validate_contract(contract)
    validate_state(state, contract)
    updated = deepcopy(dict(state))
    event_id = str(event.get("event_id") or "")
    receipt = {
        "schema_version": "operational_edge_shadow_receipt_v1",
        "source_divergence_event_id": event_id,
        "card_id": str(_mapping(card).get("canary_card_id") or "") or None,
        "status": "REJECTED",
        "reason_code": "DIVERGENCE_FAST_IDENTITY_INVALID",
        "pair_id": None,
        "main_owner_mutations": 0,
        "main_position_mutations": 0,
        "main_pnl_mutations": 0,
        "live_order_mutations": 0,
    }
    processed = set(updated.get("processed_divergence_event_ids") or [])
    if event_id in processed:
        receipt.update(status="OBSERVATION_ONLY", reason_code="IDEMPOTENT_DIVERGENCE_EVENT")
        return updated, receipt

    station = str(event.get("station") or "").upper()
    local_date = str(event.get("local_date") or "")
    reached = _number(event.get("fast_value"))
    target = reached + 1.0 if reached is not None else None
    opened_at = _time(event.get("opened_at_utc"))
    first_seen = _time(event.get("fast_first_seen_at_utc"))
    semantics = _mapping(event.get("comparison_semantics"))
    source_fast = _mapping(_mapping(event.get("source_identity")).get("fast"))
    fast_book = _divergence_fast_book(event, target) if target is not None else {}
    token = str(fast_book.get("token_id") or "")
    book_time = _time(fast_book.get("captured_at_utc"))

    event_valid = (
        event.get("schema_version") == DIVERGENCE_EVENT_SCHEMA
        and event.get("proof_eligible") is True
        and event.get("evidence_scope") == "POST_BOUNDARY_FULL_IDENTITY"
        and event.get("status") in {
            "SOURCE_DIVERGENCE_OPEN", "SOURCE_DIVERGENCE_PENDING",
            "SOURCE_DIVERGENCE_CONFIRMED",
        }
        and event_id and station and local_date
        and reached is not None and target is not None
        and str(source_fast.get("provider") or "") == "WU"
        and str(source_fast.get("station") or "").upper() == station
        and str(source_fast.get("local_date") or "") == local_date
        and str(source_fast.get("variable") or "") == "daily_max_temperature"
        and str(source_fast.get("unit") or "") == str(event.get("unit") or "")
        and str(semantics.get("station") or "").upper() == station
        and str(semantics.get("local_date") or "") == local_date
        and _number(semantics.get("fast_native_value")) == reached
        and opened_at is not None and opened_at > boundary
        and first_seen is not None and first_seen <= opened_at
        and token and str(fast_book.get("book_hash") or "")
        and book_time is not None and book_time == opened_at
        and str(fast_book.get("asset_id") or "") == token
    )
    if not event_valid:
        updated.setdefault("processed_divergence_event_ids", []).append(event_id)
        updated["processed_divergence_event_ids"] = sorted(set(
            updated["processed_divergence_event_ids"]
        ))
        receipt["receipt_id"] = _digest({"event_id": event_id, "reason": receipt["reason_code"]})
        updated["receipts"].append(receipt)
        updated["integrity_sha256"] = _state_digest(updated)
        return updated, receipt

    if not card:
        receipt.update(
            status="OBSERVATION_ONLY",
            reason_code="FAST_CAUSAL_MODEL_CARD_MISSING_AT_OPEN",
        )
    else:
        full = _full_observation(card)
        probability = _number(full.get("calibrated_p_next"))
        if card.get("schema_version") == SOURCE_LEAD_CARD_SCHEMA:
            card_id = str(card.get("card_id") or "")
            generation = str(card.get("capture_generation_id") or "")
            card_clock = _time(card.get("model_recorded_at_utc"))
            decision_clock = _time(card.get("model_decision_at_utc"))
            atomic_clock = _time(card.get("atomic_snapshot_at_utc"))
            model_valid = (
                bool(card_id)
                and str(card.get("station") or "").upper() == station
                and str(card.get("local_date") or "") == local_date
                and _number(card.get("official_reached")) == reached
                and _number(card.get("target")) == target
                and str(card.get("exact_token_id") or "") == token
                and probability is not None and generation
                and card_clock is not None and card_clock <= opened_at
                and decision_clock is not None and decision_clock <= opened_at
                and atomic_clock is not None and atomic_clock <= opened_at
            )
        else:
            stages = _mapping(card.get("stages"))
            reached_stage = _mapping(_mapping(stages.get("reached")).get("evidence"))
            exact = _mapping(_mapping(stages.get("exact_next")).get("evidence"))
            value = _mapping(_mapping(stages.get("value")).get("evidence"))
            card_id = str(card.get("canary_card_id") or "")
            generation = str(exact.get("capture_generation_id") or "")
            card_clock = _time(card.get("observer_recorded_at_utc"))
            value_clock = _time(value.get("captured_at_utc"))
            model_valid = (
                card.get("schema_version") == CARD_SCHEMA
                and bool(card_id)
                and str(card.get("station") or "").upper() == station
                and str(card.get("market_date") or "") == local_date
                and _number(reached_stage.get("reached_value")) == reached
                and _mapping(stages.get("exact_next")).get("status") == "PROVEN"
                and _number(exact.get("expected_next_value")) == target
                and str(exact.get("token_id") or "") == token
                and probability is not None and generation
                and card_clock is not None and card_clock <= opened_at
                and value_clock is not None and value_clock <= opened_at
            )
        if not model_valid:
            receipt["reason_code"] = "FAST_CAUSAL_MODEL_CARD_IDENTITY_INVALID"
        else:
            evidence, reason = evaluate_control_entry(
                fast_book, token_id=token,
                calibrated_p_next=float(probability), fee_rate=fee_rate,
            )
            candidate = None
            if evidence is not None:
                candidate = {
                    "card_id": card_id,
                    "token_id": token,
                    "shares": evidence["shares"],
                    "average_ask": evidence["average_ask"],
                    "gross_book_cost_usd": evidence["gross_book_cost_usd"],
                    "entry_fee_usd": evidence["fee_usd"],
                    "entry_total_cost_usd": evidence["total_cost_usd"],
                }
            fast = (
                _branch_entry(candidate, branch="FAST", book=fast_book)
                if candidate is not None and reason == "CONTROL_VALUE_PASS"
                else _branch_no_entry(
                    reason.replace("CONTROL_", "FAST_"), book=fast_book,
                )
            )
            pair_id = _digest({
                "contract_id": contract.get("contract_id"),
                "source_divergence_event_id": event_id,
                "station": station, "local_date": local_date,
                "reached_x": reached, "token_id": token,
            })
            station_day_id = f"{station}|{local_date}"
            existing = [
                row for row in _mapping(updated.get("pairs")).values()
                if row.get("station_day_id") == station_day_id
            ]
            updated["pairs"][pair_id] = {
                "schema_version": PAIR_SCHEMA,
                "pair_id": pair_id,
                "station_day_id": station_day_id,
                "independent_sample": not existing,
                "station": station, "local_date": local_date,
                "native_unit": event.get("unit"),
                "reached_x": reached, "target_x_plus_1": target,
                "target_bucket_label": str(int(target)) if target.is_integer() else str(target),
                "exact_token_id": token,
                "generation_id": generation,
                "reached_event_id": event_id,
                "source_divergence_event_id": event_id,
                "card_id": card_id,
                "model": {
                    "model_role": "FULL_CONTROL",
                    "calibrated_p_next": probability,
                    "probability_output_id": full.get("probability_output_id"),
                    "frozen_for_both_branches": True,
                    "causal_at_fast_open": True,
                },
                "fast_observed_at_utc": event.get("fast_first_seen_at_utc"),
                "fast_received_at_utc": event.get("opened_at_utc"),
                "fast": fast,
                "control": {
                    "status": "WAITING_CONTROL",
                    "reason_code": "STRICT_CONFIRMATION_PENDING",
                    "entry": None, "entry_book": None,
                    "strict_confirmation": None,
                    "realized_tp_usd": None, "open_mark_usd": None,
                    "official_settlement": None, "lifecycle_event_ids": [],
                },
                "lead_time_seconds": None,
                "entry_price_advantage": None,
                "pnl_advantage": None,
                "created_at_utc": recorded_at_utc,
                "eligible_for_main_pnl": False,
                "owner_blocked_shadow_overlap": False,
            }
            receipt.update(
                status="PAIR_CREATED",
                reason_code="DIVERGENCE_FAST_CAUSAL_PAIR_CREATED",
                pair_id=pair_id,
            )

    updated.setdefault("processed_divergence_event_ids", []).append(event_id)
    updated["processed_divergence_event_ids"] = sorted(set(
        updated["processed_divergence_event_ids"]
    ))
    receipt["receipt_id"] = _digest({"event_id": event_id, "reason": receipt["reason_code"]})
    updated["receipts"].append(receipt)
    updated["integrity_sha256"] = _state_digest(updated)
    return updated, receipt


def _branch_entry(candidate: Mapping[str, Any], *, branch: str,
                  book: Mapping[str, Any]) -> dict[str, Any]:
    position_id = _digest({
        "pair_branch": branch,
        "card_id": candidate.get("card_id"),
        "book_hash": book.get("book_hash"),
    })
    return {
        "status": "PAPER_FILLED",
        "reason_code": f"{branch}_SHADOW_ENTRY_PROVEN",
        "entry": {
            "position_id": position_id,
            "token_id": candidate.get("token_id"),
            "shares": candidate.get("shares"),
            "average_ask": candidate.get("average_ask"),
            "gross_book_cost_usd": candidate.get("gross_book_cost_usd"),
            "fee_usd": candidate.get("entry_fee_usd"),
            "total_cost_usd": candidate.get("entry_total_cost_usd"),
        },
        "entry_book": deepcopy(dict(book)),
        "realized_tp_usd": None,
        "open_mark_usd": None,
        "official_settlement": None,
        "lifecycle_event_ids": [],
    }


def create_fast_pair(card: Mapping[str, Any], bundle: Mapping[str, Any],
                     state: Mapping[str, Any], contract: Mapping[str, Any],
                     *, recorded_at_utc: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create one immutable FAST pair shell from a post-boundary causal card."""
    boundary, _fee = validate_contract(contract)
    validate_state(state, contract)
    updated = deepcopy(dict(state))
    card_id = str(card.get("canary_card_id") or "")
    receipt = {
        "schema_version": "operational_edge_shadow_receipt_v1",
        "card_id": card_id,
        "status": "REJECTED",
        "reason_code": "FAST_PAIR_IDENTITY_INVALID",
        "pair_id": None,
        "main_owner_mutations": 0,
        "main_position_mutations": 0,
        "main_pnl_mutations": 0,
        "live_order_mutations": 0,
    }
    if card_id in set(updated.get("processed_card_ids") or []):
        receipt.update(status="OBSERVATION_ONLY", reason_code="IDEMPOTENT_CARD")
        return updated, receipt
    request = _mapping(bundle.get("request"))
    stages = _mapping(card.get("stages"))
    reached = _mapping(_mapping(stages.get("reached")).get("evidence"))
    exact = _mapping(_mapping(stages.get("exact_next")).get("evidence"))
    book_stage = _mapping(_mapping(stages.get("book")).get("evidence"))
    role = _bundle_role(bundle)
    fast_book = _book_snapshot(role)
    fast_book_time = _time(fast_book.get("captured_at_utc"))
    fast_received = _time(request.get("source_first_seen_at_utc"))
    observed = _time(request.get("observed_at_utc"))
    station = str(card.get("station") or "").upper()
    local_date = str(card.get("market_date") or "")
    token = str(exact.get("token_id") or "")
    generation = str(exact.get("capture_generation_id") or "")
    valid = (
        card.get("schema_version") == CARD_SCHEMA
        and card_id
        and request.get("schema_version") == "station_max_jump_atomic_request_v1"
        and str(request.get("request_id") or "") == str(card.get("source_request_id") or "")
        and request.get("source_first_seen_status") == "PROVEN"
        and str(request.get("station") or "").upper() == station
        and str(request.get("local_date") or "") == local_date
        and request.get("new_max_native") == reached.get("reached_value")
        and str(reached.get("reached_event_id") or "") == str(request.get("request_id") or "")
        and _mapping(stages.get("exact_next")).get("status") == "PROVEN"
        and token
        and generation
        and str(role.get("token_id") or "") == token
        and str(role.get("capture_generation_id") or "") == generation
        and str(role.get("book_hash") or "") == str(exact.get("book_hash") or "")
        and str(book_stage.get("book_hash") or "") == str(role.get("book_hash") or "")
        and fast_book_time is not None
        and fast_book_time > boundary
        and observed is not None
        and fast_received is not None
        and observed <= fast_received <= fast_book_time
    )
    if valid:
        pair_id = _digest({
            "contract_id": contract.get("contract_id"),
            "station": station,
            "local_date": local_date,
            "reached_event_id": request.get("request_id"),
            "token_id": token,
        })
        station_day_id = f"{station}|{local_date}"
        existing = [
            row for row in _mapping(updated.get("pairs")).values()
            if row.get("station_day_id") == station_day_id
        ]
        candidate, candidate_reason = card_candidate(card, boundary)
        fast = (
            _branch_entry(candidate, branch="FAST", book=fast_book)
            if candidate is not None
            else _branch_no_entry(candidate_reason, book=fast_book)
        )
        full = _full_observation(card)
        pair = {
            "schema_version": PAIR_SCHEMA,
            "pair_id": pair_id,
            "station_day_id": station_day_id,
            "independent_sample": not existing,
            "station": station,
            "local_date": local_date,
            "native_unit": request.get("native_unit"),
            "reached_x": reached.get("reached_value"),
            "target_x_plus_1": exact.get("bucket_native_value")
            if exact.get("bucket_native_value") is not None
            else exact.get("expected_next_value"),
            "target_bucket_label": exact.get("bucket_label"),
            "exact_token_id": token,
            "generation_id": generation,
            "reached_event_id": request.get("request_id"),
            "card_id": card_id,
            "model": {
                "model_role": "FULL_CONTROL",
                "calibrated_p_next": full.get("calibrated_p_next"),
                "probability_output_id": full.get("probability_output_id"),
                "frozen_for_both_branches": True,
            },
            "fast_observed_at_utc": observed.isoformat(),
            "fast_received_at_utc": fast_received.isoformat(),
            "fast": fast,
            "control": {
                "status": "WAITING_CONTROL",
                "reason_code": "STRICT_CONFIRMATION_PENDING",
                "entry": None,
                "entry_book": None,
                "strict_confirmation": None,
                "realized_tp_usd": None,
                "open_mark_usd": None,
                "official_settlement": None,
                "lifecycle_event_ids": [],
            },
            "lead_time_seconds": None,
            "entry_price_advantage": None,
            "pnl_advantage": None,
            "created_at_utc": recorded_at_utc,
            "eligible_for_main_pnl": False,
            "owner_blocked_shadow_overlap": False,
        }
        updated["pairs"][pair_id] = pair
        receipt.update(
            status="PAIR_CREATED", reason_code="FAST_CAUSAL_PAIR_CREATED",
            pair_id=pair_id,
        )
    updated["processed_card_ids"].append(card_id)
    updated["processed_card_ids"] = sorted(set(updated["processed_card_ids"]))
    receipt["receipt_id"] = _digest({"card_id": card_id, "reason": receipt["reason_code"]})
    updated["receipts"].append(receipt)
    updated["integrity_sha256"] = _state_digest(updated)
    return updated, receipt


def _levels(raw: Any, *, reverse: bool = False) -> list[tuple[float, float]]:
    levels: list[tuple[float, float]] = []
    for item in raw if isinstance(raw, list) else []:
        row = _mapping(item)
        price, size = _number(row.get("price")), _number(row.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            levels.append((price, size))
    return sorted(levels, key=lambda value: value[0], reverse=reverse)


def _fill_shares(levels: list[tuple[float, float]], shares: float) -> dict[str, Any] | None:
    remaining, cost, used = shares, 0.0, []
    for price, available in levels:
        take = min(remaining, available)
        remaining -= take
        cost += take * price
        used.append({"price": price, "shares": take})
        if remaining <= 1e-9:
            break
    if shares <= 0 or remaining > 1e-9:
        return None
    return {"shares": shares, "gross_book_cost_usd": cost,
            "average_ask": cost / shares, "levels_used": used}


def _fill_budget(levels: list[tuple[float, float]], budget: float) -> dict[str, Any] | None:
    remaining, shares, cost, used = budget, 0.0, 0.0, []
    for price, available in levels:
        affordable = remaining / price
        take = min(available, affordable)
        if take <= 0:
            continue
        spend = take * price
        shares += take
        cost += spend
        remaining -= spend
        used.append({"price": price, "shares": take})
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or shares <= 0:
        return None
    return {"shares": shares, "gross_book_cost_usd": cost,
            "average_ask": cost / shares, "levels_used": used}


def evaluate_control_entry(book: Mapping[str, Any], *, token_id: str,
                           calibrated_p_next: float, fee_rate: float) -> tuple[dict[str, Any] | None, str]:
    """Apply the same strict $1 + venue-minimum policy to one causal book."""
    if (
        str(book.get("token_id") or "") != token_id
        or str(book.get("asset_id") or "") != token_id
        or not str(book.get("book_hash") or "")
        or _time(book.get("captured_at_utc")) is None
    ):
        return None, "CONTROL_EXACT_BOOK_IDENTITY_INVALID"
    minimum = _number(book.get("min_order_size"))
    tick = _number(book.get("tick_size"))
    asks = _levels(book.get("asks"), reverse=False)
    if minimum is None or minimum <= 0 or tick is None or tick <= 0 or not asks:
        return None, "CONTROL_BOOK_EXECUTION_FIELDS_MISSING"
    sized = size_paper_entry_from_ask_levels(
        ask_levels=[{"price": price, "size": size} for price, size in asks],
        venue_min_shares=minimum,
        fee_rate=fee_rate,
        maximum_total_cost_usd=None,
    )
    if sized.get("status") != "FILLED":
        return None, f"CONTROL_{sized.get('reason') or 'ENTRY_SIZING_FAILED'}"
    shares = float(sized["shares"])
    gross = float(sized["gross_book_cost_usd"])
    average = float(sized["average_ask"])
    fee = float(sized["entry_fee_usd"])
    net_value = calibrated_p_next - average - fee / shares
    evidence = {
        "shares": shares,
        "gross_book_cost_usd": gross,
        "average_ask": average,
        "levels_used": sized["levels_used"],
        "fee_usd": fee,
        "total_cost_usd": float(sized["entry_total_cost_usd"]),
        "calibrated_p_next": calibrated_p_next,
        "net_value_per_share": net_value,
        "min_order_size": minimum,
        "tick_size": tick,
        "minimum_contract": sized["minimum_contract"],
    }
    if net_value <= 0:
        return evidence, "CONTROL_REJECTED_PRICE_NO_EDGE"
    return evidence, "CONTROL_VALUE_PASS"


def apply_control_confirmation(pair: Mapping[str, Any], strict_row: Mapping[str, Any],
                               book: Mapping[str, Any] | None,
                               contract: Mapping[str, Any], *, recorded_at_utc: str) -> dict[str, Any]:
    """Confirm X from strict history and evaluate a newly fetched exact book."""
    _boundary, fee_rate = validate_contract(contract)
    updated = deepcopy(dict(pair))
    if _mapping(updated.get("control")).get("status") not in {
        "WAITING_CONTROL", "WAITING_CONTROL_BOOK",
    }:
        return updated
    station = str(updated.get("station") or "")
    local_date = str(updated.get("local_date") or "")
    reached = _number(updated.get("reached_x"))
    strict_max = _number(strict_row.get("source_summary_max_native"))
    exact_identity = (
        str(strict_row.get("icao") or "").upper() == station
        and str(strict_row.get("target_local_date") or "") == local_date
        and strict_row.get("native_market_unit_preserved") is True
        and str(strict_row.get("source_summary_unit") or "")
        == str(updated.get("native_unit") or "")
    )
    if not exact_identity or reached is None:
        return updated
    finalized = strict_row.get("finalized") is True
    confirmed = strict_row.get("source_confirmed_intraday") is True
    if strict_max is None or strict_max + 1e-9 < reached:
        if finalized:
            updated["control"].update(
                status="FAST_UNCONFIRMED",
                reason_code="STRICT_FINAL_MAX_BELOW_FAST_REACHED",
                strict_confirmation={
                    "source_summary_max_native": strict_max,
                    "fetched_at_utc": strict_row.get("fetched_at_utc"),
                    "confirm_status": strict_row.get("confirm_status"),
                    "finalized": True,
                    "recorded_at_utc": recorded_at_utc,
                },
            )
        return updated
    if not confirmed:
        return updated
    confirmation = {
        "source_summary_max_native": strict_max,
        "source_row_valid_utc": strict_row.get("source_row_valid_utc"),
        "source_row_valid_local": strict_row.get("source_row_valid_local"),
        "fetched_at_utc": strict_row.get("fetched_at_utc"),
        "confirm_status": strict_row.get("confirm_status"),
        "finalized": finalized,
        "recorded_at_utc": recorded_at_utc,
    }
    fast_received = _time(updated.get("fast_received_at_utc"))
    control_time = _time(strict_row.get("fetched_at_utc")) or _time(recorded_at_utc)
    if fast_received is not None and control_time is not None:
        updated["lead_time_seconds"] = (control_time - fast_received).total_seconds()
    if book is None:
        updated["control"].update(
            status="WAITING_CONTROL_BOOK", reason_code="CONTROL_EXACT_BOOK_FETCH_RETRY",
            strict_confirmation=confirmation,
        )
        return updated
    snapshot = deepcopy(dict(book))
    probability = _number(_mapping(updated.get("model")).get("calibrated_p_next"))
    if probability is None:
        updated["control"].update(
            status="NO_ENTRY", reason_code="FROZEN_FULL_MODEL_PROBABILITY_MISSING",
            strict_confirmation=confirmation, entry_book=snapshot,
        )
        return updated
    evidence, reason = evaluate_control_entry(
        snapshot, token_id=str(updated.get("exact_token_id") or ""),
        calibrated_p_next=probability, fee_rate=fee_rate,
    )
    if evidence is None or reason != "CONTROL_VALUE_PASS":
        updated["control"].update(
            status="NO_ENTRY", reason_code=reason,
            strict_confirmation=confirmation, entry_book=snapshot,
        )
        if evidence is not None:
            updated["control"]["entry_evaluation"] = evidence
    else:
        candidate = {
            "card_id": updated.get("card_id"),
            "token_id": updated.get("exact_token_id"),
            "shares": evidence["shares"],
            "average_ask": evidence["average_ask"],
            "gross_book_cost_usd": evidence["gross_book_cost_usd"],
            "entry_fee_usd": evidence["fee_usd"],
            "entry_total_cost_usd": evidence["total_cost_usd"],
        }
        updated["control"] = {
            **_branch_entry(candidate, branch="CONTROL", book=snapshot),
            "strict_confirmation": confirmation,
        }
    fast_entry = _mapping(_mapping(updated.get("fast")).get("entry"))
    control_entry = _mapping(_mapping(updated.get("control")).get("entry"))
    fast_price = _number(fast_entry.get("average_ask"))
    control_price = _number(control_entry.get("average_ask"))
    if fast_price is not None and control_price is not None:
        updated["entry_price_advantage"] = control_price - fast_price
    return updated


def evaluate_branch_book(pair: Mapping[str, Any], branch_name: str,
                         book: Mapping[str, Any], lifecycle_contract: Mapping[str, Any],
                         *, observed_at_utc: str) -> dict[str, Any]:
    branch = _mapping(pair.get(branch_name.lower()))
    entry = _mapping(branch.get("entry"))
    position = {
        "position_id": entry.get("position_id"),
        "owner_id": f"OPERATIONAL_EDGE_SHADOW_{branch_name}",
        "status": branch.get("status"),
        "station": pair.get("station"),
        "local_date": pair.get("local_date"),
        "generation_id": pair.get("generation_id"),
        "token_id": pair.get("exact_token_id"),
        "shares": entry.get("shares"),
        "entry_total_cost_usd": entry.get("total_cost_usd"),
    }
    result = evaluate_book(position, book, lifecycle_contract, observed_at_utc=observed_at_utc)
    result.update({
        "schema_version": "operational_edge_shadow_lifecycle_evaluation_v1",
        "pair_id": pair.get("pair_id"),
        "branch": branch_name,
        "shadow_only": True,
        "main_pnl_influence": False,
        "economic_action": "NONE",
    })
    event = result.get("lifecycle_event")
    if isinstance(event, dict):
        event["proof_status"] = "PROVEN_OPERATIONAL_EDGE_SHADOW_LIFECYCLE"
    return result


def apply_lifecycle_evaluation(pair: Mapping[str, Any], evaluation: Mapping[str, Any]) -> dict[str, Any]:
    updated = deepcopy(dict(pair))
    branch_name = str(evaluation.get("branch") or "").lower()
    if branch_name not in {"fast", "control"}:
        return updated
    branch = updated[branch_name]
    event = _mapping(evaluation.get("lifecycle_event"))
    event_id = str(event.get("event_id") or "")
    if (
        evaluation.get("status") != "PROVEN"
        or event.get("proof_status") != "PROVEN_OPERATIONAL_EDGE_SHADOW_LIFECYCLE"
        or not event_id
        or event_id in set(branch.get("lifecycle_event_ids") or [])
        or str(event.get("token_id") or "") != str(updated.get("exact_token_id") or "")
    ):
        return updated
    proceeds = _number(event.get("net_executable_proceeds_usd"))
    cost = _number(_mapping(branch.get("entry")).get("total_cost_usd"))
    if proceeds is None or cost is None:
        return updated
    branch.setdefault("lifecycle_event_ids", []).append(event_id)
    pnl = proceeds - cost
    if event.get("event_type") == "TP_EXIT":
        branch["status"] = "CLOSED_TP"
        branch["realized_tp_usd"] = pnl
        branch["open_mark_usd"] = None
    elif event.get("event_type") == "MARK":
        branch["status"] = "OPEN"
        branch["open_mark_usd"] = pnl
    return _update_pnl_advantage(updated)


def apply_official_closeout(pair: Mapping[str, Any], passport: Mapping[str, Any]) -> dict[str, Any]:
    updated = deepcopy(dict(pair))
    if not (
        passport.get("status") == "PROVEN"
        and passport.get("source_finalized") is True
        and passport.get("settlement_source_identity_status") == "PROVEN"
        and passport.get("station_aligned") is True
        and passport.get("date_aligned") is True
        and str(passport.get("station") or "").upper() == str(updated.get("station") or "")
        and str(passport.get("market_date") or "") == str(updated.get("local_date") or "")
    ):
        return updated
    official_max = _number(passport.get("official_daily_max_native"))
    target = _number(updated.get("target_x_plus_1"))
    if official_max is None or target is None:
        return updated
    target_hit = abs(official_max - target) <= 1e-9
    evidence = {
        "official_daily_max_native": official_max,
        "target_hit": target_hit,
        "source_finalized": True,
        "passport_sha256": passport.get("passport_sha256"),
        "collected_at_utc": passport.get("collected_at_utc"),
    }
    for branch_name in ("fast", "control"):
        branch = updated[branch_name]
        entry = _mapping(branch.get("entry"))
        shares = _number(entry.get("shares"))
        cost = _number(entry.get("total_cost_usd"))
        branch["official_settlement"] = {
            **evidence,
            "official_hold_result_usd": (
                (shares if target_hit else 0.0) - cost
                if shares is not None and cost is not None else 0.0
            ),
        }
        if branch.get("status") in {"PAPER_FILLED", "OPEN"}:
            branch["status"] = "CLOSED_OFFICIAL"
            branch["open_mark_usd"] = None
    if updated["control"].get("status") in {"WAITING_CONTROL", "WAITING_CONTROL_BOOK"} and official_max < float(updated["reached_x"]):
        updated["control"].update(
            status="FAST_UNCONFIRMED",
            reason_code="OFFICIAL_FINAL_MAX_BELOW_FAST_REACHED",
        )
    return _update_pnl_advantage(updated)


def _settled_pnl(branch: Mapping[str, Any]) -> float | None:
    realized = _number(branch.get("realized_tp_usd"))
    if realized is not None:
        return realized
    return _number(_mapping(branch.get("official_settlement")).get("official_hold_result_usd"))


def _update_pnl_advantage(pair: dict[str, Any]) -> dict[str, Any]:
    fast = _settled_pnl(_mapping(pair.get("fast")))
    control = _settled_pnl(_mapping(pair.get("control")))
    if fast is not None and control is not None:
        pair["pnl_advantage"] = fast - control
    return pair


def _sum(rows: list[Mapping[str, Any]], branch: str, field: str) -> tuple[int, float]:
    values = [
        value for row in rows
        if (value := _number(_mapping(row.get(branch)).get(field))) is not None
    ]
    return len(values), sum(values)


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], *, generated_at_utc: str) -> dict[str, Any]:
    validate_state(state, contract)
    pairs = list(_mapping(state.get("pairs")).values())
    sample = [row for row in pairs if row.get("independent_sample") is True]
    confirmed = [
        row for row in sample
        if _mapping(row.get("control")).get("status")
        not in {"WAITING_CONTROL", "WAITING_CONTROL_BOOK"}
    ]
    strict_paired = [row for row in sample if _mapping(row.get("control")).get("strict_confirmation")]
    unconfirmed = [row for row in sample if _mapping(row.get("control")).get("status") == "FAST_UNCONFIRMED"]
    lead_buckets = {"0_2m": 0, "2_5m": 0, "5_10m": 0, "10m_plus": 0, "control_not_later": 0}
    for row in strict_paired:
        lead = _number(row.get("lead_time_seconds"))
        if lead is None:
            continue
        if lead <= 0:
            lead_buckets["control_not_later"] += 1
        elif lead <= 120:
            lead_buckets["0_2m"] += 1
        elif lead <= 300:
            lead_buckets["2_5m"] += 1
        elif lead <= 600:
            lead_buckets["5_10m"] += 1
        else:
            lead_buckets["10m_plus"] += 1
    fast_tp_count, fast_tp = _sum(sample, "fast", "realized_tp_usd")
    control_tp_count, control_tp = _sum(sample, "control", "realized_tp_usd")
    fast_mark_count, fast_mark = _sum(sample, "fast", "open_mark_usd")
    control_mark_count, control_mark = _sum(sample, "control", "open_mark_usd")
    comparable = [row for row in sample if _number(row.get("pnl_advantage")) is not None]
    station_days = len({row.get("station_day_id") for row in sample})
    sample_status = (
        "FIRST_CONCLUSION_ALLOWED" if station_days >= 30
        else "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
    )
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": generated_at_utc,
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "display_status": "ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE",
        "sample_status": sample_status,
        "minimum_first_conclusion_station_days": 30,
        "normal_first_sample_station_days": "50-100",
        "station_days": station_days,
        "pair_count": len(pairs),
        "paired_cases": len(strict_paired),
        "control_resolved_cases": len(confirmed),
        "fast_earlier_than_control": sum((_number(row.get("lead_time_seconds")) or 0) > 0 for row in strict_paired),
        "fast_better_entry": sum((_number(row.get("entry_price_advantage")) or 0) > 0 for row in strict_paired),
        "fast_only_opportunities": sum(
            _mapping(row.get("fast")).get("entry") is not None
            and _mapping(row.get("control")).get("entry") is None for row in confirmed
        ),
        "control_only_opportunities": sum(
            _mapping(row.get("fast")).get("entry") is None
            and _mapping(row.get("control")).get("entry") is not None for row in confirmed
        ),
        "fast_unconfirmed": len(unconfirmed),
        "lead_time_buckets": lead_buckets,
        "fast_tp_count": fast_tp_count,
        "fast_realized_tp_usd": fast_tp,
        "control_tp_count": control_tp_count,
        "control_realized_tp_usd": control_tp,
        "realized_tp_advantage_usd": fast_tp - control_tp,
        "fast_open_mark_count": fast_mark_count,
        "fast_open_mark_usd": fast_mark,
        "control_open_mark_count": control_mark_count,
        "control_open_mark_usd": control_mark,
        "open_mark_advantage_usd": fast_mark - control_mark,
        "comparable_settled_pair_count": len(comparable),
        "settled_pnl_advantage_usd": sum(float(row["pnl_advantage"]) for row in comparable),
        "independent_sample_policy": "FIRST_VALID_PAIR_PER_STATION_DAY",
        "multiple_transitions_counted_as_independent_days": False,
        "latest_pairs": pairs[-30:],
        "health": {
            "state_integrity": "PROVEN",
            "contract_active": True,
            "forward_only": True,
            "main_owner_mutations": 0,
            "main_position_mutations": 0,
            "main_pnl_mutations": 0,
            "owner_blocked_shadow_mutations": 0,
            "live_order_mutations": 0,
            "telegram_mutations": 0,
        },
    }


def render_daily_report(report: Mapping[str, Any]) -> str:
    coverage = _mapping(report.get("input_coverage"))
    return "\n".join([
        "# OPERATIONAL_EDGE_SHADOW_V1 — ежедневный отчёт",
        "",
        f"Статус: **{report.get('display_status')}**",
        "",
        f"- Независимые station-day: **{report.get('station_days', 0)}**",
        f"- Сопоставленные FAST/CONTROL: **{report.get('paired_cases', 0)}**",
        f"- FAST realized TP: **${float(report.get('fast_realized_tp_usd') or 0):.6f}**",
        f"- CONTROL realized TP: **${float(report.get('control_realized_tp_usd') or 0):.6f}**",
        f"- Преимущество realized TP: **${float(report.get('realized_tp_advantage_usd') or 0):.6f}**",
        f"- FAST_UNCONFIRMED: **{report.get('fast_unconfirmed', 0)}**",
        f"- Proof divergence events: **{coverage.get('proof_divergence_events', 0)}**",
        f"- Causal model matches: **{coverage.get('causal_model_cards_matched', 0)}**",
        f"- Model delivery pending: **{coverage.get('pending_model_card_delivery', 0)}**",
        f"- Missing causal model at FAST_OPEN: **{coverage.get('expired_model_card_missing', 0)}**",
        f"- FAST open mark: **${float(report.get('fast_open_mark_usd') or 0):.6f}**",
        f"- CONTROL open mark: **${float(report.get('control_open_mark_usd') or 0):.6f}**",
        "",
        "Первые выводы запрещены до 30 независимых station-day; нормальная первая выборка — 50–100.",
        "Основной PnL, owners, OWNER_BLOCKED_SHADOW, live/orders/risk/Telegram не изменяются.",
        "",
    ])
