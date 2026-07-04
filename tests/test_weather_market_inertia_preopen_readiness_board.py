from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.weather_market_inertia_preopen_readiness_board import build_payload


KYIV_TZ = ZoneInfo("Europe/Kyiv")


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_preopen_readiness_rolls_to_next_day_after_asian_window(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    write_json(
        early,
        {
            "summary": {
                "pre_cancelled_reprice_focus_window_plan": [
                    {
                        "timezone_group": "ASIAN_MORNING",
                        "rows": 5,
                        "top_icaos": ["WSSS", "WMKK", "ZSPD"],
                        "min_live_no_price": 0.55,
                        "recommended_kyiv_watch_window": "02:00-08:00 Kyiv",
                    }
                ]
            }
        },
    )

    payload = build_payload(
        early_watch_json=early,
        generated_at_kyiv=datetime(2026, 7, 4, 9, 30, tzinfo=KYIV_TZ),
    )
    summary = payload["summary"]

    assert summary["recommended_start_at_kyiv"] == "2026-07-05T01:45:00+03:00"
    assert summary["target_window_start_at_kyiv"] == "2026-07-05T02:00:00+03:00"
    assert summary["target_window_end_at_kyiv"] == "2026-07-05T08:00:00+03:00"
    assert summary["window_already_passed_for_today"] is True
    assert summary["launch_guard_status"] == "too_early_wait"
    assert summary["real_run_allowed_now"] is False
    assert summary["dry_run_allowed_now"] is True
    assert summary["runner_mode"] == "fast_quote"
    assert summary["interval_seconds"] == 180
    assert summary["max_runs"] == 130
    assert summary["max_load_1m"] == 2.75
    assert summary["focus_rows"] == 5
    assert summary["focus_top_icaos"] == ["WSSS", "WMKK", "ZSPD"]
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN=1" in summary["dry_run_command"]
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN=0" in summary["run_command"]
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_WAIT_UNTIL_READY=0" in summary["run_command"]
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN=0" in summary["wait_run_command"]
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_WAIT_UNTIL_READY=1" in summary["wait_run_command"]
    assert payload["policy"]["starts_loop"] is False
    assert payload["policy"]["installs_schedule"] is False
    assert payload["orders_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False


def test_preopen_readiness_keeps_same_day_before_window(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    write_json(early, {"summary": {}})

    payload = build_payload(
        early_watch_json=early,
        generated_at_kyiv=datetime(2026, 7, 4, 1, 0, tzinfo=KYIV_TZ),
    )

    assert payload["summary"]["recommended_start_at_kyiv"] == "2026-07-04T01:45:00+03:00"
    assert payload["summary"]["seconds_until_recommended_start"] == 2700
    assert payload["summary"]["launch_guard_status"] == "ready_for_dry_run_only"
    assert payload["summary"]["real_run_allowed_now"] is False
    assert payload["summary"]["focus_rows"] == 0


def test_preopen_readiness_allows_real_run_in_final_15_minutes(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    write_json(early, {"summary": {}})

    payload = build_payload(
        early_watch_json=early,
        generated_at_kyiv=datetime(2026, 7, 4, 1, 35, tzinfo=KYIV_TZ),
    )

    assert payload["summary"]["recommended_start_at_kyiv"] == "2026-07-04T01:45:00+03:00"
    assert payload["summary"]["minutes_until_recommended_start"] == 10
    assert payload["summary"]["launch_guard_status"] == "ready_for_real_read_only_run"
    assert payload["summary"]["real_run_allowed_now"] is True


def test_preopen_readiness_marks_late_capture_inside_target_window(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    write_json(early, {"summary": {}})

    payload = build_payload(
        early_watch_json=early,
        generated_at_kyiv=datetime(2026, 7, 4, 3, 0, tzinfo=KYIV_TZ),
    )

    assert payload["summary"]["target_window_start_at_kyiv"] == "2026-07-04T02:00:00+03:00"
    assert payload["summary"]["launch_guard_status"] == "target_window_in_progress_late_capture"
    assert payload["summary"]["real_run_allowed_now"] is False
