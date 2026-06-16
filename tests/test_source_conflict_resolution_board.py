from __future__ import annotations

import json
from pathlib import Path

from scripts.source_conflict_resolution_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_source_conflict_resolution_board_normalizes_gate_and_roles(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "source_grade": "B",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "source_flags": "nowcast_conflict|forecast_stale",
                    "actual_bucket": "29",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "28|29|30",
                    "topology_status": "quote_rows_present",
                    "preview_verdict": "block_preview",
                    "next_action": "review source and scan coverage before promotion"
                },
                {
                    "icao": "KORD",
                    "city": "Chicago",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "source_flags": "nowcast_conflict|wu_metar_divergence",
                    "actual_bucket": "75",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "74|75|76",
                    "topology_status": "quote_rows_present",
                    "preview_verdict": "block_preview",
                    "next_action": "keep live blocked until source/nowcast conflict clears"
                },
            ]
        },
    )

    payload = build_payload(source_response_json=source, generated_at_utc="2026-06-05T12:00:00+00:00")
    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["CYYZ"]["conflict_class"] == "advisory_nowcast_conflict"
    assert by_icao["CYYZ"]["brain_gate_recommendation"] == "advisory_watch"
    assert by_icao["CYYZ"]["effective_brain_grade"] == "B"
    assert by_icao["KORD"]["conflict_class"] == "hard_source_conflict"
    assert by_icao["KORD"]["brain_gate_recommendation"] == "source_repair_required"
    assert by_icao["KORD"]["effective_brain_grade"] == "D"
    assert payload["summary"]["by_brain_gate_recommendation"]["source_repair_required"] == 1


def test_source_conflict_resolution_board_prefers_precomputed_source_audit_fields(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "source_conflict_class": "late_context_conflict_watch",
                    "effective_brain_grade": "B",
                    "brain_gate_recommendation": "advisory_watch",
                    "brain_gate_confidence_cap": 48,
                    "brain_gate_reason": "late_context_conflict_watch",
                }
            ]
        },
    )

    payload = build_payload(source_response_json=source, generated_at_utc="2026-06-06T12:00:00+00:00")
    row = payload["rows"][0]
    assert row["conflict_class"] == "late_context_conflict_watch"
    assert row["effective_brain_grade"] == "B"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["brain_gate_reason"] == "late_context_conflict_watch"


def test_source_conflict_resolution_board_downgrades_review_ready_drilldown_without_lane_exposure(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    drilldown = tmp_path / "drilldown.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "city": "Sao Paulo",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "effective_brain_grade": "D",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_confidence_cap": 20,
                    "brain_gate_reason": "effective_grade_hard_block",
                }
            ]
        },
    )
    write_json(
        drilldown,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "active_lane_exposure": False,
                    "resolution_class": "source_preference_review_ready",
                    "root_cause": "taf_conflict",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        source_reliability_json=drilldown,
        generated_at_utc="2026-06-12T14:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["conflict_class"] == "advisory_taf_mapping_conflict"
    assert row["effective_brain_grade"] == "C"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["brain_gate_confidence_cap"] == 58
    assert row["brain_gate_reason"] == "source_preference_review_ready"


def test_source_conflict_resolution_board_downgrades_local_hotspot_review_ready_without_lane_exposure(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    drilldown = tmp_path / "drilldown.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "effective_brain_grade": "D",
                    "brain_gate_recommendation": "source_repair_required",
                    "brain_gate_confidence_cap": 20,
                    "brain_gate_reason": "effective_grade_hard_block",
                }
            ]
        },
    )
    write_json(
        drilldown,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "active_lane_exposure": False,
                    "resolution_class": "source_preference_review_ready",
                    "root_cause": "pws_metar_local_hotspot_conflict",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        source_reliability_json=drilldown,
        generated_at_utc="2026-06-16T14:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["conflict_class"] == "candidate_for_advisory_downgrade"
    assert row["effective_brain_grade"] == "C"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["brain_gate_confidence_cap"] == 58
    assert row["brain_gate_reason"] == "source_preference_review_ready"


def test_source_conflict_resolution_board_preserves_drilldown_bucket_context(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    drilldown = tmp_path / "drilldown.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_grade": "D",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                    "source_conflict_class": "hard_source_conflict",
                    "actual_bucket": "57",
                    "actual_bucket_scanned": True,
                }
            ]
        },
    )
    write_json(
        drilldown,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "actual_bucket": "70",
                    "actual_bucket_c": 21.11,
                    "actual_bucket_unit": "F",
                    "actual_bucket_scanned": True,
                    "day_max_c": 14.0,
                    "day_max_time_local": "00:02",
                    "metar_observed_temp_c": 14.5,
                    "freshest_age_min": 4.0,
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        source_reliability_json=drilldown,
        generated_at_utc="2026-06-15T07:30:00+00:00",
    )

    row = payload["rows"][0]
    assert row["actual_bucket"] == "70"
    assert row["actual_bucket_c"] == 21.11
    assert row["actual_bucket_unit"] == "F"
    assert row["day_max_c"] == 14.0
    assert row["metar_observed_temp_c"] == 14.5
