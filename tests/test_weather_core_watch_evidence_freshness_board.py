from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_core_watch_evidence_freshness_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_log(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def queue_payload(generated_at: str) -> dict:
    return {
        "generated_at_utc": generated_at,
        "summary": {
            "queue_rows": 3,
            "new_rows_appended": 1,
            "pending_or_developing": 2,
            "helicopters": 1,
        },
        "rows": [],
    }


def build(tmp_path: Path, *, queue: dict | None, log_lines: list[str], generated_at: str = "2026-06-08T04:10:00+00:00") -> dict:
    queue_path = tmp_path / "weather_core_watch_evidence_queue.json"
    log_path = tmp_path / "thermal_core_live_micro_runner.log"
    if queue is not None:
        write_json(queue_path, queue)
    write_log(log_path, log_lines)
    return board.build_payload(queue_json=queue_path, runner_log=log_path, generated_at_utc=generated_at)


def test_fresh_queue_with_recovered_runner_is_ok(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        queue=queue_payload("2026-06-08T04:05:00+00:00"),
        log_lines=[
            "2026-06-08T04:01:00Z step_timeout_or_failed scripts/weather_core_watch_evidence_queue.py",
            "2026-06-08T04:04:00Z step_done scripts/weather_core_watch_evidence_queue.py",
        ],
    )

    summary = payload["summary"]
    assert payload["status"] == summary["status"] == "fresh"
    assert payload["overall_status"] == payload["status"] == "fresh"
    assert payload["severity"] == summary["severity"] == "OK"
    assert payload["queue_age_sec"] == summary["queue_age_sec"] == 300
    assert payload["queue_rows"] == summary["queue_rows"] == 3
    assert payload["pending_or_developing"] == summary["pending_or_developing"] == 2
    assert payload["helicopters"] == summary["helicopters"] == 1
    assert payload["active_p0_components"] == summary["active_p0_components"] == []
    assert payload["active_p1_components"] == summary["active_p1_components"] == []
    assert payload["next_action"] == summary["next_action"]
    assert payload["generated_at"] == payload["generated_at_utc"]
    assert summary["status"] == "fresh"
    assert summary["severity"] == "OK"
    assert summary["timeout_after_last_done"] is False
    assert summary["queue_rows"] == 3


def test_timeout_after_last_done_is_p1(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        queue=queue_payload("2026-06-08T04:09:00+00:00"),
        log_lines=[
            "2026-06-08T04:00:00Z step_done scripts/weather_core_watch_evidence_queue.py",
            "2026-06-08T04:08:00Z step_timeout_or_failed scripts/weather_core_watch_evidence_queue.py",
        ],
    )

    summary = payload["summary"]
    assert summary["status"] == "timeout_after_last_done"
    assert summary["severity"] == "P1"
    assert summary["active_p1_components"] == ["weather_core_watch_evidence_queue"]


def test_stale_queue_is_p1(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        queue=queue_payload("2026-06-08T03:50:00+00:00"),
        log_lines=["2026-06-08T03:50:05Z step_done scripts/weather_core_watch_evidence_queue.py"],
    )

    summary = payload["summary"]
    assert summary["status"] == "stale"
    assert summary["severity"] == "P1"
    assert summary["queue_age_sec"] == 1200


def test_recent_runner_cycle_length_prevents_false_stale_alarm(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        queue=queue_payload("2026-06-08T04:33:00+00:00"),
        log_lines=[
            "2026-06-08T03:40:00Z step_done scripts/weather_core_watch_evidence_queue.py",
            "2026-06-08T04:05:00Z step_done scripts/weather_core_watch_evidence_queue.py",
            "2026-06-08T04:33:00Z step_done scripts/weather_core_watch_evidence_queue.py",
        ],
        generated_at="2026-06-08T04:50:58+00:00",
    )

    summary = payload["summary"]
    assert summary["recent_cycle_interval_sec"] == 1680
    assert summary["effective_fresh_max_age_sec"] == 1920
    assert summary["queue_age_sec"] == 1078
    assert summary["status"] == "fresh"
    assert summary["severity"] == "OK"


def test_missing_queue_report_is_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        queue=None,
        log_lines=["2026-06-08T04:01:00Z step_done scripts/weather_core_watch_evidence_queue.py"],
    )

    summary = payload["summary"]
    assert summary["status"] == "missing_report"
    assert summary["severity"] == "P0"
    assert summary["active_p0_components"] == ["weather_core_watch_evidence_queue"]


def test_uncompleted_step_start_after_grace_is_p1(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        queue=queue_payload("2026-06-08T04:09:00+00:00"),
        log_lines=[
            "2026-06-08T04:00:00Z step_done scripts/weather_core_watch_evidence_queue.py",
            "2026-06-08T04:05:00Z step_start scripts/weather_core_watch_evidence_queue.py timeout_sec=180",
        ],
        generated_at="2026-06-08T04:10:00+00:00",
    )

    summary = payload["summary"]
    assert summary["status"] == "incomplete_step_after_start"
    assert summary["severity"] == "P1"
    assert summary["start_after_last_completion"] is True
    assert summary["incomplete_start_age_sec"] == 300
