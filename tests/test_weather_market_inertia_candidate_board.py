from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_candidate_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def candidate_row(**overrides: object) -> dict:
    row = {
        "icao": "RKSI",
        "city": "Seoul",
        "local_date": "2026-06-08",
        "strategy": "post_peak_upper_NO",
        "side": "NO",
        "strategy_bucket": 24,
        "brain_primary_bucket": 23,
        "brain_runner_buckets": [24, 25],
        "entry_price": 0.004,
        "paper_permission": "paper_sim_weather_supported",
        "paper_outcome": "paper_win",
        "paper_pnl_usd": 249.0,
        "truth_bucket": 23,
        "paper_case_history_key": "RKSI|2026-06-08|post_peak_upper_NO|NO|24",
        "weather_brain_gate": "profile_supports_upper_no_caution",
    }
    row.update(overrides)
    return row


def test_candidate_board_surfaces_rksi_like_supported_upper_no(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    history = tmp_path / "history.json"
    write_json(paper, {"rows": [candidate_row()]})
    write_json(history, {"rows": []})

    payload = build_payload(paper_json=paper, paper_history_json=history, generated_at_utc="2026-06-23T00:00:00+00:00")

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["supported_closed_rows"] == 1
    assert payload["summary"]["supported_wins"] == 1
    assert payload["summary"]["supported_pnl_usd"] == 249.0
    row = payload["rows"][0]
    assert row["candidate_class"] == "upper_no_peak_stall_misprice"
    assert row["lane"] == "strict_supported"
    assert row["outcome_class"] == "supported_win"
    assert row["bucket_gap_above_primary"] == 1
    assert row["truth_gap_below_strategy"] == 1


def test_candidate_board_keeps_blocked_would_win_replays_visible(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    history = tmp_path / "history.json"
    write_json(paper, {"rows": []})
    write_json(
        history,
        {
            "rows": [
                candidate_row(
                    icao="OPKC",
                    strategy_bucket=37,
                    brain_primary_bucket=36,
                    paper_permission="paper_blocked_by_weather_brain",
                    paper_outcome="paper_blocked_replay_would_win",
                    paper_pnl_usd=None,
                    truth_bucket=36,
                    paper_case_history_key="OPKC|2026-06-08|post_peak_upper_NO|NO|37",
                )
            ]
        },
    )

    payload = build_payload(paper_json=paper, paper_history_json=history, generated_at_utc="2026-06-23T00:00:00+00:00")

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["blocked_would_win_rows"] == 1
    assert payload["rows"][0]["lane"] == "blocked_replay"
    assert payload["rows"][0]["outcome_class"] == "blocked_would_win"


def test_candidate_board_requires_cheap_no_and_upper_bucket_gap(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    history = tmp_path / "history.json"
    write_json(
        paper,
        {
            "rows": [
                candidate_row(icao="EXPENSIVE", entry_price=0.04),
                candidate_row(icao="NOTUPPER", strategy_bucket=23, brain_primary_bucket=23),
                candidate_row(icao="YESROW", side="YES"),
            ]
        },
    )
    write_json(history, {"rows": []})

    payload = build_payload(paper_json=paper, paper_history_json=history, generated_at_utc="2026-06-23T00:00:00+00:00")

    assert payload["summary"]["rows"] == 0
    assert payload["rows"] == []
