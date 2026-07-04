from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_realistic_fill_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def quote_row(**overrides: object) -> dict:
    row = {
        "capture_status": "blocked_late_hold",
        "capture_blocker_reason": "late_hold:not_active",
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "local_date": "2026-06-29",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "entry_no_price": 0.0045,
        "best_no_ask": 0.007,
        "no_pool_size": 100.0,
        "no_token_id": "no-1",
    }
    row.update(overrides)
    return row


def closeout_row(**overrides: object) -> dict:
    row = {
        "raw_watch_case_key": "ZGSZ|2026-06-29|pre_peak_stall_upper_NO|NO|32",
        "closeout_status": "raw_watch_win",
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "local_date": "2026-06-29",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "truth_bucket": 31,
        "entry_no_price": 0.0045,
        "paper_pnl_usd": 221.2222,
        "best_no_ask": 0.007,
        "no_pool_size": 100.0,
        "no_token_id": "no-1",
    }
    row.update(overrides)
    return row


def test_realistic_fill_marks_proven_direction_and_fill(tmp_path: Path) -> None:
    quote = tmp_path / "quote.json"
    closeout = tmp_path / "closeout.json"
    write_json(quote, {"rows": []})
    write_json(closeout, {"rows": [closeout_row()]})

    payload = build_payload(
        quote_capture_json=quote,
        raw_closeout_json=closeout,
        generated_at_utc="2026-06-29T09:00:00+00:00",
    )

    assert payload["summary"]["proven_direction_and_fill_rows"] == 1
    assert payload["summary"]["fill_plausible_wait_truth_rows"] == 0
    assert payload["rows"][0]["evidence_status"] == "proven_direction_and_fill"
    assert payload["rows"][0]["fill_status"] == "fill_plausible"


def test_realistic_fill_surfaces_wait_truth_quote_row(tmp_path: Path) -> None:
    quote = tmp_path / "quote.json"
    closeout = tmp_path / "closeout.json"
    write_json(quote, {"rows": [quote_row()]})
    write_json(closeout, {"rows": []})

    payload = build_payload(
        quote_capture_json=quote,
        raw_closeout_json=closeout,
        generated_at_utc="2026-06-29T09:00:00+00:00",
    )

    assert payload["summary"]["proven_direction_and_fill_rows"] == 0
    assert payload["summary"]["fill_plausible_wait_truth_rows"] == 1
    assert payload["rows"][0]["evidence_status"] == "fill_plausible_wait_truth"
    assert payload["rows"][0]["direction_status"] == "quote_only_pending_truth"


def test_realistic_fill_keeps_direction_win_unproven_without_book(tmp_path: Path) -> None:
    quote = tmp_path / "quote.json"
    closeout = tmp_path / "closeout.json"
    write_json(quote, {"rows": []})
    write_json(
        closeout,
        {
            "rows": [
                closeout_row(
                    best_no_ask=None,
                    no_pool_size=None,
                    no_token_id=None,
                )
            ]
        },
    )

    payload = build_payload(
        quote_capture_json=quote,
        raw_closeout_json=closeout,
        generated_at_utc="2026-06-29T09:00:00+00:00",
    )

    assert payload["summary"]["direction_win_fill_unproven_rows"] == 1
    assert payload["summary"]["unproven_win_repair_lanes"] == {"capture_full_book_snapshot": 1}
    assert payload["rows"][0]["evidence_status"] == "direction_win_fill_unproven"
    assert payload["rows"][0]["fill_status"] == "missing_book_snapshot"
    assert payload["rows"][0]["repair_lane"] == "capture_full_book_snapshot"


def test_realistic_fill_marks_historical_no_book_as_unrecoverable(tmp_path: Path) -> None:
    quote = tmp_path / "quote.json"
    closeout = tmp_path / "closeout.json"
    write_json(quote, {"rows": []})
    write_json(
        closeout,
        {
            "rows": [
                closeout_row(
                    best_no_ask=None,
                    no_pool_size=None,
                    no_token_id=None,
                )
            ]
        },
    )

    payload = build_payload(
        quote_capture_json=quote,
        raw_closeout_json=closeout,
        generated_at_utc="2026-06-30T09:00:00+00:00",
    )

    assert payload["summary"]["direction_win_fill_unproven_rows"] == 1
    assert payload["summary"]["historical_no_book_unrecoverable_rows"] == 1
    assert payload["summary"]["active_capture_full_book_rows"] == 0
    assert payload["summary"]["unproven_win_repair_lanes"] == {"do_not_recover_historical_no_book": 1}
    assert payload["rows"][0]["fill_status"] == "historical_missing_book_unrecoverable"
    assert payload["rows"][0]["repair_lane"] == "do_not_recover_historical_no_book"


def test_realistic_fill_marks_historical_missing_depth_as_unrecoverable(tmp_path: Path) -> None:
    quote = tmp_path / "quote.json"
    closeout = tmp_path / "closeout.json"
    write_json(quote, {"rows": []})
    write_json(
        closeout,
        {
            "rows": [
                closeout_row(
                    no_pool_size=None,
                    best_no_ask=0.999,
                    no_token_id="no-1",
                )
            ]
        },
    )

    payload = build_payload(
        quote_capture_json=quote,
        raw_closeout_json=closeout,
        generated_at_utc="2026-06-30T09:00:00+00:00",
    )

    assert payload["summary"]["direction_win_fill_unproven_rows"] == 1
    assert payload["summary"]["historical_no_depth_unrecoverable_rows"] == 1
    assert payload["summary"]["active_capture_no_depth_rows"] == 0
    assert payload["summary"]["unproven_win_repair_lanes"] == {"do_not_recover_historical_no_depth": 1}
    assert payload["rows"][0]["fill_status"] == "historical_missing_depth_unrecoverable"
    assert payload["rows"][0]["repair_lane"] == "do_not_recover_historical_no_depth"


def test_realistic_fill_marks_historical_reprice_as_unrecoverable(tmp_path: Path) -> None:
    quote = tmp_path / "quote.json"
    closeout = tmp_path / "closeout.json"
    write_json(quote, {"rows": []})
    write_json(closeout, {"rows": [closeout_row(best_no_ask=0.999, no_pool_size=100.0)]})

    payload = build_payload(
        quote_capture_json=quote,
        raw_closeout_json=closeout,
        generated_at_utc="2026-06-30T09:00:00+00:00",
    )

    assert payload["summary"]["historical_repriced_unrecoverable_rows"] == 1
    assert payload["summary"]["active_capture_before_reprice_rows"] == 0
    assert payload["summary"]["unproven_win_repair_lanes"] == {"do_not_recover_historical_reprice": 1}
    assert payload["rows"][0]["fill_status"] == "historical_repriced_unrecoverable"


def test_realistic_fill_marks_historical_thin_depth_as_unrecoverable(tmp_path: Path) -> None:
    quote = tmp_path / "quote.json"
    closeout = tmp_path / "closeout.json"
    write_json(quote, {"rows": []})
    write_json(closeout, {"rows": [closeout_row(best_no_ask=0.007, no_pool_size=0.25)]})

    payload = build_payload(
        quote_capture_json=quote,
        raw_closeout_json=closeout,
        generated_at_utc="2026-06-30T09:00:00+00:00",
    )

    assert payload["summary"]["historical_thin_depth_unrecoverable_rows"] == 1
    assert payload["summary"]["active_thin_depth_rows"] == 0
    assert payload["summary"]["unproven_win_repair_lanes"] == {"do_not_recover_historical_thin_depth": 1}
    assert payload["rows"][0]["fill_status"] == "historical_thin_depth_unrecoverable"
