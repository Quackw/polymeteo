from __future__ import annotations

import json
from pathlib import Path

from scripts import pnl_collection_readiness_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def touch_json(path: Path, payload: dict, *, mtime: int) -> None:
    write_json(path, payload)
    path.touch()
    import os

    os.utime(path, (mtime, mtime))


def populate_artifacts(tmp_path: Path, *, now_ts: int) -> None:
    board.ANALYSIS_DIR = tmp_path / "reports" / "analysis"
    board.MONITORING_DIR = tmp_path / "monitoring"
    board.ACTIVE_ARTIFACTS = {
        name: (board.ANALYSIS_DIR / Path(path).name if "reports" in str(path) else board.MONITORING_DIR / Path(path).name, warn, critical)
        for name, (path, warn, critical) in board.ACTIVE_ARTIFACTS.items()
    }
    board.ADVISORY_ARTIFACTS = {
        name: (board.ANALYSIS_DIR / Path(path).name if "reports" in str(path) else board.MONITORING_DIR / Path(path).name, warn, critical)
        for name, (path, warn, critical) in board.ADVISORY_ARTIFACTS.items()
    }
    board.LEGACY_DIAGNOSTIC_ARTIFACTS = {
        name: (board.ANALYSIS_DIR / Path(path).name, warn, critical)
        for name, (path, warn, critical) in board.LEGACY_DIAGNOSTIC_ARTIFACTS.items()
    }
    for name, (path, _warn, _critical) in board.ACTIVE_ARTIFACTS.items():
        payload = {"generated_at_utc": "2026-07-09T08:00:00+00:00", "summary": {}}
        if name == "go_no_go":
            payload = {"summary": {"go_no_go_verdict": "wait_supported_rows"}}
        touch_json(path, payload, mtime=now_ts - 60)
    for _name, (path, _warn, _critical) in board.ADVISORY_ARTIFACTS.items():
        touch_json(path, {"overall_status": "degraded"}, mtime=now_ts - 60)
    telegram = board.ANALYSIS_DIR / "weather_brain_strict_paper_telegram_watcher.json"
    touch_json(
        telegram,
        {
            "summary": {
                "selected": 0,
                "sent": 0,
                "telegram_outbound_enabled": False,
            }
        },
        mtime=now_ts - 60,
    )
    for _name, (path, _warn, critical) in board.LEGACY_DIAGNOSTIC_ARTIFACTS.items():
        touch_json(path, {"summary": {}}, mtime=now_ts - critical - 1)


def test_pnl_collection_ready_when_light_observers_and_active_artifacts_are_fresh(tmp_path: Path) -> None:
    now_ts = 1_783_600_000
    populate_artifacts(tmp_path, now_ts=now_ts)

    payload = board.build_payload(
        generated_at_utc="2026-07-09T08:00:00+00:00",
        now_ts=now_ts,
        screen_raw="6612.paper_outcome_watcher\n6617.strict_window_observer",
        process_rows=[
            {"pid": 1, "pcpu": 0.0, "pmem": 0.2, "command": "python3 scripts/weather_brain_paper_outcome_watcher.py --interval-sec 900"},
            {"pid": 2, "pcpu": 0.0, "pmem": 0.1, "command": "bash -lc while true; do python3 scripts/weather_brain_strict_window_observer.py; sleep 900; done"},
        ],
    )

    assert payload["summary"]["status"] == "ready"
    assert payload["summary"]["blockers"] == []
    assert payload["summary"]["legacy_stale_rows"] == len(board.LEGACY_DIAGNOSTIC_ARTIFACTS)
    assert "legacy_diagnostics_stale" in payload["summary"]["warnings"]


def test_pnl_collection_not_ready_when_required_observers_are_missing(tmp_path: Path) -> None:
    now_ts = 1_783_600_000
    populate_artifacts(tmp_path, now_ts=now_ts)

    payload = board.build_payload(
        generated_at_utc="2026-07-09T08:00:00+00:00",
        now_ts=now_ts,
        screen_raw="No Sockets found",
        process_rows=[],
    )

    assert payload["summary"]["status"] == "not_collecting"
    assert payload["summary"]["missing_required_light_observers"] == ["paper_outcome_watcher", "strict_window_observer"]
    assert payload["summary"]["blockers"] == ["required_light_observers_missing"]
