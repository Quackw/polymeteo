#!/usr/bin/env python3
"""Collect prospective evidence for four screenshot-derived repair hypotheses.

This observer is deliberately separate from the frozen weather reprice lab.  It
does not open positions, alter probabilities, or authorize Telegram/orders.  A
first run only establishes an activation boundary; later atomic generations
record central-receiver, reached-bucket, conditional-overshoot and
adaptive-minimum receipts.
"""
from __future__ import annotations

import argparse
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

STATE_SCHEMA = "weather_architecture_repair_shadow_state_v4"
REPORT_SCHEMA = "weather_architecture_repair_shadow_report_v4"
OBSERVATION_SCHEMA = "weather_architecture_repair_observation_v4"
SOURCE_AUTHORITY_SCHEMA = "weather_source_authority_audit_v1"
FAMILIES = (
    "ADAPTIVE_MINIMUM_RECEIVER",
    "CENTRAL_RECEIVER",
    "CONDITIONAL_OVERSHOOT",
    "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC",
    "REACHED_BUCKET_RECEIVER",
)
MAX_HOT_OBSERVATION_IDS = 50_000
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def parse_time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def generation_bound_atomic(
    latest_path: Path, archive_dir: Path, source_authority: Mapping[str, Any],
) -> dict[str, Any]:
    """Read the exact atomic generation named by the completed authority receipt."""
    generation = str(source_authority.get("capture_generation_id") or "")
    if not generation or any(
        character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
        for character in generation
    ):
        raise ValueError("source authority generation invalid")
    latest = read_json(latest_path)
    if str(latest.get("capture_generation_id") or "") == generation:
        return latest
    archive_path = archive_dir / f"{generation}.json.gz"
    try:
        with gzip.open(archive_path, "rt", encoding="utf-8") as stream:
            archived = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("generation-bound atomic archive unavailable") from exc
    if not isinstance(archived, dict) or str(archived.get("capture_generation_id") or "") != generation:
        raise ValueError("generation-bound atomic archive mismatch")
    return archived


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    with os.fdopen(descriptor, "ab") as stream:
        for row in materialized:
            stream.write((canonical(row) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def _interval(row: Mapping[str, Any]) -> Mapping[str, Any]:
    value = row.get("bucket_interval_c") or row.get("interval_c")
    return value if isinstance(value, Mapping) else {}


def _contains(interval: Mapping[str, Any], value: float) -> bool:
    low, high = number(interval.get("low")), number(interval.get("high"))
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def _probability_rows(event: Mapping[str, Any]) -> list[dict[str, Any]]:
    surface = event.get("probability_surface") or {}
    result: list[dict[str, Any]] = []
    for raw in surface.get("rows") or []:
        if not isinstance(raw, Mapping):
            continue
        probability = number(raw.get("exact_bucket_probability"))
        if probability is None:
            probability = number(raw.get("probability"))
        interval = _interval(raw)
        if probability is None or not interval:
            continue
        result.append({
            "bucket_label": raw.get("bucket_label"),
            "bucket_market_unit": raw.get("bucket_market_unit"),
            "bucket_interval_c": {"low": interval.get("low"), "high": interval.get("high")},
            "weather_probability": probability,
            "side": "YES",
        })
    return sorted(result, key=lambda row: (
        float("-inf") if number(row["bucket_interval_c"].get("low")) is None
        else float(number(row["bucket_interval_c"].get("low"))),
        str(row.get("bucket_label") or ""),
    ))


def _quote(event: Mapping[str, Any], candidate: Mapping[str, Any]) -> Mapping[str, Any]:
    matches = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping)
        and str(row.get("side") or "").upper() == "YES"
        and str(row.get("bucket_label") or "") == str(candidate.get("bucket_label") or "")
        and row.get("bucket_market_unit") == candidate.get("bucket_market_unit")
        and _interval(row) == candidate.get("bucket_interval_c")
    ]
    return matches[0] if len(matches) == 1 else {}


