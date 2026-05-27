from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_2_0_herbie_trust_table import run_trust_table


def test_herbie_trust_table_builds_city_bias_and_correction(tmp_path: Path):
    replay_json = tmp_path / "replay.json"
    replay_json.write_text(
        json.dumps(
            {
                "summary": {"rows": 3, "with_herbie": 3, "confirmed_scored": 3},
                "rows": [
                    {
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "local_date": "2026-05-01",
                        "has_herbie": True,
                        "truth_finality": "confirmed",
                        "herbie_cycle_utc": "2026-05-01T00:00:00+00:00",
                        "truth_peak_timestamp_utc": "2026-05-01T10:00:00+00:00",
                        "latest_day_state": "PEAK_LOCKED",
                        "herbie_tmax_error_c": -2.0,
                        "herbie_bucket_error": -2,
                    },
                    {
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "local_date": "2026-05-02",
                        "has_herbie": True,
                        "truth_finality": "confirmed",
                        "herbie_cycle_utc": "2026-05-02T00:00:00+00:00",
                        "truth_peak_timestamp_utc": "2026-05-02T11:00:00+00:00",
                        "latest_day_state": "PEAK_LOCKED",
                        "herbie_tmax_error_c": -1.0,
                        "herbie_bucket_error": -1,
                    },
                    {
                        "icao": "LTFM",
                        "city": "Istanbul",
                        "local_date": "2026-05-03",
                        "has_herbie": True,
                        "truth_finality": "confirmed",
                        "herbie_cycle_utc": "2026-05-03T00:00:00+00:00",
                        "truth_peak_timestamp_utc": "2026-05-03T12:00:00+00:00",
                        "latest_day_state": "PEAK_LOCKED",
                        "herbie_tmax_error_c": -3.0,
                        "herbie_bucket_error": -3,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = run_trust_table(
        replay_json=replay_json,
        json_path=tmp_path / "trust.json",
        csv_path=tmp_path / "trust.csv",
        md_path=tmp_path / "trust.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    assert result["status"] == "ok"
    payload = json.loads((tmp_path / "trust.json").read_text(encoding="utf-8"))
    city_rows = [
        row
        for row in payload["trust_table"]
        if row["city_id"] == "LTFM" and row["window_type"] == "all_cycles" and row["regime"] == "all_regimes"
    ]
    assert len(city_rows) == 1
    row = city_rows[0]
    assert row["sample_size"] == 3
    assert row["mean_bias_c"] == -2.0
    assert row["herbie_bias_direction"] == "under"
    assert row["trust_level"] == "low"
    assert row["main_issue"] == "too_few_confirmed_facts"
    assert row["constant_correction_c"] == 2.0
    assert row["recommended_weight"] == 0.1
    assert "холодит" in row["comments"]

    rules = payload["bias_correction_rules"]
    assert any(rule["city_id"] == "LTFM" and rule["params"]["offset_c"] == 2.0 for rule in rules)
    assert "Istanbul" in (tmp_path / "trust.md").read_text(encoding="utf-8")

    detail_rows = [
        row
        for row in payload["trust_table"]
        if row["city_id"] == "LTFM" and row["window_type"] == "T_minus_12h" and row["regime"] == "past_peak"
    ]
    assert len(detail_rows) == 1
    assert detail_rows[0]["sample_size"] == 3


def test_herbie_trust_table_ignores_unconfirmed_rows(tmp_path: Path):
    replay_json = tmp_path / "replay.json"
    replay_json.write_text(
        json.dumps(
            {
                "summary": {"rows": 2, "with_herbie": 2, "confirmed_scored": 0},
                "rows": [
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "has_herbie": True,
                        "truth_finality": "pending",
                        "herbie_tmax_error_c": 5.0,
                        "herbie_bucket_error": 5,
                    },
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "has_herbie": False,
                        "truth_finality": "confirmed",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    run_trust_table(
        replay_json=replay_json,
        json_path=tmp_path / "trust.json",
        csv_path=tmp_path / "trust.csv",
        md_path=tmp_path / "trust.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )
    payload = json.loads((tmp_path / "trust.json").read_text(encoding="utf-8"))
    assert payload["trust_table"] == []
    assert payload["summary"]["trust_rows"] == 0


def test_herbie_trust_table_can_use_t_window_scoreboard(tmp_path: Path):
    replay_json = tmp_path / "unused_replay.json"
    replay_json.write_text(json.dumps({"summary": {"rows": 0}, "rows": []}), encoding="utf-8")
    t_window_json = tmp_path / "t_window.json"
    t_window_json.write_text(
        json.dumps(
            {
                "summary": {"rows": 3, "confirmed_rows": 3},
                "rows": [
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-01",
                        "cycle_utc": "2026-05-01T00:00:00+00:00",
                        "window_type": "T_minus_12h",
                        "regime": "capped_or_stalling",
                        "truth_finality": "confirmed",
                        "truth_peak_timestamp_utc": "2026-05-01T13:00:00+00:00",
                        "tmax_error_c": -1.0,
                        "bucket_error": -1,
                    },
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-02",
                        "cycle_utc": "2026-05-02T00:00:00+00:00",
                        "window_type": "T_minus_12h",
                        "regime": "capped_or_stalling",
                        "truth_finality": "confirmed",
                        "truth_peak_timestamp_utc": "2026-05-02T13:00:00+00:00",
                        "tmax_error_c": -2.0,
                        "bucket_error": -2,
                    },
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-03",
                        "cycle_utc": "2026-05-03T06:00:00+00:00",
                        "window_type": "T_minus_6h",
                        "regime": "past_peak",
                        "truth_finality": "confirmed",
                        "truth_peak_timestamp_utc": "2026-05-03T13:00:00+00:00",
                        "tmax_error_c": 0.0,
                        "bucket_error": 0,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    run_trust_table(
        replay_json=replay_json,
        t_window_json=t_window_json,
        json_path=tmp_path / "trust.json",
        csv_path=tmp_path / "trust.csv",
        md_path=tmp_path / "trust.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    payload = json.loads((tmp_path / "trust.json").read_text(encoding="utf-8"))
    assert payload["source_kind"] == "t_window_scoreboard"
    assert payload["summary"]["replay_confirmed_scored"] == 3
    assert any(
        row["city_id"] == "EHAM"
        and row["window_type"] == "T_minus_12h"
        and row["regime"] == "capped_or_stalling"
        and row["sample_size"] == 2
        for row in payload["trust_table"]
    )
    city_rows = [
        row
        for row in payload["trust_table"]
        if row["city_id"] == "EHAM" and row["window_type"] == "all_cycles"
    ]
    assert len(city_rows) == 1
    assert city_rows[0]["sample_size"] == 3
