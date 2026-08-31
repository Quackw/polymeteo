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


def test_good_trade_detector_allows_promising_no_family(tmp_path: Path) -> None:
    scoreboard = tmp_path / "scoreboard.json"
    scoreboard.write_text(
        json.dumps(
            {
                "summary": {
                    "by_branch": {
                        "no_tail_overpriced": {
                            "closed": 12,
                            "win_rate": 0.75,
                            "avg_sanity_pnl_per_closed": 4.0,
                            "verdict": "promising_shadow",
                            "top_cities": [
                                {
                                    "icao": "ZSPD",
                                    "closed": 4,
                                    "win_rate": 0.75,
                                    "sanity_pnl_per_100_total": 8.0,
                                }
                            ],
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )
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
        },
        scoreboard_json=scoreboard,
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
