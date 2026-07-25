from __future__ import annotations

import json
from pathlib import Path

from scripts.validate_official_loss_learning_cases import validate
from work.decision_weather_passport import build_passport


def test_loss_learning_cases_are_complete() -> None:
    path = Path(__file__).parents[1] / "docs/control_cases/official_loss_learning_cases.json"
    assert validate(json.loads(path.read_text(encoding="utf-8"))) == []


def test_passport_uses_only_decision_time_weather(tmp_path: Path) -> None:
    latest = tmp_path / "aviation_weather_enrichment"
    latest.mkdir()
    (latest / "latest.json").write_text(json.dumps({"rows": {"KSEA": {"quality_grade": "B", "fields": {"current_temp_c": 21, "shortwave_wm2": 600, "observation_observed_at_utc": "2026-07-25T10:00:00+00:00"}}}}))
    passport = build_passport(tmp_path, {"station": "KSEA", "city": "Seattle", "date": "2026-07-25", "target_bucket": "74-75", "side": "YES"}, {"captured_at_utc": "2026-07-25T10:01:00+00:00", "best_bid": 0.2, "best_ask": 0.22}, "2026-07-25T10:01:05+00:00")
    assert passport["weather_before_move"]["current_temp_c"] == 21
    assert passport["neighbor_buckets"]["status"] == "pending_from_selector"
    assert passport["outcome"]["official_status"] == "awaiting_official_resolution"
