#!/usr/bin/env python3
"""Build the fail-closed readiness receipt for the fourth PSF paper cycle.

The receipt deliberately separates two permissions:

* technical paper collection may continue when the repaired data/runtime chain
  is fresh and its safety contracts are intact;
* model promotion remains blocked until independent official closeouts and the
  reached-vs-next calibration acceptance contract are complete.

This program is an observer.  It cannot trade, send Telegram messages, change
risk, or modify any model formula.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
REPORT_SCHEMA = "psf_cycle4_readiness_report_v1"
EXPECTED_PRIMARY = ["PEAK_TRANSITION"]
EXPECTED_PROBATION = sorted([
    "ADJACENT_EXCLUSION",
    "PERSISTENT_VALUE_TOP2",
    "PRICE_RECHECK_REACHED",
    "RUN_CONSENSUS_PERSISTENCE",
])
EXPECTED_QUARANTINE = sorted([
    "EARLY_RUN_MATCHED",
    "HEATING_MOMENTUM",
    "MODEL_REVISION",
    "PRICE_RECHECK_MODAL_NEXT",
    "REMAINING_HEAT_BUDGET",
    "STATION_JUMP_LAG",
])
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def parse_time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _fresh(
    artifact: Mapping[str, Any], *, reference: datetime, max_age_seconds: float,
) -> tuple[bool, float | None]:
    generated = parse_time(artifact.get("generated_at_utc"))
    if generated is None or generated > reference:
        return False, None
    age = (reference - generated).total_seconds()
    return age <= max_age_seconds, age


def _artifact_safety(artifact: Mapping[str, Any]) -> Mapping[str, Any] | None:
    raw = artifact.get("safety")
    if isinstance(raw, Mapping):
        return raw
    # The reprice lab exposes the same immutable safety flags at top level.
    if all(key in artifact for key in SAFETY):
        return {key: artifact.get(key) for key in SAFETY}
    return None


def _official_aug13(official: Mapping[str, Any]) -> dict[str, int]:
    passports = official.get("passports")
    if not isinstance(passports, Mapping):
        return {"total": 0, "proven_finalized": 0, "pending": 0}
    rows = [
        row for row in passports.values()
        if isinstance(row, Mapping)
        and str(row.get("market_date") or row.get("local_date") or "") == "2026-08-13"
    ]
    proven = sum(
        row.get("status") == "PROVEN"
        and row.get("source_finalized") is True
        and row.get("station_aligned") is True
        and row.get("date_aligned") is True
        for row in rows
    )
    return {"total": len(rows), "proven_finalized": proven, "pending": len(rows) - proven}


def build_report(
    *,
    identity: Mapping[str, Any],
    source_authority: Mapping[str, Any],
    architecture: Mapping[str, Any],
    lab: Mapping[str, Any],
    calibration: Mapping[str, Any],
    official: Mapping[str, Any],
    reference: datetime,
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []

    if identity.get("schema_version") != "runtime_code_identity_audit_v1":
        blockers.append("runtime_identity_schema_missing")
    if identity.get("status") != "PROVEN":
        blockers.append("runtime_identity_not_proven")

    artifact_specs = (
        ("source_authority", source_authority, "weather_source_authority_audit_v1"),
        ("architecture", architecture, "weather_architecture_repair_shadow_report_v4"),
        ("lab", lab, "weather_reprice_strategy_lab_report_v1"),
        ("calibration", calibration, "reached_vs_next_calibration_shadow_report_v1"),
    )
    freshness: dict[str, Any] = {}
    for name, artifact, schema in artifact_specs:
        if artifact.get("schema_version") != schema:
            blockers.append(f"{name}_schema_mismatch")
        safe = _artifact_safety(artifact)
        if safe != SAFETY:
            blockers.append(f"{name}_safety_contract_mismatch")
        fresh, age = _fresh(artifact, reference=reference, max_age_seconds=1_200)
        freshness[name] = {"fresh": fresh, "age_seconds": age}
        if not fresh:
            blockers.append(f"{name}_artifact_stale_or_clock_invalid")

    summary = lab.get("summary") if isinstance(lab.get("summary"), Mapping) else {}
    if summary.get("source_authority_contract") != (
        "settlement_authority_required_for_every_new_paper_entry_v1"
    ):
        blockers.append("lab_source_authority_contract_missing")
    if summary.get("coherent_exposure_contract") != (
        "one_active_entry_group_per_station_date_bucket_v1"
    ):
        blockers.append("lab_coherent_exposure_contract_missing")
    if sorted(summary.get("primary_forward_families") or []) != EXPECTED_PRIMARY:
        blockers.append("primary_family_partition_changed")
    if sorted(summary.get("probation_families") or []) != EXPECTED_PROBATION:
        blockers.append("probation_family_partition_changed")
    if sorted(summary.get("quarantined_families") or []) != EXPECTED_QUARANTINE:
        blockers.append("quarantine_family_partition_changed")

    authority_summary = (
        source_authority.get("summary")
        if isinstance(source_authority.get("summary"), Mapping) else {}
    )
    positive_allowed = int(authority_summary.get("positive_entry_allowed_count") or 0)
    if positive_allowed <= 0:
        warnings.append("no_current_settlement_authorized_station_day")

    observations = architecture.get("observations")
    observations = observations if isinstance(observations, list) else []
    proven_observations = sum(
        isinstance(row, Mapping)
        and row.get("status") == "PROVEN"
        and row.get("reasons") in ([], None)
        for row in observations
    )
    if observations and proven_observations == 0:
        warnings.append("architecture_has_no_proven_candidate_in_latest_generation")

    cycle = lab.get("cycle_truth_by_local_date")
    cycle = cycle.get("2026-08-13") if isinstance(cycle, Mapping) else {}
    cycle = cycle if isinstance(cycle, Mapping) else {}
    cycle_entries = int(cycle.get("official_hold_entries") or 0)
    cycle_closed = int(cycle.get("official_hold_closed") or 0)
    cycle_pending = int(cycle.get("official_hold_pending") or 0)
    if cycle_pending > 0 or cycle_entries == 0:
        warnings.append("cycle3_official_hold_not_complete")

    cal_summary = (
        calibration.get("summary")
        if isinstance(calibration.get("summary"), Mapping) else {}
    )
    resolved = int(cal_summary.get("resolved_independent_station_days") or 0)
    required = int(cal_summary.get("minimum_required_independent_station_days") or 20)
    calibration_accepted = (
        resolved >= required
        and cal_summary.get("calibration_improves_both_scores") is True
    )
    if not calibration_accepted:
        warnings.append("reached_vs_next_calibration_not_accepted")

    official_aug13 = _official_aug13(official)
    if official_aug13["pending"] > 0 or official_aug13["total"] == 0:
        warnings.append("official_aug13_closeout_set_incomplete")

    technical_ready = not blockers
    model_promotion_allowed = (
        technical_ready
        and cycle_entries > 0
        and cycle_pending == 0
        and official_aug13["total"] > 0
        and official_aug13["pending"] == 0
        and calibration_accepted
    )
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "status": "TECHNICALLY_READY" if technical_ready else "BLOCKED",
        "cycle4_paper_collection_allowed": technical_ready,
        "model_promotion_allowed": model_promotion_allowed,
        "formula_change_allowed": False,
        "profit_proven": False,
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "runtime_identity": {
            "status": identity.get("status"),
            "manifest_id": identity.get("manifest_id"),
        },
        "freshness": freshness,
        "source_authority": {
            "overall_status": source_authority.get("overall_status"),
            "positive_entry_allowed_count": positive_allowed,
            "green_count": int(authority_summary.get("green_count") or 0),
            "broken_count": int(authority_summary.get("broken_count") or 0),
        },
        "architecture": {
            "observation_count": len(observations),
            "proven_observation_count": proven_observations,
        },
        "cycle3_official_hold": {
            "entries": cycle_entries,
            "closed": cycle_closed,
            "pending": cycle_pending,
            "pnl_usd": cycle.get("official_hold_pnl_usd"),
        },
        "official_aug13_closeouts": official_aug13,
        "reached_vs_next_calibration": {
            "resolved_independent_station_days": resolved,
            "minimum_required_independent_station_days": required,
            "accepted": calibration_accepted,
        },
        "frozen_family_partition": {
            "primary": EXPECTED_PRIMARY,
            "probation": EXPECTED_PROBATION,
            "quarantine": EXPECTED_QUARANTINE,
        },
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--now")
    args = parser.parse_args()
    root = args.root.resolve()
    reference = parse_time(args.now) if args.now else datetime.now(timezone.utc)
    if reference is None:
        raise SystemExit("invalid --now")
    report = build_report(
        identity=read_json(root / "outputs/runtime_code_identity/latest.json"),
        source_authority=read_json(root / "outputs/weather_source_authority_audit_v1/latest.json"),
        architecture=read_json(root / "outputs/weather_architecture_repair_shadow_v1/latest.json"),
        lab=read_json(root / "outputs/weather_reprice_strategy_lab_v1/latest.json"),
        calibration=read_json(root / "outputs/reached_vs_next_calibration_shadow_v1/latest.json"),
        official=read_json(root / "outputs/official_weather_closeouts/latest.json"),
        reference=reference,
    )
    output = args.output or root / "outputs/psf_cycle4_readiness_v1/latest.json"
    atomic_json(output, report)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report["cycle4_paper_collection_allowed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
