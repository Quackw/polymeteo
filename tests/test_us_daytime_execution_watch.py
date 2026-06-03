from __future__ import annotations

import json
from pathlib import Path

from scripts import us_daytime_execution_watch as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    money_rows: list[dict] | None = None,
    decision_rows: list[dict] | None = None,
    forward_core_rows: list[dict] | None = None,
    forward_monitor_rows: list[dict] | None = None,
    pre_rows: list[dict] | None = None,
    blocked_rows: list[dict] | None = None,
    city_rows: list[dict] | None = None,
    generated_at_utc: str = "2026-06-03T14:00:00+00:00",
) -> dict:
    money = tmp_path / "money.json"
    decisions = tmp_path / "decisions.json"
    forward_core = tmp_path / "forward_core.json"
    forward_monitor = tmp_path / "forward_monitor.json"
    pre = tmp_path / "pre.json"
    blocked = tmp_path / "blocked.json"
    city = tmp_path / "city.json"
    write_json(money, {"rows": money_rows or []})
    write_json(decisions, {"rows": decision_rows or []})
    write_json(forward_core, {"rows": forward_core_rows or []})
    write_json(forward_monitor, {"rows": forward_monitor_rows or []})
    write_json(pre, {"rows": pre_rows or []})
    write_json(blocked, {"rows": blocked_rows or []})
    write_json(city, {"rows": city_rows or []})
    return board.build_payload(
        execution_money_json=money,
        strategy_decision_json=decisions,
        forward_core_json=forward_core,
        forward_monitor_json=forward_monitor,
        pre_helicopter_json=pre,
        blocked_winners_json=blocked,
        city_money_json=city,
        generated_at_utc=generated_at_utc,
    )


def test_us_daytime_watch_marks_eastern_midday_and_stays_read_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "KLGA",
                "city": "NYC / LaGuardia",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 70,
                "price": 0.012,
                "money_status": "watch_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["icao"] == "KLGA"
    assert row["us_window_phase"] == "midday_active"
    assert row["us_watch_status"] == "watch_only"
    assert row["money_allowed_by_this_report"] is False
    assert payload["summary"]["real_orders_sent"] == 0


def test_us_daytime_watch_promotes_forward_core_clean_to_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "KATL",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 82,
                "money_status": "paper_rehearsal",
            }
        ],
        forward_core_rows=[
            {
                "icao": "KATL",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 82,
                "outcome": "forward_core_clean",
                "entry_price": 0.22,
                "move_from_entry_to_max": 0.35,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["us_watch_status"] == "forward_clean_review"
    assert row["forward_core_outcome"] == "forward_core_clean"
    assert "inspect before any manual package" in row["next_action"]


def test_us_daytime_watch_keeps_current_pre_signal_in_rehearsal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "icao": "KAUS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 91,
                "verdict": "pre_helicopter_rehearsal_candidate",
                "priority": "urgent",
                "current_price": 0.07,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["us_watch_status"] == "pre_signal_rehearsal"
    assert row["pre_signal_verdict"] == "pre_helicopter_rehearsal_candidate"
    assert row["price"] == 0.07


def test_us_daytime_watch_blocks_after_fact_lessons(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "KSFO",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 66,
                "money_status": "paper_rehearsal",
                "blockers": ["after_fact_price:0.999>=0.80"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["us_watch_status"] == "blocked_after_fact"
    assert row["next_action"] == "US signal already moved; record as lesson only"


def test_us_daytime_watch_ignores_non_us_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 21,
                "money_status": "manual_micro_ready",
            }
        ],
    )

    assert payload["summary"]["rows"] == 0
    assert payload["rows"] == []
