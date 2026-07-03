from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_expensive_seed_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def paper_row(**overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "city": "Toronto",
        "local_date": "2026-07-03",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 37,
        "brain_primary_bucket": 36,
        "preflip_candidate_market_no_price": 0.9985,
        "paper_permission": "paper_blocked_after_fact_market_moved",
        "paper_timing_label": "late_hold",
        "preflip_signal_status": "cancelled",
        "diagnostic_blocker_reason_group": "after_fact_market_already_moved",
    }
    row.update(overrides)
    return row


def test_expensive_seed_board_classifies_late_and_high_market_prices(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(),
                paper_row(
                    icao="LEMD",
                    city="Madrid",
                    strategy_bucket=38,
                    brain_primary_bucket=37,
                    preflip_candidate_market_no_price=0.64,
                    paper_permission="paper_blocked_by_signal_state",
                    paper_timing_label="watch_only",
                    diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                ),
                paper_row(
                    icao="HKO",
                    strategy_bucket=32,
                    brain_primary_bucket=31,
                    preflip_candidate_market_no_price=0.018,
                ),
                paper_row(
                    icao="FACT",
                    strategy_bucket=17,
                    brain_primary_bucket=17,
                    preflip_candidate_market_no_price=0.99,
                ),
            ]
        },
    )

    payload = build_payload(paper_json=paper, generated_at_utc="2026-07-03T22:44:18+00:00")

    assert payload["summary"]["rows"] == 2
    assert payload["summary"]["fresh_upper_no_rows"] == 4
    assert payload["summary"]["by_likely_cause"] == {
        "arrived_late_or_after_reprice": 1,
        "signal_cancelled_before_tradeable_watch": 1,
    }
    assert {row["icao"] for row in payload["rows"]} == {"CYYZ", "LEMD"}
    assert all(row["read_only"] is True for row in payload["rows"])
