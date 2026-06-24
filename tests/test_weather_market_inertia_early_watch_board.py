from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_early_watch_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def pending_candidate(**overrides: object) -> dict:
    row = {
        "outcome_class": "pending_truth",
        "lane": "soft_supported",
        "icao": "RJTT",
        "city": "Tokyo",
        "local_date": "2026-06-24",
        "strategy": "pre_peak_stall_upper_NO",
        "strategy_bucket": 27,
        "weather_primary_bucket": 26,
        "bucket_gap_above_primary": 1,
        "entry_no_price": 0.01,
        "paper_permission": "paper_sim_weather_supported_soft",
        "timing_label": "entry_window",
        "preflip_signal_status": "watch",
        "preflip_bucket_link_status": "candidate_aligned",
        "weather_brain_gate": "runner_visible_but_brain_uncertain",
        "blocker_flags": [],
        "paper_case_history_key": "RJTT|2026-06-24|pre_peak_stall_upper_NO|NO|27",
    }
    row.update(overrides)
    return row


def test_early_watch_keeps_clean_pending_candidate(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"rows": [pending_candidate()]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["watch_rows"] == 1
    assert payload["rows"][0]["watch_reason"] == "clean_early_upper_no_watch"


def test_early_watch_filters_late_cancelled_rows(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"rows": [pending_candidate(timing_label="late_hold", preflip_signal_status="cancelled")]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["watch_rows"] == 0
    assert payload["summary"]["top_non_watch_reasons"]["timing_not_early:late_hold"] == 1


def test_early_watch_filters_after_fact_rows(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"rows": [pending_candidate(paper_permission="paper_blocked_after_fact_market_moved")]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["watch_rows"] == 0
    assert payload["summary"]["top_non_watch_reasons"]["after_fact_market_moved"] == 1
