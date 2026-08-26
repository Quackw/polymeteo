import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import legacy.night_runner as night_runner
from scripts.polymeteo_2_0_herbie_probability_scoreboard import (
    latest_by_station_date,
    probability_for_bucket,
    run_herbie_probability_scoreboard,
    score_surfaces,
    summarize,
)


def test_probability_for_bucket_handles_string_json_keys():
    assert probability_for_bucket({"18": 0.42}, 18) == 0.42
    assert probability_for_bucket({"18": 0.42}, 19) == 0.0
    assert probability_for_bucket({}, None) is None


def test_latest_by_station_date_keeps_newest_snapshot_per_date():
    snapshots = [
        {"icao": "EGLC", "local_date": "2026-05-08", "timestamp_utc": "2026-05-08T10:00:00+00:00"},
        {"icao": "EGLC", "local_date": "2026-05-08", "timestamp_utc": "2026-05-08T11:00:00+00:00"},
    ]

    latest = latest_by_station_date(snapshots)

    assert latest[("EGLC", "2026-05-08")]["timestamp_utc"] == "2026-05-08T11:00:00+00:00"


def test_score_surfaces_marks_top_bucket_hit():
    surfaces = [
        {
            "icao": "EGLC",
            "city": "London",
            "local_date": "2026-05-08",
            "best_bucket_c": 18,
            "best_probability": 0.61,
            "probabilities": {"17": 0.2, "18": 0.61, "19": 0.19},
        }
    ]
    snapshots = {
        ("EGLC", "2026-05-08"): {
            "icao": "EGLC",
            "local_date": "2026-05-08",
            "timestamp_utc": "2026-05-08T20:00:00+00:00",
            "observed": {
                "temperature_truth_max": 18.0,
                "temperature_truth_status": "direct_observation",
                "temperature_truth_contract_status": "market_confirmed",
            },
        }
    }

    rows = score_surfaces(surfaces, snapshots)
    summary = summarize(rows)

    assert rows[0]["top_bucket_hit"] is True
    assert rows[0]["current_bucket_match"] is True
    assert rows[0]["probability_assigned_to_truth"] == 0.61
    assert summary["top_hit_rate_confirmed"] == 1.0


def test_score_surfaces_does_not_count_pending_as_confirmed_hit():
    surfaces = [
        {
            "icao": "EGLC",
            "city": "London",
            "local_date": "2026-05-08",
            "best_bucket_c": 18,
            "best_probability": 0.61,
            "probabilities": {"18": 0.61},
        }
    ]
    snapshots = {
        ("EGLC", "2026-05-08"): {
            "icao": "EGLC",
            "local_date": "2026-05-08",
            "timestamp_utc": "2026-05-08T12:00:00+00:00",
            "observed": {"temperature_truth_max": 18.0},
        }
    }

    rows = score_surfaces(surfaces, snapshots)

    assert rows[0]["current_bucket_match"] is True
    assert rows[0]["top_bucket_hit"] is None


def test_run_herbie_probability_scoreboard_writes_outputs():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        probability_json = root / "probabilities.json"
        snapshot_dir = root / "snapshots"
        snapshot_dir.mkdir()
        probability_json.write_text(
            json.dumps(
                {
                    "surfaces": [
                        {
                            "icao": "EGLC",
                            "city": "London",
                            "local_date": "2026-05-08",
                            "best_bucket_c": 18,
                            "best_probability": 0.61,
                            "probabilities": {"18": 0.61, "19": 0.2},
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        (snapshot_dir / "2026-05-08.jsonl").write_text(
            json.dumps(
                {
                    "icao": "EGLC",
                    "local_date": "2026-05-08",
                    "timestamp_utc": "2026-05-08T20:00:00+00:00",
                    "observed": {
                        "temperature_truth_max": 18.0,
                        "temperature_truth_status": "direct_observation",
                        "temperature_truth_contract_status": "market_confirmed",
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )

        result = run_herbie_probability_scoreboard(
            probability_json=probability_json,
            snapshot_dir=snapshot_dir,
            json_path=root / "score.json",
            csv_path=root / "score.csv",
            markdown_path=root / "score.md",
            jsonl_path=root / "score.jsonl",
        )

        assert result["row_count"] == 1
        assert result["confirmed_count"] == 1
        assert result["top_hit_rate_confirmed"] == 1.0
        assert (root / "score.json").exists()
        assert (root / "score.csv").exists()
        assert (root / "score.md").exists()
        assert (root / "score.jsonl").exists()
        assert len((root / "score.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_night_runner_herbie_probability_closeout_is_fail_open():
    with patch(
        "scripts.polymeteo_2_0_herbie_bucket_probabilities.run_herbie_bucket_probabilities",
        return_value={"surface_count": 7},
    ), patch(
        "scripts.polymeteo_2_0_herbie_probability_scoreboard.run_herbie_probability_scoreboard",
        return_value={"row_count": 7, "confirmed_count": 3, "top_hit_rate_confirmed": 0.667},
    ), patch("legacy.night_runner.log_event"):
        assert night_runner.run_herbie_probability_closeout_maintenance()

    with patch(
        "scripts.polymeteo_2_0_herbie_bucket_probabilities.run_herbie_bucket_probabilities",
        side_effect=RuntimeError("boom"),
    ), patch("legacy.night_runner.log_event"):
        assert not night_runner.run_herbie_probability_closeout_maintenance()

    with patch(
        "scripts.polymeteo_2_0_herbie_bucket_probabilities.run_herbie_bucket_probabilities",
        return_value={"status": "no_data", "surface_count": 0, "source_path": "empty.json"},
    ), patch(
        "scripts.polymeteo_2_0_herbie_probability_scoreboard.run_herbie_probability_scoreboard",
    ) as scoreboard, patch("legacy.night_runner.log_event"):
        assert not night_runner.run_herbie_probability_closeout_maintenance()
        scoreboard.assert_not_called()
