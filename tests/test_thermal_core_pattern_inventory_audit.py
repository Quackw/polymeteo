from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_pattern_inventory_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_pattern_inventory_counts_early_exit_patterns(tmp_path: Path) -> None:
    candidates = tmp_path / "candidates.json"
    printed_exec = tmp_path / "printed_exec.json"
    printed_exit = tmp_path / "printed_exit.json"
    upper_exec = tmp_path / "upper_exec.json"
    upper_exit = tmp_path / "upper_exit.json"
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    promotion = tmp_path / "promotion.json"
    near = tmp_path / "near.json"
    write_json(
        candidates,
        {
            "rows": [
                {"thermal_core_label": "printed_bucket_market_lag", "icao": "LIMC", "bucket_c": 30},
                {"thermal_core_label": "post_peak_upper_NO", "icao": "KSEA", "bucket_c": 64, "thermal_core_bucket_display": "64-65°F"},
                {"thermal_core_label": "yes_ladder_hot", "icao": "LFPB", "bucket_c": 31},
            ]
        },
    )
    write_json(printed_exec, {"summary": {"candidates_seen": 1, "actionable_shadow": 1, "early_orders_new": 1}})
    write_json(
        printed_exit,
        {
            "summary": {
                "early_orders": 4,
                "closed": 4,
                "wins": 3,
                "losses_or_flat": 1,
                "pending": 0,
                "missing_quote_rows": 0,
                "city_count": 3,
                "win_rate_closed": 0.75,
                "paper_pnl_usd": 12.5,
            }
        },
    )
    write_json(upper_exec, {"summary": {"candidates_seen": 2, "actionable_shadow": 2, "early_orders_new": 2}})
    write_json(
        upper_exit,
        {
            "summary": {
                "early_orders": 2,
                "closed": 1,
                "wins": 1,
                "losses_or_flat": 0,
                "pending": 1,
                "missing_quote_rows": 0,
                "city_count": 2,
                "win_rate_closed": 1.0,
                "paper_pnl_usd": 37.0,
            }
        },
    )
    write_json(
        yes_exit,
        {
            "rows": [
                {
                    "strategy": "yes_lp_printed_bucket_market_lag_repricing",
                    "icao": "LIMC",
                    "is_closed": True,
                    "paper_pnl_usd": 1.5,
                },
                {
                    "strategy": "yes_lp_printed_bucket_market_lag_repricing",
                    "icao": "LFPG",
                    "is_closed": False,
                    "exit_status": "pending",
                },
            ]
        },
    )
    write_json(
        pre_peak,
        {"summary": {"rows": 1, "closed": 1, "wins": 1, "losses": 0, "pending": 0, "paper_pnl_usd": 0.75}},
    )
    write_json(
        promotion,
        {
            "rows": [
                {
                    "class": "printed_bucket_market_lag_early",
                    "promotion_verdict": "collect_more",
                    "promotion_reason": "closed sample too small",
                },
                {
                    "class": "printed_bucket_market_lag",
                    "promotion_verdict": "collect_more",
                    "promotion_reason": "closed sample too small",
                },
                {
                    "class": "upper_bucket_NO_lag_early",
                    "promotion_verdict": "collect_more",
                    "promotion_reason": "closed sample too small",
                },
            ]
        },
    )
    write_json(near, {"rows": []})

    payload = build_payload(
        candidate_json=candidates,
        printed_executor_json=printed_exec,
        printed_exit_json=printed_exit,
        upper_no_executor_json=upper_exec,
        upper_no_exit_json=upper_exit,
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        promotion_json=promotion,
        near_deal_json=near,
        generated_at_utc="2026-05-24T19:10:00+00:00",
    )

    by_pattern = {row["pattern"]: row for row in payload["rows"]}
    assert payload["summary"]["patterns_tracked"] == 8
    assert payload["summary"]["patterns_with_early_executor"] == 3
    assert by_pattern["printed_bucket_market_lag_early"]["closed"] == 4
    assert by_pattern["printed_bucket_market_lag_early"]["status"] == "promising_collect_more"
    assert by_pattern["printed_bucket_market_lag_yes_lp"]["paper_entries"] == 2
    assert by_pattern["printed_bucket_market_lag_yes_lp"]["closed"] == 1
    assert by_pattern["pre_peak_stall_upper_NO"]["paper_pnl_usd"] == 0.75
    assert by_pattern["upper_bucket_NO_lag_early"]["pending"] == 1
    assert by_pattern["US_range_bucket_lag"]["detected_candidates"] == 1


def test_pattern_inventory_marks_quiet_when_no_evidence(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    write_json(empty, {"rows": []})

    payload = build_payload(
        candidate_json=empty,
        printed_executor_json=empty,
        printed_exit_json=empty,
        upper_no_executor_json=empty,
        upper_no_exit_json=empty,
        yes_lp_exit_json=empty,
        pre_peak_promotion_json=empty,
        promotion_json=empty,
        near_deal_json=empty,
    )

    assert payload["summary"]["active_patterns_today"] == 0
    assert {row["status"] for row in payload["rows"]} == {"quiet"}
