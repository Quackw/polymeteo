from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_task_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(tmp_path: Path, rows: list[dict]) -> dict:
    readiness = tmp_path / "readiness.json"
    write_json(readiness, {"rows": rows})
    return board.build_payload(readiness_json=readiness, generated_at_utc="2026-06-02T00:00:00+00:00")


def test_strategy_task_board_creates_forward_and_package_tasks(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "strategy": "pre_peak_stall_upper_NO",
                "strategy_money_status": "manual_review_with_blockers",
                "strategy_money_score": 486,
                "manual_micro_ready": 4,
                "review_only": 4,
                "strategy_money_blockers": ["missing_current_pre_helicopter_signal"],
                "top_candidates": [{"icao": "KLGA", "side": "NO", "bucket": 70, "status": "manual_review_only", "score": 175}],
            }
        ],
    )

    tasks = [row["task"] for row in payload["rows"]]
    assert tasks[:2] == ["watch_forward_clean", "build_manual_package"]
    assert payload["summary"]["by_priority"]["P0"] == 1
    assert payload["rows"][0]["top_candidates"] == ["KLGA:NO:70:manual_review_only"]


def test_strategy_task_board_adds_tighten_and_repair_tasks(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "strategy": "printed_bucket_market_lag_v2",
                "strategy_money_status": "manual_review_with_blockers",
                "strategy_money_score": 890,
                "manual_micro_ready": 9,
                "tighten_segments": 9,
                "strategy_money_blockers": ["too_many_dead_signals", "city_money_status:blocked_repair"],
            }
        ],
    )

    tasks = {row["task"] for row in payload["rows"]}
    assert {"watch_forward_clean", "build_manual_package", "tighten_dead_segments", "repair_quote_exit_or_source"} <= tasks
    assert payload["summary"]["by_task"]["tighten_dead_segments"] == 1
    assert payload["summary"]["by_task"]["repair_quote_exit_or_source"] == 1


def test_strategy_task_board_keeps_paper_and_research_separate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {"strategy": "post_peak_upper_NO", "strategy_money_status": "paper_rehearsal", "strategy_money_score": 56},
            {"strategy": "bucket_flip_upper_NO", "strategy_money_status": "research_or_learning", "strategy_money_score": 0},
        ],
    )

    by_strategy = {row["strategy"]: row["task"] for row in payload["rows"]}
    assert by_strategy["post_peak_upper_NO"] == "paper_rehearsal_closeout"
    assert by_strategy["bucket_flip_upper_NO"] == "research_hold"
