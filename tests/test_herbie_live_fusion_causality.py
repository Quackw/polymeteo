from pathlib import Path

from work.build_herbie_live_fusion import update_bias_memory


HISTORY = [
    {
        "icao": "KATL",
        "local_date": "2026-08-07",
        "cycle_utc": "2026-08-07T00:00:00+00:00",
        "tmax_p50_c": 31.0,
    }
]


def test_provisional_outcome_cannot_train_herbie_bias(tmp_path: Path) -> None:
    path = tmp_path / "official_bias.jsonl"

    rows, added = update_bias_memory(
        HISTORY,
        [
            {
                "station": "KATL",
                "date": "2026-08-07",
                "outcome_status": "provisional_win",
                "latest_bucket": 33,
            }
        ],
        path,
    )

    assert rows == []
    assert added == 0
    assert not path.exists()


def test_only_explicit_official_final_can_train_herbie_bias(tmp_path: Path) -> None:
    path = tmp_path / "official_bias.jsonl"

    rows, added = update_bias_memory(
        HISTORY,
        [
            {
                "station": "KATL",
                "date": "2026-08-07",
                "truth_finality": "official_final",
                "official_final_max_c": 33,
            }
        ],
        path,
    )

    assert added == 1
    assert rows[0]["truth_c"] == 33.0
    assert rows[0]["error_c"] == 2.0
    assert path.exists()
