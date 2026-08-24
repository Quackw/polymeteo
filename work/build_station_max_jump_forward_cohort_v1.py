#!/usr/bin/env python3
"""Score future station-max jump snapshots as an isolated paper cohort.

The producer captures an atomic four-role book immediately after a station-day
maximum advances.  This consumer freezes the real ask-side $1 execution that
was knowable at that time and later joins only an exact official token payout.
It deliberately has no strategy, Telegram, live, order, or risk authority.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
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

from core.degree_transition_shadow_contract import taker_fee
from work.capture_station_max_jump_atomic_v1 import (
    REQUIRED_ROLES,
    request_errors,
    validate_atomic,
)


STATE_SCHEMA = "station_max_jump_forward_state_v1"
REPORT_SCHEMA = "station_max_jump_forward_report_v1"
JOURNAL_SCHEMA = "station_max_jump_forward_observation_v1"
CONTRACT_SCHEMA = "station_max_jump_forward_contract_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}
PHASE_STRATEGY_ROLE = "phase_terminal_yes"
PHASE_STRATEGY_ID = "JUMP_PHASE_TERMINAL_YES_V1"
TIMING_SNAPSHOT_SCHEMA = "station_max_jump_peak_timing_snapshot_v1"
MAX_TIMING_AS_OF_AGE_SECONDS = 20 * 60


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def equivalent(left: Any, right: Any) -> bool:
    """Compare duplicated JSON evidence without int/float serialization noise."""

    left_number = number(left)
    right_number = number(right)
    if left_number is not None and right_number is not None:
        return abs(left_number - right_number) <= 1e-9
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            equivalent(a, b) for a, b in zip(left, right)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        return set(left) == set(right) and all(
            equivalent(left[key], right[key]) for key in left
        )
    return left == right


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        # These cumulative forward receipts are tens of MiB and are rewritten
        # on every paper cycle.  Pretty-print whitespace made the 10%-CPU
        # observer race its 90-second timeout while adding no evidence.  Keep
        # the exact JSON values and deterministic key ordering in compact form.
        stream.write(canonical(value) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
    with os.fdopen(descriptor, "ab") as stream:
        for row in materialized:
            stream.write((canonical(row) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def load_token_settlements(path: Path) -> dict[str, tuple[float, str | None]]:
    """Load only exact resolved token payouts from the configured cache file."""

    result: dict[str, tuple[float, str | None]] = {}
    for cached in read_json(path).values():
        if not isinstance(cached, dict):
            continue
        if cached.get("resolution_status") == "resolved":
            closed_at = cached.get("closed_time") or cached.get("checked_at_utc")
            for token, value in (cached.get("token_settlements") or {}).items():
                payout = number(value)
                if payout in {0.0, 1.0} and closed_at:
                    result[str(token)] = (float(payout), str(closed_at))
        event = cached.get("event")
        if not isinstance(event, dict):
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, dict):
                continue
            if not market.get("closed") or str(
                market.get("umaResolutionStatus") or ""
            ).lower() != "resolved":
                continue
            closed_at = market.get("closedTime") or event.get("closedTime")
            try:
                tokens = json.loads(str(market.get("clobTokenIds") or "[]"))
                prices = json.loads(str(market.get("outcomePrices") or "[]"))
            except json.JSONDecodeError:
                continue
            if not closed_at or len(tokens) != len(prices):
                continue
            for token, value in zip(tokens, prices):
                payout = number(value)
                if payout in {0.0, 1.0}:
                    result[str(token)] = (float(payout), str(closed_at))
    return result


def read_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("unsupported station-jump forward contract")
    roles = contract.get("roles")
    if not isinstance(roles, dict) or set(roles) != set(REQUIRED_ROLES):
        raise ValueError("station-jump contract must freeze exactly four roles")
    entry = contract.get("entry_contract") or {}
    if number(entry.get("requested_stake_usd")) != 1.0:
        raise ValueError("station-jump forward stake must remain exactly $1")
    if number(entry.get("fee_rate")) != 0.05:
        raise ValueError("station-jump forward fee rate must remain 5%")
    if contract.get("safety") != SAFETY:
        raise ValueError("station-jump forward safety contract mismatch")
    return contract, sha256_json(contract)


def bundle_paths(capture_dir: Path) -> list[Path]:
    return sorted(capture_dir.glob("*/evidence_bundle.json.gz"))


def read_bundle(path: Path) -> dict[str, Any]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, EOFError, json.JSONDecodeError, UnicodeDecodeError):
        return {"_integrity_error": "bundle_unreadable"}
    return value if isinstance(value, dict) else {"_integrity_error": "bundle_not_object"}


def initialize_state(
    capture_dir: Path,
    contract_sha256: str,
    *,
    reference: datetime,
) -> dict[str, Any]:
    """Establish a strict no-backfill boundary over every existing bundle."""

    seen = [path.parent.name for path in bundle_paths(capture_dir)]
    return {
        "schema_version": STATE_SCHEMA,
        "cohort_id": "station_max_jump_forward_cohort_v1",
        "activation_boundary_utc": reference.isoformat(),
        "initialized_at_utc": reference.isoformat(),
        "contract_sha256": contract_sha256,
        "seen_request_ids": sorted(set(seen)),
        "preexisting_bundle_count": len(set(seen)),
        "observations_by_id": {},
        "all_preexisting_bundles_excluded_from_forward_score": True,
        "safety": dict(SAFETY),
    }


def _bundle_event(
    bundle: Mapping[str, Any], activation: datetime
) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    if bundle.get("schema_version") != "station_max_jump_atomic_evidence_bundle_v1":
        reasons.append("bundle_schema_mismatch")
    if bundle.get("safety") != SAFETY:
        reasons.append("bundle_safety_mismatch")
    validation = bundle.get("validation") or {}
    if validation.get("status") != "PROVEN" or validation.get("reasons"):
        reasons.append("producer_validation_not_proven")
        reasons.extend(
            f"producer_validation:{reason}"
            for reason in validation.get("reasons") or []
            if reason
        )
    request = bundle.get("request") if isinstance(bundle.get("request"), dict) else {}
    request_id = str(request.get("request_id") or "")
    if len(request_id) != 64:
        reasons.append("request_id_invalid")
    source_request_id = str(bundle.get("_source_request_id") or "")
    if source_request_id and source_request_id != request_id:
        reasons.append("bundle_path_request_identity_mismatch")
    captured = parse_time(request.get("captured_at_utc"))
    observed = parse_time(request.get("observed_at_utc"))
    if captured is None or observed is None or observed > captured:
        reasons.append("request_clock_invalid")
    elif captured < activation:
        reasons.append("request_precedes_forward_activation")
    atomic = (
        bundle.get("atomic_probability_passport")
        if isinstance(bundle.get("atomic_probability_passport"), dict)
        else {}
    )
    status, producer_reasons, event = validate_atomic(atomic, request)
    if status != "PROVEN" or producer_reasons:
        reasons.append("consumer_atomic_revalidation_failed")
        reasons.extend(
            f"consumer_atomic:{reason}" for reason in producer_reasons if reason
        )
    if not isinstance(event, dict):
        reasons.append("exact_atomic_event_missing")
        return None, sorted(set(reasons))
    generation = str(atomic.get("capture_generation_id") or "")
    if not generation or str(event.get("capture_generation_id") or "") != generation:
        reasons.append("atomic_generation_mismatch")
    if str(event.get("market_unit") or "") not in {"C", "F"}:
        reasons.append("event_market_unit_invalid")
    if str(event.get("market_unit") or "") != str(request.get("market_unit") or ""):
        reasons.append("event_request_market_unit_mismatch")
    if str(event.get("bucket_rule") or "") != "nearest_integer":
        reasons.append("event_bucket_rule_mismatch")
    if str(event.get("icao") or "").upper() != str(request.get("station") or "").upper():
        reasons.append("event_station_mismatch")
    if str(event.get("local_date") or "") != str(request.get("local_date") or ""):
        reasons.append("event_local_date_mismatch")
    event_capture = parse_time(event.get("captured_at_utc"))
    if request_errors(request, event_capture or activation):
        reasons.append("consumer_request_revalidation_failed")
    return event, sorted(set(reasons))


def _matching_ladder_row(
    bundle: Mapping[str, Any], quote: Mapping[str, Any]
) -> dict[str, Any] | None:
    latest = bundle.get("ladder_latest")
    rows = latest.get("rows") if isinstance(latest, dict) else None
    if not isinstance(rows, list):
        return None
    matches = [
        row
        for row in rows
        if isinstance(row, dict)
        and str(row.get("token_id") or "") == str(quote.get("token_id") or "")
        and str(row.get("capture_generation_id") or "")
        == str(quote.get("capture_generation_id") or "")
        and str(row.get("side") or "") == str(quote.get("side") or "")
    ]
    if len(matches) != 1:
        return None
    row = matches[0]
    fields = (
        "event_slug", "market_slug", "condition_id", "token_id",
        "capture_generation_id", "captured_at_utc", "side", "bucket_label",
        "best_ask", "best_bid", "asks_top", "bids_top", "ask_depth_usd",
        "bid_depth_usd", "spread", "fill_1usd", "book_hash",
    )
    if not all(equivalent(row.get(field), quote.get(field)) for field in fields):
        return None
    # Production ladder rows deliberately omit the exchange minimum while the
    # atomic role retains it as part of the executable market contract.  If a
    # row does repeat the value it must agree; absence is not disagreement.
    if (
        row.get("order_min_size") is not None
        and not equivalent(row.get("order_min_size"), quote.get("order_min_size"))
    ):
        return None
    quote_bucket = number(quote.get("bucket_market_unit"))
    row_bucket = number(row.get("bucket_c"))
    if quote_bucket is None or row_bucket is None or abs(quote_bucket - row_bucket) > 1e-6:
        return None
    return row


def _execution_receipt(
    *,
    bundle: Mapping[str, Any],
    event: Mapping[str, Any] | None,
    common_reasons: list[str],
    role: str,
    role_contract: Mapping[str, Any],
    contract_sha256: str,
    fee_rate: float,
) -> dict[str, Any]:
    request = bundle.get("request") if isinstance(bundle.get("request"), dict) else {}
    role_quote: Mapping[str, Any] = {}
    if isinstance(event, Mapping):
        roles = event.get("ladder_roles") if isinstance(event.get("ladder_roles"), dict) else {}
        role_quote = roles.get(role) if isinstance(roles.get(role), dict) else {}
    ladder_quote = _matching_ladder_row(bundle, role_quote)
    quote = dict(ladder_quote or role_quote)
    # The persisted ladder row uses normalized ``bucket_c`` for matching and
    # does not always repeat the market-native bucket/interval fields carried
    # by the atomic role.  Preserve the proven role identity while taking the
    # executable book fields from the exact ladder row.
    if ladder_quote is not None:
        quote["bucket_market_unit"] = role_quote.get("bucket_market_unit")
        quote["bucket_interval_c"] = role_quote.get("bucket_interval_c")
        quote["order_min_size"] = role_quote.get("order_min_size")
    reasons = list(common_reasons)
    expected_side = str(role_contract.get("side") or "")
    request_capture = parse_time(request.get("captured_at_utc"))
    event_capture = parse_time(event.get("captured_at_utc")) if isinstance(event, Mapping) else None
    quote_capture = parse_time(quote.get("captured_at_utc"))
    generation = str(event.get("capture_generation_id") or "") if isinstance(event, Mapping) else ""
    if role_quote.get("present") is not True:
        reasons.append("role_not_present")
    if str(role_quote.get("capture_generation_id") or "") != generation:
        reasons.append("role_generation_mismatch")
    if (
        expected_side not in {"YES", "NO"}
        or str(role_quote.get("side") or "") != expected_side
        or str(quote.get("side") or "") != expected_side
    ):
        reasons.append("role_side_mismatch")
    if not str(quote.get("token_id") or ""):
        reasons.append("token_id_missing")
    if not str(quote.get("book_hash") or ""):
        reasons.append("book_hash_missing")
    if ladder_quote is None:
        reasons.append("atomic_role_ladder_row_mismatch")
    if quote_capture is None or request_capture is None or event_capture is None:
        reasons.append("quote_clock_missing")
    elif quote_capture < request_capture or quote_capture > event_capture:
        reasons.append("quote_outside_causal_capture_window")
    fill = quote.get("fill_1usd") if isinstance(quote.get("fill_1usd"), dict) else {}
    average = number(fill.get("avg_price"))
    cost = number(fill.get("cost_usd"))
    shares = number(fill.get("shares"))
    best_ask = number(quote.get("best_ask"))
    minimum = number(quote.get("order_min_size"))
    if fill.get("fully_filled") is not True or cost is None or abs(cost - 1.0) > 1e-6:
        reasons.append("one_dollar_ask_not_fully_filled")
    if average is None or best_ask is None or not (0.0 < best_ask <= average < 1.0):
        reasons.append("ask_execution_invalid")
    if shares is None or shares <= 0.0:
        reasons.append("entry_shares_invalid")
    if minimum is None or minimum <= 0.0 or shares is None or shares + 1e-9 < minimum:
        reasons.append("order_minimum_not_met")
    asks = quote.get("asks_top") if isinstance(quote.get("asks_top"), list) else []
    if not asks or number((asks[0] if isinstance(asks[0], dict) else {}).get("price")) != best_ask:
        reasons.append("ask_ladder_inconsistent")
    entry_fee = (
        taker_fee(shares, average, fee_rate)
        if shares is not None and average is not None and not reasons
        else None
    )
    capture_latency = (
        (quote_capture - request_capture).total_seconds()
        if quote_capture is not None and request_capture is not None
        else None
    )
    request_id = str(request.get("request_id") or "")
    observation_id = hashlib.sha256(f"{request_id}|{role}".encode("utf-8")).hexdigest()
    receipt = {
        "schema_version": JOURNAL_SCHEMA,
        "observation_id": observation_id,
        "request_id": request_id,
        "contract_sha256": contract_sha256,
        "strategy_id": role_contract.get("strategy_id"),
        "role": role,
        "station": str(request.get("station") or "").upper(),
        "city": request.get("city"),
        "local_date": request.get("local_date"),
        "market_unit": request.get("market_unit"),
        "event_slug": event.get("event_slug") if isinstance(event, Mapping) else None,
        "capture_generation_id": generation or None,
        "trigger_observed_at_utc": request.get("observed_at_utc"),
        "trigger_captured_at_utc": request.get("captured_at_utc"),
        "previous_max_native": request.get("previous_max_native"),
        "new_max_native": request.get("new_max_native"),
        "jump_native": request.get("jump_native"),
        "quote_captured_at_utc": quote.get("captured_at_utc"),
        "capture_latency_seconds": round(capture_latency, 6) if capture_latency is not None else None,
        "side": quote.get("side"),
        "bucket_label": quote.get("bucket_label"),
        "bucket_market_unit": quote.get("bucket_market_unit"),
        "bucket_interval_c": quote.get("bucket_interval_c"),
        "token_id": quote.get("token_id"),
        "book_hash": quote.get("book_hash"),
        "entry_status": "PAPER_ENTRY" if not reasons else "OBSERVATION_ONLY",
        "entry_reasons": sorted(set(reasons)),
        "entry_best_ask": best_ask,
        "entry_average_ask": average,
        "entry_ask_depth_usd": number(quote.get("ask_depth_usd")),
        "entry_asks_top": [dict(level) for level in (quote.get("asks_top") or []) if isinstance(level, Mapping)],
        "entry_best_bid": number(quote.get("best_bid")),
        "entry_bid_depth_usd": number(quote.get("bid_depth_usd")),
        "entry_bids_top": [dict(level) for level in (quote.get("bids_top") or []) if isinstance(level, Mapping)],
        "entry_spread": number(quote.get("spread")),
        "requested_stake_usd": 1.0,
        "filled_stake_usd": cost if not reasons else None,
        "shares": shares if not reasons else None,
        "order_min_size": minimum,
        "fee_rate": fee_rate,
        "entry_fee_usd": round(entry_fee, 8) if entry_fee is not None else None,
        "entry_total_cost_usd": round(1.0 + entry_fee, 8) if entry_fee is not None else None,
        "hold_policy": "official_exact_token_payout_only",
        "early_exit_evidence": "AVAILABLE" if number(quote.get("best_bid")) is not None else "NO_EVIDENCE",
        "transition_context": _transition_context(bundle, event),
        "transition_probability": None,
        "transition_probability_status": "NO_EVIDENCE",
        "transition_probability_reason": (
            "forward_intraday_state_matched_calibration_not_yet_scored"
        ),
        "all_observations_retained": True,
        "monetary_permission": False,
        **SAFETY,
    }
    receipt["receipt_sha256"] = sha256_json(receipt)
    return receipt


def _surface_probability(
    event: Mapping[str, Any], quote: Mapping[str, Any]
) -> float | None:
    surface = event.get("probability_surface")
    rows = surface.get("rows") if isinstance(surface, dict) else None
    if not isinstance(rows, list):
        return None
    matches = [
        row for row in rows
        if isinstance(row, dict)
        and str(row.get("bucket_label") or "") == str(quote.get("bucket_label") or "")
        and equivalent(row.get("bucket_market_unit"), quote.get("bucket_market_unit"))
        and equivalent(row.get("interval_c"), quote.get("bucket_interval_c"))
    ]
    return number(matches[0].get("probability")) if len(matches) == 1 else None


def _transition_context(
    bundle: Mapping[str, Any], event: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Freeze the intraday state that was knowable at the jump capture.

    This context is deliberately descriptive.  It cannot authorize the core
    strategy and it never reuses a terminal exact-bucket probability as a
    transition probability.  A separate forward lifecycle consumer uses it to
    learn whether the next bucket was reached and whether a real bid permitted
    a profitable exit.
    """

    request = bundle.get("request") if isinstance(bundle.get("request"), Mapping) else {}
    timing = (
        bundle.get("peak_timing_snapshot")
        if isinstance(bundle.get("peak_timing_snapshot"), Mapping)
        else {}
    )
    reasons: list[str] = []
    if timing.get("schema_version") != TIMING_SNAPSHOT_SCHEMA:
        reasons.append("transition_timing_schema_mismatch")
    if timing.get("status") != "PROVEN" or timing.get("reasons"):
        reasons.append("transition_timing_not_proven")
    if str(timing.get("station") or "").upper() != str(request.get("station") or "").upper():
        reasons.append("transition_timing_station_mismatch")
    if str(timing.get("local_date") or "") != str(request.get("local_date") or ""):
        reasons.append("transition_timing_local_date_mismatch")
    event_capture = parse_time(event.get("captured_at_utc")) if isinstance(event, Mapping) else None
    timing_capture = parse_time(timing.get("captured_at_utc"))
    timing_as_of = parse_time(timing.get("as_of_utc"))
    timing_cutoff = parse_time(timing.get("source_cutoff_utc"))
    if None in {event_capture, timing_capture, timing_as_of, timing_cutoff}:
        reasons.append("transition_timing_clock_missing")
    else:
        assert event_capture is not None
        assert timing_capture is not None
        assert timing_as_of is not None
        assert timing_cutoff is not None
        if not (timing_cutoff <= timing_as_of <= timing_capture <= event_capture):
            reasons.append("transition_timing_clock_noncausal")
        if (timing_capture - timing_as_of).total_seconds() > MAX_TIMING_AS_OF_AGE_SECONDS:
            reasons.append("transition_timing_stale")
    phase = str(timing.get("phase") or "")
    if phase not in {
        "BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW", "AFTER_EXPECTED_WINDOW"
    }:
        reasons.append("transition_phase_invalid")
    verdict = str(timing.get("fifth_layer_verdict") or "")
    if verdict not in {"HEATING_CONTINUES", "HEATING_LIMITED", "COOLING_STARTED"}:
        reasons.append("transition_heating_verdict_invalid")
    atomic = (
        bundle.get("atomic_probability_passport")
        if isinstance(bundle.get("atomic_probability_passport"), Mapping)
        else {}
    )
    model = event.get("model") if isinstance(event, Mapping) else {}
    model = model if isinstance(model, Mapping) else {}
    run_provenance = (
        model.get("forecast_run_provenance")
        if isinstance(model.get("forecast_run_provenance"), Mapping)
        else {}
    )
    run_identity = {
        key: run_provenance.get(key)
        for key in (
            "forecast_run_utc", "run_time_utc", "source_run_utc",
            "lead_hours", "forecast_horizon_hours", "models",
        )
        if run_provenance.get(key) not in (None, "", [])
    }
    return {
        "schema_version": "station_jump_transition_context_v1",
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "phase": phase or None,
        "fifth_layer_verdict": verdict or None,
        "minutes_to_peak": timing.get("minutes_to_peak"),
        "expected_peak_local": timing.get("expected_peak_local"),
        "watch_status": timing.get("watch_status"),
        "uncertainty_reasons": timing.get("uncertainty_reasons") or [],
        "timing_as_of_utc": timing.get("as_of_utc"),
        "timing_source_cutoff_utc": timing.get("source_cutoff_utc"),
        "probability_formula_version": atomic.get("probability_formula_version"),
        "calibration_method": model.get("calibration_method"),
        "calibration_sample_size": model.get("calibration_sample_size"),
        "forecast_run_identity": run_identity,
        "forecast_run_identity_sha256": sha256_json(run_identity) if run_identity else None,
        "terminal_probability_must_not_be_used_as_transition_probability": True,
        "decision_influence": False,
    }


