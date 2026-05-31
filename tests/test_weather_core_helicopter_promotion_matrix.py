from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_helicopter_promotion_matrix import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_matrix_promotes_repeated_clean_helicopter_to_paper_first(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    write_json(
        evidence,
        {
            "rows": [
                {"icao": "RJTT", "strategy": "post_peak_upper_NO", "side": "NO", "source_grade": "B", "outcome": "helicopter", "move_from_entry_to_max": 0.7, "entry_price_used": 0.1},
                {"icao": "RJTT", "strategy": "post_peak_upper_NO", "side": "NO", "source_grade": "B", "outcome": "helicopter", "move_from_entry_to_max": 0.8, "entry_price_used": 0.12},
                {"icao": "RJTT", "strategy": "post_peak_upper_NO", "side": "NO", "source_grade": "B", "outcome": "died", "move_from_entry_to_max": 0.05, "entry_price_used": 0.12},
            ]
        },
    )

    payload = build_payload(evidence_json=evidence, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["paper_first_candidates"] == ["RJTT"]
    assert payload["rows"][0]["promotion_bucket"] == "paper_first_candidate"


def test_matrix_blocks_weak_source_even_with_helicopters(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    write_json(
        evidence,
        {
            "rows": [
                {"icao": "ZUUU", "strategy": "post_peak_upper_NO", "side": "NO", "source_grade": "D", "outcome": "helicopter", "move_from_entry_to_max": 0.9},
                {"icao": "ZUUU", "strategy": "post_peak_upper_NO", "side": "NO", "source_grade": "D", "outcome": "helicopter", "move_from_entry_to_max": 0.8},
            ]
        },
    )

    payload = build_payload(evidence_json=evidence, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["rows"][0]["promotion_bucket"] == "source_blocked"


def test_matrix_marks_single_helicopter_as_watch_priority(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    write_json(
        evidence,
        {
            "rows": [
                {"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "helicopter", "move_from_entry_to_max": 0.6},
                {"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "developing_or_partial", "move_from_entry_to_max": 0.2},
            ]
        },
    )

    payload = build_payload(evidence_json=evidence, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["watch_priority"] == ["RKSI"]
    assert payload["rows"][0]["promotion_bucket"] == "watch_priority"
