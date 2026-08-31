"""Prepared, fail-closed bridge from proven Transition V2 cards to paper state.

The repository contract is deliberately disabled.  An explicit, separately
versioned activation contract is required before this module may create one
natural paper owner.  It never fetches or substitutes a market book: the
entry is copied from the already proven causal card.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any, Iterable, Mapping

from core.transition_exact_next_semantics_v1 import (
    exact_next_is_adjacent,
    exact_next_matches_request,
)
from core.transition_market_interval_v1 import (
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
)


SCHEMA_VERSION = "transition_natural_paper_bridge_v1"
STATE_SCHEMA = "transition_natural_paper_bridge_state_v1"
RECEIPT_SCHEMA = "transition_natural_paper_bridge_receipt_v1"
CONTRACT_SCHEMA = "transition_natural_paper_bridge_contract_v1"
CARD_SCHEMA = "transition_v2_canary1_card_v2"
REQUIRED_STAGES = {
    "source", "heating", "reached", "p_next", "exact_next", "book",
    "execution", "fee", "value", "candidate_journal", "operator_card",
}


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


def new_state(*, baseline_card_ids: Iterable[str] = ()) -> dict[str, Any]:
    """Create empty state while freezing all already observed cards as baseline."""
    state = {
        "schema_version": STATE_SCHEMA,
        "baseline_card_ids": sorted({str(value) for value in baseline_card_ids if value}),
        "processed_card_ids": [],
        "owners": {},
        "positions": {},
        "receipts": [],
    }
    state["integrity_sha256"] = _digest({k: v for k, v in state.items() if k != "integrity_sha256"})
    return state


def _validate_state(state: Mapping[str, Any]) -> None:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("BRIDGE_STATE_SCHEMA_INVALID")
    expected = _digest({k: v for k, v in state.items() if k != "integrity_sha256"})
    if state.get("integrity_sha256") != expected:
        raise ValueError("BRIDGE_STATE_INTEGRITY_INVALID")


def validate_state(state: Mapping[str, Any]) -> None:
    """Public read-only validation hook for strictly separated observers."""
    _validate_state(state)


def _contract_mode(contract: Mapping[str, Any]) -> tuple[str, datetime | None]:
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("BRIDGE_CONTRACT_SCHEMA_INVALID")
    safety = _mapping(contract.get("safety"))
    common = (
        contract.get("paper_only") is True
        and contract.get("economic_model_role") == "FULL_CONTROL"
        and contract.get("comparison_model_role") == "SIMPLIFIED_SHADOW"
        and contract.get("models_summed") is False
        and safety.get("live_trading_enabled") is False
        and safety.get("real_orders_enabled") is False
        and safety.get("production_risk_enabled") is False
        and safety.get("telegram_decision_influence") is False
    )
    if not common:
        raise ValueError("BRIDGE_CONTRACT_SAFETY_INVALID")
    status = str(contract.get("status") or "")
    if status == "PREPARED_DISABLED":
        if any(safety.get(key) is not False for key in (
            "activation_allowed", "owner_creation_allowed", "paper_entry_allowed",
        )):
            raise ValueError("BRIDGE_DISABLED_CONTRACT_CAN_MUTATE")
        return "DISABLED", None
    if status == "ACTIVE_SINGLE_NATURAL_CANARY":
        boundary = _time(contract.get("activated_at_utc"))
        if (
            boundary is None
            or safety.get("activation_allowed") is not True
            or safety.get("owner_creation_allowed") is not True
            or safety.get("paper_entry_allowed") is not True
        ):
            raise ValueError("BRIDGE_ACTIVE_CONTRACT_INCOMPLETE")
        if int(contract.get("maximum_new_positions") or 0) != 1:
            raise ValueError("BRIDGE_SINGLE_CANARY_CAP_INVALID")
        return "ACTIVE_SINGLE", boundary
    if status == "ACTIVE_MULTI_STATION_DAY":
        boundary = _time(contract.get("activated_at_utc"))
        if (
            boundary is None
            or contract.get("maximum_new_positions") is not None
            or contract.get("portfolio_mode") != "INDEPENDENT_STATION_DAY"
            or not str(contract.get("single_canary_proof_id") or "")
            or safety.get("activation_allowed") is not True
            or safety.get("owner_creation_allowed") is not True
            or safety.get("paper_entry_allowed") is not True
        ):
            raise ValueError("BRIDGE_MULTI_CONTRACT_INCOMPLETE")
        return "ACTIVE_MULTI", boundary
    raise ValueError("BRIDGE_CONTRACT_STATUS_INVALID")


def _card_candidate(card: Mapping[str, Any], boundary: datetime | None) -> tuple[dict[str, Any] | None, str]:
    if card.get("schema_version") != CARD_SCHEMA or card.get("status") != "PROVEN":
        return None, "CARD_NOT_PROVEN"
    stages = _mapping(card.get("stages"))
    if not REQUIRED_STAGES.issubset(stages) or any(
        _mapping(stages.get(name)).get("status") != "PROVEN" for name in REQUIRED_STAGES
    ):
        return None, "CARD_STAGE_NOT_PROVEN"
    station = str(card.get("station") or "").upper()
    local_date = str(card.get("market_date") or "")
    card_id = str(card.get("canary_card_id") or "")
    exact = _mapping(_mapping(stages.get("exact_next")).get("evidence"))
    book = _mapping(_mapping(stages.get("book")).get("evidence"))
    execution = _mapping(_mapping(stages.get("execution")).get("evidence"))
    fee = _mapping(_mapping(stages.get("fee")).get("evidence"))
    value = _mapping(_mapping(stages.get("value")).get("evidence"))
    token = str(exact.get("token_id") or "")
    generation = str(exact.get("capture_generation_id") or "")
    captured = _time(book.get("captured_at_utc"))
    if not station or not local_date or not card_id or not token or not generation:
        return None, "ECONOMIC_IDENTITY_INCOMPLETE"
    operator = _mapping(_mapping(stages.get("operator_card")).get("evidence"))
    reached = _mapping(_mapping(stages.get("reached")).get("evidence"))
    source = _mapping(_mapping(stages.get("source")).get("evidence"))
    if (
        str(operator.get("station") or "").upper() != station
        or str(operator.get("market_date") or "") != local_date
        or str(source.get("source_request_id") or "") != str(card.get("source_request_id") or "")
        or str(reached.get("reached_event_id") or "") != str(card.get("source_request_id") or "")
    ):
        return None, "CARD_ECONOMIC_IDENTITY_MISMATCH"
    if card.get("transition_identity_schema_version") == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION:
        # Canary cards retain the immutable market-interval identity inside
        # ``exact_next.evidence.target_bucket``.  The flat fields alongside it
        # are execution conveniences and intentionally do not repeat the
        # interval bounds/native market value.  Validate the nested identity
        # when present so two-degree Fahrenheit ranges are not incorrectly
        # reinterpreted as missing one-degree exact buckets.
        actual_target = _mapping(exact.get("target_bucket")) or exact
        exact_semantics_ok = exact_next_matches_request({
            "transition_identity_schema_version": card.get(
                "transition_identity_schema_version"
            ),
            "target_bucket": card.get("target_bucket"),
            "new_max_native": reached.get("reached_value"),
        }, actual_target)
    else:
        exact_semantics_ok = exact_next_is_adjacent(reached.get("reached_value"), exact)
    if not exact_semantics_ok:
        return None, "EXACT_NEXT_MARKET_MISSING"
    if (
        generation != str(book.get("capture_generation_id") or "")
        or token != str(book.get("token_id") or "")
        or str(exact.get("book_hash") or "") != str(book.get("book_hash") or "")
        or not book.get("book_hash")
        or captured is None
    ):
        return None, "CAUSAL_BOOK_IDENTITY_MISMATCH"
    if boundary is not None and captured <= boundary:
        return None, "CARD_NOT_AFTER_ACTIVATION_BOUNDARY"
    observations = [
        dict(row) for row in value.get("observations") or []
        if isinstance(row, Mapping) and row.get("model_role") == "FULL_CONTROL"
    ]
    if len(observations) != 1:
        return None, "FULL_CONTROL_VALUE_MISSING_OR_DUPLICATED"
    full = observations[0]
    if full.get("value_status") != "VALUE_PASS":
        return None, "FULL_CONTROL_VALUE_REJECTED"
    shares = _number(execution.get("shares"))
    gross = _number(execution.get("gross_book_cost_usd"))
    average = _number(execution.get("average_ask"))
    venue_minimum = _number(execution.get("venue_minimum_shares"))
    fee_usd = _number(fee.get("fee_usd"))
    total = _number(fee.get("total_cost_after_fee_usd"))
    if None in {shares, gross, average, venue_minimum, fee_usd, total} or min(
        shares, gross, average, venue_minimum, total,
    ) <= 0:
        return None, "FROZEN_EXECUTION_INCOMPLETE"
    if float(gross) + 1e-9 < 1.0:
        return None, "INSUFFICIENT_DEPTH_FOR_MIN_1USD"
    if float(shares) + 1e-9 < float(venue_minimum):
        return None, "FROZEN_EXECUTION_ORDER_MIN_SIZE_NOT_MET"
    if execution.get("safe_minimum_contract") != "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE":
        return None, "FROZEN_EXECUTION_MINIMUM_CONTRACT_UNPROVEN"
    if not isinstance(execution.get("levels_used"), list) or not execution.get("levels_used"):
        return None, "FROZEN_EXECUTION_ASK_LEVELS_MISSING"
    if abs(float(gross) + float(fee_usd) - float(total)) > 1e-8:
        return None, "FROZEN_EXECUTION_ARITHMETIC_INVALID"
    economic_event_id = f"{station}|{local_date}"
    return {
        "card_id": card_id,
        "economic_event_id": economic_event_id,
        "station": station,
        "local_date": local_date,
        "source_request_id": card.get("source_request_id"),
        "reached_event_id": reached.get("reached_event_id"),
        "generation_id": generation,
        "token_id": token,
        "book_hash": book.get("book_hash"),
        "book_captured_at_utc": captured.isoformat(),
        "best_bid": book.get("best_bid"),
        "best_ask": book.get("best_ask"),
        "shares": shares,
        "average_ask": average,
        "gross_book_cost_usd": gross,
        "venue_minimum_shares": venue_minimum,
        "entry_ask_levels_used": deepcopy(execution.get("levels_used")),
        "entry_safe_minimum_contract": execution.get("safe_minimum_contract"),
        "entry_fee_usd": fee_usd,
        "entry_total_cost_usd": total,
        "full_control": full,
    }, "ELIGIBLE_FULL_CONTROL_CARD"


def card_candidate(
    card: Mapping[str, Any], boundary: datetime | None,
) -> tuple[dict[str, Any] | None, str]:
    """Expose the exact paper eligibility projection without mutating state."""
    return _card_candidate(card, boundary)


def process_card(
    card: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Process one card deterministically; never performs external IO."""
    _validate_state(state)
    mode, boundary = _contract_mode(contract)
    updated = deepcopy(dict(state))
    card_id = str(card.get("canary_card_id") or "")
    candidate, reason = _card_candidate(
        card, boundary if mode in {"ACTIVE_SINGLE", "ACTIVE_MULTI"} else None,
    )
    status = "OBSERVATION_ONLY"
    economic_action = "NONE"
    if card_id in set(updated["baseline_card_ids"]):
        reason = "PRE_ACTIVATION_BASELINE_CARD"
    elif card_id in set(updated["processed_card_ids"]):
        reason = "IDEMPOTENT_DUPLICATE"
    elif mode == "DISABLED":
        reason = "ACTIVATION_DISABLED" if candidate is not None else reason
    elif candidate is None:
        status = "REJECTED"
    elif candidate["economic_event_id"] in updated["owners"]:
        status, reason = "REJECTED", "STATION_DAY_OWNER_ALREADY_EXISTS"
    elif mode == "ACTIVE_SINGLE" and len(updated["positions"]) >= 1:
        status, reason = "REJECTED", "SINGLE_NATURAL_CANARY_CAP_REACHED"
    else:
        owner_id = _digest({
            "contract_id": contract.get("contract_id"),
            "economic_event_id": candidate["economic_event_id"],
        })
        position_id = _digest({"owner_id": owner_id, "card_id": candidate["card_id"]})
        updated["owners"][candidate["economic_event_id"]] = owner_id
        updated["positions"][position_id] = {
            "position_id": position_id,
            "owner_id": owner_id,
            "status": "PAPER_FILLED",
            "model_role": "FULL_CONTROL",
            "comparison_model_role": "SIMPLIFIED_SHADOW",
            "comparison_economic_influence": False,
            **candidate,
            "realized_paper_tp_usd": None,
            "open_mark_usd": None,
            "official_settlement": None,
        }
        entry_reason = (
            "MULTI_STATION_DAY_PAPER_FILLED"
            if mode == "ACTIVE_MULTI"
            else "ONE_NATURAL_PAPER_CANARY_FILLED"
        )
        status, reason, economic_action = "ENTRY", entry_reason, "PAPER_ONLY"
    if card_id and card_id not in updated["processed_card_ids"]:
        updated["processed_card_ids"].append(card_id)
        updated["processed_card_ids"].sort()
    receipt = {
        "schema_version": RECEIPT_SCHEMA,
        "receipt_id": _digest({
            "contract_id": contract.get("contract_id"), "card_id": card_id,
            "reason": reason, "receipt_index": len(updated["receipts"]),
        }),
        "card_id": card_id, "status": status, "reason_code": reason,
        "economic_action": economic_action,
        "model_role": "FULL_CONTROL",
        "simplified_shadow_economic_influence": False,
        "source_request_id": candidate.get("source_request_id") if candidate else None,
        "economic_event_id": candidate.get("economic_event_id") if candidate else None,
        "blocked_owner_id": (
            updated["owners"].get(candidate["economic_event_id"])
            if candidate and reason == "STATION_DAY_OWNER_ALREADY_EXISTS" else None
        ),
    }
    updated["receipts"].append(receipt)
    updated["integrity_sha256"] = _digest({k: v for k, v in updated.items() if k != "integrity_sha256"})
    return updated, receipt


