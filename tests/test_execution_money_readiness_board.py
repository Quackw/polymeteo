from __future__ import annotations

import json
from pathlib import Path

from scripts import execution_money_readiness_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    decision_rows: list[dict] | None = None,
    alignment_rows: list[dict] | None = None,
    forward_rows: list[dict] | None = None,
    city_rows: list[dict] | None = None,
    pre_rows: list[dict] | None = None,
    temp_rows: list[dict] | None = None,
    heating_rows: list[dict] | None = None,
) -> dict:
    decisions = tmp_path / "decisions.json"
    alignment = tmp_path / "alignment.json"
    forward = tmp_path / "forward.json"
    city = tmp_path / "city.json"
    pre = tmp_path / "pre.json"
    temp = tmp_path / "temp.json"
    heating = tmp_path / "heating.json"
    write_json(decisions, {"rows": decision_rows or []})
    write_json(alignment, {"rows": alignment_rows or []})
    write_json(forward, {"rows": forward_rows or []})
    write_json(city, {"rows": city_rows or []})
    write_json(pre, {"rows": pre_rows or []})
    write_json(temp, {"rows": temp_rows or []})
    write_json(heating, {"rows": heating_rows or []})
    return board.build_payload(
        strategy_decision_json=decisions,
        core_alignment_json=alignment,
        forward_monitor_json=forward,
        city_money_json=city,
        pre_helicopter_json=pre,
        temperature_core_json=temp,
        heating_path_json=heating,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )


def test_execution_money_ready_requires_forward_clean_and_core_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "price": 0.11,
                "decision": "manual_micro_candidate",
            }
        ],
        alignment_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "alignment": "core_strategy_aligned",
            }
        ],
        forward_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "monitor_status": "forward_clean_candidate",
                "move_from_entry_to_max": 0.4,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "manual_micro_ready"
    assert row["recommended_stake_usd"] == 1
    assert row["money_allowed_by_this_report"] is False
    assert payload["summary"]["manual_micro_ready"] == 1


def test_execution_money_review_when_forward_clean_lacks_core_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "price": 0.13,
                "decision": "manual_micro_candidate",
            }
        ],
        alignment_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "alignment": "strategy_without_core",
            }
        ],
        forward_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 20,
                "monitor_status": "forward_clean_candidate",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "manual_micro_review"
    assert "strategy_without_core" in row["blockers"]
    assert row["recommended_stake_usd"] == 0


def test_execution_money_blocks_core_conflict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 33,
                "price": 0.04,
                "decision": "paper_rehearsal",
            }
        ],
        alignment_rows=[
            {
                "icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 33,
                "alignment": "core_conflicts_strategy",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "blocked"
    assert "core_conflicts_strategy" in row["blockers"]


def test_execution_money_blocks_city_source_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "SBGR",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "decision": "blocked_by_source",
            }
        ],
        city_rows=[{"icao": "SBGR", "money_status": "blocked_repair", "rating": "D"}],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "blocked"
    assert "city_money_status:blocked_repair" in row["blockers"]


def test_execution_money_ignores_stale_city_source_blocker_after_clearance(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "OPKC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 37,
                "decision": "blocked_by_source",
                "blockers": ["missing_current_pre_helicopter_signal", "city_money_status:blocked_repair", "city_repair_lane:watch_repair"],
            }
        ],
        alignment_rows=[
            {
                "icao": "OPKC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 37,
                "alignment": "core_strategy_aligned",
            }
        ],
        city_rows=[{"icao": "OPKC", "money_status": "manual_micro_ready", "rating": "C", "repair_clearance_verdict": "clear_to_watch"}],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "watch_only"
    assert "city_money_status:blocked_repair" not in row["blockers"]
    assert "city_repair_lane:watch_repair" not in row["blockers"]
    assert "stale_source_strategy_block_cleared" in row["blockers"]


def test_execution_money_blocks_after_fact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "EGLC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "decision": "paper_rehearsal",
            }
        ],
        forward_rows=[
            {
                "icao": "EGLC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "monitor_status": "too_late_after_fact",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "lesson_only"
    assert "late_or_after_fact" in row["blockers"]


def test_execution_money_demotes_late_heating_paper_to_lesson_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "EHAM",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 18,
                "price": 0.07,
                "decision": "paper_rehearsal",
            }
        ],
        alignment_rows=[
            {
                "icao": "EHAM",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 18,
                "alignment": "core_supports_needs_market_confirmation",
            }
        ],
        temp_rows=[
            {
                "icao": "EHAM",
                "core_verdict": "blocked_late",
                "temperature_phase": "past_peak",
                "thermal_class": "post_peak_stall",
            }
        ],
        heating_rows=[
            {
                "icao": "EHAM",
                "heating_path": "peak_locked",
                "early_signal_verdict": "not_early",
                "blockers": ["after_peak_or_closeout"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "lesson_only"
    assert row["next_action"] == "record closeout/graph lesson only; do not count as simulated entry"
    assert row["recommended_stake_usd"] == 0
    assert "timing_heating_late_or_spent" in row["blockers"]


def test_execution_money_keeps_near_peak_bucket_hold_window_as_watch_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 18,
                "price": 0.0415,
                "decision": "watch_only",
            }
        ],
        alignment_rows=[
            {
                "icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 18,
                "alignment": "core_supports_stall_watch",
            }
        ],
        temp_rows=[
            {
                "icao": "SBGR",
                "core_verdict": "blocked_late",
                "temperature_phase": "morning_build",
                "thermal_class": "source_conflict+early_peak+model_too_hot",
            }
        ],
        heating_rows=[
            {
                "icao": "SBGR",
                "heating_path": "peak_locked",
                "hours_to_peak": 1.38,
                "early_signal_verdict": "not_early",
                "blockers": ["after_peak_or_closeout"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "watch_only"
    assert row["next_action"] == "watch quote path and collect evidence"
    assert "timing_heating_late_or_spent" not in row["blockers"]


def test_execution_money_does_not_promote_strategy_lesson_only_from_pre_signal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "EHAM",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 18,
                "price": 0.07,
                "decision": "lesson_only",
            }
        ],
        pre_rows=[
            {
                "icao": "EHAM",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 18,
                "verdict": "pre_helicopter_rehearsal_candidate",
                "priority": "urgent",
                "price": 0.07,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["money_status"] == "lesson_only"
    assert "strategy_decision:lesson_only" in row["blockers"]
    assert payload["summary"]["paper_rehearsal"] == 0
    assert payload["summary"]["lesson_only"] == 1
