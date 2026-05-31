from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_watch_evidence_queue import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def test_queue_appends_watch_candidate_and_scores_helicopter(tmp_path: Path) -> None:
    super_model = tmp_path / "super.json"
    queue = tmp_path / "queue.jsonl"
    history = tmp_path / "history"
    write_json(
        super_model,
        {
            "generated_at_utc": "2026-05-31T08:00:00+00:00",
            "rows": [
                {
                    "super_model_verdict": "weather_core_watch_candidate",
                    "icao": "RKSI",
                    "city": "Seoul",
                    "local_date": "2026-05-31",
                    "strategy": "printed_bucket_market_lag",
                    "side": "YES",
                    "bucket_c": 27,
                    "market_price": 0.2,
                    "model_probability": 0.74,
                    "edge": 0.54,
                    "model_probability_source": "weather_core_inferred_yes_printed",
                }
            ],
        },
    )
    append_jsonl(
        history / "2026-05-31.jsonl",
        [
            {"observed_at_utc": "2026-05-31T08:05:00+00:00", "icao": "RKSI", "local_date": "2026-05-31", "side": "YES", "bucket_c": 27, "price": 0.22},
            {"observed_at_utc": "2026-05-31T08:35:00+00:00", "icao": "RKSI", "local_date": "2026-05-31", "side": "YES", "bucket_c": 27, "price": 0.91},
        ],
    )

    payload = build_payload(super_model_json=super_model, queue_jsonl=queue, quote_history_dir=history, generated_at_utc="2026-05-31T09:00:00+00:00")

    assert payload["summary"]["new_rows_appended"] == 1
    assert payload["summary"]["helicopters"] == 1
    row = payload["rows"][0]
    assert row["outcome"] == "helicopter"
    assert row["move_from_entry_to_max"] == 0.71


def test_queue_dedupes_same_super_model_run(tmp_path: Path) -> None:
    super_model = tmp_path / "super.json"
    queue = tmp_path / "queue.jsonl"
    history = tmp_path / "history"
    write_json(
        super_model,
        {
            "generated_at_utc": "2026-05-31T08:00:00+00:00",
            "rows": [
                {
                    "super_model_verdict": "weather_core_watch_candidate",
                    "icao": "RJTT",
                    "local_date": "2026-05-31",
                    "strategy": "post_peak_upper_NO",
                    "side": "NO",
                    "bucket_c": 31,
                    "market_price": 0.12,
                }
            ],
        },
    )

    first = build_payload(super_model_json=super_model, queue_jsonl=queue, quote_history_dir=history)
    second = build_payload(super_model_json=super_model, queue_jsonl=queue, quote_history_dir=history)

    assert first["summary"]["new_rows_appended"] == 1
    assert second["summary"]["new_rows_appended"] == 0
    assert second["summary"]["queue_rows"] == 1


def test_queue_compacts_old_duplicate_runs_before_scoring(tmp_path: Path) -> None:
    super_model = tmp_path / "super.json"
    queue = tmp_path / "queue.jsonl"
    history = tmp_path / "history"
    write_json(super_model, {"generated_at_utc": "2026-05-31T09:00:00+00:00", "rows": []})
    append_jsonl(
        queue,
        [
            {
                "evidence_id": "old-1",
                "created_at_utc": "2026-05-31T08:00:00+00:00",
                "icao": "RJTT",
                "local_date": "2026-05-31",
                "strategy": "post_peak_upper_NO",
                "side": "NO",
                "bucket_c": 28,
                "entry_price": 0.1,
            },
            {
                "evidence_id": "old-2",
                "created_at_utc": "2026-05-31T08:30:00+00:00",
                "icao": "RJTT",
                "local_date": "2026-05-31",
                "strategy": "post_peak_upper_NO",
                "side": "NO",
                "bucket_c": 28,
                "entry_price": 0.1,
            },
        ],
    )

    payload = build_payload(super_model_json=super_model, queue_jsonl=queue, quote_history_dir=history)

    assert payload["summary"]["raw_queue_rows"] == 2
    assert payload["summary"]["deduped_queue_rows"] == 1
    assert payload["summary"]["duplicate_rows_ignored"] == 1
    assert payload["summary"]["queue_rows"] == 1


def test_queue_marks_dead_when_price_never_moves(tmp_path: Path) -> None:
    super_model = tmp_path / "super.json"
    queue = tmp_path / "queue.jsonl"
    history = tmp_path / "history"
    write_json(
        super_model,
        {
            "generated_at_utc": "2026-05-31T08:00:00+00:00",
            "rows": [
                {
                    "super_model_verdict": "weather_core_watch_candidate",
                    "icao": "KLGA",
                    "local_date": "2026-05-31",
                    "strategy": "printed_bucket_market_lag",
                    "side": "YES",
                    "bucket_c": 71,
                    "market_price": 0.09,
                }
            ],
        },
    )
    append_jsonl(
        history / "2026-05-31.jsonl",
        [
            {"observed_at_utc": "2026-05-31T08:05:00+00:00", "icao": "KLGA", "local_date": "2026-05-31", "side": "YES", "bucket_c": 71, "price": 0.1},
            {"observed_at_utc": "2026-05-31T09:05:00+00:00", "icao": "KLGA", "local_date": "2026-05-31", "side": "YES", "bucket_c": 71, "price": 0.08},
        ],
    )

    payload = build_payload(super_model_json=super_model, queue_jsonl=queue, quote_history_dir=history)

    assert payload["summary"]["died"] == 1
    assert payload["rows"][0]["outcome"] == "died"
