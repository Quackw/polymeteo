from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/build_cycle4_readiness_v1.py"
SPEC = importlib.util.spec_from_file_location("cycle4_readiness", SCRIPT)
assert SPEC and SPEC.loader
readiness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(readiness)


NOW = datetime(2026, 8, 14, 0, 0, tzinfo=timezone.utc)


def artifacts(*, pending: int = 3, resolved: int = 0, stale: bool = False):
    generated = NOW - timedelta(hours=1) if stale else NOW - timedelta(minutes=2)
    identity = {
        "schema_version": "runtime_code_identity_audit_v1",
        "status": "PROVEN",
        "manifest_id": "cycle3-frozen",
    }
    authority = {
        "schema_version": "weather_source_authority_audit_v1",
        "generated_at_utc": generated.isoformat(),
        "overall_status": "NO_EVIDENCE",
        "summary": {
            "positive_entry_allowed_count": 4,
            "green_count": 4,
            "broken_count": 0,
        },
        "safety": dict(readiness.SAFETY),
    }
    architecture = {
        "schema_version": "weather_architecture_repair_shadow_report_v4",
        "generated_at_utc": generated.isoformat(),
        "observations": [{"status": "NO_EVIDENCE", "reasons": ["no_edge"]}],
        "safety": dict(readiness.SAFETY),
    }
    lab = {
        "schema_version": "weather_reprice_strategy_lab_report_v1",
        "generated_at_utc": generated.isoformat(),
        **readiness.SAFETY,
        "summary": {
            "source_authority_contract": "settlement_authority_required_for_every_new_paper_entry_v1",
            "coherent_exposure_contract": "one_active_entry_group_per_station_date_bucket_v1",
            "primary_forward_families": list(readiness.EXPECTED_PRIMARY),
            "probation_families": list(readiness.EXPECTED_PROBATION),
            "quarantined_families": list(readiness.EXPECTED_QUARANTINE),
        },
        "cycle_truth_by_local_date": {"2026-08-13": {
            "official_hold_entries": 3,
            "official_hold_closed": 3 - pending,
            "official_hold_pending": pending,
            "official_hold_pnl_usd": -1.0,
        }},
    }
    calibration = {
        "schema_version": "reached_vs_next_calibration_shadow_report_v1",
        "generated_at_utc": generated.isoformat(),
        "summary": {
            "resolved_independent_station_days": resolved,
            "minimum_required_independent_station_days": 20,
            "calibration_improves_both_scores": resolved >= 20,
        },
        "safety": dict(readiness.SAFETY),
    }
    official = {"passports": {f"S{i}|2026-08-13": {
        "market_date": "2026-08-13",
        "status": "PROVEN",
        "source_finalized": True,
        "station_aligned": True,
        "date_aligned": True,
    } for i in range(3)}}
    return identity, authority, architecture, lab, calibration, official


def build(**kwargs):
    values = artifacts(**kwargs)
    return readiness.build_report(
        identity=values[0], source_authority=values[1], architecture=values[2],
        lab=values[3], calibration=values[4], official=values[5], reference=NOW,
    )


def test_technical_collection_is_separate_from_model_promotion() -> None:
    report = build(pending=3, resolved=0)

    assert report["status"] == "TECHNICALLY_READY"
    assert report["cycle4_paper_collection_allowed"] is True
    assert report["model_promotion_allowed"] is False
    assert report["formula_change_allowed"] is False
    assert "cycle3_official_hold_not_complete" in report["warnings"]
    assert report["safety"] == readiness.SAFETY


def test_model_promotion_needs_complete_cycle_and_accepted_calibration() -> None:
    report = build(pending=0, resolved=20)

    assert report["cycle4_paper_collection_allowed"] is True
    assert report["model_promotion_allowed"] is True


def test_stale_artifact_blocks_collection_fail_closed() -> None:
    report = build(stale=True)

    assert report["status"] == "BLOCKED"
    assert report["cycle4_paper_collection_allowed"] is False
    assert "source_authority_artifact_stale_or_clock_invalid" in report["blockers"]


def test_family_partition_drift_blocks_collection() -> None:
    values = list(artifacts())
    values[3]["summary"]["quarantined_families"] = []
    report = readiness.build_report(
        identity=values[0], source_authority=values[1], architecture=values[2],
        lab=values[3], calibration=values[4], official=values[5], reference=NOW,
    )

    assert report["cycle4_paper_collection_allowed"] is False
    assert "quarantine_family_partition_changed" in report["blockers"]


def test_any_safety_authority_or_identity_regression_blocks() -> None:
    values = list(artifacts())
    values[0]["status"] = "NO_EVIDENCE"
    values[1]["safety"]["orders_sent"] = True
    values[3]["summary"]["source_authority_contract"] = "missing"
    report = readiness.build_report(
        identity=values[0], source_authority=values[1], architecture=values[2],
        lab=values[3], calibration=values[4], official=values[5], reference=NOW,
    )

    assert report["cycle4_paper_collection_allowed"] is False
    assert "runtime_identity_not_proven" in report["blockers"]
    assert "source_authority_safety_contract_mismatch" in report["blockers"]
    assert "lab_source_authority_contract_missing" in report["blockers"]
