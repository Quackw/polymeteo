from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_manual_micro_package import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_manual_micro_package_selects_top_three_manual_rows(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    action = tmp_path / "action.json"
    write_json(
        ladder,
        {
            "rows": [
                {"ladder": "manual_micro_ready", "score": 10, "icao": "A", "strategy": "s1", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 99, "icao": "B", "strategy": "s1", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 50, "icao": "C", "strategy": "s1", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 70, "icao": "D", "strategy": "s1", "side": "YES"},
                {"ladder": "blocked", "score": 100, "icao": "E", "strategy": "s1", "side": "YES"},
            ]
        },
    )
    write_json(forward, {"rows": []})
    write_json(
        action,
        {
            "rows": [
                {"action": "manual_package_review", "icao": "B", "strategy": "s1", "side": "YES"},
                {"action": "manual_package_review", "icao": "D", "strategy": "s1", "side": "YES"},
                {"action": "manual_package_review", "icao": "C", "strategy": "s1", "side": "YES"},
            ]
        },
    )

    payload = build_payload(ladder_json=ladder, forward_json=forward, action_json=action, top_n=3)

    assert payload["summary"]["top_icaos"] == ["B", "D", "C"]
    assert payload["summary"]["manual_only"] == 3
    assert payload["summary"]["review_only_rows"] == 3
    assert payload["summary"]["stake_ready_rows"] == 0
    assert payload["summary"]["manual_ready_icaos"] == ["B", "D", "C"]


def test_micro_package_marks_auto_ready_forward_clean_as_not_auto_wired(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    action = tmp_path / "action.json"
    write_json(ladder, {"rows": [{"ladder": "auto_micro_ready", "score": 99, "icao": "ZUCK", "strategy": "printed_bucket_market_lag_v2", "side": "YES"}]})
    write_json(
        forward,
        {
            "rows": [
                {
                    "status": "forward_clean",
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "blockers": [],
                }
            ]
        },
    )
    write_json(
        action,
        {
            "rows": [
                {
                    "action": "manual_package_review",
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                }
            ]
        },
    )

    payload = build_payload(ladder_json=ladder, forward_json=forward, action_json=action)

    assert payload["rows"][0]["forward_status"] == "forward_clean"
    assert payload["rows"][0]["ladder"] == "auto_micro_ready"
    assert payload["rows"][0]["recommended_stake_usd"] == 1
    assert payload["rows"][0]["review_status"] == "current_forward_clean_review"
    assert payload["summary"]["auto_ready_icaos"] == ["ZUCK"]
    assert "explicit live gate" in payload["rows"][0]["why_not_auto"]


def test_manual_micro_package_ignores_ladder_rows_not_in_action_board(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    action = tmp_path / "action.json"
    write_json(
        ladder,
        {
            "rows": [
                {"ladder": "manual_micro_ready", "score": 100, "icao": "NZWN", "strategy": "printed_bucket_market_lag_v2", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 98, "icao": "RJTT", "strategy": "printed_bucket_market_lag_v2", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 95, "icao": "KLGA", "strategy": "pre_peak_stall_upper_NO", "side": "NO"},
            ]
        },
    )
    write_json(forward, {"rows": []})
    write_json(
        action,
        {
            "rows": [
                {
                    "action": "manual_package_review",
                    "icao": "NZWN",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "city_money_status": "manual_micro_ready",
                    "city_rating": "C",
                },
                {
                    "action": "blocked_repair",
                    "icao": "RJTT",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                },
            ]
        },
    )

    payload = build_payload(ladder_json=ladder, forward_json=forward, action_json=action)

    assert payload["summary"]["top_icaos"] == ["NZWN"]
