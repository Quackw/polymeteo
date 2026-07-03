from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_late_reprice_board import build_payload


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
        "weather_brain_gate": "runner_visible_but_brain_uncertain",
    }
    row.update(overrides)
    return row


def test_late_reprice_board_keeps_one_bucket_late_rows(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(),
                paper_row(
                    icao="KDAL",
                    city="Dallas",
                    strategy_bucket=98,
                    brain_primary_bucket=97,
                    preflip_candidate_market_no_price=0.95,
                    weather_brain_gate="weather_brain_runner_supported",
                ),
                paper_row(
                    icao="OPKC",
                    city="Karachi",
                    strategy_bucket=36,
                    brain_primary_bucket=30,
                    preflip_candidate_market_no_price=0.965,
                ),
                paper_row(
                    icao="HKO",
                    city="Hong Kong",
                    paper_permission="paper_blocked_by_signal_state",
                    paper_timing_label="watch_only",
                    diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                    preflip_candidate_market_no_price=0.984,
                ),
            ]
        },
    )

    payload = build_payload(paper_json=paper, generated_at_utc="2026-07-03T22:44:18+00:00")

    assert payload["summary"]["rows"] == 2
    assert payload["summary"]["by_timezone_group"] == {"US_CENTRAL": 1, "US_EAST": 1}
    assert payload["summary"]["by_capture_lane"] == {"pre_after_fact_capture": 2}
    assert [row["icao"] for row in payload["rows"]] == ["KDAL", "CYYZ"]
    assert payload["rows"][0]["repair_priority"] == 0
    assert payload["rows"][1]["repair_priority"] == 1
