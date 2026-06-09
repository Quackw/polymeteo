import json
from pathlib import Path

from scripts import weather_brain_proof_phase_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    truth_summary: dict,
    truth_rows: list[dict] | None = None,
    replay_summary: dict,
    replay_rows: list[dict] | None = None,
    paper_summary: dict,
    paper_rows: list[dict] | None = None,
    tg_summary: dict,
) -> dict:
    truth = tmp_path / "truth.json"
    replay = tmp_path / "replay.json"
    paper = tmp_path / "paper.json"
    tg = tmp_path / "tg.json"
    write_json(truth, {"summary": truth_summary, "rows": truth_rows or []})
    write_json(replay, {"summary": replay_summary, "rows": replay_rows or []})
    write_json(paper, {"summary": paper_summary, "rows": paper_rows or []})
    write_json(tg, {"summary": tg_summary})
    return board.build_payload(
        truth_json=truth,
        replay_json=replay,
        paper_json=paper,
        tg_resolve_json=tg,
        generated_at_utc="2026-06-08T12:00:00+00:00",
    )


def test_proof_phase_waits_for_scored_truth(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_summary={"claimed_scored_snapshots": 0, "quality": "waiting_for_truth", "by_truth_source": {"missing": 10}},
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-08"}],
        replay_summary={"active_p1": 0, "by_replay_status": {}},
        paper_summary={"paper_closed_rows_all": 0, "paper_pending_truth_rows_all": 0, "rows": 0},
        tg_summary={},
    )

    assert payload["summary"]["proof_status"] == "waiting_for_scored_truth"
    assert "wait_dominant_open_day_truth_closeout" in payload["summary"]["next_actions"]


