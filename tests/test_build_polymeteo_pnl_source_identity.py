from __future__ import annotations

import json
from pathlib import Path

from scripts import build_polymeteo_pnl_source_identity as mod


ROOT = Path(__file__).resolve().parents[1]


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def safety() -> dict:
    return {
        "paper_only": True,
        "live_changed": False,
        "orders_sent": False,
        "risk_changed": False,
        "telegram_sent": False,
    }


def registry_for(root: Path) -> dict:
    registry = json.loads((ROOT / "config/runtime_hosts.json").read_text())
    registry["targets"]["server68"]["runtime_path"] = str(root)
    return registry


def populate_reports(root: Path, registry: dict) -> None:
    for descriptor in registry["report_routes"]["daily_pnl"]["reports"]:
        value = {
            "schema_version": "test_report_v1",
            "generated_at_utc": "2026-08-16T07:00:00+00:00",
            "safety": safety(),
        }
        if descriptor["kind"] == "cohort":
            value.update({
                "cycle_id": descriptor["id"],
                "cohort_id": descriptor["id"],
                "activation_boundary_utc": "2026-08-15T20:57:47+00:00",
                "last_processed_capture_generation_id": "generation-1",
            })
        else:
            value["aggregation_contract"] = {"official_hold_only": True}
        write(root / descriptor["path"], value)


def test_identity_envelope_proves_server_cycle_boundary_and_generation(tmp_path: Path) -> None:
    registry = registry_for(tmp_path)
    populate_reports(tmp_path, registry)

    result = mod.build(tmp_path, registry)

    assert result["status"] == "PROVEN"
    assert result["source_target"] == "server68"
    assert result["source_authority"] == "paper_strategy_state"
    assert result["root_matches_registry"] is True
    assert all(row["status"] == "PROVEN" for row in result["reports"])
    cohort = next(row for row in result["reports"] if row["kind"] == "cohort")
    assert cohort["activation_boundary_utc"]
    assert cohort["capture_generation_id"] == "generation-1"


def test_missing_cohort_generation_fails_closed(tmp_path: Path) -> None:
    registry = registry_for(tmp_path)
    populate_reports(tmp_path, registry)
    descriptor = next(
        row for row in registry["report_routes"]["daily_pnl"]["reports"]
        if row["kind"] == "cohort"
    )
    report = json.loads((tmp_path / descriptor["path"]).read_text())
    report.pop("last_processed_capture_generation_id")
    write(tmp_path / descriptor["path"], report)

    result = mod.build(tmp_path, registry)

    assert result["status"] == "NO_EVIDENCE"
    failed = next(row for row in result["reports"] if row["id"] == descriptor["id"])
    assert failed["reason"] == "cohort_identity_incomplete"


def test_server174_cannot_be_substituted_for_daily_pnl(tmp_path: Path) -> None:
    registry = registry_for(tmp_path)
    registry["report_routes"]["daily_pnl"]["target"] = "server174"

    try:
        mod.build(tmp_path, registry)
    except ValueError as exc:
        assert "lacks declared authority" in str(exc)
    else:
        raise AssertionError("server174 substitution must fail")
