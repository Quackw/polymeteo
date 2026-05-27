from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_2_0_herbie_bias_correction import run_bias_correction


def confirmed_row(local_date: str, raw_tmax: float, truth_max: float) -> dict:
    return {
        "icao": "LTFM",
        "city": "Istanbul",
        "local_date": local_date,
        "has_herbie": True,
        "truth_finality": "confirmed",
        "herbie_cycle_utc": f"{local_date}T00:00:00+00:00",
        "truth_peak_timestamp_utc": f"{local_date}T10:00:00+00:00",
        "latest_day_state": "PEAK_LOCKED",
        "herbie_forecast_tmax_c": raw_tmax,
        "truth_max_c": truth_max,
        "herbie_tmax_error_c": raw_tmax - truth_max,
        "herbie_bucket_error": int(raw_tmax) - int(truth_max),
    }


def test_herbie_bias_correction_scores_leave_one_out_rules(tmp_path: Path):
    replay_json = tmp_path / "replay.json"
    replay_json.write_text(
        json.dumps(
            {
                "summary": {"rows": 4, "with_herbie": 4, "confirmed_scored": 4},
                "rows": [
                    confirmed_row("2026-05-01", 20.0, 22.0),
                    confirmed_row("2026-05-02", 19.0, 21.0),
                    confirmed_row("2026-05-03", 21.0, 23.0),
                    confirmed_row("2026-05-04", 18.0, 20.0),
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = run_bias_correction(
        replay_json=replay_json,
        json_path=tmp_path / "bias.json",
        csv_path=tmp_path / "bias.csv",
        md_path=tmp_path / "bias.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    assert result["status"] == "ok"
    assert result["rows"] == 4
    assert result["corrected_rows"] == 4

    payload = json.loads((tmp_path / "bias.json").read_text(encoding="utf-8"))
    summary = payload["summary"]
    assert summary["raw_exact_rate"] == 0.0
    assert summary["corrected_exact_rate"] == 1.0
    assert summary["raw_mean_abs_bucket_error"] == 2.0
    assert summary["corrected_mean_abs_bucket_error"] == 0.0
    assert summary["improved_rows"] == 4
    assert summary["worse_rows"] == 0
    assert summary["by_city"][0]["use_correction_candidate"] is True
    assert summary["by_city"][0]["recommendation"] == "candidate_for_bma_weight"

    first = payload["rows"][0]
    assert first["correction_offset_c"] == 2.0
    assert first["correction_rule"]["sample_size"] == 3
    assert first["correction_rule"]["rule_key"] == {
        "city_id": "LTFM",
        "regime": "past_peak",
        "window_type": "T_minus_12h",
    }
    assert first["corrected_bucket_c"] == first["truth_bucket_c"]
    assert "Raw exact / corrected exact" in (tmp_path / "bias.md").read_text(encoding="utf-8")


def test_herbie_bias_correction_ignores_unconfirmed_rows(tmp_path: Path):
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
                        "truth_finality": "provisional",
                        "herbie_forecast_tmax_c": 30.0,
                        "truth_max_c": 20.0,
                        "herbie_tmax_error_c": 10.0,
                    },
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "has_herbie": False,
                        "truth_finality": "confirmed",
                        "herbie_forecast_tmax_c": 30.0,
                        "truth_max_c": 20.0,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    run_bias_correction(
        replay_json=replay_json,
        json_path=tmp_path / "bias.json",
        csv_path=tmp_path / "bias.csv",
        md_path=tmp_path / "bias.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    payload = json.loads((tmp_path / "bias.json").read_text(encoding="utf-8"))
    assert payload["rows"] == []
    assert payload["summary"]["rows"] == 0
    assert payload["summary"]["raw_exact_rate"] is None


def test_herbie_bias_correction_uses_t_window_rows_and_exports_detail_gates(tmp_path: Path):
    replay_json = tmp_path / "unused_replay.json"
    replay_json.write_text(json.dumps({"summary": {"rows": 0}, "rows": []}), encoding="utf-8")
    t_window_json = tmp_path / "t_window.json"
    t_window_json.write_text(
        json.dumps(
            {
                "summary": {"rows": 5, "confirmed_rows": 5},
                "rows": [
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-01",
                        "cycle_utc": "2026-05-01T00:00:00+00:00",
                        "model_group": "gfs",
                        "window_type": "T_minus_12h",
                        "regime": "capped_or_stalling",
                        "truth_finality": "confirmed",
                        "truth_max_c": 20.0,
                        "forecast_tmax_c": 18.0,
                        "tmax_error_c": -2.0,
                        "bucket_error": -2,
                    },
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-02",
                        "cycle_utc": "2026-05-02T00:00:00+00:00",
                        "model_group": "gfs",
                        "window_type": "T_minus_12h",
                        "regime": "capped_or_stalling",
                        "truth_finality": "confirmed",
                        "truth_max_c": 21.0,
                        "forecast_tmax_c": 19.0,
                        "tmax_error_c": -2.0,
                        "bucket_error": -2,
                    },
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-03",
                        "cycle_utc": "2026-05-03T00:00:00+00:00",
                        "model_group": "gfs",
                        "window_type": "T_minus_12h",
                        "regime": "capped_or_stalling",
                        "truth_finality": "confirmed",
                        "truth_max_c": 22.0,
                        "forecast_tmax_c": 20.0,
                        "tmax_error_c": -2.0,
                        "bucket_error": -2,
                    },
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-04",
                        "cycle_utc": "2026-05-04T00:00:00+00:00",
                        "model_group": "gfs",
                        "window_type": "T_minus_12h",
                        "regime": "capped_or_stalling",
                        "truth_finality": "confirmed",
                        "truth_max_c": 23.0,
                        "forecast_tmax_c": 21.0,
                        "tmax_error_c": -2.0,
                        "bucket_error": -2,
                    },
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-05",
                        "cycle_utc": "2026-05-05T00:00:00+00:00",
                        "model_group": "gfs",
                        "window_type": "T_minus_6h",
                        "regime": "past_peak",
                        "truth_finality": "confirmed",
                        "truth_max_c": 18.0,
                        "forecast_tmax_c": 18.0,
                        "tmax_error_c": 0.0,
                        "bucket_error": 0,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    run_bias_correction(
        replay_json=replay_json,
        t_window_json=t_window_json,
        json_path=tmp_path / "bias.json",
        csv_path=tmp_path / "bias.csv",
        md_path=tmp_path / "bias.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    payload = json.loads((tmp_path / "bias.json").read_text(encoding="utf-8"))
    assert payload["source_kind"] == "t_window_scoreboard"
    assert payload["summary"]["rows"] == 5
    detail = [
        row
        for row in payload["summary"]["by_detail"]
        if row["icao"] == "EHAM" and row["window_type"] == "T_minus_12h" and row["regime"] == "capped_or_stalling"
    ][0]
    assert detail["rows"] == 4
    assert detail["recommendation"] == "candidate_for_bma_weight"
    assert detail["corrected_exact_rate"] == 1.0
    assert "City / Window / Regime" in (tmp_path / "bias.md").read_text(encoding="utf-8")
