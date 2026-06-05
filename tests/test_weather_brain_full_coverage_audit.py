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


def test_full_audit_keeps_current_market_gap_p0_after_late_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "ZBAA",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
                heating_path="peak_locked",
            )
        ],
        repair_rows=[{"icao": "ZBAA", "priority": "P0"}],
        ladder_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "action": "repair_market_bucket_coverage",
                "surface_status": "surface_ok",
                "quote_status": "quote_ok",
                "market_gap_buckets": [25],
            }
        ],
        heat_rows=[{"icao": "ZBAA", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P0"
    assert row["context_state"] == "spent_or_repair_tail"
    assert "current_market_bucket_gap_not_routed_to_brain" in row["coverage_issues"]
    assert "p0_not_active_context" not in row["coverage_issues"]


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


def test_full_audit_keeps_broad_surface_as_p2_when_brain_is_uncertain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KMIA",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
                bucket_risk="broad_bucket_risk",
                best_probability=0.35,
                runner_up_buckets=[{"bucket": 81, "probability": 0.22}],
            )
        ],
        heat_rows=[{"icao": "KMIA", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P2"
    assert row["coverage_issues"] == ["surface_broad_but_brain_kept_uncertain"]


def test_full_audit_keeps_broad_surface_p1_when_brain_claims_single_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KMIA",
                brain_verdict="brain_weather_watch",
                source_trust="medium_weather_trust",
                bucket_risk="broad_bucket_risk",
                best_probability=0.35,
                runner_up_buckets=[{"bucket": 81, "probability": 0.22}],
            )
        ],
        heat_rows=[{"icao": "KMIA", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P1"
    assert "surface_too_broad_for_confident_bucket" in row["coverage_issues"]


def test_full_audit_separates_weather_archive_date_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("KLAX", brain_verdict="brain_uncertain", source_trust="low_or_watch_weather_trust")],
        weather_rows=[
            {
                "icao": "KLAX",
                "weather_trust_verdict": "insufficient_weather_variables",
                "weather_source": "hourly_archive_date_gap",
            }
        ],
        heat_rows=[{"icao": "KLAX", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert "weather_archive_date_gap_for_explanation" in row["coverage_issues"]
    assert "weather_variables_missing_for_explanation" not in row["coverage_issues"]


def test_full_audit_flags_active_source_block_as_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "FACT",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                heating_path="accelerating",
            )
        ],
        heat_rows=[{"icao": "FACT", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P0"
    assert row["context_state"] == "active"
    assert "active_source_blocks_brain" in row["coverage_issues"]


def test_full_audit_flags_active_weather_disagreement(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("KLAX", brain_verdict="brain_bucket_vision_repair", source_trust="bucket_vision_incomplete")],
        weather_rows=[
            {
                "icao": "KLAX",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "weather_source": "day_state",
            }
        ],
        heat_rows=[{"icao": "KLAX", "heating_path": "building"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P0"
    assert "active_weather_disagrees_with_bucket_reasoning" in row["coverage_issues"]


def test_full_audit_does_not_mark_late_weather_context_active(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("EGLC", brain_verdict="brain_weather_watch", source_trust="medium_weather_trust")],
        weather_rows=[
            {
                "icao": "EGLC",
                "weather_trust_verdict": "late_weather_context_only",
                "weather_source": "day_state",
            }
        ],
        ladder_rows=[{"icao": "EGLC", "source_status": "source_late_context"}],
        heat_rows=[{"icao": "EGLC", "heating_path": "accelerating"}],
    )

    row = payload["rows"][0]
    assert row["severity"] != "P0"
    assert row["context_state"] == "spent_or_repair_tail"
    assert "active_weather_disagrees_with_bucket_reasoning" not in row["coverage_issues"]
