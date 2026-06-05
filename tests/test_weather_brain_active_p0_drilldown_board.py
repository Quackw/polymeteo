import json
from pathlib import Path

from scripts import weather_brain_active_p0_drilldown_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path) -> dict:
    brain = tmp_path / "brain.json"
    gap = tmp_path / "gap.json"
    full = tmp_path / "full.json"
    ladder = tmp_path / "ladder.json"
    weather = tmp_path / "weather.json"
    heating = tmp_path / "heating.json"
    probability = tmp_path / "probability.json"
    core = tmp_path / "core.json"
    source_worklist = tmp_path / "source_worklist.json"
    source_progress = tmp_path / "source_progress.json"
    source_clearance = tmp_path / "source_clearance.json"
    write_json(
        brain,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles",
                    "local_date": "2026-06-04",
                    "brain_verdict": "brain_bucket_vision_repair",
                    "primary_bucket": 73,
                    "best_probability": 0.355,
                    "runner_up_buckets": [{"bucket": 72, "probability": 0.244}],
                    "source_trust": "bucket_vision_incomplete",
                    "why_this_bucket": "primary=73",
                },
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "local_date": "2026-06-04",
                    "brain_verdict": "brain_blocked_source",
                    "primary_bucket": 17,
                    "best_probability": 0.341,
                    "runner_up_buckets": [{"bucket": 18, "probability": 0.276}],
                    "source_trust": "source_repair_required",
                },
            ]
        },
    )
    write_json(
        gap,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "priority": "P0",
                    "brain_gaps": ["bucket_vision_incomplete", "weather_variables_disagree_with_heating"],
                    "repair_actions": ["repair_bucket_surface_or_ladder_coverage"],
                    "runner_gap": 0.112,
                },
                {
                    "icao": "FACT",
                    "priority": "P0",
                    "brain_gaps": ["source_blocks_brain", "runner_up_too_close"],
                    "repair_actions": ["repair_or_clear_source_before_model_judgment"],
                    "runner_gap": 0.065,
                },
            ]
        },
    )
    write_json(
        full,
        {
            "summary": {"active_p0_icaos": ["FACT", "KLAX"], "p1_icaos": []},
            "rows": [
                {
                    "icao": "KLAX",
                    "severity": "P0",
                    "coverage_issues": ["active_bucket_vision_gap", "active_weather_disagrees_with_bucket_reasoning"],
                    "repair_actions": ["reconcile_weather_variables_with_heating_path_before_bucket_claim"],
                    "runner_gap": 0.112,
                },
                {
                    "icao": "FACT",
                    "severity": "P0",
                    "coverage_issues": ["active_source_blocks_brain", "runner_up_too_close_for_single_bucket_claim"],
                    "repair_actions": ["repair_or_clear_source_before_model_judgment"],
                    "runner_gap": 0.065,
                },
            ],
        },
    )
    write_json(
        ladder,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "local_date": "2026-06-04",
                    "action": "repair_partial_quote_coverage",
                    "quote_status": "quote_partial",
                    "missing_quote_buckets": [73],
                },
                {"icao": "FACT", "local_date": "2026-06-04", "action": "collect_clean_samples", "quote_status": "quote_ok", "source_status": "source_clean_sample_collection"},
            ]
        },
    )
    write_json(
        weather,
        {
            "rows": [
                {"icao": "KLAX", "weather_trust_verdict": "weather_warns_against_bucket_chase", "weather_impact_score": -2.25},
                {"icao": "FACT", "weather_trust_verdict": "weather_context_watch", "weather_impact_score": 0.5},
            ]
        },
    )
    write_json(
        heating,
        {
            "rows": [
                {"icao": "KLAX", "local_date": "2026-06-03", "heating_path": "peak_locked"},
                {"icao": "KLAX", "local_date": "2026-06-04", "heating_path": "building"},
                {"icao": "FACT", "local_date": "2026-06-03", "heating_path": "peak_locked"},
                {"icao": "FACT", "local_date": "2026-06-04", "heating_path": "accelerating"},
            ]
        },
    )
    write_json(probability, {"rows": []})
    write_json(
        core,
        {
            "rows": [
                {"icao": "KLAX", "local_date": "2026-06-04", "source_grade": "D"},
                {"icao": "FACT", "local_date": "2026-06-03", "source_grade": "D"},
                {"icao": "FACT", "local_date": "2026-06-04", "source_grade": "C"},
            ]
        },
    )
    write_json(source_worklist, {"rows": []})
    write_json(source_progress, {"rows": []})
    write_json(source_clearance, {"rows": []})
    return board.build_payload(
        brain_json=brain,
        gap_json=gap,
        full_json=full,
        ladder_json=ladder,
        weather_json=weather,
        heating_json=heating,
        probability_json=probability,
        core_json=core,
        source_worklist_json=source_worklist,
        source_progress_json=source_progress,
        source_clearance_json=source_clearance,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def test_active_p0_drilldown_classifies_klax_and_fact(tmp_path: Path) -> None:
    payload = build(tmp_path)
    by_icao = {row["icao"]: row for row in payload["rows"]}

    assert payload["summary"]["active_p0_icaos"] == ["KLAX", "FACT"] or set(payload["summary"]["active_p0_icaos"]) == {"KLAX", "FACT"}
    assert by_icao["KLAX"]["diagnostic_lane"] == "bucket_vision_gap"
    assert by_icao["KLAX"]["next_repair"] == "repair_primary_quote_coverage"
    assert "глаза" in by_icao["KLAX"]["head_impact"]
    assert by_icao["FACT"]["diagnostic_lane"] == "source_blocks_brain"
    assert "источник" in by_icao["FACT"]["head_impact"]
    assert by_icao["FACT"]["source_grade"] == "C"
    assert by_icao["FACT"]["heating_path"] == "accelerating"
    assert by_icao["FACT"]["source_repair_registered"] is False
    assert by_icao["FACT"]["next_repair"] == "register_active_source_block_in_source_repair_worklist"
    assert by_icao["FACT"]["runner_gap"] == 0.065


def test_active_p0_drilldown_ignores_full_audit_target_when_gap_repair_is_p2(tmp_path: Path) -> None:
    build(tmp_path)
    gap = tmp_path / "gap.json"
    write_json(
        gap,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "priority": "P2",
                    "brain_gaps": ["pending_truth"],
                    "repair_actions": ["wait_for_truth_before_scoring"],
                },
                {
                    "icao": "FACT",
                    "priority": "P0",
                    "brain_gaps": ["source_blocks_brain"],
                    "repair_actions": ["repair_or_clear_source_before_model_judgment"],
                },
            ]
        },
    )

    payload = board.build_payload(
        brain_json=tmp_path / "brain.json",
        gap_json=gap,
        full_json=tmp_path / "full.json",
        ladder_json=tmp_path / "ladder.json",
        weather_json=tmp_path / "weather.json",
        heating_json=tmp_path / "heating.json",
        probability_json=tmp_path / "probability.json",
        core_json=tmp_path / "core.json",
        source_worklist_json=tmp_path / "source_worklist.json",
        source_progress_json=tmp_path / "source_progress.json",
        source_clearance_json=tmp_path / "source_clearance.json",
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

    assert [row["icao"] for row in payload["rows"]] == ["FACT"]
    assert payload["summary"]["active_p0_icaos"] == ["FACT"]


def test_active_p0_drilldown_uses_source_clearance_as_registered_repair(tmp_path: Path) -> None:
    payload = build(tmp_path)
    source_clearance = tmp_path / "source_clearance.json"
    write_json(
        source_clearance,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "clearance_verdict": "clear_to_watch",
                    "repair_status": "cleared_persisted",
                }
            ]
        },
    )

    payload = board.build_payload(
        brain_json=tmp_path / "brain.json",
        gap_json=tmp_path / "gap.json",
        full_json=tmp_path / "full.json",
        ladder_json=tmp_path / "ladder.json",
        weather_json=tmp_path / "weather.json",
        heating_json=tmp_path / "heating.json",
        probability_json=tmp_path / "probability.json",
        core_json=tmp_path / "core.json",
        source_worklist_json=tmp_path / "source_worklist.json",
        source_progress_json=tmp_path / "source_progress.json",
        source_clearance_json=source_clearance,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )
    fact = {row["icao"]: row for row in payload["rows"]}["FACT"]

    assert fact["source_repair_registered"] is True
    assert fact["source_clearance_verdict"] == "clear_to_watch"
    assert fact["next_repair"] == "sync_brain_source_trust_with_clearance_review"


def test_active_p0_drilldown_prioritizes_hold_repair_source_block(tmp_path: Path) -> None:
    build(tmp_path)
    source_clearance = tmp_path / "source_clearance.json"
    write_json(
        source_clearance,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "clearance_verdict": "hold_repair",
                    "repair_status": "still_blocked",
                }
            ]
        },
    )

    payload = board.build_payload(
        brain_json=tmp_path / "brain.json",
        gap_json=tmp_path / "gap.json",
        full_json=tmp_path / "full.json",
        ladder_json=tmp_path / "ladder.json",
        weather_json=tmp_path / "weather.json",
        heating_json=tmp_path / "heating.json",
        probability_json=tmp_path / "probability.json",
        core_json=tmp_path / "core.json",
        source_worklist_json=tmp_path / "source_worklist.json",
        source_progress_json=tmp_path / "source_progress.json",
        source_clearance_json=source_clearance,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )
    fact = {row["icao"]: row for row in payload["rows"]}["FACT"]

    assert fact["source_clearance_verdict"] == "hold_repair"
    assert fact["next_repair"] == "repair_or_clear_source_before_model_judgment"
