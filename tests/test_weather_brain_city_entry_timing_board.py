from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_city_entry_timing_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_evening_warsaw_is_late_blocked(tmp_path: Path) -> None:
    preflip = tmp_path / "preflip.json"
    paper = tmp_path / "paper.json"
    decision = tmp_path / "decision.json"
    write_json(
        preflip,
        {
            "rows": [
                {
                    "icao": "EPWA",
                    "city": "Warsaw",
                    "entry_timing_state": "entry_window",
                    "temperature_phase": "pre_peak",
                    "heating_path": "active_warming",
                }
            ]
        },
    )
    write_json(paper, {"rows": []})
    write_json(decision, {"rows": []})

    payload = board.build_payload(
        paper_json=paper,
        preflip_json=preflip,
        decision_json=decision,
        generated_at_utc="2026-06-08T17:09:00+00:00",
    )
    row = next(item for item in payload["rows"] if item["icao"] == "EPWA")

    assert row["local_hour"] == 19.15
    assert row["timing_status"] == "post_close_block"
    assert row["recommended_action"] == "block_late_local_time"
    assert row["tg_timing_allowed"] is False


def test_configured_atlanta_waits_until_sniper_open(tmp_path: Path) -> None:
    preflip = tmp_path / "preflip.json"
    paper = tmp_path / "paper.json"
    decision = tmp_path / "decision.json"
    write_json(preflip, {"rows": [{"icao": "KATL", "city": "Atlanta", "entry_timing_state": "entry_window"}]})
    write_json(paper, {"rows": []})
    write_json(decision, {"rows": []})

    payload = board.build_payload(
        paper_json=paper,
        preflip_json=preflip,
        decision_json=decision,
        generated_at_utc="2026-06-08T16:00:00+00:00",
    )
    row = next(item for item in payload["rows"] if item["icao"] == "KATL")

    assert row["local_hour"] == 12.0
    assert row["entry_open_hour"] == 12.5
    assert row["timing_status"] == "preheat_wait"
    assert row["recommended_action"] == "wait_preheat"
    assert row["tg_timing_allowed"] is False


def test_configured_atlanta_can_enter_after_sniper_open_if_core_ready(tmp_path: Path) -> None:
    preflip = tmp_path / "preflip.json"
    paper = tmp_path / "paper.json"
    decision = tmp_path / "decision.json"
    write_json(preflip, {"rows": [{"icao": "KATL", "city": "Atlanta", "entry_timing_state": "entry_window"}]})
    write_json(paper, {"rows": []})
    write_json(decision, {"rows": []})

    payload = board.build_payload(
        paper_json=paper,
        preflip_json=preflip,
        decision_json=decision,
        generated_at_utc="2026-06-08T17:00:00+00:00",
    )
    row = next(item for item in payload["rows"] if item["icao"] == "KATL")

    assert row["local_hour"] == 13.0
    assert row["timing_status"] == "entry_window"
    assert row["recommended_action"] == "entry_window_open_if_core_ready"
    assert row["tg_timing_allowed"] is True
