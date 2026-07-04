from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_cheap_after_cancel_board import build_payload


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def radar_row(**overrides: object) -> dict:
    row = {
        "snapshot_at_utc": "2026-07-04T08:00:00+00:00",
        "radar_status": "no_not_cheap_now",
        "radar_target_source": "expensive_seed_probe",
        "icao": "WSSS",
        "local_date": "2026-07-04",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 33,
        "weather_primary_bucket": 32,
        "entry_no_price": 0.59,
        "best_no_ask": 0.59,
        "no_pool_size": 1600.0,
        "seed_signal_status": "cancelled",
        "seed_timing_label": "late_hold",
    }
    row.update(overrides)
    return row


def test_cheap_after_cancel_board_finds_late_cheap_wsss_pattern(tmp_path: Path) -> None:
    jsonl = tmp_path / "radar.jsonl"
    append_jsonl(
        jsonl,
        [
            radar_row(snapshot_at_utc="2026-07-04T08:00:00+00:00", entry_no_price=0.59, best_no_ask=0.59),
            radar_row(snapshot_at_utc="2026-07-04T08:08:00+00:00", entry_no_price=0.025, best_no_ask=0.025),
            radar_row(
                snapshot_at_utc="2026-07-04T08:20:00+00:00",
                radar_status="cheap_no_visible",
                entry_no_price=0.019,
                best_no_ask=0.019,
                no_pool_size=1491.0,
            ),
        ],
    )

    payload = build_payload(
        fast_quote_radar_jsonl=jsonl,
        generated_at_utc="2026-07-04T08:30:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["cheap_after_cancel_rows"] == 1
    assert payload["summary"]["by_pattern"] == {"cheap_after_already_cancelled_sequence": 1}
    row = payload["rows"][0]
    assert row["icao"] == "WSSS"
    assert row["first_snapshot_price"] == 0.59
    assert row["first_cheap_price"] == 0.019
    assert row["minutes_from_first_to_cheap"] == 20.0
    assert row["min_price_before_cheap"] == 0.025
    assert row["max_no_pool_size_at_cheap"] == 1491.0
    assert row["next_action"] == "audit signal cancellation versus late cheap repricing; keep read-only and do not promote"


def test_cheap_after_cancel_board_ignores_never_cheap_cases(tmp_path: Path) -> None:
    jsonl = tmp_path / "radar.jsonl"
    append_jsonl(jsonl, [radar_row(entry_no_price=0.59), radar_row(snapshot_at_utc="2026-07-04T08:08:00+00:00", entry_no_price=0.025)])

    payload = build_payload(fast_quote_radar_jsonl=jsonl)

    assert payload["summary"]["rows"] == 0
    assert payload["summary"]["cheap_after_cancel_rows"] == 0