def _ask_fill_shares(asks: Any, requested_shares: float) -> dict[str, Any]:
    remaining, cost = requested_shares, 0.0
    levels: list[tuple[float, float]] = []
    for raw in asks if isinstance(asks, list) else []:
        if not isinstance(raw, Mapping):
            continue
        price, size = number(raw.get("price")), number(raw.get("size"))
        if price is not None and size is not None and 0 < price < 1 and size > 0:
            levels.append((price, size))
    for price, size in sorted(levels):
        take = min(remaining, size)
        cost += take * price
        remaining -= take
        if remaining <= 1e-9:
            break
    return {
        "fully_filled": remaining <= 1e-9,
        "shares": requested_shares,
        "cost_usd": cost if remaining <= 1e-9 else None,
        "average_ask": cost / requested_shares if remaining <= 1e-9 and requested_shares > 0 else None,
    }


def _operational_high(event: Mapping[str, Any]) -> float | None:
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    for name in (
        "official_history_running_daily_max_c",
        "operational_running_daily_max_c",
        "running_daily_max_c",
    ):
        value = number(weather.get(name))
        if value is not None:
            return value
    return None


def _authority_context(
    event: Mapping[str, Any], authority_row: Mapping[str, Any] | None,
    generation: str,
) -> tuple[float | None, float | None, list[str], dict[str, Any]]:
    """Return the only high allowed to select a bucket and diagnostic fast high.

    The operational/fast source may explain movement, but it can never select a
    candidate.  Only a generation-bound GREEN source-authority row may do that.
    """
    reasons: list[str] = []
    if not isinstance(authority_row, Mapping) or not authority_row:
        return None, _operational_high(event), ["source_authority_row_missing_or_duplicate"], {}
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    event_slug = str(event.get("event_slug") or "")
    if str(authority_row.get("station") or "").upper() != station:
        reasons.append("source_authority_station_mismatch")
    if str(authority_row.get("local_date") or "") != local_date:
        reasons.append("source_authority_local_date_mismatch")
    if str(authority_row.get("event_slug") or "") != event_slug:
        reasons.append("source_authority_event_slug_mismatch")
    if str(authority_row.get("capture_generation_id") or "") != generation:
        reasons.append("source_authority_generation_mismatch")
    verdict = str(authority_row.get("verdict") or "")
    if verdict != "GREEN":
        reasons.append(f"source_authority_not_green:{verdict or 'missing'}")
    if authority_row.get("new_positive_paper_entry_allowed") is not True:
        reasons.append("source_authority_positive_entry_not_allowed")
    authority = (
        authority_row.get("source_authority")
        if isinstance(authority_row.get("source_authority"), Mapping) else {}
    )
    authorized = number(authority.get("authorized_max_c"))
    operational = number(authority.get("operational_max_c"))
    if operational is None:
        operational = _operational_high(event)
    if authorized is None:
        reasons.append("settlement_authorized_max_missing")
    if authority.get("source_conflict") is True:
        reasons.append("settlement_operational_source_conflict")
    if authority.get("potential_stale_source_conflict") is True:
        reasons.append("settlement_receipt_stale_conflict")
    if authority.get("operational_only_source_controls_probability_surface") is True:
        reasons.append("operational_only_source_controls_probability_surface")
    receipt = {
        "audit_verdict": verdict or None,
        "basis": authority.get("basis"),
        "authorized_max_c": authorized,
        "operational_indicator_max_c": operational,
        "intraday_status": authority.get("intraday_status"),
        "intraday_reason": authority.get("intraday_reason"),
        "source_conflict": authority.get("source_conflict") is True,
        "potential_stale_source_conflict": authority.get("potential_stale_source_conflict") is True,
        "fast_source_decision_influence": False,
    }
    return authorized, operational, sorted(set(reasons)), receipt


def _event_integrity(
    event: Mapping[str, Any], generation: str, reference: datetime,
) -> list[str]:
    reasons: list[str] = []
    station = str(event.get("icao") or "").upper()
    local_date = str(event.get("local_date") or "")
    if not station or not local_date:
        reasons.append("station_or_local_date_missing")
    if str(event.get("capture_generation_id") or "") != generation:
        reasons.append("event_generation_mismatch")
    if str(event.get("market_unit") or "").upper() not in {"C", "F"}:
        reasons.append("market_unit_missing_or_invalid")
    captured = parse_time(event.get("captured_at_utc"))
    if captured is None or captured > reference:
        reasons.append("event_clock_invalid")
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    configured = str(weather.get("settlement_station") or "").upper()
    if not configured:
        reasons.append("settlement_station_evidence_missing")
    elif configured != station:
        reasons.append(f"settlement_station_mismatch:{configured}!={station}")
    # The atomic weather clock/status can describe the fast operational feed.
    # It is diagnostic only in v2: bucket selection, causality and freshness are
    # authorized by the exact-generation settlement source audit receipt.
    return reasons


