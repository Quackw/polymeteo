from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_2_0_herbie_t_window_scoreboard import run_t_window_scoreboard


def write_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def test_t_window_scoreboard_preserves_multiple_cycles(tmp_path: Path):
    snapshot_dir = tmp_path / "snapshots"
    write_jsonl(
        snapshot_dir / "2026-05-01.jsonl",
        [
            {
                "timestamp_utc": "2026-05-01T10:00:00+00:00",
                "local_date": "2026-05-01",
                "local_time": "13:00",
                "icao": "LTFM",
                "city": "Istanbul",
                "metar": {"temp": 22.0},
                "observed": {"day_max": 22.0},
                "signals": {"day_state": "PEAK_LOCKED", "boundary_risk_status": "low"},
            },
            {
                "timestamp_utc": "2026-05-01T16:00:00+00:00",
                "local_date": "2026-05-01",
                "local_time": "19:00",
                "icao": "LTFM",
                "city": "Istanbul",
                "metar": {"temp": 18.0},
                "observed": {
                    "day_max": 22.0,
                    "temperature_truth_max": 22.0,
                    "temperature_truth_status": "direct_observation",
                    "temperature_truth_contract_status": "market_confirmed",
                },
                "signals": {"day_state": "PEAK_LOCKED", "boundary_risk_status": "low"},
            },
        ],
    )
    herbie_jsonl = tmp_path / "herbie.jsonl"
    write_jsonl(
        herbie_jsonl,
        [
            {
                "phase": "ensemble_tmax_summary",
                "generated_at_utc": "2026-05-01T00:10:00+00:00",
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-05-01",
                "cycle_utc": "2026-05-01T00:00:00+00:00",
                "model_id": "gfs_pgrb2_0p25",
                "member_count": 1,
                "tmax_p50_c": 21.8,
                "top_bucket": "22",
                "bucket_probabilities": {"22": 1.0},
            },
            {
                "phase": "ensemble_tmax_summary",
                "generated_at_utc": "2026-05-01T06:10:00+00:00",
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-05-01",
                "cycle_utc": "2026-05-01T06:00:00+00:00",
                "model_id": "gfs_pgrb2_0p25",
                "member_count": 1,
                "tmax_p50_c": 20.1,
                "top_bucket": "20",
                "bucket_probabilities": {"20": 1.0},
            },
        ],
    )

    result = run_t_window_scoreboard(
        herbie_jsonl=herbie_jsonl,
        snapshot_dir=snapshot_dir,
        json_path=tmp_path / "score.json",
        csv_path=tmp_path / "score.csv",
        md_path=tmp_path / "score.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    assert result["status"] == "ok"
    assert result["rows"] == 2
    assert result["confirmed_rows"] == 2

    payload = json.loads((tmp_path / "score.json").read_text(encoding="utf-8"))
    rows_by_cycle = {row["cycle_utc"]: row for row in payload["rows"]}
    assert rows_by_cycle["2026-05-01T00:00:00+00:00"]["window_type"] == "T_minus_12h"
    assert rows_by_cycle["2026-05-01T00:00:00+00:00"]["case_class"] == "exact"
    assert rows_by_cycle["2026-05-01T06:00:00+00:00"]["window_type"] == "T_minus_6h"
    assert rows_by_cycle["2026-05-01T06:00:00+00:00"]["case_class"] == "too_cold"
    assert payload["summary"]["confirmed_rows"] == 2
    assert "T-Window" in (tmp_path / "score.md").read_text(encoding="utf-8")


def test_t_window_scoreboard_dedupes_by_cycle_and_model(tmp_path: Path):
    snapshot_dir = tmp_path / "snapshots"
    write_jsonl(snapshot_dir / "2026-05-01.jsonl", [])
    herbie_jsonl = tmp_path / "herbie.jsonl"
    write_jsonl(
        herbie_jsonl,
        [
            {
                "phase": "ensemble_tmax_summary",
                "generated_at_utc": "2026-05-01T00:10:00+00:00",
                "icao": "LTFM",
                "local_date": "2026-05-01",
                "cycle_utc": "2026-05-01T00:00:00+00:00",
                "model_id": "gfs_pgrb2_0p25",
                "tmax_p50_c": 19.0,
            },
            {
                "phase": "ensemble_tmax_summary",
                "generated_at_utc": "2026-05-01T00:20:00+00:00",
                "icao": "LTFM",
                "local_date": "2026-05-01",
                "cycle_utc": "2026-05-01T00:00:00+00:00",
                "model_id": "gfs_pgrb2_0p25",
                "tmax_p50_c": 20.0,
            },
        ],
    )

    run_t_window_scoreboard(
        herbie_jsonl=herbie_jsonl,
        snapshot_dir=snapshot_dir,
        json_path=tmp_path / "score.json",
        csv_path=tmp_path / "score.csv",
        md_path=tmp_path / "score.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    payload = json.loads((tmp_path / "score.json").read_text(encoding="utf-8"))
    assert len(payload["rows"]) == 1
    assert payload["rows"][0]["forecast_tmax_c"] == 20.0


def test_t_window_scoreboard_uses_finalized_closeout_audit(tmp_path: Path):
    snapshot_dir = tmp_path / "snapshots"
    write_jsonl(
        snapshot_dir / "2026-05-09.jsonl",
        [
            {
                "timestamp_utc": "2026-05-09T22:00:00+00:00",
                "local_date": "2026-05-09",
                "local_time": "23:00",
                "icao": "EHAM",
                "city": "Amsterdam",
                "metar": {"temp": 16.0},
                "observed": {"day_max": 18.0, "temperature_truth_status": "proxy_only_open_day"},
                "signals": {"day_state": "PEAK_LOCKED", "boundary_risk_status": "low"},
            }
        ],
    )
    herbie_jsonl = tmp_path / "herbie.jsonl"
    write_jsonl(
        herbie_jsonl,
        [
            {
                "phase": "ensemble_tmax_summary",
                "generated_at_utc": "2026-05-09T00:10:00+00:00",
                "icao": "EHAM",
                "city": "Amsterdam",
                "local_date": "2026-05-09",
                "cycle_utc": "2026-05-09T00:00:00+00:00",
                "model_id": "gfs_pgrb2_0p25",
                "tmax_p50_c": 19.2,
            }
        ],
    )
    closeout_jsonl = tmp_path / "closeout.jsonl"
    write_jsonl(
        closeout_jsonl,
        [
            {
                "timestamp_utc": "2026-05-09T22:05:00+00:00",
                "icao": "EHAM",
                "date_local": "2026-05-09",
                "audit_status": "finalized",
                "day_max": 18.0,
                "truth_path_guard_reference_max": 19.0,
                "predicted_max": 18.2,
                "verification_quality_grade": "B",
            }
        ],
    )

    run_t_window_scoreboard(
        herbie_jsonl=herbie_jsonl,
        snapshot_dir=snapshot_dir,
        closeout_audit_jsonl=closeout_jsonl,
        json_path=tmp_path / "score.json",
        csv_path=tmp_path / "score.csv",
        md_path=tmp_path / "score.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    payload = json.loads((tmp_path / "score.json").read_text(encoding="utf-8"))
    row = payload["rows"][0]
    assert row["truth_finality"] == "confirmed"
    assert row["truth_max_c"] == 19.0
    assert row["truth_bucket_c"] == 19
    assert row["case_class"] == "exact"
