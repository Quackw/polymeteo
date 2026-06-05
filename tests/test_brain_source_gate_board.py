from __future__ import annotations

import json
from pathlib import Path

from scripts.brain_source_gate_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_brain_source_gate_board_distinguishes_hold_and_advisory_watch(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    temp = tmp_path / "temp.json"
    progress = tmp_path / "progress.json"
    clearance = tmp_path / "clearance.json"
    brain = tmp_path / "brain.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "source_role": "weather_fact_primary",
                    "effective_brain_grade": "D",
                    "conflict_class": "hard_source_conflict",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_reason": "hard_conflict",
                },
                {
                    "icao": "KLGA",
                    "city": "New York",
                    "source_role": "weather_fact_primary",
                    "effective_brain_grade": "C",
                    "conflict_class": "candidate_for_advisory_downgrade",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_reason": "candidate_conflict_can_be_sampled",
                    "brain_gate_confidence_cap": 58,
                },
            ]
        },
    )
    write_json(temp, {"rows": [{"icao": "CYYZ", "core_verdict": "blocked_source"}, {"icao": "KLGA", "core_verdict": "watch"}]})
    write_json(progress, {"rows": [{"icao": "CYYZ", "repair_lane": "weak_runtime_source_repair", "repair_status": "still_blocked"}]})
    write_json(clearance, {"rows": [{"icao": "KLGA", "clearance_verdict": "clear_to_watch"}]})
    write_json(brain, {"rows": [{"icao": "CYYZ", "local_date": "2026-06-05"}, {"icao": "KLGA", "local_date": "2026-06-05"}]})

    payload = build_payload(
        source_conflict_json=source,
        temp_core_json=temp,
        runtime_progress_json=progress,
        clearance_json=clearance,
        brain_json=brain,
        generated_at_utc="2026-06-05T00:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["CYYZ"]["allow_brain"] is False
    assert by_icao["CYYZ"]["final_gate_status"] == "runtime_repair_active"
    assert by_icao["KLGA"]["allow_brain"] is True
    assert by_icao["KLGA"]["final_gate_status"] == "cleared_after_sampling"