def test_proof_phase_detects_started_proof(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_summary={
            "claimed_scored_snapshots": 10,
            "usable_hit_rate": 0.6,
            "quality": "brain_truth_watch",
            "by_truth_source": {"missing": 2},
            "by_audit_verdict": {"pending_truth": 2},
        },
        truth_rows=[
            {"icao": "ZSQD", "local_date": "2026-06-05"},
            {"icao": "ZGSZ", "local_date": "2026-06-08"},
            {"icao": "ZSPD", "local_date": "2026-06-08"},
            {"icao": "NZWN", "local_date": "2026-06-09"},
        ],
        replay_summary={
            "series": 8,
            "active_p1": 3,
            "by_replay_status": {
                "truth_usable_hit": 2,
                "after_fact_learning": 1,
                "late_context_learning": 1,
                "too_early_learning": 1,
            },
        },
        replay_rows=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-07",
                "replay_priority": "P1",
                "replay_status": "after_fact_learning",
                "focus_delay_minutes": 760,
                "first_primary_bucket": 18,
                "latest_primary_bucket": 21,
                "truth_bucket": 21,
                "expected_early_signal": "pre_move_bucket_watch_from_heating_path_and_neighbor_surface",
                "late_detection_reason": "market_already_repriced",
            },
            {
                "icao": "EFHK",
                "local_date": "2026-06-07",
                "replay_priority": "P1",
                "replay_status": "late_context_learning",
                "focus_delay_minutes": 682,
                "expected_early_signal": "pre_peak_runner_or_neighbor_watch_before_peak_lock",
                "late_detection_reason": "head_only_had_context_after_peak_or_core_late",
            },
            {
                "icao": "KMIA",
                "local_date": "2026-06-07",
                "replay_priority": "P1",
                "replay_status": "too_early_learning",
                "focus_delay_minutes": 540,
                "expected_early_signal": "wait_for_peak_near_or_peak_locked_confirmation",
                "late_detection_reason": "bucket_hold_before_peak_confirmation",
            },
            {"icao": "NZWN", "replay_priority": "P0", "replay_status": "late_context_learning"},
        ],
        paper_summary={
            "rows": 5,
            "raw_rows_before_dedup": 8,
            "duplicate_rows_removed": 3,
            "paper_supported_rows": 2,
            "paper_closed_rows": 1,
            "paper_closed_rows_all": 1,
            "paper_pending_truth_rows": 1,
            "paper_pending_truth_rows_all": 1,
            "paper_win_rate": 1.0,
        },
        paper_rows=[
            {
                "icao": "EGLC",
                "local_date": "2026-06-08",
                "strategy": "thermal_observation",
                "side": "YES",
                "strategy_bucket": 16,
                "entry_price": 0.0005,
                "paper_permission": "paper_sim_weather_supported",
                "paper_outcome": "paper_pending_truth",
            },
            {
                "icao": "NZWN",
                "local_date": "2026-06-08",
                "strategy": "confirmed_bucket_lag",
                "side": "YES",
                "strategy_bucket": 16,
                "entry_price": 0.17,
                "paper_permission": "paper_sim_weather_supported",
                "paper_outcome": "paper_win",
            },
        ],
        tg_summary={"closed_cards": 4, "card_match_rate_on_closed": 0.5},
    )

    summary = payload["summary"]
    assert summary["proof_status"] == "proof_started_with_truth_backlog"
    assert summary["truth_usable_hit_rate"] == 0.6
    assert summary["truth_missing_dominant_date"] == "2026-06-08"
    assert summary["truth_missing_dominant_date_rows"] == 2
    assert summary["truth_missing_other_rows"] == 2
    assert summary["truth_missing_historical_rows"] == 1
    assert summary["truth_missing_future_rows"] == 1
    assert summary["truth_missing_historical_by_date"] == {"2026-06-05": 1}
    assert summary["truth_missing_historical_by_icao"] == {"ZSQD": 1}
    assert summary["truth_missing_future_by_date"] == {"2026-06-09": 1}
    assert summary["truth_missing_future_by_icao"] == {"NZWN": 1}
    assert summary["replay_p1_after_fact_icaos"] == ["RJTT"]
    assert summary["replay_p1_late_context_icaos"] == ["EFHK"]
    assert summary["replay_p1_too_early_icaos"] == ["KMIA"]
    assert summary["replay_p1_repair_lanes"] == {
        "after_fact_learning": "find_pre_move_precursor_or_keep_as_after_fact_lesson",
        "late_context_learning": "teach_earlier_weather_phase_before_market_move",
        "too_early_learning": "tighten_hold_gate_until_temperature_phase_confirms",
    }
    assert summary["replay_p1_by_late_detection_reason"] == {
        "market_already_repriced": 1,
        "head_only_had_context_after_peak_or_core_late": 1,
        "bucket_hold_before_peak_confirmation": 1,
    }
    assert summary["replay_p1_by_expected_early_signal"] == {
        "pre_move_bucket_watch_from_heating_path_and_neighbor_surface": 1,
        "pre_peak_runner_or_neighbor_watch_before_peak_lock": 1,
        "wait_for_peak_near_or_peak_locked_confirmation": 1,
    }
    assert summary["replay_p1_top_focus_delays"][0]["icao"] == "RJTT"
    assert summary["paper_supported_pending_by_icao"] == {"EGLC": 1}
    assert summary["paper_supported_pending_by_strategy"] == {"thermal_observation": 1}
    assert summary["paper_supported_closed_by_outcome"] == {"paper_win": 1}
    assert summary["paper_supported_pending_cases"][0]["icao"] == "EGLC"
    assert summary["paper_duplicate_rows_removed"] == 3
    assert "wait_dominant_open_day_truth_closeout" in summary["next_actions"]
    assert "resolve_missing_truth_rows" in summary["next_actions"]
    assert "ignore_future_local_date_until_open" in summary["next_actions"]
    assert "triage_replay_p1_clusters" in summary["next_actions"]
    assert "keep_tg_strict_and_review_mismatch_clusters" in summary["next_actions"]


def test_render_markdown_contains_key_counts(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_summary={"claimed_scored_snapshots": 10, "usable_hit_rate": 0.6, "quality": "brain_truth_watch"},
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-08"}],
        replay_summary={"series": 8, "active_p1": 0, "by_replay_status": {"truth_usable_hit": 2}},
        paper_summary={"paper_closed_rows_all": 1, "paper_closed_rows": 1, "rows": 5, "raw_rows_before_dedup": 8, "duplicate_rows_removed": 3},
        tg_summary={"closed_cards": 4, "card_match_rate_on_closed": 0.5},
    )

    text = board.render_markdown(payload)

    assert "Proof status" in text
    assert "brain_truth_watch / 60.0%" in text
    assert "8 -> 5 / 3" in text
    assert "Paper Pending" in text
