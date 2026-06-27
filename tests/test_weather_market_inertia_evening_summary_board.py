from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_evening_summary_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_evening_summary_prefers_fresh_watch_verdict(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    drilldown = tmp_path / "drilldown.json"
    early = tmp_path / "early.json"
    raw_closeout = tmp_path / "raw_closeout.json"
    write_json(candidate, {"summary": {"rows": 3, "blocked_would_win_rows": 1}})
    write_json(drilldown, {"summary": {"recoverable_edge_candidates": 0, "timing_or_after_fact_artifacts": 1}})
    write_json(early, {"summary": {"watch_rows": 2}})
    write_json(raw_closeout, {"summary": {}})

    payload = build_payload(
        candidate_json=candidate,
        drilldown_json=drilldown,
        early_watch_json=early,
        raw_watch_closeout_json=raw_closeout,
        generated_at_utc="2026-06-24T00:00:00+00:00",
    )

    assert payload["summary"]["verdict"] == "watch_fresh_candidates"
    assert payload["summary"]["early_watch_rows"] == 2


def test_evening_summary_surfaces_recoverable_review(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    drilldown = tmp_path / "drilldown.json"
    early = tmp_path / "early.json"
    raw_closeout = tmp_path / "raw_closeout.json"
    write_json(candidate, {"summary": {"rows": 5, "blocked_would_win_rows": 3}})
    write_json(drilldown, {"summary": {"recoverable_edge_candidates": 2, "timing_or_after_fact_artifacts": 1}})
    write_json(early, {"summary": {"watch_rows": 0}})
    write_json(raw_closeout, {"summary": {}})

    payload = build_payload(
        candidate_json=candidate,
        drilldown_json=drilldown,
        early_watch_json=early,
        raw_watch_closeout_json=raw_closeout,
        generated_at_utc="2026-06-24T00:00:00+00:00",
    )

    assert payload["summary"]["verdict"] == "review_recoverable_candidates"
    assert payload["summary"]["recoverable_edge_candidates"] == 2


def test_evening_summary_surfaces_raw_after_fact_watch_before_late_evidence(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    drilldown = tmp_path / "drilldown.json"
    early = tmp_path / "early.json"
    raw_closeout = tmp_path / "raw_closeout.json"
    write_json(candidate, {"summary": {"rows": 5, "blocked_would_win_rows": 2}})
    write_json(drilldown, {"summary": {"recoverable_edge_candidates": 0, "timing_or_after_fact_artifacts": 2}})
    write_json(early, {"summary": {"watch_rows": 0, "raw_after_fact_watch_rows": 1, "total_watch_rows": 1}})
    write_json(raw_closeout, {"summary": {"rows": 1, "closed_rows": 0, "pending_truth_rows": 1, "wins": 0, "losses": 0, "paper_pnl_usd": 0}})

    payload = build_payload(
        candidate_json=candidate,
        drilldown_json=drilldown,
        early_watch_json=early,
        raw_watch_closeout_json=raw_closeout,
        generated_at_utc="2026-06-24T00:00:00+00:00",
    )

    assert payload["summary"]["verdict"] == "watch_raw_after_fact_quotes"
    assert payload["summary"]["raw_after_fact_watch_rows"] == 1
    assert payload["summary"]["early_watch_rows"] == 0
    assert payload["summary"]["raw_watch_closeout_rows"] == 1
    assert payload["summary"]["raw_watch_pending_truth_rows"] == 1


def test_evening_summary_marks_late_evidence_as_capture_problem(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    drilldown = tmp_path / "drilldown.json"
    early = tmp_path / "early.json"
    raw_closeout = tmp_path / "raw_closeout.json"
    write_json(candidate, {"summary": {"rows": 46, "blocked_would_win_rows": 23, "pending_truth_rows": 22}})
    write_json(drilldown, {"summary": {"recoverable_edge_candidates": 0, "timing_or_after_fact_artifacts": 23}})
    write_json(early, {"summary": {"watch_rows": 0}})
    write_json(raw_closeout, {"summary": {}})

    payload = build_payload(
        candidate_json=candidate,
        drilldown_json=drilldown,
        early_watch_json=early,
        raw_watch_closeout_json=raw_closeout,
        generated_at_utc="2026-06-24T00:00:00+00:00",
    )

    assert payload["summary"]["verdict"] == "improve_early_capture"
    assert payload["summary"]["blocked_would_win_rows"] == 23
    assert payload["summary"]["early_watch_rows"] == 0
