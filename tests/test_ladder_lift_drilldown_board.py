from __future__ import annotations

import json
from pathlib import Path

from scripts import ladder_lift_drilldown_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(tmp_path: Path, *, pre_rows: list[dict], forward_rows: list[dict] | None = None, money_rows: list[dict] | None = None) -> dict:
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    money = tmp_path / "money.json"
    write_json(pre, {"rows": pre_rows})
    write_json(forward, {"rows": forward_rows or []})
    write_json(money, {"rows": money_rows or []})
    return board.build_payload(
        pre_helicopter_json=pre,
        forward_monitor_json=forward,
        money_blocker_json=money,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def test_drilldown_reviews_lifting_historical_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "icao": "ZUUU",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 32,
                "current_price": 0.22,
                "recent_move": 0.17,
                "score": 100,
                "blockers": ["historical_pair_blocked_for_money"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["drilldown_status"] == "review_too_strict_history"
    assert row["next_repair"] == "review_history_blocker"
    assert payload["summary"]["review_too_strict"] == 1


def test_drilldown_respects_late_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "icao": "WMKK",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 33,
                "current_price": 0.93,
                "recent_move": 0.50,
                "score": 90,
                "blockers": ["after_fact_price:0.930>=0.80"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["drilldown_status"] == "fair_block_late_price"
    assert row["next_repair"] == "respect_hard_blocker"
    assert payload["summary"]["review_too_strict"] == 0


def test_drilldown_separates_expensive_entry_from_afterfact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "icao": "RKPK",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 24,
                "current_price": 0.41,
                "recent_move": 0.15,
                "score": 90,
                "blockers": ["price_too_high:0.410>0.35"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["drilldown_status"] == "fair_block_entry_too_high"
    assert row["next_repair"] == "wait_for_cheaper_forward_clean_entry"
    assert payload["summary"]["review_too_strict"] == 0


def test_drilldown_respects_winner_neighbor_afterfact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 33,
                "current_price": 0.005,
                "recent_move": 0.0,
                "score": 92,
                "blockers": ["winner_neighbor_afterfact:34@0.970>=0.80", "price_low_but_not_lifting_yet"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["drilldown_status"] == "fair_block_late_price"
    assert row["next_repair"] == "respect_hard_blocker"
    assert payload["summary"]["review_too_strict"] == 0


def test_drilldown_watches_low_bucket_without_lift(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "icao": "RPLL",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 33,
                "current_price": 0.075,
                "recent_move": 0.01,
                "score": 78,
                "blockers": ["price_low_but_not_lifting_yet"],
            }
        ],
    )

    assert payload["rows"][0]["drilldown_status"] == "watch_for_lift_confirmation"


def test_drilldown_respects_source_d_before_ladder_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "icao": "RPLL",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 33,
                "current_price": 0.024,
                "recent_move": 0.0,
                "score": 72,
                "blockers": ["ladder_shape_not_local:0.959>0.400", "source_not_ready:D"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["drilldown_status"] == "fair_block_source_repair"
    assert row["next_repair"] == "repair_source_before_ladder"
    assert payload["summary"]["review_too_strict"] == 0
