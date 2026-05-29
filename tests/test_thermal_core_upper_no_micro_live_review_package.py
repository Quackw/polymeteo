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
        "entry_price": 0.07,
        "timestamp_utc": "2026-05-25T20:00:00+00:00",
        "deadline_utc": "2026-05-25T12:00:00+00:00",
        "exit_timestamp_utc": "2026-05-25T10:30:00+00:00",
        "quote_found": True,
        "quote_sequence_count": 3,
        "quote_snapshot_age_min": 0.0,
    }


def actionable_row(icao: str = "KSEA", **kwargs) -> dict:
    row = {
        "early_executor_decision": "actionable_shadow",
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-25",
        "thermal_core_label": "post_peak_upper_NO",
        "side": "NO",
        "bucket_c": 88,
        "candidate_side_price": 0.07,
        "actual_market_bucket": 84,
        "source_audit_status": "warning",
        "source_audit_grade": "B",
        "source_audit_issues": "preview_blocked",
        "thermal_core_actual_temp_age_min": 7,
        "model_spread_c": 0.9,
        "topology_status": "child_market_open",
        "token_bridge_status": "attached",
        "no_token_id": "no-token",
    }
    row.update(kwargs)
    return row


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
    assert payload["real_money_enabled"] is False
    assert payload["real_money_requires_explicit_confirmation"] is True
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False
    assert payload["proposed_micro_live_policy"]["stake_usd"] == 1.0
    assert payload["proposed_micro_live_policy"]["entry_no_price_max"] == 0.18
    assert payload["proposed_micro_live_policy"]["gold_tier_entry_no_price_max"] == 0.25
    assert payload["proposed_micro_live_policy"]["gold_tier_max_trades_per_day"] == 1
    assert payload["proposed_micro_live_policy"]["allowed_labels"] == ["post_peak_upper_NO"]
    assert payload["proposed_micro_live_policy"]["max_trades_per_day"] == 2
    assert payload["proposed_micro_live_policy"]["max_trades_per_day_range"] == [1, 2]
    assert payload["current_review_rows"][0]["micro_live_corridor_gate"] == "pass_manual_review_only"
    assert payload["micro_live_corridor"]["real_money_requires_explicit_confirmation"] is True
    assert payload["evidence_summary"]["wins"] == 8
    assert payload["shadow_integrity_summary"]["cap_0_08_ecological_strict_fresh"]["wins"] == 8


def test_upper_no_micro_live_package_blocks_pre_peak_from_micro_live(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {
            "summary": {"actionable_shadow": 1},
            "rows": [actionable_row("RKSI", thermal_core_label="pre_peak_stall_upper_NO")],
        },
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    blockers = payload["current_review_rows"][0]["micro_live_corridor_blockers"]
    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    assert "label_not_micro_live_allowed:pre_peak_stall_upper_NO" in blockers


def test_upper_no_micro_live_package_blocks_weak_ecological_cap_evidence(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    rows = [dict(exit_row(f"K{i:03d}"), entry_price=0.2) for i in range(8)]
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
                "city_count": 8,
                "win_rate_closed": 1.0,
                "paper_pnl_usd": 12.5,
                "target_hits": 8,
                "stop_hits": 0,
                "timeout_exits": 0,
            },
            "rows": rows,
        },
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    assert "ecological_cap0.08_closed_sample_too_small:0<8" in payload["hard_blockers"]


