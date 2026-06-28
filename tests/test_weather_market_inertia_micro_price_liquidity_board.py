from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_micro_price_liquidity_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def closeout_row(**overrides: object) -> dict:
    row = {
        "raw_watch_case_key": "HKO|2026-06-26|pre_peak_stall_upper_NO|NO|32",
        "closeout_status": "raw_watch_win",
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-06-26",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "truth_bucket": 31,
        "entry_no_price": 0.005,
        "paper_pnl_usd": 199.0,
    }
    row.update(overrides)
    return row


def test_micro_price_without_book_marks_pnl_unverified(tmp_path: Path) -> None:
    closeout = tmp_path / "closeout.json"
    write_json(closeout, {"rows": [closeout_row()]})

    payload = build_payload(closeout_json=closeout, generated_at_utc="2026-06-28T07:00:00+00:00")

    assert payload["summary"]["micro_price_rows"] == 1
    assert payload["summary"]["liquidity_verified_rows"] == 0
    assert payload["summary"]["unverified_micro_price_rows"] == 1
    assert payload["summary"]["verified_pnl_usd"] == 0.0
    assert payload["summary"]["unverified_pnl_usd"] == 199.0
    assert payload["rows"][0]["liquidity_status"] == "micro_price_unverified_no_book"
    assert payload["rows"][0]["paper_pnl_liquidity_verified"] is False


def test_micro_price_with_depth_marks_pnl_plausible(tmp_path: Path) -> None:
    closeout = tmp_path / "closeout.json"
    write_json(
        closeout,
        {
            "rows": [
                closeout_row(
                    no_token_id="123",
                    best_no_ask=0.004,
                    no_pool_size=3.0,
                )
            ]
        },
    )

    payload = build_payload(closeout_json=closeout, generated_at_utc="2026-06-28T07:00:00+00:00")

    assert payload["summary"]["liquidity_verified_rows"] == 1
    assert payload["summary"]["unverified_micro_price_rows"] == 0
    assert payload["summary"]["verified_pnl_usd"] == 199.0
    assert payload["summary"]["unverified_pnl_usd"] == 0.0
    assert payload["rows"][0]["liquidity_status"] == "micro_price_liquidity_plausible"
    assert payload["rows"][0]["paper_pnl_liquidity_verified"] is True