def _phase_strategy_receipt(
    *,
    bundle: Mapping[str, Any],
    event: Mapping[str, Any] | None,
    common_reasons: list[str],
    contract_sha256: str,
    fee_rate: float,
) -> dict[str, Any]:
    """Freeze one causal phase-conditioned choice before any outcome is known."""

    reasons = list(common_reasons)
    timing = (
        bundle.get("peak_timing_snapshot")
        if isinstance(bundle.get("peak_timing_snapshot"), dict)
        else {}
    )
    if timing.get("schema_version") != TIMING_SNAPSHOT_SCHEMA:
        reasons.append("peak_timing_snapshot_schema_mismatch")
    if timing.get("status") != "PROVEN" or timing.get("reasons"):
        reasons.append("peak_timing_snapshot_not_proven")
    request = bundle.get("request") if isinstance(bundle.get("request"), dict) else {}
    if str(timing.get("station") or "").upper() != str(request.get("station") or "").upper():
        reasons.append("peak_timing_station_mismatch")
    if str(timing.get("local_date") or "") != str(request.get("local_date") or ""):
        reasons.append("peak_timing_local_date_mismatch")
    event_capture = parse_time(event.get("captured_at_utc")) if isinstance(event, Mapping) else None
    timing_capture = parse_time(timing.get("captured_at_utc"))
    if timing_capture is None or event_capture is None or timing_capture > event_capture:
        reasons.append("peak_timing_after_atomic_capture")
    timing_as_of = parse_time(timing.get("as_of_utc"))
    timing_cutoff = parse_time(timing.get("source_cutoff_utc"))
    if timing_as_of is None or timing_cutoff is None or timing_capture is None:
        reasons.append("peak_timing_causal_clock_missing")
    else:
        if timing_cutoff > timing_as_of or timing_as_of > timing_capture:
            reasons.append("peak_timing_causal_clock_invalid")
        if (timing_capture - timing_as_of).total_seconds() > MAX_TIMING_AS_OF_AGE_SECONDS:
            reasons.append("peak_timing_snapshot_stale")

    source_role: str | None = None
    selected_quote: dict[str, Any] = {}
    model = event.get("model") if isinstance(event, Mapping) else {}
    model = model if isinstance(model, Mapping) else {}
    compatibility = model.get("calibration_compatibility")
    compatibility = compatibility if isinstance(compatibility, Mapping) else {}
    calibration_reason = str(compatibility.get("reason") or "")
    if (
        calibration_reason
        == "calibration_anchor_run_incompatible_with_forecast_horizon"
        and str(model.get("calibration_method") or "") == "fallback"
        and int(model.get("calibration_sample_size") or 0) == 0
    ):
        calibration_variant = "RUN_ALIGNED_UNCALIBRATED_FALLBACK"
    elif (
        compatibility.get("status") == "PROVEN"
        and int(model.get("calibration_sample_size") or 0) > 0
    ):
        calibration_variant = "HORIZON_MATCHED_STATION_CALIBRATION"
    else:
        calibration_variant = "UNPROVEN_CALIBRATION_CONTRACT"
    phase = str(timing.get("phase") or "")
    verdict = str(timing.get("fifth_layer_verdict") or "")
    if isinstance(event, Mapping) and phase in {
        "BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"
    } and verdict == "HEATING_CONTINUES":
        surface = event.get("probability_surface")
        rows = surface.get("rows") if isinstance(surface, dict) else None
        candidates = [
            row for row in (rows or [])
            if isinstance(row, dict) and number(row.get("probability")) is not None
        ]
        if not candidates:
            reasons.append("terminal_probability_surface_missing")
        else:
            mode = max(candidates, key=lambda row: float(row["probability"]))
            ladder = event.get("market_ladder") if isinstance(event.get("market_ladder"), list) else []
            matches = [
                row for row in ladder
                if isinstance(row, dict)
                and row.get("present") is True
                and str(row.get("side") or "") == "YES"
                and str(row.get("bucket_label") or "") == str(mode.get("bucket_label") or "")
                and equivalent(row.get("bucket_market_unit"), mode.get("bucket_market_unit"))
                and equivalent(row.get("bucket_interval_c"), mode.get("interval_c"))
            ]
            if len(matches) != 1:
                reasons.append("terminal_mode_yes_quote_missing_or_duplicate")
            else:
                selected_quote = dict(matches[0])
                source_role = "probability_surface_mode_yes"
    elif isinstance(event, Mapping) and phase == "AFTER_EXPECTED_WINDOW" and verdict == "COOLING_STARTED":
        roles = event.get("ladder_roles") if isinstance(event.get("ladder_roles"), dict) else {}
        if isinstance(roles.get("current_yes"), dict):
            selected_quote = dict(roles["current_yes"])
            source_role = "current_yes_after_cooling"
        else:
            reasons.append("current_yes_after_cooling_missing")
    else:
        reasons.append("phase_strategy_not_actionable")

    pseudo_event = dict(event) if isinstance(event, Mapping) else {}
    pseudo_roles = dict(pseudo_event.get("ladder_roles") or {})
    if selected_quote:
        pseudo_roles[PHASE_STRATEGY_ROLE] = selected_quote
    pseudo_event["ladder_roles"] = pseudo_roles
    receipt = _execution_receipt(
        bundle=bundle,
        event=pseudo_event,
        common_reasons=sorted(set(reasons)),
        role=PHASE_STRATEGY_ROLE,
        role_contract={"strategy_id": PHASE_STRATEGY_ID, "side": "YES"},
        contract_sha256=contract_sha256,
        fee_rate=fee_rate,
    )
    probability = _surface_probability(pseudo_event, selected_quote) if selected_quote else None
    expected_pnl = None
    if receipt.get("entry_status") == "PAPER_ENTRY":
        if number(receipt.get("entry_best_bid")) is None:
            receipt["entry_reasons"] = sorted(set((receipt.get("entry_reasons") or []) + [
                "phase_strategy_bid_missing"
            ]))
        shares = number(receipt.get("shares"))
        total_cost = number(receipt.get("entry_total_cost_usd"))
        if probability is None or shares is None or total_cost is None:
            receipt["entry_reasons"] = sorted(set((receipt.get("entry_reasons") or []) + [
                "phase_strategy_probability_or_cost_missing"
            ]))
        else:
            expected_pnl = shares * probability - total_cost
            if expected_pnl <= 0.0:
                receipt["entry_reasons"] = sorted(set((receipt.get("entry_reasons") or []) + [
                    "phase_strategy_nonpositive_after_cost_edge"
                ]))
        if receipt.get("entry_reasons"):
            receipt["entry_status"] = "OBSERVATION_ONLY"
            receipt["filled_stake_usd"] = None
            receipt["shares"] = None
            receipt["entry_fee_usd"] = None
            receipt["entry_total_cost_usd"] = None
    receipt.update({
        "phase_strategy_source_role": source_role,
        "phase_strategy_phase": phase or None,
        "phase_strategy_fifth_layer_verdict": verdict or None,
        "phase_strategy_weather_probability": probability,
        "phase_strategy_expected_settlement_pnl_usd": (
            round(expected_pnl, 8) if expected_pnl is not None else None
        ),
        "phase_strategy_full_ladder_evaluated": source_role == "probability_surface_mode_yes",
        "phase_strategy_version": "station_jump_phase_terminal_v1",
        "phase_strategy_probability_formula_version": (
            (bundle.get("atomic_probability_passport") or {}).get(
                "probability_formula_version"
            )
            if isinstance(bundle.get("atomic_probability_passport"), Mapping)
            else None
        ),
        "phase_strategy_calibration_variant": calibration_variant,
        "phase_strategy_calibration_compatibility_status": (
            compatibility.get("status")
        ),
        "phase_strategy_calibration_compatibility_reason": (
            compatibility.get("reason")
        ),
    })
    receipt["receipt_sha256"] = sha256_json({
        key: value for key, value in receipt.items() if key != "receipt_sha256"
    })
    return receipt


