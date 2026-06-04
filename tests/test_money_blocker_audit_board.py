from __future__ import annotations

import json
from pathlib import Path

from scripts.money_blocker_audit_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(tmp_path: Path, **payloads: dict) -> dict:
    paths = {
        "execution_json": tmp_path / "execution.json",
        "strategy_decision_json": tmp_path / "decision.json",
        "pre_helicopter_json": tmp_path / "pre.json",
        "forward_monitor_json": tmp_path / "forward.json",
        "core_alignment_json": tmp_path / "align.json",
        "city_money_json": tmp_path / "city.json",
        "queue_json": tmp_path / "queue.json",
    }
    for key, path in paths.items():
        write_json(path, payloads.get(key, {"rows": []}))
    return build_payload(generated_at_utc="2026-06-04T00:00:00+00:00", **paths)


def by_icao(payload: dict, icao: str) -> dict:
    return next(row for row in payload["rows"] if row["icao"] == icao)


def test_source_city_blocker_is_hard_and_actionable(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        strategy_decision_json={
            "rows": [
                {
                    "icao": "KLGA",
                    "city": "NYC",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket": 82,
                    "decision": "blocked_by_source",
                    "blockers": ["source_not_ready:D"],
                    "price": 0.12,
                }
            ]
        },
        city_money_json={"rows": [{"icao": "KLGA", "money_status": "blocked_repair"}]},
    )

    row = by_icao(payload, "KLGA")
    assert row["primary_blocker_category"] == "source_city"
    assert "source_not_ready:D" in row["hard_blockers"]
    assert row["next_repair"] == "repair_source_or_city_money_status"
    assert payload["summary"]["top_hard_blockers"]["source_not_ready:D"] == 1


def test_ladder_blocker_can_be_marked_as_possibly_too_strict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_helicopter_json={
            "rows": [
                {
                    "icao": "RKPK",
                    "city": "Busan",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 24,
                    "verdict": "pre_helicopter_rehearsal_candidate",
                    "current_price": 0.18,
                    "recent_move": 0.11,
                    "source_grade": "B",
                    "blockers": ["ladder_shape_not_local:0.555>0.400"],
                }
            ]
        },
    )

    row = by_icao(payload, "RKPK")
    assert row["money_status"] == "paper_rehearsal"
    assert row["primary_blocker_category"] == "ladder"
    assert row["maybe_too_strict_blockers"] == ["ladder_shape_not_local:0.555>0.400"]
    assert row["next_repair"] == "review_too_strict_filter"


def test_summary_names_closest_candidates_to_manual_micro(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_helicopter_json={
            "rows": [
                {
                    "icao": "ZGSZ",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 33,
                    "verdict": "pre_helicopter_watch",
                    "current_price": 0.135,
                    "recent_move": 0.055,
                    "source_grade": "C",
                    "blockers": [],
                },
                {
                    "icao": "RJTT",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 23,
                    "verdict": "blocked_pre_helicopter",
                    "current_price": 0.96,
                    "recent_move": 0.53,
                    "source_grade": "C",
                    "blockers": ["after_fact_price:0.960>=0.80"],
                },
            ]
        },
    )

    closest = payload["summary"]["closest_to_manual_micro"]
    assert closest[0]["icao"] == "ZGSZ"
    assert closest[0]["status"] == "watch_only"
    assert payload["summary"]["manual_micro_ready"] == 0
