"""Technical retry state for paper-only owner replacement evidence.

This module changes no weather, bucket, price, sizing, or entry policy.  It only
prevents a causally valid replacement proposal from disappearing permanently
when the incumbent exit book is temporarily missing, stale, or too shallow.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any


WAITING_OWNER_REPLACEMENT = "WAITING_OWNER_REPLACEMENT"
RETRYABLE_DECISIONS = frozenset({"WAITING_OWNER_ENTRY", WAITING_OWNER_REPLACEMENT})


def should_process_existing(decision: Any) -> bool:
    """Return true only for lifecycle states that explicitly await new evidence."""
    return str(decision or "") in RETRYABLE_DECISIONS


def mark_replacement_wait(row: dict[str, Any], reason: str, *, reference: datetime) -> None:
    """Make a replacement visible and retryable without accepting an economic action."""
    row["decision"] = WAITING_OWNER_REPLACEMENT
    row["reason"] = reason
    row["replacement_wait_attempts"] = int(row.get("replacement_wait_attempts") or 0) + 1
    row["replacement_last_checked_at_utc"] = reference.isoformat()


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and result not in {float("inf"), float("-inf")} else None


def replacement_attempt_id(active: dict[str, Any], proposal: dict[str, Any]) -> str:
    """Return a stable identity without granting the proposal economic authority."""
    identity = {
        "economic_event_id": proposal.get("economic_event_id"),
        "old_receipt_id": active.get("active_receipt_id"),
        "old_token_id": active.get("token_id"),
        "new_receipt_id": proposal.get("receipt_id"),
        "new_token_id": proposal.get("token_id"),
        "signal_generation_id": proposal.get("proposal_capture_generation_id"),
    }
    payload = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def book_integrity(quote: dict[str, Any] | None, *, expected_token: str,
                   reference: datetime) -> dict[str, Any]:
    """Describe book integrity. This diagnostic never permits or blocks a fill."""
    if not quote:
        return {"status": "BOOK_MISSING", "valid_execution_evidence": False}
    errors: list[str] = []
    token = str(quote.get("token_id") or "")
    generation = str(quote.get("capture_generation_id") or "")
    captured = _time(quote.get("captured_at_utc"))
    bid, ask = _number(quote.get("best_bid")), _number(quote.get("best_ask"))
    if not token or token != str(expected_token or ""):
        errors.append("TOKEN_MISMATCH")
    if not generation or not quote.get("book_hash"):
        errors.append("GENERATION_OR_HASH_MISSING")
    if captured is None:
        errors.append("BOOK_TIME_MISSING")
    elif captured > reference:
        errors.append("BOOK_FROM_FUTURE")
    if bid is not None and not 0 <= bid <= 1:
        errors.append("BEST_BID_OUT_OF_RANGE")
    if ask is not None and not 0 <= ask <= 1:
        errors.append("BEST_ASK_OUT_OF_RANGE")
    if bid is not None and ask is not None and bid > ask + 1e-12:
        errors.append("CROSSED_BOOK")
    for field, reverse in (("bids_top", True), ("asks_top", False)):
        levels = quote.get(field) or []
        prices: list[float] = []
        for level in levels:
            price, size = _number((level or {}).get("price")), _number((level or {}).get("size"))
            if price is None or size is None or not 0 <= price <= 1 or size < 0:
                errors.append(f"{field.upper()}_INVALID_LEVEL")
                continue
            prices.append(price)
        expected = sorted(prices, reverse=reverse)
        if prices != expected:
            errors.append(f"{field.upper()}_NOT_MONOTONIC")
    status = "PROVEN" if not errors else (
        "INVALID_BOOK_CROSSED" if "CROSSED_BOOK" in errors else "INVALID_BOOK"
    )
    return {
        "status": status,
        "valid_execution_evidence": not errors,
        "errors": sorted(set(errors)),
        "token_id": token or None,
        "capture_generation_id": generation or None,
        "captured_at_utc": captured.isoformat() if captured else None,
        "book_hash": quote.get("book_hash"),
        "best_bid": bid,
        "best_ask": ask,
    }


def causal_clock_diagnostic(proposal: dict[str, Any], *, book: dict[str, Any] | None,
                            reference: datetime) -> dict[str, Any]:
    """Expose incomplete or inverted clocks without changing the owner decision."""
    observed = _time(proposal.get("weather_observed_at_utc"))
    received = _time(proposal.get("source_received_at_utc"))
    proposed = _time(proposal.get("source_proposed_at_utc"))
    selected = _time(proposal.get("selected_at_utc"))
    book_at = _time((book or {}).get("captured_at_utc"))
    errors: list[str] = []
    for name, value in (("OBSERVED", observed), ("RECEIVED", received),
                        ("PROPOSED", proposed), ("SELECTED", selected), ("BOOK", book_at)):
        if value is None:
            errors.append(f"{name}_TIME_MISSING")
        elif value > reference:
            errors.append(f"{name}_TIME_FROM_FUTURE")
    if observed and received and received < observed:
        errors.append("RECEIVED_BEFORE_OBSERVED")
    if observed and book_at and book_at < observed:
        errors.append("BOOK_BEFORE_OBSERVATION")
    if proposed and selected and selected < proposed:
        errors.append("SELECTED_BEFORE_PROPOSAL")
    metrics = {
        "source_transport_lag_seconds": (received - observed).total_seconds() if observed and received else None,
        "observation_to_proposal_seconds": (proposed - observed).total_seconds() if observed and proposed else None,
        "proposal_to_book_seconds": (book_at - proposed).total_seconds() if proposed and book_at else None,
        "observation_to_book_seconds": (book_at - observed).total_seconds() if observed and book_at else None,
    }
    return {
        "status": "PROVEN" if not errors else "CAUSAL_CLOCK_ERROR",
        "decision_influence": False,
        "errors": sorted(set(errors)),
        **metrics,
    }


def atomic_replacement_receipt(active: dict[str, Any], proposal: dict[str, Any],
                               *, old_quote: dict[str, Any] | None,
                               new_quote: dict[str, Any] | None,
                               reference: datetime) -> dict[str, Any]:
    """Build a read-only paired-book receipt for the existing owner retry path."""
    old_book = book_integrity(old_quote, expected_token=str(active.get("token_id") or ""), reference=reference)
    new_book = book_integrity(new_quote, expected_token=str(proposal.get("token_id") or ""), reference=reference)
    generations = {old_book.get("capture_generation_id"), new_book.get("capture_generation_id")}
    generations.discard(None)
    same_generation = len(generations) == 1 and old_book.get("capture_generation_id") is not None
    if old_book["status"] == "BOOK_MISSING":
        status = "OLD_BOOK_MISSING"
    elif new_book["status"] == "BOOK_MISSING":
        status = "NEW_BOOK_MISSING"
    elif not old_book["valid_execution_evidence"] or not new_book["valid_execution_evidence"]:
        status = "INVALID_BOOK"
    elif not same_generation:
        status = "BOOK_GENERATION_MISMATCH"
    else:
        status = "PAIRED_BOOKS_PROVEN"
    return {
        "schema_version": "atomic_replacement_receipt_v1",
        "replacement_attempt_id": replacement_attempt_id(active, proposal),
        "captured_at_utc": reference.isoformat(),
        "economic_event_id": proposal.get("economic_event_id"),
        "old_receipt_id": active.get("active_receipt_id"),
        "old_token_id": active.get("token_id"),
        "new_receipt_id": proposal.get("receipt_id"),
        "new_token_id": proposal.get("token_id"),
        "same_generation": same_generation,
        "status": status,
        "old_book": old_book,
        "new_book": new_book,
        "causal_clock": causal_clock_diagnostic(proposal, book=new_quote, reference=reference),
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "fail_open_for_paper_entry": True,
    }