def _candidate_receipt(
    event: Mapping[str, Any], candidate: Mapping[str, Any], *, adaptive: bool,
    maximum_cash_usd: float = 5.0, fee_rate: float = 0.05,
) -> dict[str, Any]:
    reasons: list[str] = []
    quote = _quote(event, candidate)
    if not quote:
        reasons.append("exact_yes_book_missing_or_duplicate")
    if str(quote.get("capture_generation_id") or "") != str(event.get("capture_generation_id") or ""):
        reasons.append("book_generation_mismatch")
    minimum = number(quote.get("order_min_size"))
    if minimum is None or minimum <= 0:
        reasons.append("order_minimum_missing")
    if adaptive:
        requested_shares = minimum or 0.0
        fill = _ask_fill_shares(quote.get("asks_top"), requested_shares)
        average = number(fill.get("average_ask"))
        cost = number(fill.get("cost_usd"))
    else:
        raw_fill = quote.get("fill_1usd") if isinstance(quote.get("fill_1usd"), Mapping) else {}
        requested_shares = number(raw_fill.get("shares")) or 0.0
        average = number(raw_fill.get("avg_price"))
        cost = number(raw_fill.get("cost_usd"))
        fill = {
            "fully_filled": raw_fill.get("fully_filled") is True,
            "shares": requested_shares,
            "cost_usd": cost,
            "average_ask": average,
        }
    fee = taker_fee(requested_shares, average, fee_rate) if average is not None else None
    total = cost + fee if cost is not None and fee is not None else None
    probability = number(candidate.get("weather_probability"))
    expected = probability * requested_shares - total if probability is not None and total is not None else None
    if fill.get("fully_filled") is not True:
        reasons.append("minimum_size_not_fully_filled")
    if total is None or total > maximum_cash_usd + 1e-9:
        reasons.append("adaptive_cash_above_cap")
    if expected is None or expected <= 0:
        reasons.append("adaptive_after_cost_edge_not_positive")
    if not adaptive:
        if fill.get("fully_filled") is not True or cost is None or abs(cost - 1.0) > 1e-6:
            reasons.append("fixed_one_dollar_not_fully_filled")
        if minimum is None or requested_shares < minimum:
            reasons.append("fixed_one_dollar_order_minimum_not_met")
    return {
        **dict(candidate),
        "token_id": quote.get("token_id"),
        "quote_captured_at_utc": quote.get("captured_at_utc"),
        "book_hash": quote.get("book_hash"),
        "best_bid": quote.get("best_bid"),
        "best_ask": quote.get("best_ask"),
        "order_min_size": minimum,
        "requested_shares": requested_shares,
        "entry_cash_usd": cost,
        "entry_fee_usd": fee,
        "entry_total_cost_usd": total,
        "average_ask": average,
        "expected_official_hold_pnl_usd": expected,
        "receipt_status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "monetary_permission": False,
    }


