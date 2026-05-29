from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_strategy_evolution_lab import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_strategy_evolution_restarts_legacy_yes_with_clean_journal(tmp_path: Path) -> None:
    bridge = tmp_path / "bridge.json"
    bucket = tmp_path / "bucket.json"
    empty = tmp_path / "empty.json"
    write_json(
        bridge,
        {
            "rows": [
                {
                    "report": "yes_lp_exit_monitor",
                    "strategy": "yes_lp_ladder_hot_repricing",
                    "bridge_action": "historical_quote_backfill_or_quarantine",
                    "closed": 0,
                    "wins": 0,
                    "losses_or_flat": 0,
                    "pending": 10,
                    "paper_pnl_usd": 0,
                }
            ]
        },
    )
    write_json(bucket, {"summary": {}})
    write_json(empty, {})

    payload = build_payload(
        bridge_json=bridge,
        bucket_flip_scoreboard_json=bucket,
        yes_subtype_json=empty,
        pattern_inventory_json=empty,
    )

    row = payload["rows"][0]
    assert row["mutation"] == "v2_restart_with_clean_quote_journal"
    assert row["live_policy"] == "paper_only"
    assert payload["summary"]["top_v2_restarts"] == ["yes_lp_ladder_hot_repricing"]
    assert payload["real_polymarket_order_sent"] is False


def test_strategy_evolution_tightens_weak_bucket_flip_scoreboard(tmp_path: Path) -> None:
    bridge = tmp_path / "bridge.json"
    bucket = tmp_path / "bucket.json"
    empty = tmp_path / "empty.json"
    write_json(
        bridge,
        {
            "rows": [
                {
                    "report": "bucket_flip_exit_monitor",
                    "strategy": "bucket_flip_printed_YES",
                    "bridge_action": "ready_for_strategy_filter_review",
                    "closed": 100,
                    "wins": 45,
                    "losses_or_flat": 55,
                    "pending": 10,
                    "paper_pnl_usd": -2.0,
                }
            ]
        },
    )
    write_json(
        bucket,
        {
            "family_rows": [
                {
                    "name": "bucket_flip_printed_YES",
                    "closed": 100,
                    "win_rate_closed": 0.45,
                    "paper_pnl_usd": -2.0,
                }
            ]
        },
    )
    write_json(empty, {})

    payload = build_payload(
        bridge_json=bridge,
        bucket_flip_scoreboard_json=bucket,
        yes_subtype_json=empty,
        pattern_inventory_json=empty,
    )

    row = payload["rows"][0]
    assert row["mutation"] == "tighten_filters_before_more_entries"
    assert row["live_policy"] == "research_only"
    assert payload["summary"]["research_only"] == ["bucket_flip_printed_YES"]


def test_strategy_evolution_prioritizes_positive_filter_review(tmp_path: Path) -> None:
    bridge = tmp_path / "bridge.json"
    bucket = tmp_path / "bucket.json"
    empty = tmp_path / "empty.json"
    write_json(
        bridge,
        {
            "rows": [
                {
                    "report": "bucket_flip_exit_monitor",
                    "strategy": "bucket_flip_upper_NO_reversal",
                    "bridge_action": "ready_for_strategy_filter_review",
                    "closed": 42,
                    "wins": 30,
                    "losses_or_flat": 12,
                    "pending": 2,
                    "paper_pnl_usd": 5.0,
                }
            ]
        },
    )
    write_json(
        bucket,
        {
            "family_rows": [
                {
                    "name": "bucket_flip_upper_NO_reversal",
                    "closed": 42,
                    "win_rate_closed": 0.71,
                    "paper_pnl_usd": 5.0,
                }
            ]
        },
    )
    write_json(empty, {})

    payload = build_payload(
        bridge_json=bridge,
        bucket_flip_scoreboard_json=bucket,
        yes_subtype_json=empty,
        pattern_inventory_json=empty,
    )

    row = payload["rows"][0]
    assert row["mutation"] == "filter_review"
    assert row["priority"] == 90
    assert payload["summary"]["top_filter_reviews"] == ["bucket_flip_upper_NO_reversal"]
