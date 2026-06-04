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
        "watch_evidence_json": tmp_path / "watch_evidence.json",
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
    write_json(paths["watch_evidence_json"], {"rows": []})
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


def test_cheap_neighbor_is_blocked_when_adjacent_winner_afterfact(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_json(
        paths["super_model_json"],
        {
            "rows": [
                {
                    "super_model_verdict": "weather_core_watch_candidate",
                    "icao": "WSSS",
                    "city": "Singapore",
                    "local_date": "2026-06-04",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 33,
                    "source_grade": "B",
                    "market_price": 0.005,
                }
            ]
        },
    )
    write_json(paths["bucket_v2_json"], {"rows": []})
    write_json(paths["watch_evidence_json"], {"rows": []})
    write_json(
        paths["quote_cache_json"],
        {
            "rows": [
                {
                    "icao": "WSSS",
                    "city": "Singapore",
                    "local_date": "2026-06-04",
                    "bucket_c": 32,
                    "side": "YES",
                    "yes_price": 0.0005,
                    "no_price": 0.9995,
                    "timestamp_utc": "2026-06-04T06:59:00+00:00",
                },
                {
                    "icao": "WSSS",
                    "city": "Singapore",
                    "local_date": "2026-06-04",
                    "bucket_c": 33,
                    "side": "YES",
                    "yes_price": 0.005,
                    "no_price": 0.995,
                    "timestamp_utc": "2026-06-04T06:59:30+00:00",
                },
                {
                    "icao": "WSSS",
                    "city": "Singapore",
                    "local_date": "2026-06-04",
                    "bucket_c": 34,
                    "side": "YES",
                    "yes_price": 0.97,
                    "no_price": 0.03,
                    "timestamp_utc": "2026-06-04T06:59:30+00:00",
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
                    "icao": "WSSS",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                }
            ]
        },
    )
    write_json(paths["city_passport_json"], {"rows": [{"icao": "WSSS", "local_date": "2026-06-04", "source_grade": "B"}]})
    write_jsonl(
        paths["quote_history_dir"] / "2026-06-04.jsonl",
        [
            {
                "icao": "WSSS",
                "local_date": "2026-06-04",
                "side": "YES",
                "bucket_c": 33,
                "price": 0.004,
                "observed_at_utc": "2026-06-04T06:50:00+00:00",
            },
            {
                "icao": "WSSS",
                "local_date": "2026-06-04",
                "side": "YES",
                "bucket_c": 33,
                "price": 0.005,
                "observed_at_utc": "2026-06-04T06:59:30+00:00",
            },
        ],
    )

    payload = build_payload(generated_at_utc="2026-06-04T07:00:00+00:00", **paths)

    row = payload["rows"][0]
    assert row["verdict"] == "blocked_pre_helicopter"
    assert "winner_neighbor_afterfact:34@0.970>=0.80" in row["blockers"]
    assert row["ladder_winner_neighbor_bucket"] == 34
    assert row["ladder_winner_neighbor_price"] == 0.97


def test_missing_quote_is_blocked(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_clean_case(paths)
    write_json(paths["quote_cache_json"], {"rows": []})

    payload = build_payload(generated_at_utc="2026-06-01T12:00:00+00:00", **paths)

    assert payload["rows"][0]["verdict"] == "blocked_pre_helicopter"
    assert "missing_fresh_quote" in payload["rows"][0]["blockers"]


def write_watch_evidence_case(paths: dict[str, Path], *, current_price: float = 0.055) -> None:
    write_json(paths["super_model_json"], {"rows": []})
    write_json(paths["bucket_v2_json"], {"rows": []})
    write_json(
        paths["watch_evidence_json"],
        {
            "rows": [
                {
                    "outcome": "developing_or_partial",
                    "icao": "UUWW",
                    "city": "Moscow",
                    "local_date": "2026-06-03",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 24,
                    "source_grade": "B",
                    "entry_price_used": 0.0325,
                    "max_future_price": 0.21,
                    "move_from_entry_to_max": 0.1775,
                    "created_at_utc": "2026-06-03T14:11:00+00:00",
                    "event_url": "https://polymarket.example/uww",
                }
            ]
        },
    )
    write_json(
        paths["quote_cache_json"],
        {
            "rows": [
                {
                    "icao": "UUWW",
                    "city": "Moscow",
                    "local_date": "2026-06-03",
                    "bucket_c": 23,
                    "side": "YES",
                    "yes_price": 0.03,
                    "no_price": 0.97,
                    "timestamp_utc": "2026-06-03T14:19:00+00:00",
                },
                {
                    "icao": "UUWW",
                    "city": "Moscow",
                    "local_date": "2026-06-03",
                    "bucket_c": 24,
                    "side": "YES",
                    "yes_price": current_price,
                    "no_price": 1 - current_price,
                    "timestamp_utc": "2026-06-03T14:19:30+00:00",
                    "event_url": "https://polymarket.example/uww",
                },
                {
                    "icao": "UUWW",
                    "city": "Moscow",
                    "local_date": "2026-06-03",
                    "bucket_c": 25,
                    "side": "YES",
                    "yes_price": 0.02,
                    "no_price": 0.98,
                    "timestamp_utc": "2026-06-03T14:19:00+00:00",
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
                    "icao": "UUWW",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                }
            ]
        },
    )
    write_json(paths["city_passport_json"], {"rows": [{"icao": "UUWW", "local_date": "2026-06-03", "source_grade": "B"}]})
    write_jsonl(
        paths["quote_history_dir"] / "2026-06-03.jsonl",
        [
            {
                "icao": "UUWW",
                "local_date": "2026-06-03",
                "side": "YES",
                "bucket_c": 24,
                "price": 0.0325,
                "observed_at_utc": "2026-06-03T14:11:00+00:00",
            },
            {
                "icao": "UUWW",
                "local_date": "2026-06-03",
                "side": "YES",
                "bucket_c": 24,
                "price": current_price,
                "observed_at_utc": "2026-06-03T14:19:30+00:00",
            },
        ],
    )


def test_watch_evidence_queue_can_promote_cheap_forward_lift(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_watch_evidence_case(paths)

    payload = build_payload(generated_at_utc="2026-06-03T14:20:00+00:00", **paths)

    assert payload["summary"]["pre_helicopter_rehearsal_candidates"] == 1
    row = payload["rows"][0]
    assert row["verdict"] == "pre_helicopter_rehearsal_candidate"
    assert row["source_report"] == "weather_core_watch_evidence_queue"
    assert row["weather_core_source"] == "watch_evidence_queue:developing_or_partial"
    assert row["evidence_entry_price"] == 0.0325
    assert row["current_price"] == 0.055
    assert row["recent_move"] == 0.0225


def test_watch_evidence_after_fact_keeps_early_entry_but_blocks_money(tmp_path: Path) -> None:
    paths = base_paths(tmp_path)
    write_watch_evidence_case(paths, current_price=0.91)

    payload = build_payload(generated_at_utc="2026-06-03T14:20:00+00:00", **paths)

    row = payload["rows"][0]
    assert row["verdict"] == "blocked_pre_helicopter"
    assert row["source_report"] == "weather_core_watch_evidence_queue"
    assert row["evidence_entry_price"] == 0.0325
    assert "after_fact_price:0.910>=0.80" in row["blockers"]