def observations_for_bundle(
    bundle: Mapping[str, Any],
    contract: Mapping[str, Any],
    contract_sha256: str,
    *,
    activation: datetime,
) -> list[dict[str, Any]]:
    if bundle.get("_integrity_error"):
        return []
    event, common_reasons = _bundle_event(bundle, activation)
    fee_rate = float(contract["entry_contract"]["fee_rate"])
    observations = [
        _execution_receipt(
            bundle=bundle,
            event=event,
            common_reasons=common_reasons,
            role=role,
            role_contract=contract["roles"][role],
            contract_sha256=contract_sha256,
            fee_rate=fee_rate,
        )
        for role in REQUIRED_ROLES
    ]
    if "peak_timing_snapshot" in bundle:
        observations.append(_phase_strategy_receipt(
            bundle=bundle,
            event=event,
            common_reasons=common_reasons,
            contract_sha256=contract_sha256,
            fee_rate=fee_rate,
        ))
    return observations


def settlement_for(
    receipt: Mapping[str, Any],
    token_settlements: Mapping[str, tuple[float, str | None]],
    *,
    reference: datetime,
) -> dict[str, Any]:
    if receipt.get("entry_status") != "PAPER_ENTRY":
        return {"status": "NOT_APPLICABLE", "reason": "paper_entry_not_executable"}
    token = str(receipt.get("token_id") or "")
    settlement = token_settlements.get(token)
    if settlement is None:
        return {"status": "NO_EVIDENCE", "reason": "official_exact_token_payout_missing"}
    payout, closed_at = settlement
    if payout not in {0.0, 1.0}:
        return {"status": "BROKEN", "reason": "official_token_payout_invalid"}
    closed = parse_time(closed_at)
    entered = parse_time(receipt.get("quote_captured_at_utc"))
    if closed is None or entered is None or closed < entered or closed > reference:
        return {"status": "BROKEN", "reason": "official_settlement_clock_invalid"}
    shares = number(receipt.get("shares"))
    total_cost = number(receipt.get("entry_total_cost_usd"))
    if shares is None or total_cost is None:
        return {"status": "BROKEN", "reason": "frozen_entry_economics_invalid"}
    pnl = shares * payout - total_cost
    return {
        "status": "PROVEN",
        "reason": "official_exact_frozen_token_payout_joined",
        "official_token_payout": payout,
        "officially_closed_at_utc": closed_at,
        "won": payout == 1.0,
        "hold_pnl_after_entry_costs_usd": round(pnl, 8),
    }


