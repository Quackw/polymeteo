from __future__ import annotations

import json
from pathlib import Path

from scripts.validate_official_loss_learning_cases import validate
from work.decision_weather_passport import build_passport
from work.run_compact_portfolio_execution_shadow import neighbor_ladder


def test_loss_learning_cases_are_complete() -> None:
    path = Path(__file__).parents[1] / "docs/control_cases/official_loss_learning_cases.json"
    assert validate(json.loads(path.read_text(encoding="utf-8"))) == []


def test_passport_uses_only_decision_time_weather(tmp_path: Path) -> None:
    latest = tmp_path / "aviation_weather_enrichment"
    latest.mkdir()
    (latest / "latest.json").write_text(json.dumps({"rows": {"KSEA": {"quality_grade": "B", "fields": {"current_temp_c": 21, "shortwave_wm2": 600, "observation_observed_at_utc": "2026-07-25T10:00:00+00:00"}}}}))
    passport = build_passport(tmp_path, {"station": "KSEA", "city": "Seattle", "date": "2026-07-25", "target_bucket": "74-75", "side": "YES"}, {"captured_at_utc": "2026-07-25T10:01:00+00:00", "best_bid": 0.2, "best_ask": 0.22}, "2026-07-25T10:01:05+00:00")
    assert passport["weather_before_move"]["current_temp_c"] == 21
    assert passport["neighbor_buckets"]["status"] == "pending_from_same_book_cycle"
    assert passport["outcome"]["official_status"] == "awaiting_official_resolution"


def test_passport_keeps_captured_neighbor_buckets(tmp_path: Path) -> None:
    passport = build_passport(tmp_path, {"station": "KSEA"}, {}, "2026-07-25T10:01:05+00:00", [{"bucket_label": "70-71°F", "ask": 0.2}])
    assert passport["neighbor_buckets"]["status"] == "captured_from_same_book_cycle"
    assert passport["neighbor_buckets"]["values"][0]["bucket_label"] == "70-71°F"


def test_neighbor_ladder_uses_only_same_capture_cycle(tmp_path: Path) -> None:
    path = tmp_path / "books.jsonl"
    rows = [
        {"captured_at_utc": "2026-07-25T10:01:00+00:00", "icao": "KSEA", "local_date": "2026-07-25", "event_slug": "sea", "bucket_label": "70-71°F", "bucket_c": 21, "side": "YES", "market_unit": "F", "token_id": "one", "best_bid": 0.2, "best_ask": 0.22, "bids_top": [{"price": 0.2, "size": 5}], "asks_top": [{"price": 0.22, "size": 6}]},
        {"captured_at_utc": "2026-07-25T10:01:03+00:00", "icao": "KSEA", "local_date": "2026-07-25", "event_slug": "sea", "bucket_label": "72-73°F", "bucket_c": 22, "side": "YES", "market_unit": "F", "token_id": "two", "best_bid": 0.3, "best_ask": 0.32, "bids_top": [{"price": 0.3, "size": 5}], "asks_top": [{"price": 0.32, "size": 6}]},
        {"captured_at_utc": "2026-07-25T10:01:30+00:00", "icao": "KSEA", "local_date": "2026-07-25", "event_slug": "sea", "bucket_label": "74-75°F", "token_id": "future", "best_bid": 0.4, "best_ask": 0.42},
    ]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    ladder = neighbor_ladder([path], rows[0])
    assert [row["token_id"] for row in ladder] == ["one", "two"]
