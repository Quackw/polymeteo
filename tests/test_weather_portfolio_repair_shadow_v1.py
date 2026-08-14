from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/build_weather_portfolio_repair_shadow_v1.py"
SPEC = importlib.util.spec_from_file_location("portfolio_repair", SCRIPT)
assert SPEC and SPEC.loader
repair = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(repair)

T0 = datetime(2026, 8, 14, 8, 0, tzinfo=timezone.utc)


def position(
    group: str,
    *,
    entry_at: datetime,
    price: float,
    low: float,
    high: float,
    reached: float,
    pnl: float | None = None,
    policy: str = "HOLD_OFFICIAL",
    status: str = "CLOSED",
    trigger: bool = False,
) -> dict:
    settlement = None if pnl is None else {
        "status": "PROVEN",
        "hold_pnl_after_entry_costs_usd": pnl,
    }
    invalidation = {}
    if trigger:
        invalidation = {
            "first_trigger": {"triggered_at_utc": (entry_at + timedelta(minutes=1)).isoformat()},
            "first_executable_exit": {
                "captured_at_utc": (entry_at + timedelta(minutes=2)).isoformat(),
                "exit_pnl_after_all_costs_usd": 0.25,
            },
        }
    return {
        "schema_version": "weather_reprice_strategy_position_v1",
        "position_id": f"position-{group}-{policy}",
        "entry_group_id": group,
        "station": "TEST",
        "local_date": "2026-08-14",
        "signal_family": "PEAK_TRANSITION",
        "side": "YES",
        "bucket_label": f"{low:g}",
        "bucket_interval_c": {"low": low, "high": high},
        "entry_at_utc": entry_at.isoformat(),
        "entry_average_ask": price,
        "entry_total_cost_usd": 1.04,
        "exit_policy": policy,
        "status": status,
        "source_authority_receipt": {"verdict": "GREEN", "authorized_max_c": reached},
        "official_settlement": settlement,
        "causal_invalidation_shadow": invalidation,
        "last_proven_observation": None,
    }


def lab(*rows: dict) -> dict:
    return {
        "schema_version": repair.LAB_STATE_SCHEMA,
        "current_cycle_id": "cycle4",
        "updated_at_utc": T0.isoformat(),
        "active_positions": {},
        "closed_positions": {row["position_id"]: row for row in rows},
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def state(source: dict) -> dict:
    return repair.initialize_state(source, reference=T0)


def test_initialize_is_forward_only_and_report_keeps_all_lines_visible() -> None:
    before = position(
        "before", entry_at=T0 - timedelta(seconds=1), price=0.01,
        low=30.5, high=31.5, reached=31.0, pnl=9.0,
    )
    source = lab(before)
    report = repair.build_report(source, state(source), reference=T0 + timedelta(minutes=1))

    assert report["forward_entry_groups"] == 0
    assert set(report["lines"]) == {
        "CHEAP_LOTTERY_ISOLATION",
        "LATE_HIGH_WATER_INVALIDATION",
        "CORE_CONVEX_PORTFOLIO_SPLIT",
    }
    assert report["reporting_contract"]["always_show_all_three_lines"] is True
    assert "CHEAP_LOTTERY_ISOLATION" in repair.render_markdown(report)
    assert "LATE_HIGH_WATER_INVALIDATION" in repair.render_markdown(report)
    assert "CORE_CONVEX_PORTFOLIO_SPLIT" in repair.render_markdown(report)


def test_three_lines_have_separate_causal_and_money_ledgers() -> None:
    baseline = lab()
    current = lab(
        position(
            "cheap-loss", entry_at=T0 + timedelta(seconds=1), price=0.03,
            low=30.5, high=31.5, reached=29.0, pnl=-1.04, trigger=True,
        ),
        position(
            "core-win", entry_at=T0 + timedelta(seconds=2), price=0.20,
            low=31.5, high=32.5, reached=32.0, pnl=3.50,
        ),
        position(
            "other-pending", entry_at=T0 + timedelta(seconds=3), price=0.25,
            low=30.5, high=31.5, reached=32.0, pnl=None, status="ACTIVE",
        ),
    )
    report = repair.build_report(current, state(baseline), reference=T0 + timedelta(minutes=3))
    cheap = report["lines"]["CHEAP_LOTTERY_ISOLATION"]
    late = report["lines"]["LATE_HIGH_WATER_INVALIDATION"]
    split = report["lines"]["CORE_CONVEX_PORTFOLIO_SPLIT"]

    assert cheap["entries"] == 1
    assert cheap["official_pnl_usd"] == pytest.approx(-1.04)
    assert late["entries"] == 1
    assert late["triggered_entry_groups"] == 1
    assert late["executable_shadow_exits"] == 1
    assert late["paired_shadow_minus_hold_pnl_usd"] == pytest.approx(1.29)
    assert split["CORE_REACHED"]["entries"] == 1
    assert split["CORE_REACHED"]["official_pnl_usd"] == pytest.approx(3.50)
    assert split["CONVEX_CHEAP"]["entries"] == 1
    assert split["RESEARCH_OTHER"]["entries"] == 1
    assert report["safety"] == repair.SAFETY


def test_exit_policy_mirrors_do_not_duplicate_entry_groups() -> None:
    baseline = lab()
    hold = position(
        "same", entry_at=T0 + timedelta(seconds=1), price=0.04,
        low=30.5, high=31.5, reached=31.0, pnl=2.0,
    )
    tp = position(
        "same", entry_at=T0 + timedelta(seconds=1), price=0.04,
        low=30.5, high=31.5, reached=31.0, pnl=2.0, policy="TP90",
    )
    report = repair.build_report(lab(hold, tp), state(baseline), reference=T0 + timedelta(minutes=1))

    assert report["forward_entry_groups"] == 1
    assert report["lines"]["CHEAP_LOTTERY_ISOLATION"]["entries"] == 1


def test_largest_winner_is_reported_separately() -> None:
    baseline = lab()
    rows = [
        position(
            "large", entry_at=T0 + timedelta(seconds=1), price=0.04,
            low=30.5, high=31.5, reached=31.0, pnl=10.0,
        ),
        position(
            "loss", entry_at=T0 + timedelta(seconds=2), price=0.04,
            low=30.5, high=31.5, reached=31.0, pnl=-2.0,
        ),
    ]
    report = repair.build_report(lab(*rows), state(baseline), reference=T0 + timedelta(minutes=1))
    truth = report["lines"]["CHEAP_LOTTERY_ISOLATION"]

    assert truth["official_pnl_usd"] == pytest.approx(8.0)
    assert truth["largest_positive_case_usd"] == pytest.approx(10.0)
    assert truth["pnl_without_largest_positive_case_usd"] == pytest.approx(-2.0)
    assert truth["profit_proven"] is False


def test_state_bitflip_fails_closed() -> None:
    source = lab()
    current = state(source)
    current["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()

    with pytest.raises(ValueError, match="integrity"):
        repair.validate_state(current)
