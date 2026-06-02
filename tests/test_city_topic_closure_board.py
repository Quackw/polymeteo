from __future__ import annotations

import json
from pathlib import Path

from scripts.city_topic_closure_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"summary": {}, "rows": []})
    return path


def test_city_closure_board_marks_base_blockers(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"summary": {"by_rating": {"D": 1}, "by_router_strategy": {"none": 1}}, "rows": [{"icao": "SBGR", "rating": "D", "router_strategy": "none"}]})
    write_json(source, {"summary": {"mismatches": 1}, "rows": []})
    write_json(hard, {"summary": {"hard_source_city_count": 1, "hard_source_icaos": ["SBGR"]}, "rows": []})

    payload = build_payload(
        passport_json=passport,
        source_passport_json=source,
        hard_source_json=hard,
        runtime_progress_json=e,
        queue_json=e,
        pre_json=e,
        money_action_json=e,
    )

    assert payload["summary"]["base_layer_closed"] is False
    assert "rating_D_present" in payload["summary"]["base_blockers"]
    assert "settlement_mismatches_present" in payload["summary"]["base_blockers"]
    assert "hard_source_p0_present" in payload["summary"]["base_blockers"]


def test_city_closure_board_prioritizes_runtime_repair(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    runtime = tmp_path / "runtime.json"
    e = empty(tmp_path / "empty.json")
    write_json(passport, {"summary": {"by_rating": {"C": 1}, "by_router_strategy": {"printed_bucket_market_lag_v2": 1}}, "rows": [{"icao": "SBGR", "city": "Sao Paulo", "rating": "C", "router_strategy": "printed_bucket_market_lag_v2"}]})
    write_json(source, {"summary": {"mismatches": 0}, "rows": []})
    write_json(hard, {"summary": {"hard_source_city_count": 0, "hard_source_icaos": []}, "rows": []})
    write_json(runtime, {"summary": {}, "rows": [{"icao": "SBGR", "repair_status": "still_blocked", "consecutive_pass": 0, "required_clean_samples": 3, "next_action": "repair stale actual"}]})

    payload = build_payload(
        passport_json=passport,
        source_passport_json=source,
        hard_source_json=hard,
        runtime_progress_json=runtime,
        queue_json=e,
        pre_json=e,
        money_action_json=e,
    )

    row = payload["rows"][0]
    assert payload["summary"]["base_layer_closed"] is True
    assert row["phase"] == "runtime_repair"
    assert row["next_action"] == "repair stale actual"
    assert payload["summary"]["runtime_repair_icaos"] == ["SBGR"]


def test_city_closure_board_builds_money_shortlist_and_forward_wait(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    money = tmp_path / "money.json"
    queue = tmp_path / "queue.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        passport,
        {
            "summary": {"by_rating": {"C": 2}, "by_router_strategy": {"printed_bucket_market_lag_v2": 2}},
            "rows": [
                {"icao": "NZWN", "city": "Wellington", "rating": "C", "router_strategy": "printed_bucket_market_lag_v2"},
                {"icao": "EPWA", "city": "Warsaw", "rating": "C", "router_strategy": "printed_bucket_market_lag_v2"},
            ],
        },
    )
    write_json(source, {"summary": {"mismatches": 0}, "rows": []})
    write_json(hard, {"summary": {"hard_source_city_count": 0, "hard_source_icaos": []}, "rows": []})
    write_json(
        money,
        {
            "rows": [
                {"icao": "NZWN", "action": "manual_package_review", "strategy": "printed_bucket_market_lag_v2", "score": 95},
                {"icao": "EPWA", "action": "wait_forward_signal", "strategy": "printed_bucket_market_lag_v2", "score": 88, "next_action": "wait for forward"},
            ]
        },
    )
    write_json(queue, {"rows": [{"icao": "NZWN", "outcome": "helicopter"}, {"icao": "EPWA", "outcome": "pending_quote_path"}]})

    payload = build_payload(
        passport_json=passport,
        source_passport_json=source,
        hard_source_json=hard,
        runtime_progress_json=e,
        queue_json=queue,
        pre_json=e,
        money_action_json=money,
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["NZWN"]["phase"] == "manual_money_shortlist"
    assert by_icao["EPWA"]["phase"] == "wait_forward_signal"
    assert payload["summary"]["operationally_closed"] is True
