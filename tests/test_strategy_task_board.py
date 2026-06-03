from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_task_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    rows: list[dict],
    coverage_rows: list[dict] | None = None,
    health_rows: list[dict] | None = None,
) -> dict:
    readiness = tmp_path / "readiness.json"
    coverage = tmp_path / "coverage.json"
    health = tmp_path / "health.json"
    write_json(readiness, {"rows": rows})
    write_json(coverage, {"rows": coverage_rows or []})
    write_json(health, {"rows": health_rows or []})
    return board.build_payload(
        readiness_json=readiness,
        market_bucket_coverage_json=coverage,
        bucket_ladder_health_json=health,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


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


def test_strategy_task_board_adds_market_bucket_coverage_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [],
        [
            {
                "coverage_status": "missing_quote_helicopter",
                "icao": "ZGSZ",
                "local_date": "2026-06-03",
                "bucket_c": 34,
                "side": "YES",
                "min_price": 0.075,
                "max_price": 0.9995,
                "move": 0.9245,
            }
        ],
        [
            {
                "action": "repair_market_bucket_coverage",
                "icao": "ZGSZ",
                "local_date": "2026-06-03",
                "market_gap_buckets": [34],
            }
        ],
    )

    assert payload["summary"]["by_task"]["repair_market_bucket_coverage"] == 1
    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert row["strategy"] == "market_bucket_coverage"
    assert row["top_candidates"] == ["ZGSZ:YES:34:2026-06-03:0.075->0.9995"]
    assert row["money_allowed_by_this_report"] is False


def test_strategy_task_board_keeps_historical_market_bucket_repairs_out_of_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [],
        [
            {
                "coverage_status": "missing_quote_helicopter",
                "icao": "ZGSZ",
                "local_date": "2026-06-01",
                "bucket_c": 34,
                "side": "YES",
                "min_price": 0.075,
                "max_price": 0.9995,
                "move": 0.9245,
            }
        ],
    )

    assert payload["summary"]["by_task"].get("repair_market_bucket_coverage") is None
    assert payload["summary"]["by_priority"].get("P0") is None


def test_strategy_task_board_uses_bucket_ladder_health_as_current_gap_truth(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [],
        [
            {
                "coverage_status": "missing_quote_helicopter",
                "icao": "ZGSZ",
                "local_date": "2026-06-03",
                "bucket_c": 34,
                "side": "YES",
                "min_price": 0.075,
                "max_price": 0.9995,
                "move": 0.9245,
            }
        ],
        [
            {
                "action": "backfill_market_bucket_coverage_lesson",
                "icao": "ZGSZ",
                "local_date": "2026-06-03",
                "market_gap_buckets": [34],
            }
        ],
    )

    assert payload["summary"]["by_task"].get("repair_market_bucket_coverage") is None
    assert payload["summary"]["by_priority"].get("P0") is None