def _timing_row(timing: Mapping[str, Any], station: str, local_date: str) -> Mapping[str, Any]:
    matches = [
        row for row in timing.get("rows") or []
        if isinstance(row, Mapping)
        and str(row.get("station") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
    ]
    return matches[0] if len(matches) == 1 else {}


def event_observations(
    event: Mapping[str, Any], timing: Mapping[str, Any], generation: str,
    *, reference: datetime, authority_row: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    station, local_date = str(event.get("icao") or "").upper(), str(event.get("local_date") or "")
    common_reasons = _event_integrity(event, generation, reference)
    high, operational_high, authority_reasons, authority_receipt = _authority_context(
        event, authority_row, generation,
    )
    common_reasons.extend(authority_reasons)
    rows = _probability_rows(event)
    current_indexes = [index for index, row in enumerate(rows) if high is not None and _contains(row["bucket_interval_c"], high)]
    current = rows[current_indexes[0]] if len(current_indexes) == 1 else None
    next_row = rows[current_indexes[0] + 1] if len(current_indexes) == 1 and current_indexes[0] + 1 < len(rows) else None
    timing_row = _timing_row(timing, station, local_date)
    phase = str(timing_row.get("phase") or "")
    verdict = str(timing_row.get("fifth_layer_verdict") or "")
    terminal = phase == "AFTER_EXPECTED_WINDOW" or verdict == "COOLING_STARTED"
    heating = verdict == "HEATING_CONTINUES" and phase in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}
    timing_reasons: list[str] = []
    if not timing_row:
        timing_reasons.append("exact_station_date_timing_missing_or_duplicate")
    timing_as_of = parse_time(timing_row.get("as_of_utc"))
    if timing_row and timing_as_of is None:
        timing_reasons.append("timing_clock_missing")
    elif timing_as_of is not None and timing_as_of > reference:
        timing_reasons.append("timing_clock_noncausal")
    elif timing_as_of is not None and (reference - timing_as_of).total_seconds() > 1200:
        timing_reasons.append("timing_snapshot_stale")
    receiver = current if terminal else max(
        [row for row in (current, next_row) if row is not None],
        key=lambda row: float(row.get("weather_probability") or 0.0),
        default=None,
    )
    observations: list[dict[str, Any]] = []

    def add(family: str, candidate: Mapping[str, Any] | None, receipt: Mapping[str, Any] | None, reasons: list[str], extra: Mapping[str, Any] | None = None) -> None:
        payload = {
            "schema_version": OBSERVATION_SCHEMA,
            "family": family,
            "station": station,
            "local_date": local_date,
            "event_slug": event.get("event_slug"),
            "capture_generation_id": generation,
            "captured_at_utc": event.get("captured_at_utc"),
            "observed_at_utc": reference.isoformat(),
            "source_running_max_c": high,
            "settlement_authorized_max_c": high,
            "operational_indicator_max_c": operational_high,
            "source_authority_receipt": dict(authority_receipt),
            "fast_source_decision_influence": False,
            "phase": phase or None,
            "fifth_layer_verdict": verdict or None,
            "candidate": dict(candidate or {}),
            "execution_receipt": dict(receipt or {}),
            "status": "PROVEN" if not reasons else "NO_EVIDENCE",
            "reasons": sorted(set(reasons)),
            "monetary_permission": False,
            **dict(extra or {}),
            **SAFETY,
        }
        payload["observation_id"] = digest({
            "family": family, "station": station, "local_date": local_date,
            "generation": generation, "token": (receipt or {}).get("token_id"),
            "book_hash": (receipt or {}).get("book_hash"),
        })
        observations.append(payload)

    # The fast/operational high is useful for detecting a just-reached bucket
    # and prioritizing its exact settlement receipt on the next cycle.  It is
    # never source authority: even an executable book remains NO_EVIDENCE and
    # cannot influence a paper entry or probability surface.
    operational_indexes = [
        index for index, row in enumerate(rows)
        if operational_high is not None
        and _contains(row["bucket_interval_c"], operational_high)
    ]
    operational_candidate = (
        rows[operational_indexes[0]] if len(operational_indexes) == 1 else None
    )
    operational_receipt = (
        _candidate_receipt(event, operational_candidate, adaptive=False)
        if operational_candidate else None
    )
    operational_reasons = [
        *common_reasons,
        "operational_indicator_not_authorized_for_bucket_selection",
    ]
    if operational_candidate is None:
        operational_reasons.append("operational_high_not_mapped_to_exact_bucket")
    operational_reasons.extend((operational_receipt or {}).get("reasons") or [])
    add(
        "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC",
        operational_candidate,
        operational_receipt,
        operational_reasons,
        {
            "diagnostic_status": (
                "OBSERVED_EXECUTABLE"
                if (operational_receipt or {}).get("receipt_status") == "PROVEN"
                else "NO_EXECUTABLE_EVIDENCE"
            ),
            "priority_hint_for_next_settlement_receipt": (
                operational_candidate is not None
                and (operational_receipt or {}).get("receipt_status") == "PROVEN"
            ),
            "operational_indicator_only": True,
            "probability_authority": False,
        },
    )

    receiver_reasons = [*common_reasons, *timing_reasons]
    if current is None:
        receiver_reasons.append("source_high_not_mapped_to_exact_bucket")
    if receiver is None:
        receiver_reasons.append("central_receiver_missing")
    if not terminal and not heating:
        receiver_reasons.append("receiver_timing_direction_not_proven")
    receiver_receipt = _candidate_receipt(event, receiver, adaptive=False) if receiver else None
    receiver_reasons.extend((receiver_receipt or {}).get("reasons") or [])
    add("CENTRAL_RECEIVER", receiver, receiver_receipt, receiver_reasons)

    # Keep the physically reached, settlement-authorized bucket visible as a
    # separate prospective control.  It must never be replaced by next-degree
    # merely because the probability surface ranks that bucket higher.  Unlike
    # CENTRAL_RECEIVER, this shadow line does not require a directional timing
    # verdict: its purpose is to measure whether the already reached bucket is
    # systematically under-selected.  Timing still has to be present, causal
    # and fresh, and every source-authority/execution safeguard remains intact.
    reached_reasons = [*common_reasons, *timing_reasons]
    if current is None:
        reached_reasons.append("settlement_reached_bucket_missing")
    reached_receipt = _candidate_receipt(event, current, adaptive=False) if current else None
    reached_reasons.extend((reached_receipt or {}).get("reasons") or [])
    tail_probability = sum(
        float(row.get("weather_probability") or 0.0)
        for row in rows[current_indexes[0] + 1:]
    ) if len(current_indexes) == 1 else None
    add("REACHED_BUCKET_RECEIVER", current, reached_receipt, reached_reasons, {
        "receiver_contract": "settlement_authorized_reached_bucket_only",
        "next_native_bucket": dict(next_row or {}),
        "reached_bucket_probability_given_snapshot": (
            number(current.get("weather_probability")) if current else None
        ),
        "one_more_or_hotter_probability_given_snapshot": tail_probability,
        "timing_direction_is_diagnostic_only": True,
        "probability_contract": "atomic_surface_already_conditioned_on_observed_running_max",
    })

    overshoot_reasons = [*common_reasons, *timing_reasons]
    if current is None or next_row is None:
        overshoot_reasons.append("one_more_native_bucket_missing")
    if not heating:
        overshoot_reasons.append("causal_heating_not_proven")
    overshoot_receipt = _candidate_receipt(event, next_row, adaptive=False) if next_row else None
    overshoot_reasons.extend((overshoot_receipt or {}).get("reasons") or [])
    add("CONDITIONAL_OVERSHOOT", next_row, overshoot_receipt, overshoot_reasons, {
        "one_more_or_hotter_probability_given_snapshot": tail_probability,
        "probability_contract": "atomic_surface_already_conditioned_on_observed_running_max",
    })

    adaptive_reasons = [*common_reasons, *timing_reasons]
    if receiver is None:
        adaptive_reasons.append("adaptive_receiver_missing")
    if not terminal and not heating:
        adaptive_reasons.append("receiver_timing_direction_not_proven")
    adaptive_receipt = _candidate_receipt(event, receiver, adaptive=True) if receiver else None
    adaptive_reasons.extend((adaptive_receipt or {}).get("reasons") or [])
    add("ADAPTIVE_MINIMUM_RECEIVER", receiver, adaptive_receipt, adaptive_reasons, {
        "stake_contract": "minimum exchange shares with total cash capped at 5 USD",
        "fixed_one_dollar_control_unchanged": True,
    })
    return observations


def initialize_state(atomic: Mapping[str, Any], reference: datetime) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_capture_generation_id": atomic.get("capture_generation_id"),
        "seen_observation_ids": [],
        "all_preexisting_atomic_events_excluded": True,
        "source_authority_contract": "settlement_selects_bucket_fast_is_diagnostic_v1",
        "receiver_contract": "reached_bucket_is_separate_from_next_degree_v1",
        "operational_diagnostic_contract": "fast_reached_bucket_visible_but_never_authoritative_v1",
        "safety": dict(SAFETY),
    }


