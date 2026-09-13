#!/usr/bin/env python3
"""Build an isolated late-day calibration shadow from one atomic passport."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.late_day_probability_calibration import (
    CANDIDATE_FORMULA_VERSION,
    INPUT_FORMULA_VERSION,
    calibrate_surface,
    number,
    parse_time,
    select_hour_adjustment,
    validate_contract,
)


REPORT_SCHEMA = "late_day_probability_calibration_shadow_report_v1"
INPUT_SCHEMA = "atomic_probability_passport_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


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


def _interval(row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    value = row.get("bucket_interval_c")
    if not isinstance(value, Mapping):
        return None, None
    return number(value.get("low")), number(value.get("high"))


def _same_interval(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    a, b = _interval(left)
    value = right.get("interval_c")
    if not isinstance(value, Mapping):
        return False
    c, d = number(value.get("low")), number(value.get("high"))
    return (a is None and c is None or a is not None and c is not None and abs(a - c) <= 0.001) and (
        b is None and d is None or b is not None and d is not None and abs(b - d) <= 0.001
    )


def _yes_market(event: Mapping[str, Any], modal: Mapping[str, Any]) -> dict[str, Any] | None:
    matches = [
        row for row in event.get("market_ladder") or []
        if isinstance(row, Mapping)
        and str(row.get("side") or "").upper() == "YES"
        and _same_interval(row, modal)
    ]
    if len(matches) != 1:
        return None
    row = matches[0]
    return {
        "token_id": row.get("token_id"),
        "market_slug": row.get("market_slug"),
        "condition_id": row.get("condition_id"),
        "book_hash": row.get("book_hash"),
        "book_timestamp": row.get("book_timestamp"),
        "best_ask": row.get("best_ask"),
        "best_bid": row.get("best_bid"),
        "ask_depth_usd": row.get("ask_depth_usd"),
        "bid_depth_usd": row.get("bid_depth_usd"),
        "captured_at_utc": row.get("captured_at_utc"),
        "decision_influence": False,
    }


def build_report(
    passport: Mapping[str, Any],
    contract: Mapping[str, Any],
    *,
    generated_at: datetime,
    input_path: str | None = None,
) -> dict[str, Any]:
    validate_contract(contract)
    if passport.get("schema_version") != INPUT_SCHEMA:
        raise ValueError("atomic probability passport schema mismatch")
    if passport.get("probability_formula_version") != INPUT_FORMULA_VERSION:
        raise ValueError("atomic probability formula mismatch")
    if passport.get("safety") != {key: value for key, value in SAFETY.items() if key != "shadow_only"}:
        raise ValueError("atomic probability passport safety mismatch")
    captured = parse_time(passport.get("captured_at_utc"))
    produced = parse_time(passport.get("generated_at_utc"))
    if captured is None or produced is None or captured > produced or produced > generated_at:
        raise ValueError("atomic probability passport clock invalid")
    activation_boundary = parse_time(contract.get("activation_boundary_utc"))
    if activation_boundary is None:
        raise ValueError("late-day activation boundary invalid")
    events = passport.get("events")
    if not isinstance(events, list):
        raise ValueError("atomic probability events missing")

    output_rows = []
    for event in events:
        reasons: list[str] = []
        if not isinstance(event, Mapping):
            continue
        if captured < activation_boundary:
            reasons.append("before_activation_boundary")
        model = event.get("model") if isinstance(event.get("model"), Mapping) else {}
        surface = event.get("probability_surface") if isinstance(event.get("probability_surface"), Mapping) else {}
        compatibility = model.get("calibration_compatibility")
        if not isinstance(compatibility, Mapping) or compatibility.get("status") != "PROVEN":
            reasons.append("calibration_compatibility_not_proven")
        if surface.get("status") != "available" or surface.get("interval_topology") != "complete":
            reasons.append("baseline_surface_not_complete")
        mean = number(model.get("mean_true_tmax_c"))
        std = number(model.get("std_true_tmax_c"))
        floor = number(surface.get("conditioning_floor_c"))
        if mean is None or std is None or std <= 0.0:
            reasons.append("baseline_model_parameters_missing")
        adjustment, timing_reasons, local_time = select_hour_adjustment(
            event, contract, captured_at=captured,
        )
        reasons.extend(timing_reasons)
        baseline_rows = surface.get("rows") if isinstance(surface.get("rows"), list) else []
        baseline_modal = max(
            baseline_rows,
            key=lambda row: (number(row.get("probability")) or 0.0, str(row.get("bucket_label"))),
            default=None,
        )
        row: dict[str, Any] = {
            "schema_version": "late_day_probability_calibration_shadow_observation_v1",
            "station": event.get("icao"),
            "local_date": event.get("local_date"),
            "event_slug": event.get("event_slug"),
            "capture_generation_id": event.get("capture_generation_id"),
            "captured_at_utc": event.get("captured_at_utc"),
            "captured_at_local": local_time.isoformat() if local_time else None,
            "baseline": {
                "formula_version": INPUT_FORMULA_VERSION,
                "mean_true_tmax_c": mean,
                "std_true_tmax_c": std,
                "observed_floor_c": floor,
                "modal": baseline_modal,
                "total_probability_mass": surface.get("total_probability_mass"),
            },
            "candidate_formula_version": CANDIDATE_FORMULA_VERSION,
            "candidate_confidence_status": contract["confidence_status"],
            "application_status": "NOT_APPLIED" if reasons else "APPLIED",
            "reasons": sorted(set(reasons)),
            "decision_influence": False,
            "monetary_authority": False,
        }
        if not reasons and adjustment is not None and mean is not None and std is not None:
            candidate = calibrate_surface(
                baseline_rows,
                mean=mean,
                std=std,
                observed_floor=floor,
                delta_mean_c=adjustment["delta_mean_c"],
                sigma_multiplier=adjustment["sigma_multiplier"],
            )
            row["adjustment"] = adjustment
            row["candidate"] = candidate
            row["candidate_market"] = _yes_market(event, candidate["modal"])
            if row["candidate_market"] is None:
                row["application_status"] = "NOT_APPLIED"
                row["reasons"] = ["candidate_yes_market_identity_not_unique"]
                row.pop("candidate", None)
        output_rows.append(row)

    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": generated_at.isoformat(),
        "activation_boundary_utc": contract["activation_boundary_utc"],
        "input": {
            "path": input_path,
            "schema_version": passport.get("schema_version"),
            "capture_generation_id": passport.get("capture_generation_id"),
            "captured_at_utc": passport.get("captured_at_utc"),
            "generated_at_utc": passport.get("generated_at_utc"),
            "content_sha256": digest(passport),
        },
        "contract_sha256": digest(contract),
        "candidate_formula_version": CANDIDATE_FORMULA_VERSION,
        "candidate_confidence_status": "UNCALIBRATED",
        "events": output_rows,
        "summary": {
            "events": len(output_rows),
            "applied": sum(row["application_status"] == "APPLIED" for row in output_rows),
            "not_applied": sum(row["application_status"] != "APPLIED" for row in output_rows),
        },
        "safety": dict(SAFETY),
    }
    report["report_sha256"] = digest(report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument(
        "--contract", type=Path,
        default=ROOT / "config" / "late_day_probability_calibration_shadow_v1.contract",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--now")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else datetime.now(timezone.utc)
    if generated is None:
        raise SystemExit("invalid --now")
    report = build_report(
        read_json(args.input), read_json(args.contract),
        generated_at=generated, input_path=str(args.input),
    )
    atomic_json(args.output, report)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
