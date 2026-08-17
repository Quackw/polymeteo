#!/usr/bin/env python3
"""Forward-only executable paper ledger for terminal reached buckets.

The observer consumes generation-bound REACHED_BUCKET_RECEIVER observations.
It freezes at most one executable reached entry per station/day once the peak
window is active and heating is no longer explicitly continuing.  The paired
upper bucket is retained as a suppressed diagnostic, never as core exposure.
Existing laboratory positions and probability formulas are not changed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
STATE_SCHEMA = "terminal_reached_receiver_shadow_state_v1"
REPORT_SCHEMA = "terminal_reached_receiver_shadow_report_v1"
ARCHITECTURE_SCHEMA = "weather_architecture_repair_shadow_report_v4"
MIN_OFFICIAL_CLOSES = 20
ELIGIBLE_PHASES = {"EXPECTED_PEAK_WINDOW", "AFTER_EXPECTED_PEAK_WINDOW", "AFTER_EXPECTED_WINDOW"}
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


def validate_state(state: Mapping[str, Any]) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("terminal reached state contract mismatch")
    if state.get("state_integrity_sha256") != digest(_unsigned(state)):
        raise ValueError("terminal reached state integrity mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("terminal reached activation boundary invalid")
    if not isinstance(state.get("positions"), Mapping):
        raise ValueError("terminal reached positions invalid")
    return dict(state)


def validate_architecture(report: Mapping[str, Any], *, reference: datetime, fresh: bool) -> datetime:
    if report.get("schema_version") != ARCHITECTURE_SCHEMA:
        raise ValueError("architecture report schema mismatch")
    source_safety = report.get("safety") or {}
    for key in ("paper_only", "shadow_only"):
        if source_safety.get(key) is not True:
            raise ValueError(f"architecture safety mismatch: {key}")
    for key in ("decision_influence", "orders_sent", "telegram_sent", "live_changed", "risk_changed"):
        if source_safety.get(key) is not False:
            raise ValueError(f"architecture safety mismatch: {key}")
    generated = parse_time(report.get("generated_at_utc"))
    if generated is None or generated > reference:
        raise ValueError("architecture report clock invalid")
    if fresh and (reference - generated).total_seconds() > 900:
        raise ValueError("architecture report stale")
    if not str(report.get("capture_generation_id") or ""):
        raise ValueError("architecture generation missing")
    return generated


def initialize_state(architecture: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    validate_architecture(architecture, reference=reference, fresh=True)
    return seal({
        "schema_version": STATE_SCHEMA,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_capture_generation_id": architecture.get("capture_generation_id"),
        "last_processed_capture_generation_id": architecture.get("capture_generation_id"),
        "entry_mode": "FORWARD_ENTRIES_ENABLED",
        "positions": {},
        "updated_at_utc": reference.isoformat(),
        "contract": {
            "one_entry_per_station_day": True,
            "settlement_authorized_reached_bucket_only": True,
            "eligible_phases": sorted(ELIGIBLE_PHASES),
            "heating_continues_forbidden": True,
            "fixed_one_dollar_execution_required": True,
            "paired_upper_is_diagnostic_only": True,
            "official_settlement_only": True,
            "minimum_official_closes_for_review": MIN_OFFICIAL_CLOSES,
            "pre_activation_observations_excluded": True,
        },
        "safety": dict(SAFETY),
    })


def _clean_authority(row: Mapping[str, Any]) -> bool:
    authority = row.get("source_authority_receipt") or {}
    return (
        authority.get("audit_verdict") == "GREEN"
        and authority.get("source_conflict") is False
        and authority.get("potential_stale_source_conflict") is False
        and number(authority.get("authorized_max_c")) is not None
    )


def _eligible_reached(row: Mapping[str, Any], *, boundary: datetime) -> tuple[dict[str, Any] | None, str]:
    if row.get("family") != "REACHED_BUCKET_RECEIVER":
        return None, "not_reached_receiver"
    observed = parse_time(row.get("observed_at_utc"))
    if observed is None or observed <= boundary:
        return None, "pre_boundary_or_invalid_clock"
    if row.get("status") != "PROVEN" or row.get("reasons") not in (None, []):
        return None, "receiver_not_proven"
    phase = str(row.get("phase") or "")
    verdict = str(row.get("fifth_layer_verdict") or "")
    if phase not in ELIGIBLE_PHASES:
        return None, "outside_peak_window"
    if verdict == "HEATING_CONTINUES":
        return None, "heating_continues"
    if not _clean_authority(row):
        return None, "source_authority_not_clean"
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
        "schema_version": "terminal_reached_receiver_position_v1",
        "position_id": digest({"station": station, "local_date": local_date, "observation_id": row.get("observation_id")}),
        "station_day_id": f"{station}|{local_date}",
        "station": station,
        "local_date": local_date,
        "event_slug": row.get("event_slug"),
        "entry_at_utc": observed.isoformat(),
        "capture_generation_id": row.get("capture_generation_id"),
        "observation_id": row.get("observation_id"),
        "phase": phase,
        "fifth_layer_verdict": verdict or None,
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
        "status": "PENDING_OFFICIAL_SETTLEMENT",
        "official_settlement": None,
        "suppressed_upper_diagnostic": None,
        **SAFETY,
    }, "eligible"


def _paired_upper(rows: Iterable[Mapping[str, Any]], reached: Mapping[str, Any]) -> dict[str, Any] | None:
    matches = [
        row for row in rows
        if row.get("family") == "CONDITIONAL_OVERSHOOT"
        and str(row.get("station") or "").upper() == reached["station"]
        and str(row.get("local_date") or "") == reached["local_date"]
        and str(row.get("capture_generation_id") or "") == reached["capture_generation_id"]
    ]
    if len(matches) != 1:
        return None
    row = matches[0]
    return {
        "classification": "SUPPRESSED_FROM_CORE_CONVEX_DIAGNOSTIC_ONLY",
        "family": row.get("family"),
        "status": row.get("status"),
        "reasons": list(row.get("reasons") or []),
        "candidate": dict(row.get("candidate") or {}),
        "execution_receipt": dict(row.get("execution_receipt") or {}),
        "decision_influence": False,
    }


def _passport_index(closeouts: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    passports = closeouts.get("passports")
    return {str(k): v for k, v in (passports or {}).items() if isinstance(v, Mapping)}


def _contains(interval: Mapping[str, Any], value: float) -> bool:
    low, high = number(interval.get("low")), number(interval.get("high"))
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def _resolve(position: Mapping[str, Any], passport: Mapping[str, Any], *, reference: datetime) -> dict[str, Any] | None:
    if (
        passport.get("status") != "PROVEN"
        or passport.get("source_finalized") is not True
        or passport.get("station_aligned") is not True
        or passport.get("date_aligned") is not True
        or str(passport.get("station") or "").upper() != position.get("station")
        or str(passport.get("market_date") or "") != position.get("local_date")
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
    pnl = payout - float(position["entry_total_cost_usd"])
    return {
        **dict(position),
        "status": "CLOSED_OFFICIAL",
        "official_settlement": {
            "status": "PROVEN",
            "closed_at_utc": collected.isoformat(),
            "official_daily_max_c": actual,
            "payout": payout,
            "pnl_after_entry_costs_usd": pnl,
            "passport_sha256": passport.get("passport_sha256"),
        },
    }


def build_report(state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    positions = list((state.get("positions") or {}).values())
    closed = [row for row in positions if row.get("status") == "CLOSED_OFFICIAL"]
    pending = [row for row in positions if row.get("status") == "PENDING_OFFICIAL_SETTLEMENT"]
    quarantined = [row for row in positions if str(row.get("status") or "").startswith("QUARANTINED")]
    pnls = [float(row["official_settlement"]["pnl_after_entry_costs_usd"]) for row in closed]
    largest = max([value for value in pnls if value > 0], default=0.0)
    reasons = []
    if len(closed) < MIN_OFFICIAL_CLOSES:
        reasons.append("minimum_official_closes_not_reached")
    if pending:
        reasons.append("official_settlement_pending")
    if not pnls or sum(pnls) <= 0:
        reasons.append("official_pnl_not_positive")
    if pnls and sum(pnls) - largest < 0:
        reasons.append("pnl_without_largest_winner_negative")
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "entry_mode": state.get("entry_mode", "FORWARD_ENTRIES_ENABLED"),
        "last_processed_capture_generation_id": state.get("last_processed_capture_generation_id"),
        "lines": {
            "TERMINAL_REACHED_CORE": {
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
            "SUPPRESSED_UPPER_DIAGNOSTIC": {
                "paired_rows": sum(isinstance(row.get("suppressed_upper_diagnostic"), Mapping) for row in positions),
                "core_entries": 0,
                "decision_influence": False,
            },
        },
        "recent_positions": sorted(positions, key=lambda row: str(row.get("entry_at_utc") or ""), reverse=True)[:50],
        "last_generation_diagnostics": dict(state.get("last_generation_diagnostics") or {}),
        "reporting_contract": {
            "one_entry_per_station_day": True,
            "official_hold_only": True,
            "upper_and_reached_not_additive": True,
            "model_promotion_allowed": False,
        },
        "safety": dict(SAFETY),
    }


def process_cycle(
    architecture: Mapping[str, Any], closeouts: Mapping[str, Any], state: Mapping[str, Any], *, reference: datetime,
    new_entries_allowed: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state)
    generated = validate_architecture(architecture, reference=reference, fresh=False)
    boundary = parse_time(current["activation_boundary_utc"])
    assert boundary is not None
    positions = {str(k): dict(v) for k, v in current["positions"].items() if isinstance(v, Mapping)}
    events: list[dict[str, Any]] = []
    generation = str(architecture.get("capture_generation_id") or "")
    if generation != current.get("last_processed_capture_generation_id"):
        if generated <= boundary or (reference - generated).total_seconds() > 900:
            raise ValueError("new architecture generation outside forward freshness boundary")
        rows = [row for row in architecture.get("observations") or [] if isinstance(row, Mapping)]
        candidates = []
        rejection_counts: dict[str, int] = {}
        recent_rejections: list[dict[str, Any]] = []
        for raw in rows:
            if raw.get("family") != "REACHED_BUCKET_RECEIVER":
                continue
            candidate, reason = _eligible_reached(raw, boundary=boundary)
            if candidate is not None:
                candidates.append(candidate)
                continue
            rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
            recent_rejections.append({
                "station": raw.get("station"),
                "local_date": raw.get("local_date"),
                "phase": raw.get("phase"),
                "status": raw.get("status"),
                "bucket_label": (raw.get("candidate") or {}).get("bucket_label"),
                "receiver_rejection": reason,
                "upstream_reasons": list(raw.get("reasons") or []),
            })
        for candidate in sorted(candidates, key=lambda row: row["entry_at_utc"]):
            if not new_entries_allowed:
                rejection_counts["entry_cutoff_closeout_only"] = rejection_counts.get("entry_cutoff_closeout_only", 0) + 1
                continue
            key = candidate["station_day_id"]
            if key in positions:
                rejection_counts["station_day_already_held"] = rejection_counts.get("station_day_already_held", 0) + 1
                continue
            candidate["suppressed_upper_diagnostic"] = _paired_upper(rows, candidate)
            positions[key] = candidate
            events.append({"event": "paper_entry_frozen", **candidate})
        current["last_generation_diagnostics"] = {
            "capture_generation_id": generation,
            "reached_rows_seen": len(candidates) + len(recent_rejections),
            "eligible_before_dedup": len(candidates),
            "entries_frozen": sum(event.get("event") == "paper_entry_frozen" for event in events),
            "rejection_counts": dict(sorted(rejection_counts.items())),
            "recent_rejections": recent_rejections[-50:],
        }
        current["last_processed_capture_generation_id"] = generation
    passports = _passport_index(closeouts)
    for key, position in list(positions.items()):
        if position.get("status") != "PENDING_OFFICIAL_SETTLEMENT":
            continue
        resolved = _resolve(position, passports.get(key) or {}, reference=reference)
        if resolved is not None:
            positions[key] = resolved
            events.append({"event": "official_resolution", **resolved})
    next_state = seal({
        **_unsigned(current),
        "positions": positions,
        "entry_mode": "FORWARD_ENTRIES_ENABLED" if new_entries_allowed else "CLOSEOUT_ONLY_CYCLE6_FOCUS",
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    return next_state, build_report(next_state, reference=reference), events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--architecture", type=Path, default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/terminal_reached_receiver_shadow_v1")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--closeout-only", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    architecture = read_json(args.architecture)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        state = initialize_state(architecture, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", build_report(state, reference=now))
        print(canonical({"initialized": True, "activation_boundary_utc": state["activation_boundary_utc"], **SAFETY}))
        return 0
    state, report, events = process_cycle(
        architecture, read_json(args.official_closeouts), read_json(state_path), reference=now,
        new_entries_allowed=not args.closeout_only,
    )
    append_jsonl(args.output_dir / f"journal_{now.date().isoformat()}.jsonl", events)
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({"journal_events": len(events), "summary": report["lines"]["TERMINAL_REACHED_CORE"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
