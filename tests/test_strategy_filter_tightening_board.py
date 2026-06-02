from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_filter_tightening_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    forward_rows: list[dict] | None = None,
    noise_rows: list[dict] | None = None,
    task_rows: list[dict] | None = None,
) -> dict:
    forward = tmp_path / "forward.json"
    noise = tmp_path / "noise.json"
    tasks = tmp_path / "tasks.json"
    write_json(forward, {"rows": forward_rows or []})
    write_json(noise, {"rows": noise_rows or []})
    write_json(tasks, {"rows": task_rows or []})
    return board.build_payload(
        forward_monitor_json=forward,
        v2_noise_json=noise,
        task_json=tasks,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def test_tightening_board_marks_after_fact_as_p0_late_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        forward_rows=[
            {
                "monitor_status": "too_late_after_fact",
                "strategy": "printed_bucket_market_lag_v2",
                "icao": "KHOU",
                "side": "YES",
                "bucket": 90,
                "current_price": 0.96,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["tightening_action"] == "tighten_late_price"
    assert row["priority"] == "P0"
    assert "current_price < 0.80" in row["recommended_rule"]


def test_tightening_board_marks_dead_urgent_signal_as_no_lift(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        forward_rows=[
            {
                "monitor_status": "died_or_blocked",
                "strategy": "printed_bucket_market_lag_v2",
                "icao": "KLAX",
                "side": "YES",
                "bucket": 66,
                "journal_outcome": "died",
                "move_from_entry_to_max": 0.01,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["tightening_action"] == "tighten_no_lift"
    assert row["priority"] == "P0"


def test_tightening_board_uses_noise_filter_for_dead_segments(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        noise_rows=[
            {
                "noise_filter_status": "tighten_or_deprioritize",
                "strategy": "printed_bucket_market_lag_v2",
                "icao": "RCSS",
                "side": "YES",
                "bucket": 31,
                "noise_filter_blockers": ["too_many_dead_signals"],
            }
        ],
        task_rows=[
            {
                "task": "tighten_dead_segments",
                "strategy": "printed_bucket_market_lag_v2",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["tightening_action"] == "tighten_dead_segment"
    assert row["priority"] == "P1"
    assert row["strategy_task_counts"]["tighten_dead_segments"] == 1


def test_tightening_board_does_not_call_pending_quote_path_dead(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        forward_rows=[
            {
                "monitor_status": "died_or_blocked",
                "strategy": "printed_bucket_market_lag_v2",
                "icao": "MMMX",
                "side": "YES",
                "bucket": 26,
                "journal_outcome": "pending_quote_path",
                "move_from_entry_to_max": 0.0,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["tightening_action"] == "tighten_blocked_pre_signal"
    assert row["priority"] == "P1"
