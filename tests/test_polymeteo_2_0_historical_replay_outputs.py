from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_2_0_historical_replay_outputs import (
    fmt_pct,
    fmt_temp,
    write_csv,
    write_json,
    write_markdown,
    write_runs_jsonl,
)


def sample_row(**overrides):
    row = {
        "icao": "EPWA",
        "city": "Warsaw",
        "local_date": "2026-05-08",
        "truth_finality": "confirmed",
        "truth_max_c": 12.0,
        "truth_bucket_c": 12,
        "truth_peak_timestamp_utc": "2026-05-08T08:00:00+00:00",
        "truth_peak_local_time": "10:00",
        "truth_peak_day_state": "STALLING",
        "truth_peak_observed_max_c": 12.0,
        "truth_peak_current_temp_c": 11.0,
        "truth_peak_source": "truth_threshold",
        "observed_max_seen_c": 12.0,
        "latest_day_state": "PEAK_LOCKED",
        "latest_boundary_risk": "high",
        "latest_source_divergence_status": "",
        "latest_market_leader": "12C 90%",
        "leader_switch_count": 1,
        "final_bucket_seen_as_leader": True,
        "has_herbie": True,
        "herbie_cycle_utc": "2026-05-08T06:00:00+00:00",
        "herbie_forecast_tmax_c": 13.0,
        "herbie_best_bucket_c": 13,
        "herbie_best_probability": 0.42,
        "herbie_probability_assigned_to_truth": 0.2,
        "herbie_bucket_error": 1,
        "herbie_abs_bucket_error": 1,
        "herbie_tmax_error_c": 1.0,
        "case_class": "herbie_near",
        "lesson_count": 1,
        "lesson_ids": "WARSAW_TEST_CASE",
        "market_leader_path": "14C 50% -> 12C 90%",
        "temperature_path": "10:00 11C/12C max -> 17:00 10C/12C max",
        "herbie_probability_summary": "12C 20% / 13C 42%",
    }
    row.update(overrides)
    return row


def sample_summary():
    return {
        "rows": 1,
        "with_herbie": 1,
        "scored": 1,
        "confirmed_scored": 1,
        "exact_hit_rate_confirmed": 0.0,
        "within_one_rate_confirmed": 1.0,
        "provisional_with_herbie": 0,
        "pending_with_herbie": 0,
        "mean_abs_bucket_error_confirmed": 1.0,
        "mean_tmax_error_c_confirmed": 1.0,
        "by_city": [
            {
                "city": "Warsaw",
                "icao": "EPWA",
                "rows": 1,
                "with_herbie": 1,
                "scored": 1,
                "exact_hit_rate": 0.0,
                "within_one_rate": 1.0,
                "too_warm": 1,
                "too_cold": 0,
                "pending_truth": 0,
            }
        ],
    }


def test_formatters_handle_null_and_scale():
    assert fmt_temp(None) == "n/a"
    assert fmt_temp(12.0) == "12C"
    assert fmt_pct(0.42) == "42%"


def test_write_json_and_runs_jsonl_create_shadow_payloads(tmp_path: Path):
    json_path = tmp_path / "out.json"
    runs_path = tmp_path / "runs.jsonl"
    source_paths = {"snapshot_dir": "snapshots"}
    write_json(json_path, [sample_row()], sample_summary(), source_paths)
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["mode"] == "shadow_only"
    assert payload["summary"]["rows"] == 1
    write_runs_jsonl(runs_path, sample_summary(), source_paths)
    run_payload = json.loads(runs_path.read_text(encoding="utf-8").strip())
    assert run_payload["mode"] == "shadow_only"
    assert run_payload["source_paths"]["snapshot_dir"] == "snapshots"


def test_write_csv_and_markdown_emit_expected_surfaces(tmp_path: Path):
    csv_path = tmp_path / "out.csv"
    md_path = tmp_path / "out.md"
    row = sample_row()
    summary = sample_summary()
    source_paths = {"snapshot_dir": "snapshots", "herbie_jsonl": "herbie.jsonl"}
    write_csv(csv_path, [row])
    csv_text = csv_path.read_text(encoding="utf-8")
    assert "icao,city,local_date" in csv_text
    assert "EPWA,Warsaw,2026-05-08" in csv_text
    write_markdown(md_path, [row], summary, source_paths)
    md_text = md_path.read_text(encoding="utf-8")
    assert "# Polymeteo 2.0 Historical Replay" in md_text
    assert "Largest Herbie Misses" in md_text
    assert "WARSAW_TEST_CASE" in md_text
