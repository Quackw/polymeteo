#!/usr/bin/env python3
"""Prospective causal timeline for the legacy market-inertia upper-NO idea.

The legacy 27/29 direction result is not imported as trading evidence.  This
observer starts at a new activation boundary and records, in one immutable
generation, the settlement-authorized maximum, exact next listed bucket,
weather cooling, time without a new maximum, probability change, and a real
$1 NO VWAP.  Three predeclared research grids are scored separately and are
never additive.  Nothing in this file can place an order or influence Cycle 4.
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
from typing import Any, Iterable, Mapping


CONTRACT_SCHEMA = "early_inertia_causal_contract_v1"
STATE_SCHEMA = "early_inertia_causal_state_v1"
REPORT_SCHEMA = "early_inertia_causal_report_v1"
ATOMIC_SCHEMA = "atomic_probability_passport_v1"
AUTHORITY_SCHEMA = "weather_source_authority_audit_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "monetary_permission": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_gzip_json(path: Path) -> dict[str, Any]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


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
            stream.write((canonical(row) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    value = unsigned(state)
    return {**value, "state_integrity_sha256": digest(value)}


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA or contract.get("safety") != SAFETY:
        raise ValueError("early inertia contract mismatch")
    target = contract.get("target") or {}
    reporting = contract.get("reporting") or {}
    grids = contract.get("reference_grid") or {}
    if target.get("requires_clean_settlement_authority") is not True:
        raise ValueError("early inertia authority contract mismatch")
    if target.get("requires_exact_next_listed_bucket") is not True or target.get("side") != "NO":
        raise ValueError("early inertia target contract mismatch")
    if sorted(grids) != ["BALANCED", "EARLY", "STRICT"]:
        raise ValueError("early inertia reference grid mismatch")
    if reporting.get("reference_grid_lines_are_overlapping_and_not_additive") is not True:
        raise ValueError("early inertia aggregation contract mismatch")
    if reporting.get("profit_promotion_allowed") is not False:
        raise ValueError("early inertia promotion contract mismatch")
    return contract, digest(contract)


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("early inertia state contract mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("early inertia contract changed after activation")
    if state.get("state_integrity_sha256") != digest(unsigned(state)):
        raise ValueError("early inertia state integrity mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("early inertia activation boundary invalid")
    if not isinstance(state.get("timelines"), Mapping):
        raise ValueError("early inertia timelines invalid")
    return dict(state)


def validate_authority(authority: Mapping[str, Any], reference: datetime) -> tuple[str, datetime]:
    if authority.get("schema_version") != AUTHORITY_SCHEMA or authority.get("safety") != {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }:
        raise ValueError("early inertia authority input mismatch")
    generation = str(authority.get("capture_generation_id") or "")
    generated = parse_time(authority.get("generated_at_utc"))
    if not generation or generated is None or generated > reference:
        raise ValueError("early inertia authority clock invalid")
    return generation, generated


def select_atomic(
    latest_path: Path, archive_dir: Path, generation: str,
) -> tuple[dict[str, Any], str]:
    latest = read_json(latest_path)
    if str(latest.get("capture_generation_id") or "") == generation:
        return latest, "latest"
    archived = read_gzip_json(archive_dir / f"{generation}.json.gz")
    if str(archived.get("capture_generation_id") or "") == generation:
        return archived, "immutable_archive"
    return {}, "missing_aligned_generation"


def validate_atomic(atomic: Mapping[str, Any], generation: str, reference: datetime) -> datetime:
    if atomic.get("schema_version") != ATOMIC_SCHEMA or atomic.get("snapshot_status") != "complete":
        raise ValueError("early inertia atomic snapshot incomplete")
    if str(atomic.get("capture_generation_id") or "") != generation:
        raise ValueError("early inertia atomic generation mismatch")
    safety = atomic.get("safety") or {}
    if safety.get("paper_only") is not True:
        raise ValueError("early inertia atomic safety mismatch")
    for key in ("decision_influence", "orders_sent", "telegram_sent", "live_changed", "risk_changed"):
        if safety.get(key) is not False:
            raise ValueError(f"early inertia atomic safety mismatch:{key}")
    captured = parse_time(atomic.get("captured_at_utc"))
    if captured is None or captured > reference:
        raise ValueError("early inertia atomic clock invalid")
    return captured


def initialize_state(generation: str, contract_sha256: str, reference: datetime) -> dict[str, Any]:
    return seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": "early_inertia_causal_shadow_v1",
        "activation_boundary_utc": reference.isoformat(),
        "baseline_capture_generation_id": generation,
        "last_processed_capture_generation_id": generation,
        "contract_sha256": contract_sha256,
        "timelines": {},
        "last_generation_diagnostics": {
            "capture_generation_id": generation,
            "status": "BASELINED_NO_BACKFILL",
        },
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def contains(interval: Mapping[str, Any], value: float) -> bool:
    low, high = number(interval.get("low")), number(interval.get("high"))
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def interval_key(interval: Mapping[str, Any]) -> tuple[float | None, float | None]:
    return number(interval.get("low")), number(interval.get("high"))


def normalized_c(value: float, unit: str) -> float:
    return (value - 32.0) * 5.0 / 9.0 if unit.upper() == "F" else value


def authority_index(authority: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    rows: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    duplicates: set[tuple[str, str, str]] = set()
    for row in authority.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("event_slug") or ""),
        )
        if key in rows:
            duplicates.add(key)
        rows[key] = row
    for key in duplicates:
        rows.pop(key, None)
    return rows


def clean_authority(row: Mapping[str, Any]) -> tuple[float | None, list[str]]:
    reasons: list[str] = []
    source = row.get("source_authority") or {}
    authorized = number(source.get("authorized_max_c"))
    if row.get("verdict") != "GREEN":
        reasons.append(f"authority_not_green:{row.get('verdict')}")
    if row.get("new_positive_paper_entry_allowed") is not True:
        reasons.append("authority_positive_entry_not_allowed")
    if source.get("source_conflict") is not False:
        reasons.append("authority_source_conflict")
    if source.get("potential_stale_source_conflict") is not False:
        reasons.append("authority_stale_conflict")
    if authorized is None:
        reasons.append("authority_max_missing")
    return authorized, reasons


def sorted_yes(event: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping) and str(row.get("side") or "").upper() == "YES"
    ]
    return sorted(rows, key=lambda row: (
        float("-inf") if number((row.get("bucket_interval_c") or {}).get("low")) is None
        else float(number((row.get("bucket_interval_c") or {}).get("low"))),
        float("inf") if number((row.get("bucket_interval_c") or {}).get("high")) is None
        else float(number((row.get("bucket_interval_c") or {}).get("high"))),
    ))


def exact_next_no(
    event: Mapping[str, Any], authorized: float,
) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None, str]:
    yes_rows = sorted_yes(event)
    current = [index for index, row in enumerate(yes_rows) if contains(row.get("bucket_interval_c") or {}, authorized)]
    if len(current) != 1 or current[0] + 1 >= len(yes_rows):
        return None, None, "authorized_current_or_next_bucket_missing"
    target_yes = yes_rows[current[0] + 1]
    target_interval = target_yes.get("bucket_interval_c") or {}
    if number(target_interval.get("low")) is None or number(target_interval.get("high")) is None:
        return None, None, "exact_next_bucket_is_open_tail"
    no_rows = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping)
        and str(row.get("side") or "").upper() == "NO"
        and interval_key(row.get("bucket_interval_c") or {}) == interval_key(target_interval)
    ]
    if len(no_rows) != 1:
        return None, None, "exact_next_no_book_missing_or_duplicate"
    return target_yes, no_rows[0], "exact_next_listed_bucket"


def target_probability(event: Mapping[str, Any], interval: Mapping[str, Any]) -> float | None:
    surface = event.get("probability_surface") or {}
    matches = [
        row for row in surface.get("rows") or []
        if isinstance(row, Mapping) and interval_key(row.get("interval_c") or {}) == interval_key(interval)
    ]
    return number(matches[0].get("probability")) if len(matches) == 1 else None


def upstream_high_first_seen(event: Mapping[str, Any], authorized: float) -> datetime | None:
    weather = event.get("weather") or {}
    receipt = weather.get("wu_intraday_settlement_station_observation") or {}
    evidence = receipt.get("station_day_high_water_evidence") or {}
    raw_high = number(evidence.get("station_day_max_native"))
    unit = str(receipt.get("native_unit") or event.get("market_unit") or "C")
    first_seen = parse_time(evidence.get("station_day_max_first_seen_at_utc"))
    if raw_high is not None and first_seen is not None:
        if abs(normalized_c(raw_high, unit) - authorized) <= 0.06:
            return first_seen
    return None


def market_execution(quote: Mapping[str, Any], probability_yes: float, contract: Mapping[str, Any]) -> dict[str, Any]:
    execution = contract["execution_observation"]
    fill = quote.get("fill_1usd") if isinstance(quote.get("fill_1usd"), Mapping) else {}
    shares = number(fill.get("shares"))
    average = number(fill.get("avg_price"))
    cost = number(fill.get("cost_usd"))
    minimum = number(quote.get("order_min_size"))
    reasons: list[str] = []
    if fill.get("fully_filled") is not True or cost is None or abs(cost - float(execution["stake_usd"])) > 1e-6:
        reasons.append("one_dollar_no_vwap_not_fully_filled")
    if shares is None or minimum is None or shares + 1e-9 < minimum:
        reasons.append("order_minimum_not_met")
    if average is None:
        reasons.append("no_vwap_missing")
    fee = (
        shares * float(execution["fee_rate"]) * average * (1.0 - average)
        if shares is not None and average is not None else None
    )
    total = cost + fee if cost is not None and fee is not None else None
    expected = (1.0 - probability_yes) * shares - total if shares is not None and total is not None else None
    if expected is None or expected <= 0:
        reasons.append("no_after_cost_edge_not_positive")
    return {
        "status": "EXECUTABLE" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "stake_usd": cost,
        "shares": shares,
        "average_no_vwap": average,
        "entry_fee_usd": fee,
        "entry_total_cost_usd": total,
        "expected_official_hold_pnl_usd": expected,
        "order_min_size": minimum,
        "ask_depth_usd": number(quote.get("ask_depth_usd")),
        "best_ask": number(quote.get("best_ask")),
        "book_hash": quote.get("book_hash"),
        "quote_captured_at_utc": quote.get("captured_at_utc"),
        "token_id": quote.get("token_id"),
    }


def qualifies(snapshot: Mapping[str, Any], grid: Mapping[str, Any]) -> tuple[bool, list[str]]:
    failures: list[str] = []
    checks = (
        ("no_new_high_too_short", snapshot.get("no_new_high_minutes"), grid.get("minimum_no_new_high_minutes"), ">="),
        ("cooling_too_small", snapshot.get("cooling_from_authorized_max_c"), grid.get("minimum_cooling_c"), ">="),
        ("probability_drop_too_small", snapshot.get("next_bucket_probability_drop"), grid.get("minimum_next_bucket_probability_drop"), ">="),
        ("no_vwap_too_expensive", snapshot.get("no_vwap"), grid.get("maximum_no_vwap"), "<="),
    )
    for reason, raw, threshold, operator in checks:
        value, limit = number(raw), number(threshold)
        if value is None or limit is None or (operator == ">=" and value + 1e-12 < limit) or (operator == "<=" and value > limit + 1e-12):
            failures.append(reason)
    if snapshot.get("execution_status") != "EXECUTABLE":
        failures.append("execution_not_proven")
    return not failures, failures


def passport_index(closeouts: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    result: dict[tuple[str, str], Mapping[str, Any]] = {}
    duplicates: set[tuple[str, str]] = set()
    for passport in (closeouts.get("passports") or {}).values():
        if not isinstance(passport, Mapping):
            continue
        key = (str(passport.get("station") or "").upper(), str(passport.get("market_date") or ""))
        if key in result:
            duplicates.add(key)
        result[key] = passport
    for key in duplicates:
        result.pop(key, None)
    return result


def apply_official(timelines: dict[str, Any], closeouts: Mapping[str, Any], reference: datetime) -> list[dict[str, Any]]:
    passports = passport_index(closeouts)
    events: list[dict[str, Any]] = []
    for timeline in timelines.values():
        passport = passports.get((timeline["station"], timeline["local_date"]))
        if not passport or passport.get("status") != "PROVEN" or passport.get("source_finalized") is not True:
            continue
        if passport.get("station_aligned") is not True or passport.get("date_aligned") is not True:
            continue
        maximum = number(passport.get("official_daily_max_c"))
        collected = parse_time(passport.get("collected_at_utc"))
        if maximum is None or collected is None or collected > reference:
            continue
        for name, receipt in timeline.get("grid_receipts", {}).items():
            if receipt.get("official_status") == "CLOSED_OFFICIAL":
                continue
            interval = receipt.get("target_bucket_interval_c") or {}
            no_winner = not contains(interval, maximum)
            shares = number((receipt.get("execution_receipt") or {}).get("shares"))
            total = number((receipt.get("execution_receipt") or {}).get("entry_total_cost_usd"))
            if shares is None or total is None:
                continue
            pnl = shares * (1.0 if no_winner else 0.0) - total
            receipt.update({
                "official_status": "CLOSED_OFFICIAL",
                "official_closed_at_utc": collected.isoformat(),
                "official_daily_max_c": maximum,
                "official_no_winner": no_winner,
                "official_pnl_usd": pnl,
                "passport_sha256": passport.get("passport_sha256"),
            })
            events.append({
                "event": "official_reference_grid_closed",
                "grid": name,
                "station": timeline["station"],
                "local_date": timeline["local_date"],
                "official_pnl_usd": pnl,
            })
    return events


def process_generation(
    authority: Mapping[str, Any], atomic: Mapping[str, Any], state: Mapping[str, Any],
    closeouts: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime, atomic_source: str,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    generation = str(authority.get("capture_generation_id") or "")
    captured = validate_atomic(atomic, generation, reference)
    boundary = parse_time(current["activation_boundary_utc"])
    assert boundary is not None
    timelines = {key: dict(value) for key, value in current.get("timelines", {}).items()}
    journal_events = apply_official(timelines, closeouts, reference)
    if generation == current.get("last_processed_capture_generation_id"):
        current.update({"timelines": timelines, "updated_at_utc": reference.isoformat()})
        current = seal(current)
        return current, build_report(current, contract, reference), journal_events, []
    if captured <= boundary:
        raise ValueError("early inertia attempted pre-boundary generation")

    authority_rows = authority_index(authority)
    rejections: Counter[str] = Counter()
    snapshot_rows: list[dict[str, Any]] = []
    new_receipts = 0
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        station = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        event_slug = str(event.get("event_slug") or "")
        key = (station, local_date, event_slug)
        authority_row = authority_rows.get(key)
        if authority_row is None:
            rejections["authority_row_missing_or_duplicate"] += 1
            continue
        authorized, authority_reasons = clean_authority(authority_row)
        if authority_reasons or authorized is None:
            rejections["settlement_authority_not_clean"] += 1
            continue
        target_yes, target_no, target_reason = exact_next_no(event, authorized)
        if target_yes is None or target_no is None:
            rejections[target_reason] += 1
            continue
        interval = dict(target_yes.get("bucket_interval_c") or {})
        probability = target_probability(event, interval)
        if probability is None:
            rejections["target_probability_missing"] += 1
            continue
        current_temp = number((event.get("weather") or {}).get("current_temp_c"))
        if current_temp is None:
            rejections["current_temperature_missing"] += 1
            continue
        timeline_id = f"{station}|{local_date}"
        timeline = timelines.get(timeline_id)
        target_identity = f"{target_no.get('token_id')}|{interval_key(interval)}"
        if timeline is None:
            timeline = {
                "timeline_id": timeline_id,
                "station": station,
                "local_date": local_date,
                "event_slug": event_slug,
                "first_observed_at_utc": captured.isoformat(),
                "grid_receipts": {},
                "target_epochs": 0,
                "snapshot_count": 0,
            }
        if timeline.get("current_target_identity") != target_identity:
            upstream_seen = upstream_high_first_seen(event, authorized)
            first_seen = max(upstream_seen, boundary) if upstream_seen is not None else captured
            timeline.update({
                "current_target_identity": target_identity,
                "current_authorized_max_c": authorized,
                "current_target_bucket_label": target_no.get("bucket_label"),
                "current_target_bucket_market_unit": target_no.get("bucket_market_unit"),
                "current_target_bucket_interval_c": interval,
                "current_target_token_id": target_no.get("token_id"),
                "target_epoch_started_at_utc": captured.isoformat(),
                "authorized_max_first_seen_at_utc": first_seen.isoformat(),
                "baseline_target_probability": probability,
                "minimum_no_vwap": None,
                "first_market_reprice_at_utc": None,
                "target_epochs": int(timeline.get("target_epochs") or 0) + 1,
            })
        first_seen = parse_time(timeline.get("authorized_max_first_seen_at_utc")) or captured
        execution = market_execution(target_no, probability, contract)
        no_vwap = number(execution.get("average_no_vwap"))
        previous_min = number(timeline.get("minimum_no_vwap"))
        minimum_no_vwap = min(value for value in (previous_min, no_vwap) if value is not None) if any(
            value is not None for value in (previous_min, no_vwap)
        ) else None
        baseline_probability = number(timeline.get("baseline_target_probability"))
        snapshot = {
            "schema_version": "early_inertia_causal_snapshot_v1",
            "capture_generation_id": generation,
            "captured_at_utc": captured.isoformat(),
            "atomic_source": atomic_source,
            "timeline_id": timeline_id,
            "station": station,
            "local_date": local_date,
            "event_slug": event_slug,
            "settlement_authorized_max_c": authorized,
            "current_temp_c": current_temp,
            "cooling_from_authorized_max_c": authorized - current_temp,
            "authorized_max_first_seen_at_utc": first_seen.isoformat(),
            "no_new_high_minutes": max(0.0, (captured - first_seen).total_seconds() / 60.0),
            "target_bucket_label": target_no.get("bucket_label"),
            "target_bucket_market_unit": target_no.get("bucket_market_unit"),
            "target_bucket_interval_c": interval,
            "target_probability": probability,
            "baseline_target_probability": baseline_probability,
            "next_bucket_probability_drop": (
                baseline_probability - probability if baseline_probability is not None else None
            ),
            "no_vwap": no_vwap,
            "minimum_no_vwap_so_far": minimum_no_vwap,
            "execution_status": execution.get("status"),
            "execution_reasons": execution.get("reasons"),
            "execution_receipt": execution,
            "authority_receipt": {
                "verdict": authority_row.get("verdict"),
                "basis": (authority_row.get("source_authority") or {}).get("basis"),
                "source_conflict": False,
                "potential_stale_source_conflict": False,
            },
            "grid_qualification": {},
            "safety": dict(SAFETY),
        }
        for name, grid in contract["reference_grid"].items():
            qualified, failures = qualifies(snapshot, grid)
            snapshot["grid_qualification"][name] = {"qualified": qualified, "failures": failures}
            if qualified and name not in timeline.get("grid_receipts", {}):
                receipt = {
                    "schema_version": "early_inertia_reference_grid_receipt_v1",
                    "grid": name,
                    "timeline_id": timeline_id,
                    "signal_at_utc": captured.isoformat(),
                    "capture_generation_id": generation,
                    "station": station,
                    "local_date": local_date,
                    "event_slug": event_slug,
                    "settlement_authorized_max_c": authorized,
                    "target_bucket_label": target_no.get("bucket_label"),
                    "target_bucket_market_unit": target_no.get("bucket_market_unit"),
                    "target_bucket_interval_c": interval,
                    "causal_features": {
                        key: snapshot[key] for key in (
                            "current_temp_c", "cooling_from_authorized_max_c", "no_new_high_minutes",
                            "target_probability", "baseline_target_probability",
                            "next_bucket_probability_drop", "no_vwap",
                        )
                    },
                    "execution_receipt": execution,
                    "official_status": "PENDING_OFFICIAL_SETTLEMENT",
                    "first_market_reprice_at_utc": None,
                    "lead_minutes_to_market_reprice": None,
                    "decision_influence": False,
                }
                timeline.setdefault("grid_receipts", {})[name] = receipt
                new_receipts += 1
                journal_events.append({"event": "reference_grid_receipt_frozen", **receipt})

        reprice = contract["market_reprice_observation"]
        for receipt in timeline.get("grid_receipts", {}).values():
            if receipt.get("first_market_reprice_at_utc") is not None or no_vwap is None:
                continue
            entry_vwap = number((receipt.get("execution_receipt") or {}).get("average_no_vwap"))
            signal_at = parse_time(receipt.get("signal_at_utc"))
            if entry_vwap is None or signal_at is None or captured <= signal_at:
                continue
            absolute = no_vwap - entry_vwap
            multiple = no_vwap / entry_vwap if entry_vwap > 0 else None
            if absolute + 1e-12 >= float(reprice["minimum_absolute_no_vwap_increase"]) or (
                multiple is not None and multiple + 1e-12 >= float(reprice["minimum_no_vwap_multiple"])
            ):
                receipt["first_market_reprice_at_utc"] = captured.isoformat()
                receipt["lead_minutes_to_market_reprice"] = (captured - signal_at).total_seconds() / 60.0
                receipt["market_reprice_no_vwap"] = no_vwap
                journal_events.append({
                    "event": "market_reprice_observed",
                    "grid": receipt.get("grid"),
                    "timeline_id": timeline_id,
                    "at_utc": captured.isoformat(),
                    "lead_minutes": receipt["lead_minutes_to_market_reprice"],
                })
        timeline.update({
            "minimum_no_vwap": minimum_no_vwap,
            "last_snapshot": snapshot,
            "last_observed_at_utc": captured.isoformat(),
            "snapshot_count": int(timeline.get("snapshot_count") or 0) + 1,
        })
        timelines[timeline_id] = timeline
        snapshot_rows.append(snapshot)

    journal_events.extend(apply_official(timelines, closeouts, reference))
    current.update({
        "timelines": timelines,
        "last_processed_capture_generation_id": generation,
        "last_generation_diagnostics": {
            "capture_generation_id": generation,
            "status": "PROCESSED_ALIGNED_GENERATION",
            "atomic_source": atomic_source,
            "causal_snapshots": len(snapshot_rows),
            "new_reference_grid_receipts": new_receipts,
            "rejection_counts": dict(sorted(rejections.items())),
        },
        "updated_at_utc": reference.isoformat(),
    })
    current = seal(current)
    return current, build_report(current, contract, reference, snapshot_rows), journal_events, snapshot_rows


def line_summary(timelines: Iterable[Mapping[str, Any]], grid: str) -> dict[str, Any]:
    receipts = [
        timeline.get("grid_receipts", {}).get(grid)
        for timeline in timelines
        if isinstance(timeline.get("grid_receipts", {}).get(grid), Mapping)
    ]
    closed = [row for row in receipts if row.get("official_status") == "CLOSED_OFFICIAL"]
    pnls = [number(row.get("official_pnl_usd")) or 0.0 for row in closed]
    largest = max([value for value in pnls if value > 0], default=0.0)
    capital = sum(number((row.get("execution_receipt") or {}).get("entry_total_cost_usd")) or 0.0 for row in receipts)
    leads = [number(row.get("lead_minutes_to_market_reprice")) for row in receipts]
    leads = [value for value in leads if value is not None]
    return {
        "receipts": len(receipts),
        "entry_capital_usd": round(capital, 8),
        "official_closed": len(closed),
        "official_pending": len(receipts) - len(closed),
        "wins": sum((number(row.get("official_pnl_usd")) or 0.0) > 0 for row in closed),
        "losses": sum((number(row.get("official_pnl_usd")) or 0.0) <= 0 for row in closed),
        "official_pnl_usd": round(sum(pnls), 8),
        "largest_positive_case_usd": round(largest, 8),
        "pnl_without_largest_positive_case_usd": round(sum(pnls) - largest, 8),
        "market_reprice_observed": len(leads),
        "median_lead_minutes": sorted(leads)[len(leads) // 2] if leads else None,
        "profit_proven": False,
        "decision_influence": False,
    }


def build_report(
    state: Mapping[str, Any], contract: Mapping[str, Any], reference: datetime,
    recent_snapshots: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    timelines = list(state.get("timelines", {}).values())
    lines = {name: line_summary(timelines, name) for name in contract["reference_grid"]}
    closed_station_days = {
        (row.get("station"), row.get("local_date"))
        for timeline in timelines
        for row in timeline.get("grid_receipts", {}).values()
        if row.get("official_status") == "CLOSED_OFFICIAL"
    }
    repriced_station_days = {
        (row.get("station"), row.get("local_date"))
        for timeline in timelines
        for row in timeline.get("grid_receipts", {}).values()
        if row.get("first_market_reprice_at_utc") is not None
    }
    minimum_closed = int(contract["reporting"]["minimum_independent_official_closes_for_rule_selection"])
    minimum_repriced = int(contract["reporting"]["minimum_pre_reprice_executable_windows_for_rule_selection"])
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "last_processed_capture_generation_id": state.get("last_processed_capture_generation_id"),
        "last_generation_diagnostics": dict(state.get("last_generation_diagnostics") or {}),
        "timelines": len(timelines),
        "reference_grid_lines": lines,
        "review": {
            "independent_official_station_days_closed": len(closed_station_days),
            "pre_reprice_executable_station_days": len(repriced_station_days),
            "minimum_official_closes_required": minimum_closed,
            "minimum_pre_reprice_windows_required": minimum_repriced,
            "status": (
                "RULE_SELECTION_REVIEWABLE_NOT_PROMOTED"
                if len(closed_station_days) >= minimum_closed and len(repriced_station_days) >= minimum_repriced
                else "COLLECTING"
            ),
            "profit_proven": False,
        },
        "legacy_reference": dict(contract.get("legacy_reference") or {}),
        "aggregation_contract": {
            "reference_grid_lines_overlap_and_are_not_additive": True,
            "not_additive_with_cycle4_or_any_other_strategy": True,
            "official_results_and_open_observations_are_separate": True,
        },
        "recent_snapshots": (recent_snapshots or [])[-50:],
        "safety": dict(SAFETY),
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    reference = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    authority = read_json(args.source_authority)
    generation, _ = validate_authority(authority, reference)
    atomic, atomic_source = select_atomic(args.atomic, args.atomic_archive_dir, generation)
    output_dir = args.output_dir
    state_path = output_dir / "state.json"
    latest_path = output_dir / "latest.json"
    if not atomic:
        existing = read_json(state_path)
        if existing:
            state = validate_state(existing, contract_sha256)
            state["last_generation_diagnostics"] = {
                "capture_generation_id": generation,
                "status": "WAITING_FOR_ALIGNED_GENERATION",
                "atomic_source": atomic_source,
            }
            state["updated_at_utc"] = reference.isoformat()
            state = seal(state)
            report = build_report(state, contract, reference)
            atomic_json(state_path, state)
            atomic_json(latest_path, report)
            return report
        raise ValueError("early inertia aligned atomic generation unavailable at activation")
    validate_atomic(atomic, generation, reference)
    closeouts = read_json(args.official_closeouts)
    if not state_path.exists():
        state = initialize_state(generation, contract_sha256, reference)
        report = build_report(state, contract, reference)
        atomic_json(state_path, state)
        atomic_json(latest_path, report)
        return report
    state = read_json(state_path)
    updated, report, journal_events, snapshot_rows = process_generation(
        authority, atomic, state, closeouts, contract, contract_sha256,
        reference=reference, atomic_source=atomic_source,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    append_jsonl(output_dir / f"timeline_{reference.date().isoformat()}.jsonl", snapshot_rows)
    append_jsonl(output_dir / f"events_{reference.date().isoformat()}.jsonl", journal_events)
    atomic_json(state_path, updated)
    atomic_json(latest_path, report)
    return report


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser()
    value.add_argument("--contract", type=Path, required=True)
    value.add_argument("--atomic", type=Path, required=True)
    value.add_argument("--atomic-archive-dir", type=Path, required=True)
    value.add_argument("--source-authority", type=Path, required=True)
    value.add_argument("--official-closeouts", type=Path, required=True)
    value.add_argument("--output-dir", type=Path, required=True)
    return value


def main() -> int:
    report = run(parser().parse_args())
    diagnostic = report.get("last_generation_diagnostics") or {}
    print(canonical({
        "schema_version": report.get("schema_version"),
        "activation_boundary_utc": report.get("activation_boundary_utc"),
        "status": diagnostic.get("status"),
        "capture_generation_id": diagnostic.get("capture_generation_id"),
        "timelines": report.get("timelines"),
        "reference_grid_lines": report.get("reference_grid_lines"),
        "review": report.get("review"),
        "safety": report.get("safety"),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
