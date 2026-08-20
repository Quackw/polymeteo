"""Technical retry state for paper-only owner replacement evidence.

This module changes no weather, bucket, price, sizing, or entry policy.  It only
prevents a causally valid replacement proposal from disappearing permanently
when the incumbent exit book is temporarily missing, stale, or too shallow.
"""
from __future__ import annotations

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