def migrate_operational_diagnostic_state(
    state: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    """Adopt v4 prospectively without replaying or deleting v3 evidence."""

    if state.get("schema_version") == STATE_SCHEMA:
        if state.get("operational_diagnostic_contract") != (
            "fast_reached_bucket_visible_but_never_authoritative_v1"
        ):
            raise ValueError("architecture repair operational diagnostic contract mismatch")
        return dict(state)
    if (
        state.get("schema_version") != "weather_architecture_repair_shadow_state_v3"
        or state.get("safety") != SAFETY
        or state.get("source_authority_contract")
        != "settlement_selects_bucket_fast_is_diagnostic_v1"
        or state.get("receiver_contract")
        != "reached_bucket_is_separate_from_next_degree_v1"
    ):
        raise ValueError("unsupported architecture repair state migration")
    migrated = dict(state)
    migrated.update({
        "schema_version": STATE_SCHEMA,
        "operational_diagnostic_boundary_utc": reference.isoformat(),
        "operational_diagnostic_contract": (
            "fast_reached_bucket_visible_but_never_authoritative_v1"
        ),
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return migrated


def process_cycle(
    atomic: Mapping[str, Any], timing: Mapping[str, Any],
    source_authority: Mapping[str, Any], state: Mapping[str, Any],
    *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("architecture repair shadow state mismatch")
    if state.get("source_authority_contract") != "settlement_selects_bucket_fast_is_diagnostic_v1":
        raise ValueError("architecture repair source authority contract mismatch")
    if state.get("receiver_contract") != "reached_bucket_is_separate_from_next_degree_v1":
        raise ValueError("architecture repair receiver contract mismatch")
    if state.get("operational_diagnostic_contract") != "fast_reached_bucket_visible_but_never_authoritative_v1":
        raise ValueError("architecture repair operational diagnostic contract mismatch")
    if atomic.get("schema_version") != "atomic_probability_passport_v1" or atomic.get("snapshot_status") != "complete":
        raise ValueError("atomic snapshot not complete")
    atomic_safety = atomic.get("safety") if isinstance(atomic.get("safety"), Mapping) else {}
    for key in ("decision_influence", "orders_sent", "telegram_sent", "live_changed", "risk_changed"):
        if atomic_safety.get(key) is not False:
            raise ValueError("atomic safety mismatch")
    generation = str(atomic.get("capture_generation_id") or "")
    captured = parse_time(atomic.get("captured_at_utc"))
    boundary = parse_time(state.get("activation_boundary_utc"))
    if not generation or captured is None or captured > reference:
        raise ValueError("atomic generation or clock invalid")
    if (reference - captured).total_seconds() > 600:
        raise ValueError("atomic snapshot stale")
    if atomic.get("row_generation_mismatches") not in (0, [], None):
        raise ValueError("atomic row generation mismatch")
    if atomic.get("intraday_row_evidence_mismatches") not in (0, [], None):
        raise ValueError("atomic source evidence mismatch")
    if boundary is None:
        raise ValueError("activation boundary invalid")
    if source_authority.get("schema_version") != SOURCE_AUTHORITY_SCHEMA:
        raise ValueError("source authority schema mismatch")
    if str(source_authority.get("capture_generation_id") or "") != generation:
        raise ValueError("source authority generation mismatch")
    authority_time = parse_time(source_authority.get("generated_at_utc"))
    if authority_time is None or authority_time < captured or authority_time > reference:
        raise ValueError("source authority clock invalid")
    if (reference - authority_time).total_seconds() > 600:
        raise ValueError("source authority report stale")
    if source_authority.get("safety") != SAFETY:
        raise ValueError("source authority safety mismatch")
    authority_rows = [row for row in source_authority.get("rows") or [] if isinstance(row, Mapping)]
    raw_seen = state.get("seen_observation_ids")
    if not isinstance(raw_seen, list) or any(not isinstance(value, str) for value in raw_seen):
        raise ValueError("architecture repair seen observation ids mismatch")
    seen_ordered = list(dict.fromkeys(raw_seen))
    seen = set(seen_ordered)
    rows: list[dict[str, Any]] = []
    if captured > boundary:
        for event in atomic.get("events") or []:
            if isinstance(event, Mapping):
                matches = [
                    row for row in authority_rows
                    if str(row.get("station") or "").upper() == str(event.get("icao") or "").upper()
                    and str(row.get("local_date") or "") == str(event.get("local_date") or "")
                    and str(row.get("event_slug") or "") == str(event.get("event_slug") or "")
                    and str(row.get("capture_generation_id") or "") == generation
                ]
                authority_row = matches[0] if len(matches) == 1 else None
                for row in event_observations(
                    event, timing, generation, reference=reference,
                    authority_row=authority_row,
                ):
                    if row["observation_id"] not in seen:
                        seen.add(row["observation_id"])
                        seen_ordered.append(row["observation_id"])
                        rows.append(row)
    next_state = {
        **dict(state),
        "last_capture_generation_id": generation,
        "updated_at_utc": reference.isoformat(),
        "seen_observation_ids": seen_ordered[-MAX_HOT_OBSERVATION_IDS:],
        "safety": dict(SAFETY),
    }
    counts = {family: {"PROVEN": 0, "NO_EVIDENCE": 0} for family in FAMILIES}
    for row in rows:
        counts[row["family"]][row["status"]] += 1
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "capture_generation_id": generation,
        "new_observation_count": len(rows),
        "family_counts": counts,
        "observations": rows,
        "notes": [
            "This is a prospective observer, not a portfolio.",
            "Fixed $1 strategy lines and the active second cycle are unchanged.",
            "No historical screenshot is converted into a paper entry.",
            "Settlement authority alone selects the bucket; fast weather is diagnostic only.",
            "Reached bucket is measured separately and can never be replaced by next-degree ranking.",
            "Conflict or stale authority remains visible but cannot become PROVEN.",
            "Operational reached-bucket diagnostics may prioritize a future receipt but never authorize a bucket or entry.",
        ],
        "safety": dict(SAFETY),
    }
    return next_state, report, rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument(
        "--atomic-archive-dir", type=Path,
        default=ROOT / "outputs/atomic_probability_passport/archive",
    )
    parser.add_argument("--timing", type=Path, default=ROOT / "outputs/peak_timing_shadow_v2/state.json")
    parser.add_argument(
        "--source-authority", type=Path,
        default=ROOT / "outputs/weather_source_authority_audit_v1/latest.json",
    )
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--migrate-operational-diagnostic", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    state_path = args.output_dir / "state.json"
    if args.migrate_operational_diagnostic:
        if not state_path.exists():
            raise ValueError("architecture repair state missing; initialize instead")
        state = migrate_operational_diagnostic_state(
            read_json(state_path), reference=now,
        )
        atomic_json(state_path, state)
        print(canonical({
            "migrated": True,
            "schema_version": state.get("schema_version"),
            "operational_diagnostic_boundary_utc": state.get(
                "operational_diagnostic_boundary_utc"
            ),
            "preserved_seen_observation_count": len(
                state.get("seen_observation_ids") or []
            ),
            **SAFETY,
        }))
        return 0
    source_authority = read_json(args.source_authority)
    atomic = generation_bound_atomic(args.atomic, args.atomic_archive_dir, source_authority)
    timing = read_json(args.timing)
    if args.initialize:
        atomic_generation = str(atomic.get("capture_generation_id") or "")
        authority_time = parse_time(source_authority.get("generated_at_utc"))
        atomic_time = parse_time(atomic.get("captured_at_utc"))
        if (
            atomic.get("schema_version") != "atomic_probability_passport_v1"
            or atomic.get("snapshot_status") != "complete"
            or source_authority.get("schema_version") != SOURCE_AUTHORITY_SCHEMA
            or str(source_authority.get("capture_generation_id") or "") != atomic_generation
            or source_authority.get("safety") != SAFETY
            or authority_time is None
            or atomic_time is None
            or authority_time < atomic_time
            or authority_time > now
            or (now - authority_time).total_seconds() > 600
        ):
            raise ValueError("cannot initialize without fresh generation-bound source authority")
        state = initialize_state(atomic, now)
        atomic_json(state_path, state)
        print(canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, rows = process_cycle(
        atomic, timing, source_authority, read_json(state_path), reference=now,
    )
    append_jsonl(args.output_dir / f"observations_{now.date().isoformat()}.jsonl", rows)
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({"new_observations": len(rows), **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
