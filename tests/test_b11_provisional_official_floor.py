from __future__ import annotations

import json
from pathlib import Path

from work import build_b11_provisional_official_floor as b11


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_latest_book_rows_rejects_missing_or_malformed_snapshot(tmp_path: Path) -> None:
    assert b11.latest_book_rows(tmp_path / "missing.json") == []
    malformed = tmp_path / "malformed.json"
    write_json(malformed, {"rows": {"not": "a list"}})
    assert b11.latest_book_rows(malformed) == []


def test_main_uses_atomic_latest_snapshot_without_daily_journal(
    tmp_path: Path, monkeypatch
) -> None:
    outputs = tmp_path / "outputs"
    config = tmp_path / "b11.json"
    payload = tmp_path / "payload.json"
    write_json(
        config,
        {
            "stations": {
                "CYYZ": {
                    "enabled": True,
                    "timezone": "UTC",
                    "expected_obs_ids": ["CYYZ"],
                    "city": "Toronto",
                }
            }
        },
    )
    write_json(
        payload,
        {
            "observations": [
                {
                    "obs_id": "CYYZ",
                    "temp": 29.0,
                    "valid_time_gmt": 1785974400,
                }
            ]
        },
    )
    write_json(
        outputs / "temperature_ladder_books/latest.json",
        {
            "schema_version": "temperature_ladder_books_latest_v2",
            "capture_generation_id": "generation-1",
            "rows": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-08-06",
                    "side": "YES",
                    "bucket_c_normalized": 29.0,
                    "token_id": "token-29",
                    "captured_at_utc": "2026-08-06T12:00:00+00:00",
                }
            ],
        },
    )
    # No books_2026-08-06.jsonl is created: a regression would either fail or
    # silently reintroduce a multi-gigabyte full-day scan.
    monkeypatch.setattr(
        "sys.argv",
        [
            "build_b11_provisional_official_floor.py",
            "--run-date",
            "2026-08-06",
            "--outputs",
            str(outputs),
            "--config",
            str(config),
            "--payload",
            str(payload),
        ],
    )

    assert b11.main() == 0
    report = json.loads(
        (outputs / "b11_provisional_official_floor_2026-08-06.json").read_text(
            encoding="utf-8"
        )
    )
    assert report["summary"]["ready_count"] == 1
    assert report["rows"][0]["token_id"] == "token-29"
    assert report["rows"][0]["latest_book_at_utc"] == "2026-08-06T12:00:00+00:00"


def test_missing_atomic_snapshot_does_not_revive_historical_book(
    tmp_path: Path, monkeypatch
) -> None:
    outputs = tmp_path / "outputs"
    config = tmp_path / "b11.json"
    payload = tmp_path / "payload.json"
    write_json(
        config,
        {
            "stations": {
                "CYYZ": {
                    "enabled": True,
                    "timezone": "UTC",
                    "expected_obs_ids": ["CYYZ"],
                    "city": "Toronto",
                }
            }
        },
    )
    write_json(
        payload,
        {
            "observations": [
                {
                    "obs_id": "CYYZ",
                    "temp": 29.0,
                    "valid_time_gmt": 1785974400,
                }
            ]
        },
    )
    write_json(
        outputs / "temperature_ladder_books/books_2026-08-06.jsonl",
        {
            "icao": "CYYZ",
            "local_date": "2026-08-06",
            "side": "YES",
            "bucket_c_normalized": 29.0,
            "token_id": "stale-token",
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "build_b11_provisional_official_floor.py",
            "--run-date",
            "2026-08-06",
            "--outputs",
            str(outputs),
            "--config",
            str(config),
            "--payload",
            str(payload),
        ],
    )

    assert b11.main() == 0
    report = json.loads(
        (outputs / "b11_provisional_official_floor_2026-08-06.json").read_text(
            encoding="utf-8"
        )
    )
    assert report["summary"]["ready_count"] == 0
    assert report["rows"][0]["status"] == "waiting_for_exact_bucket_book"
    assert "token_id" not in report["rows"][0]
