from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_live_gap_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_live_gap_audit_splits_degraded_cities_and_shadow_candidates(tmp_path: Path) -> None:
    stabilization = tmp_path / "stabilization.json"
    source = tmp_path / "source.json"
    corridor = tmp_path / "corridor.json"
    blocker = tmp_path / "blocker.json"
    near = tmp_path / "near.json"
    write_json(
        stabilization,
        {
            "rows": [
                {
                    "icao": "LEMD",
                    "city": "Madrid",
                    "status": "degraded",
                    "reasons": "source_conflict|preview_blocked",
                    "candidate_labels": "post_peak_upper_NO",
                    "quote_rows": 3,
                    "shadow_rows": 0,
                    "live_pass_rows": 0,
                    "actual_bucket": "32",
                    "actual_bucket_scanned": True,
                },
                {
                    "icao": "EGLC",
                    "city": "London",
                    "status": "shadow",
                    "reasons": "preview_blocked",
                },
            ]
        },
    )
    write_json(source, {"summary": {"actual_bucket_not_scanned": 0}, "rows": []})
    write_json(
        corridor,
        {
            "summary": {"pass_live_corridor": 0, "pass_shadow_corridor": 1, "too_expensive_now": 1},
            "rows": [
                {
                    "icao": "EGLC",
                    "city": "London",
                    "thermal_core_label": "yes_ladder_hot",
                    "side": "YES",
                    "bucket_c": 24,
                    "thermal_core_corridor_decision": "pass_shadow_corridor",
                    "thermal_core_corridor_price": 0.07,
                    "thermal_core_corridor_score": 80,
                    "thermal_core_corridor_blockers": ["review_verdict_not_yes_ladder_hot:shadow_only"],
                }
            ],
        },
    )
    write_json(blocker, {"summary": {"next_focus": ["track YES_ladder_hot repricing exits"]}})
    write_json(near, {"summary": {"cards": 3}})

    payload = build_payload(
        stabilization_json=stabilization,
        source_json=source,
        corridor_json=corridor,
        blocker_json=blocker,
        near_deal_json=near,
        generated_at_utc="2026-05-24T13:45:00+00:00",
    )

    assert payload["summary"]["degraded_cities"] == 1
    assert payload["summary"]["shadow_candidates"] == 1
    assert payload["summary"]["by_axis"]["source"] == 1
    assert payload["summary"]["by_axis"]["strategy_promotion"] == 1
    assert payload["degraded_rows"][0]["action"] == "clear hard source conflict for repeated cycles"
    assert payload["shadow_rows"][0]["action"] == "shadow only until YES-LP exit monitor proves targets/stops"


def test_live_gap_audit_marks_shadow_price_gap_as_earlier_detection(tmp_path: Path) -> None:
    stabilization = tmp_path / "stabilization.json"
    source = tmp_path / "source.json"
    corridor = tmp_path / "corridor.json"
    blocker = tmp_path / "blocker.json"
    near = tmp_path / "near.json"
    write_json(stabilization, {"rows": []})
    write_json(source, {"summary": {}})
    write_json(
        corridor,
        {
            "summary": {"pass_shadow_corridor": 1},
            "rows": [
                {
                    "icao": "EPWA",
                    "city": "Warsaw",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "thermal_core_corridor_decision": "pass_shadow_corridor",
                    "thermal_core_corridor_price": 0.41,
                    "opportunity_timing": "too_expensive_now",
                    "thermal_core_corridor_blockers": ["no_price_above_live_cap:0.410>0.220"],
                }
            ],
        },
    )
    write_json(blocker, {"summary": {}})
    write_json(near, {"summary": {}})

    payload = build_payload(
        stabilization_json=stabilization,
        source_json=source,
        corridor_json=corridor,
        blocker_json=blocker,
        near_deal_json=near,
    )

    assert payload["summary"]["by_axis"]["price"] == 1
    assert payload["shadow_rows"][0]["action"] == "do not chase; improve earlier detection"
