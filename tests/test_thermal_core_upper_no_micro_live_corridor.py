from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_micro_live_corridor import build_payload, run_thermal_core_upper_no_micro_live_corridor


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def exit_row(icao: str, *, closed: bool = True, pnl: float = 1.0) -> dict:
    return {
        "strategy": "upper_bucket_NO_lag_early",
        "icao": icao,
        "city": icao,
        "is_closed": closed,
        "exit_status": "target_hit" if closed else "pending",
        "thermal_core_label": "post_peak_upper_NO",
        "paper_pnl_usd": pnl,
        "entry_price": 0.2,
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
    rows = [exit_row(f"K{i:03d}") for i in range(23)] + [exit_row("PEND", closed=False, pnl=0.0)]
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


def test_corridor_ready_manual_only_and_never_enables_real_money(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
        generated_at_utc="2026-05-25T09:00:00+00:00",
    )

    assert payload["status"] == "ready_manual_only"
    assert payload["micro_live_enabled"] is False
    assert payload["real_money_enabled"] is False
    assert payload["real_money_requires_explicit_confirmation"] is True
    assert payload["auto_promotion_allowed"] is False
    assert payload["summary"]["shadow_reference"]["total"] == 24
    assert payload["summary"]["shadow_reference"]["native_or_server_shadow_orders"] == 24
    assert payload["summary"]["shadow_reference"]["historical_backfill_orders"] == 0
    assert payload["summary"]["shadow_reference"]["closed"] == 23
    assert payload["summary"]["shadow_reference"]["wins"] == 23
    assert payload["summary"]["shadow_reference"]["losses_or_flat"] == 0
    assert payload["summary"]["shadow_reference"]["pending"] == 1
    assert payload["allowed_rows"][0]["corridor_gate"] == "ready_manual_only"
    assert payload["allowed_rows"][0]["stake_usd"] == 1.0
    assert payload["policy"]["allowed_labels"] == ["post_peak_upper_NO"]
    assert payload["policy"]["entry_no_price_max"] == 0.18
    assert payload["policy"]["gold_tier_entry_no_price_max"] == 0.25
    assert payload["policy"]["gold_tier_max_trades_per_day"] == 1
    assert payload["policy"]["max_trades_per_day_range"] == [1, 2]


def test_corridor_arms_real_money_only_with_explicit_env(tmp_path: Path, monkeypatch) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    monkeypatch.setenv("POLYMETEO_UPPER_NO_MICRO_LIVE_ARM_CONFIRM", "I_ACCEPT_UPPER_NO_REAL_MONEY_RISK")

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    assert payload["status"] == "ready_live"
    assert payload["read_only"] is False
    assert payload["micro_live_enabled"] is True
    assert payload["real_money_enabled"] is True
    assert payload["summary"]["armed"] is True
    assert payload["allowed_rows"][0]["corridor_gate"] == "ready_live"
    assert payload["allowed_rows"][0]["real_money_enabled"] is True
    assert payload["allowed_rows"][0]["review_decision"] == "operator_live_enabled"


def test_corridor_does_not_block_when_promotion_waits_only_for_strict_cap(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        promotion_json,
        {
            "rows": [
                {
                    "class": "upper_bucket_NO_lag_early",
                    "promotion_verdict": "collect_more",
                    "promotion_reason": "strict cap 0.08 clean closed sample too small: 3<8",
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

    assert payload["status"] == "ready_manual_only"
    assert not any(str(item).startswith("promotion_not_eligible:") for item in payload["hard_blockers"])


def test_corridor_arm_env_cannot_override_blockers(tmp_path: Path, monkeypatch) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    monkeypatch.setenv("POLYMETEO_UPPER_NO_MICRO_LIVE_ARM_CONFIRM", "I_ACCEPT_UPPER_NO_REAL_MONEY_RISK")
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

    assert payload["status"] == "blocked"
    assert payload["micro_live_enabled"] is False
    assert payload["real_money_enabled"] is False
    assert payload["summary"]["armed"] is False


def test_corridor_allows_gold_tier_only_with_stricter_gates(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {
            "summary": {"actionable_shadow": 2},
            "rows": [
                actionable_row("KHOU", candidate_side_price=0.22, quote_review_eligible=True),
                actionable_row("KDAL", candidate_side_price=0.22, model_spread_c=1.2, quote_review_eligible=True),
            ],
        },
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        backfill_summary_json=tmp_path / "missing_backfill_summary.json",
    )

    assert payload["status"] == "ready_manual_only"
    assert payload["allowed_rows"][0]["icao"] == "KHOU"
    assert payload["allowed_rows"][0]["entry_tier"] == "gold_tier"
    assert payload["allowed_rows"][0]["max_trades_per_day"] == 1
    assert payload["blocked_rows"][0]["icao"] == "KDAL"
    assert "gold_tier_model_spread:1.20c>1.00c" in payload["blocked_rows"][0]["corridor_blockers"]


def test_corridor_keeps_historical_backfill_separate_from_shadow_reference(tmp_path: Path) -> None:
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

    reference = payload["summary"]["shadow_reference"]
    assert reference["total"] == 24
    assert reference["native_or_server_shadow_orders"] == 24
    assert reference["historical_backfill_orders"] == 10
    assert payload["summary"]["historical_backfill"]["rows"] == 10
    assert payload["summary"]["historical_backfill"]["real_orders_sent"] == 0


def test_corridor_blocks_missing_token_topology_and_wide_model_spread(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {
            "summary": {"actionable_shadow": 1},
            "rows": [
                actionable_row(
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

    blockers = payload["blocked_rows"][0]["corridor_blockers"]
    assert payload["status"] == "blocked"
    assert "missing_no_token_or_open_topology" in blockers
    assert "model_spread_too_wide:2.80c>2.50c" in blockers
    assert payload["real_money_enabled"] is False


def test_corridor_blocks_degraded_and_blocklisted_city(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(executor_json, {"summary": {"actionable_shadow": 1}, "rows": [actionable_row("UUWW")]})
    write_json(
        live_gap_json,
        {"rows": [{"row_type": "degraded_city", "status": "degraded", "icao": "UUWW", "city_blocklisted": True}]},
    )

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
    )

    blockers = payload["blocked_rows"][0]["corridor_blockers"]
    assert payload["status"] == "blocked"
    assert "degraded_city:UUWW" in blockers
    assert "city_blocklisted:UUWW" in blockers


def test_corridor_blocks_expensive_entry_no(tmp_path: Path) -> None:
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

    assert payload["status"] == "blocked"
    blockers = payload["blocked_rows"][0]["corridor_blockers"]
    assert "entry_no_outside_corridor:0.260" in blockers


def test_corridor_blocks_base_price_when_quote_review_rejects_shape(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {
            "summary": {"actionable_shadow": 1},
            "rows": [
                actionable_row(
                    "KHOU",
                    candidate_side_price=0.13,
                    quote_review_eligible=False,
                    quote_review_reason="upper_no_neighbor_cliff:lower_yes=0.125,target_yes=0.885",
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

    assert payload["status"] == "blocked"
    blockers = payload["blocked_rows"][0]["corridor_blockers"]
    assert "quote_review_not_eligible:upper_no_neighbor_cliff:lower_yes=0.125,target_yes=0.885" in blockers


def test_corridor_blocks_pre_peak_from_micro_live_but_keeps_shadow_context(tmp_path: Path) -> None:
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
    )

    blockers = payload["blocked_rows"][0]["corridor_blockers"]
    assert payload["status"] == "blocked"
    assert "label_not_micro_live_allowed:pre_peak_stall_upper_NO" in blockers
    assert payload["summary"]["shadow_reference"]["total"] == 24


def test_corridor_lists_upper_no_rows_blocked_before_corridor(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {
            "summary": {"actionable_shadow": 0},
            "rows": [
                actionable_row(
                    early_executor_decision="blocked",
                    early_executor_blockers=["candidate_no_above_early_cap:0.390>0.350"],
                    candidate_side_price=0.39,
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

    assert payload["status"] == "ready_manual_only"
    assert payload["summary"]["blocked_before_corridor_rows"] == 1
    assert payload["blocked_before_corridor_rows"][0]["corridor_gate"] == "blocked_before_corridor"
    assert "candidate_no_above_early_cap:0.390>0.350" in payload["blocked_before_corridor_rows"][0]["corridor_blockers"]


def test_corridor_excludes_pre_peak_from_branch_blocked_before_context(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    write_json(
        executor_json,
        {
            "summary": {"actionable_shadow": 0},
            "rows": [
                actionable_row(
                    "RKSI",
                    early_executor_decision="blocked",
                    thermal_core_label="pre_peak_stall_upper_NO",
                    early_executor_blockers=["candidate_no_above_early_cap:0.180>0.080"],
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

    assert payload["status"] == "ready_manual_only"
    assert payload["summary"]["blocked_before_corridor_rows"] == 0
    assert payload["blocked_before_corridor_rows"] == []


def test_corridor_persist_writes_json_md_csv(tmp_path: Path) -> None:
    exit_json, executor_json, promotion_json, live_gap_json = base_files(tmp_path)
    output_json = tmp_path / "corridor.json"
    output_md = tmp_path / "corridor.md"
    output_csv = tmp_path / "corridor.csv"

    payload = run_thermal_core_upper_no_micro_live_corridor(
        exit_json=exit_json,
        executor_json=executor_json,
        promotion_json=promotion_json,
        live_gap_json=live_gap_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["status"] == "ready_manual_only"
    assert json.loads(output_json.read_text(encoding="utf-8"))["real_money_enabled"] is False
    assert "Upper-Bucket NO Micro-Live Corridor" in output_md.read_text(encoding="utf-8")
    assert "corridor_gate" in output_csv.read_text(encoding="utf-8")
