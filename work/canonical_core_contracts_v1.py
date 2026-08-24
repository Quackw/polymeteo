#!/usr/bin/env python3
"""Strict read-only adapters over the frozen canonical paper artifacts."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

REGISTRY_SCHEMA = "canonical_core_contract_registry_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "adapter_only": True,
    "state_rewrite": False,
    "live_changed": False,
    "orders_sent": False,
    "risk_changed": False,
    "telegram_sent": False,
}


class CoreContractError(ValueError):
    pass


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except (TypeError, ValueError):
        return None


def load_registry(path: Path) -> tuple[dict[str, Any], str]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if value.get("schema_version") != REGISTRY_SCHEMA:
        raise CoreContractError("canonical core registry identity mismatch")
    if value.get("safety") != SAFETY:
        raise CoreContractError("canonical core adapter safety mismatch")
    frozen = value.get("frozen_invariants") or {}
    if any(frozen.get(key) is not False for key in (
        "heating_formula_changed", "remaining_heat_changed", "exact_next_selector_changed",
        "bucket_selection_changed", "price_filter_added", "probability_filter_added",
        "sizing_changed", "tp_changed", "owner_changed", "input_state_rewrite_allowed",
    )):
        raise CoreContractError("canonical core frozen invariant changed")
    selector = (value.get("contracts") or {}).get("selector") or {}
    if selector.get("price_used_for_selection") is not False or selector.get("adapter_may_reselect_bucket") is not False:
        raise CoreContractError("selector adapter boundary changed")
    return value, digest(value)


def market_event_id(row: Mapping[str, Any]) -> str:
    return "|".join((str(row.get("station") or "").upper(), str(row.get("local_date") or ""), str(row.get("event_slug") or "")))


def economic_owner_id(row: Mapping[str, Any]) -> str:
    return "|".join((str(row.get("station") or "").upper(), str(row.get("local_date") or "")))


def _require_identity(card: Mapping[str, Any]) -> None:
    if any(not card.get(key) for key in ("station", "local_date", "event_slug", "token_id")):
        raise CoreContractError("canonical card identity incomplete")
    if card.get("side") not in {"YES", "NO"}:
        raise CoreContractError("canonical card side invalid")


def _policy(card: Mapping[str, Any]) -> tuple[str, Mapping[str, Any]]:
    policies = card.get("execution_policies") or {}
    if not isinstance(policies, Mapping) or len(policies) != 1:
        raise CoreContractError("canonical card must expose exactly one execution policy")
    name = next(iter(policies))
    value = policies[name]
    if not isinstance(value, Mapping):
        raise CoreContractError("canonical execution policy invalid")
    return str(name), value


def adapt_source(card: Mapping[str, Any]) -> dict[str, Any]:
    _require_identity(card)
    selection = card.get("selection") or {}
    observed, received = selection.get("weather_observed_at_utc"), selection.get("source_received_at_utc")
    generation = selection.get("capture_generation_id")
    if parse_time(observed) is None or not generation:
        raise CoreContractError("source observation or generation missing")
    if received is not None and parse_time(received) is None:
        raise CoreContractError("source received timestamp invalid")
    return {
        "schema_version": "canonical_source_contract_v1",
        "market_event_id": market_event_id(card),
        "station": str(card["station"]).upper(), "local_date": card["local_date"], "event_slug": card["event_slug"],
        "observed_at_utc": observed, "received_at_utc": received,
        "chronology_status": "COMPLETE" if received is not None else "PARTIAL_MISSING_RECEIVED_AT",
        "signal_generation_id": generation, "source_strategy_id": card.get("strategy_id"),
        "source_contract_version": card.get("source_contract_version"), "safety": dict(SAFETY),
    }


def adapt_authority(card: Mapping[str, Any]) -> dict[str, Any]:
    _require_identity(card)
    authority = (card.get("selection") or {}).get("source_authority_receipt") or {}
    basis = authority.get("basis") or authority.get("source_role")
    complete = all(value is not None for value in (
        authority.get("capture_generation_id"), authority.get("authorized_max_c"), basis,
    ))
    status = "CONFIRMED" if complete and authority.get("audit_verdict") in {"GREEN", "PROVEN"} else "WAITING"
    if complete:
        expected = (str(card["station"]).upper(), str(card["local_date"]), str(card["event_slug"]))
        actual = (str(authority.get("station") or "").upper(), str(authority.get("local_date") or ""), str(authority.get("event_slug") or ""))
        if actual != expected:
            raise CoreContractError("authority station/date/event mismatch")
    return {
        "schema_version": "canonical_authority_contract_v1", "market_event_id": market_event_id(card),
        "station": str(card["station"]).upper(), "local_date": card["local_date"], "event_slug": card["event_slug"],
        "status": status, "authority_generation_id": authority.get("capture_generation_id"),
        "authorized_maximum_c": authority.get("authorized_max_c"), "basis": basis,
        "unit": authority.get("unit"), "source_role": authority.get("source_role"),
        "new_positive_paper_entry_allowed": authority.get("new_positive_paper_entry_allowed"),
        "safety": dict(SAFETY),
    }


def adapt_heating(card: Mapping[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    crossing = (card.get("proposal_evidence") or {}).get("crossing_assessment") or {}
    remaining = crossing.get("remaining_gain") or {}
    if not crossing.get("status") or crossing.get("observed_max_c") is None or not crossing.get("heating_verdict"):
        raise CoreContractError("heating assessment incomplete")
    observed = source.get("observed_at_utc")
    remaining_observed = remaining.get("source_observed_at_utc")
    if remaining_observed and parse_time(remaining_observed) is None:
        raise CoreContractError("heating remaining-heat source timestamp invalid")
    return {
        "schema_version": "canonical_heating_contract_v1", "market_event_id": source["market_event_id"],
        "station": source["station"], "local_date": source["local_date"], "observed_at_utc": observed,
        "running_maximum_c": crossing.get("observed_max_c"), "heating_verdict": crossing.get("heating_verdict"),
        "crossing_status": crossing.get("status"),
        "current_bucket_interval_c": deepcopy(crossing.get("current_bucket_interval_c")),
        "next_bucket_interval_c": deepcopy(crossing.get("next_bucket_interval_c")),
        "distance_to_next_boundary_c": crossing.get("exact_boundary_distance_c"),
        "remaining_heat": {
            "status": remaining.get("status"), "low_c": remaining.get("low_c"),
            "median_c": remaining.get("median_c"), "high_c": remaining.get("high_c"),
            "source_observed_at_utc": remaining_observed, "computed_at_utc": remaining.get("computed_at_utc"),
        },
        "local_day_phase": remaining.get("phase_band"), "evidence_reasons": list(crossing.get("reasons") or []),
        "safety": dict(SAFETY),
    }


def adapt_selector(card: Mapping[str, Any], heating: Mapping[str, Any]) -> dict[str, Any]:
    """Copy the already frozen selection; never calculate or choose another bucket."""
    target_interval = deepcopy(card.get("target_bucket_interval_c") or {})
    if not target_interval or not heating.get("next_bucket_interval_c"):
        raise CoreContractError("frozen selected/next bucket interval missing")
    if target_interval != heating.get("next_bucket_interval_c"):
        raise CoreContractError("selected bucket does not match frozen heating next interval")
    selection = card.get("selection") or {}
    return {
        "schema_version": "canonical_selector_contract_v1", "market_event_id": heating["market_event_id"],
        "input_heating_sha256": digest(heating), "selected_bucket": card.get("target_bucket_label"),
        "selected_bucket_interval_c": target_interval, "target_token": card.get("token_id"),
        "side": card.get("side"), "selection_reason": list(heating.get("evidence_reasons") or []),
        "weather_evidence": {
            "observed_at_utc": heating.get("observed_at_utc"), "running_maximum_c": heating.get("running_maximum_c"),
            "heating_verdict": heating.get("heating_verdict"), "remaining_heat": deepcopy(heating.get("remaining_heat")),
        },
        "status": heating.get("crossing_status"), "proposal_class": selection.get("proposal_class"),
        "formula_version": selection.get("formula_version"), "price_used_for_selection": False,
        "selection_mode": "COPIED_FROM_FROZEN_CANONICAL_CARD", "safety": dict(SAFETY),
    }


def adapt_proposal(card: Mapping[str, Any], selector: Mapping[str, Any], authority: Mapping[str, Any]) -> dict[str, Any]:
    policy_name, policy = _policy(card)
    selection = card.get("selection") or {}
    proposal_id = str(card.get("lifecycle_id") or digest({"card": card.get("token_id"), "generation": selection.get("capture_generation_id")}))
    if selector.get("target_token") != card.get("token_id"):
        raise CoreContractError("proposal target differs from frozen selector result")
    return {
        "schema_version": "canonical_proposal_contract_v1", "market_event_id": market_event_id(card),
        "economic_owner_id": economic_owner_id(card), "proposal_id": proposal_id,
        "proposal_class": selection.get("proposal_class"), "target_token": card.get("token_id"),
        "side": card.get("side"), "selected_bucket": selector.get("selected_bucket"),
        "status": policy.get("status") or "OBSERVATION_ONLY", "selected_at_utc": selection.get("selected_at_utc"),
        "signal_generation_id": selection.get("capture_generation_id"),
        "authority_generation_id": authority.get("authority_generation_id"),
        "execution_policy": policy_name, "price_used_for_selection": False, "safety": dict(SAFETY),
    }


def _owner_receipt(owner: Mapping[str, Any], card: Mapping[str, Any]) -> Mapping[str, Any] | None:
    for row in (owner.get("receipts") or {}).values():
        if not isinstance(row, Mapping):
            continue
        if (str(row.get("station") or "").upper(), str(row.get("local_date") or ""), str(row.get("event_slug") or ""), str(row.get("token_id") or "")) == (
            str(card.get("station") or "").upper(), str(card.get("local_date") or ""), str(card.get("event_slug") or ""), str(card.get("token_id") or "")):
            return row
    return None


def adapt_execution(card: Mapping[str, Any], owner: Mapping[str, Any]) -> dict[str, Any]:
    _, policy = _policy(card); proposed_entry = policy.get("entry") or {}
    receipt = _owner_receipt(owner, card) or {}; entry = receipt.get("entry") or proposed_entry
    return {
        "schema_version": "canonical_execution_contract_v1", "proposal_id": card.get("lifecycle_id"),
        "target_token": card.get("token_id"), "side": card.get("side"),
        "quote_timestamp_utc": entry.get("quote_captured_at_utc"),
        "book_generation_id": entry.get("capture_generation_id") or proposed_entry.get("capture_generation_id"),
        "book_hash": entry.get("book_hash") or proposed_entry.get("book_hash"),
        "minimum_shares": entry.get("order_min_size") or proposed_entry.get("order_min_size"),
        "top_asks": deepcopy(entry.get("asks_top") or proposed_entry.get("asks_top") or []),
        "top_bids": deepcopy(entry.get("bids_top") or proposed_entry.get("bids_top") or []),
        "entry": {
            "status": receipt.get("decision") or policy.get("status"), "at_utc": entry.get("at_utc"),
            "shares": entry.get("shares"), "average_ask_vwap": entry.get("average_price"),
            "fee_usd": entry.get("fee_usd"), "total_paper_cost_usd": entry.get("total_cost_usd"),
        },
        "selection_fields_present": False, "safety": dict(SAFETY),
    }


def adapt_position(card: Mapping[str, Any], owner: Mapping[str, Any]) -> dict[str, Any] | None:
    position = (owner.get("positions") or {}).get(economic_owner_id(card))
    if not isinstance(position, Mapping) or str(position.get("token_id") or "") != str(card.get("token_id") or ""):
        return None
    return {
        "schema_version": "canonical_position_contract_v1", "economic_owner_id": economic_owner_id(card),
        "status": position.get("status"), "target_token": position.get("token_id"), "side": position.get("side"),
        "entry": {"at_utc": position.get("entry_at_utc"), "shares": position.get("entry_shares"),
                  "total_paper_cost_usd": position.get("entry_total_cost_usd")},
        "remaining_shares": position.get("remaining_shares"), "tranches": deepcopy(position.get("tranches") or {}),
        "realized_paper_tp_usd": position.get("realized_paper_tp_usd"),
        "official_settlement": deepcopy(position.get("official_settlement")), "safety": dict(SAFETY),
    }


def adapt_evidence(card: Mapping[str, Any], edge: Mapping[str, Any]) -> dict[str, Any] | None:
    matches = []
    for row in ((edge.get("forward_receipts") or []) + (edge.get("historical_diagnostics") or [])):
        identity = row.get("identity") or {}
        if (str(identity.get("station") or "").upper(), str(identity.get("local_date") or ""), str(identity.get("event_slug") or ""), str(identity.get("target_token_id") or "")) == (
            str(card.get("station") or "").upper(), str(card.get("local_date") or ""), str(card.get("event_slug") or ""), str(card.get("token_id") or "")):
            matches.append(row)
    if not matches:
        return None
    row = matches[-1]
    return {
        "schema_version": "canonical_evidence_contract_v1", "market_event_id": market_event_id(card),
        "receipt_id": row.get("receipt_id"), "cohort_type": row.get("cohort_type"),
        "status": (row.get("decision") or {}).get("status"),
        "eligible_for_profit_proof": row.get("eligible_for_profit_proof"),
        "outcome": deepcopy(row.get("outcome") or {}), "safety": dict(SAFETY),
    }


def validate_bundle(bundle: Mapping[str, Any], registry: Mapping[str, Any]) -> None:
    contracts = registry.get("contracts") or {}
    for name in ("source", "authority", "heating", "selector", "proposal", "execution"):
        value = bundle.get(name)
        if not isinstance(value, Mapping):
            raise CoreContractError(f"{name} contract missing")
        expected_schema = (contracts.get(name) or {}).get("schema_version")
        if value.get("schema_version") != expected_schema:
            raise CoreContractError(f"{name} contract version mismatch")
        missing = [key for key in (contracts.get(name) or {}).get("required", (contracts.get(name) or {}).get("required_output", [])) if key not in value]
        if missing:
            raise CoreContractError(f"{name} required fields missing: {missing}")
        if value.get("safety") != SAFETY:
            raise CoreContractError(f"{name} safety mismatch")
    event_ids = {bundle[name].get("market_event_id") for name in ("source", "authority", "heating", "selector", "proposal")}
    if len(event_ids) != 1:
        raise CoreContractError("canonical market event lineage mismatch")
    if bundle["selector"].get("price_used_for_selection") is not False or bundle["proposal"].get("price_used_for_selection") is not False:
        raise CoreContractError("price leaked into canonical selection")
    if bundle["selector"].get("target_token") != bundle["proposal"].get("target_token") or bundle["proposal"].get("target_token") != bundle["execution"].get("target_token"):
        raise CoreContractError("selector/proposal/execution target lineage mismatch")
    if bundle["execution"].get("selection_fields_present") is not False:
        raise CoreContractError("execution may not select a bucket")
    for optional in ("position", "evidence"):
        value = bundle.get(optional)
        if value is not None:
            expected = (contracts.get(optional) or {}).get("schema_version")
            required = (contracts.get(optional) or {}).get("required", [])
            missing = [key for key in required if key not in value]
            if value.get("schema_version") != expected or value.get("safety") != SAFETY or missing:
                raise CoreContractError(f"{optional} contract mismatch")


def adapt_bundle(
    card: Mapping[str, Any],
    owner: Mapping[str, Any],
    edge: Mapping[str, Any],
    registry: Mapping[str, Any],
    *,
    verify_input_immutability: bool = True,
) -> dict[str, Any]:
    before = digest({"card": card, "owner": owner, "edge": edge}) if verify_input_immutability else None
    source = adapt_source(card); authority = adapt_authority(card); heating = adapt_heating(card, source)
    selector = adapt_selector(card, heating); proposal = adapt_proposal(card, selector, authority)
    bundle = {
        "bundle_schema_version": "canonical_contract_bundle_v1", "source": source, "authority": authority,
        "heating": heating, "selector": selector, "proposal": proposal,
        "execution": adapt_execution(card, owner), "position": adapt_position(card, owner),
        "evidence": adapt_evidence(card, edge), "safety": dict(SAFETY),
    }
    validate_bundle(bundle, registry)
    if verify_input_immutability:
        after = digest({"card": card, "owner": owner, "edge": edge})
        if before != after:
            raise CoreContractError("adapter mutated canonical input")
    return bundle
