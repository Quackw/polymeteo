import json
from pathlib import Path

from scripts import weather_brain_full_coverage_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    brain_rows: list[dict],
    repair_rows: list[dict] | None = None,
    ladder_rows: list[dict] | None = None,
    weather_rows: list[dict] | None = None,
    heat_rows: list[dict] | None = None,
    truth_rows: list[dict] | None = None,
) -> dict:
    brain = tmp_path / "brain.json"
    repair = tmp_path / "repair.json"
    ladder = tmp_path / "ladder.json"
    weather = tmp_path / "weather.json"
    heat = tmp_path / "heat.json"
    truth = tmp_path / "truth.json"
    write_json(brain, {"rows": brain_rows})
    write_json(repair, {"rows": repair_rows or []})
    write_json(ladder, {"rows": ladder_rows or []})
    write_json(weather, {"rows": weather_rows or []})
    write_json(heat, {"rows": heat_rows or []})
    write_json(truth, {"rows": truth_rows or []})
    return audit.build_payload(
        brain_json=brain,
        repair_json=repair,
        ladder_json=ladder,
        weather_json=weather,
        heating_json=heat,
        truth_json=truth,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def brain_row(icao: str = "UUWW", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Moscow",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_bucket_vision_repair",
        "primary_bucket": 25,
        "best_probability": 0.31,
        "runner_up_buckets": [{"bucket": 26, "probability": 0.29}],
        "bucket_risk": "neighbor_bucket_risk",
        "source_trust": "bucket_vision_incomplete",
        "weather_trust_verdict": "weather_context_watch",
        "heating_path": "accelerating",
    }
    row.update(overrides)
    return row


def test_full_audit_flags_active_bucket_vision_gap_as_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row()],
        ladder_rows=[{"icao": "UUWW", "action": "repair_market_bucket_coverage", "surface_status": "surface_ok"}],
        heat_rows=[{"icao": "UUWW", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P0"
    assert "active_bucket_vision_gap" in row["coverage_issues"]
    assert "runner_up_too_close_for_single_bucket_claim" in row["coverage_issues"]


def test_full_audit_downgrades_spent_p0_to_repair_tail(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row(brain_verdict="brain_late_context", source_trust="late_context_only", heating_path="peak_locked")],
        repair_rows=[{"icao": "UUWW", "priority": "P0"}],
        ladder_rows=[{"icao": "UUWW", "action": "verify_quote_coverage", "surface_status": "surface_ok"}],
        heat_rows=[{"icao": "UUWW", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P1"
    assert "p0_not_active_context" in row["coverage_issues"]


def test_full_audit_prefers_current_ladder_over_historical_lesson(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("ZGSZ")],
        ladder_rows=[
            {"icao": "ZGSZ", "local_date": "2026-06-03", "action": "backfill_market_bucket_coverage_lesson"},
            {"icao": "ZGSZ", "local_date": "2026-06-04", "action": "watch_ok", "surface_status": "surface_ok"},
        ],
        heat_rows=[{"icao": "ZGSZ", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert "historical_lesson_selected_as_current_context" not in row["coverage_issues"]


def test_full_audit_flags_primary_not_top_probability(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "UUWW",
                best_probability=0.21,
                runner_up_buckets=[{"bucket": 26, "probability": 0.29}],
            )
        ],
        heat_rows=[{"icao": "UUWW", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert "primary_not_top_probability" in row["coverage_issues"]
    assert "rebuild_brain_probability_surface_without_double_normalization" in row["repair_actions"]


def test_full_audit_flags_stale_ladder_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("EGLC", local_date="2026-06-04")],
        ladder_rows=[
            {
                "icao": "EGLC",
                "local_date": "2026-06-03",
                "action": "repair_market_bucket_coverage",
            }
        ],
        heat_rows=[{"icao": "EGLC", "heating_path": "accelerating", "local_date": "2026-06-04"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P1"
    assert "stale_ladder_context_mixed_into_current_brain" in row["coverage_issues"]
