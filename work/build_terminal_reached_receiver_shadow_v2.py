#!/usr/bin/env python3
"""Strict forward-only terminal reached-bucket paper receiver.

Version 1 proved that ``reached`` alone is not the same as ``terminal``.  This
observer keeps settlement authority responsible for bucket identity, while a
fresh aviation observation may only prove negative thermal direction.  It
opens at most one fixed-$1 shadow position per station/day and never changes
Cycle 4 or any production decision path.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = "terminal_reached_receiver_contract_v2"
STATE_SCHEMA = "terminal_reached_receiver_state_v2"
REPORT_SCHEMA = "terminal_reached_receiver_report_v2"
ARCHITECTURE_SCHEMA = "weather_architecture_repair_shadow_report_v4"
ATOMIC_SCHEMA = "atomic_probability_passport_v1"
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


class GenerationAlignmentPending(ValueError):
    """Valid upstream reports have not published the same generation yet."""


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
        raise ValueError("terminal receiver v2 contract mismatch")
    entry = contract.get("entry") or {}
    if entry.get("required_phase") != "AFTER_EXPECTED_WINDOW":
        raise ValueError("terminal receiver v2 phase contract mismatch")
    if entry.get("required_fifth_layer_verdict") != "COOLING_STARTED":
        raise ValueError("terminal receiver v2 verdict contract mismatch")
    if number(entry.get("minimum_cooling_from_authorized_high_c")) is None:
        raise ValueError("terminal receiver v2 cooling threshold missing")
    if number(entry.get("minimum_high_water_age_minutes")) is None:
        raise ValueError("terminal receiver v2 high-water age missing")
    reporting = contract.get("reporting") or {}
    if reporting.get("official_hold_only") is not True:
        raise ValueError("terminal receiver v2 accounting contract mismatch")
    return contract, digest(contract)


def validate_state(state: Mapping[str, Any], contract_sha256: str) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("terminal receiver v2 state contract mismatch")
    if state.get("contract_sha256") != contract_sha256:
        raise ValueError("terminal receiver v2 contract changed after activation")
    if state.get("state_integrity_sha256") != digest(unsigned(state)):
        raise ValueError("terminal receiver v2 state integrity mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("terminal receiver v2 activation boundary invalid")
    if not isinstance(state.get("positions"), Mapping):
        raise ValueError("terminal receiver v2 positions invalid")
    return dict(state)


def _upstream_safety(value: Mapping[str, Any], *, require_shadow: bool) -> bool:
    safety = value.get("safety") or {}
    return bool(
        safety.get("paper_only") is True
        and (not require_shadow or safety.get("shadow_only") is True)
        and all(
            safety.get(key) is False
            for key in ("decision_influence", "orders_sent", "telegram_sent", "live_changed", "risk_changed")
        )
    )


def validate_inputs(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract: Mapping[str, Any],
    *, reference: datetime, fresh: bool,
) -> tuple[str, datetime]:
    if architecture.get("schema_version") != ARCHITECTURE_SCHEMA:
        raise ValueError("terminal receiver v2 architecture schema mismatch")
    if atomic.get("schema_version") != ATOMIC_SCHEMA or atomic.get("snapshot_status") != "complete":
        raise ValueError("terminal receiver v2 atomic snapshot incomplete")
    generation = str(atomic.get("capture_generation_id") or "")
    if not generation or str(architecture.get("capture_generation_id") or "") != generation:
        raise GenerationAlignmentPending("terminal receiver v2 generation mismatch")
    generated = parse_time(architecture.get("generated_at_utc"))
    captured = parse_time(atomic.get("captured_at_utc"))
    if generated is None or captured is None or captured > generated or generated > reference:
        raise ValueError("terminal receiver v2 causal clocks invalid")
    maximum_age = float(contract["entry"]["maximum_architecture_age_seconds"])
    if fresh and (reference - generated).total_seconds() > maximum_age:
        raise ValueError("terminal receiver v2 architecture stale")
    if not _upstream_safety(architecture, require_shadow=True) or not _upstream_safety(
        atomic, require_shadow=False,
    ):
        raise ValueError("terminal receiver v2 upstream safety mismatch")
    return generation, captured


def initialize_state(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], contract: Mapping[str, Any],
    contract_sha256: str, *, reference: datetime,
) -> dict[str, Any]:
    generation, _ = validate_inputs(architecture, atomic, contract, reference=reference, fresh=True)
    return seal({
        "schema_version": STATE_SCHEMA,
        "cohort_id": "terminal_reached_receiver_shadow_v2",
        "activation_boundary_utc": reference.isoformat(),
        "baseline_capture_generation_id": generation,
        "last_processed_capture_generation_id": generation,
        "contract_sha256": contract_sha256,
        "positions": {},
        "last_generation_diagnostics": {
            "capture_generation_id": generation,
            "status": "BASELINED_NO_BACKFILL",
        },
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def _event_index(atomic: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    result: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    duplicates: set[tuple[str, str, str]] = set()
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        key = (
            str(event.get("icao") or "").upper(),
            str(event.get("local_date") or ""),
            str(event.get("event_slug") or ""),
        )
        if key in result:
            duplicates.add(key)
        result[key] = event
    for key in duplicates:
        result.pop(key, None)
    return result


def _clean_authority(row: Mapping[str, Any]) -> bool:
    authority = row.get("source_authority_receipt") or {}
    return bool(
        authority.get("audit_verdict", authority.get("verdict")) == "GREEN"
        and authority.get("source_conflict") is False
        and authority.get("potential_stale_source_conflict") is False
        and number(authority.get("authorized_max_c")) is not None
    )


def _native_to_c(value: float, unit: str) -> float | None:
    if unit == "C":
        return value
    if unit == "F":
        return (value - 32.0) * 5.0 / 9.0
    return None


def _terminality_evidence(
    row: Mapping[str, Any], event: Mapping[str, Any], contract: Mapping[str, Any],
    *, captured: datetime,
) -> tuple[dict[str, Any] | None, str]:
    entry = contract["entry"]
    if str(row.get("phase") or "") != entry["required_phase"]:
        return None, "terminal_phase_not_proven"
    if str(row.get("fifth_layer_verdict") or "") != entry["required_fifth_layer_verdict"]:
        return None, "terminal_cooling_verdict_not_proven"
    if not _clean_authority(row):
        return None, "settlement_authority_not_clean"

    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    proof = weather.get("wu_intraday_settlement_station_observation")
    if not isinstance(proof, Mapping):
        return None, "settlement_high_water_proof_missing"
    row_generation = str(row.get("capture_generation_id") or "")
    event_generation = str(event.get("capture_generation_id") or "")
    proof_generation = str(proof.get("capture_generation_id") or "")
    if not row_generation or row_generation != event_generation or row_generation != proof_generation:
        return None, "settlement_high_water_generation_mismatch"
    if proof.get("status") != "PROVEN" or proof.get("rejection_reasons") not in (None, []):
        return None, "settlement_high_water_not_proven"
    evidence = proof.get("station_day_high_water_evidence")
    if not isinstance(evidence, Mapping):
        return None, "settlement_high_water_evidence_missing"
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    if not (
        proof.get("settlement_source_identity_status") == "PROVEN"
        and proof.get("all_observations_retained") is True
        and str(proof.get("station") or "").upper() == station
        and str(proof.get("local_date") or "") == local_date
        and str(evidence.get("station") or "").upper() == station
        and str(evidence.get("local_date") or "") == local_date
    ):
        return None, "settlement_high_water_identity_not_proven"
    if proof.get("station_day_max_advanced") is not False:
        return None, "settlement_high_water_just_advanced_or_unknown"
    first_seen = parse_time(proof.get("station_day_max_first_seen_at_utc"))
    native_high = number(proof.get("station_day_max_native"))
    native_unit = str(proof.get("native_unit") or evidence.get("native_unit") or "")
    source_high_c = _native_to_c(native_high, native_unit) if native_high is not None else None
    authority_high = number((row.get("source_authority_receipt") or {}).get("authorized_max_c"))
    if first_seen is None or first_seen > captured or source_high_c is None or authority_high is None:
        return None, "settlement_high_water_clock_or_value_invalid"
    high_age_minutes = (captured - first_seen).total_seconds() / 60.0
    if high_age_minutes + 1e-9 < float(entry["minimum_high_water_age_minutes"]):
        return None, "settlement_high_water_too_young"
    if abs(source_high_c - authority_high) > 0.51:
        return None, "settlement_high_water_authority_mismatch"

    aviation = weather.get("aviation_context")
    if not isinstance(aviation, Mapping):
        return None, "fresh_current_temperature_missing"
    current = number(aviation.get("current_temp_c"))
    observed = parse_time(aviation.get("observation_utc"))
    if current is None or observed is None or observed > captured:
        return None, "fresh_current_temperature_clock_invalid"
    current_age_minutes = (captured - observed).total_seconds() / 60.0
    if current_age_minutes > float(entry["requires_current_temperature_fresh_minutes"]):
        return None, "current_temperature_stale"
    cooling = authority_high - current
    if cooling + 1e-9 < float(entry["minimum_cooling_from_authorized_high_c"]):
        return None, "measured_cooling_below_floor"
    return {
        "contract": "strict_terminal_reached_v2",
        "settlement_authorized_high_c": authority_high,
        "settlement_high_water_first_seen_at_utc": first_seen.isoformat(),
        "settlement_high_water_age_minutes": round(high_age_minutes, 3),
        "station_day_max_advanced": False,
        "current_temperature_c": current,
        "current_temperature_observed_at_utc": observed.isoformat(),
        "current_temperature_age_minutes": round(current_age_minutes, 3),
        "measured_cooling_from_authorized_high_c": round(cooling, 3),
        "fast_temperature_used_for_direction_only": True,
        "settlement_source_still_owns_bucket_identity": True,
    }, "eligible"


def _eligible_position(
    row: Mapping[str, Any], event: Mapping[str, Any] | None, contract: Mapping[str, Any],
    *, boundary: datetime, captured: datetime,
) -> tuple[dict[str, Any] | None, str]:
    if row.get("family") != "REACHED_BUCKET_RECEIVER":
        return None, "not_reached_receiver"
    observed = parse_time(row.get("observed_at_utc"))
    if observed is None or observed <= boundary:
        return None, "pre_boundary_or_invalid_clock"
    if row.get("status") != "PROVEN" or row.get("reasons") not in (None, []):
        return None, "receiver_not_proven"
    if event is None:
        return None, "atomic_event_missing_or_duplicate"
    evidence, reason = _terminality_evidence(row, event, contract, captured=captured)
    if evidence is None:
        return None, reason
    candidate = row.get("candidate") or {}
    receipt = row.get("execution_receipt") or {}
    interval = candidate.get("bucket_interval_c") or {}
    if number(interval.get("low")) is None and number(interval.get("high")) is None:
        return None, "reached_interval_missing"
    if receipt.get("receipt_status") != "PROVEN" or receipt.get("reasons") not in (None, []):
        return None, "execution_not_proven"
    shares = number(receipt.get("requested_shares"))
    total = number(receipt.get("entry_total_cost_usd"))
    ask = number(receipt.get("average_ask"))
    expected = number(receipt.get("expected_official_hold_pnl_usd"))
    if shares is None or shares <= 0 or total is None or total <= 0 or ask is None or expected is None or expected <= 0:
        return None, "execution_values_invalid"
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    if not station or not local_date:
        return None, "station_day_missing"
    return {
        "schema_version": "terminal_reached_receiver_position_v2",
        "position_id": digest({"station": station, "local_date": local_date, "observation_id": row.get("observation_id")}),
        "station_day_id": f"{station}|{local_date}",
        "station": station,
        "local_date": local_date,
        "event_slug": row.get("event_slug"),
        "entry_at_utc": observed.isoformat(),
        "capture_generation_id": row.get("capture_generation_id"),
        "observation_id": row.get("observation_id"),
        "phase": row.get("phase"),
        "fifth_layer_verdict": row.get("fifth_layer_verdict"),
        "bucket_label": candidate.get("bucket_label"),
        "bucket_market_unit": candidate.get("bucket_market_unit"),
        "bucket_interval_c": dict(interval),
        "token_id": receipt.get("token_id"),
        "entry_average_ask": ask,
        "entry_shares": shares,
        "entry_fee_usd": number(receipt.get("entry_fee_usd")),
        "entry_total_cost_usd": total,
        "weather_probability": number(candidate.get("weather_probability")),
        "expected_official_hold_pnl_usd": expected,
        "source_authority_receipt": dict(row.get("source_authority_receipt") or {}),
        "terminality_evidence": evidence,
        "status": "PENDING_OFFICIAL_SETTLEMENT",
        "official_settlement": None,
        **SAFETY,
    }, "eligible"


def _contains(interval: Mapping[str, Any], value: float) -> bool:
    low, high = number(interval.get("low")), number(interval.get("high"))
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def _resolve(position: Mapping[str, Any], passport: Mapping[str, Any], *, reference: datetime) -> dict[str, Any] | None:
    if not (
        passport.get("status") == "PROVEN"
        and passport.get("source_finalized") is True
        and passport.get("station_aligned") is True
        and passport.get("date_aligned") is True
        and str(passport.get("station") or "").upper() == position.get("station")
        and str(passport.get("market_date") or "") == position.get("local_date")
    ):
        return None
    actual = number(passport.get("official_daily_max_c"))
    collected = parse_time(passport.get("collected_at_utc"))
    entered = parse_time(position.get("entry_at_utc"))
    if actual is None or collected is None or entered is None or collected < entered or collected > reference:
        return None
    authority = number((position.get("source_authority_receipt") or {}).get("authorized_max_c"))
    if authority is None or actual < authority - 1e-9:
        return {**dict(position), "status": "QUARANTINED_SOURCE_CONTRADICTION", "quarantine_reason": "official_final_below_authorized_high_water"}
    won = _contains(position.get("bucket_interval_c") or {}, actual)
    payout = float(position["entry_shares"]) if won else 0.0
    return {
        **dict(position),
        "status": "CLOSED_OFFICIAL",
        "official_settlement": {
            "status": "PROVEN",
            "closed_at_utc": collected.isoformat(),
            "official_daily_max_c": actual,
            "payout": payout,
            "pnl_after_entry_costs_usd": payout - float(position["entry_total_cost_usd"]),
            "passport_sha256": passport.get("passport_sha256"),
        },
    }


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    positions = list((state.get("positions") or {}).values())
    closed = [row for row in positions if row.get("status") == "CLOSED_OFFICIAL"]
    pending = [row for row in positions if row.get("status") == "PENDING_OFFICIAL_SETTLEMENT"]
    quarantined = [row for row in positions if str(row.get("status") or "").startswith("QUARANTINED")]
    pnls = [float(row["official_settlement"]["pnl_after_entry_costs_usd"]) for row in closed]
    largest = max([value for value in pnls if value > 0], default=0.0)
    minimum = int(contract["acceptance"]["minimum_independent_official_closes"])
    reasons = []
    if len(closed) < minimum:
        reasons.append("minimum_official_closes_not_reached")
    if pending:
        reasons.append("official_settlement_pending")
    if not pnls or sum(pnls) <= 0:
        reasons.append("official_pnl_not_positive")
    if pnls and sum(pnls) - largest <= 0:
        reasons.append("pnl_without_largest_winner_not_positive")
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "last_processed_capture_generation_id": state.get("last_processed_capture_generation_id"),
        "summary": {
            "entries": len(positions),
            "entry_capital_usd": round(sum(number(row.get("entry_total_cost_usd")) or 0 for row in positions), 8),
            "official_closed": len(closed),
            "official_pending": len(pending),
            "quarantined": len(quarantined),
            "wins": sum(value > 0 for value in pnls),
            "losses": sum(value <= 0 for value in pnls),
            "official_pnl_usd": round(sum(pnls), 8),
            "largest_positive_case_usd": round(largest, 8),
            "pnl_without_largest_positive_case_usd": round(sum(pnls) - largest, 8),
            "review_status": "REVIEWABLE" if not reasons else "COLLECTING",
            "review_reasons": reasons,
            "profit_proven": False,
        },
        "recent_positions": sorted(positions, key=lambda row: str(row.get("entry_at_utc") or ""), reverse=True)[:50],
        "last_generation_diagnostics": dict(state.get("last_generation_diagnostics") or {}),
        "reporting_contract": {
            "one_entry_per_station_day": True,
            "official_hold_only": True,
            "cross_strategy_totals_forbidden": True,
            "not_additive_with": list(contract["reporting"]["not_additive_with"]),
            "model_promotion_allowed": False,
        },
        "safety": dict(SAFETY),
    }


def process_cycle(
    architecture: Mapping[str, Any], atomic: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], contract: Mapping[str, Any], contract_sha256: str,
    *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state, contract_sha256)
    generation, captured = validate_inputs(architecture, atomic, contract, reference=reference, fresh=False)
    boundary = parse_time(current["activation_boundary_utc"])
    assert boundary is not None
    positions = {str(k): dict(v) for k, v in current["positions"].items() if isinstance(v, Mapping)}
    events: list[dict[str, Any]] = []
    if generation != current.get("last_processed_capture_generation_id"):
        generated = parse_time(architecture.get("generated_at_utc"))
        if generated is None or generated <= boundary or (reference - generated).total_seconds() > float(contract["entry"]["maximum_architecture_age_seconds"]):
            raise ValueError("terminal receiver v2 generation outside forward freshness boundary")
        atomic_events = _event_index(atomic)
        rows = [row for row in architecture.get("observations") or [] if isinstance(row, Mapping) and row.get("family") == "REACHED_BUCKET_RECEIVER"]
        candidates: list[dict[str, Any]] = []
        rejection_counts: Counter[str] = Counter()
        recent_rejections = []
        for row in rows:
            key = (
                str(row.get("station") or "").upper(),
                str(row.get("local_date") or ""),
                str(row.get("event_slug") or ""),
            )
            candidate, reason = _eligible_position(
                row, atomic_events.get(key), contract, boundary=boundary, captured=captured,
            )
            if candidate is not None:
                candidates.append(candidate)
            else:
                rejection_counts[reason] += 1
                recent_rejections.append({
                    "station": row.get("station"),
                    "local_date": row.get("local_date"),
                    "phase": row.get("phase"),
                    "fifth_layer_verdict": row.get("fifth_layer_verdict"),
                    "bucket_label": (row.get("candidate") or {}).get("bucket_label"),
                    "reason": reason,
                })
        for candidate in sorted(candidates, key=lambda row: row["entry_at_utc"]):
            key = candidate["station_day_id"]
            if key in positions:
                rejection_counts["station_day_already_held"] += 1
                continue
            positions[key] = candidate
            events.append({"event": "strict_terminal_paper_entry_frozen", **candidate})
        current["last_generation_diagnostics"] = {
            "capture_generation_id": generation,
            "reached_rows_seen": len(rows),
            "eligible_before_dedup": len(candidates),
            "entries_frozen": sum(row.get("event") == "strict_terminal_paper_entry_frozen" for row in events),
            "rejection_counts": dict(sorted(rejection_counts.items())),
            "recent_rejections": recent_rejections[-50:],
        }
        current["last_processed_capture_generation_id"] = generation
    passports = {
        str(key): value for key, value in (closeouts.get("passports") or {}).items()
        if isinstance(value, Mapping)
    }
    for key, position in list(positions.items()):
        if position.get("status") != "PENDING_OFFICIAL_SETTLEMENT":
            continue
        resolved = _resolve(position, passports.get(key) or {}, reference=reference)
        if resolved is not None:
            positions[key] = resolved
            events.append({"event": "official_resolution", **resolved})
    next_state = seal({
        **unsigned(current),
        "positions": positions,
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, contract, reference=reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/terminal_reached_receiver_shadow_v2.json")
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--atomic", type=Path, default=ROOT / "outputs/atomic_probability_passport/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/terminal_reached_receiver_shadow_v2")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    contract, contract_sha256 = load_contract(args.contract)
    architecture, atomic = read_json(args.architecture), read_json(args.atomic)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        state = initialize_state(architecture, atomic, contract, contract_sha256, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", build_report(state, contract, reference=now))
        print(canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    try:
        state, report, events = process_cycle(
            architecture, atomic, read_json(args.official_closeouts), read_json(state_path),
            contract, contract_sha256, reference=now,
        )
    except GenerationAlignmentPending as exc:
        print(canonical({"status": "WAITING_FOR_ALIGNED_GENERATION", "reason": str(exc), **SAFETY}))
        return 0
    append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({"journal_events": len(events), "summary": report["summary"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