def process_lifecycle_event(
    event: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Record one pre-authorized paper lifecycle event for exactly one position.

    This recorder does not decide TP, fetch books, or calculate an executable
    exit.  It accepts only a previously proven paper lifecycle receipt and
    keeps open mark, realized paper PnL, and official hold result separate.
    """
    _validate_state(state)
    _contract_mode(contract)
    updated = deepcopy(dict(state))
    event_id = str(event.get("event_id") or "")
    position_id = str(event.get("position_id") or "")
    position = _mapping(updated["positions"].get(position_id))
    event_type = str(event.get("event_type") or "")
    reason = "LIFECYCLE_EVENT_REJECTED"
    status = "REJECTED"
    existing_ids = {
        str(value)
        for row in updated["positions"].values()
        for value in _mapping(row).get("lifecycle_event_ids") or []
    }
    if event_id and event_id in existing_ids:
        reason, status = "IDEMPOTENT_LIFECYCLE_DUPLICATE", "OBSERVATION_ONLY"
    elif not event_id or not position:
        reason = "LIFECYCLE_POSITION_OR_EVENT_ID_MISSING"
    elif event.get("proof_status") != "PROVEN_EXISTING_PAPER_LIFECYCLE":
        reason = "LIFECYCLE_EVENT_NOT_PREAUTHORIZED"
    elif str(event.get("owner_id") or "") != str(position.get("owner_id") or ""):
        reason = "LIFECYCLE_OWNER_MISMATCH"
    elif str(event.get("token_id") or "") != str(position.get("token_id") or ""):
        reason = "LIFECYCLE_TOKEN_MISMATCH"
    elif _time(event.get("at_utc")) is None or _time(event.get("at_utc")) <= _time(position.get("book_captured_at_utc")):
        reason = "LIFECYCLE_CLOCK_INVALID"
    elif event_type in {"MARK", "TP_EXIT"}:
        proceeds = _number(event.get("net_executable_proceeds_usd"))
        if proceeds is None or proceeds < 0:
            reason = "LIFECYCLE_EXECUTABLE_PROCEEDS_MISSING"
        elif event_type == "MARK" and str(position.get("status") or "").startswith("CLOSED"):
            reason = "MARK_AFTER_POSITION_CLOSE"
        else:
            mutable = updated["positions"][position_id]
            pnl = proceeds - float(mutable["entry_total_cost_usd"])
            mutable.setdefault("lifecycle_event_ids", []).append(event_id)
            if event_type == "MARK":
                mutable["status"] = "OPEN"
                mutable["open_mark_usd"] = pnl
                mutable["last_mark_evidence"] = dict(_mapping(event.get("evidence")))
                reason = "OPEN_EXECUTABLE_MARK_RECORDED"
            else:
                mutable["status"] = "CLOSED_TP"
                mutable["open_mark_usd"] = None
                mutable["realized_paper_tp_usd"] = pnl
                mutable["tp_exit_evidence"] = dict(_mapping(event.get("evidence")))
                reason = "REALIZED_PAPER_TP_RECORDED"
            status = "PROVEN"
    elif event_type == "OFFICIAL_CLOSEOUT":
        winner = str(event.get("winner_token_id") or "")
        if not winner or event.get("source_finalized") is not True:
            reason = "OFFICIAL_RESULT_NOT_FINALIZED"
        else:
            mutable = updated["positions"][position_id]
            payout = float(mutable["shares"]) if winner == mutable["token_id"] else 0.0
            mutable.setdefault("lifecycle_event_ids", []).append(event_id)
            mutable["official_settlement"] = {
                "winner_token_id": winner,
                "source_finalized": True,
                "official_hold_result_usd": payout - float(mutable["entry_total_cost_usd"]),
                "at_utc": event.get("at_utc"),
            }
            if mutable.get("realized_paper_tp_usd") is None:
                mutable["status"] = "CLOSED_OFFICIAL"
                mutable["open_mark_usd"] = None
            reason, status = "OFFICIAL_CLOSEOUT_RECORDED_SEPARATELY", "PROVEN"
    else:
        reason = "LIFECYCLE_EVENT_TYPE_INVALID"
    receipt = {
        "schema_version": "transition_natural_paper_lifecycle_receipt_v1",
        "event_id": event_id, "position_id": position_id,
        "status": status, "reason_code": reason,
        "live_order_mutations": 0,
    }
    updated["receipts"].append(receipt)
    updated["integrity_sha256"] = _digest({k: v for k, v in updated.items() if k != "integrity_sha256"})
    return updated, receipt


def _validate_evidence_classification_contract(
    contract: Mapping[str, Any],
) -> tuple[datetime, datetime, float, float, int]:
    safety = _mapping(contract.get("safety"))
    if not (
        contract.get("schema_version") == "transition_v2_paper_evidence_classification_v1"
        and contract.get("status") == "ACTIVE_REPORT_ONLY"
        and contract.get("paper_state_rewritten") is False
        and safety.get("trading_logic_changed") is False
        and safety.get("entry_changed") is False
        and safety.get("tp_changed") is False
        and safety.get("live_trading_enabled") is False
        and safety.get("real_orders_enabled") is False
        and safety.get("risk_changed") is False
        and safety.get("telegram_sent") is False
    ):
        raise ValueError("PAPER_EVIDENCE_CLASSIFICATION_CONTRACT_INVALID")
    lifecycle_boundary = _time(contract.get("lifecycle_activation_boundary_utc"))
    sizing_boundary = _time(contract.get("minimum_1usd_activation_boundary_utc"))
    activation_window = _number(contract.get("activation_batch_window_seconds"))
    maximum_gap = _number(contract.get("maximum_lifecycle_observation_gap_seconds"))
    minimum_strict_tp = _number(contract.get("minimum_strict_tp_for_profit_claim"))
    if (
        lifecycle_boundary is None or sizing_boundary is None
        or sizing_boundary <= lifecycle_boundary
        or activation_window is None or activation_window <= 0
        or maximum_gap is None or maximum_gap <= 0
        or minimum_strict_tp is None or minimum_strict_tp < 3
        or not float(minimum_strict_tp).is_integer()
    ):
        raise ValueError("PAPER_EVIDENCE_CLASSIFICATION_BOUNDARY_INVALID")
    return (
        lifecycle_boundary, sizing_boundary, activation_window, maximum_gap,
        int(minimum_strict_tp),
    )


def _lifecycle_coverage(
    position: Mapping[str, Any], evaluations: Iterable[Mapping[str, Any]],
    *, maximum_gap_seconds: float,
) -> dict[str, Any]:
    position_id = str(position.get("position_id") or "")
    token_id = str(position.get("token_id") or "")
    entry_at = _time(position.get("book_captured_at_utc"))
    exit_at = _time(_mapping(position.get("tp_exit_evidence")).get("book_captured_at_utc"))
    clocks = sorted({
        clock for row in evaluations
        if str(row.get("position_id") or "") == position_id
        and str(row.get("token_id") or "") == token_id
        and row.get("status") == "PROVEN"
        and (clock := _time(row.get("observed_at_utc"))) is not None
        and entry_at is not None and clock >= entry_at
        and (exit_at is None or clock <= exit_at)
    })
    gaps: list[float] = []
    if entry_at is not None and clocks:
        gaps.append((clocks[0] - entry_at).total_seconds())
        gaps.extend((right - left).total_seconds() for left, right in zip(clocks, clocks[1:]))
    if clocks and exit_at is not None:
        gaps.append((exit_at - clocks[-1]).total_seconds())
    maximum_observed_gap = max(gaps) if gaps else None
    proven = bool(clocks) and maximum_observed_gap is not None and maximum_observed_gap <= maximum_gap_seconds
    return {
        "status": "PROVEN" if proven else "NEEDS_EVIDENCE",
        "evaluation_count": len(clocks),
        "first_evaluation_at_utc": clocks[0].isoformat() if clocks else None,
        "last_evaluation_at_utc": clocks[-1].isoformat() if clocks else None,
        "maximum_observed_gap_seconds": maximum_observed_gap,
        "maximum_allowed_gap_seconds": maximum_gap_seconds,
    }


def build_proof_accounting(
    state: Mapping[str, Any], exclusions: Mapping[str, Any],
    *, evidence_contract: Mapping[str, Any] | None = None,
    lifecycle_evaluations: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Summarize paper evidence without treating semantic mismatches as proof.

    The immutable paper state and its lifecycle continue unchanged. This view
    only separates rows that cannot support strategy-profit claims because the
    frozen P(next) target was not the adjacent native degree.
    """

    _validate_state(state)
    safety = _mapping(exclusions.get("safety"))
    if (
        exclusions.get("schema_version") != "transition_v2_paper_proof_exclusions_v1"
        or exclusions.get("status") != "FROZEN_PROOF_ONLY"
        or safety.get("paper_state_rewritten") is not False
        or safety.get("lifecycle_changed") is not False
        or safety.get("trading_logic_changed") is not False
    ):
        raise ValueError("PAPER_PROOF_EXCLUSIONS_CONTRACT_INVALID")
    excluded = {
        str(row.get("position_id") or ""): dict(row)
        for row in exclusions.get("positions") or []
        if isinstance(row, Mapping) and row.get("eligible_for_strategy_profit_proof") is False
    }
    positions = _mapping(state.get("positions"))
    unknown = sorted(set(excluded) - set(positions))
    if unknown:
        raise ValueError("PAPER_PROOF_EXCLUSION_POSITION_UNKNOWN")

    def totals(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
        realized = [
            float(value) for row in rows
            if (value := _number(row.get("realized_paper_tp_usd"))) is not None
        ]
        marks = [
            float(value) for row in rows
            if (value := _number(row.get("open_mark_usd"))) is not None
        ]
        official = []
        for row in rows:
            value = _number(_mapping(row.get("official_settlement")).get("official_hold_result_usd"))
            if value is not None:
                official.append(float(value))
        return {
            "position_count": len(rows),
            "entry_cost_usd": sum(float(row.get("entry_total_cost_usd") or 0.0) for row in rows),
            "realized_paper_tp_count": len(realized),
            "realized_paper_tp_usd": sum(realized),
            "open_mark_count": len(marks),
            "open_mark_usd": sum(marks),
            "official_settlement_count": len(official),
            "official_hold_result_usd": sum(official),
        }

    included_rows = [row for key, row in positions.items() if key not in excluded]
    excluded_rows = [row for key, row in positions.items() if key in excluded]
    result = {
        "schema_version": "transition_v2_paper_proof_accounting_v1",
        "exclusion_contract_id": exclusions.get("contract_id"),
        "included": totals(included_rows),
        "excluded_diagnostic": totals(excluded_rows),
        "excluded_position_ids": sorted(excluded),
        "paper_state_mutations": 0,
        "live_order_mutations": 0,
    }
    if evidence_contract is None:
        return result

    lifecycle_boundary, sizing_boundary, activation_window, maximum_gap, minimum_strict_tp = (
        _validate_evidence_classification_contract(evidence_contract)
    )
    evaluation_rows = [dict(row) for row in lifecycle_evaluations if isinstance(row, Mapping)]
    tiers: dict[str, list[dict[str, Any]]] = {
        "legacy_partial": [],
        "lifecycle_forward_pre_1usd": [],
        "strict_post_boundary": [],
        "post_boundary_needs_evidence": [],
    }
    position_evidence: list[dict[str, Any]] = []
    for position_id, position in positions.items():
        realized = _number(position.get("realized_paper_tp_usd"))
        if realized is None:
            continue
        entry_at = _time(position.get("book_captured_at_utc"))
        exit_evidence = _mapping(position.get("tp_exit_evidence"))
        exit_at = _time(exit_evidence.get("book_captured_at_utc"))
        semantic_eligible = position_id not in excluded
        reasons: list[str] = []
        coverage = _lifecycle_coverage(
            position, evaluation_rows, maximum_gap_seconds=maximum_gap,
        )
        if entry_at is None or exit_at is None:
            tier = "post_boundary_needs_evidence"
            code = "POSITION_CLOCK_IDENTITY_MISSING"
        elif entry_at < lifecycle_boundary:
            tier = "legacy_partial"
            activation_cutoff = lifecycle_boundary.timestamp() + activation_window
            if exit_at.timestamp() <= activation_cutoff:
                code = "PRE_LIFECYCLE_ACTIVATION_BATCH"
            else:
                code = "LIFECYCLE_START_GAP"
        elif entry_at < sizing_boundary:
            tier = "lifecycle_forward_pre_1usd"
            code = "LIFECYCLE_FORWARD_PRE_MIN_1USD_BOUNDARY"
            if coverage["status"] != "PROVEN":
                reasons.append("CONTINUOUS_LIFECYCLE_UNPROVEN")
        else:
            if not semantic_eligible:
                reasons.append("SEMANTIC_PROOF_EXCLUDED")
            if position.get("entry_safe_minimum_contract") != "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE":
                reasons.append("ENTRY_MINIMUM_CONTRACT_NOT_PRESERVED")
            if not position.get("entry_ask_levels_used"):
                reasons.append("ENTRY_ASK_LEVELS_NOT_PRESERVED")
            if _number(position.get("gross_book_cost_usd")) is None or float(position.get("gross_book_cost_usd") or 0) < 1.0 - 1e-9:
                reasons.append("ENTRY_GROSS_BELOW_1USD")
            if not exit_evidence.get("book_hash") or not exit_evidence.get("levels_used"):
                reasons.append("EXACT_BID_EXIT_EVIDENCE_INCOMPLETE")
            if coverage["status"] != "PROVEN":
                reasons.append("CONTINUOUS_LIFECYCLE_UNPROVEN")
            if reasons:
                tier, code = "post_boundary_needs_evidence", reasons[0]
            else:
                tier, code = "strict_post_boundary", "STRICT_FORWARD_TP_PROVEN"
        row = {
            "position_id": position_id,
            "station": position.get("station"),
            "local_date": position.get("local_date"),
            "entry_at_utc": entry_at.isoformat() if entry_at else None,
            "exit_at_utc": exit_at.isoformat() if exit_at else None,
            "realized_paper_tp_usd": realized,
            "evidence_tier": tier.upper(),
            "reason_code": code,
            "additional_reasons": reasons,
            "semantic_profit_proof_eligible": semantic_eligible,
            "lifecycle_coverage": coverage,
        }
        tiers[tier].append(row)
        position_evidence.append(row)

    def tier_totals(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
        values = [float(row.get("realized_paper_tp_usd") or 0.0) for row in rows]
        without_largest = sum(values) - max(values) if values else 0.0
        return {
            "realized_paper_tp_count": len(rows),
            "realized_paper_tp_usd": sum(values),
            "realized_paper_tp_without_largest_usd": without_largest,
        }

    result["evidence_classification"] = {
        "schema_version": "transition_v2_paper_evidence_classification_report_v1",
        "contract_id": evidence_contract.get("contract_id"),
        "lifecycle_activation_boundary_utc": lifecycle_boundary.isoformat(),
        "minimum_1usd_activation_boundary_utc": sizing_boundary.isoformat(),
        "legacy_partial_tp": tier_totals(tiers["legacy_partial"]),
        "lifecycle_forward_pre_1usd_tp": tier_totals(tiers["lifecycle_forward_pre_1usd"]),
        "strict_post_boundary_tp": tier_totals(tiers["strict_post_boundary"]),
        "post_boundary_needs_evidence_tp": tier_totals(tiers["post_boundary_needs_evidence"]),
        "minimum_strict_tp_for_profit_claim": minimum_strict_tp,
        "positions": sorted(position_evidence, key=lambda row: (str(row["entry_at_utc"]), row["position_id"])),
        "strict_profit_claim_allowed": len(tiers["strict_post_boundary"]) >= minimum_strict_tp,
        "historical_state_rewritten": False,
        "paper_state_mutations": 0,
        "live_order_mutations": 0,
    }
    return result


def run_disabled_canaries(
    cards: Iterable[Mapping[str, Any]], contract: Mapping[str, Any],
) -> dict[str, Any]:
    """Prove that prepared bridge observes two cards without economic mutation."""
    selected = list(cards)
    state = new_state()
    receipts = []
    for card in selected:
        state, receipt = process_card(card, state, contract)
        receipts.append(receipt)
    proven = (
        len(selected) == 2
        and len(state["owners"]) == 0
        and len(state["positions"]) == 0
        and all(row["economic_action"] == "NONE" for row in receipts)
    )
    return {
        "schema_version": "transition_natural_paper_bridge_disabled_canary_v1",
        "status": "PROVEN" if proven else "CONTRADICTED",
        "canary_count": len(selected),
        "owner_mutations": len(state["owners"]),
        "paper_position_mutations": len(state["positions"]),
        "receipts": receipts,
    }
