import json
from pathlib import Path

from scripts import weather_brain_timing_repair_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def replay_row(**overrides: object) -> dict:
    row = {
        "icao": "EFHK",
        "city": "Helsinki",
        "local_date": "2026-06-07",
        "replay_priority": "P1",
        "replay_status": "late_context_learning",
        "head_visibility_answer": "late_context_only",
        "focus_delay_minutes": 680,
        "first_primary_bucket": 19,
        "first_runner_bucket": 20,
        "latest_primary_bucket": 21,
        "truth_bucket": 21,
        "primary_path": [19, 20, 21],
        "runner_path": [20, 21],
        "probability_bucket_path": [19, 20, 21, 22],
        "heating_path": ["preheat", "accelerating"],
        "core_confidence_path": ["core_blocked_late", "core_bucket_hold_watch"],
        "late_detection_reason": "head_only_had_context_after_peak_or_core_late",
        "expected_early_signal": "pre_peak_runner_or_neighbor_watch_before_peak_lock",
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, replay_rows: list[dict], paper_summary: dict | None = None, tg_summary: dict | None = None) -> dict:
    replay = tmp_path / "replay.json"
    paper = tmp_path / "paper.json"
    tg = tmp_path / "tg.json"
    write_json(replay, {"summary": {"active_p1": len(replay_rows)}, "rows": replay_rows})
    write_json(paper, {"summary": paper_summary or {"paper_pending_truth_rows_all": 1, "paper_closed_rows_all": 1}})
    write_json(tg, {"summary": tg_summary or {"card_match_rate_on_closed": 0.4211}})
    return board.build_payload(
        replay_json=replay,
        paper_json=paper,
        tg_resolve_json=tg,
        generated_at_utc="2026-06-08T12:00:00+00:00",
    )


def test_late_context_becomes_pre_peak_runner_watch_proposal(tmp_path: Path) -> None:
    payload = build(tmp_path, replay_rows=[replay_row()])

    row = payload["rows"][0]
    assert row["repair_action"] == "add_pre_peak_runner_watch"
    assert row["pre_peak_runner_watch_candidate"] is True
    assert row["pre_peak_runner_watch_status"] == "proposed_watch_not_signal"
    assert row["paper_lane_after_repair"] == "watch_only_paper_candidate"
    assert payload["summary"]["projected_replay_delta"]["late_context_to_pre_peak_runner_watch"] == 1
    assert payload["summary"]["measured_replay_delta"]["late_context_remaining"] == 1
    assert payload["summary"]["measured_replay_delta"]["pre_peak_runner_watch_replay"] == 0


def test_measured_delta_counts_actual_pre_peak_runner_watch_replay(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        replay_rows=[
            replay_row(replay_status="pre_peak_runner_watch_replay", head_visibility_answer="pre_peak_runner_watch"),
            replay_row(),
        ],
    )

    summary = payload["summary"]
    assert summary["measured_replay_delta"]["pre_peak_runner_watch_replay"] == 1
    assert summary["measured_replay_delta"]["late_context_remaining"] == 1


def test_measured_delta_counts_actual_bucket_hold_waiting_replay(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        replay_rows=[
            replay_row(replay_status="bucket_hold_waiting_near_peak_replay", head_visibility_answer="waiting_near_peak_confirmation"),
            replay_row(replay_status="too_early_learning", head_visibility_answer="saw_hold_too_early"),
        ],
    )

    summary = payload["summary"]
    assert summary["measured_replay_delta"]["bucket_hold_waiting_near_peak_replay"] == 1
    assert summary["measured_replay_delta"]["too_early_remaining"] == 1


def test_too_early_requires_near_peak_confirmation_before_signal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        replay_rows=[
            replay_row(
                icao="KLGA",
                replay_status="too_early_learning",
                heating_path=["preheat", "peak_locked", "accelerating"],
                core_confidence_path=["core_blocked_late"],
                late_detection_reason="bucket_hold_before_peak_confirmation",
                expected_early_signal="wait_for_peak_near_or_peak_locked_confirmation",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["repair_action"] == "require_near_peak_confirmation_for_bucket_hold"
    assert row["bucket_hold_state"] == "waiting_near_peak_confirmation"
    assert "neighbor_not_rising" in row["near_peak_confirmation_missing"]
    assert row["paper_lane_after_repair"] == "block_until_near_peak_confirmation"
    assert payload["summary"]["too_early_waiting_state_rows"] == 1


def test_after_fact_splits_precursor_candidate_from_unpredictable_lesson(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        replay_rows=[
            replay_row(
                icao="RJTT",
                replay_status="after_fact_learning",
                first_primary_bucket=18,
                first_runner_bucket=21,
                truth_bucket=21,
                heating_path=["preheat"],
                late_detection_reason="market_already_repriced",
                expected_early_signal="pre_move_bucket_watch_from_heating_path_and_neighbor_surface",
            ),
            replay_row(
                icao="VILK",
                replay_status="after_fact_learning",
                first_primary_bucket=32,
                first_runner_bucket=31,
                truth_bucket=40,
                primary_path=[32, 33],
                runner_path=[31, 34],
                probability_bucket_path=[31, 32, 33, 34],
                heating_path=["peak_locked"],
            ),
        ],
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["RJTT"]["after_fact_precursor_class"] == "real_pre_move_precursor_candidate"
    assert by_icao["RJTT"]["paper_lane_after_repair"] == "precursor_replay_only"
    assert by_icao["VILK"]["after_fact_precursor_class"] == "unpredictable_after_fact_lesson"
    assert by_icao["VILK"]["paper_lane_after_repair"] == "lesson_only_no_paper"
    assert payload["summary"]["after_fact_precursor_candidates"] == 1
    assert payload["summary"]["after_fact_unpredictable_lessons"] == 1


def test_paper_advice_blocks_promotion_when_pending_and_tg_baseline(tmp_path: Path) -> None:
    payload = build(tmp_path, replay_rows=[replay_row()])

    summary = payload["summary"]
    assert summary["paper_promotion_advice"] == "do_not_promote_to_tg_or_live"
    assert "paper_pending_truth:1" in summary["paper_promotion_reasons"]
    assert summary["final_verdict"] == "repair_required_before_paper_or_tg_expansion"
