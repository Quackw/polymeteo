import json
from pathlib import Path

from scripts import weather_brain_gap_repair_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def brain_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Shenzhen",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 34,
        "runner_up_buckets": [{"bucket": 35, "probability": 0.22}],
        "best_probability": 0.58,
        "confidence": 82,
        "heating_path": "accelerating",
        "source_trust": "high_weather_trust",
        "bucket_risk": "focused_bucket_risk",
        "why_this_bucket": "primary=34",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    brain_rows: list[dict],
    truth_rows: list[dict] | None = None,
    ladder_rows: list[dict] | None = None,
    weather_rows: list[dict] | None = None,
    heat_rows: list[dict] | None = None,
    clearance_rows: list[dict] | None = None,
) -> dict:
    brain = tmp_path / "brain.json"
    truth = tmp_path / "truth.json"
    ladder = tmp_path / "ladder.json"
    weather = tmp_path / "weather.json"
    heat = tmp_path / "heat.json"
    clearance = tmp_path / "clearance.json"
    write_json(brain, {"rows": brain_rows})
    write_json(truth, {"rows": truth_rows or []})
    write_json(ladder, {"rows": ladder_rows or []})
    write_json(weather, {"rows": weather_rows or []})
    write_json(heat, {"rows": heat_rows or []})
    write_json(clearance, {"rows": clearance_rows or []})
    return board.build_payload(
        brain_json=brain,
        truth_audit_json=truth,
        bucket_ladder_health_json=ladder,
        weather_impact_json=weather,
        heating_path_json=heat,
        source_clearance_json=clearance,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

