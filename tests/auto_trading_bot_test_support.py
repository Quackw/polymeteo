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

