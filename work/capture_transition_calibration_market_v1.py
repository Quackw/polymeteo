#!/usr/bin/env python3
"""Capture the first post-decision read-only CLOB book for Transition V1."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_v2 import parse_time
from work.capture_temperature_ladder_books import fetch


SCHEMA = "transition_calibration_post_decision_market_v1"


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def _snapshot_iso(raw: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(raw) / 1000, timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def capture_cycle(
    receipts: list[dict[str, Any]], state: dict[str, Any], *, boundary_at_utc: str,
    timeout: float = 8.0, max_attempts: int = 3,
    max_latency_seconds: float = 300.0,
    fetcher: Callable[[dict[str, Any], float], dict[str, Any]] = fetch,
    now: datetime | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    reference = now or datetime.now(timezone.utc)
    boundary = parse_time(boundary_at_utc)
    if boundary is None:
        raise ValueError("POST_DECISION_MARKET_BOUNDARY_INVALID")
    observations = dict(state.get("observations") or {})
    completed: list[dict[str, Any]] = []
    for receipt in receipts:
        identity = str(receipt.get("shadow_observation_id") or "")
        decision = parse_time(receipt.get("decision_at_utc"))
        if not identity or decision is None or decision < boundary or receipt.get("status") != "SCORED":
            continue
        current = dict(observations.get(identity) or {})
        if current.get("status") in {"PROVEN", "EXPIRED"}:
            continue
        if (reference - decision).total_seconds() > max_latency_seconds:
            current.update({
                "schema_version": SCHEMA, "shadow_observation_id": identity,
                "station": receipt.get("station"), "station_local_date": receipt.get("market_date"),
                "decision_at_utc": decision.isoformat(), "status": "EXPIRED",
                "reason_code": "POST_DECISION_MARKET_LATENCY_WINDOW_EXPIRED",
                "attempts": list(current.get("attempts") or []),
                "economic_action": "NONE",
                "safety": {"shadow_only": True, "economic_authority": False,
                           "decision_influence": False, "orders_sent": False},
            })
            observations[identity] = current
            completed.append(current)
            continue
        attempts = list(current.get("attempts") or [])
        if len(attempts) >= max_attempts:
            current.update(status="EXPIRED", reason_code="POST_DECISION_BOOK_ATTEMPTS_EXHAUSTED")
            observations[identity] = current
            completed.append(current)
            continue
        exact = receipt.get("exact_next") or {}
        target = {
            "icao": receipt.get("station"), "station": receipt.get("station"),
            "local_date": receipt.get("market_date"), "token_id": exact.get("token_id"),
            "side": exact.get("side"), "bucket_label": exact.get("bucket_label"),
            "condition_id": exact.get("condition_id"), "market_id": exact.get("market_id"),
            "capture_generation_id": identity,
        }
        quote = fetcher(target, timeout)
        requested = parse_time(quote.get("request_started_at_utc"))
        received = parse_time(quote.get("received_at_utc"))
        source_snapshot = _snapshot_iso(quote.get("book_timestamp"))
        valid = bool(
            requested and received and source_snapshot
            and requested >= decision and received >= requested
            and quote.get("fetch_status") == "ok"
            and quote.get("bids_top") and quote.get("asks_top")
            and str(quote.get("book_asset_id") or "") == str(exact.get("token_id") or "")
            and str(quote.get("book_market") or "").lower() == str(exact.get("condition_id") or "").lower()
        )
        attempt = {
            "attempt": len(attempts) + 1,
            "request_started_at_utc": quote.get("request_started_at_utc"),
            "book_received_at_utc": quote.get("received_at_utc"),
            "market_snapshot_time": source_snapshot,
            "fetch_status": quote.get("fetch_status"),
            "expected_token_id": exact.get("token_id"),
            "book_asset_id": quote.get("book_asset_id"),
            "expected_condition_id": exact.get("condition_id"),
            "book_market": quote.get("book_market"),
            "valid": valid,
            "error": quote.get("error"),
        }
        attempts.append(attempt)
        current = {
            "schema_version": SCHEMA, "shadow_observation_id": identity,
            "station": receipt.get("station"), "station_local_date": receipt.get("market_date"),
            "decision_at_utc": decision.isoformat(), "target_token_id": exact.get("token_id"),
            "attempts": attempts, "attempt_count": len(attempts),
            "economic_action": "NONE",
            "safety": {"shadow_only": True, "economic_authority": False,
                       "decision_influence": False, "orders_sent": False},
        }
        if valid:
            current.update({
                "status": "PROVEN", "reason_code": "FIRST_POST_DECISION_CAUSAL_BOOK_PROVEN",
                "market_evidence": {
                    "station": receipt.get("station"), "station_local_date": receipt.get("market_date"),
                    "generation_id": identity, "token_id": exact.get("token_id"),
                    "asset_id": quote.get("book_asset_id"),
                    "condition_id": exact.get("condition_id"),
                    "book_market": quote.get("book_market"),
                    "market_id": exact.get("market_id"),
                    "side": exact.get("side"), "bucket_label": exact.get("bucket_label"),
                    "book_requested_at": quote.get("request_started_at_utc"),
                    "market_snapshot_time": source_snapshot,
                    "book_received_at": quote.get("received_at_utc"),
                    "causal_attempt": len(attempts), "first_valid_causal_result": True,
                    "request_attempt_lineage_complete": True,
                    "minimum_order_shares": quote.get("order_min_size"),
                    "minimum_order_notional": None, "min_tick": quote.get("min_tick"),
                    "bids": quote.get("bids_top") or [], "asks": quote.get("asks_top") or [],
                    "raw_book_timestamp": quote.get("book_timestamp"), "book_hash": quote.get("book_hash"),
                    "fetch_status": quote.get("fetch_status"), "economic_action": "NONE",
                },
            })
            completed.append(current)
        else:
            current.update(status="WAITING", reason_code="POST_DECISION_CAUSAL_BOOK_NOT_YET_VALID")
        observations[identity] = current
    return {
        "schema_version": "transition_calibration_post_decision_market_state_v1",
        "updated_at_utc": reference.isoformat(), "activation_boundary_utc": boundary.isoformat(),
        "observations": observations,
        "safety": {"shadow_only": True, "economic_authority": False,
                   "decision_influence": False, "orders_sent": False},
    }, completed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipts", type=Path, required=True)
    parser.add_argument("--boundary", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--max-latency", type=float, default=300.0)
    args = parser.parse_args()
    state = json.loads(args.state.read_text()) if args.state.exists() else {}
    boundary = json.loads(args.boundary.read_text())["boundary_at_utc"]
    updated, completed = capture_cycle(
        _jsonl(args.receipts), state, boundary_at_utc=boundary,
        timeout=args.timeout, max_latency_seconds=args.max_latency,
    )
    _write(args.state, updated)
    if completed:
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        existing = {row.get("shadow_observation_id") for row in _jsonl(args.journal)}
        with args.journal.open("a", encoding="utf-8") as handle:
            for row in completed:
                if row.get("shadow_observation_id") not in existing:
                    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    print(json.dumps({"completed": len(completed), "tracked": len(updated["observations"]),
                      "economic_authority": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
