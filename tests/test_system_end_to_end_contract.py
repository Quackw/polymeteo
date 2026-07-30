from __future__ import annotations

import json
from pathlib import Path

from work.build_system_end_to_end_contract import build, scheduler_state


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_scheduler_lock_deferral_is_not_a_broken_pipeline() -> None:
    ok, state = scheduler_state(
        {
            "status": "deferred",
            "reason": "shared_analysis_queue_busy",
            "will_retry_on_next_timer": True,
            "live_trading_allowed": False,
        }
    )
    assert ok is True
    assert state == "DEFERRED"


def test_sparse_source_audit_uses_coverage_for_global_city_count(
    tmp_path: Path,
) -> None:
    date = "2026-07-30"
    write_json(
        tmp_path / f"settlement_source_alignment_audit_{date}.json",
        {
            "summary": {
                "city_count": 13,
                "critical_count": 0,
                "unknown_settlement_product_count": 0,
                "warning_count": 3,
            }
        },
    )
    write_json(
        tmp_path / f"polymarket_day_ladder_replay_{date}.json",
        {"summary": {"cities": 48, "full_executable_series": 10}},
    )
    write_json(
        tmp_path / f"weather_execution_snapshot_{date}.json",
        {"summary": {"execution_proof_present": 5}},
    )
    write_json(
        tmp_path / "STRATEGY_LEDGER.json",
        {"summary": {"paper_trade_groups": 2, "selected_trade_groups": 1}},
    )
    write_json(
        tmp_path / "B10_SHADOW_SIGNAL_ROUTER.json",
        {
            "summary": {
                "shadow_route_ready": 1,
                "unique_opportunities": 1,
                "held_incomplete": 0,
                "first_signals_lost": 0,
            },
            "cohorts": {"test": {"depth_proven_exits": 1}},
        },
    )
    write_json(
        tmp_path / "weather_analysis_scheduler_status.json",
        {
            "status": "deferred",
            "reason": "shared_analysis_queue_busy",
            "will_retry_on_next_timer": True,
            "live_trading_allowed": False,
        },
    )
    write_json(
        tmp_path / "ACTIVE_MARKET_COVERAGE_RECONCILIATION.json",
        {
            "summary": {
                "status": "PASS",
                "source_cities": 48,
                "unresolved_gaps": 0,
            }
        },
    )

    report = build(tmp_path, date)

    assert report["summary"]["operational_state"] == "HEALTHY_PAPER_PIPELINE"
    assert report["summary"]["broken_links"] == []
    checks = {row["name"]: row for row in report["checks"]}
    assert checks["source_contract"]["state"] == "PASS"
    assert checks["source_contract"]["evidence"]["audited_source_cities"] == 13
    assert checks["coverage"]["evidence"]["source_cities"] == 48
    assert checks["serialized_scheduler"]["state"] == "DEFERRED"
