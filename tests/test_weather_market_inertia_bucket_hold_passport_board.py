from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_bucket_hold_passport_board import build_payload, render_markdown


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def row(**overrides: object) -> dict:
    item = {
        "icao": "OPKC",
        "local_date": "2026-07-04",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 36,
        "brain_primary_bucket": 35,
        "weather_primary_bucket": 35,
        "brain_verdict": "brain_bucket_hold_market_catchup",
        "weather_brain_gate": "weather_brain_bucket_hold_supported",
        "entry_passport_status": "complete_entry_passport",
        "assessment_lane": "main_assessment_ready",
        "closeout_status": "raw_watch_win",
        "entry_no_price": 0.022,
        "best_no_ask": 0.022,
        "no_pool_size": 50.0,
        "paper_pnl_usd": 48.0,
        "missing_entry_passport_fields": [],
    }
    item.update(overrides)
    return item


def test_bucket_hold_passport_board_counts_complete_and_main_ready_rows(tmp_path: Path) -> None:
    deal = tmp_path / "deal.json"
    journal = tmp_path / "journal.jsonl"
    alignment = tmp_path / "alignment.json"
    write_json(
        alignment,
        {
            "rows": [
                row(),
                row(icao="LTFM", strategy_bucket=25, brain_primary_bucket=26, weather_primary_bucket=26),
                row(icao="EFHK", weather_brain_gate="weather_brain_contradicts_strategy"),
            ]
        },
    )
    write_json(
        deal,
        {
            "rows": [
                row(),
                row(icao="LTFM", strategy_bucket=25, brain_primary_bucket=26, weather_primary_bucket=26),
                row(icao="EFHK", weather_brain_gate="weather_brain_contradicts_strategy"),
            ]
        },
    )
    write_jsonl(journal, [row(entry_passport_status="incomplete_entry_passport", missing_entry_passport_fields=["no_pool_size"])])

    payload = build_payload(
        deal_passport_json=deal,
        passport_journal_jsonl=journal,
        strategy_alignment_json=alignment,
        generated_at_utc="2026-07-04T08:00:00+00:00",
    )

    summary = payload["summary"]
    assert summary["target_strategy_alignment_rows"] == 1
    assert summary["passport_rows"] == 1
    assert summary["complete_entry_passport_rows"] == 1
    assert summary["main_assessment_ready_rows"] == 1
    assert summary["closed_rows"] == 1
    assert summary["trusted_bucket_hold_paper_pnl_usd"] == 48.0
    assert summary["rows_to_10_complete_entry"] == 9
    assert summary["rows_to_20_complete_entry"] == 19
    assert payload["rows"][0]["icao"] == "OPKC"
    assert "Bucket-Hold Passport Board" in render_markdown(payload)

