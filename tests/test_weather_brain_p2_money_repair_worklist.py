from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_p2_money_repair_worklist as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, gap_rows: list[dict], preflip_rows: list[dict] | None = None) -> dict:
    gap = tmp_path / "gap.json"
    preflip = tmp_path / "preflip.json"
    core = tmp_path / "core.json"
    heating = tmp_path / "heating.json"
    weather = tmp_path / "weather.json"
    write_json(gap, {"rows": gap_rows})
    write_json(preflip, {"rows": preflip_rows or []})
    write_json(core, {"rows": []})
    write_json(heating, {"rows": []})
    write_json(weather, {"rows": []})
    return board.build_payload(
        gap_json=gap,
        preflip_json=preflip,
        core_market_json=core,
        heating_json=heating,
        weather_json=weather,
        generated_at_utc="2026-06-08T05:00:00+00:00",
    )


def gap_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "priority": "P2",
        "score": 35,
        "gaps": ["pending_truth", "runner_up_too_close", "surface_too_broad", "weather_variables_disagree_with_heating"],
        "repair": "separate_weather_variables_from_neighbor_surface",
    }
    row.update(overrides)
    return row


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "alert_status": "pre_flip_strong",
        "review_alert_candidate": True,
        "entry_timing_state": "entry_window",
        "strategy_core_gate": "strategy_entry_window_watch",
        "candidate_next_bucket": 23,
        "market_comparison": {"candidate_core_probability": 0.19, "candidate_market_yes_price": 0.001},
    }
    row.update(overrides)
    return row


def test_worklist_ranks_review_candidate_actionable_p2_first(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(),
            gap_row(icao="CYYZ", score=25, gaps=["pending_truth"], repair="wait_for_truth_before_scoring"),
        ],
        preflip_rows=[preflip_row()],
    )

    summary = payload["summary"]
    row = payload["rows"][0]
    assert summary["rows"] == 1
    assert summary["top_icaos"] == ["LLBG"]
    assert row["lead_gap"] == "runner_up_too_close"
    assert row["next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert "directionally right but bucket-specific weak" in row["what_it_means_for_head"]
    assert "primary vs runner separation" in row["closure_criterion"]
    assert "probability surface" in row["closure_criterion"]


def test_worklist_keeps_trace_missing_as_actionable_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="KAUS",
                score=25,
                gaps=["pending_truth", "temperature_trace_missing"],
                repair="restore_temperature_trace_before_bucket_judgment",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "temperature_trace_missing"
    assert row["next_action"] == "restore_temperature_trace_before_bucket_judgment"
    assert "lacks recent temperature trace" in row["what_it_means_for_head"]
    assert "recent temperature trace exists" in row["closure_criterion"]
