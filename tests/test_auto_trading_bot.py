from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from project_auto_trading_bot import (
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


def live_config(tmp_path: Path, **kwargs) -> AutoBotConfig:
    kwargs.setdefault("live_kill_switch_path", tmp_path / "kill_switch")
    kwargs.setdefault("live_loss_streak_report_path", tmp_path / "micro_live_replay.json")
    kwargs.setdefault("live_autopsy_report_path", tmp_path / "micro_live_replay.json")
    kwargs.setdefault("source_thermal_movement_audit_path", tmp_path / "source_thermal_movement_audit.json")
    kwargs.setdefault("settlement_source_audit_path", tmp_path / "polymarket_settlement_source_audit.json")
    kwargs.setdefault("live_min_order_size_shares", 0.01)
    return AutoBotConfig(**kwargs)


def write_shortlist(path: Path) -> None:
    payload = {
        "generated_at_utc": "2026-05-11T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 27,
                "city": "Shanghai",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -29.67,
                "icao": "ZSPD",
                "local_date": "2026-05-11",
                "no_price": 0.665,
                "operator_action": "NO review",
                "polymarket_url": "https://polymarket.com/event/test",
                "priority": "high",
                "priority_score": 36.67,
                "reason": "edge -29.7pp против YES",
                "side": "NO",
                "trust_level": "low",
                "yes_probability": 0.335,
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_live_ready_shortlist(path: Path) -> None:
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    shanghai_today = current_market_local_date("ZSPD") or datetime.now(timezone.utc).date().isoformat()
    payload = {
        "generated_at_utc": generated_at,
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 27,
                "city": "Shanghai",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -29.67,
                "icao": "ZSPD",
                "local_date": shanghai_today,
                "no_price": 0.665,
                "operator_action": "NO review",
                "polymarket_url": "https://polymarket.com/event/test",
                "priority": "high",
                "priority_score": 36.67,
                "reason": "edge -29.7pp против YES",
                "side": "NO",
                "trust_level": "medium",
                "yes_probability": 0.335,
                "no_token_id": "no-token",
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_upper_no_ready_corridor(path: Path) -> None:
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": "thermal_core_upper_no_micro_live_corridor",
        "strategy": "upper_bucket_NO_lag_early",
        "status": "ready_live",
        "read_only": False,
        "micro_live_enabled": True,
        "real_money_enabled": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "policy": {
            "allowed_side": "NO",
            "allowed_labels": ["post_peak_upper_NO", "pre_peak_stall_upper_NO"],
            "entry_no_price_max": 0.18,
            "gold_tier_entry_no_price_max": 0.25,
            "gold_tier_max_trades_per_day": 1,
            "stake_usd": 1.0,
            "max_trades_per_day": 2,
        },
        "allowed_rows": [
            {
                "icao": "ZSPD",
                "label": "post_peak_upper_NO",
                "side": "NO",
                "bucket_c": 32,
                "candidate_no_price": 0.06,
                "entry_tier": "base_live",
            },
            {
                "icao": "LTAC",
                "label": "post_peak_upper_NO",
                "side": "NO",
                "bucket_c": 19,
                "candidate_no_price": 0.059,
                "entry_tier": "base_live",
            },
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_live_pool(path: Path, *, permission: str = "auto_live_allowed") -> None:
    today = current_market_local_date("ZSPD") or datetime.now(timezone.utc).date().isoformat()
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": "live_pool_builder",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "policy": {"base_live_cap": 0.18, "gold_live_cap": 0.25},
        "rows": [
            {
                "icao": "ZSPD",
                "local_date": today,
                "strategy": "post_peak_upper_NO",
                "side": "NO",
                "bucket": 32,
                "entry_price": 0.06,
                "permission": permission,
                "live_tier": "base" if permission == "auto_live_allowed" else "none",
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_two_live_ready_shortlist(path: Path) -> None:
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    shanghai_today = current_market_local_date("ZSPD") or datetime.now(timezone.utc).date().isoformat()
    paris_today = current_market_local_date("LFPG") or datetime.now(timezone.utc).date().isoformat()
    payload = {
        "generated_at_utc": generated_at,
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 27,
                "city": "Shanghai",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -30.0,
                "icao": "ZSPD",
                "local_date": shanghai_today,
                "no_price": 0.8,
                "operator_action": "NO review",
                "priority": "high",
                "priority_score": 40.0,
                "side": "NO",
                "trust_level": "medium",
                "yes_probability": 0.2,
                "no_token_id": "blocked-no-token",
            },
            {
                "bucket_c": 16,
                "city": "Paris",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -25.0,
                "icao": "LFPG",
                "local_date": paris_today,
                "no_price": 0.2,
                "operator_action": "NO review",
                "priority": "high",
                "priority_score": 35.0,
                "side": "NO",
                "trust_level": "medium",
                "yes_probability": 0.8,
                "no_token_id": "tradable-no-token",
            },
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_auto_trading_bot_paper_mode_records_micro_and_ledger(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=AutoBotConfig(mode="paper"),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
    )

    assert payload["summary"]["selected"] == 1
    assert payload["summary"]["paper_orders"] == 1
    assert payload["summary"]["live_orders"] == 0
    assert entries.exists()
    assert ledger.exists()
    entry = json.loads(entries.read_text(encoding="utf-8").splitlines()[0])
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert entry["source"] == "auto_trading_bot"
    assert entry["mode"] == "auto_bot_paper"
    assert entry["real_polymarket_order_sent"] is False
    assert order["execution_status"] == "paper_recorded"
    assert order["real_polymarket_order_sent"] is False


def test_auto_trading_bot_live_mode_blocks_without_live_flags(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=live_config(tmp_path, mode="live", live_trading_enabled=False),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
    )

    assert payload["summary"]["selected"] == 1
    assert payload["summary"]["blocked"] == 1
    assert payload["summary"]["live_orders"] == 0
    assert not entries.exists()
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["execution_status"] == "live_blocked"
    assert order["real_polymarket_order_sent"] is False
    assert "POLYMETEO_LIVE_TRADING_ENABLED" in order["execution"]["block_reason"]
    state_payload = json.loads(state.read_text(encoding="utf-8"))
    assert state_payload["seen_signal_keys"] == []


def test_auto_trading_bot_retries_live_signal_after_infra_block(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_live_ready_shortlist(shortlist)

    first = run_auto_trading_bot(
        config=live_config(tmp_path, mode="live", live_trading_enabled=False),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
    )
    assert first["summary"]["blocked"] == 1

    def fake_executor(order, _config):
        return {
            "status": "live_submitted",
            "real_polymarket_order_sent": True,
            "request": {"stake_usd": order["stake_usd"]},
            "polymarket_response": {"success": True, "status": "open", "orderID": "retry-order-1"},
        }

    second = run_auto_trading_bot(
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

    assert second["summary"]["live_orders"] == 1
    state_payload = json.loads(state.read_text(encoding="utf-8"))
    assert len(state_payload["seen_signal_keys"]) == 1


def test_auto_trading_bot_disabled_does_nothing(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=AutoBotConfig(enabled=False),
        shortlist_json=shortlist,
        report_json=report,
    )

    assert payload["mode"] == "auto_bot_disabled"
    assert payload["summary"]["selected"] == 0
    assert payload["summary"]["executed"] == 0


def test_auto_trading_bot_live_blocks_low_trust_even_with_executor(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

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
    assert payload["summary"]["blocked"] == 1
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["execution_status"] == "live_blocked"
    assert "low_trust" in order["execution"]["block_reason"]


def test_live_memory_mode_can_bypass_generic_low_trust_guard(tmp_path: Path) -> None:
    order = {
        "bucket_c": 21,
        "city": "Seoul",
        "confidence": "high",
        "edge_pct": -17.1,
        "icao": "RKSI",
        "local_date": "2026-05-13",
        "memory_mode": "anti_bad_yes_city_memory",
        "memory_saved": 8,
        "memory_saved_rate": 0.5,
        "memory_wrong": 1,
        "no_price": 0.685,
        "price": 0.685,
        "priority": "high",
        "side": "NO",
        "stake_usd": 1,
        "trust_level": "low",
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "low_trust" not in blockers


def test_live_order_blockers_keep_research_micro_probe_shadow_only(tmp_path: Path) -> None:
    order = {
        "bucket_c": 16,
        "city": "Paris",
        "confidence": "high",
        "edge_pct": -39.9,
        "icao": "LFPG",
        "local_date": current_market_local_date("LFPG"),
        "no_price": 0.40,
        "operator_action": "NO micro-probe",
        "price": 0.40,
        "priority": "high",
        "priority_score": 39.9,
        "rule_match": "dry_run_micro_probe",
        "side": "NO",
        "stake_usd": 2.0,
        "trust_level": "medium",
    }
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=generated_at,
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "research_micro_probe_live_disabled" in blockers

    override_blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_allow_research_micro_probe=True,
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=generated_at,
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "research_micro_probe_live_disabled" not in override_blockers


def test_live_order_blockers_allow_controlled_no_research_probe(tmp_path: Path) -> None:
    order = {
        "bucket_c": 26,
        "city": "Shanghai",
        "confidence": "medium",
        "edge_pct": -45.0,
        "icao": "ZSPD",
        "local_date": current_market_local_date("ZSPD"),
        "no_price": 0.445,
        "operator_action": "NO micro-probe",
        "price": 0.445,
        "priority": "medium",
        "priority_score": 45.0,
        "rule_match": "dry_run_micro_probe",
        "side": "NO",
        "stake_usd": 2.25,
        "trust_level": "medium",
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_allow_research_micro_probe=True,
            live_research_probe_min_edge_pct=40.0,
            live_research_probe_max_price=0.55,
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "research_micro_probe_live_disabled" not in blockers
    assert "good_trade_detector:research_micro_probe" not in blockers
    assert "medium_priority_not_strong" not in blockers


def test_live_order_blockers_keep_strong_all_city_no_probe_shadow_only(tmp_path: Path) -> None:
    order = {
        "bucket_c": 26,
        "city": "Tel Aviv",
        "confidence": "medium",
        "edge_pct": -69.3,
        "icao": "LLBG",
        "local_date": current_market_local_date("LLBG"),
        "no_price": 0.037,
        "operator_action": "NO all-city probe",
        "price": 0.037,
        "priority": "medium",
        "priority_score": 69.3,
        "rule_match": "dry_run_micro_probe",
        "scanner_live_eligible": True,
        "side": "NO",
        "source": "all_city_no_probe_scanner",
        "stake_usd": 1.0,
        "strategy_code": "NO_ALL_CITY_PROBE",
        "trust_level": "medium",
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "research_micro_probe_live_disabled" not in blockers
    assert "good_trade_detector:research_micro_probe" not in blockers
    assert "good_trade_detector:controlled_all_city_shadow_until_closed_edge_review" in blockers


def test_live_order_blockers_apply_autopsy_no_go_rules_to_bad_probe(tmp_path: Path) -> None:
    replay = tmp_path / "micro_live_replay.json"
    current_limo_date = current_market_local_date("LIMC")
    recent_limo_loss_date = (
        datetime.fromisoformat(current_limo_date).date() - timedelta(days=1)
    ).isoformat()
    replay.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LIMC",
                        "local_date": recent_limo_loss_date,
                        "bucket_c": 22,
                        "side": "NO",
                        "micro_outcome": "NO_lose",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    order = {
        "bucket_c": 22,
        "city": "Milan",
        "city_status": "wait",
        "confidence": "medium",
        "edge_pct": -65.0,
        "icao": "LIMC",
        "local_date": current_limo_date,
        "no_price": 0.64,
        "operator_action": "NO micro-probe",
        "price": 0.64,
        "priority": "medium",
        "priority_score": 65.0,
        "rule_match": "dry_run_micro_probe",
        "side": "NO",
        "trust_level": "medium",
    }

    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_allow_research_micro_probe=True,
            live_require_runtime_healthy=False,
            live_autopsy_report_path=replay,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "autopsy_no_go:micro_probe_shadow_only" in blockers
    assert "autopsy_no_go:expensive_no_needs_high_trust" in blockers
    assert "autopsy_no_go:city_status_wait_not_live" in blockers
    assert any(item.startswith("autopsy_no_go:same_city_side_recent_loss_") for item in blockers)


def test_fresh_price_drift_scans_next_candidate() -> None:
    assert live_block_allows_next_candidate("fresh_price_drift:1.00>0.45+0.04")


def test_good_trade_detector_blocks_yes_lr_until_branch_proves_itself() -> None:
    verdict = good_trade_detector(
        {
            "bucket_c": 23,
            "city": "Busan",
            "confidence": "high",
            "edge_pct": 20.0,
            "icao": "RKPK",
            "local_date": current_market_local_date("RKPK"),
            "operator_action": "YES LR NEXT",
            "price": 0.12,
            "priority": "high",
            "rule_match": "yes_lr_next",
            "side": "YES",
            "trust_level": "medium",
        }
    )

    assert verdict["status"] == "block"
    assert "unproven_live_branch:yes_next_bucket_breakout" in verdict["blockers"]


def test_good_trade_detector_treats_avoid_yes_as_filter_not_order_permission() -> None:
    verdict = good_trade_detector(
        {
            "bucket_c": 21,
            "city": "Seoul",
            "confidence": "high",
            "edge_pct": -22.0,
            "icao": "RKSI",
            "local_date": current_market_local_date("RKSI"),
            "operator_action": "NO review: city memory",
            "price": 0.50,
            "priority": "high",
            "rule_match": "city_avoid_memory",
            "side": "NO",
            "trust_level": "medium",
        }
    )

    assert verdict["status"] == "block"
    assert verdict["branch"] == "avoid_bad_yes"
    assert verdict["operator_trade_class"] == "avoid_bad_yes_filter_only"
    assert "avoid_bad_yes_filter_only" in verdict["blockers"]


def test_good_trade_detector_allows_promising_no_family() -> None:
    verdict = good_trade_detector(
        {
            "bucket_c": 27,
            "city": "Shanghai",
            "confidence": "medium",
            "edge_pct": -29.67,
            "icao": "ZSPD",
            "local_date": current_market_local_date("ZSPD"),
            "no_price": 0.665,
            "operator_action": "NO review",
            "price": 0.665,
            "priority": "high",
            "priority_score": 36.67,
            "side": "NO",
            "trust_level": "medium",
        }
    )

    assert verdict["status"] == "pass"
    assert verdict["branch"] == "no_tail_overpriced"
    assert verdict["evidence"]["branch"]["closed"] >= 10


def test_good_trade_detector_keeps_strong_all_city_no_probe_shadow_until_review() -> None:
    verdict = good_trade_detector(
        {
            "bucket_c": 26,
            "city": "Tel Aviv",
            "confidence": "medium",
            "edge_pct": -69.3,
            "icao": "LLBG",
            "local_date": current_market_local_date("LLBG"),
            "no_price": 0.037,
            "operator_action": "NO all-city probe",
            "price": 0.037,
            "priority": "medium",
            "priority_score": 69.3,
            "rule_match": "dry_run_micro_probe",
            "scanner_live_eligible": True,
            "side": "NO",
            "source": "all_city_no_probe_scanner",
            "strategy_code": "NO_ALL_CITY_PROBE",
            "trust_level": "medium",
        }
    )

    assert verdict["status"] == "block"
    assert verdict["branch"] == "controlled_all_city_no"
    assert verdict["operator_trade_class"] == "controlled_all_city_no_probe"
    assert "controlled_all_city_shadow_until_closed_edge_review" in verdict["blockers"]


def test_good_trade_detector_blocks_all_city_no_probe_that_is_not_clean() -> None:
    verdict = good_trade_detector(
        {
            "bucket_c": 26,
            "city": "Tel Aviv",
            "confidence": "medium",
            "edge_pct": -50.0,
            "icao": "LLBG",
            "local_date": current_market_local_date("LLBG"),
            "no_price": 0.20,
            "operator_action": "NO all-city probe",
            "price": 0.20,
            "priority": "medium",
            "priority_score": 50.0,
            "rule_match": "dry_run_micro_probe",
            "scanner_live_eligible": False,
            "side": "NO",
            "source": "all_city_no_probe_scanner",
            "strategy_code": "NO_ALL_CITY_PROBE",
            "trust_level": "medium",
        }
    )

    assert verdict["status"] == "block"
    assert verdict["branch"] == "controlled_all_city_no"
    assert verdict["operator_trade_class"] == "controlled_all_city_no_probe"
    assert any(item.startswith("controlled_all_city_edge_too_small") for item in verdict["blockers"])
    assert any(item.startswith("controlled_all_city_price_too_high") for item in verdict["blockers"])
    assert "controlled_all_city_scanner_not_live_eligible" in verdict["blockers"]


def test_live_order_blockers_fail_unknown_good_trade_family(tmp_path: Path) -> None:
    order = {
        "bucket_c": 16,
        "city": "Paris",
        "confidence": "high",
        "edge_pct": 20.0,
        "icao": "LFPG",
        "local_date": current_market_local_date("LFPG"),
        "operator_action": "custom manual impulse",
        "price": 0.40,
        "priority": "high",
        "priority_score": 39.9,
        "side": "NO",
        "stake_usd": 2.0,
        "trust_level": "medium",
    }
    blockers = live_order_blockers(
        order,
        config=live_config(
            tmp_path,
            mode="live",
            live_trading_enabled=True,
            live_confirm="I_ACCEPT_REAL_MONEY_RISK",
            live_require_runtime_healthy=False,
        ),
        ledger_rows=[],
        shortlist_generated_at_utc=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "good_trade_detector:unknown_signal_family" in blockers


def test_live_order_blockers_allow_only_strong_medium_priority(tmp_path: Path) -> None:
    base_order = {
        "bucket_c": 16,
        "city": "Paris",
        "confidence": "high",
        "edge_pct": -32.0,
        "icao": "LFPG",
        "local_date": current_market_local_date("LFPG"),
        "no_price": 0.40,
        "operator_action": "NO review",
        "price": 0.40,
        "priority": "medium",
        "priority_score": 38.0,
        "rule_match": "city_avoid_memory",
        "side": "NO",
        "stake_usd": 2.0,
        "trust_level": "medium",
    }
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    cfg = live_config(
        tmp_path,
        mode="live",
        live_trading_enabled=True,
        live_confirm="I_ACCEPT_REAL_MONEY_RISK",
        live_require_runtime_healthy=False,
    )

    blockers = live_order_blockers(
        base_order,
        config=cfg,
        ledger_rows=[],
        shortlist_generated_at_utc=generated_at,
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert not any(blocker.startswith("priority_not_high") for blocker in blockers)
    assert "medium_priority_not_strong" not in blockers

    weak_order = dict(base_order, edge_pct=-18.0, priority_score=24.0)
    weak_blockers = live_order_blockers(
        weak_order,
        config=cfg,
        ledger_rows=[],
        shortlist_generated_at_utc=generated_at,
        now=datetime.now(timezone.utc),
        require_executor_ready=False,
    )

    assert "priority_not_high:medium" in weak_blockers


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
    import bot_minute_runtime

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
    import bot_minute_runtime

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
