from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_2_0_historical_replay import run_historical_replay


def write_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_historical_replay_joins_snapshots_herbie_and_lessons(tmp_path: Path):
    snapshot_dir = tmp_path / "snapshots"
    write_jsonl(
        snapshot_dir / "2026-05-08.jsonl",
        [
            {
                "timestamp_utc": "2026-05-08T08:00:00+00:00",
                "local_date": "2026-05-08",
                "local_time": "10:00",
                "icao": "EPWA",
                "city": "Warsaw",
                "metar": {"temp": 11.0, "raw_temp": 11.0},
                "observed": {"day_max": 12.0},
                "market": {"odds": {"12": 0.2, "13": 0.3, "14": 0.5}},
                "signals": {"day_state": "STALLING", "boundary_risk_status": "high"},
            },
            {
                "timestamp_utc": "2026-05-08T15:00:00+00:00",
                "local_date": "2026-05-08",
                "local_time": "17:00",
                "icao": "EPWA",
                "city": "Warsaw",
                "metar": {"temp": 10.0, "raw_temp": 10.0},
                "observed": {
                    "day_max": 12.0,
                    "temperature_truth_max": 12.0,
                    "temperature_truth_status": "market_confirmed",
                    "temperature_truth_contract_status": "market_confirmed",
                },
                "market": {"odds": {"12": 0.9, "13": 0.1}},
                "signals": {"day_state": "PEAK_LOCKED", "boundary_risk_status": "high"},
            },
        ],
    )
    herbie_jsonl = tmp_path / "herbie.jsonl"
    write_jsonl(
        herbie_jsonl,
        [
            {
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
                "icao": "EPWA",
                "city": "Warsaw",
                "local_date": "2026-05-08",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "forecast_tmax_c": 13.0,
                "best_bucket_c": 13,
                "best_probability": 0.42,
                "probabilities": {"12": 0.2, "13": 0.42},
                "probability_summary": "12C 20% / 13C 42%",
                "source_bucket_votes": {"13": 1.0},
            }
        ],
    )
    casebook_json = tmp_path / "casebook.json"
    casebook_json.write_text(
        json.dumps(
            [
                {
                    "date": "2026-05-08",
                    "station_icao": "EPWA",
                    "lesson_id": "WARSAW_TEST_CASE",
                }
            ]
        ),
        encoding="utf-8",
    )

    result = run_historical_replay(
        snapshot_dir=snapshot_dir,
        herbie_jsonl=herbie_jsonl,
        casebook_json=casebook_json,
        json_path=tmp_path / "out.json",
        csv_path=tmp_path / "out.csv",
        md_path=tmp_path / "out.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    assert result["status"] == "ok"
    payload = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["with_herbie"] == 1
    row = payload["rows"][0]
    assert row["truth_bucket_c"] == 12
    assert row["truth_peak_timestamp_utc"] == "2026-05-08T08:00:00+00:00"
    assert row["truth_peak_local_time"] == "10:00"
    assert row["truth_peak_source"] == "truth_threshold"
    assert row["herbie_best_bucket_c"] == 13
    assert row["herbie_bucket_error"] == 1
    assert row["case_class"] == "herbie_near"
    assert row["lesson_ids"] == "WARSAW_TEST_CASE"
    assert "14" in row["market_leader_path"]
    assert "12" in row["market_leader_path"]


def test_historical_replay_handles_missing_herbie(tmp_path: Path):
    snapshot_dir = tmp_path / "snapshots"
    write_jsonl(
        snapshot_dir / "2026-05-08.jsonl",
        [
            {
                "timestamp_utc": "2026-05-08T10:00:00+00:00",
                "local_date": "2026-05-08",
                "local_time": "12:00",
                "icao": "EGLC",
                "city": "London",
                "metar": {"temp": 18.0},
                "observed": {"day_max": 18.0, "temperature_truth_max": 18.0},
                "market": {},
            }
        ],
    )
    result = run_historical_replay(
        snapshot_dir=snapshot_dir,
        herbie_jsonl=tmp_path / "missing.jsonl",
        casebook_json=tmp_path / "missing.json",
        json_path=tmp_path / "out.json",
        csv_path=tmp_path / "out.csv",
        md_path=tmp_path / "out.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )
    payload = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert result["row_count"] == 1
    assert payload["summary"]["with_herbie"] == 0
    assert payload["rows"][0]["case_class"] == "no_herbie_yet"