def _role_scorecard(
    rows: list[Mapping[str, Any]],
    settlements: Mapping[str, Mapping[str, Any]],
    acceptance: Mapping[str, Any],
) -> dict[str, Any]:
    entries = [row for row in rows if row.get("entry_status") == "PAPER_ENTRY"]
    scored = [
        (row, settlements.get(str(row.get("observation_id") or "")) or {})
        for row in entries
        if (settlements.get(str(row.get("observation_id") or "")) or {}).get("status") == "PROVEN"
    ]
    pnls = [float(settlement["hold_pnl_after_entry_costs_usd"]) for _, settlement in scored]
    wins = sum(bool(settlement.get("won")) for _, settlement in scored)
    dates = {str(row.get("local_date") or "") for row, _ in scored} - {""}
    cheap_limit = float(acceptance["cheap_entry_max_average_ask"])
    cheap = [
        (row, settlement)
        for row, settlement in scored
        if float(row.get("entry_average_ask") or 2.0) <= cheap_limit
    ]
    cheap_pnls = [float(settlement["hold_pnl_after_entry_costs_usd"]) for _, settlement in cheap]
    total = sum(pnls)
    best = max(pnls, default=0.0)
    cheap_total = sum(cheap_pnls)
    cheap_best = max(cheap_pnls, default=0.0)
    reasons: list[str] = []
    if len(scored) < int(acceptance["minimum_official_closes"]):
        reasons.append("minimum_official_closes_not_reached")
    if len(dates) < int(acceptance["minimum_independent_local_dates"]):
        reasons.append("minimum_independent_dates_not_reached")
    if total <= 0.0 or (total - best) <= 0.0:
        reasons.append("positive_pnl_not_robust_without_best_case")
    if len(cheap) < int(acceptance["minimum_cheap_official_closes"]):
        reasons.append("minimum_cheap_official_closes_not_reached")
    if sum(bool(settlement.get("won")) for _, settlement in cheap) < int(acceptance["minimum_cheap_wins"]):
        reasons.append("repeated_cheap_winners_not_proven")
    if cheap_total <= 0.0 or (cheap_total - cheap_best) <= 0.0:
        reasons.append("cheap_pnl_not_robust_without_best_case")
    return {
        "observations": len(rows),
        "paper_entries": len(entries),
        "entry_rejections": len(rows) - len(entries),
        "officially_scored": len(scored),
        "wins": wins,
        "losses": len(scored) - wins,
        "independent_local_dates": len(dates),
        "hold_pnl_after_entry_costs_usd": round(total, 8),
        "pnl_excluding_best_case_usd": round(total - best, 8) if pnls else None,
        "cheap_entry_max_average_ask": cheap_limit,
        "cheap_officially_scored": len(cheap),
        "cheap_wins": sum(bool(settlement.get("won")) for _, settlement in cheap),
        "cheap_hold_pnl_after_entry_costs_usd": round(cheap_total, 8),
        "cheap_pnl_excluding_best_case_usd": round(cheap_total - cheap_best, 8) if cheap_pnls else None,
        "promotion_evidence_status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "promotion_evidence_reasons": sorted(set(reasons)),
        "promotion_authorized": False,
    }


