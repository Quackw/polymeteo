from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_early_capture_gap_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def candidate(**overrides: object) -> dict:
    row = {
        "outcome_class": "pending_truth",
        "lane": "blocked_replay",
        "icao": "KBKF",
        "local_date": "2026-06-24",
        "strategy": "pre_peak_stall_upper_NO",
        "strategy_bucket": 82,
        "weather_primary_bucket": 81,
        "truth_bucket": None,
        "bucket_gap_above_primary": 1,
        "entry_no_price": 0.0005,
        "paper_permission": "paper_blocked_by_signal_state",
        "timing_label": "entry_window",
        "preflip_signal_status": "watch",
        "preflip_bucket_link_status": "candidate_aligned",
        "weather_brain_gate": "runner_visible_but_brain_uncertain",
        "blocker_flags": [],
    }
    row.update(overrides)
    return row


def test_gap_board_prioritizes_after_fact_capture(tmp_path: Path) -> None:
    path = tmp_path / "candidate.json"
    write_json(path, {"rows": [candidate(paper_permission="paper_blocked_after_fact_market_moved")]})

    payload = build_payload(candidate_json=path, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["priority_fix"] == "capture_quotes_before_after_fact_move"
    assert payload["summary"]["by_gap_class"] == {"quote_seen_after_move": 1}
    assert payload["rows"][0]["gap_reason"] == "after_fact_market_moved"


def test_gap_board_classifies_late_hold(tmp_path: Path) -> None:
    path = tmp_path / "candidate.json"
    write_json(path, {"rows": [candidate(timing_label="late_hold")]})

    payload = build_payload(candidate_json=path, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["priority_fix"] == "run_scan_before_late_hold"
    assert payload["rows"][0]["gap_class"] == "timing_window_missed"


def test_gap_board_keeps_wide_gap_as_shape_evidence(tmp_path: Path) -> None:
    path = tmp_path / "candidate.json"
    write_json(path, {"rows": [candidate(bucket_gap_above_primary=5)]})

    payload = build_payload(candidate_json=path, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["rows"][0]["gap_class"] == "bucket_gap_too_wide"
    assert payload["rows"][0]["gap_reason"] == "gap_5"
