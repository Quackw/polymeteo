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


def test_auto_trading_bot_live_submits_only_after_all_micro_guards_pass(tmp_path: Path) -> None:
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
            "request": {"stake_usd": order["stake_usd"]},
            "polymarket_response": {"success": True, "status": "open", "orderID": "order-telegram-1"},
        }

    payload = run_auto_trading_bot(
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

    assert payload["summary"]["live_orders"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["execution_status"] == "live_submitted"
    assert order["real_polymarket_order_sent"] is True
    assert order["good_trade_detector"]["status"] == "pass"
    assert order["good_trade_detector"]["branch"] == "no_tail_overpriced"
    entry = json.loads(entries.read_text(encoding="utf-8").splitlines()[0])
    assert entry["mode"] == "auto_bot_live"
    assert entry["real_polymarket_order_sent"] is True
    assert entry["polymarket_order_status"] == "open"
    assert order["telegram_notification"] == {"ok": False, "status": "skipped_injected_live_executor"}
    assert payload["live_budget_usage"]["live_stake_total_usd"] == 2.0


def test_auto_trading_bot_live_accepts_thermal_core_live_corridor(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    corridor = tmp_path / "upper_no_corridor.json"
    write_upper_no_ready_corridor(corridor)
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    shanghai_today = current_market_local_date("ZSPD") or datetime.now(timezone.utc).date().isoformat()
    shortlist.write_text(
        json.dumps(
            {
                "generated_at_utc": generated_at,
                "mode": "shadow_only",
                "rows": [
                    {
                        "bucket_c": 32,
                        "city": "Shanghai",
                        "confidence": "high",
                        "edge_pct": -82.0,
                        "icao": "ZSPD",
                        "local_date": shanghai_today,
                        "model_spread_c": 0.6,
                        "no_price": 0.06,
                        "no_token_id": "shanghai-no-token",
                        "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
                        "priority": "high",
                        "priority_score": 82.0,
                        "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
                        "scanner_live_eligible": True,
                        "side": "NO",
                        "source": "thermal_core_live_corridor",
                        "strategy_code": "THERMAL_CORE_LIVE_CORRIDOR",
                        "thermal_core_corridor_decision": "pass_live_corridor",
                        "thermal_core_corridor_permission": "live_micro_candidate",
                        "thermal_core_label": "post_peak_upper_NO",
                        "thermal_core_trade_permission": "live_micro_candidate",
                        "trust_level": "medium",
                        "yes_probability": 0.94,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def fake_executor(order, _config):
        return {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"]},
            "polymarket_response": {"success": True, "status": "open", "orderID": "thermal-order-1"},
        }

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_upper_no_confirm="I_ACCEPT_UPPER_NO_REAL_MONEY_RISK",
            live_upper_no_corridor_report_path=corridor,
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
    assert order["execution_status"] == "live_submitted"
    assert order["source"] == "thermal_core_live_corridor"
    assert order["good_trade_detector"]["status"] == "pass"
    assert order["good_trade_detector"]["branch"] == "no_tail_overpriced"


def test_auto_trading_bot_live_accepts_thermal_core_live_corridor_without_legacy_edge(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    corridor = tmp_path / "upper_no_corridor.json"
    write_upper_no_ready_corridor(corridor)
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    local_date = current_market_local_date("LTAC") or datetime.now(timezone.utc).date().isoformat()
    shortlist.write_text(
        json.dumps(
            {
                "generated_at_utc": generated_at,
                "mode": "shadow_only",
                "rows": [
                    {
                        "bucket_c": 19,
                        "city": "Ankara",
                        "confidence": "high",
                        "icao": "LTAC",
                        "local_date": local_date,
                        "model_spread_c": 0.6,
                        "no_price": 0.059,
                        "no_token_id": "ankara-no-token",
                        "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
                        "priority": "high",
                        "priority_score": 98.3,
                        "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
                        "scanner_live_eligible": True,
                        "side": "NO",
                        "source": "thermal_core_live_corridor",
                        "strategy_code": "THERMAL_CORE_LIVE_CORRIDOR",
                        "thermal_core_corridor_decision": "pass_live_corridor",
                        "thermal_core_corridor_permission": "live_micro_candidate",
                        "thermal_core_label": "post_peak_upper_NO",
                        "thermal_core_trade_permission": "live_micro_candidate",
                        "trust_level": "medium",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def fake_executor(order, _config):
        return {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"]},
            "polymarket_response": {"success": True, "status": "open", "orderID": "thermal-order-no-edge"},
        }

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_upper_no_confirm="I_ACCEPT_UPPER_NO_REAL_MONEY_RISK",
            live_upper_no_corridor_report_path=corridor,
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
    assert order["execution_status"] == "live_submitted"
    assert order["execution"]["polymarket_response"]["orderID"] == "thermal-order-no-edge"
    assert order["good_trade_detector"]["status"] == "pass"


def test_live_order_blockers_require_dedicated_upper_no_corridor_for_real_money(tmp_path: Path) -> None:
    order = {
        "bucket_c": 31,
        "city": "Munich",
        "confidence": "high",
        "edge_pct": -80.0,
        "icao": "EDDM",
        "local_date": current_market_local_date("EDDM"),
        "model_spread_c": 0.6,
        "no_price": 0.05,
        "no_token_id": "munich-no-token",
        "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
        "priority": "high",
        "priority_score": 80.0,
        "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
        "scanner_live_eligible": True,
        "side": "NO",
        "source": "thermal_core_live_corridor",
        "strategy_code": "THERMAL_CORE_LIVE_CORRIDOR",
        "thermal_core_corridor_decision": "pass_live_corridor",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_trade_permission": "live_micro_candidate",
        "trust_level": "medium",
        "stake_usd": 1.0,
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_upper_no_corridor_report_path=tmp_path / "missing_corridor.json",
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        require_executor_ready=False,
    )

    assert "upper_no_real_money_confirm_missing" in blockers
    assert any(item.startswith("upper_no_micro_live_corridor_missing_or_invalid:") for item in blockers)


def test_live_order_blockers_require_live_pool_permission(tmp_path: Path) -> None:
    pool = tmp_path / "live_pool.json"
    write_live_pool(pool, permission="shadow_only")
    order = {
        "bucket_c": 32,
        "city": "Shanghai",
        "confidence": "high",
        "edge_pct": -82.0,
        "icao": "ZSPD",
        "local_date": current_market_local_date("ZSPD"),
        "model_spread_c": 1.2,
        "no_price": 0.06,
        "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
        "price": 0.06,
        "priority": "high",
        "priority_score": 100,
        "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
        "scanner_live_eligible": True,
        "side": "NO",
        "source": "thermal_core_live_corridor",
        "thermal_core_corridor_decision": "pass_live_corridor",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_trade_permission": "live_micro_candidate",
        "trust_level": "medium",
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_upper_no_corridor_guard_enabled=False,
            live_pool_guard_enabled=True,
            live_pool_report_path=pool,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        require_executor_ready=False,
    )

    assert "live_pool_permission_not_live:shadow_only" in blockers


def test_live_order_blockers_accept_live_pool_permission(tmp_path: Path) -> None:
    pool = tmp_path / "live_pool.json"
    write_live_pool(pool, permission="auto_live_allowed")
    order = {
        "bucket_c": 32,
        "city": "Shanghai",
        "confidence": "high",
        "edge_pct": -82.0,
        "icao": "ZSPD",
        "local_date": current_market_local_date("ZSPD"),
        "model_spread_c": 1.2,
        "no_price": 0.06,
        "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
        "price": 0.06,
        "priority": "high",
        "priority_score": 100,
        "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
        "scanner_live_eligible": True,
        "side": "NO",
        "source": "thermal_core_live_corridor",
        "thermal_core_corridor_decision": "pass_live_corridor",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_trade_permission": "live_micro_candidate",
        "trust_level": "medium",
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_upper_no_corridor_guard_enabled=False,
            live_pool_guard_enabled=True,
            live_pool_report_path=pool,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        require_executor_ready=False,
    )

    assert not any(blocker.startswith("live_pool_") for blocker in blockers)


def test_live_order_blockers_block_settlement_source_mismatch(tmp_path: Path) -> None:
    settlement = tmp_path / "polymarket_settlement_source_audit.json"
    settlement.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KDEN",
                        "local_date": current_market_local_date("KBKF"),
                        "source_match_status": "mismatch",
                        "configured_station_hint": "KDEN",
                        "polymarket_station_hint": "KBKF",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    order = {
        "bucket_c": 82,
        "city": "Denver",
        "confidence": "high",
        "edge_pct": -82.0,
        "icao": "KDEN",
        "local_date": current_market_local_date("KBKF"),
        "no_price": 0.06,
        "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
        "price": 0.06,
        "priority": "high",
        "priority_score": 100,
        "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
        "scanner_live_eligible": True,
        "side": "NO",
        "source": "thermal_core_live_corridor",
        "thermal_core_corridor_decision": "pass_live_corridor",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_trade_permission": "live_micro_candidate",
        "trust_level": "medium",
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_upper_no_corridor_guard_enabled=False,
            settlement_source_audit_path=settlement,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        require_executor_ready=False,
    )

    assert "settlement_source_mismatch:KDEN!=KBKF" in blockers


def test_good_trade_detector_blocks_thermal_live_when_model_spread_is_wide() -> None:
    verdict = good_trade_detector(
        {
            "bucket_c": 32,
            "city": "Shanghai",
            "confidence": "high",
            "edge_pct": -82.0,
            "icao": "ZSPD",
            "local_date": current_market_local_date("ZSPD"),
            "model_spread_c": 2.9,
            "no_price": 0.18,
            "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
            "price": 0.18,
            "priority": "high",
            "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
            "scanner_live_eligible": True,
            "side": "NO",
            "source": "thermal_core_live_corridor",
            "strategy_code": "THERMAL_CORE_LIVE_CORRIDOR",
            "thermal_core_corridor_decision": "pass_live_corridor",
            "thermal_core_label": "post_peak_upper_NO",
            "thermal_core_trade_permission": "live_micro_candidate",
            "trust_level": "medium",
        }
    )

    assert verdict["status"] == "block"
    assert "model_spread_too_wide:2.90c>2.50c" in verdict["blockers"]


def test_good_trade_detector_blocks_thermal_live_when_model_spread_is_missing() -> None:
    verdict = good_trade_detector(
        {
            "bucket_c": 32,
            "city": "Shanghai",
            "confidence": "high",
            "edge_pct": -82.0,
            "icao": "ZSPD",
            "local_date": current_market_local_date("ZSPD"),
            "no_price": 0.18,
            "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
            "price": 0.18,
            "priority": "high",
            "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
            "scanner_live_eligible": True,
            "side": "NO",
            "source": "thermal_core_live_corridor",
            "strategy_code": "THERMAL_CORE_LIVE_CORRIDOR",
            "thermal_core_corridor_decision": "pass_live_corridor",
            "thermal_core_label": "post_peak_upper_NO",
            "thermal_core_trade_permission": "live_micro_candidate",
            "trust_level": "medium",
        }
    )

    assert verdict["status"] == "block"
    assert "model_spread_unavailable_for_live" in verdict["blockers"]


def test_auto_trading_bot_live_only_thermal_core_blocks_old_no_tail_rows(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
            live_only_thermal_core_post_peak_no=True,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=lambda _order, _config: {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
        },
    )

    assert payload["summary"]["live_orders"] == 0
    assert payload["summary"]["selected"] == 0
    assert not ledger.exists()
    assert payload["summary"]["skipped"] == 1
    assert payload["skipped"][0]["reason"] == THERMAL_CORE_POST_PEAK_ONLY_BLOCKER


def test_auto_trading_bot_live_routes_upper_no_watch_rows_before_order_pipeline(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    local_date = current_market_local_date("LLBG") or datetime.now(timezone.utc).date().isoformat()
    shortlist.write_text(
        json.dumps(
            {
                "generated_at_utc": generated_at,
                "mode": "shadow_only",
                "rows": [
                    {
                        "bucket_c": 27,
                        "city": "Tel Aviv",
                        "confidence": "high",
                        "icao": "LLBG",
                        "local_date": local_date,
                        "model_spread_c": 0.4,
                        "no_price": 0.49,
                        "no_token_id": "tel-aviv-no-token",
                        "operator_action": "THERMAL CORE OPERATOR REVIEW: post-peak upper NO",
                        "priority": "high",
                        "priority_score": 99.0,
                        "rule_match": "thermal_core_post_peak_upper_NO",
                        "scanner_live_eligible": False,
                        "side": "NO",
                        "source": "thermal_core_live_review",
                        "strategy_code": "THERMAL_CORE_LIVE_REVIEW",
                        "thermal_core_label": "post_peak_upper_NO",
                        "thermal_core_trade_permission": "supports_live_no",
                        "trust_level": "medium",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    sent_messages = []

    def fail_executor(_order, _config):
        raise AssertionError("watch-only rows must not reach the live executor")

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_upper_no_confirm="I_ACCEPT_UPPER_NO_REAL_MONEY_RISK",
            live_upper_no_corridor_report_path=tmp_path / "missing_corridor.json",
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
            live_only_thermal_core_post_peak_no=True,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=fail_executor,
        telegram_notifier=lambda message: sent_messages.append(message) or {"ok": True},
    )

    assert payload["summary"]["selected"] == 0
    assert payload["summary"]["live_orders"] == 0
    assert payload["summary"]["blocked"] == 0
    assert payload["summary"]["watch_only_before_auto_bot"] == 1
    assert not sent_messages
    assert not ledger.exists()
    assert payload["skipped"][0]["live_route"] == "WATCH only"
    assert payload["skipped"][0]["reason"].startswith("watch_only_before_auto_bot:")