def build_report(
    state: Mapping[str, Any],
    contract: Mapping[str, Any],
    token_settlements: Mapping[str, tuple[float, str | None]],
    *,
    reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any]]:
    observations = dict(state.get("observations_by_id") or {})
    settlements = {
        observation_id: settlement_for(receipt, token_settlements, reference=reference)
        for observation_id, receipt in observations.items()
    }
    forward_observations = {
        key: receipt
        for key, receipt in observations.items()
        if "request_precedes_forward_activation" not in (receipt.get("entry_reasons") or [])
    }
    preactivation_observations = {
        key: receipt
        for key, receipt in observations.items()
        if "request_precedes_forward_activation" in (receipt.get("entry_reasons") or [])
    }
    by_role: dict[str, list[Mapping[str, Any]]] = {role: [] for role in REQUIRED_ROLES}
    for receipt in forward_observations.values():
        if str(receipt.get("role") or "") in by_role:
            by_role[str(receipt["role"])].append(receipt)
    phase_rows = [
        receipt for receipt in forward_observations.values()
        if str(receipt.get("role") or "") == PHASE_STRATEGY_ROLE
    ]
    phase_rows_by_variant: dict[str, list[Mapping[str, Any]]] = {}
    for row in phase_rows:
        variant = str(
            row.get("phase_strategy_calibration_variant") or "UNKNOWN"
        )
        phase_rows_by_variant.setdefault(variant, []).append(row)
    rejection_counts = Counter(
        reason
        for receipt in forward_observations.values()
        for reason in receipt.get("entry_reasons") or []
    )
    latencies = sorted(
        float(receipt["capture_latency_seconds"])
        for receipt in forward_observations.values()
        if number(receipt.get("capture_latency_seconds")) is not None
    )
    median_latency = (
        latencies[len(latencies) // 2]
        if len(latencies) % 2
        else ((latencies[len(latencies) // 2 - 1] + latencies[len(latencies) // 2]) / 2 if latencies else None)
    )
    next_state = dict(state)
    next_state["settlements_by_observation_id"] = settlements
    next_state["updated_at_utc"] = reference.isoformat()
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "cohort_id": contract.get("cohort_id"),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "preexisting_bundle_count": state.get("preexisting_bundle_count"),
        "retained_role_observations": len(observations),
        "forward_jump_requests": len({receipt.get("request_id") for receipt in forward_observations.values()}),
        "forward_role_observations": len(forward_observations),
        "preactivation_quarantined_jump_requests": len({
            receipt.get("request_id") for receipt in preactivation_observations.values()
        }),
        "preactivation_quarantined_role_observations": len(preactivation_observations),
        "paper_entries": sum(receipt.get("entry_status") == "PAPER_ENTRY" for receipt in forward_observations.values()),
        "entry_rejections": sum(receipt.get("entry_status") != "PAPER_ENTRY" for receipt in forward_observations.values()),
        "entry_rejection_counts": dict(sorted(rejection_counts.items())),
        "median_jump_to_quote_seconds": round(median_latency, 6) if median_latency is not None else None,
        "strategy_scorecards": {
            contract["roles"][role]["strategy_id"]: _role_scorecard(
                by_role[role], settlements, contract["acceptance"]
            )
            for role in REQUIRED_ROLES
        } | {
            PHASE_STRATEGY_ID: _role_scorecard(
                phase_rows, settlements, contract["acceptance"]
            )
        },
        "phase_strategy_observations": len(phase_rows),
        "phase_strategy_paper_entries": sum(
            row.get("entry_status") == "PAPER_ENTRY" for row in phase_rows
        ),
        "phase_strategy_calibration_variant_scorecards": {
            variant: _role_scorecard(rows, settlements, contract["acceptance"])
            for variant, rows in sorted(phase_rows_by_variant.items())
        },
        "settlements": settlements,
        "research_interpretation": {
            "after_outcome_strategy_selection_forbidden": True,
            "ask_only_hold_entry_may_be_executable": True,
            "bid_required_only_for_early_exit_proof": True,
            "overlapping_hypothetical_entries_are_not_one_portfolio": True,
            "promotion_requires_new_version_and_human_decision": True,
            "phase_strategy_is_frozen_before_official_outcome": True,
            "phase_strategy_uses_full_ladder_mode_only_while_heating": True,
            "phase_strategy_uses_current_yes_only_after_causal_cooling": True,
        },
        "monetary_permission": False,
        **SAFETY,
    }
    return next_state, report


def process_cycle(
    *,
    capture_dir: Path,
    state: dict[str, Any],
    contract: dict[str, Any],
    contract_sha256: str,
    token_settlements: Mapping[str, tuple[float, str | None]],
    reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("forward cohort must be explicitly initialized")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("forward cohort contract changed after activation")
    activation = parse_time(state.get("activation_boundary_utc"))
    if activation is None:
        raise ValueError("forward activation boundary missing")
    seen = set(state.get("seen_request_ids") or [])
    observations = dict(state.get("observations_by_id") or {})
    appended: list[dict[str, Any]] = []
    for path in bundle_paths(capture_dir):
        request_id = path.parent.name
        if request_id in seen:
            continue
        seen.add(request_id)
        bundle = read_bundle(path)
        if bundle.get("_integrity_error"):
            observation_id = hashlib.sha256(
                f"{request_id}|bundle_integrity".encode("utf-8")
            ).hexdigest()
            receipt = {
                "schema_version": JOURNAL_SCHEMA,
                "observation_id": observation_id,
                "request_id": request_id,
                "entry_status": "OBSERVATION_ONLY",
                "entry_reasons": [bundle["_integrity_error"]],
                "monetary_permission": False,
                **SAFETY,
            }
            receipt["receipt_sha256"] = sha256_json(receipt)
            observations.setdefault(observation_id, receipt)
            appended.append(receipt)
            continue
        bundle = dict(bundle)
        bundle["_source_request_id"] = request_id
        for receipt in observations_for_bundle(
            bundle, contract, contract_sha256, activation=activation
        ):
            observation_id = str(receipt["observation_id"])
            observations.setdefault(observation_id, receipt)
            appended.append(receipt)
    state = dict(state)
    state["seen_request_ids"] = sorted(seen)
    state["observations_by_id"] = observations
    state, report = build_report(
        state, contract, token_settlements, reference=reference
    )
    return state, report, appended


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path,
        default=ROOT / "config/station_max_jump_forward_cohort_v1.json",
    )
    parser.add_argument(
        "--capture-dir", type=Path,
        default=ROOT / "outputs/station_max_jump_atomic_v1/captures",
    )
    parser.add_argument(
        "--settlement-cache", type=Path,
        default=ROOT / "outputs/pair_market_settlement_cache.json",
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=ROOT / "outputs/station_max_jump_forward_cohort_v1",
    )
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = read_contract(args.config)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        if state_path.exists():
            state = read_json(state_path)
            if state.get("schema_version") != STATE_SCHEMA:
                raise ValueError("refusing to overwrite incompatible forward state")
        else:
            state = initialize_state(
                args.capture_dir, contract_sha256, reference=now
            )
            atomic_json(state_path, state)
        _, report = build_report(state, contract, {}, reference=now)
        atomic_json(args.output_dir / "latest.json", report)
        print(canonical({
            "initialized": True,
            "activation_boundary_utc": state.get("activation_boundary_utc"),
            "preexisting_bundle_count": state.get("preexisting_bundle_count"),
            "paper_only": True,
        }))
        return 0
    state = read_json(state_path)
    token_prices = load_token_settlements(args.settlement_cache)
    next_state, report, appended = process_cycle(
        capture_dir=args.capture_dir,
        state=state,
        contract=contract,
        contract_sha256=contract_sha256,
        token_settlements=token_prices,
        reference=now,
    )
    append_jsonl(
        args.output_dir / f"observations_{now.date().isoformat()}.jsonl", appended
    )
    atomic_json(state_path, next_state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({
        "new_observations": len(appended),
        "forward_jump_requests": report["forward_jump_requests"],
        "paper_entries": report["paper_entries"],
        "decision_influence": False,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
