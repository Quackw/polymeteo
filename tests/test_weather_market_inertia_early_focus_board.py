from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_early_focus_board import build_payload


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


def test_early_focus_prefers_primary_runner_supported_groups(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(
                    icao="MMMX",
                    city="Mexico City",
                    strategy_bucket=31,
                    brain_primary_bucket=30,
                    preflip_candidate_market_no_price=0.995,
                    weather_brain_gate="weather_brain_runner_supported",
                ),
                paper_row(
                    icao="KDAL",
                    city="Dallas",
                    strategy_bucket=98,
                    brain_primary_bucket=97,
                    preflip_candidate_market_no_price=0.95,
                    weather_brain_gate="weather_brain_runner_supported",
                ),
                paper_row(),
                paper_row(
                    icao="RKPK",
                    city="Busan",
                    strategy_bucket=39,
                    brain_primary_bucket=33,
                    preflip_candidate_market_no_price=0.87,
                    weather_brain_gate="weather_brain_runner_supported",
                ),
            ]
        },
    )

    payload = build_payload(paper_json=paper, generated_at_utc="2026-07-04T00:00:00+00:00")

    assert payload["summary"]["rows"] == 3
    assert payload["summary"]["runner_supported_rows"] == 2
    assert payload["summary"]["primary_focus_rows"] == 2
    assert payload["summary"]["primary_focus_groups"] == ["LATAM_CENTRAL", "US_CENTRAL"]
    assert [row["icao"] for row in payload["rows"][:2]] == ["MMMX", "KDAL"]
    assert payload["rows"][0]["focus_reason"] == "primary_group_runner_supported_late_reprice"
    assert payload["rows"][0]["recommended_kyiv_watch_window"] == "17:00-23:00 Kyiv"
    assert payload["rows"][0]["recommended_kyiv_watch_day_shift"] == "same_kyiv_day"
    assert payload["summary"]["group_watch_plan"][0]["timezone_group"] == "LATAM_CENTRAL"
    assert payload["summary"]["group_watch_plan"][0]["top_icaos"] == ["MMMX"]
    assert payload["summary"]["group_watch_plan"][1]["timezone_group"] == "US_CENTRAL"
    assert payload["summary"]["group_watch_plan"][1]["recommended_kyiv_watch_window"] == "16:00-22:00 Kyiv"
    assert payload["policy"]["scheduling_changed_by_this_board"] is False
