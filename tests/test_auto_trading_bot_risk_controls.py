from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from trading.project_auto_trading_bot import (
    AutoBotConfig,
    THERMAL_CORE_POST_PEAK_ONLY_BLOCKER,
    consecutive_real_loss_streak,
    current_market_local_date,
    good_trade_detector,
    live_execution_info,
    live_block_allows_next_candidate,
    live_order_blockers,
    load_auto_bot_config,
    run_auto_trading_bot,
    run_live_order_fill_alert_watcher,
    source_truth_live_blockers,
)
from auto_trading_bot_test_support import (
    live_config,
    write_live_pool,
    write_live_ready_shortlist,
    write_shortlist,
    write_two_live_ready_shortlist,
    write_upper_no_ready_corridor,
)


def test_auto_bot_config_defaults_total_live_budget_to_disabled() -> None:
    assert load_auto_bot_config({}).live_total_budget_usd == 0.0
    assert load_auto_bot_config({"POLYMETEO_LIVE_TOTAL_BUDGET_USD": "0"}).live_total_budget_usd == 0.0
    assert load_auto_bot_config({"POLYMETEO_LIVE_TOTAL_BUDGET_USD": "12.5"}).live_total_budget_usd == 12.5


def test_auto_trading_bot_live_uses_strong_two_dollar_tier(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)

    def fake_executor(order, _config):
        return {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"], "stake_tier": order["stake_tier"]},
        }

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_stake_usd=2,
            live_base_stake_usd=1,
            live_strong_stake_usd=2,
            live_daily_budget_usd=10,
            live_max_orders_per_day=8,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=fake_executor,
    )

    assert payload["summary"]["live_orders"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["stake_usd"] == 2
    assert order["stake_tier"] == "strong"
    assert "edge:" in order["stake_reason"]
    assert payload["live_budget_usage"]["live_stake_total_usd"] == 2.0


def test_auto_trading_bot_live_uses_base_one_dollar_tier_for_weaker_signal(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    payload = json.loads(shortlist.read_text(encoding="utf-8"))
    payload["rows"][0]["edge_pct"] = -16.0
    payload["rows"][0]["priority_score"] = 20.0
    payload["rows"][0]["confidence"] = "medium"
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_stake_usd=2,
            live_base_stake_usd=1,
            live_strong_stake_usd=2,
            live_daily_budget_usd=10,
            live_max_orders_per_day=8,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=lambda order, _config: {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"]},
        },
    )

    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["stake_usd"] == 1
    assert order["stake_tier"] == "base"
    assert order["stake_reason"] == "base_micro_live"


def test_auto_trading_bot_live_bumps_stake_to_polymarket_min_size(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    payload = json.loads(shortlist.read_text(encoding="utf-8"))
    payload["rows"][0]["edge_pct"] = -16.0
    payload["rows"][0]["priority_score"] = 20.0
    payload["rows"][0]["confidence"] = "medium"
    payload["rows"][0]["no_price"] = 0.505
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_stake_usd=3,
            live_base_stake_usd=1,
            live_strong_stake_usd=3,
            live_daily_budget_usd=10,
            live_max_orders_per_day=8,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
            live_min_order_size_shares=5,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=lambda order, _config: {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"], "stake_tier": order["stake_tier"]},
        },
    )

    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["stake_usd"] == 2.55
    assert order["stake_tier"] == "base_min_size"
    assert "min_order_size:5@0.505" in order["stake_reason"]
    assert order["execution_status"] == "live_submitted"


def test_auto_trading_bot_live_blocks_when_min_size_exceeds_cap(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    payload = json.loads(shortlist.read_text(encoding="utf-8"))
    payload["rows"][0]["edge_pct"] = -16.0
    payload["rows"][0]["priority_score"] = 20.0
    payload["rows"][0]["confidence"] = "medium"
    payload["rows"][0]["no_price"] = 0.665
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    called = False

    def fake_executor(_order, _config):
        nonlocal called
        called = True
        return {"status": "live_submitted", "real_polymarket_order_sent": True}

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_stake_usd=3,
            live_base_stake_usd=1,
            live_strong_stake_usd=3,
            live_daily_budget_usd=10,
            live_max_orders_per_day=8,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
            live_min_order_size_shares=5,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=fake_executor,
    )

    assert called is False
    assert payload["summary"]["blocked"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert "min_order_size_requires_stake:3.35>1.00" in order["execution"]["block_reason"]


def test_auto_trading_bot_live_blocks_daily_budget(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    today = datetime.now(timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0).isoformat()
    ledger.write_text(
        json.dumps(
            {
                "ledger_timestamp_utc": today,
                "stake_usd": 1.0,
                "real_polymarket_order_sent": True,
                "execution": {"real_polymarket_order_sent": True},
            }
        )
        + "\n",
        encoding="utf-8",
    )

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_daily_budget_usd=1.5,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=lambda _order, _config: {"status": "live_submitted", "real_polymarket_order_sent": True},
    )

    assert payload["summary"]["blocked"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[-1])
    assert "daily_budget" in order["execution"]["block_reason"]


def test_auto_trading_bot_live_allows_disabled_total_budget(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    old_trade = {
        "ledger_timestamp_utc": "2026-05-17T09:00:00+00:00",
        "stake_usd": 25.0,
        "real_polymarket_order_sent": True,
        "execution": {"real_polymarket_order_sent": True},
    }
    ledger.write_text(json.dumps(old_trade) + "\n", encoding="utf-8")

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_total_budget_usd=0,
            live_daily_budget_usd=10,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=lambda _order, _config: {"status": "live_submitted", "real_polymarket_order_sent": True},
    )

    assert payload["summary"]["live_orders"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[-1])
    assert "total_budget" not in json.dumps(order["execution"], ensure_ascii=False)


def test_auto_trading_bot_live_blocks_expired_market_date(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    payload = json.loads(shortlist.read_text(encoding="utf-8"))
    payload["rows"][0]["local_date"] = "2026-05-11"
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    called = False

    def fake_executor(_order, _config):
        nonlocal called
        called = True
        return {"status": "live_submitted", "real_polymarket_order_sent": True}

    result = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=fake_executor,
    )

    assert called is False
    assert result["summary"]["blocked"] == 1
    assert result["summary"]["live_orders"] == 0
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert "expired_market:2026-05-11" in order["execution"]["block_reason"]


def test_auto_trading_bot_live_blocks_kill_switch(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    kill_switch = tmp_path / "STOP_LIVE"
    kill_switch.write_text("stop\n", encoding="utf-8")
    write_live_ready_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=AutoBotConfig(
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_signal_age_minutes=60,
            live_kill_switch_path=kill_switch,
            live_loss_streak_report_path=tmp_path / "micro_live_replay.json",
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=lambda _order, _config: {"status": "live_submitted", "real_polymarket_order_sent": True},
    )

    assert payload["summary"]["blocked"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert "kill_switch_exists" in order["execution"]["block_reason"]


def test_consecutive_real_loss_streak_counts_only_closed_real_trades() -> None:
    rows = [
        {"mode": "auto_bot_paper", "paper_execution": True, "micro_outcome": "NO_lose"},
        {"real_polymarket_order_sent": True, "execution_status": "rejected", "micro_outcome": "NO_lose"},
        {"real_polymarket_order_sent": True, "micro_outcome": "NO_lose", "pnl_usd": -1},
        {"real_polymarket_order_sent": True, "micro_outcome": "NO_win", "pnl_usd": 0.5},
        {"real_polymarket_order_sent": True, "micro_outcome": "YES_lose", "pnl_usd": -1},
        {"mode": "manual_micro_live", "micro_outcome": "NO_lose", "pnl_usd": -1},
    ]

    info = consecutive_real_loss_streak(rows)

    assert info["closed_real_trades"] == 4
    assert info["count"] == 2
    assert info["last_outcome"] == "loss"


def test_auto_trading_bot_live_loss_streak_creates_kill_switch(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    kill_switch = tmp_path / "STOP_LIVE"
    write_live_ready_shortlist(shortlist)
    loss_rows = [
        {
            "ledger_timestamp_utc": f"2026-05-1{i}T09:00:00+00:00",
            "icao": "ZSPD",
            "local_date": f"2026-05-1{i}",
            "bucket_c": 27,
            "side": "NO",
            "stake_usd": 1,
            "real_polymarket_order_sent": True,
            "micro_outcome": "NO_lose",
            "pnl_usd": -1,
        }
        for i in range(1, 6)
    ]
    ledger.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in loss_rows) + "\n",
        encoding="utf-8",
    )

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_signal_age_minutes=60,
            live_kill_switch_path=kill_switch,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=lambda _order, _config: {"status": "live_submitted", "real_polymarket_order_sent": True},
    )

    assert kill_switch.exists()
    assert payload["live_loss_streak"]["tripped"] is True
    assert payload["summary"]["blocked"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[-1])
    assert "consecutive_real_live_losses:5>=5" in order["execution"]["block_reason"]


def test_live_order_blockers_fail_closed_on_runtime_alert(monkeypatch, tmp_path: Path) -> None:
    import core.bot_minute_runtime as bot_minute_runtime

    monkeypatch.setattr(
        bot_minute_runtime,
        "read_minute_runtime_snapshot",
        lambda: {
            "overall_status": "alert",
            "cycle": {"cycle_age_seconds": 20},
            "issues": {"failed_sources": ["forecast"]},
        },
    )

    blockers = live_order_blockers(
        {
            "side": "NO",
            "priority": "high",
            "confidence": "medium",
            "trust_level": "medium",
            "edge_pct": -25,
            "price": 0.4,
            "stake_usd": 1,
        },
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).isoformat(),
        require_executor_ready=False,
    )

    assert "runtime_not_healthy:alert" in blockers
    assert "runtime_failed_sources:forecast" in blockers


def test_live_order_blockers_do_not_freeze_unrelated_city_partial(monkeypatch, tmp_path: Path) -> None:
    import core.bot_minute_runtime as bot_minute_runtime

    monkeypatch.setattr(
        bot_minute_runtime,
        "read_minute_runtime_snapshot",
        lambda: {
            "overall_status": "degraded",
            "cycle": {"cycle_age_seconds": 20},
            "issues": {"partial_cities": ["HKO"]},
        },
    )

    blockers = live_order_blockers(
        {
            "side": "NO",
            "icao": "NZWN",
            "priority": "high",
            "confidence": "medium",
            "trust_level": "medium",
            "edge_pct": -25,
            "price": 0.4,
            "stake_usd": 1,
        },
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).isoformat(),
        require_executor_ready=False,
    )

    assert "runtime_not_healthy:degraded" not in blockers
    assert not any(blocker.startswith("runtime_partial_cities") for blocker in blockers)


