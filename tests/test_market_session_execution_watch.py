from __future__ import annotations

import json
from pathlib import Path

from scripts import market_session_execution_watch as board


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
    active_rows: list[dict] | None = None,
    city_rows: list[dict] | None = None,
    temp_rows: list[dict] | None = None,
    heating_rows: list[dict] | None = None,
    generated_at_utc: str = "2026-06-03T14:00:00+00:00",
) -> dict:
    money = tmp_path / "money.json"
    decisions = tmp_path / "decisions.json"
    forward_core = tmp_path / "forward_core.json"
    forward_monitor = tmp_path / "forward_monitor.json"
    pre = tmp_path / "pre.json"
    active = tmp_path / "active.json"
    city = tmp_path / "city.json"
    temp = tmp_path / "temp.json"
    heating = tmp_path / "heating.json"
    write_json(money, {"rows": money_rows or []})
    write_json(decisions, {"rows": decision_rows or []})
    write_json(forward_core, {"rows": forward_core_rows or []})
    write_json(forward_monitor, {"rows": forward_monitor_rows or []})
    write_json(pre, {"rows": pre_rows or []})
    write_json(active, {"rows": active_rows or []})
    write_json(city, {"rows": city_rows or []})
    write_json(temp, {"rows": temp_rows or []})
    write_json(heating, {"rows": heating_rows or []})
    return board.build_payload(
        execution_money_json=money,
        strategy_decision_json=decisions,
        forward_core_json=forward_core,
        forward_monitor_json=forward_monitor,
        pre_helicopter_json=pre,
        active_window_json=active,
        city_money_json=city,
        temperature_core_json=temp,
        heating_path_json=heating,
        generated_at_utc=generated_at_utc,
    )


def test_global_session_watch_keeps_us_watchable_outside_session(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "KLGA",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 70,
                "money_status": "watch_only",
                "price": 0.012,
            }
        ],
        active_rows=[
            {
                "icao": "KLGA",
                "active_warm_start_hour": 10.5,
                "active_warm_end_hour": 13.0,
                "peak_plateau_start_hour": 13.0,
                "peak_plateau_end_hour": 15.5,
                "post_peak_review_start_hour": 15.75,
                "post_peak_review_end_hour": 17.0,
            }
        ],
        generated_at_utc="2026-06-03T08:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["region"] == "NORTH_AMERICA_EAST"
    assert row["session_phase"] == "pre_day"
    assert row["session_status"] == "watchable_outside_session"
    assert payload["summary"]["watchable_outside_session"] == 1


def test_global_session_watch_marks_forward_clean_inside_tokyo_session(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 21,
                "money_status": "paper_rehearsal",
            }
        ],
        forward_core_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 21,
                "outcome": "forward_core_clean",
                "entry_price": 0.215,
            }
        ],
        active_rows=[
            {
                "icao": "RJTT",
                "active_warm_start_hour": 8.5,
                "active_warm_end_hour": 12.0,
                "peak_plateau_start_hour": 12.0,
                "peak_plateau_end_hour": 15.0,
                "post_peak_review_start_hour": 15.25,
                "post_peak_review_end_hour": 17.0,
            }
        ],
        generated_at_utc="2026-06-03T02:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["region"] == "ASIA_MIDEAST"
    assert row["session_phase"] == "thermal_active"
    assert row["session_status"] == "forward_clean_in_session"
    assert row["money_allowed_by_this_report"] is False


def test_global_session_watch_keeps_after_fact_as_lesson_before_watchable(tmp_path: Path) -> None:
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
        generated_at_utc="2026-06-03T20:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["session_status"] == "lesson_only_after_fact"
    assert payload["summary"]["after_fact_lessons"] == 1


def test_global_session_watch_blocks_city_repair_before_money_session(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "KBKF",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 80,
                "money_status": "manual_micro_ready",
            }
        ],
        city_rows=[{"icao": "KBKF", "money_status": "blocked_repair"}],
        generated_at_utc="2026-06-03T18:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["session_status"] == "city_repair_first"
    assert row["real_orders_sent"] == 0


def test_global_session_watch_uses_fallback_for_city_without_history_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "CYYZ",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 24,
                "money_status": "watch_only",
            }
        ],
        generated_at_utc="2026-06-03T15:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["active_window_source"] == "fallback_clock_window"
    assert row["region"] == "NORTH_AMERICA_EAST"
    assert row["session_phase"] in {"morning_build", "thermal_active"}


def test_global_session_watch_demotes_late_heating_noise_to_lesson_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "icao": "EHAM",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 18,
                "money_status": "watch_only",
                "price": 0.07,
            }
        ],
        pre_rows=[
            {
                "icao": "EHAM",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 18,
                "verdict": "pre_helicopter_watch",
                "current_price": 0.07,
            }
        ],
        active_rows=[
            {
                "icao": "EHAM",
                "active_warm_start_hour": 8.5,
                "active_warm_end_hour": 11.0,
                "peak_plateau_start_hour": 11.0,
                "peak_plateau_end_hour": 14.0,
                "post_peak_review_start_hour": 14.0,
                "post_peak_review_end_hour": 16.0,
            }
        ],
        temp_rows=[
            {
                "icao": "EHAM",
                "core_verdict": "blocked_late",
                "temperature_phase": "midday",
                "thermal_class": "post_peak_stall",
                "hours_to_peak": -0.75,
            }
        ],
        heating_rows=[
            {
                "icao": "EHAM",
                "heating_path": "peak_locked",
                "early_signal_verdict": "not_early",
                "explanation": "heating path is spent or after peak",
                "blockers": ["after_peak_or_closeout"],
            }
        ],
        generated_at_utc="2026-06-03T13:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["session_status"] == "lesson_only_after_fact"
    assert row["core_verdict"] == "blocked_late"
    assert row["heating_path"] == "peak_locked"
    assert row["early_signal_verdict"] == "not_early"
    assert payload["summary"]["after_fact_lessons"] == 1
