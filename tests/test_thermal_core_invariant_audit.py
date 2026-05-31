from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_invariant_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_invariant_audit_marks_understood_city(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    active = tmp_path / "active.json"
    movement = tmp_path / "movement.json"
    router = tmp_path / "router.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "TEST",
                    "city": "Test City",
                    "thermal_phase": "post_peak_stall",
                    "source_grade": "B",
                    "source_status": "ok",
                    "actual_bucket": 27,
                    "hub_quote_rows": 4,
                    "warm60_c_h": 0.2,
                    "stall_h": 1.0,
                    "expected_remaining_gain_c": 0.4,
                    "router_strategy": "post_peak_upper_NO",
                    "router_permission": "shadow",
                }
            ]
        },
    )
    write_json(
        active,
        {
            "rows": [
                {
                    "icao": "TEST",
                    "confidence": "high",
                    "active_warm_window_local": "08:00-12:00",
                    "peak_plateau_window_local": "12:00-14:00",
                    "post_peak_review_window_local": "14:15-17:00",
                }
            ]
        },
    )
    write_json(movement, {"rows": [{"icao": "TEST", "thermal_points": 5, "actual_bucket": 27}]})
    write_json(router, {"rows": [{"icao": "TEST", "permission": "shadow", "phase": "post_peak_stall"}]})

    payload = build_payload(
        passport_json=passport,
        active_window_json=active,
        source_movement_json=movement,
        router_json=router,
        generated_at_utc="2026-05-31T00:00:00Z",
    )

    row = payload["rows"][0]
    assert row["core_status"] == "core_understood"
    assert row["core_grade"] == "B"
    assert row["invariant_blockers"] == []


def test_invariant_audit_exposes_source_and_market_blockers(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    active = tmp_path / "active.json"
    movement = tmp_path / "movement.json"
    router = tmp_path / "router.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "BAD",
                    "city": "Bad City",
                    "thermal_phase": "unknown",
                    "source_grade": "D",
                    "source_status": "warning",
                    "source_issues": "source_conflict|actual_bucket_not_scanned",
                    "hub_quote_rows": 0,
                    "router_permission": "blocked",
                }
            ]
        },
    )
    write_json(active, {"rows": [{"icao": "BAD", "confidence": "low"}]})
    write_json(movement, {"rows": [{"icao": "BAD", "thermal_points": 2, "issues": ["missing_actual_bucket"]}]})
    write_json(router, {"rows": [{"icao": "BAD", "permission": "blocked"}]})

    payload = build_payload(
        passport_json=passport,
        active_window_json=active,
        source_movement_json=movement,
        router_json=router,
        generated_at_utc="2026-05-31T00:00:00Z",
    )

    row = payload["rows"][0]
    assert row["core_status"] == "core_degraded"
    assert "source_conflict" in row["invariant_blockers"]
    assert "market_ladder_gap" in row["invariant_blockers"]
    assert "missing_actual_bucket" in row["invariant_blockers"]