def test_source_truth_blocks_late_repricing_non_corridor_candidate(tmp_path: Path) -> None:
    source_audit = tmp_path / "source_thermal_movement_audit.json"
    source_audit.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "ZSPD",
                        "local_date": "2026-05-23",
                        "actual_bucket": 31,
                        "opportunity_class": "confirmed_bucket_seen_late",
                        "next_action": "record_late_market_repricing_lesson",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    blockers = source_truth_live_blockers(
        {
            "icao": "ZSPD",
            "local_date": "2026-05-23",
            "side": "NO",
            "bucket_c": 27,
            "source": "daily_shortlist",
        },
        source_thermal_json=source_audit,
    )

    assert blockers == ["source_truth_late_repricing_non_corridor:ZSPD:actual=31:candidate=27"]


def test_source_truth_allows_thermal_corridor_candidate_even_after_late_repricing(tmp_path: Path) -> None:
    source_audit = tmp_path / "source_thermal_movement_audit.json"
    source_audit.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "ZSPD",
                        "local_date": "2026-05-23",
                        "actual_bucket": 31,
                        "opportunity_class": "confirmed_bucket_seen_late",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    blockers = source_truth_live_blockers(
        {
            "icao": "ZSPD",
            "local_date": "2026-05-23",
            "side": "NO",
            "bucket_c": 32,
            "source": "thermal_core_live_corridor",
        },
        source_thermal_json=source_audit,
    )

    assert blockers == []
