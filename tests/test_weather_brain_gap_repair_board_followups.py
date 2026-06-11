from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_gap_repair_board_fixtures import brain_row, build

def test_gap_repair_truth_wrong_bucket_is_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("ZGSZ")],
        truth_rows=[
            {
                "icao": "ZGSZ",
                "detected_at_utc": "2026-06-04T01:00:00+00:00",
                "audit_verdict": "wrong_bucket",
                "truth_bucket": 31,
                "bucket_error": 3,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert "truth_miss:wrong_bucket" in row["brain_gaps"]
    assert row["primary_repair"] == "open_brain_lesson_and_repair_surface_heating_reason"


def test_gap_repair_pending_truth_is_only_p2_when_no_other_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row("LTAC", confidence=82)],
        truth_rows=[{"icao": "LTAC", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "pending_truth" in row["brain_gaps"]
    assert row["primary_repair"] == "wait_for_truth_before_scoring"


def test_gap_repair_suppresses_surface_broad_for_peak_locked_bucket_hold(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "LTAC",
                brain_verdict="brain_bucket_hold_market_catchup",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_concentrated",
                surface_width=3,
                best_probability=0.58,
                runner_up_buckets=[{"bucket": 29, "probability": 0.259}],
                heating_path="peak_locked",
                source_trust="late_context_only",
                confidence=48,
            )
        ],
        heat_rows=[{"icao": "LTAC", "heating_path": "peak_locked"}],
        truth_rows=[{"icao": "LTAC", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "surface_too_broad" not in row["brain_gaps"]
    assert "pending_truth" in row["brain_gaps"]


def test_gap_repair_late_context_surface_missing_is_not_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "UUEE",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "UUEE",
                "surface_status": "surface_missing",
            }
        ],
        truth_rows=[{"icao": "UUEE", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
        heat_rows=[{"icao": "UUEE", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "late_context_only" in row["brain_gaps"]
    assert "probability_surface_weak" in row["brain_gaps"]


def test_gap_repair_missing_bucket_surface_is_p1_without_active_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KORD",
                brain_verdict="brain_missing_bucket",
                primary_bucket=None,
                runner_up_buckets=[],
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "KORD",
                "surface_status": "surface_missing",
                "action": "repair_probability_surface",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["primary_repair"] == "repair_probability_surface"


def test_gap_repair_late_verify_quote_coverage_is_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "RJTT",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                source_trust="late_context_only",
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "RJTT",
                "surface_status": "surface_ok",
                "action": "verify_quote_coverage",
            }
        ],
        heat_rows=[{"icao": "RJTT", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "bucket_vision_incomplete" in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]


def test_gap_repair_current_market_gap_stays_p0_even_when_late(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "ZBAA",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                source_trust="late_context_only",
                confidence=18,
            )
        ],
        ladder_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "surface_status": "surface_ok",
                "quote_status": "quote_ok",
                "action": "repair_market_bucket_coverage",
                "market_gap_buckets": [25],
            }
        ],
        heat_rows=[{"icao": "ZBAA", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert "bucket_vision_incomplete" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_bucket_surface_or_ladder_coverage"


def test_gap_repair_demotes_current_market_gap_when_bucket_is_visible_in_brain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "ZBAA",
                brain_verdict="brain_late_context",
                primary_bucket=26,
                runner_up_buckets=[{"bucket": 25, "probability": 0.23}, {"bucket": 27, "probability": 0.23}],
                heating_path="peak_locked",
                source_trust="late_context_only",
                confidence=18,
            )
        ],
        ladder_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "surface_status": "surface_ok",
                "quote_status": "quote_ok",
                "action": "repair_market_bucket_coverage",
                "market_gap_buckets": [25],
            }
        ],
        heat_rows=[{"icao": "ZBAA", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "bucket_vision_incomplete" in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]


def test_gap_repair_spent_source_block_is_p1_not_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KMIA",
                brain_verdict="brain_blocked_source",
                heating_path="peak_locked",
                source_trust="source_repair_required",
                confidence=0,
            )
        ],
        heat_rows=[{"icao": "KMIA", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "source_blocks_brain" in row["brain_gaps"]


def test_gap_repair_demotes_core_only_source_block_outside_active_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "RCSS",
                brain_verdict="brain_uncertain",
                core_confidence="core_blocked_source",
                source_trust="low_or_watch_weather_trust",
                confidence=1,
                heating_path="preheat",
            )
        ],
        heat_rows=[{"icao": "RCSS", "heating_path": "preheat"}],
        truth_rows=[{"icao": "RCSS", "detected_at_utc": "2026-06-04T01:00:00+00:00", "audit_verdict": "pending_truth"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "source_blocks_brain" in row["brain_gaps"]


def test_gap_repair_does_not_use_stale_ladder_row_for_current_brain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EGLC",
                local_date="2026-06-04",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        ladder_rows=[
            {
                "icao": "EGLC",
                "local_date": "2026-06-03",
                "surface_status": "surface_ok",
                "action": "repair_market_bucket_coverage",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "bucket_vision_incomplete" not in row["brain_gaps"]


def test_gap_repair_separates_weather_archive_date_gap(tmp_path: Path) -> None:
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
    )

    row = payload["rows"][0]
    assert "weather_archive_date_gap" in row["brain_gaps"]
    assert "weather_variables_incomplete" not in row["brain_gaps"]
    assert "backfill_or_refresh_hourly_weather_archive_for_brain_date" in row["repair_actions"]


def test_gap_repair_demotes_late_weather_archive_date_gap_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "EGLC",
                brain_verdict="brain_late_context",
                heating_path="peak_locked",
                source_trust="late_context_only",
            )
        ],
        weather_rows=[
            {
                "icao": "EGLC",
                "weather_trust_verdict": "insufficient_weather_variables",
                "weather_source": "hourly_archive_date_gap",
            }
        ],
        heat_rows=[{"icao": "EGLC", "heating_path": "peak_locked"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "weather_archive_date_gap" in row["brain_gaps"]
    assert "late_context_only" in row["brain_gaps"]


def test_gap_repair_marks_missing_temperature_trace_before_bucket_judgment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "HKO",
                brain_verdict="brain_uncertain",
                core_confidence="core_confidence_low",
                temperature_core_verdict="blocked_missing_trace",
                heating_path="preheat",
                source_trust="low_or_watch_weather_trust",
                confidence=7,
            )
        ],
        heat_rows=[{"icao": "HKO", "heating_path": "preheat"}],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert "temperature_trace_missing" in row["brain_gaps"]
    assert "restore_temperature_trace_before_bucket_judgment" in row["repair_actions"]
    assert row["primary_repair"] == "restore_temperature_trace_before_bucket_judgment"


def test_gap_repair_demotes_preheat_trace_collection_wait_to_p2(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "KSFO",
                brain_verdict="brain_uncertain",
                core_confidence="core_confidence_low",
                temperature_core_verdict="blocked_missing_trace",
                heating_path="preheat",
                source_trust="low_or_watch_weather_trust",
                confidence=18,
            )
        ],
        weather_rows=[
            {
                "icao": "KSFO",
                "weather_trust_verdict": "weather_warns_against_bucket_chase",
                "weather_impact": "weather_suppresses_heating",
                "weather_impact_score": -4.0,
                "cloud_signal": "cloud_suppression",
                "moisture_signal": "humid_heating_suppression",
                "precip_signal": "precip_heating_block",
            }
        ],
        heat_rows=[
            {
                "icao": "KSFO",
                "heating_path": "preheat",
                "blockers": ["missing_temperature_trace", "warm_rate_below_required:0.000<0.077"],
                "hours_to_peak": 13.0,
                "current_temp_c": 15.0,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert "preheat_temperature_trace_wait" in row["brain_gaps"]
    assert "temperature_trace_missing" not in row["brain_gaps"]
    assert row["primary_repair"] == "collect_preheat_temperature_trace_before_scoring"


def test_gap_repair_drops_source_block_after_clearance(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "FACT",
                brain_verdict="brain_blocked_source",
                heating_path="peak_locked",
                source_trust="source_repair_required",
                confidence=0,
            )
        ],
        heat_rows=[{"icao": "FACT", "heating_path": "peak_locked"}],
        clearance_rows=[{"icao": "FACT", "clearance_verdict": "clear_to_watch"}],
    )

    row = payload["rows"][0]
    assert row["source_trust"] == "source_clearance_synced"
    assert "source_blocks_brain" not in row["brain_gaps"]
    assert row["source_clearance_verdict"] == "clear_to_watch"


