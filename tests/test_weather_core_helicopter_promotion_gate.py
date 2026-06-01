from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_helicopter_promotion_gate import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_promotion_gate_allows_clean_primary_pair_to_rehearsal(tmp_path: Path) -> None:
    entry_sim = tmp_path / "entry.json"
    write_json(
        entry_sim,
        {
            "rows": [
                {
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 23,
                    "source_grade": "B",
                    "entry_price": 0.12,
                    "paper_pnl_usd": 6.5,
                    "primary_buyable": True,
                    "watch_buyable": True,
                }
            ]
        },
    )

    payload = build_payload(entry_sim_json=entry_sim, generated_at_utc="2026-06-01T00:00:00+00:00")

    assert payload["summary"]["paper_live_rehearsal"] == 1
    assert payload["rows"][0]["verdict"] == "paper_live_rehearsal"
    assert payload["rows"][0]["blockers"] == []


def test_promotion_gate_blocks_source_c_from_money(tmp_path: Path) -> None:
    entry_sim = tmp_path / "entry.json"
    write_json(
        entry_sim,
        {
            "rows": [
                {
                    "icao": "KSEA",
                    "city": "Seattle",
                    "strategy": "printed_bucket_market_lag",
                    "side": "YES",
                    "source_grade": "C",
                    "entry_price": 0.03,
                    "paper_pnl_usd": 29.0,
                    "primary_buyable": True,
                    "watch_buyable": True,
                }
            ]
        },
    )

    payload = build_payload(entry_sim_json=entry_sim)

    assert payload["summary"]["paper_live_rehearsal"] == 0
    assert payload["rows"][0]["verdict"] == "blocked_for_money"
    assert payload["rows"][0]["blockers"] == ["source_not_money_ready:C"]


def test_promotion_gate_keeps_watch_pair_out_of_rehearsal(tmp_path: Path) -> None:
    entry_sim = tmp_path / "entry.json"
    write_json(
        entry_sim,
        {
            "rows": [
                {
                    "icao": "LTAC",
                    "city": "Ankara",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "source_grade": "B",
                    "entry_price": 0.31,
                    "paper_pnl_usd": 1.9,
                    "primary_buyable": False,
                    "watch_buyable": True,
                }
            ]
        },
    )

    payload = build_payload(entry_sim_json=entry_sim)

    assert payload["summary"]["watch_only"] == 1
    assert payload["rows"][0]["verdict"] == "watch_only"
    assert "no_primary_buyable_rows:0" in payload["rows"][0]["blockers"]
