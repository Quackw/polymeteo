#!/usr/bin/env python3
"""Forward-only counterfactual guard for late upper-bucket re-entry.

The observer never changes Cycle 4.  It records whether a newly created Cycle 4
entry would have been quarantined after the reached bucket became settlement-
authorized, cooled, and market-locked.  Existing entries are baselined out.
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
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
STATE_SCHEMA = "post_lock_upper_reentry_guard_shadow_state_v1"
REPORT_SCHEMA = "post_lock_upper_reentry_guard_shadow_report_v1"
LAB_SCHEMA = "weather_reprice_strategy_lab_state_v1"
ATOMIC_SCHEMA = "atomic_probability_passport_v1"
MIN_OFFICIAL_CLOSES = 20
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
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def select_atomic_for_lab(
    lab: Mapping[str, Any], latest: Mapping[str, Any], archive_dir: Path | None,
) -> dict[str, Any]:
    """Select the immutable atomic snapshot consumed by the slower lab run."""

    generation = str(lab.get("last_capture_generation_id") or "")
    if generation and str(latest.get("capture_generation_id") or "") == generation:
        return dict(latest)
    if not generation or archive_dir is None:
        return dict(latest)
    archived = read_gzip_json(archive_dir / f"{generation}.json.gz")
    if str(archived.get("capture_generation_id") or "") != generation:
        return dict(latest)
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
            stream.write((canonical(row) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def _unsigned(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    result = _unsigned(state)
    result["state_integrity_sha256"] = digest(result)
    return result


def _source_safety(value: Mapping[str, Any], *, shadow: bool) -> None:
    safety = value.get("safety") or {}
    if safety.get("paper_only") is not True:
        raise ValueError("source paper safety mismatch")
    if shadow and safety.get("shadow_only") is not True:
        raise ValueError("source shadow safety mismatch")
    for key in ("decision_influence", "orders_sent", "telegram_sent", "live_changed", "risk_changed"):
        if safety.get(key) is not False:
            raise ValueError(f"source safety mismatch: {key}")


def validate_inputs(lab: Mapping[str, Any], atomic: Mapping[str, Any], *, reference: datetime) -> tuple[str, str]:
    if lab.get("schema_version") != LAB_SCHEMA:
        raise ValueError("lab state schema mismatch")
    if atomic.get("schema_version") != ATOMIC_SCHEMA or atomic.get("snapshot_status") != "complete":
        raise ValueError("atomic passport contract mismatch")
    _source_safety(lab, shadow=True)
    _source_safety(atomic, shadow=False)
    lab_generation = str(lab.get("last_capture_generation_id") or "")
    atomic_generation = str(atomic.get("capture_generation_id") or "")
    if not lab_generation or not atomic_generation:
        raise ValueError("capture generation missing")
    captured = parse_time(atomic.get("captured_at_utc"))
    if captured is None or captured > reference or (reference - captured).total_seconds() > 900:
        raise ValueError("atomic passport stale or future")
    return lab_generation, atomic_generation


def _positions(lab: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for container_name in ("active_positions", "closed_positions"):
        container = lab.get(container_name) or {}
        values = container.values() if isinstance(container, Mapping) else container
        for raw in values or []:
            if not isinstance(raw, Mapping):
                continue
            group = str(raw.get("entry_group_id") or "")
            if not group:
                continue
            candidate = dict(raw)
            previous = result.get(group)
            if previous is None or candidate.get("status") == "ACTIVE":
                result[group] = candidate
    return result


def initialize_state(
    lab: Mapping[str, Any], atomic: Mapping[str, Any], contract_hash: str, *, reference: datetime,
) -> dict[str, Any]:
    lab_generation, atomic_generation = validate_inputs(lab, atomic, reference=reference)
    return seal({
        "schema_version": STATE_SCHEMA,
        "activation_boundary_utc": reference.isoformat(),
        "contract_sha256": contract_hash,
        "baseline_lab_capture_generation_id": lab_generation,
        "baseline_atomic_capture_generation_id": atomic_generation,
        "last_processed_capture_generation_id": atomic_generation if lab_generation == atomic_generation else None,
        "seen_entry_group_ids": sorted(_positions(lab)),
        "decisions": {},
        "updated_at_utc": reference.isoformat(),
        "last_generation_diagnostics": {
            "status": "BASELINE_EXCLUDES_PREEXISTING_ENTRIES",
            "preexisting_entry_groups": len(_positions(lab)),
        },
        "safety": dict(SAFETY),
    })


def validate_state(state: Mapping[str, Any], contract_hash: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("post-lock guard state contract mismatch")
    if state.get("contract_sha256") != contract_hash:
        raise ValueError("post-lock guard frozen contract mismatch")
    if state.get("state_integrity_sha256") != digest(_unsigned(state)):
        raise ValueError("post-lock guard state integrity mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("post-lock guard activation boundary invalid")
    if not isinstance(state.get("seen_entry_group_ids"), list) or not isinstance(state.get("decisions"), Mapping):
        raise ValueError("post-lock guard state collections invalid")
    return dict(state)


def _contains(interval: Mapping[str, Any], value: float) -> bool:
    low, high = number(interval.get("low")), number(interval.get("high"))
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def _event_index(atomic: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    result: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        key = (
            str(event.get("icao") or "").upper(),
            str(event.get("local_date") or ""),
            str(event.get("event_slug") or ""),
        )
        if all(key):
            result[key] = event
    return result


def _yes_quotes(event: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping) and row.get("side") == "YES" and row.get("present") is True
    ]


def _high_water_time(weather: Mapping[str, Any]) -> datetime | None:
    wu = weather.get("wu_intraday_settlement_station_observation") or {}
    evidence = wu.get("station_day_high_water_evidence") or {}
    value = evidence.get("station_day_max_observed_at_utc") or wu.get("station_day_max_observed_at_utc")
    if value:
        return parse_time(value)
    aviation = weather.get("aviation_context") or {}
    evidence = aviation.get("station_day_high_water_evidence") or {}
    return parse_time(evidence.get("high_water_observation_utc"))


def _clean_authority(position: Mapping[str, Any]) -> tuple[Mapping[str, Any] | None, float | None]:
    receipt = position.get("source_authority_receipt") or {}
    verdict = receipt.get("verdict") or receipt.get("audit_verdict")
    maximum = number(receipt.get("authorized_max_c"))
    clean = (
        verdict == "GREEN"
        and receipt.get("source_conflict") is False
        and receipt.get("potential_stale_source_conflict") is False
        and receipt.get("new_positive_paper_entry_allowed", True) is True
        and maximum is not None
    )
    return (receipt, maximum) if clean else (None, None)


def evaluate_entry(
    position: Mapping[str, Any], event: Mapping[str, Any], atomic_generation: str,
    contract: Mapping[str, Any], *, boundary: datetime,
) -> tuple[dict[str, Any] | None, str]:
    guard = contract.get("guard") or {}
    entered = parse_time(position.get("entry_at_utc"))
    if entered is None or entered <= boundary:
        return None, "pre_boundary_or_invalid_entry_clock"
    if str(position.get("status") or "") not in set(guard.get("eligible_entry_statuses") or []):
        return None, "entry_status_not_eligible"
    if str(position.get("entry_capture_generation_id") or "") != atomic_generation:
        return None, "causal_entry_generation_not_current"
    receipt, authorized_max = _clean_authority(position)
    if receipt is None or authorized_max is None:
        return None, "settlement_authority_not_clean"
    if str(receipt.get("capture_generation_id") or "") != atomic_generation:
        return None, "authority_generation_mismatch"
    quotes = _yes_quotes(event)
    candidate = next((row for row in quotes if str(row.get("token_id") or "") == str(position.get("token_id") or "")), None)
    reached = next((row for row in quotes if _contains(row.get("bucket_interval_c") or {}, authorized_max)), None)
    if candidate is None or reached is None or candidate is reached:
        return None, "candidate_or_reached_quote_missing"
    reached_high = number((reached.get("bucket_interval_c") or {}).get("high"))
    candidate_low = number((candidate.get("bucket_interval_c") or {}).get("low"))
    reached_unit = number(reached.get("bucket_market_unit"))
    candidate_unit = number(candidate.get("bucket_market_unit"))
    if (
        reached_high is None or candidate_low is None or abs(reached_high - candidate_low) > 1e-9
        or reached_unit is None or candidate_unit is None or candidate_unit <= reached_unit
    ):
        return None, "not_exact_next_listed_bucket"
    reached_bid = number(reached.get("best_bid"))
    reached_depth = number(reached.get("bid_depth_usd"))
    if reached_bid is None or reached_bid < float(guard["minimum_reached_bucket_best_bid"]):
        return None, "reached_bucket_not_market_locked"
    if reached_depth is None or reached_depth < float(guard["minimum_reached_bucket_bid_depth_usd"]):
        return None, "reached_bucket_bid_depth_insufficient"
    weather = event.get("weather") or {}
    current_temp = number(weather.get("current_temp_c"))
    if current_temp is None or authorized_max - current_temp < float(guard["minimum_cooling_from_authorized_max_c"]):
        return None, "cooling_not_proven"
    high_water_at = _high_water_time(weather)
    captured = parse_time(event.get("captured_at_utc")) or parse_time(candidate.get("captured_at_utc"))
    if high_water_at is None or captured is None or captured < high_water_at:
        return None, "high_water_clock_not_proven"
    high_water_age = (captured - high_water_at).total_seconds() / 60.0
    if high_water_age < float(guard["minimum_minutes_since_high_water"]):
        return None, "high_water_too_recent"
    shares = number(position.get("shares"))
    cost = number(position.get("entry_total_cost_usd"))
    if shares is None or shares <= 0 or cost is None or cost <= 0:
        return None, "entry_economics_invalid"
    group = str(position.get("entry_group_id") or "")
    return {
        "schema_version": "post_lock_upper_reentry_guard_decision_v1",
        "decision_id": digest({"entry_group_id": group, "contract_sha256": digest(contract)}),
        "entry_group_id": group,
        "classification": "WOULD_QUARANTINE_POST_LOCK_UPPER_REENTRY",
        "status": "PENDING_OFFICIAL_SETTLEMENT",
        "station": str(position.get("station") or "").upper(),
        "local_date": position.get("local_date"),
        "event_slug": position.get("event_slug"),
        "entry_at_utc": entered.isoformat(),
        "capture_generation_id": atomic_generation,
        "signal_family": position.get("signal_family"),
        "candidate": {
            "bucket_label": position.get("bucket_label"),
            "bucket_market_unit": position.get("bucket_market_unit"),
            "bucket_interval_c": dict(position.get("bucket_interval_c") or {}),
            "token_id": position.get("token_id"),
            "entry_average_ask": number(position.get("entry_average_ask")),
            "entry_shares": shares,
            "entry_total_cost_usd": cost,
        },
        "reached_lock": {
            "authorized_max_c": authorized_max,
            "bucket_label": reached.get("bucket_label"),
            "bucket_market_unit": reached.get("bucket_market_unit"),
            "bucket_interval_c": dict(reached.get("bucket_interval_c") or {}),
            "best_bid": reached_bid,
            "bid_depth_usd": reached_depth,
            "current_temp_c": current_temp,
            "cooling_from_max_c": authorized_max - current_temp,
            "high_water_observed_at_utc": high_water_at.isoformat(),
            "minutes_since_high_water": high_water_age,
        },
        "source_authority_receipt": dict(receipt),
        "official_counterfactual": None,
        **SAFETY,
    }, "would_quarantine"


def _passport_index(closeouts: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    passports = closeouts.get("passports") or {}
    return {str(key): value for key, value in passports.items() if isinstance(value, Mapping)}


def _resolve(decision: Mapping[str, Any], passport: Mapping[str, Any], *, reference: datetime) -> dict[str, Any] | None:
    if (
        passport.get("status") != "PROVEN" or passport.get("source_finalized") is not True
        or passport.get("station_aligned") is not True or passport.get("date_aligned") is not True
        or str(passport.get("station") or "").upper() != decision.get("station")
        or str(passport.get("market_date") or "") != decision.get("local_date")
    ):
        return None
    actual = number(passport.get("official_daily_max_c"))
    collected = parse_time(passport.get("collected_at_utc"))
    entered = parse_time(decision.get("entry_at_utc"))
    if actual is None or collected is None or entered is None or collected < entered or collected > reference:
        return None
    authorized = number((decision.get("reached_lock") or {}).get("authorized_max_c"))
    if authorized is None or actual < authorized - 1e-9:
        return {**dict(decision), "status": "QUARANTINED_SOURCE_CONTRADICTION"}
    candidate = decision.get("candidate") or {}
    won = _contains(candidate.get("bucket_interval_c") or {}, actual)
    shares, cost = float(candidate["entry_shares"]), float(candidate["entry_total_cost_usd"])
    original_hold_pnl = (shares if won else 0.0) - cost
    return {
        **dict(decision),
        "status": "CLOSED_OFFICIAL",
        "official_counterfactual": {
            "status": "PROVEN",
            "closed_at_utc": collected.isoformat(),
            "official_daily_max_c": actual,
            "original_entry_won": won,
            "original_official_hold_pnl_usd": original_hold_pnl,
            "guard_delta_vs_original_hold_usd": -original_hold_pnl,
            "passport_sha256": passport.get("passport_sha256"),
        },
    }


def build_report(state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    decisions = list((state.get("decisions") or {}).values())
    closed = [row for row in decisions if row.get("status") == "CLOSED_OFFICIAL"]
    pending = [row for row in decisions if row.get("status") == "PENDING_OFFICIAL_SETTLEMENT"]
    deltas = [float(row["official_counterfactual"]["guard_delta_vs_original_hold_usd"]) for row in closed]
    largest = max([value for value in deltas if value > 0], default=0.0)
    reasons = []
    if len(closed) < MIN_OFFICIAL_CLOSES:
        reasons.append("minimum_official_closes_not_reached")
    if pending:
        reasons.append("official_settlement_pending")
    if not deltas or sum(deltas) <= 0:
        reasons.append("guard_delta_not_positive")
    if deltas and sum(deltas) - largest < 0:
        reasons.append("guard_delta_without_largest_case_negative")
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "last_processed_capture_generation_id": state.get("last_processed_capture_generation_id"),
        "summary": {
            "would_quarantine": len(decisions),
            "counterfactual_original_entry_capital_usd": round(sum(number((row.get("candidate") or {}).get("entry_total_cost_usd")) or 0 for row in decisions), 8),
            "official_closed": len(closed),
            "official_pending": len(pending),
            "guard_delta_vs_original_hold_usd": round(sum(deltas), 8),
            "largest_positive_case_usd": round(largest, 8),
            "guard_delta_without_largest_positive_case_usd": round(sum(deltas) - largest, 8),
            "review_status": "REVIEWABLE" if not reasons else "COLLECTING",
            "review_reasons": reasons,
            "profit_proven": False,
        },
        "recent_decisions": sorted(decisions, key=lambda row: str(row.get("entry_at_utc") or ""), reverse=True)[:50],
        "last_generation_diagnostics": dict(state.get("last_generation_diagnostics") or {}),
        "aggregation_contract": {
            "counterfactual_only": True,
            "not_additive_with_cycle4_or_other_shadow_lines": True,
            "official_hold_not_realized_tp": True,
            "model_promotion_allowed": False,
        },
        "safety": dict(SAFETY),
    }


def process_cycle(
    lab: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any], state: Mapping[str, Any],
    contract: Mapping[str, Any], contract_hash: str, *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_hash)
    lab_generation, atomic_generation = validate_inputs(lab, atomic, reference=reference)
    if lab_generation != atomic_generation:
        current = seal({
            **_unsigned(current),
            "last_generation_diagnostics": {
                "status": "WAITING_FOR_ALIGNED_GENERATION",
                "lab_capture_generation_id": lab_generation,
                "atomic_capture_generation_id": atomic_generation,
            },
            "updated_at_utc": reference.isoformat(),
        })
        return current, build_report(current, reference=reference), []
    boundary = parse_time(current["activation_boundary_utc"])
    assert boundary is not None
    seen = set(str(value) for value in current.get("seen_entry_group_ids") or [])
    positions = _positions(lab)
    unseen = [row for group, row in positions.items() if group not in seen]
    events: list[dict[str, Any]] = []
    decisions = {str(key): dict(value) for key, value in (current.get("decisions") or {}).items() if isinstance(value, Mapping)}
    event_index = _event_index(atomic)
    counts: dict[str, int] = {}
    rejections: list[dict[str, Any]] = []
    for position in sorted(unseen, key=lambda row: str(row.get("entry_at_utc") or "")):
        group = str(position.get("entry_group_id") or "")
        seen.add(group)
        key = (
            str(position.get("station") or "").upper(),
            str(position.get("local_date") or ""),
            str(position.get("event_slug") or ""),
        )
        event = event_index.get(key)
        if event is None:
            decision, reason = None, "atomic_event_missing"
        else:
            decision, reason = evaluate_entry(position, event, atomic_generation, contract, boundary=boundary)
        counts[reason] = counts.get(reason, 0) + 1
        if decision is not None:
            decisions[group] = decision
            events.append({"event": "post_lock_upper_reentry_would_quarantine", **decision})
        else:
            rejections.append({
                "entry_group_id": group,
                "station": position.get("station"),
                "local_date": position.get("local_date"),
                "bucket_label": position.get("bucket_label"),
                "classification": reason,
            })
    passports = _passport_index(closeouts)
    for group, decision in list(decisions.items()):
        if decision.get("status") != "PENDING_OFFICIAL_SETTLEMENT":
            continue
        key = f"{decision.get('station')}|{decision.get('local_date')}"
        resolved = _resolve(decision, passports.get(key) or {}, reference=reference)
        if resolved is not None:
            decisions[group] = resolved
            events.append({"event": "post_lock_guard_official_resolution", **resolved})
    next_state = seal({
        **_unsigned(current),
        "last_processed_capture_generation_id": atomic_generation,
        "seen_entry_group_ids": sorted(seen),
        "decisions": decisions,
        "last_generation_diagnostics": {
            "status": "PROCESSED_ALIGNED_GENERATION",
            "capture_generation_id": atomic_generation,
            "new_entry_groups_seen": len(unseen),
            "would_quarantine": sum(event.get("event") == "post_lock_upper_reentry_would_quarantine" for event in events),
            "classification_counts": dict(sorted(counts.items())),
            "recent_non_guard_entries": rejections[-50:],
        },
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, reference=reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/post_lock_upper_reentry_guard_shadow_v1.json")
    parser.add_argument("--lab-state", type=Path, default=ROOT / "outputs/weather_reprice_strategy_lab_v1/state.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--atomic-archive-dir", type=Path, default=ROOT / "outputs/atomic_probability_passport/archive")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/post_lock_upper_reentry_guard_shadow_v1")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract = read_json(args.contract)
    contract_hash = digest(contract)
    lab = read_json(args.lab_state)
    atomic = select_atomic_for_lab(lab, read_json(args.atomic), args.atomic_archive_dir)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        state = initialize_state(lab, atomic, contract_hash, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", build_report(state, reference=now))
        print(canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        lab, atomic, read_json(args.official_closeouts), read_json(state_path), contract, contract_hash, reference=now,
    )
    append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({"journal_events": len(events), "summary": report["summary"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
