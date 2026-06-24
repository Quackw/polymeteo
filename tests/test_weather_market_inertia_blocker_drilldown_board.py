from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_blocker_drilldown_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def blocked_winner(**overrides: object) -> dict:
    row = {
        "outcome_class": "blocked_would_win",
        "lane": "blocked_replay",
        "icao": "KBKF",
        "city": "Denver",
        "local_date": "2026-06-17",
        "strategy": "pre_peak_stall_upper_NO",
        "strategy_bucket": 92,
        "weather_primary_bucket": 91,
        "truth_bucket": 91,
        "bucket_gap_above_primary": 1,
        "truth_gap_below_strategy": 1,
        "entry_no_price": 0.001,
        "paper_permission": "paper_blocked_by_signal_state",
        "weather_brain_gate": "runner_visible_but_brain_uncertain",
        "timing_label": "too_early_preheat",
        "preflip_signal_status": "weakened",
        "preflip_bucket_link_status": "candidate_aligned",
        "blocker_flags": [],
        "paper_case_history_key": "KBKF|2026-06-17|pre_peak_stall_upper_NO|NO|92",
    }
    row.update(overrides)
    return row


def test_drilldown_marks_one_bucket_clean_alignment_as_recoverable(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"summary": {"rows": 1, "pending_truth_rows": 0}, "rows": [blocked_winner()]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["blocked_would_win_rows"] == 1
    assert payload["summary"]["recoverable_edge_candidates"] == 1
    assert payload["rows"][0]["classification"] == "recoverable_edge_candidate"
    assert payload["rows"][0]["classification_reason"] == "one_bucket_lower_clean_alignment"


def test_drilldown_separates_after_fact_artifacts(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(
        candidate,
        {
            "summary": {"rows": 1, "pending_truth_rows": 0},
            "rows": [blocked_winner(paper_permission="paper_blocked_after_fact_market_moved")],
        },
    )

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["timing_or_after_fact_artifacts"] == 1
    assert payload["rows"][0]["classification"] == "timing_or_after_fact_artifact"
    assert payload["rows"][0]["classification_reason"] == "after_fact_market_moved"


def test_drilldown_keeps_explicit_safety_flags_blocked(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(
        candidate,
        {
            "summary": {"rows": 1, "pending_truth_rows": 0},
            "rows": [blocked_winner(blocker_flags=["source_block"])],
        },
    )

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["legitimate_safety_blocks"] == 1
    assert payload["rows"][0]["classification"] == "legitimate_safety_block"
    assert payload["rows"][0]["classification_reason"] == "explicit_safety_flag"
