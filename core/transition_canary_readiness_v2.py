"""Read-only Canary 1 and activation-readiness evidence for Transition V2.

The module deliberately stops before owner assignment or paper execution.  It
turns an already frozen atomic bundle and its paired shadow receipt into a
visible stage-by-stage card, then evaluates the Master Spec prerequisites
without granting activation authority.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from core.degree_transition_shadow_contract import taker_fee
from core.paper_entry_normalization_v1 import size_paper_entry_from_ask_levels
from core.transition_exact_next_semantics_v1 import exact_next_matches_request
from core.transition_market_interval_v1 import (
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
    bucket_identity_matches,
)


CARD_SCHEMA = "transition_v2_canary1_card_v2"
READINESS_SCHEMA = "transition_v2_activation_readiness_v1"
REQUIRED_CANARY1_STAGES = (
    "source", "heating", "reached", "p_next", "exact_next", "book",
    "execution", "fee", "value", "candidate_journal", "operator_card",
)
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "economic_eligible": False,
    "owner_creation_allowed": False,
    "paper_entry_allowed": False,
    "activation_allowed_by_this_report": False,
    "live_trading_enabled": False,
    "real_orders_enabled": False,
    "production_risk_enabled": False,
    "telegram_decision_influence": False,
}


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _canonical(value: Any) -> str:
    # Must match the observer's immutable bundle identity byte-for-byte.
    # City labels can contain Unicode (for example, flag emoji), so ASCII
    # escaping would create a different digest for the same parsed bundle.
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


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


def _elapsed_seconds(start: Any, end: Any) -> float | None:
    start_clock = _time(start)
    end_clock = _time(end)
    if start_clock is None or end_clock is None or end_clock < start_clock:
        return None
    return (end_clock - start_clock).total_seconds()


def _stage(status: str, reason_code: str, **evidence: Any) -> dict[str, Any]:
    return {"status": status, "reason_code": reason_code, "evidence": evidence}


def _book_stage(role: Mapping[str, Any], generation: str) -> dict[str, Any]:
    asks = role.get("asks_top") if isinstance(role.get("asks_top"), list) else []
    bid = _finite(role.get("best_bid"))
    ask = _finite(role.get("best_ask"))
    errors: list[str] = []
    if role.get("present") is not True or role.get("fetch_status") != "ok":
        errors.append("BOOK_NOT_PRESENT")
    if str(role.get("capture_generation_id") or "") != generation:
        errors.append("BOOK_GENERATION_MISMATCH")
    if not role.get("book_hash"):
        errors.append("BOOK_HASH_MISSING")
    if ask is None or not 0 < ask <= 1 or not asks:
        errors.append("ASK_LADDER_MISSING_OR_INVALID")
    if bid is not None and (not 0 <= bid <= 1 or (ask is not None and bid > ask)):
        errors.append("BID_INVALID_OR_CROSSED")
    if errors:
        return _stage("NO_EVIDENCE", errors[0], errors=sorted(set(errors)))
    return _stage(
        "PROVEN", "CAUSAL_EXACT_NEXT_BOOK_PROVEN",
        token_id=role.get("token_id"),
        capture_generation_id=generation, captured_at_utc=role.get("captured_at_utc"),
        book_hash=role.get("book_hash"), best_bid=bid, best_ask=ask,
        spread=_finite(role.get("spread")), ask_levels=len(asks),
        bid_levels=len(role.get("bids_top") or []),
    )


def _execution_stage(role: Mapping[str, Any], book: Mapping[str, Any]) -> dict[str, Any]:
    if book.get("status") != "PROVEN":
        return _stage("NO_EVIDENCE", "EXECUTION_BOOK_NOT_PROVEN")
    minimum = _finite(role.get("order_min_size"))
    if minimum is None or minimum <= 0:
        return _stage("NO_EVIDENCE", "EXECUTION_VENUE_MINIMUM_MISSING")
    sized = size_paper_entry_from_ask_levels(
        ask_levels=role.get("asks_top"),
        venue_min_shares=minimum,
        maximum_total_cost_usd=None,
    )
    if sized.get("status") != "FILLED":
        return _stage(
            "NO_EVIDENCE", str(sized.get("reason") or "EXECUTION_SIZING_FAILED"),
            sizing_receipt=sized,
        )
    shares = float(sized["shares"])
    cost = float(sized["gross_book_cost_usd"])
    average = float(sized["average_ask"])
    original_fill = _mapping(role.get("fill_1usd"))
    return _stage(
        "PROVEN", "EXECUTABLE_MIN_1USD_VWAP_FILL_PROVEN",
        shares=shares, gross_book_cost_usd=cost,
        average_ask=average, venue_minimum_shares=minimum,
        normalized=bool(
            _finite(original_fill.get("shares")) is None
            or abs(float(original_fill.get("shares") or 0.0) - shares) > 1e-9
        ),
        original_fill_1usd_shares=_finite(original_fill.get("shares")),
        levels_used=sized.get("levels_used"),
        ask_level_count_used=sized.get("ask_level_count_used"),
        sizing_receipt_schema=sized.get("schema_version"),
        safe_minimum_contract="GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE",
    )


def _heating_stage(
    receipt: Mapping[str, Any], generation: str,
    weather_decisions: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    output_ids = {
        str(row.get("probability_output_id") or "")
        for row in receipt.get("probability_outputs") or []
        if isinstance(row, Mapping)
    }
    matches = []
    for raw in weather_decisions:
        row = _mapping(raw)
        heating_receipt = _mapping(row.get("heating_evidence_receipt"))
        if (
            row.get("schema_version") == "transition_weather_decision_v2_v1"
            and row.get("status") == "SHADOW_WEATHER_DECISION_ONLY"
            and row.get("heating_state") == "HEATING_CONFIRMED"
            and row.get("dataset_row_id") == receipt.get("dataset_row_id")
            and row.get("station") == receipt.get("station")
            and row.get("market_date") == receipt.get("market_date")
            and row.get("reached") == receipt.get("reached_value")
            and row.get("exact_next") == receipt.get("exact_next")
            and str(row.get("generation_id") or "") == generation
            and str(row.get("probability_output_id") or "") in output_ids
            and heating_receipt.get("status") == "PROVEN"
            and heating_receipt.get("heating_state") == "HEATING_CONFIRMED"
            and heating_receipt.get("generation_id") == row.get("generation_id")
            and heating_receipt.get("reached_event_id") == row.get("reached_event_id")
            and heating_receipt.get("dataset_row_id") == row.get("dataset_row_id")
            and heating_receipt.get("derived_from_clock_or_forecast_only") is False
            and heating_receipt.get("decision_influence") is False
            and _mapping(row.get("safety")).get("decision_influence") is False
            and _mapping(row.get("safety")).get("paper_entry_allowed") is False
        ):
            matches.append(row)
    if not matches:
        return _stage(
            "NO_EVIDENCE", "HEATING_CONFIRMED_RECEIPT_NOT_FOUND",
            observed_heating_state=None,
        )
    return _stage(
        "PROVEN", "HEATING_CONFIRMED_RECEIPT_PROVEN",
        weather_decision_ids=sorted({str(row.get("weather_decision_id")) for row in matches}),
        probability_output_ids=sorted({str(row.get("probability_output_id")) for row in matches}),
        generation_id=generation, heating_state="HEATING_CONFIRMED",
    )


def _fee_stage(
    role: Mapping[str, Any], execution: Mapping[str, Any],
    execution_contract: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if execution.get("status") != "PROVEN":
        return _stage("NO_EVIDENCE", "FEE_EXECUTION_NOT_PROVEN")
    contract = _mapping(execution_contract)
    if (
        contract.get("schema_version") != "transition_v2_execution_observation_contract_v1"
        or contract.get("status") != "FROZEN_FORWARD_OBSERVATION_ONLY"
        or _mapping(contract.get("safety")).get("decision_influence") is not False
        or _mapping(contract.get("safety")).get("paper_entry_allowed") is not False
    ):
        return _stage("NO_EVIDENCE", "FEE_CONTRACT_NOT_FROZEN")
    frozen = _time(contract.get("frozen_at_utc"))
    captured = _time(role.get("captured_at_utc"))
    if frozen is None or captured is None:
        return _stage("NO_EVIDENCE", "FEE_CAUSAL_CLOCK_MISSING")
    if captured < frozen:
        return _stage(
            "NO_EVIDENCE", "FEE_CONTRACT_POSTDATES_BOOK",
            frozen_at_utc=frozen.isoformat(), captured_at_utc=captured.isoformat(),
        )
    fee_rate = _finite(contract.get("fee_rate"))
    evidence = _mapping(execution.get("evidence"))
    shares = _finite(evidence.get("shares"))
    average = _finite(evidence.get("average_ask"))
    if fee_rate is None or fee_rate < 0 or shares is None or average is None:
        return _stage("NO_EVIDENCE", "FEE_INPUTS_INCOMPLETE")
    fee = taker_fee(shares, average, fee_rate)
    return _stage(
        "PROVEN", "VERSIONED_FORWARD_FEE_OBSERVATION_PROVEN",
        fee_contract_id=contract.get("contract_id"),
        fee_contract_sha256=_digest(contract), frozen_at_utc=frozen.isoformat(),
        captured_at_utc=captured.isoformat(), fee_rate=fee_rate,
        shares=shares, average_ask=average, fee_usd=fee,
        total_cost_after_fee_usd=round(float(evidence.get("gross_book_cost_usd")) + fee, 10),
    )


def _value_policy_reason(policy: Mapping[str, Any]) -> str | None:
    safety = _mapping(policy.get("safety"))
    if policy.get("schema_version") != "transition_v2_value_policy_contract_v1":
        return "VALUE_POLICY_SCHEMA_INVALID"
    if policy.get("status") != "FROZEN_FORWARD_OBSERVATION_ONLY":
        return "VALUE_POLICY_NOT_FROZEN"
    if _time(policy.get("frozen_at_utc")) is None:
        return "VALUE_POLICY_CLOCK_INVALID"
    if (
        policy.get("formula")
        != "calibrated_p_next - executable_vwap - fee_per_share"
        or policy.get("comparison_operator") != ">"
        or _finite(policy.get("threshold")) != 0.0
        or policy.get("models_summed") is not False
        or set(policy.get("model_roles_evaluated_separately") or [])
        != {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}
    ):
        return "VALUE_POLICY_FORMULA_INVALID"
    if (
        safety.get("decision_influence") is not False
        or safety.get("economic_eligible") is not False
        or safety.get("paper_entry_allowed") is not False
        or safety.get("owner_creation_allowed") is not False
        or safety.get("activation_allowed") is not False
    ):
        return "VALUE_POLICY_SAFETY_INVALID"
    return None


def _value_stage(
    receipt: Mapping[str, Any], registry: Mapping[str, Any],
    execution: Mapping[str, Any], fee_stage: Mapping[str, Any],
    role: Mapping[str, Any], value_policy: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if execution.get("status") != "PROVEN":
        return _stage("NO_EVIDENCE", "VALUE_EXECUTION_NOT_PROVEN")
    policy = _mapping(value_policy)
    policy_error = _value_policy_reason(policy)
    if policy_error:
        return _stage("NO_EVIDENCE", policy_error)
    frozen = _time(policy.get("frozen_at_utc"))
    captured = _time(role.get("captured_at_utc"))
    if frozen is None or captured is None:
        return _stage("NO_EVIDENCE", "VALUE_POLICY_CAUSAL_CLOCK_MISSING")
    if captured < frozen:
        return _stage(
            "NO_EVIDENCE", "VALUE_POLICY_POSTDATES_BOOK",
            frozen_at_utc=frozen.isoformat(), captured_at_utc=captured.isoformat(),
        )
    outputs = receipt.get("probability_outputs") or []
    avg = _finite((execution.get("evidence") or {}).get("average_ask"))
    fee_evidence = _mapping(fee_stage.get("evidence"))
    fee = _finite(fee_evidence.get("fee_usd"))
    shares = _finite(fee_evidence.get("shares"))
    if fee is None or shares is None or shares <= 0:
        return _stage("NO_EVIDENCE", "VALUE_FEE_NOT_FROZEN_IN_CAUSAL_CARD")
    fee_per_share = fee / shares
    observations = []
    for output in outputs:
        probability = _finite(_mapping(output).get("calibrated_p_next"))
        if probability is not None and avg is not None:
            net_value = probability - avg - fee_per_share
            observations.append({
                "model_role": output.get("model_role"),
                "calibrated_p_next": probability,
                "executable_vwap": avg,
                "fee_per_share": fee_per_share,
                "net_value_per_share": net_value,
                "value_status": "VALUE_PASS" if net_value > 0 else "REJECTED_PRICE_NO_EDGE",
            })
    if (
        len(observations) != 2
        or {row["model_role"] for row in observations}
        != {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}
    ):
        return _stage("NO_EVIDENCE", "VALUE_MODEL_OUTPUTS_INCOMPLETE")
    comparison = _mapping(registry.get("comparison_contract"))
    if (
        comparison.get("thresholds_defined") is not True
        or comparison.get("value_policy_contract_id") != policy.get("contract_id")
    ):
        return _stage("NO_EVIDENCE", "VALUE_POLICY_REGISTRY_MISMATCH")
    return _stage(
        "PROVEN", "FROZEN_NET_VALUE_POLICY_APPLIED",
        value_policy_contract_id=policy.get("contract_id"),
        value_policy_sha256=_digest(policy), frozen_at_utc=frozen.isoformat(),
        captured_at_utc=captured.isoformat(), observations=observations,
        economic_action="NONE",
    )


def build_canary1_card(
    bundle: Mapping[str, Any], receipt: Mapping[str, Any], registry: Mapping[str, Any],
    *, weather_decisions: Iterable[Mapping[str, Any]] = (),
    execution_contract: Mapping[str, Any] | None = None,
    value_policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one non-economic card from one immutable source/receipt pair."""
    request = _mapping(bundle.get("request"))
    passport = _mapping(bundle.get("atomic_probability_passport"))
    events = passport.get("events") if isinstance(passport.get("events"), list) else []
    event = _mapping(events[0]) if len(events) == 1 else {}
    generation = str(passport.get("capture_generation_id") or "")
    role = _mapping(_mapping(event.get("ladder_roles")).get("higher_step_1_yes"))
    exact_next = _mapping(receipt.get("exact_next"))
    stages: dict[str, dict[str, Any]] = {}

    bundle_hash = _digest(bundle)
    source_ok = (
        bundle.get("schema_version") == "station_max_jump_atomic_evidence_bundle_v1"
        and _mapping(bundle.get("validation")).get("status") == "PROVEN"
        and not _mapping(bundle.get("validation")).get("reasons")
        and receipt.get("source_bundle_sha256") == bundle_hash
    )
    stages["source"] = _stage(
        "PROVEN" if source_ok else "NO_EVIDENCE",
        "CAUSAL_SOURCE_BUNDLE_PROVEN" if source_ok else "SOURCE_BUNDLE_IDENTITY_NOT_PROVEN",
        source_request_id=request.get("request_id"), source_bundle_sha256=bundle_hash,
    )

    stages["heating"] = _heating_stage(receipt, generation, weather_decisions)

    reached_ok = (
        source_ok and request.get("request_id") == receipt.get("source_request_id")
        and request.get("new_max_native") == receipt.get("reached_value")
        and str(request.get("station") or "").upper() == str(receipt.get("station") or "").upper()
        and request.get("local_date") == receipt.get("market_date")
    )
    transition_event_id = str(request.get("transition_event_id") or "")
    interval_identity = (
        request.get("transition_identity_schema_version")
        == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
    )
    transition_identity_ok = (
        not transition_event_id
        or (
            transition_event_id == str(request.get("request_id") or "")
            and transition_event_id == str(receipt.get("transition_event_id") or "")
            and request.get("source_event_id") == receipt.get("source_event_id")
            and (
                (
                    bucket_identity_matches(request.get("reached_bucket"), _mapping(_mapping(event.get("ladder_roles")).get("current_yes")))
                    and bucket_identity_matches(request.get("target_bucket"), role)
                )
                if interval_identity else
                (
                    _finite(request.get("reached_temperature"))
                    == _finite(request.get("new_max_native"))
                    and _finite(request.get("target_temperature"))
                    == (_finite(request.get("new_max_native")) or 0.0) + 1.0
                )
            )
        )
    )
    reached_ok = reached_ok and transition_identity_ok
    stages["reached"] = _stage(
        "PROVEN" if reached_ok else "NO_EVIDENCE",
        "REACHED_IDENTITY_PROVEN" if reached_ok else "REACHED_IDENTITY_MISMATCH",
        reached_event_id=request.get("request_id"), reached_value=request.get("new_max_native"),
    )

    pnext_ok = (
        receipt.get("status") == "SCORED"
        and receipt.get("probability_output_count") == 2
        and receipt.get("same_immutable_snapshot") is True
        and set(receipt.get("model_roles") or []) == {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}
    )
    stages["p_next"] = _stage(
        "PROVEN" if pnext_ok else "NO_EVIDENCE",
        "PAIRED_PNEXT_OUTPUTS_PROVEN" if pnext_ok else "PAIRED_PNEXT_OUTPUTS_NOT_PROVEN",
        probability_output_ids=[row.get("probability_output_id") for row in receipt.get("probability_outputs") or []],
    )

    exact_adjacent = exact_next_matches_request(request, exact_next)
    exact_ok = (
        reached_ok and role.get("present") is True and role.get("side") == "YES"
        and exact_adjacent
        and str(role.get("capture_generation_id") or "") == generation
        and str(role.get("token_id") or "") == str(exact_next.get("token_id") or "")
        and str(role.get("bucket_label") or "") == str(exact_next.get("bucket_label") or "")
    )
    decision_clock = _time(receipt.get("decision_at_utc"))
    causal_clocks = [
        _time(request.get("observed_at_utc")),
        _time(request.get("captured_at_utc")),
        _time(_mapping(event).get("captured_at_utc")),
        _time(role.get("received_at_utc")),
        _time(role.get("captured_at_utc")),
    ]
    exact_clock_ok = bool(
        decision_clock is not None
        and all(clock is None or clock <= decision_clock for clock in causal_clocks)
        and all(
            _time(output.get("decision_at_utc")) == decision_clock
            for output in receipt.get("probability_outputs") or []
        )
    )
    exact_ok = exact_ok and exact_clock_ok
    exact_reason = (
        "EXACT_NEXT_IDENTITY_PROVEN" if exact_ok else
        "CAUSAL_DECISION_CLOCK_INVALID" if reached_ok and not exact_clock_ok else
        "EXACT_NEXT_MARKET_MISSING" if reached_ok and not exact_adjacent else
        "EXACT_NEXT_IDENTITY_NOT_PROVEN"
    )
    reached_number = _finite(request.get("new_max_native"))
    stages["exact_next"] = _stage(
        "PROVEN" if exact_ok else "NO_EVIDENCE", exact_reason,
        token_id=role.get("token_id"), bucket_label=role.get("bucket_label"),
        reached_value=request.get("new_max_native"),
        expected_next_value=reached_number + 1.0 if reached_number is not None else None,
        transition_identity_schema_version=request.get(
            "transition_identity_schema_version"
        ),
        reached_bucket=request.get("reached_bucket"),
        target_bucket=request.get("target_bucket"),
        capture_generation_id=generation, book_hash=role.get("book_hash"),
        price_used_for_selection=False,
        decision_at_utc=receipt.get("decision_at_utc"),
        causal_clocks_not_after_decision=exact_clock_ok,
    )
    stages["book"] = _book_stage(role, generation) if exact_ok else _stage(
        "NO_EVIDENCE", "BOOK_EXACT_NEXT_NOT_PROVEN"
    )
    stages["execution"] = _execution_stage(role, stages["book"])
    stages["fee"] = _fee_stage(role, stages["execution"], execution_contract)
    stages["value"] = _value_stage(
        receipt, registry, stages["execution"], stages["fee"], role, value_policy,
    )
    cold_start_outputs = [
        dict(row) for row in receipt.get("cold_start_probability_outputs") or []
        if isinstance(row, Mapping)
    ]
    cold_start_ok = (
        receipt.get("cold_start_status") == "RESEARCH_ESTIMATE_AVAILABLE"
        and len(cold_start_outputs) == 2
        and {row.get("model_role") for row in cold_start_outputs} == {
            "FULL_CONTROL_COLD_START_RESEARCH",
            "SIMPLIFIED_SHADOW_COLD_START_RESEARCH",
        }
        and all(
            row.get("status") == "SHADOW_COLD_START_RESEARCH_ONLY"
            and _mapping(row.get("safety")).get("decision_influence") is False
            and _mapping(row.get("safety")).get("paper_entry_allowed") is False
            for row in cold_start_outputs
        )
    )
    stages["cold_start_research"] = _stage(
        "PROVEN" if cold_start_ok else "NOT_APPLICABLE",
        (
            "COLD_START_RESEARCH_ESTIMATES_VISIBLE"
            if cold_start_ok else "STRICT_MODEL_OR_NO_COLD_START_ESTIMATE"
        ),
        probability_outputs=cold_start_outputs,
        economic_action="NONE",
    )
    stages["candidate_journal"] = _stage(
        "PROVEN", "VISIBLE_CANARY_CARD_CREATED",
        shadow_observation_id=receipt.get("shadow_observation_id"),
    )
    stages["operator_card"] = _stage(
        "PROVEN", "READ_ONLY_OPERATOR_CARD_CREATED",
        station=receipt.get("station"), market_date=receipt.get("market_date"),
    )
    failed = [name for name in REQUIRED_CANARY1_STAGES if stages[name]["status"] != "PROVEN"]
    card_id = _digest({
        "source_bundle_sha256": bundle_hash,
        "shadow_observation_id": receipt.get("shadow_observation_id"),
        "schema": CARD_SCHEMA,
    })
    source_observed_at = request.get("observed_at_utc")
    source_first_seen_at = request.get("source_first_seen_at_utc")
    atomic_book_at = role.get("captured_at_utc")
    decision_at = receipt.get("decision_at_utc")
    exact_stages = _mapping(bundle.get("causal_stage_timing"))
    causal_timing = {
        "source_observed_at_utc": source_observed_at,
        "source_first_seen_at_utc": source_first_seen_at,
        "request_captured_at_utc": request.get("captured_at_utc"),
        "atomic_book_at_utc": atomic_book_at,
        "transition_decision_at_utc": decision_at,
        "request_created_at_utc": exact_stages.get("request_created_at_utc"),
        "exact_event_resolved_at_utc": exact_stages.get("exact_event_resolved_at_utc"),
        "exact_token_resolved_at_utc": exact_stages.get("exact_token_resolved_at_utc"),
        "exact_book_fetch_completed_at_utc": exact_stages.get(
            "exact_book_fetch_completed_at_utc"
        ),
        "exact_event_slug": exact_stages.get("exact_event_slug"),
        "exact_token_id": exact_stages.get("exact_token_id"),
        "book_snapshot_sha256": exact_stages.get("book_snapshot_sha256"),
        "resolution_granularity": exact_stages.get("resolution_granularity"),
        "source_first_seen_to_request_seconds": _elapsed_seconds(
            source_first_seen_at, exact_stages.get("request_created_at_utc"),
        ),
        "request_to_exact_event_seconds": _elapsed_seconds(
            exact_stages.get("request_created_at_utc"),
            exact_stages.get("exact_event_resolved_at_utc"),
        ),
        "exact_event_to_exact_token_seconds": _elapsed_seconds(
            exact_stages.get("exact_event_resolved_at_utc"),
            exact_stages.get("exact_token_resolved_at_utc"),
        ),
        "exact_token_to_book_seconds": _elapsed_seconds(
            exact_stages.get("exact_token_resolved_at_utc"),
            exact_stages.get("exact_book_fetch_completed_at_utc"),
        ),
        "source_observation_to_book_seconds": _elapsed_seconds(
            source_observed_at, atomic_book_at,
        ),
        "source_first_seen_to_book_seconds": _elapsed_seconds(
            source_first_seen_at, atomic_book_at,
        ),
        "source_observation_to_decision_seconds": _elapsed_seconds(
            source_observed_at, decision_at,
        ),
        "source_first_seen_to_decision_seconds": _elapsed_seconds(
            source_first_seen_at, decision_at,
        ),
        "latency_sla_seconds": 300,
    }
    measured = causal_timing["source_first_seen_to_decision_seconds"]
    causal_timing["latency_sla_status"] = (
        "PROVEN" if measured is not None and measured <= 300
        else "BROKEN" if measured is not None
        else "NO_EVIDENCE"
    )
    return {
        "schema_version": CARD_SCHEMA,
        "canary_card_id": card_id,
        "station": receipt.get("station"),
        "market_date": receipt.get("market_date"),
        "source_request_id": receipt.get("source_request_id"),
        "transition_event_id": request.get("transition_event_id"),
        "source_event_id": request.get("source_event_id"),
        "reached_temperature": request.get("new_max_native"),
        "target_temperature": request.get("target_temperature"),
        "fahrenheit_interval_route_boundary_id": request.get(
            "fahrenheit_interval_route_boundary_id"
        ),
        "transition_identity_schema_version": request.get(
            "transition_identity_schema_version"
        ),
        "reached_bucket": request.get("reached_bucket"),
        "target_bucket": request.get("target_bucket"),
        "generation_id": generation,
        "token_id": role.get("token_id"),
        "book_hash": role.get("book_hash"),
        "shadow_observation_id": receipt.get("shadow_observation_id"),
        "causal_timing": causal_timing,
        "cold_start_research_available": cold_start_ok,
        "status": "PROVEN" if not failed else "PARTIAL",
        "delivery_status": (
            "READY_FOR_TRANSITION_DECISION" if not failed else "NO_EVIDENCE"
        ),
        "reason_code": "CANARY1_ALL_STAGES_PROVEN" if not failed else f"CANARY1_STAGE_NOT_PROVEN:{failed[0]}",
        "failed_stages": failed,
        "stages": stages,
        "economic_action": "NONE",
        "safety": dict(SAFETY),
    }


