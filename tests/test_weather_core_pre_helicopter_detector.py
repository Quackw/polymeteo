from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_pre_helicopter_detector import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def base_paths(tmp_path: Path) -> dict[str, Path]:
    return {
        "super_model_json": tmp_path / "super.json",
        "bucket_v2_json": tmp_path / "bucket.json",
        "quote_cache_json": tmp_path / "quotes.json",
        "promotion_gate_json": tmp_path / "promotion.json",
        "city_passport_json": tmp_path / "passport.json",
        "quote_history_dir": tmp_path / "history",
    }


def write_clean_case(paths: dict[str, Path], *, source_grade: str = "B", price: float = 0.12) -> None:
    write_json(
        paths["super_model_json"],
        {
            "rows": [
                {
                    "super_model_verdict": "weather_core_watch_candidate",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-06-01",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 23,
                    "source_grade": source_grade,
                    "market_price": price,
                }
            ]
        },
    )
    write_json(paths["bucket_v2_json"], {"rows": []})
    write_json(
        paths["quote_cache_json"],
        {
            "rows": [
                {
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-06-01",
                    "bucket_c": 22,
                    "side": "YES",
                    "yes_price": 0.08,
                    "no_price": 0.92,
                    "timestamp_utc": "2026-06-01T11:58:00+00:00",
                },
                {
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-06-01",
                    "bucket_c": 23,
                    "side": "YES",
                    "yes_price": price,
                    "no_price": 1 - price,
                    "timestamp_utc": "2026-06-01T11:59:00+00:00",
                    "event_url": "https://polymarket.example/eham",
                },
                {
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-06-01",
                    "bucket_c": 24,
                    "side": "YES",
                    "yes_price": 0.10,
                    "no_price": 0.90,
                    "timestamp_utc": "2026-06-01T11:58:00+00:00",
                },
            ]
        },
    )
    write_json(
        paths["promotion_gate_json"],
        {
            "rows": [
                {
                    "verdict": "paper_live_rehearsal",
                    "icao": "EHAM",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                }
            ]
        },
    )
    write_json(
        paths["city_passport_json"],
        {"rows": [{"icao": "EHAM", "local_date": "2026-06-01", "source_grade": source_grade}]},
    )
    write_jsonl(
        paths["quote_history_dir"] / "2026-06-01.jsonl",
        [
            {
                "icao": "EHAM",
                "local_date": "2026-06-01",
                "side": "YES",
                "bucket_c": 23,
                "price": 0.09,
                "observed_at_utc": "2026-06-01T11:20:00+00:00",
            },
            {
                "icao": "EHAM",
                "local_date": "2026-06-01",
                "side": "YES",
                "bucket_c": 23,
                "price": price,
                "observed_at_utc": "2026-06-01T11:59:00+00:00",
            },
        ],
    )


def test_clean_weather_core_ladder_candidate_goes_to_rehearsal(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_clean_case(paths)

    payload = build_payload(generated_at_utc="2026-06-01T12:00:00+00:00", **paths)

    assert payload["summary"]["pre_helicopter_rehearsal_candidates"] == 1
    row = payload["rows"][0]
    assert row["verdict"] == "pre_helicopter_rehearsal_candidate"
    assert row["priority"] == "urgent"
    assert row["recent_move"] == 0.03
    assert row["live_allowed"] is False


def test_source_c_stays_watch_not_rehearsal(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_clean_case(paths, source_grade="C")

    payload = build_payload(generated_at_utc="2026-06-01T12:00:00+00:00", **paths)

    assert payload["summary"]["pre_helicopter_rehearsal_candidates"] == 0
    assert payload["rows"][0]["verdict"] == "pre_helicopter_watch"


def test_after_fact_price_is_blocked(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_clean_case(paths, price=0.91)

    payload = build_payload(generated_at_utc="2026-06-01T12:00:00+00:00", **paths)

    assert payload["rows"][0]["verdict"] == "blocked_pre_helicopter"
    assert "after_fact_price:0.910>=0.80" in payload["rows"][0]["blockers"]


def test_missing_quote_is_blocked(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_clean_case(paths)
    write_json(paths["quote_cache_json"], {"rows": []})

    payload = build_payload(generated_at_utc="2026-06-01T12:00:00+00:00", **paths)

    assert payload["rows"][0]["verdict"] == "blocked_pre_helicopter"
    assert "missing_fresh_quote" in payload["rows"][0]["blockers"]
