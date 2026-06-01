from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_helicopter_entry_simulator import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_entry_simulator_scores_primary_helicopter_win(tmp_path: Path) -> None:
    quality = tmp_path / "quality.json"
    write_json(
        quality,
        {
            "rows": [
                {
                    "evidence_id": "rksi",
                    "icao": "RKSI",
                    "city": "Seoul",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 27,
                    "quality_verdict": "paper_to_micro_live_candidate",
                    "quality_score": 95,
                    "source_grade": "B",
                    "entry_price": 0.2,
                    "max_future_price": 0.99,
                    "last_future_price": 0.99,
                    "future_quote_points": 5,
                }
            ]
        },
    )

    payload = build_payload(quality_json=quality, generated_at_utc="2026-06-01T00:00:00+00:00")

    assert payload["summary"]["primary_buyable_rows"] == 1
    assert payload["summary"]["primary_wins"] == 1
    assert payload["summary"]["primary_paper_pnl_usd"] == 3.5
    assert payload["rows"][0]["simulation_outcome"] == "primary_paper_win"


def test_entry_simulator_keeps_watch_zone_out_of_primary(tmp_path: Path) -> None:
    quality = tmp_path / "quality.json"
    write_json(
        quality,
        {
            "rows": [
                {
                    "evidence_id": "watch",
                    "icao": "LTAC",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "quality_verdict": "watch_priority",
                    "source_grade": "C",
                    "entry_price": 0.31,
                    "max_future_price": 0.94,
                    "future_quote_points": 4,
                }
            ]
        },
    )

    payload = build_payload(quality_json=quality)

    assert payload["summary"]["primary_buyable_rows"] == 0
    assert payload["summary"]["watch_buyable_rows"] == 1
    assert payload["rows"][0]["simulation_outcome"] == "watch_paper_win"


def test_entry_simulator_rejects_dust_training_rows(tmp_path: Path) -> None:
    quality = tmp_path / "quality.json"
    write_json(
        quality,
        {
            "rows": [
                {
                    "evidence_id": "dust",
                    "icao": "RJTT",
                    "strategy": "pre_peak_stall_upper_NO",
                    "side": "NO",
                    "quality_verdict": "training_only",
                    "source_grade": "B",
                    "entry_price": 0.002,
                    "max_future_price": 0.99,
                    "future_quote_points": 8,
                }
            ]
        },
    )

    payload = build_payload(quality_json=quality)

    assert payload["summary"]["primary_buyable_rows"] == 0
    assert payload["summary"]["watch_buyable_rows"] == 0
    assert payload["rows"][0]["simulation_outcome"] == "not_buyable_training"
