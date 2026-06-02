from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_forward_monitor as monitor


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def detector_row(icao: str = "KLAX", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Test City",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "bucket_c": 66,
        "verdict": "pre_helicopter_rehearsal_candidate",
        "priority": "urgent",
        "score": 110,
        "current_price": 0.081,
        "blockers": [],
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    detector_rows: list[dict],
    journal_rows: list[dict] | None = None,
    closeout_rows: list[dict] | None = None,
    task_rows: list[dict] | None = None,
) -> dict:
    detector = tmp_path / "detector.json"
    journal = tmp_path / "journal.json"
    closeout = tmp_path / "closeout.json"
    tasks = tmp_path / "tasks.json"
    write_json(detector, {"rows": detector_rows})
    write_json(journal, {"rows": journal_rows or []})
    write_json(closeout, {"rows": closeout_rows or []})
    write_json(tasks, {"rows": task_rows or []})
    return monitor.build_payload(
        pre_helicopter_json=detector,
        pre_signal_journal_json=journal,
        forward_closeout_json=closeout,
        strategy_task_json=tasks,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def test_forward_monitor_marks_urgent_signal_as_still_watching(tmp_path: Path) -> None:
    payload = build(tmp_path, detector_rows=[detector_row()])

    assert payload["summary"]["still_watching"] == 1
    assert payload["rows"][0]["monitor_status"] == "still_watching"
    assert payload["rows"][0]["next_action"] == "watch live quote path; wait for lift/death"


def test_forward_monitor_marks_proven_signal_as_forward_clean_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        detector_rows=[detector_row("EPWA", bucket_c=23)],
        journal_rows=[
            {
                "icao": "EPWA",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 23,
                "outcome": "proven_pre_helicopter",
                "future_quote_points": 4,
                "entry_price_used": 0.08,
                "max_future_price": 0.92,
                "move_from_entry_to_max": 0.84,
            }
        ],
    )

    assert payload["summary"]["forward_clean_candidates"] == 1
    assert payload["rows"][0]["monitor_status"] == "forward_clean_candidate"
    assert payload["rows"][0]["move_from_entry_to_max"] == 0.84


def test_forward_monitor_marks_proven_after_fact_as_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        detector_rows=[detector_row("EGLC", bucket_c=19, current_price=0.998)],
        journal_rows=[
            {
                "icao": "EGLC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 19,
                "outcome": "proven_pre_helicopter",
                "future_quote_points": 5,
                "entry_price_used": 0.18,
                "max_future_price": 0.998,
                "move_from_entry_to_max": 0.818,
            }
        ],
    )

    assert payload["summary"]["forward_clean_candidates"] == 0
    assert payload["summary"]["forward_clean_evidence_review"] == 1
    assert payload["rows"][0]["monitor_status"] == "forward_clean_evidence_review"
    assert payload["rows"][0]["next_action"] == "record forward-clean evidence; current price is after-fact, no entry"


def test_forward_monitor_turns_blocked_detector_row_into_lesson(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        detector_rows=[
            detector_row(
                "KATL",
                verdict="blocked_pre_helicopter",
                priority="blocked",
                current_price=0.95,
                blockers=["after_fact_price:0.950>=0.80"],
            )
        ],
    )

    assert payload["rows"][0]["monitor_status"] == "too_late_after_fact"
    assert payload["rows"][0]["next_action"] == "record after-fact lesson; do not use as entry"
