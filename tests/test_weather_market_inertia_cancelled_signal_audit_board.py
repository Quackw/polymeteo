from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_cancelled_signal_audit_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_cancelled_signal_audit_collects_book_after_cancel_rows(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    radar = tmp_path / "radar.json"
    no_entry = tmp_path / "no_entry.json"
    write_json(early, {"rows": []})
    write_json(
        radar,
        {
            "rows": [
                {
                    "radar_status": "no_not_cheap_now",
                    "icao": "LEMD",
                    "city": "Madrid",
                    "local_date": "2026-07-05",
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 39,
                    "weather_primary_bucket": 38,
                    "entry_no_price": 0.49,
                    "best_no_ask": 0.49,
                    "no_pool_size": 4618.4,
                    "no_token_id": "no-1",
                    "seed_signal_status": "cancelled",
                    "seed_timing_label": "watch_only",
                    "seed_paper_permission": "paper_blocked_by_signal_state",
                }
            ]
        },
    )
    write_json(no_entry, {"rows": []})

    payload = build_payload(
        early_watch_json=early,
        fast_quote_radar_json=radar,
        no_entry_json=no_entry,
        generated_at_utc="2026-07-05T10:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["book_rows"] == 1
    assert payload["summary"]["depth_rows"] == 1
    assert payload["summary"]["by_reason"] == {"repriced_after_cancel": 1}
    assert payload["summary"]["window_plan"][0]["top_icaos"] == ["LEMD"]
    assert payload["rows"][0]["recommended_kyiv_watch_window"] == "10:00-16:00 Kyiv"


def test_cancelled_signal_audit_includes_no_entry_frontier_rows(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    radar = tmp_path / "radar.json"
    no_entry = tmp_path / "no_entry.json"
    write_json(early, {"rows": []})
    write_json(radar, {"rows": []})
    write_json(
        no_entry,
        {
            "rows": [
                {
                    "frontier_blocker": "signal_cancelled_or_not_active",
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "local_date": "2026-07-06",
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 27,
                    "entry_no_price": 0.565,
                    "preflip_signal_status": "cancelled",
                }
            ]
        },
    )

    payload = build_payload(
        early_watch_json=early,
        fast_quote_radar_json=radar,
        no_entry_json=no_entry,
        generated_at_utc="2026-07-06T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["by_source"] == {"no_entry_frontier": 1}
    assert payload["summary"]["by_reason"] == {"frontier_signal_cancelled_or_not_active": 1}
