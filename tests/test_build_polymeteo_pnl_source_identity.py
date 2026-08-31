import json
from pathlib import Path

from scripts.build_polymeteo_pnl_source_identity import build


SAFE = {
    "paper_only": True,
    "decision_influence": False,
    "live_changed": False,
    "monetary_permission": False,
    "orders_sent": False,
    "risk_changed": False,
    "telegram_sent": False,
}


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def registry(root: Path) -> dict:
    return {
        "targets": {
            "server68": {
                "role": "weather_hunt_runtime",
                "runtime_path": str(root),
                "authoritative_surfaces": ["paper_strategy_state"],
            },
            "server174": {
                "role": "polymeteo_executor",
                "runtime_path": "/opt/polymeteo_executor",
                "non_authoritative_surfaces": ["daily_pnl"],
            },
        },
        "report_routes": {
            "daily_pnl": {
                "target": "server68",
                "authority": "paper_strategy_state",
                "reports": [
                    {"id": "cycle4", "kind": "cohort", "path": "cycle4.json"},
                    {"id": "cycle6", "kind": "cohort", "path": "cycle6.json"},
                    {"id": "dedup", "kind": "aggregate", "path": "dedup.json"},
                ],
            }
        },
    }


def test_build_accepts_legacy_cycle4_identity_and_nested_safety(tmp_path: Path) -> None:
    write_json(
        tmp_path / "cycle4.json",
        {
            "schema_version": "cycle4",
            "generated_at_utc": "2026-08-27T17:00:00+00:00",
            "current_cycle_id": "cycle4",
            "cohort_id": "reprice",
            "cycle_boundary_utc": "2026-08-13T22:01:58+00:00",
            "cycle_boundary_capture_generation_id": "generation-4",
            **SAFE,
        },
    )
    write_json(
        tmp_path / "cycle6.json",
        {
            "schema_version": "cycle6",
            "generated_at_utc": "2026-08-27T17:00:00+00:00",
            "cycle_id": "cycle6",
            "cohort_id": "confirmed",
            "activation_boundary_utc": "2026-08-15T20:57:47+00:00",
            "last_processed_capture_generation_id": "generation-6",
            "safety": SAFE,
        },
    )
    write_json(
        tmp_path / "dedup.json",
        {
            "schema_version": "dedup",
            "generated_at_utc": "2026-08-27T17:00:00+00:00",
            "aggregation_contract": {"official_hold_only": True},
            "safety": SAFE,
        },
    )

    result = build(tmp_path, registry(tmp_path))

    assert result["status"] == "PROVEN"
    assert result["source_target"] == "server68"
    assert result["root_matches_registry"] is True
    assert [row["status"] for row in result["reports"]] == ["PROVEN"] * 3
    assert result["reports"][0]["cycle_id"] == "cycle4"
    assert result["reports"][0]["capture_generation_id"] == "generation-4"


def test_build_fails_closed_when_cohort_identity_is_incomplete(tmp_path: Path) -> None:
    route = registry(tmp_path)
    route["report_routes"]["daily_pnl"]["reports"] = [
        {"id": "broken", "kind": "cohort", "path": "broken.json"}
    ]
    write_json(
        tmp_path / "broken.json",
        {
            "schema_version": "broken",
            "generated_at_utc": "2026-08-27T17:00:00+00:00",
            "cycle_id": "cycle6",
            "cohort_id": "confirmed",
            "activation_boundary_utc": "2026-08-15T20:57:47+00:00",
            "safety": SAFE,
        },
    )

    result = build(tmp_path, route)

    assert result["status"] == "NO_EVIDENCE"
    assert result["reports"][0]["reason"] == "cohort_identity_incomplete"
