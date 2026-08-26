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


def test_auto_trading_bot_filters_inactive_market_rows_before_selection(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    pool = tmp_path / "live_pool.json"
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    shortlist.write_text(
        json.dumps(
            {
                "generated_at_utc": generated_at,
                "rows": [
                    {
                        "bucket_c": 27,
                        "city": "Shanghai",
                        "edge_pct": -20.0,
                        "icao": "ZSPD",
                        "local_date": current_market_local_date("ZSPD") or datetime.now(timezone.utc).date().isoformat(),
                        "no_price": 0.2,
                        "priority": "high",
                        "priority_score": 40.0,
                        "side": "NO",
                        "trust_level": "medium",
                    },
                    {
                        "bucket_c": 70,
                        "city": "Denver legacy",
                        "edge_pct": -20.0,
                        "icao": "KDEN",
                        "local_date": current_market_local_date("KDEN") or datetime.now(timezone.utc).date().isoformat(),
                        "no_price": 0.2,
                        "priority": "high",
                        "priority_score": 40.0,
                        "side": "NO",
                        "trust_level": "medium",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    pool.write_text(
        json.dumps(
            {
                "mode": "live_pool_builder",
                "rows": [{"icao": "ZSPD", "permission": "watch_only"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="paper",
            max_orders_per_run=10,
            live_pool_guard_enabled=True,
            live_pool_report_path=pool,
            notify_telegram_enabled=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
    )

    assert payload["summary"]["inactive_market_rows_filtered"] == 1
    assert all(row.get("icao") != "KDEN" for row in payload["orders"])
    assert all(row.get("icao") != "KDEN" for row in payload["skipped"])


def test_auto_trading_bot_live_scans_next_candidate_after_quote_local_block(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_two_live_ready_shortlist(shortlist)
    submitted = []

    def fake_executor(order, _config):
        submitted.append(order["icao"])
        return {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"]},
            "polymarket_response": {"success": True, "status": "open", "orderID": "fallback-order-1"},
        }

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
            max_orders_per_run=1,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        live_executor=fake_executor,
    )

    rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert submitted == ["LFPG"]
    assert payload["summary"]["selected"] == 2
    assert payload["summary"]["blocked"] == 1
    assert payload["summary"]["live_orders"] == 1
    assert rows[0]["icao"] == "ZSPD"
    assert rows[0]["execution_status"] == "live_blocked"
    assert "min_order_size_requires_stake" in rows[0]["execution"]["block_reason"]
    assert rows[1]["icao"] == "LFPG"
    assert rows[1]["execution_status"] == "live_submitted"


def test_auto_trading_bot_live_sends_best_effort_telegram_notification(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    sent_messages = []

    def fake_executor(order, _config):
        return {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"]},
            "polymarket_response": {"success": True, "status": "open", "orderID": "order-telegram-1"},
        }

    def fake_notifier(message):
        sent_messages.append(message)
        return {"ok": True}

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
        telegram_notifier=fake_notifier,
    )

    assert payload["summary"]["live_orders"] == 1
    assert len(sent_messages) == 1
    assert "LIVE ордер: open" in sent_messages[0]
    assert "order_id: <code>order-telegram-1</code>" in sent_messages[0]
    assert "Shanghai" in sent_messages[0]
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["execution"]["polymarket_order_status"] == "open"
    assert order["execution"]["order_id"] == "order-telegram-1"
    assert order["telegram_notification"] == {"ok": True, "status": "sent"}


def test_auto_trading_bot_live_sends_blocked_telegram_notification(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    sent_messages = []

    payload = run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=False,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        telegram_notifier=lambda message: sent_messages.append(message) or {"ok": True},
    )

    assert payload["summary"]["blocked"] == 1
    assert payload["summary"]["telegram_notifications"] == 1
    assert len(sent_messages) == 1
    assert "WATCH only" in sent_messages[0]
    assert "Вердикт:" in sent_messages[0]
    assert "Блокер:" in sent_messages[0]
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["execution_status"] == "live_blocked"
    assert order["telegram_notification"] == {"ok": True, "status": "sent"}


def test_auto_trading_bot_suppresses_duplicate_blocked_telegram_notification(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    notification_state = tmp_path / "telegram_dedupe.json"
    write_live_ready_shortlist(shortlist)
    sent_messages = []

    cfg = live_config(
        tmp_path,
        mode="live",
        live_trading_enabled=False,
        live_require_runtime_healthy=False,
        live_blocked_notification_ttl_minutes=30,
    )

    first = run_auto_trading_bot(
        config=cfg,
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        notification_state_json=notification_state,
        telegram_notifier=lambda message: sent_messages.append(message) or {"ok": True},
    )
    second = run_auto_trading_bot(
        config=cfg,
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        notification_state_json=notification_state,
        telegram_notifier=lambda message: sent_messages.append(message) or {"ok": True},
    )

    assert first["summary"]["telegram_notifications"] == 1
    assert second["summary"]["telegram_notifications"] == 0
    assert len(sent_messages) == 1
    rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["telegram_notification"] == {"ok": True, "status": "sent"}
    assert rows[1]["telegram_notification"]["status"] == "suppressed_duplicate_live_blocked"


def test_auto_trading_bot_blocked_notification_uses_price_verdict(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)
    sent_messages = []

    payload = json.loads(shortlist.read_text(encoding="utf-8"))
    payload["rows"][0]["no_price"] = 0.39
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    run_auto_trading_bot(
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_daily_budget_usd=20,
            live_total_budget_usd=0,
            live_max_signal_age_minutes=60,
            live_require_runtime_healthy=False,
        ),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
        telegram_notifier=lambda message: sent_messages.append(message) or {"ok": True},
        live_executor=lambda _order, _config: {
            "status": "live_blocked",
            "real_polymarket_order_sent": False,
            "block_reason": "upper_no_micro_live_price_above_cap:0.390>0.350",
        },
    )

    assert sent_messages
    assert "PRICE blocked" in sent_messages[0]
    assert "price_blocked" in sent_messages[0]


def test_live_order_fill_alert_watcher_sends_when_order_becomes_filled(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    state = tmp_path / "fill_state.json"
    report = tmp_path / "fill_report.json"
    ledger.write_text(
        json.dumps(
            {
                "city": "Shanghai",
                "icao": "ZSPD",
                "side": "NO",
                "bucket_c": 27,
                "local_date": "2026-05-20",
                "stake_usd": 1.0,
                "no_price": 0.22,
                "polymarket_url": "https://polymarket.com/event/test",
                "real_polymarket_order_sent": True,
                "execution": {
                    "real_polymarket_order_sent": True,
                    "polymarket_order_status": "open",
                    "order_id": "fill-order-1",
                    "request": {"stake_usd": 1.0, "price": 0.22},
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    sent_messages = []

    payload = run_live_order_fill_alert_watcher(
        config=live_config(tmp_path, mode="live"),
        ledger_jsonl=ledger,
        state_json=state,
        report_json=report,
        status_fetcher=lambda order_id: {"orderID": order_id, "status": "matched"},
        telegram_notifier=lambda message: sent_messages.append(message) or {"ok": True},
    )

    assert payload["summary"]["fills_notified"] == 1
    assert len(sent_messages) == 1
    assert "LIVE ордер ИСПОЛНЕН" in sent_messages[0]
    assert "fill-order-1" in sent_messages[0]
    state_payload = json.loads(state.read_text(encoding="utf-8"))
    assert state_payload["notified_filled_order_ids"] == ["fill-order-1"]


def test_live_order_fill_alert_watcher_dedupes_filled_order_alerts(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    state = tmp_path / "fill_state.json"
    report = tmp_path / "fill_report.json"
    ledger.write_text(
        json.dumps(
            {
                "city": "Shanghai",
                "icao": "ZSPD",
                "side": "NO",
                "bucket_c": 27,
                "local_date": "2026-05-20",
                "stake_usd": 1.0,
                "no_price": 0.22,
                "real_polymarket_order_sent": True,
                "execution": {
                    "real_polymarket_order_sent": True,
                    "polymarket_order_status": "open",
                    "order_id": "fill-order-2",
                    "request": {"stake_usd": 1.0, "price": 0.22},
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    sent_messages = []
    kwargs = {
        "config": live_config(tmp_path, mode="live"),
        "ledger_jsonl": ledger,
        "state_json": state,
        "report_json": report,
        "status_fetcher": lambda order_id: {"orderID": order_id, "status": "filled"},
        "telegram_notifier": lambda message: sent_messages.append(message) or {"ok": True},
    }

    first = run_live_order_fill_alert_watcher(**kwargs)
    second = run_live_order_fill_alert_watcher(**kwargs)

    assert first["summary"]["fills_notified"] == 1
    assert second["summary"]["fills_notified"] == 0
    assert len(sent_messages) == 1


def test_live_order_fill_alert_watcher_skips_api_when_live_credentials_missing(tmp_path: Path, monkeypatch) -> None:
    for key in [
        "POLYMETEO_POLYMARKET_PRIVATE_KEY",
        "PRIVATE_KEY",
        "POLYMETEO_POLYMARKET_API_KEY",
        "POLYMARKET_API_KEY",
        "API_KEY",
        "POLYMETEO_POLYMARKET_API_SECRET",
        "POLYMARKET_API_SECRET",
        "SECRET",
        "POLYMETEO_POLYMARKET_API_PASSPHRASE",
        "POLYMARKET_API_PASSPHRASE",
        "PASSPHRASE",
        "POLYMETEO_POLYMARKET_FUNDER_ADDRESS",
        "POLYMETEO_POLYMARKET_DEPOSIT_WALLET_ADDRESS",
        "FUNDER_ADDRESS",
    ]:
        monkeypatch.delenv(key, raising=False)
    ledger = tmp_path / "ledger.jsonl"
    state = tmp_path / "fill_state.json"
    report = tmp_path / "fill_report.json"
    ledger.write_text(
        json.dumps(
            {
                "city": "Tokyo",
                "icao": "RJTT",
                "side": "NO",
                "bucket_c": 30,
                "local_date": "2026-05-30",
                "stake_usd": 1.0,
                "no_price": 0.39,
                "real_polymarket_order_sent": True,
                "execution": {
                    "real_polymarket_order_sent": True,
                    "status": "live_submitted",
                    "order_id": "old-live-order-1",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

    payload = run_live_order_fill_alert_watcher(
        config=live_config(tmp_path, mode="live"),
        ledger_jsonl=ledger,
        state_json=state,
        report_json=report,
    )

    assert payload["status"] == "skipped_missing_live_credentials"
    assert payload["summary"]["live_orders_seen"] == 1
    assert payload["summary"]["checked"] == 0
    assert payload["summary"]["errors"] == 0
    assert "POLYMETEO_POLYMARKET_PRIVATE_KEY" in payload["live_readiness"]["missing"]


def test_live_execution_info_normalizes_clob_statuses() -> None:
    assert live_execution_info({"status": "live_submitted"})["status"] == "submitted"
    assert live_execution_info({"status": "live_blocked"})["status"] == "blocked"
    assert (
        live_execution_info({"polymarket_response": {"success": True, "status": "open", "orderID": "order-1"}})[
            "status"
        ]
        == "open"
    )
    assert live_execution_info({"polymarket_response": {"success": True, "status": "matched"}})["status"] == "filled"
    rejected = live_execution_info(
        {"polymarket_response": {"success": "false", "status": "error", "errorMsg": "invalid order"}}
    )
    assert rejected["status"] == "rejected"
    assert rejected["error"] == "invalid order"
