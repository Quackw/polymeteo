"""Strict, no-fallback adapter from one atomic bundle to Transition V2.

The adapter never searches a quote journal.  It accepts only the exact book
already frozen in the source bundle and ties it to the Transition receipt by
station, local date, capture generation and token.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Mapping

from core.transition_dataset_v2 import parse_time


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _source_snapshot_time(value: Any) -> str | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    # Polymarket book timestamp is milliseconds since epoch in the current
    # capture contract. Preserve raw value elsewhere and fail if implausible.
    try:
        parsed = datetime.fromtimestamp(number / 1000.0, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return parsed.isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def adapt_atomic_bundle_market(
    bundle: Mapping[str, Any],
    transition_receipt: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    if bundle.get("schema_version") != "station_max_jump_atomic_evidence_bundle_v1":
        return None, "MARKET_ADAPTER_BUNDLE_SCHEMA_INVALID"
    if _mapping(bundle.get("validation")).get("status") != "PROVEN":
        return None, "MARKET_ADAPTER_BUNDLE_NOT_PROVEN"
    request = _mapping(bundle.get("request"))
    passport = _mapping(bundle.get("atomic_probability_passport"))
    events = passport.get("events")
    if not isinstance(events, list) or len(events) != 1:
        return None, "MARKET_ADAPTER_EVENT_MISSING_OR_DUPLICATE"
    event = _mapping(events[0])
    role = _mapping(_mapping(event.get("ladder_roles")).get("higher_step_1_yes"))
    if role.get("present") is not True:
        return None, "CAUSAL_BOOK_PHYSICALLY_MISSING"
    generation = str(passport.get("capture_generation_id") or "")
    if not generation or str(event.get("capture_generation_id") or "") != generation:
        return None, "CAUSAL_BOOK_GENERATION_MISMATCH"
    if str(role.get("capture_generation_id") or "") != generation:
        return None, "CAUSAL_BOOK_GENERATION_MISMATCH"
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    if str(event.get("icao") or "").upper() != station or str(event.get("local_date") or "") != local_date:
        return None, "CAUSAL_BOOK_STATION_DATE_MISMATCH"

    receipt = _mapping(transition_receipt)
    if receipt:
        if str(receipt.get("source_request_id") or "") != str(request.get("request_id") or ""):
            return None, "CAUSAL_BOOK_LINK_ID_LOST"
        if str(receipt.get("source_bundle_sha256") or "") != _sha256(bundle):
            return None, "CAUSAL_BOOK_LINK_ID_LOST"
        if (
            str(receipt.get("station") or "").upper() != station
            or str(receipt.get("market_date") or "") != local_date
        ):
            return None, "CAUSAL_BOOK_STATION_DATE_MISMATCH"
        if str(receipt.get("capture_generation_id") or "") != generation:
            return None, "CAUSAL_BOOK_GENERATION_MISMATCH"
        expected_token = str(_mapping(receipt.get("exact_next")).get("token_id") or "")
        if not expected_token or str(role.get("token_id") or "") != expected_token:
            return None, "CAUSAL_BOOK_TOKEN_MISMATCH"

    requested = parse_time(role.get("request_started_at_utc"))
    received = parse_time(role.get("received_at_utc") or role.get("captured_at_utc"))
    source_snapshot = _source_snapshot_time(role.get("book_timestamp"))
    if received is None or source_snapshot is None:
        return None, "MARKET_ADAPTER_CAUSAL_CLOCKS_MISSING"
    if requested is not None and requested > received:
        return None, "MARKET_ADAPTER_CAUSAL_CLOCKS_INVALID"
    decision = parse_time(receipt.get("decision_at_utc")) if receipt else None
    if decision is not None and received > decision:
        return None, "CAUSAL_BOOK_SNAPSHOT_TOO_LATE"
    book_hash = str(role.get("book_hash") or "")
    if not book_hash:
        return None, "CAUSAL_BOOK_LINK_ID_LOST"
    reached_event_id = str(request.get("request_id") or "")
    bundle_sha256 = _sha256(bundle)
    atomic_capture_id = _sha256({
        "reached_event_id": reached_event_id,
        "capture_generation_id": generation,
        "source_bundle_sha256": bundle_sha256,
    })
    age = None if decision is None else (decision - received).total_seconds()
    return {
        "evidence_role": "ATOMIC_REACHED_CAUSAL_BOOK",
        "station": station,
        "station_local_date": local_date,
        "generation_id": generation,
        "token_id": role.get("token_id"),
        "asset_id": role.get("token_id"),
        "side": role.get("side"),
        "bucket_label": role.get("bucket_label"),
        "condition_id": role.get("condition_id"),
        "book_market": role.get("condition_id"),
        "market_id": role.get("market_slug"),
        "book_requested_at": None if requested is None else requested.isoformat(),
        "market_snapshot_time": source_snapshot,
        "book_received_at": received.isoformat(),
        "causal_attempt": bundle.get("request_attempt_count"),
        "first_valid_causal_result": True,
        "request_attempt_lineage_complete": bundle.get("request_attempt_lineage_complete"),
        "minimum_order_shares": role.get("order_min_size"),
        "minimum_order_notional": None,
        "min_tick": role.get("min_tick"),
        "bids": role.get("bids_top") or [],
        "asks": role.get("asks_top") or [],
        "bid_depth_usd": role.get("bid_depth_usd"),
        "ask_depth_usd": role.get("ask_depth_usd"),
        "raw_book_timestamp": role.get("book_timestamp"),
        "book_hash": book_hash,
        "book_age_at_evaluation_seconds": age,
        "reached_event_id": reached_event_id,
        "atomic_capture_id": atomic_capture_id,
        "transition_evaluation_id": receipt.get("transition_evaluation_id") or receipt.get("shadow_observation_id"),
        "source_bundle_sha256": bundle_sha256,
        "fetch_status": role.get("fetch_status"),
        "economic_action": "NONE",
    }, "ATOMIC_CAUSAL_BOOK_EXACT_MATCH"
