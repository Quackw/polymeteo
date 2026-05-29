from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_quote_exit_bridge_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_bridge_audit_separates_fresh_and_legacy_missing_quotes(tmp_path: Path) -> None:
    yes = tmp_path / "yes.json"
    empty = tmp_path / "empty.json"
    write_json(
        yes,
        {
            "rows": [
                {
                    "timestamp_utc": "2026-05-29T10:00:00+00:00",
                    "strategy": "yes_lp_ladder_hot_repricing",
                    "exit_status": "pending_timeout_quote_missing",
                },
                {
                    "timestamp_utc": "2026-05-23T10:00:00+00:00",
                    "strategy": "yes_lp_ladder_hot_repricing",
                    "exit_status": "pending_timeout_quote_missing",
                },
            ]
        },
    )
    write_json(empty, {"rows": []})

    payload = build_payload(
        yes_lp_exit_json=yes,
        bucket_flip_exit_json=empty,
        printed_early_exit_json=empty,
        upper_no_early_exit_json=empty,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["bridge_action"] == "repair_live_quote_capture"
    assert row["fresh_missing_quote_rows"] == 1
    assert row["legacy_missing_quote_rows"] == 1
    assert payload["summary"]["fresh_missing_quote_rows"] == 1
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_bridge_audit_marks_old_missing_quotes_as_backfill_needed(tmp_path: Path) -> None:
    yes = tmp_path / "yes.json"
    empty = tmp_path / "empty.json"
    write_json(
        yes,
        {
            "rows": [
                {
                    "timestamp_utc": "2026-05-23T10:00:00+00:00",
                    "strategy": "yes_lp_printed_bucket_market_lag_repricing",
                    "exit_status": "pending_timeout_quote_missing",
                }
            ]
        },
    )
    write_json(empty, {"rows": []})

    payload = build_payload(
        yes_lp_exit_json=yes,
        bucket_flip_exit_json=empty,
        printed_early_exit_json=empty,
        upper_no_early_exit_json=empty,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["bridge_action"] == "historical_quote_backfill_or_quarantine"
    assert payload["summary"]["historical_backfill_needed"] == [
        "yes_lp_printed_bucket_market_lag_repricing"
    ]


def test_bridge_audit_marks_closed_positive_strategy_for_filter_review(tmp_path: Path) -> None:
    upper = tmp_path / "upper.json"
    empty = tmp_path / "empty.json"
    write_json(empty, {"rows": []})
    write_json(
        upper,
        {
            "rows": [
                {
                    "timestamp_utc": "2026-05-29T09:00:00+00:00",
                    "strategy": "upper_bucket_NO_lag_early",
                    "exit_status": "target_hit",
                    "is_closed": True,
                    "paper_pnl_usd": 1.0,
                }
                for _ in range(8)
            ]
        },
    )

    payload = build_payload(
        yes_lp_exit_json=empty,
        bucket_flip_exit_json=empty,
        printed_early_exit_json=empty,
        upper_no_early_exit_json=upper,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["bridge_action"] == "ready_for_strategy_filter_review"
    assert payload["summary"]["ready_for_strategy_filter_review"] == ["upper_bucket_NO_lag_early"]
