from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_decision_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    stake_rows: list[dict] | None = None,
    forward_rows: list[dict] | None = None,
    pre_rows: list[dict] | None = None,
    tightening_rows: list[dict] | None = None,
    action_rows: list[dict] | None = None,
    drilldown_rows: list[dict] | None = None,
    temp_rows: list[dict] | None = None,
    heating_rows: list[dict] | None = None,
) -> dict:
    playbook = tmp_path / "playbook.json"
    stake = tmp_path / "stake.json"
    forward = tmp_path / "forward.json"
    pre = tmp_path / "pre.json"
    tightening = tmp_path / "tightening.json"
    action = tmp_path / "action.json"
    drilldown = tmp_path / "drilldown.json"
    temp = tmp_path / "temp.json"
    heating = tmp_path / "heating.json"
    write_json(
        playbook,
        {
            "rows": [
                {"strategy": "printed_bucket_market_lag_v2", "what_we_buy": "Exact bucket YES"},
                {"strategy": "pre_peak_stall_upper_NO", "what_we_buy": "Upper bucket NO"},
            ]
        },
    )
    write_json(stake, {"rows": stake_rows or []})
    write_json(forward, {"rows": forward_rows or []})
    write_json(pre, {"rows": pre_rows or []})
    write_json(tightening, {"rows": tightening_rows or []})
    write_json(action, {"rows": action_rows or []})
    write_json(drilldown, {"rows": drilldown_rows or []})
    write_json(temp, {"rows": temp_rows or []})
    write_json(heating, {"rows": heating_rows or []})
    return board.build_payload(
        playbook_json=playbook,
        stake_json=stake,
        forward_monitor_json=forward,
        pre_helicopter_json=pre,
        tightening_json=tightening,
        money_action_json=action,
        pre_peak_drilldown_json=drilldown,
        temperature_core_json=temp,
        heating_path_json=heating,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def test_decision_board_promotes_clean_current_forward_to_manual_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        stake_rows=[
            {
                "readiness_status": "stake_ready_review",
                "icao": "RCSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 31,
                "pre_price": 0.18,
            }
        ],
        forward_rows=[
            {
                "monitor_status": "forward_clean_candidate",
                "icao": "RCSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 31,
                "current_price": 0.18,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["base_decision"] == "manual_micro_candidate"
    assert row["decision"] == "shadow_only_strategy_policy"
    assert row["operational_policy_reason"] == "shadow_only_strategy:printed_bucket_market_lag_v2"
    assert row["money_allowed_by_this_report"] is False
    assert "shadow-only" in row["next_action"]


def test_decision_board_blocks_after_fact_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        forward_rows=[
            {
                "monitor_status": "forward_clean_evidence_review",
                "icao": "EGLC",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "current_price": 0.998,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["decision"] == "blocked_by_late_price"
    assert "after-fact" in row["decision_reason"]


def test_decision_board_keeps_urgent_pre_signal_in_paper_rehearsal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "verdict": "pre_helicopter_rehearsal_candidate",
                "priority": "urgent",
                "icao": "KMIA",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 34,
                "current_price": 0.09,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["base_decision"] == "paper_rehearsal"
    assert row["decision"] == "shadow_only_strategy_policy"
    assert row["next_action"] == "keep strategy shadow-only; collect paper/closeout evidence without money promotion"


def test_decision_board_blocks_dirty_source_before_strategy(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        action_rows=[
            {
                "icao": "SBGR",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 28,
                "entry_reference": 0.12,
                "source_grade": "D",
                "city_money_status": "blocked_repair",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["decision"] == "blocked_by_source"
    assert "city_money_status:blocked_repair" in row["blockers"]


def test_decision_board_demotes_late_heating_paper_to_lesson_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        pre_rows=[
            {
                "verdict": "pre_helicopter_rehearsal_candidate",
                "priority": "urgent",
                "icao": "EHAM",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 18,
                "current_price": 0.06,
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
    assert row["decision"] == "lesson_only"
    assert row["next_action"] == "record closeout/graph lesson only; do not count as simulated entry"
    assert "timing_heating_late_or_spent" in row["blockers"]


def test_decision_board_keeps_near_peak_bucket_hold_window_out_of_lesson_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        drilldown_rows=[
            {
                "icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "drilldown_status": "collect_more_evidence",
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
    assert row["decision"] == "watch_only"
    assert row["next_action"] == "watch quote path until lift/death/forward_clean"
    assert "timing_heating_late_or_spent" not in row["blockers"]


def test_decision_board_keeps_pre_peak_manual_candidate_without_shadow_override(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        stake_rows=[
            {
                "readiness_status": "stake_ready_review",
                "icao": "RCSS",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 31,
                "pre_price": 0.18,
            }
        ],
        forward_rows=[
            {
                "monitor_status": "forward_clean_candidate",
                "icao": "RCSS",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 31,
                "current_price": 0.18,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["decision"] == "manual_micro_candidate"
    assert row["operational_policy_reason"] is None


def test_decision_board_marks_quarantined_city_as_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        forward_rows=[
            {
                "monitor_status": "forward_clean_candidate",
                "icao": "HKO",
                "city": "Hong Kong",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 31,
                "current_price": 0.18,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["base_decision"] == "manual_micro_candidate"
    assert row["decision"] == "review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:HKO"