def build_activation_readiness(
    observer: Mapping[str, Any], outcomes: Mapping[str, Any],
    registry: Mapping[str, Any], contract: Mapping[str, Any],
    canary1_cards: Iterable[Mapping[str, Any]] = (),
    canary2_receipt: Mapping[str, Any] | None = None,
    value_policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate prerequisites without authorizing or performing activation."""
    cards = [dict(card) for card in canary1_cards]
    current_cycle_accounted = (
        int(observer.get("source_bundle_count") or 0)
        == int(observer.get("preidentified_duplicate_receipt_count") or 0)
        + int(observer.get("new_receipt_count") or 0)
    )
    paired = int(observer.get("paired_scored_count") or 0)
    outputs = int(observer.get("probability_output_count") or 0)
    models = registry.get("models") if isinstance(registry.get("models"), list) else []
    pnext_versioned = (
        {row.get("role") for row in models} == {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}
        and all(
            row.get("model_version")
            and _mapping(row.get("calibration")).get("calibration_version")
            for row in models
        )
    )
    independent = int(outcomes.get("independent_station_day_count") or 0)
    canary1_proven = any(card.get("status") == "PROVEN" for card in cards)
    canary2 = _mapping(canary2_receipt)
    canary2_proven = (
        canary2.get("schema_version") == "transition_v2_canary2_receipt_v1"
        and canary2.get("status") == "PROVEN"
        and canary2.get("economic_action") == "ISOLATED_PAPER_ONLY"
    )
    policy = _mapping(value_policy)
    policy_error = _value_policy_reason(policy)
    comparison = _mapping(registry.get("comparison_contract"))
    value_policy_frozen = (
        policy_error is None
        and comparison.get("thresholds_defined") is True
        and comparison.get("value_policy_contract_id") == policy.get("contract_id")
    )
    gates = {
        "no_silent_candidate_loss_current_cycle": _stage(
            "PROVEN" if current_cycle_accounted else "CONTRADICTED",
            "CURRENT_CYCLE_ALL_BUNDLES_ACCOUNTED" if current_cycle_accounted else "CURRENT_CYCLE_BUNDLE_LOSS_DETECTED",
        ),
        "causal_generation_intact": _stage(
            "PROVEN" if paired > 0 and outputs == paired * 2 else "CONTRADICTED",
            "PAIRED_GENERATION_OUTPUT_COUNT_PROVEN" if paired > 0 and outputs == paired * 2 else "PAIRED_GENERATION_OUTPUT_COUNT_MISMATCH",
            paired_scored_count=paired, probability_output_count=outputs,
        ),
        "p_next_versioned": _stage(
            "PROVEN" if pnext_versioned else "NO_EVIDENCE",
            "BOTH_PNEXT_MODELS_VERSIONED" if pnext_versioned else "PNEXT_VERSIONING_INCOMPLETE",
        ),
        "minimum_independent_outcomes": _stage(
            "PROVEN" if independent >= 20 else "WAITING",
            "MINIMUM_20_INDEPENDENT_OUTCOMES_REACHED" if independent >= 20 else "WAITING_FOR_20_INDEPENDENT_OUTCOMES",
            current=independent, required=20,
        ),
        "canary1": _stage(
            "PROVEN" if canary1_proven else ("PARTIAL" if cards else "NO_EVIDENCE"),
            "CANARY1_PROVEN" if canary1_proven else ("CANARY1_INCOMPLETE" if cards else "CANARY1_MISSING"),
            card_count=len(cards),
        ),
        "canary2": _stage(
            "PROVEN" if canary2_proven else "NO_EVIDENCE",
            "CANARY2_PROVEN" if canary2_proven else "CANARY2_MISSING",
        ),
        "value_policy_frozen": _stage(
            "PROVEN" if value_policy_frozen else "NO_EVIDENCE",
            "VALUE_POLICY_FROZEN" if value_policy_frozen else (
                policy_error or "VALUE_POLICY_REGISTRY_MISMATCH"
            ),
            value_policy_contract_id=policy.get("contract_id"),
        ),
        "single_owner_lifecycle": _stage(
            "PROVEN" if canary2_proven else "NO_EVIDENCE",
            "CANARY2_SINGLE_OWNER_PROVEN" if canary2_proven else "TRANSITION_V2_OWNER_NOT_EXERCISED",
        ),
        "paper_lifecycle_tp_replacement_closeout": _stage(
            "PROVEN" if canary2_proven else "NO_EVIDENCE",
            "CANARY2_LIFECYCLE_PROVEN" if canary2_proven else "TRANSITION_V2_LIFECYCLE_NOT_EXERCISED",
        ),
        "early_forecast_disabled": _stage(
            "PROVEN" if all(_mapping(contract.get("early_forecast_value")).get(field) is False for field in (
                "economic_entry", "owner_creation", "position_creation",
            )) else "CONTRADICTED",
            "EARLY_FORECAST_DISABLED_BY_CONTRACT",
        ),
        "legacy_preservation_declared": _stage(
            "PROVEN" if (
                _mapping(contract.get("legacy")).get("positions_rewritten") is False
                and _mapping(contract.get("legacy")).get("pnl_rewritten") is False
            ) else "CONTRADICTED",
            "LEGACY_REWRITE_FORBIDDEN_BY_CONTRACT",
        ),
    }
    blocking = [name for name, gate in gates.items() if gate["status"] != "PROVEN"]
    return {
        "schema_version": READINESS_SCHEMA,
        "status": "READY_FOR_ACTIVATION_REVIEW" if not blocking else "BLOCKED",
        "reason_code": "ALL_PREREQUISITES_PROVEN" if not blocking else f"PREREQUISITE_NOT_PROVEN:{blocking[0]}",
        "blocking_gates": blocking,
        "gates": gates,
        "observer_snapshot": {
            "journal_receipt_count": observer.get("journal_receipt_count"),
            "paired_scored_count": paired,
            "probability_output_count": outputs,
        },
        "outcome_snapshot": {
            "labelled_transition_count": outcomes.get("labelled_transition_count"),
            "independent_station_day_count": independent,
            "waiting_official_outcome_count": outcomes.get("waiting_official_outcome_count"),
        },
        "prerequisites_satisfied": not blocking,
        "activation_allowed_by_this_report": False,
        "safety": dict(SAFETY),
    }
