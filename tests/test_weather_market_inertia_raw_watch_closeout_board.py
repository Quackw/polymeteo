from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_raw_watch_closeout_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def raw_watch(**overrides: object) -> dict:
    row = {
        "watch_status": "raw_after_fact_watch",
        "watch_reason": "market_inertia_raw_after_fact_upper_no",
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-06-26",
        "strategy": "pre_peak_stall_upper_NO",
        "strategy_bucket": 32,
        "weather_primary_bucket": 31,
        "bucket_gap_above_primary": 1,
        "entry_no_price": 0.005,
        "liquidity_snapshot_status": "ok",
        "liquidity_snapshot_at_utc": "2026-06-26T06:50:03+00:00",
        "event_url": "https://polymarket.com/event/test",
        "yes_token_id": "yes-1",
        "no_token_id": "no-1",
        "best_yes_ask": 0.982,
        "best_no_ask": 0.004,
        "yes_pool_size": 10.0,
        "no_pool_size": 2.5,
        "paper_permission": "paper_blocked_after_fact_market_moved",
        "timing_label": "late_hold",
        "preflip_signal_status": "cancelled",
        "preflip_bucket_link_status": "candidate_aligned",
        "weather_brain_gate": "weather_brain_runner_supported",
        "quote_capture_status": "blocked_after_fact",
        "quote_capture_blocker_reason": "after_fact_market_moved",
    }
    row.update(overrides)
    return row


def fast_radar_watch(**overrides: object) -> dict:
    row = raw_watch(
        watch_status="fast_quote_radar_watch",
        watch_reason="market_inertia_fast_quote_upper_no",
        lane="fast_quote_radar",
        quote_capture_status="cheap_no_visible",
        quote_capture_blocker_reason="fresh cheap NO ask visible before closeout scoring",
        fast_quote_radar_target_key="HKO|2026-06-26|pre_peak_stall_upper_NO|NO|32",
        paper_permission=None,
        timing_label=None,
        preflip_signal_status=None,
    )
    row.update(overrides)
    return row


def truth(**overrides: object) -> dict:
    row = {
        "icao": "HKO",
        "local_date": "2026-06-26",
        "truth_bucket": 31,
        "truth_max_c": 31.4,
        "truth_source": "thermal_core_paper_order_closeout",
        "audit_verdict": "runner_up_hit",
        "detected_at_utc": "2026-06-27T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def test_raw_watch_closeout_scores_no_win(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": [raw_watch()]})
    write_json(truth_path, {"rows": [truth()]})

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-06-27T00:30:00+00:00",
    )

    assert payload["summary"]["closed_rows"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["summary"]["losses"] == 0
    assert payload["summary"]["paper_pnl_usd"] == 199.0
    assert payload["summary"]["sample_stage"] == "collect_to_10"
    assert payload["summary"]["rows_to_10"] == 9
    assert payload["summary"]["rows_to_25"] == 24
    assert payload["summary"]["rows_to_40"] == 39
    assert payload["rows"][0]["closeout_status"] == "raw_watch_win"
    assert payload["rows"][0]["no_token_id"] == "no-1"
    assert payload["rows"][0]["best_no_ask"] == 0.004
    assert payload["rows"][0]["no_pool_size"] == 2.5


def test_raw_watch_closeout_scores_no_loss(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": [raw_watch()]})
    write_json(truth_path, {"rows": [truth(truth_bucket=32)]})

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-06-27T00:30:00+00:00",
    )

    assert payload["summary"]["closed_rows"] == 1
    assert payload["summary"]["losses"] == 1
    assert payload["summary"]["paper_pnl_usd"] == -1.0
    assert payload["rows"][0]["closeout_status"] == "raw_watch_loss"


def test_raw_watch_closeout_scores_fast_radar_watch(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": [fast_radar_watch()]})
    write_json(truth_path, {"rows": [truth()]})

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-06-27T00:30:00+00:00",
    )

    assert payload["summary"]["wins"] == 1
    assert payload["summary"]["by_watch_status"]["fast_quote_radar_watch"] == 1
    assert payload["summary"]["by_watch_status_closeout"]["fast_quote_radar_watch"]["wins"] == 1
    assert payload["summary"]["by_watch_status_closeout"]["fast_quote_radar_watch"]["paper_pnl_usd"] == 199.0
    assert payload["rows"][0]["watch_status"] == "fast_quote_radar_watch"
    assert payload["rows"][0]["fast_quote_radar_target_key"] == "HKO|2026-06-26|pre_peak_stall_upper_NO|NO|32"


def test_raw_watch_closeout_preserves_previous_rows_when_current_empty(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": []})
    write_json(truth_path, {"rows": [truth()]})
    write_json(
        previous,
        {
            "rows": [
                {
                    **raw_watch(),
                    "raw_watch_case_key": "HKO|2026-06-26|pre_peak_stall_upper_NO|NO|32",
                    "first_seen_at_utc": "2026-06-26T07:04:22+00:00",
                    "last_seen_at_utc": "2026-06-26T13:20:13+00:00",
                    "closeout_status": "pending_truth",
                }
            ]
        },
    )

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-06-27T00:30:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["rows"][0]["first_seen_at_utc"] == "2026-06-26T07:04:22+00:00"


def test_raw_watch_closeout_marks_unconfirmed_pending_fast_radar_watch_stale(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": []})
    write_json(truth_path, {"rows": []})
    write_json(
        previous,
        {
            "rows": [
                {
                    **fast_radar_watch(),
                    "raw_watch_case_key": "HKO|2026-06-26|pre_peak_stall_upper_NO|NO|32",
                    "first_seen_at_utc": "2026-06-26T07:04:22+00:00",
                    "last_seen_at_utc": "2026-06-26T13:20:13+00:00",
                    "closeout_status": "pending_truth",
                }
            ]
        },
    )

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-06-27T00:30:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["rows"][0]["quote_capture_status"] == "stale_fast_quote_radar_watch"
    assert payload["rows"][0]["quote_capture_blocker_reason"] == "current fast radar no longer confirms live best NO ask"
