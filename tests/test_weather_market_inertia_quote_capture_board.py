from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_quote_capture_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def paper_row(**overrides: object) -> dict:
    row = {
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-06-26",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "brain_primary_bucket": 31,
        "preflip_candidate_market_yes_price": 0.9815,
        "preflip_candidate_market_no_price": 0.0185,
        "paper_permission": "paper_blocked_after_fact_market_moved",
        "paper_outcome": "paper_pending_truth",
        "paper_timing_label": "late_hold",
        "preflip_signal_status": "cancelled",
        "preflip_bucket_link_status": "candidate_aligned",
        "price_context_candidate_bucket_source": "bucket_hold_primary",
        "diagnostic_blocker_class": "timing",
        "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
        "weather_brain_gate": "weather_brain_runner_supported",
    }
    row.update(overrides)
    return row


def test_quote_capture_surfaces_fresh_after_fact_cheap_upper_no(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(paper, {"rows": [paper_row()]})

    payload = build_payload(paper_json=paper, generated_at_utc="2026-06-26T06:50:00+00:00")

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["blocked_after_fact_rows"] == 1
    assert payload["rows"][0]["capture_status"] == "blocked_after_fact"
    assert payload["rows"][0]["entry_no_price"] == 0.0185


def test_quote_capture_filters_stale_rows(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(paper, {"rows": [paper_row(local_date="2026-06-08")]})

    payload = build_payload(paper_json=paper, generated_at_utc="2026-06-26T06:50:00+00:00")

    assert payload["summary"]["rows"] == 0


def test_quote_capture_requires_cheap_no_above_primary(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(preflip_candidate_market_no_price=0.04),
                paper_row(strategy_bucket=31),
                paper_row(side="YES"),
            ]
        },
    )

    payload = build_payload(paper_json=paper, generated_at_utc="2026-06-26T06:50:00+00:00")

    assert payload["summary"]["rows"] == 0