def test_upper_no_micro_live_package_accepts_broad_baseline_from_promotion_audit(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    rows = [dict(exit_row(f"K{i:03d}"), entry_price=0.2) for i in range(8)]
    write_json(
        exit_json,
        {
            "read_only": True,
            "real_polymarket_order_sent": False,
            "live_flags_changed": False,
            "summary": {
                "early_orders": 139,
                "closed": 48,
                "wins": 33,
                "losses_or_flat": 15,
                "pending": 91,
                "city_count": 28,
                "win_rate_closed": 0.6875,
                "paper_pnl_usd": 1405.8431,
            },
            "rows": rows,
        },
    )
    write_json(
        promotion_json,
        {
            "rows": [
                {
                    "class": "upper_bucket_NO_lag_early",
                    "promotion_verdict": "eligible_for_operator_live_review",
                    "promotion_reason": (
                        "broad Upper NO evidence supports live review (79/11/0, closed=90, win_rate=0.878); "
                        "final live entries still require thermal-core, adjacent-bucket, fresh quote/token, source, and cap gates"
                    ),
                    "broad_upper_no_baseline": {
                        "closed": 90,
                        "wins": 79,
                        "losses_or_flat": 11,
                        "pending": 0,
                        "win_rate_closed": 0.8778,
                        "paper_pnl_usd": 3058.9376,
                    },
                }
            ]
        },
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    assert payload["review_verdict"] == "ready_for_manual_micro_live_review_not_auto_live"
    assert not any(blocker.startswith("ecological_cap0.08_") for blocker in payload["hard_blockers"])
    assert payload["evidence_summary"]["broad_upper_no_baseline"]["closed"] == 90


def test_upper_no_micro_live_package_blocks_degraded_current_city(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(executor_json, {"summary": {"actionable_shadow": 1}, "rows": [actionable_row("UUWW")]})
    write_json(live_gap_json, {"rows": [{"row_type": "degraded_city", "status": "degraded", "icao": "UUWW"}]})

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    assert any(item.startswith("current_actionable_gate_blocked:UUWW:") for item in payload["hard_blockers"])
    assert "degraded_city:UUWW" in payload["current_review_rows"][0]["micro_live_corridor_blockers"]
    assert "city_blocklisted:UUWW" in payload["current_review_rows"][0]["micro_live_corridor_blockers"]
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
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    assert "promotion_not_eligible:keep_shadow" in payload["hard_blockers"]


def test_upper_no_micro_live_package_blocks_expensive_entry_no(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {"summary": {"actionable_shadow": 1}, "rows": [actionable_row("LEMD", candidate_side_price=0.26)]},
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
    )

    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    blockers = payload["current_review_rows"][0]["micro_live_corridor_blockers"]
    assert "entry_no_outside_corridor:0.260" in blockers


def test_upper_no_micro_live_package_blocks_missing_token_topology_and_wide_model_spread(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {
            "summary": {"actionable_shadow": 1},
            "rows": [
                actionable_row(
                    "KSEA",
                    no_token_id="",
                    topology_status="missing",
                    token_bridge_status="missing",
                    model_spread_c=2.8,
                )
            ],
        },
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
    )

    blockers = payload["current_review_rows"][0]["micro_live_corridor_blockers"]
    assert payload["review_verdict"] == "blocked_from_micro_live_review"
    assert "missing_no_token_or_open_topology" in blockers
    assert "model_spread_too_wide:2.80c>2.50c" in blockers


def test_upper_no_micro_live_package_carries_server_shadow_reference_24_23_0_1(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        exit_json,
        {
            "read_only": True,
            "real_polymarket_order_sent": False,
            "live_flags_changed": False,
            "summary": {
                "early_orders": 24,
                "closed": 23,
                "wins": 23,
                "losses_or_flat": 0,
                "pending": 1,
                "city_count": 8,
                "win_rate_closed": 1.0,
                "paper_pnl_usd": 21.5,
                "target_hits": 23,
                "stop_hits": 0,
                "timeout_exits": 0,
            },
            "rows": [exit_row(f"K{i:03d}") for i in range(23)] + [dict(exit_row("PEND"), is_closed=False, paper_pnl_usd=0)],
        },
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    assert payload["review_verdict"] == "ready_for_manual_micro_live_review_not_auto_live"
    assert payload["micro_live_corridor"]["shadow_reference"] == {
        "total": 24,
        "native_or_server_shadow_orders": 24,
        "historical_backfill_orders": 0,
        "closed": 23,
        "wins": 23,
        "losses_or_flat": 0,
        "pending": 1,
    }
    assert payload["micro_live_corridor"]["enabled"] is False


def test_upper_no_micro_live_package_keeps_backfill_separate_from_server_shadow(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    backfill_summary_json = tmp_path / "backfill_summary.json"
    write_json(
        backfill_summary_json,
        {
            "rows": 10,
            "real_orders_sent": 0,
            "by_icao": {"KSEA": 2, "KLAX": 1},
            "by_local_date": {"2026-05-22": 10},
            "policy": "Historical context only; do not merge into native executor journal.",
        },
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=backfill_summary_json,
    )

    assert payload["evidence_summary"]["early_orders"] == 8
    assert payload["evidence_summary"]["native_or_server_shadow_orders"] == 8
    assert payload["evidence_summary"]["historical_backfill_orders"] == 10
    assert payload["historical_backfill_summary"]["rows"] == 10
    assert payload["historical_backfill_summary"]["real_orders_sent"] == 0
    assert payload["micro_live_corridor"]["shadow_reference"]["historical_backfill_orders"] == 10
