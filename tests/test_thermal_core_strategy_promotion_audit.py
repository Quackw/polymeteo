from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_strategy_promotion_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def yes_row(strategy: str, icao: str, pnl: float = 1.0) -> dict:
    return {
        "strategy": strategy,
        "icao": icao,
        "city": icao,
        "exit_status": "target_hit" if pnl > 0 else "stop_hit",
        "is_closed": True,
        "paper_pnl_usd": pnl,
    }


def test_strategy_promotion_marks_strong_yes_ladder_eligible(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed_early = tmp_path / "printed_early.json"
    upper_no_early = tmp_path / "upper_no_early.json"
    rows = [
        yes_row("yes_lp_ladder_hot_repricing", "EGLC", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EHAM", 1),
        yes_row("yes_lp_ladder_hot_repricing", "LFPB", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EDDM", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EPWA", 1),
        yes_row("yes_lp_ladder_hot_repricing", "LEMD", 1),
        yes_row("yes_lp_ladder_hot_repricing", "LIMC", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EFHK", -1),
    ]
    write_json(yes_exit, {"rows": rows})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more", "promotion_reason": "sample small"}})
    write_json(printed_early, {"summary": {"early_orders": 0}})
    write_json(upper_no_early, {"summary": {"early_orders": 0}})

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        printed_bucket_early_exit_json=printed_early,
        upper_no_early_exit_json=upper_no_early,
        generated_at_utc="2026-05-24T14:00:00+00:00",
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["yes_ladder_hot"]["promotion_verdict"] == "eligible_for_operator_live_review"
    assert by_class["yes_ladder_hot"]["win_rate_closed"] == 0.875
    assert payload["summary"]["eligible_for_operator_live_review"] == 1


def test_strategy_promotion_blocks_missing_quote_heavy_sample(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed_early = tmp_path / "printed_early.json"
    upper_no_early = tmp_path / "upper_no_early.json"
    rows = [
        {
            "strategy": "yes_lp_confirmed_bucket_repricing",
            "icao": f"E{i}",
            "exit_status": "pending_timeout_quote_missing",
            "is_closed": False,
        }
        for i in range(6)
    ]
    rows.extend(yes_row("yes_lp_confirmed_bucket_repricing", f"W{i}", 1) for i in range(4))
    write_json(yes_exit, {"rows": rows})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more"}})
    write_json(printed_early, {"summary": {"early_orders": 0}})
    write_json(upper_no_early, {"summary": {"early_orders": 0}})

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        printed_bucket_early_exit_json=printed_early,
        upper_no_early_exit_json=upper_no_early,
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["confirmed_bucket_lag"]["promotion_verdict"] == "collect_quote_coverage"
    assert "missing quote ratio too high" in by_class["confirmed_bucket_lag"]["promotion_reason"]


def test_strategy_promotion_carries_pre_peak_verdict(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed_early = tmp_path / "printed_early.json"
    upper_no_early = tmp_path / "upper_no_early.json"
    write_json(yes_exit, {"rows": []})
    write_json(printed_early, {"summary": {"early_orders": 0}})
    write_json(upper_no_early, {"summary": {"early_orders": 0}})
    write_json(
        pre_peak,
        {
            "summary": {
                "rows": 8,
                "closed": 8,
                "wins": 7,
                "losses": 1,
                "pending": 0,
                "city_count": 6,
                "win_rate": 0.875,
                "paper_pnl_usd": 6.0,
                "promotion_verdict": "eligible_for_operator_live_review",
                "promotion_reason": "sample and win rate support a manual promotion discussion",
            }
        },
    )

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        printed_bucket_early_exit_json=printed_early,
        upper_no_early_exit_json=upper_no_early,
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["pre_peak_stall_upper_NO"]["promotion_verdict"] == "eligible_for_operator_live_review"
    assert by_class["pre_peak_stall_upper_NO"]["paper_pnl_usd"] == 6.0


def test_strategy_promotion_adds_printed_bucket_yes_lp_verdict(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed_early = tmp_path / "printed_early.json"
    upper_no_early = tmp_path / "upper_no_early.json"
    rows = [
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "EGLC", 1),
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "EHAM", 1),
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "LFPB", 1),
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "EDDM", 1),
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "EPWA", 1),
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "LEMD", 1),
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "LIMC", 1),
        yes_row("yes_lp_printed_bucket_market_lag_repricing", "EFHK", -1),
    ]
    write_json(yes_exit, {"rows": rows})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more"}})
    write_json(printed_early, {"summary": {"early_orders": 0}})
    write_json(upper_no_early, {"summary": {"early_orders": 0}})

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        printed_bucket_early_exit_json=printed_early,
        upper_no_early_exit_json=upper_no_early,
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["printed_bucket_market_lag"]["promotion_verdict"] == "eligible_for_operator_live_review"
    assert by_class["printed_bucket_market_lag"]["win_rate_closed"] == 0.875


