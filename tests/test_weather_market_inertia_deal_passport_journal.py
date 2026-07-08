from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_deal_passport_journal import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_deal_passport_journal_appends_complete_snapshot_once(tmp_path: Path) -> None:
    fast_quote = tmp_path / "fast_quote.json"
    journal = tmp_path / "passport.jsonl"
    write_json(
        fast_quote,
        {
            "generated_at_utc": "2026-07-09T10:00:00+00:00",
            "rows": [
                {
                    "icao": "LEMD",
                    "local_date": "2026-07-09",
                    "strategy": "pre_peak_stall_upper_NO",
                    "side": "NO",
                    "strategy_bucket": 35,
                    "weather_primary_bucket": 34,
                    "entry_no_price": 0.012,
                    "best_no_ask": 0.012,
                    "no_pool_size": 1200.0,
                    "no_token_id": "no-token",
                    "snapshot_at_utc": "2026-07-09T10:01:00+00:00",
                    "seed_signal_status": "watch",
                    "seed_timing_label": "entry_window",
                    "quote_status": "ok",
                    "radar_status": "cheap_no_visible",
                }
            ],
        },
    )

    payload = build_payload(
        output_jsonl=journal,
        source_files=(("fast_quote_radar", fast_quote),),
        generated_at_utc="2026-07-09T10:02:00+00:00",
    )
    again = build_payload(
        output_jsonl=journal,
        source_files=(("fast_quote_radar", fast_quote),),
        generated_at_utc="2026-07-09T10:03:00+00:00",
    )

    assert payload["summary"]["appended_rows"] == 1
    assert payload["summary"]["complete_entry_passport_rows"] == 1
    assert payload["summary"]["top_missing_entry_fields"] == {}
    assert again["summary"]["appended_rows"] == 0
    assert len(journal.read_text(encoding="utf-8").splitlines()) == 1
    row = json.loads(journal.read_text(encoding="utf-8").strip())
    assert row["assessment_lane"] == "research_only"
    assert row["entry_passport_status"] == "complete_entry_passport"
    assert row["research_only_reasons"] == ["settlement_pending_or_missing"]
    assert row["signal_time_utc"] == "2026-07-09T10:01:00+00:00"
    assert row["quote_time_utc"] == "2026-07-09T10:01:00+00:00"
    assert row["no_token_id"] == "no-token"
