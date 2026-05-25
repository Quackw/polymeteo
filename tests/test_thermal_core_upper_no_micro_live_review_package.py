from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_micro_live_review_package import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def exit_row(icao: str, pnl: float = 1.0, status: str = "target_hit") -> dict:
    return {
        "strategy": "upper_bucket_NO_lag_early",
        "icao": icao,
        "city": icao,
        "is_closed": True,
        "exit_status": status,
        "thermal_core_label": "post_peak_upper_NO",
        "paper_pnl_usd": pnl,
        "entry_price": 0.2,
    }


def actionable_row(icao: str = "KSEA") -> dict:
    return {
        "early_executor_decision": "actionable_shadow",
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-25",
        "thermal_core_label": "post_peak_upper_NO",
        "side": "NO",
        "bucket_c": 88,
        "candidate_side_price": 0.22,
        "actual_market_bucket": 84,
        "source_audit_status": "warning",
        "source_audit_grade": "B",
        "source_audit_issues": "preview_blocked",
        "thermal_core_actual_temp_age_min": 7,
    }


def base_files(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    exit_json = tmp_path / "exit.json"
    executor_json = tmp_path / "executor.json"
    promotion_json = tmp_path / "promotion.json"
    live_gap_json = tmp_path / "live_gap.json"
    rows = [
        exit_row("KSEA"),
        exit_row("KLGA"),
        exit_row("LFPB"),
        exit_row("KSEA"),
        exit_row("KLGA"),
        exit_row("LFPB"),
        exit_row("LEMD"),
        exit_row("EPWA"),
    ]
    write_json(
        exit_json,
        {
            "read_only": True,
            "real_polymarket_order_sent": False,
            "live_flags_changed": False,
            "summary": {
                "early_orders": 8,
                "closed": 8,
                "wins": 8,
                "losses_or_flat": 0,
                "pending": 0,
                "city_count": 5,
                "win_rate_closed": 1.0,
                "paper_pnl_usd": 12.5,
                "target_hits": 7,
                "stop_hits": 0,
                "timeout_exits": 1,
            },
            "rows": rows,
        },
    )
    write_json(executor_json, {"summary": {"actionable_shadow": 1}, "rows": [actionable_row()]})
    write_json(
        promotion_json,
        {
            "rows": [
                {
                    "class": "upper_bucket_NO_lag_early",
                    "promotion_verdict": "eligible_for_operator_live_review",
                    "promotion_reason": "evidence supports manual micro-live review; do not auto-promote",
                }
            ]
        },
    )
    write_json(live_gap_json, {"rows": []})
    return exit_json, executor_json, promotion_json, live_gap_json


def test_upper_no_micro_live_package_marks_ready_but_does_not_enable_live(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        generated_at_utc="2026-05-25T06:00:00+00:00",
    )

    assert payload["review_verdict"] == "ready_for_manual_micro_live_review_not_auto_live"
    assert payload["micro_live_enabled"] is False
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False
    assert payload["proposed_micro_live_policy"]["stake_usd"] == 1.0
    assert payload["proposed_micro_live_policy"]["max_trades_per_day"] == 2
    assert payload["evidence_summary"]["wins"] == 8


def test_upper_no_micro_live_package_blocks_degraded_current_city(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(executor_json, {"summary": {"actionable_shadow": 1}, "rows": [actionable_row("UUWW")]})
    write_json(live_gap_json, {"rows": [{"row_type": "degraded_city", "status": "degraded", "icao": "UUWW"}]})

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
    )

    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    assert "current_actionable_contains_degraded_city:UUWW" in payload["hard_blockers"]
    assert payload["micro_live_enabled"] is False


def test_upper_no_micro_live_package_requires_promotion_verdict(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        promotion_json,
        {"rows": [{"class": "upper_bucket_NO_lag_early", "promotion_verdict": "keep_shadow"}]},
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
    )

    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    assert "promotion_not_eligible:keep_shadow" in payload["hard_blockers"]
