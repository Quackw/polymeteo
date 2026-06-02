from __future__ import annotations

import json
from pathlib import Path

from scripts.money_promotion_action_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def ladder_row(icao: str, *, ladder: str = "manual_micro_ready", score: int = 90) -> dict:
    return {
        "icao": icao,
        "city": "Test City",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "sample_bucket_c": 27,
        "best_entry": 0.12,
        "paper_pnl_usd": 5.0,
        "win_rate": 1.0,
        "source_grade": "B",
        "ladder": ladder,
        "score": score,
        "blockers": [],
    }


def test_action_board_prioritizes_manual_package_rows(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    manual = tmp_path / "manual.json"
    printed = tmp_path / "printed.json"
    money = tmp_path / "money.json"

    write_json(ladder, {"rows": [ladder_row("NZWN", score=80), ladder_row("ZUCK", score=99)]})
    write_json(forward, {"rows": []})
    write_json(manual, {"rows": [{"icao": "NZWN", "strategy": "printed_bucket_market_lag_v2", "side": "YES"}]})
    write_json(printed, {"rows": [{"icao": "NZWN", "verdict": "manual_money_candidate"}]})
    write_json(money, {"summary": {"manual_or_better": 1}})

    payload = build_payload(
        ladder_json=ladder,
        forward_json=forward,
        manual_package_json=manual,
        printed_v2_json=printed,
        money_board_json=money,
    )

    assert payload["summary"]["manual_package_review"] == 1
    assert payload["summary"]["wait_forward_signal"] == 1
    assert payload["rows"][0]["icao"] == "NZWN"
    assert payload["rows"][0]["action"] == "manual_package_review"
    assert payload["rows"][0]["recommended_stake_usd"] == 0
    assert payload["rows"][0]["review_status"] == "missing_forward_review_only"
    assert payload["rows"][0]["money_allowed_by_this_report"] is False


def test_action_board_uses_forward_clean_as_manual_package_review(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    manual = tmp_path / "manual.json"
    printed = tmp_path / "printed.json"
    money = tmp_path / "money.json"

    write_json(ladder, {"rows": [ladder_row("ZUCK")]})
    write_json(
        forward,
        {
            "rows": [
                {
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "status": "forward_clean",
                    "blockers": [],
                }
            ]
        },
    )
    write_json(manual, {"rows": []})
    write_json(printed, {"rows": []})
    write_json(money, {"summary": {}})

    payload = build_payload(
        ladder_json=ladder,
        forward_json=forward,
        manual_package_json=manual,
        printed_v2_json=printed,
        money_board_json=money,
    )

    assert payload["summary"]["manual_package_review"] == 1
    assert payload["rows"][0]["forward_status"] == "forward_clean"
    assert payload["rows"][0]["recommended_stake_usd"] == 1
    assert payload["rows"][0]["review_status"] == "current_forward_clean_review"


def test_action_board_keeps_blocked_rows_in_repair_lane(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    manual = tmp_path / "manual.json"
    printed = tmp_path / "printed.json"
    money = tmp_path / "money.json"

    row = ladder_row("RKPK", ladder="blocked", score=10)
    row["blockers"] = ["source_grade_not_allowed:D"]
    write_json(ladder, {"rows": [row]})
    write_json(forward, {"rows": []})
    write_json(manual, {"rows": []})
    write_json(printed, {"rows": []})
    write_json(money, {"summary": {}})

    payload = build_payload(
        ladder_json=ladder,
        forward_json=forward,
        manual_package_json=manual,
        printed_v2_json=printed,
        money_board_json=money,
    )

    assert payload["summary"]["blocked_repair"] == 1
    assert payload["rows"][0]["action"] == "blocked_repair"
    assert "source_grade_not_allowed:D" in payload["rows"][0]["blockers"]


def test_action_board_blocks_manual_package_when_city_layer_is_repair(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    manual = tmp_path / "manual.json"
    printed = tmp_path / "printed.json"
    money = tmp_path / "money.json"

    write_json(ladder, {"rows": [ladder_row("KLGA", score=95)]})
    write_json(forward, {"rows": []})
    write_json(manual, {"rows": [{"icao": "KLGA", "strategy": "printed_bucket_market_lag_v2", "side": "YES"}]})
    write_json(printed, {"rows": []})
    write_json(
        money,
        {
            "rows": [
                {
                    "icao": "KLGA",
                    "money_status": "blocked_repair",
                    "rating": "D",
                    "repair_lane": "watch_repair",
                }
            ]
        },
    )

    payload = build_payload(
        ladder_json=ladder,
        forward_json=forward,
        manual_package_json=manual,
        printed_v2_json=printed,
        money_board_json=money,
    )

    assert payload["summary"]["manual_package_review"] == 0
    assert payload["summary"]["blocked_repair"] == 1
    assert payload["rows"][0]["action"] == "blocked_repair"
    assert "city_money_status:blocked_repair" in payload["rows"][0]["blockers"]
