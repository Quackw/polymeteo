#!/usr/bin/env python3
"""Prospectively calibrate reached-bucket versus next-or-hotter probability.

The collector consumes the exact, settlement-authorized
``REACHED_BUCKET_RECEIVER`` observation produced by the architecture repair
observer.  It freezes one prediction per station/day near the expected peak
and scores that prediction only after an official finalized weather closeout.

This is a calibration observer, not a strategy or portfolio.  It never changes
the atomic probability surface, existing paper positions, orders, Telegram,
live mode, or risk settings.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
STATE_SCHEMA = "reached_vs_next_calibration_shadow_state_v1"
REPORT_SCHEMA = "reached_vs_next_calibration_shadow_report_v1"
ARCHITECTURE_SCHEMA = "weather_architecture_repair_shadow_report_v4"
MIN_INDEPENDENT_STATION_DAYS = 20
PRIOR_STRENGTH = 8.0
MAX_RESOLVED_SAMPLES = 2_000
ELIGIBLE_PHASES = {
    "EXPECTED_PEAK_WINDOW",
    "AFTER_EXPECTED_PEAK_WINDOW",
    "AFTER_EXPECTED_WINDOW",
}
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


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as stream:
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
            stream.write((canonical(row) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def _unsigned_state(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal_state(state: Mapping[str, Any]) -> dict[str, Any]:
    sealed = _unsigned_state(state)
    sealed["state_integrity_sha256"] = digest(sealed)
    return sealed


def validate_state(state: Mapping[str, Any]) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("reached-vs-next calibration state contract mismatch")
    expected = state.get("state_integrity_sha256")
    if not isinstance(expected, str) or expected != digest(_unsigned_state(state)):
        raise ValueError("reached-vs-next calibration state integrity mismatch")
    if not isinstance(state.get("samples"), dict):
        raise ValueError("reached-vs-next calibration samples invalid")
    return dict(state)


def initialize_state(
    architecture: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    validate_architecture(architecture, reference=reference, require_fresh=True)
    return seal_state({
        "schema_version": STATE_SCHEMA,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_capture_generation_id": architecture.get("capture_generation_id"),
        "last_processed_capture_generation_id": architecture.get("capture_generation_id"),
        "samples": {},
        "updated_at_utc": reference.isoformat(),
        "contract": {
            "one_independent_prediction_per_station_day": True,
            "eligible_phases": sorted(ELIGIBLE_PHASES),
            "settlement_authority_required": True,
            "official_closeout_required_for_score": True,
            "minimum_independent_station_days": MIN_INDEPENDENT_STATION_DAYS,
            "existing_formulas_unchanged": True,
        },
        "safety": dict(SAFETY),
    })


def validate_architecture(
    architecture: Mapping[str, Any], *, reference: datetime, require_fresh: bool,
) -> datetime:
    if architecture.get("schema_version") != ARCHITECTURE_SCHEMA:
        raise ValueError("architecture report schema mismatch")
    if architecture.get("safety") != SAFETY:
        raise ValueError("architecture report safety mismatch")
    generated = parse_time(architecture.get("generated_at_utc"))
    if generated is None or generated > reference:
        raise ValueError("architecture report clock invalid")
    if require_fresh and (reference - generated).total_seconds() > 900:
        raise ValueError("architecture report stale")
    generation = str(architecture.get("capture_generation_id") or "")
    if not generation or not re.fullmatch(r"[A-Za-z0-9-]+", generation):
        raise ValueError("architecture generation invalid")
    return generated


def _interval(candidate: Mapping[str, Any]) -> tuple[float | None, float | None] | None:
    raw = candidate.get("bucket_interval_c")
    if not isinstance(raw, Mapping):
        return None
    low, high = number(raw.get("low")), number(raw.get("high"))
    if low is None and high is None:
        return None
    if low is not None and high is not None and low >= high:
        return None
    return low, high


def _contains(interval: tuple[float | None, float | None], value: float) -> bool:
    low, high = interval
    return (low is None or value >= low - 1e-9) and (high is None or value < high - 1e-9)


def _eligible_observation(raw: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str]:
    if raw.get("family") != "REACHED_BUCKET_RECEIVER":
        return None, "not_reached_bucket_receiver"
    if raw.get("status") != "PROVEN" or raw.get("reasons") not in ([], None):
        return None, "architecture_observation_not_proven"
    if str(raw.get("phase") or "") not in ELIGIBLE_PHASES:
        return None, "outside_peak_calibration_phase"
    authority = raw.get("source_authority_receipt")
    if not isinstance(authority, Mapping):
        return None, "source_authority_receipt_missing"
    if (
        authority.get("audit_verdict") != "GREEN"
        or authority.get("source_conflict") is not False
        or authority.get("potential_stale_source_conflict") is not False
        or number(authority.get("authorized_max_c")) is None
    ):
        return None, "source_authority_not_clean"
    station = str(raw.get("station") or "").upper()
    local_date = str(raw.get("local_date") or "")
    if not re.fullmatch(r"[A-Z0-9]{3,5}", station):
        return None, "station_invalid"
    try:
        date.fromisoformat(local_date)
    except ValueError:
        return None, "local_date_invalid"
    observed = parse_time(raw.get("observed_at_utc"))
    if observed is None:
        return None, "observation_time_invalid"
    candidate = raw.get("candidate")
    if not isinstance(candidate, Mapping):
        return None, "reached_candidate_missing"
    interval = _interval(candidate)
    if interval is None:
        return None, "reached_interval_invalid"
    next_bucket = raw.get("next_native_bucket")
    if not isinstance(next_bucket, Mapping) or _interval(next_bucket) is None:
        return None, "next_bucket_missing"
    reached_probability = number(raw.get("reached_bucket_probability_given_snapshot"))
    hotter_probability = number(raw.get("one_more_or_hotter_probability_given_snapshot"))
    if (
        reached_probability is None
        or hotter_probability is None
        or reached_probability < 0.0
        or hotter_probability < 0.0
        or abs(reached_probability + hotter_probability - 1.0) > 1e-5
    ):
        return None, "binary_probability_contract_invalid"
    return {
        "station": station,
        "local_date": local_date,
        "station_day_id": f"{station}|{local_date}",
        "observation_id": raw.get("observation_id"),
        "observed_at_utc": observed.isoformat(),
        "capture_generation_id": raw.get("capture_generation_id"),
        "phase": raw.get("phase"),
        "fifth_layer_verdict": raw.get("fifth_layer_verdict"),
        "reached_bucket": {
            "bucket_label": candidate.get("bucket_label"),
            "bucket_market_unit": candidate.get("bucket_market_unit"),
            "bucket_interval_c": {"low": interval[0], "high": interval[1]},
        },
        "next_native_bucket": {
            "bucket_label": next_bucket.get("bucket_label"),
            "bucket_market_unit": next_bucket.get("bucket_market_unit"),
            "bucket_interval_c": dict(next_bucket.get("bucket_interval_c") or {}),
        },
        "base_probability_reached_final": reached_probability,
        "base_probability_next_or_hotter": hotter_probability,
        "source_authority_receipt": dict(authority),
    }, "eligible"


def _prior_samples(
    samples: Iterable[Mapping[str, Any]], *, observed: datetime,
) -> list[Mapping[str, Any]]:
    result = []
    for sample in samples:
        if sample.get("status") != "RESOLVED":
            continue
        resolved = parse_time(sample.get("resolved_at_utc"))
        if resolved is not None and resolved <= observed:
            result.append(sample)
    return result


def calibrate_probability(
    base_probability: float,
    *, phase: str,
    verdict: str,
    prior_samples: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    rows = list(prior_samples)
    contexts = (
        ("phase_and_verdict", [
            row for row in rows
            if row.get("phase") == phase and str(row.get("fifth_layer_verdict") or "") == verdict
        ]),
        ("phase", [row for row in rows if row.get("phase") == phase]),
        ("global", rows),
    )
    level, cohort = next(
        ((name, values) for name, values in contexts if len(values) >= 5),
        ("global_sparse", rows),
    )
    residual_sum = sum(
        float(row["outcome_reached_final"])
        - float(row["base_probability_reached_final"])
        for row in cohort
    )
    adjustment = residual_sum / (len(cohort) + PRIOR_STRENGTH)
    calibrated = min(0.999, max(0.001, base_probability + adjustment))
    unique_days = len({str(row.get("station_day_id") or "") for row in cohort})
    return {
        "probability_reached_final": calibrated,
        "probability_next_or_hotter": 1.0 - calibrated,
        "calibration_adjustment": adjustment,
        "calibration_context": level,
        "causal_prior_sample_count": len(cohort),
        "causal_prior_station_day_count": unique_days,
        "calibration_status": (
            "PROVEN_SAMPLE_THRESHOLD"
            if unique_days >= MIN_INDEPENDENT_STATION_DAYS
            else "COLLECTING"
        ),
    }


def _passport_index(closeouts: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    passports = closeouts.get("passports")
    if not isinstance(passports, Mapping):
        return {}
    return {str(key): value for key, value in passports.items() if isinstance(value, Mapping)}


def resolve_sample(
    sample: Mapping[str, Any], passport: Mapping[str, Any], *, reference: datetime,
) -> tuple[dict[str, Any] | None, str]:
    if (
        passport.get("status") != "PROVEN"
        or passport.get("source_finalized") is not True
        or passport.get("station_aligned") is not True
        or passport.get("date_aligned") is not True
        or str(passport.get("station") or "").upper() != sample.get("station")
        or str(passport.get("market_date") or "") != sample.get("local_date")
    ):
        return None, "official_closeout_not_final_and_aligned"
    actual = number(passport.get("official_daily_max_c"))
    collected = parse_time(passport.get("collected_at_utc"))
    observed = parse_time(sample.get("observed_at_utc"))
    if actual is None or collected is None or observed is None:
        return None, "official_closeout_value_or_clock_invalid"
    if collected < observed or collected > reference:
        return None, "official_closeout_not_causal_for_resolution"
    interval_raw = sample.get("reached_bucket", {}).get("bucket_interval_c")
    interval = _interval({"bucket_interval_c": interval_raw})
    if interval is None:
        return None, "frozen_reached_interval_invalid"
    low, _ = interval
    if low is not None and actual < low - 1e-9:
        return None, "official_final_below_settlement_authorized_reached_bucket"
    reached_final = _contains(interval, actual)
    base = float(sample["base_probability_reached_final"])
    calibrated = float(sample["calibrated_probability_reached_final"])
    resolved = {
        **dict(sample),
        "status": "RESOLVED",
        "resolved_at_utc": collected.isoformat(),
        "official_daily_max_c": actual,
        "official_closeout_passport_sha256": passport.get("passport_sha256"),
        "outcome_reached_final": 1 if reached_final else 0,
        "outcome_next_or_hotter": 0 if reached_final else 1,
        "base_brier": (base - float(reached_final)) ** 2,
        "calibrated_brier": (calibrated - float(reached_final)) ** 2,
        "base_log_loss": -math.log(base if reached_final else 1.0 - base),
        "calibrated_log_loss": -math.log(
            calibrated if reached_final else 1.0 - calibrated
        ),
    }
    return resolved, "resolved"


def _mean(rows: list[float]) -> float | None:
    return sum(rows) / len(rows) if rows else None


def build_report(state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    samples = list(state.get("samples", {}).values())
    resolved = [row for row in samples if row.get("status") == "RESOLVED"]
    pending = [row for row in samples if row.get("status") == "PENDING_OFFICIAL_CLOSEOUT"]
    unique_days = len({row["station_day_id"] for row in resolved})
    base_brier = _mean([float(row["base_brier"]) for row in resolved])
    calibrated_brier = _mean([float(row["calibrated_brier"]) for row in resolved])
    base_log = _mean([float(row["base_log_loss"]) for row in resolved])
    calibrated_log = _mean([float(row["calibrated_log_loss"]) for row in resolved])
    threshold_met = unique_days >= MIN_INDEPENDENT_STATION_DAYS
    improvement = (
        base_brier is not None
        and calibrated_brier is not None
        and base_log is not None
        and calibrated_log is not None
        and calibrated_brier < base_brier
        and calibrated_log < base_log
    )
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": state.get("activation_boundary_utc"),
        "last_processed_capture_generation_id": state.get(
            "last_processed_capture_generation_id"
        ),
        "summary": {
            "total_frozen_station_days": len(samples),
            "pending_official_closeout": len(pending),
            "resolved_independent_station_days": unique_days,
            "minimum_required_independent_station_days": MIN_INDEPENDENT_STATION_DAYS,
            "base_brier": base_brier,
            "calibrated_brier": calibrated_brier,
            "base_log_loss": base_log,
            "calibrated_log_loss": calibrated_log,
            "calibration_improves_both_scores": improvement,
            "promotion_status": (
                "ELIGIBLE_FOR_SEPARATE_STRATEGY_REVIEW"
                if threshold_met and improvement
                else "COLLECTING_INDEPENDENT_OFFICIAL_CLOSEOUTS"
            ),
        },
        "current_pending_predictions": sorted(
            pending, key=lambda row: str(row.get("observed_at_utc") or ""), reverse=True
        )[:100],
        "recent_resolved_predictions": sorted(
            resolved, key=lambda row: str(row.get("resolved_at_utc") or ""), reverse=True
        )[:50],
        "promotion_contract": {
            "minimum_independent_station_days": MIN_INDEPENDENT_STATION_DAYS,
            "official_closeout_required": True,
            "base_and_calibrated_brier_required": True,
            "base_and_calibrated_log_loss_required": True,
            "after_cost_strategy_replay_still_required": True,
            "automatic_formula_change": False,
        },
        "notes": [
            "One first eligible near-peak prediction is frozen per station/day.",
            "Reached and next-or-hotter probabilities are complementary and source-authorized.",
            "Calibration uses only official closeouts available before each later prediction.",
            "No screenshot or historical outcome becomes a paper entry.",
            "Passing the sample threshold permits review, not automatic promotion.",
        ],
        "safety": dict(SAFETY),
    }


def process_cycle(
    architecture: Mapping[str, Any], closeouts: Mapping[str, Any],
    state: Mapping[str, Any], *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    current = validate_state(state)
    generated = validate_architecture(architecture, reference=reference, require_fresh=False)
    boundary = parse_time(current.get("activation_boundary_utc"))
    if boundary is None:
        raise ValueError("calibration activation boundary invalid")
    samples: dict[str, dict[str, Any]] = {
        str(key): dict(value)
        for key, value in current["samples"].items()
        if isinstance(value, Mapping)
    }
    journal_rows: list[dict[str, Any]] = []
    generation = str(architecture.get("capture_generation_id") or "")
    new_generation = generation != current.get("last_processed_capture_generation_id")
    if new_generation:
        if generated <= boundary:
            raise ValueError("pre-activation architecture generation rejected")
        if (reference - generated).total_seconds() > 900:
            raise ValueError("new architecture generation stale")
        candidates: list[dict[str, Any]] = []
        for raw in architecture.get("observations") or []:
            if not isinstance(raw, Mapping):
                continue
            candidate, _ = _eligible_observation(raw)
            if candidate is not None:
                candidates.append(candidate)
        for candidate in sorted(candidates, key=lambda row: row["observed_at_utc"]):
            key = candidate["station_day_id"]
            if key in samples:
                continue
            observed = parse_time(candidate["observed_at_utc"])
            if observed is None or observed <= boundary:
                continue
            prior = _prior_samples(samples.values(), observed=observed)
            calibration = calibrate_probability(
                float(candidate["base_probability_reached_final"]),
                phase=str(candidate.get("phase") or ""),
                verdict=str(candidate.get("fifth_layer_verdict") or ""),
                prior_samples=prior,
            )
            sample = {
                **candidate,
                "schema_version": "reached_vs_next_calibration_sample_v1",
                "status": "PENDING_OFFICIAL_CLOSEOUT",
                "frozen_at_utc": reference.isoformat(),
                "calibrated_probability_reached_final": calibration[
                    "probability_reached_final"
                ],
                "calibrated_probability_next_or_hotter": calibration[
                    "probability_next_or_hotter"
                ],
                "calibration_receipt": calibration,
                "decision_influence": False,
            }
            sample["sample_id"] = digest({
                "station_day_id": key,
                "observation_id": sample.get("observation_id"),
                "activation_boundary_utc": current.get("activation_boundary_utc"),
            })
            samples[key] = sample
            journal_rows.append({"event": "prediction_frozen", **sample, "safety": dict(SAFETY)})
        current["last_processed_capture_generation_id"] = generation
    passports = _passport_index(closeouts)
    for key, sample in list(samples.items()):
        if sample.get("status") != "PENDING_OFFICIAL_CLOSEOUT":
            continue
        passport = passports.get(key)
        if passport is None:
            continue
        resolved, reason = resolve_sample(sample, passport, reference=reference)
        if resolved is not None:
            samples[key] = resolved
            journal_rows.append({"event": "prediction_resolved", **resolved, "safety": dict(SAFETY)})
        elif reason == "official_final_below_settlement_authorized_reached_bucket":
            invalid = {
                **sample,
                "status": "QUARANTINED_SOURCE_CONTRADICTION",
                "quarantined_at_utc": reference.isoformat(),
                "quarantine_reason": reason,
                "official_closeout_passport_sha256": passport.get("passport_sha256"),
            }
            samples[key] = invalid
            journal_rows.append({"event": "prediction_quarantined", **invalid, "safety": dict(SAFETY)})
    resolved_rows = sorted(
        (row for row in samples.values() if row.get("status") == "RESOLVED"),
        key=lambda row: str(row.get("resolved_at_utc") or ""),
    )
    if len(resolved_rows) > MAX_RESOLVED_SAMPLES:
        keep_ids = {row["station_day_id"] for row in resolved_rows[-MAX_RESOLVED_SAMPLES:]}
        samples = {
            key: row for key, row in samples.items()
            if row.get("status") != "RESOLVED" or key in keep_ids
        }
    next_state = seal_state({
        **_unsigned_state(current),
        "samples": samples,
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })
    report = build_report(next_state, reference=reference)
    return next_state, report, journal_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--architecture",
        type=Path,
        default=ROOT / "outputs/weather_architecture_repair_shadow_v1/latest.json",
    )
    parser.add_argument(
        "--official-closeouts",
        type=Path,
        default=ROOT / "outputs/official_weather_closeouts/latest.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "outputs/reached_vs_next_calibration_shadow_v1",
    )
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    architecture = read_json(args.architecture)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        state = initialize_state(architecture, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", build_report(state, reference=now))
        print(canonical({
            "initialized": True,
            "activation_boundary_utc": state["activation_boundary_utc"],
            **SAFETY,
        }))
        return 0
    state, report, journal_rows = process_cycle(
        architecture,
        read_json(args.official_closeouts),
        read_json(state_path),
        reference=now,
    )
    append_jsonl(
        args.output_dir / f"journal_{now.date().isoformat()}.jsonl",
        journal_rows,
    )
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical({
        "journal_events": len(journal_rows),
        "summary": report["summary"],
        **SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