def test_strategy_promotion_adds_printed_bucket_early_verdict(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed_early = tmp_path / "printed_early.json"
    upper_no_early = tmp_path / "upper_no_early.json"
    write_json(yes_exit, {"rows": []})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more"}})
    write_json(upper_no_early, {"summary": {"early_orders": 0}})
    write_json(
        printed_early,
        {
            "summary": {
                "early_orders": 8,
                "closed": 8,
                "wins": 7,
                "losses_or_flat": 1,
                "pending": 0,
                "missing_quote_rows": 0,
                "city_count": 4,
                "win_rate_closed": 0.875,
                "paper_pnl_usd": 3.25,
            }
        },
    )

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        printed_bucket_early_exit_json=printed_early,
        upper_no_early_exit_json=upper_no_early,
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["printed_bucket_market_lag_early"]["promotion_verdict"] == "eligible_for_operator_live_review"
    assert by_class["printed_bucket_market_lag_early"]["win_rate_closed"] == 0.875


def test_strategy_promotion_adds_upper_no_early_verdict(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed_early = tmp_path / "printed_early.json"
    upper_no_early = tmp_path / "upper_no_early.json"
    write_json(yes_exit, {"rows": []})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more"}})
    write_json(printed_early, {"summary": {"early_orders": 0}})
    write_json(
        upper_no_early,
        {
            "summary": {
                "early_orders": 9,
                "closed": 9,
                "wins": 7,
                "losses_or_flat": 2,
                "pending": 0,
                "missing_quote_rows": 0,
                "city_count": 5,
                "win_rate_closed": 0.7778,
                "paper_pnl_usd": 4.5,
            }
        },
    )

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        printed_bucket_early_exit_json=printed_early,
        upper_no_early_exit_json=upper_no_early,
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["upper_bucket_NO_lag_early"]["promotion_verdict"] == "eligible_for_operator_live_review"
    assert by_class["upper_bucket_NO_lag_early"]["win_rate_closed"] == 0.7778


def test_strategy_promotion_allows_broad_upper_no_baseline_when_strict_cap_sample_is_small(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    printed_early = tmp_path / "printed_early.json"
    upper_no_early = tmp_path / "upper_no_early.json"
    upper_no_critical = tmp_path / "upper_no_critical.json"
    rows = [
        {
            "order_key": f"win-{i}",
            "icao": f"K{i % 12:03d}",
            "thermal_core_label": "post_peak_upper_NO",
            "is_closed": True,
            "exit_status": "target_hit",
            "paper_pnl_usd": 1.0,
        }
        for i in range(79)
    ]
    rows.extend(
        {
            "order_key": f"loss-{i}",
            "icao": f"K{i % 12:03d}",
            "thermal_core_label": "post_peak_upper_NO",
            "is_closed": True,
            "exit_status": "stop_hit",
            "paper_pnl_usd": -0.1,
        }
        for i in range(11)
    )
    write_json(yes_exit, {"rows": []})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more"}})
    write_json(printed_early, {"summary": {"early_orders": 0}})
    write_json(
        upper_no_early,
        {
            "summary": {
                "early_orders": 139,
                "closed": 48,
                "wins": 33,
                "losses_or_flat": 15,
                "pending": 91,
                "missing_quote_rows": 90,
                "city_count": 12,
                "win_rate_closed": 0.6875,
                "paper_pnl_usd": 1405.84,
            },
            "rows": rows,
        },
    )
    write_json(
        upper_no_critical,
        {
            "upper_no": {
                "closed": 90,
                "early_orders": 90,
                "losses_or_flat": 11,
                "paper_pnl_usd": 3058.9376,
                "pending": 0,
                "win_rate_closed": 0.8778,
                "wins": 79,
            }
        },
    )

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        printed_bucket_early_exit_json=printed_early,
        upper_no_early_exit_json=upper_no_early,
        upper_no_critical_runner_status_json=upper_no_critical,
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    upper_no = by_class["upper_bucket_NO_lag_early"]
    assert upper_no["promotion_verdict"] == "eligible_for_operator_live_review"
    assert "broad Upper NO evidence supports live review" in upper_no["promotion_reason"]
    assert "adjacent-bucket" in upper_no["promotion_reason"]
    assert upper_no["closed"] == 90
    assert upper_no["wins"] == 79
    assert upper_no["losses_or_flat"] == 11
    assert upper_no["pending"] == 0