def test_gap_repair_does_not_drop_source_block_when_current_ladder_requires_evidence(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "RPLL",
                brain_verdict="brain_uncertain",
                core_confidence="core_blocked_source",
                source_trust="low_or_watch_weather_trust",
                confidence=0,
            )
        ],
        ladder_rows=[
            {
                "icao": "RPLL",
                "action": "collect_source_evidence",
                "source_status": "source_evidence_watch",
            }
        ],
        clearance_rows=[{"icao": "RPLL", "clearance_verdict": "clear_to_watch"}],
    )

    row = payload["rows"][0]
    assert row["source_clearance_verdict"] == "clear_to_watch"
    assert "source_blocks_brain" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_or_clear_source_before_model_judgment"


def test_gap_repair_keeps_core_blocked_source_ahead_of_weather_weighting(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[
            brain_row(
                "MMMX",
                brain_verdict="brain_uncertain",
                core_confidence="core_blocked_source",
                source_trust="low_or_watch_weather_trust",
                confidence=0,
            )
        ],
        weather_rows=[
            {
                "icao": "MMMX",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.5,
                "cloud_signal": "cloud_suppression",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["core_confidence"] == "core_blocked_source"
    assert "source_blocks_brain" in row["brain_gaps"]
    assert "weather_variables_disagree_with_heating" in row["brain_gaps"]
    assert row["primary_repair"] == "repair_or_clear_source_before_model_judgment"
