from __future__ import annotations

import json
from pathlib import Path

from scripts.polymarket_quote_history_recorder import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_quote_history_recorder_appends_bucket_rows_and_dedupes(tmp_path: Path) -> None:
    cache = tmp_path / "quote_cache.json"
    history_dir = tmp_path / "history"
    state = tmp_path / "state.json"
    write_json(
        cache,
        {
            "rows": [
                {
                    "timestamp_utc": "2026-05-29T11:50:14+00:00",
                    "icao": "ZUCK",
                    "city": "Chongqing",
                    "local_date": "2026-05-29",
                    "bucket_c": 23,
                    "bucket_label": "23",
                    "side": "YES",
                    "price": 0.43,
                    "yes_price": 0.43,
                    "no_price": 0.57,
                    "token_id": "yes-token",
                    "quote_key": "ZUCK|2026-05-29|YES|23",
                },
                {
                    "timestamp_utc": "2026-05-29T11:50:14+00:00",
                    "icao": "ZUCK",
                    "city": "Chongqing",
                    "local_date": "2026-05-29",
                    "bucket_c": 24,
                    "bucket_label": "24",
                    "side": "NO",
                    "price": 0.62,
                    "yes_price": 0.38,
                    "no_price": 0.62,
                    "token_id": "no-token",
                    "quote_key": "ZUCK|2026-05-29|NO|24",
                },
            ]
        },
    )

    first = build_payload(
        quote_cache_json=cache,
        history_dir=history_dir,
        state_json=state,
        generated_at_utc="2026-05-29T11:52:08+00:00",
    )
    second = build_payload(
        quote_cache_json=cache,
        history_dir=history_dir,
        state_json=state,
        generated_at_utc="2026-05-29T11:52:30+00:00",
    )

    assert first["summary"]["new_rows_appended"] == 2
    assert first["summary"]["city_count"] == 1
    assert first["rows"][0]["observed_at_utc"] == "2026-05-29T11:52:00+00:00"
    assert second["summary"]["new_rows_appended"] == 0
    history_path = history_dir / "2026-05-29.jsonl"
    assert history_path.exists()
    assert len(history_path.read_text(encoding="utf-8").splitlines()) == 2


def test_quote_history_recorder_keeps_next_minute_path(tmp_path: Path) -> None:
    cache = tmp_path / "quote_cache.json"
    history_dir = tmp_path / "history"
    state = tmp_path / "state.json"
    write_json(
        cache,
        {
            "rows": [
                {
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "local_date": "2026-05-29",
                    "bucket_c": 27,
                    "side": "YES",
                    "price": 0.25,
                    "quote_key": "ZSPD|2026-05-29|YES|27",
                }
            ]
        },
    )

    build_payload(
        quote_cache_json=cache,
        history_dir=history_dir,
        state_json=state,
        generated_at_utc="2026-05-29T11:52:08+00:00",
    )
    payload = build_payload(
        quote_cache_json=cache,
        history_dir=history_dir,
        state_json=state,
        generated_at_utc="2026-05-29T11:53:08+00:00",
    )

    assert payload["summary"]["new_rows_appended"] == 1
    lines = (history_dir / "2026-05-29.jsonl").read_text(encoding="utf-8").splitlines()
    prices = [json.loads(line)["price"] for line in lines]
    assert prices == [0.25, 0.25]
